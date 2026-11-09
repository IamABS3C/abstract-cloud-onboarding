"""Creates the QA1 side of the Sentinel e2e v2 lab and writes a manifest (ids for teardown). Secrets: the collector token
is written only to a 0600 file beside the manifest; the Sentinel app secret is read from Key Vault and sent straight to
the API, never printed or written."""
import json, os, subprocess, sys, uuid
from qa1_api import api, TENANT

out_dir = sys.argv[1]
kv, app_id, dcr, dce = sys.argv[2:6]
man = {'tenant': TENANT, 'created': []}

def rec(kind, status, d):
    nid = d.get('nanoid') or d.get('id') if isinstance(d, dict) else None
    man['created'].append({'kind': kind, 'status': status, 'id': nid, 'detail': None if status in (200, 201) else str(d)[:400]})
    print(kind, status, nid or str(d)[:300])
    return nid

# 1. HTTP collector with a copy of the API_AUTOMATION parser (flat ACS keys -> ACS event)
s, src = api('GET', '/v1/configurations/yonG6VpBeOHe4WLCd6Lnv', params={'vendor_account_id': TENANT})
parser = src['ecs_pipelines']['default.yml']
token = str(uuid.uuid4())
s, d = api('POST', '/v2/configurations/', form={'name': 'kit-e2e-acs-20261102', 'integration_id': 'default.http_collector.1_0_0',
           'parameters': json.dumps({'token': token}), 'active': 'true', 'store_raw_event': 'false', 'store_parsed_event': 'true'},
           files={'ecs_pipelines': ('default.yml', parser)})
coll = rec('http_collector kit-e2e-acs-20261102', s, d)
if coll:
    s2, c = api('GET', f'/v1/configurations/{coll}', params={'vendor_account_id': TENANT})
    url = (c.get('parameters') or {}).get('url')
    p = os.path.join(out_dir, 'kit-e2e-collector.secret.json')
    with open(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as f:
        json.dump({'url': url, 'token': token}, f)
    man['collector_url'] = url

# 2. Sentinel destination pointed at the v2 DCR
secret = subprocess.run(['az', 'keyvault', 'secret', 'show', '--vault-name', kv, '-n', 'abstract-sentinel-client-secret', '--query', 'value', '-o', 'tsv'],
                        capture_output=True, text=True, check=True).stdout.strip()
params = {'client_id': app_id, 'client_secret': secret, 'tenant_id': '35939e4f-8ad1-41ce-a965-5e49941737bb',
          'data_collection_rule_id': dcr, 'data_collection_endpoint': dce, 'log_stream_name': 'Custom-AbstractEventLogs_CL'}
s, d = api('POST', '/v2/configurations/', form={'name': 'Sentinel-E2E-v2-20261102', 'integration_id': 'default.azure_sentinel_destination.0_1_1',
           'parameters': json.dumps(params), 'active': 'true', 'interval': '60'})
del secret, params
dest = rec('azure_sentinel_destination Sentinel-E2E-v2-20261102', s, d)

# 3. Routes into the new destination
SOURCES = [(coll, 'default.http_collector.1_0_0', 'kit-e2e-acs'), ('VaqNJGLo5gWMCeJSiTFOD', 'default.okta.0_0_18', 'Abstract OKTA'),
           ('yonG6VpBeOHe4WLCd6Lnv', 'default.http_collector.1_0_0', 'API_AUTOMATION')]
if dest:
    for sid, sint, name in SOURCES:
        if not sid:
            continue
        s, d = api('POST', '/v1/routes/', body={'source_configuration_id': sid, 'source_integration_id': sint,
                   'destination_configuration_id': dest, 'destination_integration_id': 'default.azure_sentinel_destination.0_1_1'})
        rec(f'route {name} -> Sentinel-E2E-v2', s, d)
json.dump(man, open(os.path.join(out_dir, 'qa1-e2e-v2-manifest.json'), 'w'), indent=1)
