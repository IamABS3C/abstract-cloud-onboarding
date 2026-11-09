"""Runs every query in queries.kql (sections A, B and the C commands) and every query in the workbook against a real
workspace, read-only, and reports pass/fail with row counts. Needs `az login`.

    python3 -I run_live.py <subscriptionId> <resourceGroup> <workspaceName> [outFile]

A query passes when Azure accepts it and returns a result set (zero rows is still a pass: it proves the KQL is valid
against that workspace's schema). Log Analytics "Failed to resolve table" is reported as table-absent, not a failure,
because the kit treats it the same way.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
sub, rg, ws = sys.argv[1:4]
out_file = sys.argv[4] if len(sys.argv) > 4 else os.path.join(HERE, 'live-run', 'query-results.json')
WS_ID = f'/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.OperationalInsights/workspaces/{ws}'


def az(args, body=None):
    cmd = ['az'] + args + (['--body', json.dumps(body)] if body is not None else []) + ['-o', 'json']
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr.strip()


cust_id = json.loads(az(['rest', '--method', 'get', '--url', f'https://management.azure.com{WS_ID}?api-version=2025-07-01'])[1])['properties']['customerId']


def run_la(kql):
    rc, so, se = az(['rest', '--method', 'post', '--resource', 'https://api.loganalytics.io', '--url', f'https://api.loganalytics.io/v1/workspaces/{cust_id}/query'],
                    {'query': kql, 'timespan': 'P32D'})
    if rc:
        return ('table-absent' if 'Failed to resolve table' in se else 'FAIL'), 0, se[-400:]
    t = json.loads(so)['tables'][0]
    return 'pass', len(t['rows']), ','.join(c['name'] for c in t['columns'])


def run_arg(kql):
    rc, so, se = az(['rest', '--method', 'post', '--url', 'https://management.azure.com/providers/Microsoft.ResourceGraph/resources?api-version=2022-10-01'],
                    {'subscriptions': [sub], 'query': kql, 'options': {'$top': 1000}})
    if rc:
        return 'FAIL', 0, se[-400:]
    d = json.loads(so)
    data = d.get('data')
    rows = data.get('rows') if isinstance(data, dict) else data or []
    cols = [c['name'] for c in data.get('columns', [])] if isinstance(data, dict) else sorted(rows[0]) if rows else []
    return 'pass', d.get('totalRecords', len(rows)), ','.join(cols)


results = []
text = open(os.path.join(KIT, 'queries.kql'), encoding='utf-8').read()
for m in re.finditer(r'^// @query (\S+) (\S+) engine=(\w+)\n(.*?)^// @end', text, re.S | re.M):
    qid, name, engine, body = m.groups()
    kql = '\n'.join(l for l in body.splitlines() if not l.lstrip().startswith('//')).strip()
    st, n, info = (run_la if engine == 'la' else run_arg)(kql)
    results.append(dict(source='queries.kql', id=qid, name=name, engine=engine, status=st, rows=n, info=info))

# Section C: the az commands, with placeholders filled in. GET reads and the core table-list command only.
for line in text.splitlines():
    m = re.match(r'^//\s+(az (rest --method get|monitor log-analytics workspace table list) .*)$', line)
    if not m:
        continue
    cmd = m.group(1).replace('<sub>', sub).replace('<rg>', rg).replace('<ws>', ws)
    args = [a.strip('"') for a in re.findall(r'"[^"]*"|\S+', cmd)][1:]
    args = [a for a in args if a not in ('-o', 'json')]
    rc, so, se = az(args)
    n = 0
    if not rc:
        d = json.loads(so or 'null')
        n = len(d.get('value', [])) if isinstance(d, dict) and 'value' in d else len(d) if isinstance(d, list) else 1
    results.append(dict(source='queries.kql', id='C', name=re.sub(r'.*/providers/|\?.*', '', cmd)[:90], engine='arm', status='FAIL' if rc else 'pass', rows=n, info=se[-300:] if rc else ''))

wb = json.load(open(os.path.join(KIT, 'Sentinel-Inventory-Workbook.json'), encoding='utf-8'))


def walk(items):
    for it in items:
        c = it.get('content', {})
        if it['type'] == 9:
            for p in c.get('parameters', []):
                if p.get('query'):
                    yield f"param {p['name']}", p.get('queryType'), p['query']
        if it['type'] == 3:
            yield it.get('name'), c.get('queryType'), c.get('query', '')
        if it['type'] == 12:
            yield from walk(c.get('items', []))


for name, qtype, kql in walk(wb['items']):
    kql = kql.replace('{Subscription}', f"'{sub}'")
    st, n, info = run_la(kql) if qtype == 0 else run_arg(kql)
    results.append(dict(source='workbook', id=name, name=name, engine='la' if qtype == 0 else 'arg', status=st, rows=n, info=info))

os.makedirs(os.path.dirname(out_file), exist_ok=True)
json.dump(results, open(out_file, 'w'), indent=1)
bad = [r for r in results if r['status'] == 'FAIL']
for r in results:
    print(f"{r['status']:12} {r['source']:12} {r['engine']:4} {r['id']:6} {r['name'][:60]:60} rows={r['rows']}" + (f"  {r['info'][:200]}" if r['status'] != 'pass' else ''))
print(f"\n{len(results) - len(bad)}/{len(results)} ran without error; {len(bad)} failed")
sys.exit(1 if bad else 0)
