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
                        '--interval', 'PT1M', '--start-time', start,
                        '--end-time', dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),   # az defaults to start + 1 h
                        '--aggregation', 'Total', '-o', 'json'], capture_output=True, text=True)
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
    # The raw-search hits carry no sort values, so search_after never pages (measured 11-30: page 2 == page 1). Read one
    # token at a time, each under the page size, and refuse a slice whose total exceeds what came back.
    # type:finding is excluded: QA1 rules write findings that copy the event's transaction_id ("New Rule" fires on every
    # event), and counting them made each marker look stored 2-7 times (measured 11-30: 914 such findings for j3f1).
    hits, truncated = [], []
    for tok in sorted({m['token'] for m in man['events'].values()}):
        body = dict(win, size=1000, track_total_hits=True, query={'query_string': {'query': f'transaction_id:{run}-{tok}-* AND NOT type:finding'}})
        c, o = api('POST', '/v2/streamviewer/raw-search', body, timeout=300)
        h = o.get('hits') if isinstance(o.get('hits'), list) else (o.get('hits') or {}).get('hits', [])
        if c != 200 or ((o.get('total') or {}).get('value') or 0) > len(h):
            truncated.append({'token': tok, 'http': c, 'total': o.get('total'), 'returned': len(h)})
        hits += [x.get('_source', x) for x in h]
    res['qa1_truncated_slices'] = truncated
    ids = collections.defaultdict(list)
    for h in hits:
        ids[h.get('transaction_id')].append(h.get('id'))
    sent_findings = {k for k, m in man['events'].items() if m.get('type') == 'finding'}
    missing = sorted(k for k in man['events'] if k not in ids)
    res['qa1_events'] = len(hits)
    res['qa1_markers_sent'] = len(man['events'])
    res['qa1_markers_found'] = len(ids)
    res['qa1_markers_missing'] = len(missing)
    res['qa1_missing_by_token_and_type'] = dict(collections.Counter(f"{man['events'][k]['token']}/{man['events'][k].get('type')}" for k in missing))
    res['qa1_missing_are_exactly_the_posted_findings'] = set(missing) == sent_findings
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
    fdr_uid = collections.defaultdict(list)   # FDR raw record id -> markers (several captures share one id)
    for mk, m in man['events'].items():
        if m.get('token') == 'fdr' and m.get('original'):
            try:
                fdr_uid[str(json.loads(m['original']).get('id'))].append(mk)
            except ValueError:
                pass
    fdr_rows = collections.Counter()
    nrows = collections.Counter()   # rows per marker keyed by Abstract id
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
                    where[all_ids.get(r['k'], r['k'])].add(r['T'])
                    nrows[all_ids.get(r['k'], r['k'])] += 1
    # FDR rows from the endpoint rule: Microsoft's transforms keep EventOriginalUid = the FDR record "id" and carry no
    # AbstractEventId (the main rule's ASIM rows do), so key them on the raw id and only where AbstractEventId is empty.
    if fdr_uid:
        inl = ', '.join(f"'{u}'" for u in fdr_uid)
        rows, err = la(WS, f"union withsource=T isfuzzy=true {', '.join(ASIM)} | where {after_send} | where isempty(tostring(AdditionalFields.AbstractEventId)) | where EventOriginalUid in ({inl}) | summarize n=count() by k = EventOriginalUid, T")
        if err:
            res.setdefault('query_errors', []).append(err[-300:])
        for r in rows or []:
            fdr_rows[(r['k'], r['T'])] += int(r['n'])
            if len(fdr_uid[r['k']]) == 1:   # a raw id shared by several captures cannot be attributed to one marker;
                where[fdr_uid[r['k']][0]].add(r['T'])   # those are checked as rows-per-id <= markers-per-id below
        per_uid, per_table = collections.Counter(), collections.Counter()
        for (k, t), n in fdr_rows.items():
            per_uid[k] += n
            per_table[t] += n
        over = {u: [n, len(fdr_uid[u])] for u, n in per_uid.items() if n > len(fdr_uid[u])}
        res['fdr_raw_ids_with_more_rows_than_markers'] = over
        res['fdr_rows_keyed_by_EventOriginalUid'] = {'rows': sum(fdr_rows.values()), 'distinct_raw_ids': len({k for k, _ in fdr_rows}),
                                                     'markers': sum(len(v) for v in fdr_uid.values()), 'distinct_raw_ids_sent': len(fdr_uid),
                                                     'by_table': dict(per_table)}
    by_route = collections.defaultdict(collections.Counter)
    multi = {}
    for mk, v in ids.items():
        m = man['events'].get(mk, {})
        t = sorted(where.get(mk, set()))
        if len(t) > 1 or nrows[mk] > 1 or len(v) > 1:
            multi[mk] = {'tables': t, 'rows_keyed_by_abstract_id': nrows[mk], 'qa1_copies': len(v)}
        by_route[m.get('expected_route')]['+'.join(t) or 'none (id-keyed tables)'] += 1
    res['id_keyed_landing_by_expected_route'] = {k: dict(v) for k, v in by_route.items()}
    res['in_more_than_one_table_or_delivered_twice'] = multi
    rows, err = la(WS, f"DCRLogErrors | where TimeGenerated > datetime({sent}) - 5m | summarize n=count() by Rule = tostring(split(_ResourceId, '/')[-1]), OperationName, Message = substring(Message, 0, 200)")
    res['dcrlogerrors_since_send'] = rows if not err else err
    json.dump(res, open(out, 'w'), indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != 'in_more_than_one_table_or_delivered_twice'}, indent=1))
    print('in more than one table or delivered twice:', len(multi))
    allow = '--expect-findings-dropped' in sys.argv
    gap = res['qa1_markers_missing'] - (len(sent_findings) if allow and res['qa1_missing_are_exactly_the_posted_findings'] else 0)
    if truncated or gap:
        print(f"INCOMPLETE: {res['qa1_markers_missing']} of {res['qa1_markers_sent']} markers not found in QA1 "
              f"({res['qa1_missing_by_token_and_type']}), truncated slices {len(truncated)}; the duplicate check covers only found markers.")
        sys.exit(1)


if __name__ == '__main__':
    main()
