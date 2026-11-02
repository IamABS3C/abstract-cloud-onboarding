"""Lab only. Sends synthetic events in the Abstract Common Schema (flat dotted keys, which the collector's parser turns into
an ACS event) to a QA1 HTTP collector, so the whole path runs: Abstract -> Sentinel destination -> DCR -> ASIM tables.
Each event carries vendor "Abstract Kit Feed" and product = the ASIM schema it should land in ("CatchAll" = the Abstract table only, "Lake" = event.category flow, for a lake route), so the
verifier can compare sent counts per schema with rows in each ASim*Logs table and in AbstractEventLogs_CL.

    python3 -I abstract_feed.py <collector.secret.json> <ledger.jsonl> [--per-schema 20]
"""
import datetime as dt
import json
import random
import sys
import urllib.request
import uuid

secret_path, ledger_path = sys.argv[1:3]
per = int(sys.argv[sys.argv.index('--per-schema') + 1]) if '--per-schema' in sys.argv else 20
cfg = json.load(open(secret_path))
rnd = random.Random()
now = dt.datetime.now(dt.timezone.utc)
BATCH = 'b' + now.strftime('%m%d%H%M%S')
VENDOR = 'Abstract Kit Feed ' + BATCH   # one vendor per batch, so a verifier counts exactly this batch (EventVendor in ASim)
USERS = ['kitfeed-alice', 'kitfeed-bob', 'kitfeed-carol', 'kitfeed-svc-deploy']
INT = [f'10.30.{a}.{b}' for a in range(1, 4) for b in range(10, 40)]
EXT = [f'203.0.113.{i}' for i in range(50, 90)]   # documentation range: synthetic by construction


def base(schema, category):
    return {'id': str(uuid.uuid4()), '@timestamp': (now - dt.timedelta(seconds=rnd.randrange(0, 240))).strftime('%Y-%m-%dT%H:%M:%S.%fZ'),
            'type': 'event', 'vendor': VENDOR, 'product': schema, 'event.category': category,
            'host.name': f'kitfeed-host{rnd.randrange(1, 6):02d}', 'event.outcome': rnd.choice(['success', 'success', 'failure'])}


def auth():
    e = base('Authentication', 'authentication')
    e.update({'action': rnd.choice(['login', 'logout', 'mfa_challenge']), 'user_name': rnd.choice(USERS), 'source_ipv4': rnd.choice(EXT)})
    return e


def network():
    e = base('NetworkSession', 'network')
    e.update({'action': rnd.choice(['allow', 'deny']), 'source_ipv4': rnd.choice(INT), 'dest_ipv4': rnd.choice(EXT), 'dest_port': rnd.choice([443, 80, 22, 3389]),
              'source_port': rnd.randrange(1024, 65000), 'network.transport': 'tcp', 'network.direction': 'outbound'})
    return e


def dns():
    e = base('Dns', 'network')
    e.update({'action': 'query', 'source_ipv4': rnd.choice(INT), 'dns.question.name': rnd.choice(['example.com', 'kitfeed.test', 'login.example.org']),
              'dns.question.type': 'A', 'dns.response_code': rnd.choice(['NOERROR', 'NOERROR', 'NXDOMAIN'])})
    return e


def process():
    e = base('ProcessEvent', 'process')
    e.update({'action': 'process_started', 'process.name': rnd.choice(['powershell.exe', 'cmd.exe', 'python3']), 'process.command_line': 'kitfeed --run',
              'process.pid': rnd.randrange(100, 9000), 'user_name': rnd.choice(USERS)})
    return e


def file():
    e = base('FileEvent', 'file')
    e.update({'action': rnd.choice(['file_created', 'file_modified', 'file_deleted']), 'file.path': f'/srv/kitfeed/data{rnd.randrange(1, 50)}.csv',
              'file.name': 'data.csv', 'user_name': rnd.choice(USERS)})
    return e


def registry():
    e = base('RegistryEvent', 'registry')
    e.update({'action': rnd.choice(['registry_value_set', 'registry_key_created']), 'registry.path': r'HKLM\SOFTWARE\KitFeed\Run',
              'registry.key': r'HKLM\SOFTWARE\KitFeed', 'registry.value': 'Updater'})
    return e


def web():
    e = base('WebSession', 'web')
    e.update({'action': 'request', 'url.original': f'https://app.example.com/api/v1/items/{rnd.randrange(1, 999)}', 'http.request.method': rnd.choice(['GET', 'POST']),
              'http.response.status_code': rnd.choice([200, 200, 403, 500]), 'source_ipv4': rnd.choice(EXT)})
    return e


def audit():
    e = base('AuditEvent', 'iam')
    e.update({'action': rnd.choice(['CreateUser', 'AttachRolePolicy', 'UpdateLoginProfile']), 'cloud.provider': 'aws', 'user_name': rnd.choice(USERS),
              'cloud.account_id': '444455556666'})
    return e


def catchall():
    e = base('CatchAll', 'application')
    e.update({'action': 'heartbeat', 'message': 'kitfeed application heartbeat'})
    return e


def lake():
    e = base('Lake', 'flow')
    e.update({'action': 'flow_record', 'message': 'kitfeed bulk flow record', 'network.bytes': rnd.randrange(100, 900000)})
    return e


GENS = {'Authentication': auth, 'NetworkSession': network, 'Dns': dns, 'ProcessEvent': process, 'FileEvent': file,
        'RegistryEvent': registry, 'WebSession': web, 'AuditEvent': audit, 'CatchAll': catchall, 'Lake': lake}
events = [g() for g in GENS.values() for _ in range(per)]
rnd.shuffle(events)
# The collector's /v2/logs takes a JSON array (measured 2026-11-02: /v1/logs answers 400 for an array, 415 for NDJSON).
url = cfg['url'].replace('/v1/logs', '/v2/logs') + '?token=' + cfg['token']
for i in range(0, len(events), 100):
    req = urllib.request.Request(url, data=json.dumps(events[i:i + 100]).encode(), method='POST', headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=60) as r:
        status = r.status
ledger = {'sentUtc': now.isoformat(), 'vendor': VENDOR, 'perSchema': per, 'status': status, 'counts': {k: per for k in GENS}, 'total': len(events)}
with open(ledger_path, 'a') as f:
    f.write(json.dumps(ledger) + '\n')
print(json.dumps(ledger))
