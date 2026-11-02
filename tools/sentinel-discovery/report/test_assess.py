"""Tests for assess.py. Hermetic: the kit output is written here as CSV text, no network and no Excel.
Run: python3 -m pytest -q tools/sentinel-discovery/report/test_assess.py"""
import csv
import io
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import assess  # noqa: E402


class FakeKit:
    def __init__(self, files, areas):
        self.files = files
        self.areas = areas

    def rows(self, name):
        t = self.files.get(name)
        return list(csv.DictReader(io.StringIO(t))) if t else []

    def status(self, area):
        return (self.areas.get(area) or {}).get('status') or 'missing'


def table(cols, rows):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(cols)
    w.writerows(rows)
    return out.getvalue()


CM_COLS = ['ContentType', 'ContentName', 'Enabled', 'ReferenceType', 'Reference', 'MatchType', 'ContentId']
CONTENT = [
    ['AnalyticsRule', 'NXDOMAIN burst', 'true', 'function', 'imDns', 'table-position', 'r1'],
    ['AnalyticsRule', 'Disabled ASIM rule', 'false', 'function', '_Im_Dns', 'table-position', 'r2'],
    ['AnalyticsRule', 'Office downloads', 'true', 'table', 'OfficeActivity', 'table-position', 'r3'],
    ['AnalyticsRule', 'Office downloads', 'true', 'table', 'Operation', 'text-only', 'r3'],
    ['AnalyticsRule', 'Auth via built-in', 'true', 'function', '_Im_Authentication', 'table-position', 'r4'],
    ['Function', 'imDns', '', 'function', 'vimDnsInfobloxNIOS', 'table-position', 'f1'],
    ['Function', 'vimDnsInfobloxNIOS', '', 'table', 'Syslog', 'table-position', 'f2'],
    ['Function', 'loopA', '', 'function', 'loopB', 'table-position', 'f3'],
    ['Function', 'loopB', '', 'function', 'loopA', 'table-position', 'f4'],
    ['AnalyticsRule', 'Loop rule', 'true', 'function', 'loopA', 'table-position', 'r5'],
    ['HuntingQuery', 'Fortinet hunt', '', 'function', 'FortinetFW', 'table-position', 'h1'],
    ['Function', 'FortinetFW', '', 'table', 'CommonSecurityLog', 'table-position', 'f5'],
]


def kit(content=CONTENT, status='ok', ueba=('SigninLogs', 'SecurityEvent'), v1=False):
    files = {
        'sentinel_settings.csv': table(['Name', 'Kind', 'IsEnabled', 'DataSources', 'EntityProviders', 'Id'],
                                       [['Ueba', 'Ueba', '', json.dumps(list(ueba)), '', 'x']]),
        'data_exports.csv': table(['Name', 'Enabled', 'TableNames', 'DestinationType', 'DestinationResourceId', 'EventHubName', 'CreatedDate', 'LastModifiedDate', 'Id'],
                                  [['e1', 'true', '["Heartbeat"]', 'EventHub', '/x', '', '', '', 'x']]),
    }
    if v1:
        files['rule_table_map.csv'] = table(['RuleName', 'RuleKind', 'Enabled', 'ReferenceType', 'Reference', 'MatchType', 'RuleId'],
                                            [['Office downloads', 'Scheduled', 'true', 'table', 'OfficeActivity', 'table-position', 'r3']])
        return FakeKit(files, {'analytic_rules': {'status': 'ok'}})
    files['content_table_map.csv'] = table(CM_COLS, content)
    return FakeKit(files, {'content_table_map': {'status': status}})


def test_rule_reaches_table_through_workspace_parsers():
    d = assess.Dependencies(kit()).per_table()
    assert 'NXDOMAIN burst' in d['Syslog']['rules_parser']
    assert not d['Syslog']['rules_direct']


def test_built_in_asim_parser_reaches_its_source_tables():
    d = assess.Dependencies(kit()).per_table()
    # Microsoft's DNS parsers read CommonSecurityLog (several vendors) and the ASIM native DNS table.
    assert 'Auth via built-in' in d['SigninLogs']['rules_parser']
    assert 'Auth via built-in' in d['ASimAuthenticationEventLogs']['rules_parser']


def test_disabled_rules_and_text_only_names_do_not_count():
    d = assess.Dependencies(kit()).per_table()
    assert 'Disabled ASIM rule' not in {r for v in d.values() for r in v['rules_parser'] | v['rules_direct']}
    assert 'Operation' not in d
    assert d['OfficeActivity']['rules_direct'] == {'Office downloads'}


def test_function_cycles_terminate():
    assess.Dependencies(kit()).per_table()  # loopA <-> loopB must not recurse forever


def test_hunting_queries_counted_separately():
    d = assess.Dependencies(kit()).per_table()
    assert d['CommonSecurityLog']['hunting'] == {'Fortinet hunt'}


def test_ueba_and_exports_read():
    deps = assess.Dependencies(kit())
    assert deps.ueba == {'SigninLogs', 'SecurityEvent'}
    # Defender-portal UEBA sources are not in the ARM enum: when UEBA is on, they are held as "may read".
    assert {'CommonSecurityLog', 'AWSCloudTrail', 'Okta_CL'} <= deps.ueba_maybe
    assert deps.exports == {'Heartbeat': ['EventHub']}


def test_v1_kit_is_never_complete():
    deps = assess.Dependencies(kit(v1=True))
    assert deps.source == 'rule_table_map' and deps.complete is False
    assert deps.per_table()['OfficeActivity']['rules_direct'] == {'Office downloads'}


def test_partial_content_map_is_not_complete():
    assert assess.Dependencies(kit(status='partial')).complete is False


def test_writable_classes():
    w = assess.Writable()
    assert w('SigninLogs') == 'no'
    assert w('DeviceProcessEvents') == 'no'
    assert w('CommonSecurityLog') == 'native'
    assert w('AWSCloudTrail') == 'native'
    assert w('ASimDnsActivityLogs') == 'asim'
    assert w('meraki_CL') == 'custom'


def S(**kw):
    base = dict(name='T', per_day=10.0, billable=300.0, free=0.0, deps={}, ueba=False, writable='native', complete=True, days=30)
    base.update(kw)
    return assess.suggest(**base)[0]


def test_saved_searches_alone_do_not_hold_a_table_but_workbooks_do():
    assert S(deps={'saved_searches': {'All Events'}}) == 'Route through Abstract, lake only'
    assert S(deps={'workbooks': {'Overview'}}) == 'Route through Abstract'
    assert S(deps={'summary_rules': {'sr'}}) == 'Route through Abstract'


def test_detection_read_tables_never_go_to_the_lake():
    assert S(deps={'rules_parser': {'x'}}) == 'Route through Abstract'
    assert S(deps={'rules_direct': {'x'}}, per_day=500) == 'Route through Abstract'


def test_unknown_usage_is_never_lake_or_retire():
    assert S(complete=False) == 'Review'


def test_writable_wording_does_not_claim_a_built_route():
    assert 'not yet proven' in assess.suggest('AWSCloudTrail', 1, 30, 0, {'rules_direct': {'r'}}, False, 'native', True, 30)[1]
    assert 'DCR route' in assess.WRITE_WORDS['native']


def test_ueba_tables_stay_in_analytics():
    assert S(ueba=True) == 'Route through Abstract'
    assert S(ueba=True, writable='no') == 'Keep native'


def test_microsoft_only_tables_are_never_routed():
    for kw in ({}, {'deps': {'rules_direct': {'x'}}}, {'complete': False}):
        assert not S(writable='no', **kw).startswith('Route')


def test_lake_only_needs_volume_completeness_and_aux_support():
    assert S() == 'Route through Abstract, lake only'
    assert S(per_day=1) == 'Route through Abstract'
    assert S(aux_ok=False) == 'Route through Abstract'


def test_auxiliary_tables_stay_in_the_lake():
    assert S(per_day=0.5, plan='Auxiliary') == 'Route through Abstract, lake only'


def test_no_data_free_and_abstract_tables():
    assert S(billable=0, free=0) == 'No data'
    assert S(billable=0, free=5) == 'Keep native'
    assert S(name='AbstractEventLogs_CL') == 'Keep native'


def test_prices_tier_and_plans():
    p = assess.PINNED
    assert assess.analytics_rate(p, '') == (4.30, 'pay-as-you-go')
    rate, label = assess.analytics_rate(p, '100')
    assert abs(rate - 2.96) < 1e-9 and label.startswith('100')
    assert assess.plan_rate(p, 'Basic', '') == 1.50
    assert abs(assess.plan_rate(p, 'Auxiliary', '') - 0.15) < 1e-9


def test_asim_map_is_pinned_to_a_commit():
    a = assess.load_json('asim_builtin_sources.json')
    assert len(a['commit']) == 40 and a['retrieved']
    assert 'CommonSecurityLog' in a['tableToSchemas']


def ready_kit(**files):
    base = {
        'workspace.csv': table(['WorkspaceName', 'Location', 'SentinelOnboarded', 'PublicNetworkAccessForIngestion', 'SentinelDataLakeResourceIds'], [['law', 'eastus', 'True', 'Enabled', '']]),
        'tables.csv': table(['TableName', 'BillableGB'], [['ASim' + n + 'Logs', '0'] for n in 'Audit Auth Dns File Net Proc Reg Web'.split()] + [['SigninLogs', '30'], ['SecurityEvent', '60']]),
        'content_table_map.csv': table(CM_COLS, []),
        'agents.csv': table(['Computer'], [['s1'], ['s2']]),
    }
    base.update(files)
    areas = {k: {'status': 'ok'} for k in ('network', 'policy_assignments', 'locks', 'licenses', 'defender_plans', 'content_table_map')}
    return FakeKit(base, areas)


def R(rows, area):
    return next(r for r in rows if r['area'] == area)


def test_private_only_ingestion_is_a_blocker():
    k = ready_kit(**{'private_link_scopes.csv': table(['Name', 'IngestionAccessMode', 'IncludesThisWorkspace'], [['ampls', 'PrivateOnly', 'true']])})
    assert R(assess.readiness(k), 'Network')['status'] == 'Blocker'
    assert R(assess.readiness(ready_kit()), 'Network')['status'] == 'Ready'


def test_readonly_lock_blocks_and_policy_flags_action():
    k = ready_kit(**{'locks.csv': table(['Name', 'Level'], [['ro', 'ReadOnly']]),
                     'policy_assignments.csv': table(['DisplayName', 'Kind', 'Effect', 'MayBlockDeploy'], [['Allowed locations', 'Policy', 'Deny', 'true']])})
    rows = assess.readiness(k)
    assert R(rows, 'Resource locks')['status'] == 'Blocker'
    assert R(rows, 'Azure Policy')['status'] == 'Action' and 'Allowed locations' in R(rows, 'Azure Policy')['finding']


def test_existing_asim_tables_make_asim_ready():
    assert R(assess.readiness(ready_kit()), 'ASIM tables')['status'] == 'Ready'


def test_one_copy_recommendation_follows_content():
    assert R(assess.readiness(ready_kit()), 'One copy only')['value'] == 'true'
    k = ready_kit(**{'content_table_map.csv': table(CM_COLS, [['AnalyticsRule', 'r', 'true', 'table', 'AbstractEventLogs_CL', 'table-position', 'x']])})
    assert R(assess.readiness(k), 'One copy only')['value'] == 'false'


def test_grant_estimate_from_e5_e7_users_and_servers_p2():
    k = ready_kit(**{'licenses.csv': table(['SkuPartNumber', 'ConsumedUnits', 'SentinelGrantEligible'], [['SPE_E5', '1024', 'true'], ['Microsoft_365_E7', '1024', 'true'], ['FLOW_FREE', '9', 'false']]),
                     'defender_plans.csv': table(['SubscriptionId', 'Plan', 'SubPlan'], [['s', 'VirtualMachines', 'P2']])})
    g = assess.grants(k, 30)
    assert g['licensed_users'] == 2048 and abs(g['grant_gb_day'] - 10.0) < 1e-9       # 2048 users x 5 MB
    assert abs(g['eligible_user_gb_day'] - 1.0) < 1e-9 and abs(g['covered_user_gb_day'] - 1.0) < 1e-9
    assert g['servers'] == 2 and abs(g['servers_gb_day'] - 1000 / 1024) < 1e-9


def test_name_collision_only_counts_in_the_workspace_resource_group():
    ws = table(['WorkspaceName', 'ResourceGroup', 'Location', 'SentinelOnboarded'], [['law', 'rg-sec', 'eastus', 'True']])
    other = ready_kit(**{'workspace.csv': ws, 'dces.csv': table(['DceName', 'ResourceGroup'], [['abstract-dce', 'rg-other']])})
    same = ready_kit(**{'workspace.csv': ws, 'dces.csv': table(['DceName', 'ResourceGroup'], [['abstract-dce', 'RG-SEC']])})
    assert R(assess.readiness(other), 'Endpoint and rule names')['status'] == 'Ready'
    assert R(assess.readiness(same), 'Endpoint and rule names')['status'] == 'Decide'
