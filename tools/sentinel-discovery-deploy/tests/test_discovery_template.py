"""Sentinel discovery template: the route mapping, the tier maths, and what the template embeds."""
import importlib.util
import json
import pathlib
import re
import subprocess
import sys
import urllib.error

TOOLS = pathlib.Path(__file__).resolve().parents[1]
HERE = TOOLS.parents[1] / 'templates' / 'azure' / 'azure-destination-sentinel-discovery'
spec = importlib.util.spec_from_file_location('build_html_report', TOOLS / 'report' / 'build_html_report.py')
R = importlib.util.module_from_spec(spec)
sys.modules['build_html_report'] = R
spec.loader.exec_module(R)
b_spec = importlib.util.spec_from_file_location('discovery_build', TOOLS / 'build.py')
B = importlib.util.module_from_spec(b_spec)
b_spec.loader.exec_module(B)
ASIM = {'tableToSchemas': {'Syslog': ['Authentication'], 'ASimDnsActivityLogs': ['Dns'], 'ASimAgentEventLogs': ['AgentEvent']}}


def P(tiers=None):
    m = {k: {'price': v} for k, v in dict(analytics_payg=4.30, lake_ingest=0.05, lake_processing=0.10).items()}
    return dict(meters=m, tiers={k: {'price': v} for k, v in (tiers or {100: 296.0}).items()})


def route(name, a, deps=None, w='custom', plan='Analytics'):
    return R.abstract_route(name, a, deps or {}, w, ASIM, plan)


def test_assess_decides_whether_this_only_decides_where():
    assert route('SigninLogs', 'Keep native', w='no')[0] == 'MSFT'
    assert route('X_CL', 'Review')[0] == 'REVIEW'
    assert route('X_CL', 'To discuss')[0] == 'REVIEW'
    assert route('X_CL', 'No data')[0] == 'NODATA'
    assert route('X_CL', 'Route through Abstract, lake only')[0] == 'LAKE'


def test_abstract_tables_are_never_left_on_microsofts_connector():
    assert route('AbstractEventLogs_CL', 'Keep native')[0] == 'ABSTRACT'
    assert route('AbstractLake_CL', 'Keep native', plan='Auxiliary')[0] == 'LAKE'


def test_asim_is_called_proven_only_for_schemas_abstract_writes():
    assert route('ASimDnsActivityLogs', 'Route through Abstract', w='asim')[1].startswith('Lab-proven')
    assert route('ASimAgentEventLogs', 'Route through Abstract', w='asim')[1].startswith('Possible')


def test_unproven_native_routes_never_claim_proof():
    r = route('CommonSecurityLog', 'Route through Abstract', {'rules_direct': {'a'}}, w='native')
    assert r[0] == 'CSL' and r[1].startswith('Possible')
    r = route('SecurityEvent', 'Route through Abstract', {'rules_direct': {'a'}}, w='native')
    assert r[0] == 'VENDOR' and r[1].startswith('Possible')
    assert route('OktaV2_CL', 'Route through Abstract', {'rules_direct': {'a'}})[1].startswith('Lab-proven')


def test_commitment_tier_overage_and_best_fit():
    assert R.analytics_daily_cost(P(), 10) == 43.0
    assert R.analytics_daily_cost(P(), 50, 100) == 296.0
    assert round(R.analytics_daily_cost(P(), 150, 100), 2) == 444.0
    assert R.best_fit(P(), 10)[1] == 'pay-as-you-go'
    assert R.best_fit(P(), 90)[1] == '100 GB/day tier'


def test_a_price_is_never_rounded_away():
    assert R.rate(0.026) == '$0.026'
    assert R.rate(4.3) == '$4.30'
    assert R.rate(0.5) == '$0.50'
    assert R.rate(0.05) == '$0.05'


def test_unreachable_price_api_says_so():
    def down(*a, **k):
        raise urllib.error.URLError('no route')
    p = R.fetch_prices('eastus', opener=down)
    assert p['live'] is False and 'not used' in p['source'] and p['meters']['analytics_payg']['price'] > 0


def test_payload_is_current_and_fits_the_azure_limits():
    out, manifest = B.build_payload()
    problems, _ = B.problems_of(out, manifest)
    assert not problems
    stale = [n for n, d in out.items() if (HERE / 'payload' / n).read_bytes() != d]
    assert not stale, f'run python3 build.py: {stale}'


def test_template_embeds_everything_and_defaults_send_off():
    t = json.loads((HERE / 'azuredeploy.json').read_text(encoding='utf-8'))
    # The only GitHub URL allowed is the official mark the workbook header loads from this folder on the public mirror.
    text = B.HOSTED_LOGO.sub(b'', json.dumps(t).encode()).decode().lower()
    assert 'github' not in text and 'primaryscripturi' not in text and 'supportingscripturis' not in text
    assert t['parameters']['sendToAbstract']['defaultValue'] is False
    assert t['parameters']['abstractSasUrl']['type'] == 'securestring'
    assert 'secureValue' in json.dumps(t)


def test_a_table_the_kit_rounded_to_zero_still_counts_as_having_data():
    # The kit rounds GB to 4 decimals; a small table reads 0 while Usage shows it billing.
    src = (TOOLS / 'report' / 'build_html_report.py').read_text(encoding='utf-8')
    assert "r['route'] != 'NODATA')), 'tables with data in the window'" in src


def test_tco_scenarios_with_a_tier_a_lake_move_and_a_reduction():
    class K:
        days = 30
        def rows(self, name):
            return []
    p = P()
    p['meters']['analytics_retention_gb_month'] = {'price': 0.10}
    def row(name, gb, route):
        return dict(name=name, gb=gb, plan='Analytics', plan_rate=None, route=route, grant=False, servers=False, ret=90, total_ret=90,
                    direct=['r'] if route != 'LAKE' else [], parser=[], hunting=[], workbooks=[], summary=[], ueba='')
    class D:
        complete = True
    A = dict(rows=[row('Firewall_CL', 90.0, 'ABSTRACT'), row('Flow_CL', 60.0, 'LAKE')], tier=100, lake_rate=0.15, deps=D())
    T = R.tco(K(), A, p)
    m = R.assess.DAYS_PER_MONTH
    assert round(T['now_total'], 2) == round((296 + 50 * 2.96) * m, 2)   # 150 GB/day on a 100 GB tier: overage at the tier rate
    lake = T['scenarios'][1]
    assert T['to_lake'] == ['Flow_CL'] and lake['lake_gb'] == 60.0 and lake['analytics_label'] == '100 GB/day tier'
    assert round(lake['total'], 2) == round((296 + 60 * 0.15) * m, 2)
    assert lake['vs_now'] < 0
    cut = T['scenarios'][3]   # 40% off the routed table, lake move kept
    assert round(cut['analytics_gb'], 2) == 54.0 and cut['analytics_label'] == 'pay-as-you-go' and cut['total'] < lake['total']


# ---------------------------------------------------------------------------------------------------- the inventory kit itself
KIT = TOOLS.parent / 'sentinel-discovery'
PS1 = (KIT / 'Get-SentinelInventory.ps1').read_text(encoding='utf-8')

# Every area the kit reads. Dropping or renaming one fails here, so a release cannot quietly read less than the one before.
AREAS = ['workspace', 'subscriptions', 'sentinel_solutions', 'workspaces_visible', 'linked_services', 'sentinel_onboarding', 'tables',
         'usage_daily', 'data_connectors', 'data_connector_definitions', 'data_connector_templates', 'connector_health', 'content_hub',
         'dcrs', 'dces', 'dcr_associations', 'agents', 'cef_senders', 'syslog_senders', 'analytic_rules', 'analytic_rule_health',
         'workspace_functions', 'sentinel_data_lake', 'playbooks', 'licenses', 'tenant_settings', 'caller_permissions', 'locks',
         'defender_plans', 'network', 'policy_assignments', 'key_vaults', 'benefits_used', 'soc_recommendations', 'summary_rules',
         'workbooks', 'content_table_map', 'sentinel_settings', 'data_exports', 'watchlists', 'automation_rules', 'table_profile',
         'workspace_settings']
# Kit 1.3: the areas earlier versions missed, and the file each one writes.
AREAS_1_3 = {'sentinel_audit': 'sentinel_audit.csv', 'dcr_log_errors': 'dcr_log_errors.csv', 'dcr_error_logging': 'dcr_error_logging.csv',
             'dedicated_clusters': 'dedicated_clusters.csv', 'workspace_transforms': 'workspace_transforms.csv', 'split_tables': 'split_tables.csv',
             'sentinel_scope_tables': 'sentinel_scope_tables.csv', 'lighthouse': 'lighthouse.csv', 'workspace_manager': 'workspace_manager.csv',
             'logic_apps_standard': 'logic_apps_standard.csv'}
CSVS = ['workspace.csv', 'workspaces_visible.csv', 'subscriptions_in_scope.csv', 'linked_services.csv', 'tables.csv', 'usage_daily.csv',
        'data_connectors.csv', 'data_connector_definitions.csv', 'data_connector_templates.csv', 'connector_health.csv',
        'content_hub_solutions.csv', 'dcr_dataflows.csv', 'dcr_datasources.csv', 'dces.csv', 'dcr_associations.csv', 'agents.csv',
        'cef_senders.csv', 'syslog_senders.csv', 'analytic_rules.csv', 'rule_table_map.csv', 'analytic_rule_health.csv',
        'workspace_functions.csv', 'content_table_map.csv', 'sentinel_settings.csv', 'data_exports.csv', 'watchlists.csv',
        'automation_rules.csv', 'table_profile.csv', 'benefits_used.csv', 'soc_recommendations.csv', 'summary_rules.csv', 'workbooks.csv',
        'playbooks.csv', 'licenses.csv', 'tenant_settings.csv', 'caller_permissions.csv', 'locks.csv', 'defender_plans.csv',
        'private_link_scopes.csv', 'policy_assignments.csv', 'key_vaults.csv', *AREAS_1_3.values()]

# The only requests the kit may make. Widening this is a decision, not an edit: change it here and in SOURCES.md together.
ALLOW_LIST = r'''function Test-AllowedRequest([string]$Method, [string]$Url) {
    if ($Method -ceq 'GET') {
        if ($Url -match '^https://management\.azure\.com/') { return $true }
        # Microsoft Graph: exactly two tenant reads (licence counts, the app-registration setting). Nothing else.
        return ($Url -match '^https://graph\.microsoft\.com/v1\.0/(subscribedSkus|policies/authorizationPolicy)\?\$select=[A-Za-z,]+$')
    }
    if ($Method -ceq 'POST') {
        if ($Url -match '^https://management\.azure\.com/providers/Microsoft\.ResourceGraph/resources\?api-version=[0-9A-Za-z-]+$') { return $true }
        if ($Url -match '^https://api\.loganalytics\.io/v1/workspaces/[0-9a-fA-F-]{36}/query$') { return $true }
    }
    return $false
}
'''


def _area_block(name):
    m = re.search(r"^Invoke-Area '%s' \{\n(.*?)^\}\n" % re.escape(name), PS1, re.S | re.M)
    return m.group(1) if m else ''


def test_no_inventory_area_or_file_disappears():
    missing = sorted((set(AREAS) | set(AREAS_1_3)) - set(re.findall(r"^Invoke-Area '([^']+)'", PS1, re.M)))
    assert not missing, f'areas no longer read: {missing}'
    files = set(re.findall(r"Write-InventoryCsv '([^']+)'", PS1))
    assert not set(CSVS) - files, f'files no longer written: {sorted(set(CSVS) - files)}'
    readme = (KIT / 'README.md').read_text(encoding='utf-8')
    assert not [f for f in CSVS if f'`{f}`' not in readme], 'README "What to send back" must list every file'


def test_kit_1_3_areas_never_let_an_empty_file_stand_for_none():
    # A zero is a claim: each 1.3 file writes a State row (none / not enabled / not readable) when a read finds nothing.
    assert "$KitVersion = '1.3.0" in PS1
    for area, csv in AREAS_1_3.items():
        b = _area_block(area)
        assert b, f'{area}: no Invoke-Area block'
        assert f"Write-InventoryCsv '{csv}' $cols" in b and f"Set-Area '{area}'" in b, area
        assert "$cols = 'State'," in b and 'New-StateRow' in b, f'{area}: no State column or state row'
        assert "'none'" in b and "'not readable'" in b, f'{area}: must tell "none" from "not readable"'


def test_the_read_only_allow_list_has_not_grown():
    m = re.search(r"^function Test-AllowedRequest\(.*?^\}\n", PS1, re.S | re.M)
    assert m and m.group(0) == ALLOW_LIST
    assert "[Parameter(Mandatory)][ValidateSet('GET', 'POST')][string]$Method" in PS1
    assert set(re.findall(r'Invoke-AzRead -Method (\w+)', PS1)) <= {'GET', 'POST'}
    assert len(re.findall(r'&\s*az\b', PS1)) == 3          # the rest wrapper, account show, version
    assert 'Invoke-RestMethod' not in PS1 and 'Invoke-WebRequest' not in PS1


def test_kit_static_checks_pass():
    """check_kql.py: same KQL in the script, queries.kql and the workbook; documented columns; Learn-listed Resource Graph types."""
    r = subprocess.run([sys.executable, '-I', str(KIT / '_validation' / 'check_kql.py')], capture_output=True, text=True)
    assert r.returncode == 0, '\n'.join(l for l in r.stdout.splitlines() if l.startswith('FAIL')) or r.stdout[-2000:]
