#!/usr/bin/env python3
"""J3 families, read-only count for one j3_families.py run.

  j3_fcount.py <manifest.json> <results.json>

1. QA1: every event of the run (transaction_id marker), with Abstract's ids (raw-search; impossible-value control).
2. Per family rule, Azure Monitor metrics from the send minute on: RowsReceived and RowsDropped. The FILTER control:
   a rule should receive exactly the records its Allow keeps (the manifest's expected_route); an inert Allow would hand
   it every one of the run's records.
3. Rows per lane table ingested after the send. Since the five-family deploy only the family rules write
   CommonSecurityLog, Syslog, AWSCloudTrail, AWSVPCFlow, OktaV2_CL, CiscoUmbrella*_CL and CrowdStrikeHostsV2_CL, and only
   our routes feed the family rules, so a row there after the send is this run's (control: rows in the 30 min before).
4. Rows keyed by Abstract id: AbstractEventLogs_CL (acs_id), every ASim table (AdditionalFields.AbstractEventId),
   SecurityEvent (EventOriginId) and the lake: per id, the tables it reached (more than one = a duplicate), and every
   family record's id that reached a MAIN-only table.
5. DCRLogErrors since the send, per rule.
"""
import collections, datetime as dt, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from q import api, TENANT  # noqa: E402
from j3_count import la  # noqa: E402

WS = '568ef2d8-31d8-40b8-b671-be68e48d5369'
RG = 'abstract-sentinel-solution-lab'
RULES = ['csl', 'syslog', 'cloud', 'endpoint', 'saas', 'windows']
LANE_TABLES = ['CommonSecurityLog', 'Syslog', 'AWSCloudTrail', 'AWSVPCFlow', 'OktaV2_CL', 'CiscoUmbrellaWebTraffic_CL', 'CiscoUmbrellaDNS_CL',
               'CiscoUmbrellaCloudFirewall_CL', 'CrowdStrikeHostsV2_CL', 'SecurityEvent']
ASIM = ['ASimAuditEventLogs', 'ASimAuthenticationEventLogs', 'ASimDnsActivityLogs', 'ASimFileEventLogs', 'ASimNetworkSessionLogs',
        'ASimProcessEventLogs', 'ASimRegistryEventLogs', 'ASimWebSessionLogs', 'ASimAlertEventLogs', 'ASimDhcpEventLogs', 'ASimUserManagementActivityLogs']


def metrics(rule, start):
    rid = subprocess.run(['az', 'monitor', 'data-collection', 'rule', 'show', '-g', RG, '-n', f'abstract-dcr-{rule}', '--query', 'id', '-o', 'tsv'],
                         capture_output=True, text=True).stdout.strip()
    p = subprocess.run(['az', 'monitor', 'metrics', 'list', '--resource', rid, '--metric', 'RowsReceived_Count', 'RowsDropped_Count', 'TransformationErrors_Count',
                        '--interval', 'PT1M', '--start-time', start, '--aggregation', 'Total', '-o', 'json'], capture_output=True, text=True)
    tot = collections.Counter()
    for m in json.loads(p.stdout or '{"value":[]}')['value']:
        for ts in m['timeseries']:
            for q in ts['data']:
                tot[m['name']['value']] += q.get('total') or 0
    return dict(tot)


def main():
    man_path, out = sys.argv[1], sys.argv[2]
    assert TENANT == 'IXu3wzoGTW'
    man = json.load(open(man_path))
    run, sent = man['run'], man['sent_at']
    s0 = dt.datetime.strptime(sent[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
    start_min = (s0.replace(second=0)).strftime('%Y-%m-%dT%H:%M:%SZ')
    res = {'run': run, 'sent_at': sent, 'read_at': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'label': 'simulated from captured samples'}
    exp = collections.Counter(m['expected_route'] for m in man['events'].values())
    res['expected_records_by_route'] = dict(exp)
    # 1 QA1
    win = {'start_time': (s0 - dt.timedelta(minutes=30)).strftime('%Y-%m-%dT%H:%M:%SZ'), 'end_time': (dt.datetime.now(dt.timezone.utc)).strftime('%Y-%m-%dT%H:%M:%SZ')}
    c, o = api('POST', '/v2/streamviewer/raw-search', dict(win, size=0, track_total_hits=True, query={'query_string': {'query': 'transaction_id:"zzz_nope_qqq"'}}))
    res['qa1_control_impossible_value'] = (o or {}).get('total')
    hits, after = [], None
    for _ in range(20):
        body = dict(win, size=500, track_total_hits=True, sort=[{'ingested_time': 'asc'}], query={'query_string': {'query': f'transaction_id:{run}*'}})
        if after:
            body['search_after'] = after
        c, o = api('POST', '/v2/streamviewer/raw-search', body, timeout=300)
        h = o.get('hits') if isinstance(o.get('hits'), list) else (o.get('hits') or {}).get('hits', [])
        if not h:
            break
        hits += [x.get('_source', x) for x in h]
        after = h[-1].get('sort')
        if len(h) < 500 or not after:
            break
    ids = collections.defaultdict(list)
    for h in hits:
        ids[h.get('transaction_id')].append(h.get('id'))
    res['qa1_events'] = len(hits)
    res['qa1_markers_found'] = len(ids)
    res['qa1_copies_per_marker'] = dict(collections.Counter(len(v) for v in ids.values()))
    # 2 metrics
    res['rule_metrics_since_send_minute'] = {r: metrics(r, start_min) for r in RULES}
    # 3 lane tables
    after_send = f"ingestion_time() > datetime({sent})"
    rows, err = la(WS, f"union withsource=T isfuzzy=true {', '.join(LANE_TABLES)} | where {after_send} | summarize n=count() by T")
    res['lane_table_rows_after_send'] = {r['T']: int(r['n']) for r in rows or []} if not err else err
    rows, err = la(WS, f"union withsource=T isfuzzy=true {', '.join(LANE_TABLES)} | where ingestion_time() between (datetime({sent}) - 30m .. datetime({sent})) | summarize n=count() by T")
    res['lane_table_rows_30min_before_send_control'] = {r['T']: int(r['n']) for r in rows or []} if not err else err
    rows, err = la(WS, f"union withsource=T isfuzzy=true CiscoUmbrellaWebTraffic_CL, CiscoUmbrellaDNS_CL, CiscoUmbrellaCloudFirewall_CL, OktaV2_CL, AWSVPCFlow, AWSCloudTrail | where {after_send} | summarize n=count() by T")
    # 4 keyed by Abstract id
    all_ids = {i: mk for mk, v in ids.items() for i in v}
    where = collections.defaultdict(set)
    if all_ids:
        lst = list(all_ids)
        for k in range(0, len(lst), 400):
            inl = ', '.join(f"'{i}'" for i in lst[k:k + 400])
            for kql in (f"AbstractEventLogs_CL | where {after_send} | extend k = tostring(column_ifexists('acs_id', '')) | where k in ({inl}) | project k, T = 'AbstractEventLogs_CL', R = tostring(split(_ResourceId, '/')[-1])",
                        f"union withsource=T isfuzzy=true {', '.join(ASIM)} | where {after_send} | extend k = tostring(AdditionalFields.AbstractEventId) | where k in ({inl}) | project k, T, R = ''",
                        f"SecurityEvent | where {after_send} | where EventOriginId in ({inl}) | project k = EventOriginId, T = 'SecurityEvent', R = ''"):
                rows, err = la(WS, kql)
                if err:
                    res.setdefault('query_errors', []).append(err[-300:])
                for r in rows or []:
                    where[r['k']].add(r['T'])
    by_route = collections.defaultdict(collections.Counter)
    multi = {}
    for mk, v in ids.items():
        m = man['events'].get(mk, {})
        t = sorted(set().union(*[where.get(i, set()) for i in v]))
        delivered = [i for i in v if where.get(i)]
        if len(t) > 1 or len(delivered) > 1:
            multi[mk] = {'tables': t, 'ids_delivered': delivered}
        by_route[m.get('expected_route')]['+'.join(t) or 'none (id-keyed tables)'] += 1
    res['id_keyed_landing_by_expected_route'] = {k: dict(v) for k, v in by_route.items()}
    res['in_more_than_one_table_or_delivered_twice'] = multi
    rows, err = la(WS, f"DCRLogErrors | where TimeGenerated > datetime({sent}) - 5m | summarize n=count() by Rule = tostring(split(_ResourceId, '/')[-1]), OperationName, Message = substring(Message, 0, 200)")
    res['dcrlogerrors_since_send'] = rows if not err else err
    json.dump(res, open(out, 'w'), indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != 'in_more_than_one_table_or_delivered_twice'}, indent=1))
    print('in more than one table or delivered twice:', len(multi))


if __name__ == '__main__':
    main()
