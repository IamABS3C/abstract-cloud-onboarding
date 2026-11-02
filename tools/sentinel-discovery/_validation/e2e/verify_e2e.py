"""End-to-end acceptance for Abstract -> Sentinel (lab only). For the kit feed (vendor "Abstract Kit Feed"):
  1. every sent event is in AbstractEventLogs_CL (the catch-all),
  2. each schema's events are in its ASim*Logs table,
  3. Microsoft's built-in parser for that schema (_Im_<Schema>) returns them with no workspace parser installed,
  4. DCRLogErrors is empty,
and reports the duplicate storage (rows in both the catch-all and an ASim table) that the catch-all exclusion removes.

    python3 -I verify_e2e.py <workspaceCustomerId> <feed-ledger.jsonl> [--since 2026-11-02T10:30:00Z] [--excluded] [--lake AbstractLake_CL]

--lake <Table_CL>: a lake route takes the "Lake" events (event.category flow): they must be in that table (read through
the /search endpoint, as Auxiliary tables require) and not in the catch-all.
--excluded: the template ran with excludeAsimFromAbstractTable=true, so a schema event must be in its ASim table and NOT
in the catch-all (stored once); catch-all-only events must still be in the catch-all.
"""
import json
import subprocess
import sys

ws, ledger_path = sys.argv[1:3]
since = sys.argv[sys.argv.index('--since') + 1] if '--since' in sys.argv else None
excluded = '--excluded' in sys.argv
lake_table = sys.argv[sys.argv.index('--lake') + 1] if '--lake' in sys.argv else None
L = [json.loads(l) for l in open(ledger_path) if l.strip()]
if since:
    L = [x for x in L if x['sentUtc'] >= since]
sent = {}
for x in L:
    for k, v in x['counts'].items():
        sent[k] = sent.get(k, 0) + v
start = min(x['sentUtc'] for x in L)[:19] + 'Z'
VENDORS = sorted({x.get('vendor', 'Abstract Kit Feed') for x in L})
VLIST = ', '.join("'" + v + "'" for v in VENDORS)
TABLES = {'Authentication': 'ASimAuthenticationEventLogs', 'NetworkSession': 'ASimNetworkSessionLogs', 'Dns': 'ASimDnsActivityLogs',
          'ProcessEvent': 'ASimProcessEventLogs', 'FileEvent': 'ASimFileEventLogs', 'RegistryEvent': 'ASimRegistryEventLogs',
          'WebSession': 'ASimWebSessionLogs', 'AuditEvent': 'ASimAuditEventLogs'}
PARSERS = {'Authentication': '_Im_Authentication', 'NetworkSession': '_Im_NetworkSession', 'Dns': '_Im_Dns', 'ProcessEvent': '_Im_ProcessEvent',
           'FileEvent': '_Im_FileEvent', 'RegistryEvent': '_Im_RegistryEvent', 'WebSession': '_Im_WebSession', 'AuditEvent': '_Im_AuditEvent'}


def q(kql, search=False):
    p = subprocess.run(['az', 'rest', '--method', 'post', '--url', f'https://api.loganalytics.io/v1/workspaces/{ws}/' + ('search' if search else 'query'), '--resource',
                        'https://api.loganalytics.io', '--body', json.dumps({'query': kql, 'timespan': 'P2D'}), '-o', 'json'], capture_output=True, text=True)
    if p.returncode:
        return None, p.stderr.strip()[-240:]
    return json.loads(p.stdout)['tables'][0]['rows'], ''


T = f"datetime({start})"
rows, err = q(f"AbstractEventLogs_CL | where TimeGenerated >= {T} - 10m and tostring(vendor) in ({VLIST}) | summarize n = dcount(acs_id) by p = tostring(product)")
catch = {r[0]: r[1] for r in rows or []}
print(f"{'schema':16} {'sent':>6} {'catch-all':>10} {'ASim table':>11} {'_Im_ parser':>12}")
ok = True
for k in sent:
    t_rows = p_rows = '-'
    if k in TABLES:
        r, e = q(f"{TABLES[k]} | where TimeGenerated >= {T} - 10m and EventVendor in ({VLIST}) | count")
        t_rows = r[0][0] if r else 'ERR ' + e
        r, e = q(f"{PARSERS[k]} | where TimeGenerated >= {T} - 10m and EventVendor in ({VLIST}) | count")
        p_rows = r[0][0] if r else 'ERR ' + e
        ok &= t_rows == sent[k] and p_rows == sent[k]
    if k == 'Lake':
        if lake_table:
            r, e = q(f"{lake_table} | where TimeGenerated >= {T} - 10m and tostring(vendor) in ({VLIST}) | count", search=True)
            t_rows = r[0][0] if r else 'ERR ' + e
            ok &= t_rows == sent[k] and catch.get(k, 0) == 0
        else:
            ok &= catch.get(k, 0) == sent[k]
    else:
        ok &= catch.get(k, 0) == (0 if excluded and k in TABLES else sent[k])
    print(f"{k:16} {sent[k]:>6} {catch.get(k, 0):>10} {str(t_rows):>11} {str(p_rows):>12}")
r, e = q("DCRLogErrors | where TimeGenerated > ago(1d) | summarize n = count() by Message = substring(Message, 0, 180)")
nerr = sum(x[1] for x in r) if r else 0
print('DCRLogErrors (1 day):', nerr if r is not None else 'table absent: ' + e)
for x in (r or [])[:5]:
    print('   ', x)
dup = sum(min(catch.get(k, 0), v) for k, v in sent.items() if k in TABLES)
print(f'Stored twice (in the catch-all and an ASim table): {dup} of {sum(sent.values())} events' + (' (exclusion on: expected 0)' if excluded else '; the catch-all exclusion removes these.'))
ok &= nerr == 0
print('ACCEPTED' if ok else 'NOT ACCEPTED')
sys.exit(0 if ok else 1)
