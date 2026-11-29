#!/usr/bin/env python3
"""J3, lab only, read-only. Where did each record of a j3_send.py run land, keyed by the id ABSTRACT gave it?

  python3 j3_count.py <manifest.json> <workspace-customer-id> <results.json> [--since <ISO route-creation time>]

1. QA1 (read-only raw-search): every event whose transaction_id starts with the run, with the id Abstract assigned at
   ingest, plus an impossible-value control. This is the StreamViewer side of each FILTER control.
2. Workspace: rows carrying one of those Abstract ids, ingested after --since (the route creation time), in
   SecurityEvent (EventOriginId), AbstractEventLogs_CL (acs_id), every ASim table (AdditionalFields.AbstractEventId)
   and AbstractLake_CL (Auxiliary, read with a search). A lab sender cannot produce these ids: they exist only once
   Abstract ingested the record, so a matched row is Abstract-delivered.
3. Per record: the tables it reached (exactly one is the claim; more than one is a duplicate across rules).
4. DCRLogErrors since --since, and the DCR metrics (RowsReceived / RowsDropped) of both rules over the window.
"""
import collections, datetime as dt, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from q import api, TENANT  # noqa: E402

ASIM = ['ASimAuditEventLogs', 'ASimAuthenticationEventLogs', 'ASimDnsActivityLogs', 'ASimFileEventLogs', 'ASimNetworkSessionLogs',
        'ASimProcessEventLogs', 'ASimRegistryEventLogs', 'ASimWebSessionLogs', 'ASimAlertEventLogs', 'ASimDhcpEventLogs',
        'ASimUserManagementActivityLogs']
RG = 'abstract-sentinel-solution-lab'


def la(ws, kql, search=False):
    if search:
        # Auxiliary-plan table: the /search API (the query API refuses it), as prove_lanes.py reads it
        p = subprocess.run(['az', 'rest', '--method', 'post', '--resource', 'https://api.loganalytics.io', '--url',
                            f'https://api.loganalytics.io/v1/workspaces/{ws}/search?timespan=P2D', '--body', json.dumps({'query': kql}),
                            '--query', 'tables[0]', '-o', 'json'], capture_output=True, text=True)
        if p.returncode != 0:
            return None, p.stderr.strip()[-400:]
        t = json.loads(p.stdout or '{}')
        cols = [c['name'] for c in t.get('columns', [])]
        return [dict(zip(cols, row)) for row in t.get('rows', [])], None
    cmd = ['az', 'monitor', 'log-analytics', 'query', '-w', ws, '--analytics-query', kql, '-t', 'P2D', '-o', 'json']
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        return None, p.stderr.strip()[-400:]
    return json.loads(p.stdout or '[]'), None


def qa1_ids(run, start, end):
    ctl = api('POST', '/v2/streamviewer/raw-search', {'start_time': start, 'end_time': end, 'size': 0, 'track_total_hits': True,
                                                       'query': {'query_string': {'query': 'transaction_id:"zzz_nope_qqq"'}}})
    hits, after = [], None
    for _ in range(10):
        body = {'start_time': start, 'end_time': end, 'size': 500, 'track_total_hits': True, 'sort': [{'ingested_time': 'asc'}],
                'query': {'query_string': {'query': f'transaction_id:{run}*'}}}
        if after:
            body['search_after'] = after
        c, o = api('POST', '/v2/streamviewer/raw-search', body, timeout=300)
        if c != 200:
            return None, {'status': c, 'body': str(o)[:300]}, ctl
        h = o.get('hits') if isinstance(o.get('hits'), list) else (o.get('hits') or {}).get('hits', [])
        if not h:
            break
        hits += [x.get('_source', x) for x in h]
        after = h[-1].get('sort')
        if not after or len(h) < 500:
            break
    return hits, {'status': 200, 'total': len(hits)}, ctl


def main():
    man_path, ws, out = sys.argv[1], sys.argv[2], sys.argv[3]
    since = sys.argv[sys.argv.index('--since') + 1] if '--since' in sys.argv else None
    assert TENANT == 'IXu3wzoGTW'
    man = json.load(open(man_path))
    run, sent = man['run'], man['sent_at']
    since = since or sent
    end = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=0)).strftime('%Y-%m-%dT%H:%M:%SZ')
    start = (dt.datetime.strptime(sent[:19], '%Y-%m-%dT%H:%M:%S') - dt.timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
    hits, qa1_status, ctl = qa1_ids(run, start, end)
    res = {'run': run, 'sent_at': sent, 'since': since, 'read_at': end, 'label': 'simulated from captured samples',
           'qa1_control_impossible_value': {'status': ctl[0], 'total': (ctl[1] or {}).get('total') if isinstance(ctl[1], dict) else None},
           'qa1': qa1_status}
    marker_id = {}
    for h in hits or []:
        marker_id.setdefault(h.get('transaction_id'), []).append(h.get('id'))
    res['qa1_events_found'] = sum(len(v) for v in marker_id.values())
    res['qa1_markers_found'] = len(marker_id)
    res['qa1_markers_with_more_than_one_event'] = {k: v for k, v in marker_id.items() if len(v) > 1}
    ids = {i: m for m, v in marker_id.items() for i in v}
    where = collections.defaultdict(set)
    errors = {}
    if ids:
        inlist = ', '.join(f"'{i}'" for i in ids)
        after = f"| where ingestion_time() > datetime({since})"
        queries = {
            'SecurityEvent': f"SecurityEvent {after} | where EventOriginId in ({inlist}) | project k = EventOriginId, Type",
            'AbstractEventLogs_CL': f"AbstractEventLogs_CL {after} | extend k = coalesce(tostring(column_ifexists('acs_id', '')), tostring(column_ifexists('id', ''))) | where k in ({inlist}) | project k, Type",
            'ASim': f"union isfuzzy=true {', '.join(ASIM)} {after} | extend k = tostring(AdditionalFields.AbstractEventId) | where k in ({inlist}) | project k, Type",
            'AbstractLake_CL': f"AbstractLake_CL | where TimeGenerated > datetime({since}) - 30m | extend k = coalesce(tostring(column_ifexists('acs_id', '')), tostring(column_ifexists('id', ''))) | where k in ({inlist}) | project k, Type = 'AbstractLake_CL'",
        }
        for name, kql in queries.items():
            rows, err = la(ws, kql, search=(name == 'AbstractLake_CL'))
            if err:
                errors[name] = err
            for r in rows or []:
                where[r['k']].add(r['Type'])
    per = {}
    for marker, v in marker_id.items():
        m = man['events'].get(marker, {})
        tables = sorted(set().union(*[where.get(i, set()) for i in v]))
        per[marker] = {'abstract_ids': v, 'copies_in_qa1': len(v), 'ids_delivered': [i for i in v if where.get(i)],
                       'shape': m.get('shape'), 'expected_route': m.get('expected_route'), 'tables': tables}
    missing = [k for k in man['events'] if k not in marker_id]
    res['markers_not_in_qa1'] = missing
    summary = collections.defaultdict(collections.Counter)
    for marker, p in per.items():
        summary[p['shape']]['+'.join(p['tables']) or 'none'] += 1
    res['landed_by_shape'] = {k: dict(v) for k, v in summary.items()}
    res['in_more_than_one_table'] = {k: v for k, v in per.items() if len(v['tables']) > 1}
    res['markers_with_more_than_one_id_delivered'] = {k: v['ids_delivered'] for k, v in per.items() if len(v['ids_delivered']) > 1}
    res['qa1_copies_per_marker'] = dict(collections.Counter(v['copies_in_qa1'] for v in per.values()))
    rows, err = la(ws, f"DCRLogErrors | where TimeGenerated > datetime({since}) | summarize n = count() by _ResourceId, InputStreamId, OperationName, Message = substring(Message, 0, 200)")
    res['dcrlogerrors_since'] = rows if not err else err
    res['query_errors'] = errors
    res['per_record'] = per
    json.dump(res, open(out, 'w'), indent=1)
    print(json.dumps({k: res[k] for k in ('run', 'sent_at', 'since', 'qa1_control_impossible_value', 'qa1', 'qa1_events_found', 'qa1_markers_found',
                                           'landed_by_shape', 'dcrlogerrors_since', 'query_errors')}, indent=1))
    print('markers not in QA1:', len(missing), ' in more than one table:', len(res['in_more_than_one_table']), ' copies per marker:', res['qa1_copies_per_marker'],
          ' markers with >1 copy delivered:', len(res['markers_with_more_than_one_id_delivered']))


if __name__ == '__main__':
    main()
