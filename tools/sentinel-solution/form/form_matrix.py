"""The Deploy to Azure form's combination matrix (from the 2026-12-03 ARM template and form audit).

For each named combination of form choices it computes, with cuidef_eval, what the form sends (its outputs) and whether
the form lets the combination through at all (blocks()). test_form_matrix.py checks both; with --params DIR it writes one
ARM parameters file per combination the form lets through, for `az deployment group validate` (lab/validate_form_matrix.sh).

Secrets are placeholders that say they are fake. FORM_PATH overrides the form (to run against an older build).
"""
import json, sys, copy, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cuidef_eval import evaluate, blocks

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'templates', 'azure',
                    'azure-destination-sentinel-solution')
F = json.load(open(os.environ.get('FORM_PATH') or f'{ROOT}/createUiDefinition.json'))
T = json.load(open(f'{ROOT}/azuredeploy.json'))
ENV = {'location': 'eastus', 'sub': '00000000-0000-0000-0000-000000000000', 'rg': 'abs-form-matrix'}
FAKE = 'FAKE-PLACEHOLDER-NOT-A-SECRET'
G1 = '11111111-1111-1111-1111-111111111111'
G2 = '22222222-2222-2222-2222-222222222222'


def walk(els, prefix):
    for e in els:
        p = f'{prefix}.{e["name"]}'
        yield p, e
        if 'elements' in e:
            yield from walk(e['elements'], p)


def defaults():
    vals = {}
    items = list(walk(F['parameters']['basics'], 'basics'))
    for s in F['parameters']['steps']:
        items += list(walk(s['elements'], s['name']))
    for p, e in items:
        t = e['type']; d = e.get('defaultValue')
        if t == 'Microsoft.Common.OptionsGroup':
            vals[p] = next(a['value'] for a in e['constraints']['allowedValues'] if a['label'] == d)
        elif t == 'Microsoft.Common.DropDown':
            av = e['constraints']['allowedValues']
            if e.get('multiselect'):
                vals[p] = [x['value'] for x in (d or [])]
            elif isinstance(av, list) and d is not None:
                vals[p] = next(a['value'] for a in av if a['label'] == d)
            else:
                vals[p] = None
        elif t == 'Microsoft.Common.CheckBox':
            vals[p] = bool(d)
        elif t in ('Microsoft.Common.TextBox', 'Microsoft.Common.PasswordBox'):
            vals[p] = d if d is not None else ''
        elif t == 'Microsoft.Common.Slider':
            vals[p] = d
        elif t == 'Microsoft.Common.TagsByResource':
            vals[p] = {}
        elif t == 'Microsoft.Common.ServicePrincipalSelector':
            vals[p] = {'newOrExisting': 'new', 'objectId': [], 'appId': '', 'password': ''}
        elif t == 'Microsoft.Solutions.ArmApiControl':
            vals[p] = None
        elif t == 'Microsoft.Solutions.ResourceSelector':
            vals[p] = {}
    # ArmApiControl stubs: an empty scratch resource group
    vals['basics.wsApi'] = {'data': []}
    vals['collection.on_collection.dcApi'] = {'data': []}
    vals['playbooks.on_playbooks.kvListApi'] = {'value': []}
    vals['playbooks.on_playbooks.kvDeletedApi'] = {'value': []}
    vals['playbooks.on_playbooks.kvNameApi'] = {'nameAvailable': True}
    vals['playbooks.on_playbooks.raApi'] = {'value': []}
    vals['playbooks.on_playbooks.raWsApi'] = {'value': []}
    vals['playbooks.on_playbooks.raSecretApi'] = {'value': []}
    vals['app.on_app.destKvListApi'] = {'value': []}
    vals['app.on_app.destKvDeletedApi'] = {'value': []}
    vals['app.on_app.destKvNameApi'] = {'nameAvailable': True}
    # Round 7: an empty workspace has no rules or automation rules; Graph returns no service principal; no connection yet.
    vals['content.on_content.rulesNowApi'] = {'value': []}
    vals['content.on_content.autoNowApi'] = {'value': []}
    vals['playbooks.on_playbooks.sentinelSpApi'] = {'value': []}
    for k in ('enrich', 'verdict', 'tune'):
        vals[f'playbooks.on_playbooks.abstractConnApi_{k}'] = {}
    vals['content.on_existingDataPlane.dpListApi'] = {'data': []}
    vals['content.on_existingDataPlane.dpFamilyApi'] = {'data': []}
    for k in ('collection.on_collection.tableApi', 'lake.on_lake.lakeApi', 'content.on_content.pkgApi',
              'vendors.on_vendors.pkgApi', 'content.on_existingDataPlane.dpRuleApi',
              'playbooks.on_playbooks.pb_enrich', 'playbooks.on_playbooks.pb_verdict', 'playbooks.on_playbooks.pb_tune',
              'playbooks.on_playbooks.secretsApi'):
        vals[k] = {}
    return vals


EXISTING_WS = {'basics.workspaceMode': 'existing', 'basics.workspaceExisting': 'audit-sentinel-ws',
               'basics.wsApi': {'data': [{'name': 'audit-sentinel-ws', 'location': 'eastus', 'retention': 90,
                                          'sku': 'PerGB2018', 'sentinel': 'yes'}]}}
PICKED_APP = {'app.on_app.sp': {'newOrExisting': 'existing', 'objectId': [G1], 'appId': G2, 'password': FAKE}}
ALL_VENDORS = ['okta', 'csl-cef', 'csl-acs', 'syslog', 'aws-cloudtrail', 'crowdstrike-hosts', 'asim-alert', 'asim-dhcp',
               'asim-user-management', 'windows-securityevent', 'crowdstrike-fdr', 'aws-vpcflow', 'zscaler-nss-web',
               'syslog-appliances', 'cisco-umbrella']
ALL_FAMILIES = ['csl', 'syslog', 'windows', 'cloud', 'endpoint', 'saas']
FAMILY_ONLY = {'windows-securityevent': 'windows', 'crowdstrike-fdr': 'endpoint', 'aws-vpcflow': 'cloud',
               'zscaler-nss-web': 'csl', 'syslog-appliances': 'syslog', 'cisco-umbrella': 'saas'}
# The Abstract destinations, asked on the Abstract app tab since the 2026-12-03 audit (they were on Playbooks).
DEST = {'app.on_app.createAbstractDestination': True, 'app.on_app.destKeyMode': 'create', 'app.on_app.destApiKey': FAKE,
        'app.on_app.destKvNameNew': 'auditkvfake01', 'app.on_app.destVendorAccountId': 'fake-vendor-account',
        'app.on_app.clientSecretMode': 'typed', 'app.on_app.abstractClientSecret': FAKE}
APP_SCRIPT = {'app.on_app.appMode': 'script',
              'app.on_app.appIdentityId': '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/fake/providers/Microsoft.ManagedIdentity/userAssignedIdentities/fake-id'}
EXISTING_POLICY_VAULT = {'value': [{'name': 'auditkvpolicy', 'location': 'eastus', 'properties': {'enableRbacAuthorization': False}},
                                   {'name': 'auditkvrbac', 'location': 'eastus', 'properties': {'enableRbacAuthorization': True, 'enabledForTemplateDeployment': True}}]}

C = {}
def combo(name, note, **kw):
    v = {}
    for k, x in kw.items():
        v[k.replace('__', '.')] = x
    C[name] = (note, v)

def add(name, note, *dicts, **kw):
    v = {}
    for d in dicts: v.update(d)
    for k, x in kw.items(): v[k.replace('__', '.')] = x
    C[name] = (note, v)

# 1-5 set-up choices, defaults
add('c01-default-dataplane-content', 'Default choice, new workspace, all defaults', {'basics.choice': 'dataplane-content'})
add('c03-dataplane-only', 'Azure resources only, new workspace', {'basics.choice': 'dataplane'})
add('c04-content-only-manual', 'Content only, existing workspace, earlier rule not readable (manual answers)', EXISTING_WS,
    {'basics.choice': 'content', 'content.on_existingDataPlane.dpRule': 'manual'})
add('c05-everything', 'Everything, new workspace', {'basics.choice': 'everything'})
add('c06-custom-dp-discovery', 'Custom: data plane, no content (discovery left the solution 2026-12-03)', {'basics.choice': 'custom', 'basics.partContent': False})
# workspace
add('c07-existing-ws', 'dataplane-content on existing Sentinel workspace', EXISTING_WS, {'basics.choice': 'dataplane-content'})
# vendors alone
for i, ven in enumerate(ALL_VENDORS):
    fam = FAMILY_ONLY.get(ven)
    d = {'basics.choice': 'dataplane', 'vendors.on_vendors.nativeVendors': [ven]}
    if fam: d['vendors.on_vendors.laneFamilies'] = [fam]
    if ven == 'okta': d['vendors.on_vendors.oktaDomain'] = 'example.okta.com'
    add(f'v{i+1:02d}-{ven}', f'Vendor {ven} alone' + (f' with family {fam}' if fam else ''), d)
add('c08-all-vendors-families', 'All 15 vendors with all 6 families', {'basics.choice': 'dataplane', 'vendors.on_vendors.nativeVendors': ALL_VENDORS,
    'vendors.on_vendors.laneFamilies': ALL_FAMILIES, 'vendors.on_vendors.oktaDomain': 'example.okta.com'})
add('c09-main-vendors-no-families', 'All 9 main-capable vendors, no families, ASIM all 8 + lake (19 flows)',
    {'basics.choice': 'dataplane', 'vendors.on_vendors.nativeVendors': [v for v in ALL_VENDORS if v not in FAMILY_ONLY],
     'asim.on_asim.enableAsim': True, 'lake.on_lake.enableLake': True, 'collection.on_collection.fallbackTable': 'whenNeeded'})
# ASIM
add('c10-asim-store-once', 'ASIM on, all schemas, store-once on', {'basics.choice': 'dataplane-content', 'asim.on_asim.enableAsim': True,
    'collection.on_collection.fallbackTable': 'whenNeeded'})
add('c11-asim-no-store-once', 'ASIM on, store-once off (fallback table always)', {'basics.choice': 'dataplane-content', 'asim.on_asim.enableAsim': True,
    'collection.on_collection.fallbackTable': 'always'})
add('c12-store-once-no-asim', 'Store-once on, ASIM off, vendors okta + csl-cef', {'basics.choice': 'dataplane-content',
    'collection.on_collection.fallbackTable': 'whenNeeded', 'vendors.on_vendors.nativeVendors': ['okta', 'csl-cef']})
# lake
add('c13-lake', 'Lake on, network + other categories, show every setting', {'basics.choice': 'dataplane', 'basics.depth': 'all',
    'lake.on_lake.enableLake': True, 'lake.on_lake.lakeCategoriesOther': 'dns, endpoint', 'lake.on_lake.lakeRetentionDays': 730})
# content and playbooks switches
add('c14-content-off-items', 'Show every setting, all content switches off, playbooks off', {'basics.choice': 'dataplane-content', 'basics.depth': 'all',
    'content.on_content.deployDataConnectors': False, 'content.on_content.deployParsers': False, 'content.on_content.deployAnalyticsRules': False,
    'content.on_content.deployHuntingQueries': False, 'content.on_content.deployWorkbooks': False, 'content.on_content.deployDiscoveryWorkbook': False,
    'content.on_content.deployAutomationRules': False, 'playbooks.on_playbooks.deployPlaybooks': False})
add('c15-rules-on', 'All six analytics rules on + automation rules on', {'basics.choice': 'dataplane-content',
    'content.on_content.enabledAnalyticsRules': ['finding', 'high-or-critical', 'repeated-auth-failures', 'data-stopped', 'new-source', 'ingestion-errors'],
    'content.on_content.enableAutomationRules': True})
add('c16-discovery-tuned', 'Everything, show every setting (its discovery settings left with discovery)', {'basics.choice': 'everything', 'basics.depth': 'all'})
# key vault modes
add('c17-kv-create', 'API key in a new Key Vault', {'basics.choice': 'dataplane-content', 'playbooks.on_playbooks.apiKeyMode': 'create',
    'playbooks.on_playbooks.apiKey': FAKE, 'playbooks.on_playbooks.kvNameNew': 'auditkvfake01'})
add('c18-kv-existing', 'API key in an existing Key Vault', {'basics.choice': 'dataplane-content', 'playbooks.on_playbooks.apiKeyMode': 'existing',
    'playbooks.on_playbooks.apiKey': FAKE, 'playbooks.on_playbooks.kvExisting': 'auditkvexisting',
    'playbooks.on_playbooks.kvListApi': {'value': [{'name': 'auditkvexisting', 'location': 'eastus', 'properties': {'enableRbacAuthorization': True, 'enabledForTemplateDeployment': True}}]}})
add('c19-kv-secret-uri', 'I already have a secret (URI typed)', {'basics.choice': 'dataplane-content', 'playbooks.on_playbooks.apiKeyMode': 'secret',
    'playbooks.on_playbooks.kvMode': 'manual', 'playbooks.on_playbooks.kvUriManual': 'https://fakevault.vault.azure.net/secrets/abstract-api-key?api-version=7.4'})
add('c20-kv-later', 'Later (default)', {'basics.choice': 'dataplane-content', 'playbooks.on_playbooks.apiKeyMode': 'later'})
# opt-ins
add('c21-app-script', 'App created by deployment script, new vault', {'basics.choice': 'dataplane-content', 'app.on_app.appMode': 'script',
    'app.on_app.appIdentityId': '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/fake/providers/Microsoft.ManagedIdentity/userAssignedIdentities/fake-id'})
add('c22-content-hub', 'Content hub install for okta + csl-cef', {'basics.choice': 'dataplane-content', 'vendors.on_vendors.nativeVendors': ['okta', 'csl-cef'],
    'vendors.on_vendors.installContentHubSolutions': True})
add('c23-abstract-destination', 'Abstract destination, picked app, client id + secret, new vault', {'basics.choice': 'dataplane-content'}, PICKED_APP, DEST)
add('c24-dest-script-app', 'Abstract destination + app by script', {'basics.choice': 'dataplane-content', 'app.on_app.appMode': 'script',
    'app.on_app.appIdentityId': '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/fake/providers/Microsoft.ManagedIdentity/userAssignedIdentities/fake-id'},
    {k: v for k, v in DEST.items() if k not in ('app.on_app.clientSecretMode', 'app.on_app.abstractClientSecret')},
    {'vendors.on_vendors.nativeVendors': ['okta', 'crowdstrike-fdr'], 'vendors.on_vendors.laneFamilies': ['endpoint']})
add('c25-manual-principal', 'Manual Object ID, show every setting, tags', {'basics.choice': 'dataplane-content', 'basics.depth': 'all',
    'app.on_app.appMode': 'manual', 'app.on_app.principalIdManual': G1,
    'basics.tags': {'Microsoft.Insights/dataCollectionRules': {'owner': 'audit', 'cost-center': 'x y'}}})
add('c26-content-only-derived', 'Content only, earlier rule read: ASIM + okta + endpoint family', EXISTING_WS, {'basics.choice': 'content',
    'content.on_existingDataPlane.dpRule': 'abstract-dcr',
    'content.on_existingDataPlane.dpRuleApi': {'properties': {'dataFlows': [
        {'outputStream': 'Custom-AbstractEventLogs_CL', 'transformKql': 'source | where not((_sel_x)) | where not(_lane)'},
        {'outputStream': 'Microsoft-ASimAuthenticationEventLogs', 'transformKql': '| where not(x)'},
        {'outputStream': 'Custom-OktaV2_CL', 'transformKql': 'x'}]}},
    'content.on_existingDataPlane.dpFamilyApi': {'data': [{'family': 'endpoint', 'o': 'Microsoft-ASimProcessEventLogs', 't': ''}]}})
# dead ends (form lets it through?)
add('d01-family-only-no-family', 'DEAD END? windows-securityevent without windows family', {'basics.choice': 'dataplane',
    'vendors.on_vendors.nativeVendors': ['windows-securityevent']})
add('d02-all-vendors-no-families', 'DEAD END? all 15 vendors, no families', {'basics.choice': 'dataplane', 'vendors.on_vendors.nativeVendors': ALL_VENDORS})
add('d03-dest-skip-app', 'DEAD END? destination with app Skip', {'basics.choice': 'dataplane-content', 'app.on_app.appMode': 'skip'}, DEST)
add('d04-dest-no-vendor-acct', 'DEAD END? destination with no vendor account id / client id / secret', {'basics.choice': 'dataplane-content',
    'app.on_app.appMode': 'manual', 'app.on_app.principalIdManual': G1}, DEST,
    {'app.on_app.destVendorAccountId': '', 'app.on_app.abstractClientId': '', 'app.on_app.abstractClientSecret': ''})
add('d05-dest-content-only', 'DEAD END? destination on a content-only run', EXISTING_WS, {'basics.choice': 'content', 'content.on_existingDataPlane.dpRule': 'manual'}, PICKED_APP, DEST)
add('d06-dest-script-no-vault', 'DEAD END? destination + app by script with appKeyVaultMode None', {'basics.choice': 'dataplane-content', 'app.on_app.appMode': 'script',
    'app.on_app.appKeyVaultMode': 'None',
    'app.on_app.appIdentityId': '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/fake/providers/Microsoft.ManagedIdentity/userAssignedIdentities/fake-id'},
    {k: v for k, v in DEST.items() if k not in ('app.on_app.clientSecretMode', 'app.on_app.abstractClientSecret')})
add('d07-dest-picker-no-app', 'DEAD END? destination, picker left at no app selected', {'basics.choice': 'dataplane-content'}, DEST)
add('d08-app-script-existing-vault-noname', 'DEAD END? app script, appKeyVaultMode Existing, no vault name', {'basics.choice': 'dataplane', 'app.on_app.appMode': 'script',
    'app.on_app.appKeyVaultMode': 'Existing',
    'app.on_app.appIdentityId': '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/fake/providers/Microsoft.ManagedIdentity/userAssignedIdentities/fake-id'})
add('d09-okta-bad-domain', 'DEAD END? oktaDomain with a quote (form regex should block)', {'basics.choice': 'dataplane', 'vendors.on_vendors.nativeVendors': ['okta'],
    'vendors.on_vendors.oktaDomain': 'evil".okta.com'})
add('d10-kv-existing-noname', 'DEAD END? keyVaultMode Existing with no vault (form noKvBlock)', {'basics.choice': 'dataplane-content', 'playbooks.on_playbooks.apiKeyMode': 'existing',
    'playbooks.on_playbooks.apiKey': FAKE, 'playbooks.on_playbooks.kvExisting': ''})
add('d11-new-app-in-picker', 'Picker: register a new app (newOrExisting new) -> principalId empty', {'basics.choice': 'dataplane',
    'app.on_app.sp': {'newOrExisting': 'new', 'objectId': [], 'appId': G2, 'password': FAKE}})
add('d12-asim-schemas-empty', 'ASIM on with no schema picked (form required)', {'basics.choice': 'dataplane', 'asim.on_asim.enableAsim': True, 'asim.on_asim.asimSchemas': []})
# Round 3: the playbooks' connections read the key by a Key Vault reference, which a vault without template deployment refuses.
add('d14-kv-existing-no-template-deployment', 'API key in an existing Key Vault that does not allow template deployment',
    {'basics.choice': 'dataplane-content', 'playbooks.on_playbooks.apiKeyMode': 'existing', 'playbooks.on_playbooks.apiKey': FAKE,
     'playbooks.on_playbooks.kvExisting': 'auditkvexisting',
     'playbooks.on_playbooks.kvListApi': {'value': [{'name': 'auditkvexisting', 'location': 'eastus', 'properties': {'enableRbacAuthorization': True}}]}})
add('d13-lake-no-categories', 'Lake on, all categories cleared', {'basics.choice': 'dataplane', 'lake.on_lake.enableLake': True, 'lake.on_lake.lakeCategories': []})
# Added with the audit fixes: further dead ends the fixed form must block, and paths it opens.
add('d14-dest-policy-vault', 'DEAD END? destination key in an access-policy vault', {'basics.choice': 'dataplane'}, PICKED_APP, DEST,
    {'app.on_app.destKeyMode': 'existing', 'app.on_app.destKvExisting': 'auditkvpolicy', 'app.on_app.destKvListApi': EXISTING_POLICY_VAULT})
add('d15-dest-secret-uri-other-rg', 'DEAD END? client secret in a vault that is not in this resource group', {'basics.choice': 'dataplane'}, PICKED_APP, DEST,
    {'app.on_app.clientSecretMode': 'kv', 'app.on_app.clientSecretUri': 'https://elsewherekv.vault.azure.net/secrets/abstract-client-secret',
     'app.on_app.destKvListApi': EXISTING_POLICY_VAULT})
add('d16-content-only-family-only-manual', 'Content only, manual answers: a family-only vendor without its family',
    EXISTING_WS, {'basics.choice': 'content', 'content.on_existingDataPlane.dpRule': 'manual',
                  'content.on_existingDataPlane.ctNativeVendors': ['windows-securityevent']})
add('d17-lake-wrong-plan', 'DEAD END (deploy time) lake table exists on Analytics', EXISTING_WS, {'basics.choice': 'dataplane',
    'lake.on_lake.enableLake': True, 'lake.on_lake.lakeApi': {'properties': {'plan': 'Analytics', 'totalRetentionInDays': 90}}})
add('d18-dcr-other-region', 'DEAD END (deploy time) existing rule in another region', EXISTING_WS, {'basics.choice': 'dataplane',
    'collection.on_collection.dcrMode': 'existing', 'collection.on_collection.dcrExisting': 'abstract-dcr',
    'collection.on_collection.dcApi': {'data': [{'name': 'abstract-dcr', 'location': 'westus', 'dcKind': 'dcr', 'isAbstract': 'yes', 'flows': 1}]}})
add('d19-automation-role-missing', 'DEAD END (deploy time) playbook automation rules without the Sentinel role', {'basics.choice': 'dataplane-content',
    'playbooks.on_playbooks.deployPlaybookAutomationRules': True})
add('c27-dest-secret-in-kv', 'Destination, Object ID app, client secret already in an RBAC vault here, key in an existing RBAC vault',
    {'basics.choice': 'dataplane', 'app.on_app.appMode': 'manual', 'app.on_app.principalIdManual': G1, 'app.on_app.abstractClientId': G2}, DEST,
    {'app.on_app.clientSecretMode': 'kv', 'app.on_app.clientSecretUri': 'https://auditkvrbac.vault.azure.net/secrets/abstract-client-secret',
     'app.on_app.destKeyMode': 'existing', 'app.on_app.destKvExisting': 'auditkvrbac', 'app.on_app.destKvListApi': EXISTING_POLICY_VAULT})
add('c31-dest-other-environment', 'Destination on an Azure-resources-only run, another Abstract environment', {'basics.choice': 'dataplane', 'basics.depth': 'all'},
    PICKED_APP, DEST, {'app.on_app.destBaseUrlChoice': 'other', 'app.on_app.destBaseUrlOther': 'https://api.example.abstractsecurity.app'})
add('c28-dest-resources-only', 'Destination on an Azure-resources-only run (picked app, new vault)', {'basics.choice': 'dataplane'}, PICKED_APP, DEST)
add('c29-picker-registered-new', 'Picker: an app registered in the selector that reports new (object id set)', {'basics.choice': 'dataplane',
    'app.on_app.sp': {'newOrExisting': 'new', 'objectId': [G1], 'appId': G2, 'password': FAKE}})
add('c30-later-responder-held', 'Playbooks, Later, Responder already held outside this deployment', EXISTING_WS, {'basics.choice': 'dataplane-content',
    'playbooks.on_playbooks.pb_enrich': {'identity': {'principalId': 'p-enrich'}},
    'playbooks.on_playbooks.raWsApi': {'value': [{'properties': {'principalId': 'p-enrich', 'description': '',
        'roleDefinitionId': '/providers/Microsoft.Authorization/roleDefinitions/3e150937-b8fe-4cfb-8069-0eaf05ecd056',
        'scope': '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/abs-form-matrix/providers/Microsoft.OperationalInsights/workspaces/audit-sentinel-ws'}}]}})


def outputs_for(over):
    vals = defaults(); vals.update(copy.deepcopy(over))
    out = {}
    for k, expr in F['parameters']['outputs'].items():
        out[k] = evaluate(expr, vals, ENV)
    return out, vals


def params_file(outs: dict) -> dict:
    return {'$schema': 'https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#',
            'contentVersion': '1.0.0.0', 'parameters': {k: {'value': v} for k, v in outs.items() if k != 'location'}}


if __name__ == '__main__':
    # python form_matrix.py --params DIR: one parameters file per combination, and DIR/index.json with each one's
    # outputs summary and whether the form blocks it. Placeholders only: no real secret is ever written.
    out_dir = sys.argv[sys.argv.index('--params') + 1]
    os.makedirs(out_dir, exist_ok=True)
    index = {}
    for name, (note, over) in C.items():
        outs, vals = outputs_for(over)
        index[name] = {'note': note, 'form_blocks': blocks(F, vals, ENV)}
        json.dump(params_file(outs), open(os.path.join(out_dir, name + '.json'), 'w'), indent=1)
    json.dump(index, open(os.path.join(out_dir, 'index.json'), 'w'), indent=1)
    print(len(index), 'combinations,', sum(1 for v in index.values() if not v['form_blocks']), 'let through by the form')
