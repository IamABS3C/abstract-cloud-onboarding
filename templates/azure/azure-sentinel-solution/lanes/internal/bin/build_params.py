#!/usr/bin/env python3
"""Lab only: write internal/lab-lanes.parameters.json for template 1 from the current catalog plus the Okta lane."""
import json
from pathlib import Path
H = Path(__file__).resolve().parent.parent.parent
c = json.load(open(H/'native-lanes.generated.json'))['lanes']
ok = [v for v in json.load(open(H.parent/'native-vendors.json'))['vendors'] if v['name'] == 'okta'][0]
tables = [ok['table']] + [l['table'] for l in c if 'table' in l]
flows = [{'transformKql': ok['transformKql'], 'outputStream': ok['outputStream']}] + [{'transformKql': l['transformKql'], 'outputStream': l['outputStream']} for l in c]
p = {'$schema': 'https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#', 'contentVersion': '1.0.0.0', 'parameters': {
    'createWorkspace': {'value': True}, 'workspaceName': {'value': 'abstract-sentinel-lanes-ws'}, 'enableSentinel': {'value': True},
    'customTableName': {'value': 'AbstractEventLogs_CL'}, 'enableAsim': {'value': True}, 'asimSchemas': {'value': ['*']}, 'excludeAsimFromAbstractTable': {'value': False},
    'enableDcrErrorLogs': {'value': True}, 'principalId': {'value': 'bf987b07-10c4-4614-a7d7-f8e2d5a968f8'}, 'principalType': {'value': 'ServicePrincipal'}, 'grantMonitoringContributor': {'value': False},
    'tags': {'value': {'purpose': 'abstract-sentinel-lanes-lab'}}, 'additionalTables': {'value': tables}, 'additionalDataFlows': {'value': flows}}}
json.dump(p, open(H/'internal/lab-lanes.parameters.json', 'w'))
print(len(tables), 'tables', len(flows), 'flows')
