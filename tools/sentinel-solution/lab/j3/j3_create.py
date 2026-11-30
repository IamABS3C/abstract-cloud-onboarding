#!/usr/bin/env python3
"""J3, QA1 writes, one object per call, each recorded in the ledger before and after. Pinned to QA1 (IXu3wzoGTW).

  j3_create.py collector <name>                                    HTTP collector (sim-replay parser at create)
  j3_create.py destination <name> <dcr-immutable-id>               Azure Sentinel destination on the lab endpoint
  j3_create.py route <source-config> <destination-config>          POST /v1/routes/ and resolve its ROUTE pipeline
  j3_create.py filter <route-pipeline> allow|drop <name>           one FILTER on the route: Security-channel XML records
                                                                   (vendor Microsoft and event.original contains SystemTime)

Names must start with aliensfault-lane-. The Sentinel app secret is read from the lab Key Vault (abssentv20425,
abstract-sentinel-client-secret: the same Entra app a10c8499-... the existing lab destination uses) into this process
only; it is never printed, logged or written. Responses are written to the ledger with secrets and icon URLs removed.
Nothing existing is changed: routes are added from our own collector; FILTERs go only on route pipelines we created.
"""
import datetime as dt, json, os, random, string, subprocess, sys, uuid
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from q import api, form, TENANT  # noqa: E402
from j3_inventory import scrub  # noqa: E402

LEDGER = next((p for p in (os.path.join(HERE, '..', 'evidence', n) for n in ('143-j3-qa1-ledger.jsonl', 'qa1-ledger.jsonl')) if os.path.exists(p)),
              os.path.join(HERE, '..', 'evidence', 'qa1-ledger.jsonl'))
from q import SIM  # noqa: E402
PARSER = os.path.join(SIM, 'deploy', 'sim-replay-parser.yml')
APP = {'client_id': 'a10c8499-b4ec-4a78-b683-6336c3ff572a', 'tenant_id': '35939e4f-8ad1-41ce-a965-5e49941737bb'}
DCE = 'https://abstract-dce-v1cz.eastus-1.ingest.monitor.azure.com'
STREAM = 'Custom-AbstractEventLogs_CL'


def log(kind, **kw):
    rec = dict(utc=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), kind=kind, **kw)
    with open(LEDGER, 'a') as f:
        f.write(json.dumps(scrub(rec), default=str) + '\n')
    print(json.dumps(scrub(rec), default=str)[:1500])


def need_name(n):
    if not n.startswith('aliensfault-lane-'):
        sys.exit('names must start with aliensfault-lane-')


def collector(name):
    need_name(name)
    c, o = form('POST', '/v2/configurations/', {'name': name, 'integration_id': 'default.http_collector.1_0_0',
                'parameters': json.dumps({'token': str(uuid.uuid4())}), 'active': 'true', 'store_raw_event': 'false',
                'store_parsed_event': 'true'}, files={'ecs_pipelines': ('default.yml', open(PARSER, 'rb').read())}, timeout=240)
    log('collector', status=c, name=name, id=(o or {}).get('nanoid') if isinstance(o, dict) else None,
        source_pipeline=((o or {}).get('pipeline') or {}).get('nanoid') if isinstance(o, dict) else None, body=o if c >= 300 else None)


def destination(name, dcr):
    need_name(name)
    sec = subprocess.run(['az', 'keyvault', 'secret', 'show', '--vault-name', 'abssentv20425', '--name', 'abstract-sentinel-client-secret',
                          '--query', 'value', '-o', 'tsv'], capture_output=True, text=True).stdout.strip()
    if not sec:
        sys.exit('no secret read from the lab Key Vault')
    params = dict(APP, client_secret=sec, data_collection_rule_id=dcr, data_collection_endpoint=DCE, log_stream_name=STREAM)
    c, o = form('POST', '/v2/configurations/', {'name': name, 'integration_id': 'default.azure_sentinel_destination.0_1_1',
                'parameters': json.dumps(params), 'active': 'true', 'store_raw_event': 'false', 'store_parsed_event': 'false'})
    del sec, params
    log('destination', status=c, name=name, dcr=dcr, id=(o or {}).get('nanoid') if isinstance(o, dict) else None,
        destination_pipeline=((o or {}).get('pipeline') or {}).get('nanoid') if isinstance(o, dict) else None, body=o if c >= 300 else None)


def route(src, dst):
    c1, s = api('GET', f'/v2/configurations/{src}')
    c2, d = api('GET', f'/v2/configurations/{dst}')
    if c1 != 200 or c2 != 200:
        sys.exit(f'config read {c1} {c2}')
    if not str(s.get('name', '')).startswith('aliensfault-lane-'):
        sys.exit('routes only from our own aliensfault-lane- collector')
    si = s.get('integration_id') or (s.get('integration') or {}).get('nanoid')
    di = d.get('integration_id') or (d.get('integration') or {}).get('nanoid')
    c, r = api('POST', '/v1/routes/', {'source_configuration_id': src, 'destination_configuration_id': dst,
                                       'source_integration_id': si, 'destination_integration_id': di})
    rp = None
    if c in (200, 201):
        for pg in range(1, 60):
            c3, o = api('GET', '/v2/pipelines/', query={'page_number': pg, 'page_size': 100, 'category': 'ROUTE'})
            items = (o or {}).get('items') or []
            for x in items:
                rr = x.get('route') or {}
                if (rr.get('source_configuration') or {}).get('nanoid') == src and (rr.get('destination_configuration') or {}).get('nanoid') == dst:
                    rp = x['nanoid']
            if rp or not items:
                break
    log('route', status=c, source=src, source_name=s.get('name'), destination=dst, destination_name=d.get('name'),
        route_id=(r or {}).get('nanoid') if isinstance(r, dict) else None, route_pipeline=rp, body=r if c >= 300 else None)


def cond(field, op, value):
    return {'field': field, 'value': value, 'fieldType': 'String', 'caseSensitive': False, 'field_operation': op}


def nanoid():
    return ''.join(random.choice(string.ascii_letters + string.digits) for _ in range(10))


def filt(rp, mode, name):
    need_name(name)
    c, pl = api('GET', f'/v2/pipelines/{rp}')
    if c != 200 or pl.get('category') != 'ROUTE':
        sys.exit(f'route pipeline read {c}')
    src = ((pl.get('route') or {}).get('source_configuration') or {}).get('name') or ''
    c0, scfg = api('GET', '/v2/configurations/' + ((pl.get('route') or {}).get('source_configuration') or {}).get('nanoid', ''))
    if not str((scfg or {}).get('name', '') if c0 == 200 else src).startswith('aliensfault-lane-'):
        sys.exit('FILTERs only on routes from our own aliensfault-lane- collector')
    if pl.get('functions'):
        sys.exit(f'route pipeline already has {len(pl["functions"])} functions; not replacing')
    conds = [cond('vendor', 'EQUALS', 'Microsoft'), cond('event.original', 'CONTAINS', 'SystemTime')]
    block = {'operator': 'and', 'groups': [], 'conditions': conds}
    if mode == 'allow':
        block['config'] = {'field_operation': 'ALLOW'}
        desc = 'J3 lab: keep only Windows Security-channel XML records (vendor Microsoft and event.original contains SystemTime); everything else is dropped.'
    else:
        desc = 'J3 lab: drop Windows Security-channel XML records (vendor Microsoft and event.original contains SystemTime); they go to the windows lane rule.'
    fn = {'nanoid': nanoid(), 'name': name, 'description': desc, 'tags': [], 'field_operation_type': 'FILTER', 'category': 'CUSTOM',
          'execution_context': 'PIPELINES', 'is_shared': False, 'priority': 0, 'block': block}
    log('filter-request', route_pipeline=rp, mode=mode, function=fn)
    c, o = api('PUT', f'/v2/pipelines/{rp}', {'name': pl['name'], 'description': pl.get('description') or '', 'is_passthrough': False, 'functions': [fn]})
    c2, back = api('GET', f'/v2/pipelines/{rp}')
    log('filter', status=c, route_pipeline=rp, mode=mode, body=o if c >= 300 else None,
        readback={'is_passthrough': back.get('is_passthrough'), 'functions': [{k: f.get(k) for k in ('nanoid', 'name', 'field_operation_type', 'priority', 'block', 'is_shared')}
                                                                          for f in back.get('functions') or []]})


if __name__ == '__main__':
    assert TENANT == 'IXu3wzoGTW'
    cmd = sys.argv[1]
    {'collector': lambda: collector(sys.argv[2]), 'destination': lambda: destination(sys.argv[2], sys.argv[3]),
     'route': lambda: route(sys.argv[2], sys.argv[3]), 'filter': lambda: filt(sys.argv[2], sys.argv[3], sys.argv[4])}[cmd]()
