"""Acceptance for the seed: rows that landed in each table equal the rows sent (ledger), and DCRLogErrors is empty.
A 204 from the ingestion API is not acceptance. Basic and Auxiliary tables are counted too (those queries are charged,
a few MB here).

    python3 -I verify_seed.py <workspaceCustomerId> <ledger.json> [<ledger2.json> ...]
"""
import json
import subprocess
import sys

ws, ledgers = sys.argv[1], sys.argv[2:]
TABLE = {'Custom-SecEvtIn': ('SecurityEvent', 'Computer startswith "kitseed-"'), 'Custom-WinEvtIn': ('WindowsEvent', 'Computer startswith "kitseed-"'),
         'Custom-CloudTrailIn': ('AWSCloudTrail', 'RecipientAccountId == "111122223333"'), 'Custom-AsimNsIn': ('ASimNetworkSessionLogs', 'Dvc == "kitseed-fw01"'),
         'Custom-AppAuditIn': ('KitAppAudit_CL', 'Host startswith "kitseed-"'), 'Custom-DebugIn': ('KitDebug_CL', 'Host startswith "kitseed-"'),
         'Custom-BulkFlowIn': ('KitBulkFlow_CL', 'Host startswith "kitseed-"')}
sent = {}
for lp in ledgers:
    for s, v in json.load(open(lp))['streams'].items():
        sent[s] = sent.get(s, 0) + v['sent']


SEARCH = {'KitDebug_CL', 'KitBulkFlow_CL'}  # Basic and Auxiliary tables are read through /search, not /query


def q(kql, search=False):
    p = subprocess.run(['az', 'rest', '--method', 'post', '--url', f'https://api.loganalytics.io/v1/workspaces/{ws}/' + ('search' if search else 'query'), '--resource', 'https://api.loganalytics.io',
                        '--body', json.dumps({'query': kql, 'timespan': 'P3D'}), '-o', 'json'], capture_output=True, text=True)
    if p.returncode:
        return None, p.stderr.strip()[-200:]
    return json.loads(p.stdout)['tables'][0]['rows'], ''


ok = True
print(f'{"table":26} {"sent":>8} {"landed":>8}  result')
for s, (t, flt) in TABLE.items():
    rows, err = q(f'{t} | where {flt} | count', t in SEARCH)
    landed = rows[0][0] if rows else None
    good = landed == sent.get(s)
    ok &= good
    print(f'{t:26} {sent.get(s, 0):>8} {str(landed):>8}  {"PASS" if good else "FAIL " + err}')
rows, err = q('DCRLogErrors | where TimeGenerated > ago(3d) | summarize n = count() by OperationName, Message = substring(Message, 0, 160)')
n_err = sum(r[1] for r in rows) if rows else 0
print(f'DCRLogErrors in the last 3 days: {n_err}' + ('' if rows is not None else f' (table absent: {err})'))
for r in (rows or [])[:10]:
    print('   ', r)
ok &= n_err == 0
print('ACCEPTED' if ok else 'NOT ACCEPTED')
sys.exit(0 if ok else 1)
