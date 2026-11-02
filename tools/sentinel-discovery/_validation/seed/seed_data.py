"""Lab only. Sends realistic synthetic events through the seed DCR (seed-infra.json) so every kit area has data.
Every host, account and device is prefixed kitseed- so seeded rows are never mistaken for real ones. TimeGenerated is
spread across today (UTC), which is the window the kit's table profile reads on the day after.

    python3 -I seed_data.py <logsIngestionEndpoint> <dcrImmutableId> <ledger.json> [--scale 1.0]
        [--prefix kitseed] [--aws-account 111122223333] [--window-minutes N] [--msi] [--append]

Continuous mode (the collector VM's cron): --prefix kitcont --aws-account 444455556666 --window-minutes 15 --msi --append
spreads each cycle across the last N minutes, takes the token from the VM's managed identity, and appends one ledger line
per cycle (JSON Lines) so verify_continuous.py can compare each cycle with what landed.

Auth: `az account get-access-token --resource https://monitor.azure.com` (the person running it needs Monitoring
Metrics Publisher on the DCR). The token is kept in memory and never printed. Writes a ledger of rows sent per stream;
verify_seed.py compares it with what landed.
"""
import datetime as dt
import json
import random
import subprocess
import sys
import time
import urllib.error
import urllib.request

endpoint, dcr, ledger_path = sys.argv[1:4]
arg = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
scale = float(arg('--scale', 1.0))
PFX = arg('--prefix', 'kitseed')
ACCT = arg('--aws-account', '111122223333')
WINDOW = int(arg('--window-minutes', 0))
rnd = random.Random()
now = dt.datetime.now(dt.timezone.utc)
day0 = now - dt.timedelta(minutes=WINDOW) if WINDOW else now.replace(hour=0, minute=0, second=0, microsecond=0)
span = max(60, int((now - day0).total_seconds()) - (30 if WINDOW else 300))


def ts():
    return (day0 + dt.timedelta(seconds=rnd.randrange(span), microseconds=rnd.randrange(10**6))).strftime('%Y-%m-%dT%H:%M:%S.%fZ')


def pick(weighted):
    r = rnd.random() * sum(w for _, w in weighted)
    for v, w in weighted:
        r -= w
        if r <= 0:
            return v
    return weighted[-1][0]


# Documentation address ranges (RFC 5737 / RFC 1918) and AWS's documentation account id: synthetic by construction.
EXT = [f'203.0.113.{i}' for i in range(10, 40)] + [f'198.51.100.{i}' for i in range(5, 25)]
INT = [f'10.20.{a}.{b}' for a in range(1, 6) for b in range(10, 60)]
USERS = [f'{PFX}-{n}' for n in ('alice', 'bob', 'carol', 'dave', 'erin', 'frank', 'svc-backup', 'svc-sql', 'admin')]
WIN = [f'{PFX}-{h}' for h in ('dc01', 'dc02', 'fs01', 'sql01')] + [f'{PFX}-wks{i:02d}' for i in range(1, 13)]


def security_event():
    eid, act = pick([((4624, '4624 - An account was successfully logged on.'), 45), ((4625, '4625 - An account failed to log on.'), 8),
                     ((4688, '4688 - A new process has been created.'), 25), ((4634, '4634 - An account was logged off.'), 10),
                     ((4672, '4672 - Special privileges assigned to new logon.'), 5), ((5156, '5156 - The Windows Filtering Platform has permitted a connection.'), 7)])
    u = rnd.choice(USERS)
    proc = rnd.choice([r'C:\Windows\System32\svchost.exe', r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe', r'C:\Windows\explorer.exe', r'C:\Windows\System32\cmd.exe'])
    return {'TimeGenerated': ts(), 'Computer': rnd.choice(WIN), 'EventID': eid, 'Activity': act, 'Account': f'{PFX.upper()}\\{u}', 'AccountType': 'User',
            'LogonType': rnd.choice([2, 3, 3, 3, 10]) if eid in (4624, 4625) else None, 'IpAddress': rnd.choice(EXT if eid == 4625 else INT),
            'Channel': 'Security', 'EventSourceName': 'Microsoft-Windows-Security-Auditing', 'TargetUserName': u, 'SubjectUserName': u,
            'Process': proc if eid == 4688 else None, 'CommandLine': (proc + ' -NoProfile') if eid == 4688 else None, 'Level': '8' if eid != 4625 else '16'}


def windows_event():
    eid = pick([(1, 40), (3, 35), (11, 20), (22, 5)])
    return {'TimeGenerated': ts(), 'Computer': rnd.choice(WIN), 'EventID': eid, 'Channel': 'Microsoft-Windows-Sysmon/Operational',
            'Provider': 'Microsoft-Windows-Sysmon', 'EventLevelName': 'Information', 'EventLevel': 4}


CT = [('signin.amazonaws.com', 'ConsoleLogin', 4), ('s3.amazonaws.com', 'GetObject', 30), ('s3.amazonaws.com', 'PutObject', 10),
      ('ec2.amazonaws.com', 'DescribeInstances', 20), ('iam.amazonaws.com', 'ListUsers', 5), ('iam.amazonaws.com', 'CreateAccessKey', 1),
      ('sts.amazonaws.com', 'AssumeRole', 20), ('kms.amazonaws.com', 'Decrypt', 10)]


def cloudtrail():
    src, name = pick([((s, n), w) for s, n, w in CT])
    fail = name == 'ConsoleLogin' and rnd.random() < 0.3
    u = rnd.choice(USERS)
    return {'TimeGenerated': ts(), 'EventSource': src, 'EventName': name, 'AWSRegion': rnd.choice(['us-east-1', 'us-west-2', 'eu-west-1']),
            'SourceIpAddress': rnd.choice(EXT), 'UserIdentityType': 'IAMUser', 'UserIdentityArn': f'arn:aws:iam::{ACCT}:user/{u}',
            'ErrorCode': 'Failed authentication' if fail else None, 'ReadOnly': name.startswith(('Get', 'Describe', 'List')),
            'RecipientAccountId': ACCT, 'UserAgent': rnd.choice(['aws-cli/2.17.0', 'console.amazonaws.com', 'Boto3/1.34']),
            'EventTypeName': 'AwsConsoleSignIn' if name == 'ConsoleLogin' else 'AwsApiCall', 'ManagementEvent': not name.endswith('Object')}


def asim_ns():
    t = ts()
    deny = rnd.random() < 0.18
    return {'TimeGenerated': t, 'EventCount': 1, 'EventStartTime': t, 'EventEndTime': t, 'EventType': 'NetworkSession',
            'EventResult': 'Failure' if deny else 'Success', 'EventProduct': 'Synthetic Firewall', 'EventVendor': 'Abstract Kit Seed',
            'EventSchemaVersion': '0.2.6', 'Dvc': f'{PFX}-fw01', 'DvcAction': 'Deny' if deny else 'Allow', 'SrcIpAddr': rnd.choice(INT),
            'DstIpAddr': rnd.choice(EXT + INT), 'DstPortNumber': rnd.choice([443, 443, 443, 80, 53, 22, 3389, 445]), 'SrcPortNumber': rnd.randrange(1024, 65535),
            'NetworkProtocol': rnd.choice(['TCP', 'TCP', 'UDP']), 'EventSeverity': 'Low' if deny else 'Informational',
            'NetworkDirection': rnd.choice(['Outbound', 'Inbound', 'Local']), 'EventOriginalType': 'traffic'}


def custom(kind):
    def f():
        u = rnd.choice(USERS)
        act = rnd.choice({'app': ['login', 'export', 'role-change', 'download'], 'debug': ['trace', 'gc', 'cache-miss', 'retry'], 'bulk': ['flow']}[kind])
        return {'TimeGenerated': ts(), 'Host': f'{PFX}-app{rnd.randrange(1, 4)}', 'UserName': u, 'Action': act,
                'Result': rnd.choice(['success', 'success', 'success', 'failure']), 'SrcIp': rnd.choice(INT + EXT), 'Bytes': rnd.randrange(200, 90000),
                'Message': f'{PFX} {kind} event {act} by {u}'}
    return f


PLAN = [('Custom-SecEvtIn', security_event, 20000), ('Custom-WinEvtIn', windows_event, 5000), ('Custom-CloudTrailIn', cloudtrail, 8000),
        ('Custom-AsimNsIn', asim_ns, 6000), ('Custom-AppAuditIn', custom('app'), 3000), ('Custom-DebugIn', custom('debug'), 5000),
        ('Custom-BulkFlowIn', custom('bulk'), 30000)]

if '--msi' in sys.argv:  # the VM's managed identity, from the instance metadata service
    req = urllib.request.Request('http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=https://monitor.azure.com', headers={'Metadata': 'true'})
    token = json.load(urllib.request.urlopen(req, timeout=30))['access_token']
else:
    token = subprocess.run(['az', 'account', 'get-access-token', '--resource', 'https://monitor.azure.com', '--query', 'accessToken', '-o', 'tsv'],
                           capture_output=True, text=True, check=True).stdout.strip()


def post(stream, rows):
    url = f'{endpoint}/dataCollectionRules/{dcr}/streams/{stream}?api-version=2023-01-01'
    body = json.dumps([{k: v for k, v in r.items() if v is not None} for r in rows]).encode()
    for attempt in range(40):
        req = urllib.request.Request(url, data=body, method='POST', headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status
        except urllib.error.HTTPError as e:
            if e.code in (403, 429, 500, 503) and attempt < 39:  # 403 while the role assignment propagates
                time.sleep(15)
                continue
            raise SystemExit(f'{stream}: HTTP {e.code} {e.read()[:300]!r}')


ledger = {'startedUtc': now.isoformat(), 'prefix': PFX, 'window': [day0.isoformat(), (day0 + dt.timedelta(seconds=span)).isoformat()], 'scale': scale, 'streams': {}}
for stream, gen, n in PLAN:
    n = int(n * scale)
    rows = [gen() for _ in range(n)]
    for i in range(0, n, 500):
        post(stream, rows[i:i + 500])
    ledger['streams'][stream] = {'sent': n}
    if '--append' not in sys.argv:
        print(f'{stream:22} sent {n}')
ledger['finishedUtc'] = dt.datetime.now(dt.timezone.utc).isoformat()
if '--append' in sys.argv:
    with open(ledger_path, 'a') as f:
        f.write(json.dumps(ledger) + '\n')
else:
    json.dump(ledger, open(ledger_path, 'w'), indent=1)
