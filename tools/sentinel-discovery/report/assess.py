"""Per-table assessment for the Sentinel discovery report: what reads a table, whether Abstract can write it, what it
costs at list price, and a suggested route. Pure functions over the kit's CSVs, so it is tested without Excel.

Rules the suggestions follow (each is a test in test_assess.py):
  - A table read by an enabled detection, directly or through a workspace or built-in ASIM parser, is never
    suggested for lake-only or retirement.
  - A table UEBA reads stays in the analytics tier.
  - When the kit could not read what uses the tables (content map missing or partial), nothing is suggested for
    lake-only or retirement: unknown is not unused.
  - Tables only a Microsoft connector can write (the Logs Ingestion API does not accept them) are never routed
    through Abstract; the choices are keep, change tier, or stop at the source.
  - Saved searches alone (Microsoft installs dozens of examples in every workspace) never keep a table in the
    analytics tier; hunting queries, workbooks and summary rules do.
  - Costs are list prices for the workspace's region, labelled as such. Benefits (Microsoft 365 E5 data grant,
    Defender for Servers) are applied on the invoice and are not in the Usage table, so those rows are an upper bound.
"""
import json
import pathlib
import re
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).parent
DAYS_PER_MONTH = 30.4

# List prices, USD, eastus, Azure Retail Prices API, retrieved 2026-11-02. Used when the API cannot be reached.
PINNED = {
    'region': 'eastus', 'retrieved': '2026-11-02', 'source': 'pinned',
    'analytics_payg': 4.30,            # Sentinel "Pay-as-you-go Analysis" (simplified pricing: Sentinel + Log Analytics)
    'basic_ingest': 0.50,              # Azure Monitor "Basic Logs Data Ingestion"
    'basic_sentinel': 1.00,            # Sentinel "Basic Logs Analysis"
    'lake_ingest': 0.05,               # Sentinel "Data lake ingestion Data Processed"
    'lake_processing': 0.10,           # Sentinel "Data processing Data Processed"
    'lake_storage_gb_month': 0.026,    # Sentinel "Data lake storage Data Stored"
    'tiers': {50: 161.25, 100: 296.0, 200: 548.0, 300: 800.0, 400: 1037.33, 500: 1265.0, 1000: 2480.0, 2000: 4800.0,
              5000: 11550.0, 10000: 22240.0, 25000: 53450.0, 50000: 102600.0},
}
METERS = {
    ('Sentinel', 'Pay-as-you-go Analysis'): 'analytics_payg',
    ('Azure Monitor', 'Basic Logs Data Ingestion'): 'basic_ingest',
    ('Sentinel', 'Basic Logs Analysis'): 'basic_sentinel',
    ('Sentinel', 'Data lake ingestion Data Processed'): 'lake_ingest',
    ('Sentinel', 'Data processing Data Processed'): 'lake_processing',
    ('Sentinel', 'Data lake storage Data Stored'): 'lake_storage_gb_month',
}


def fetch_prices(region, timeout=20):
    """List prices for a region from the anonymous Azure Retail Prices API. Falls back to PINNED (eastus) on any error."""
    region = (region or 'eastus').lower().replace(' ', '')
    out = {k: v for k, v in PINNED.items() if k != 'tiers'}
    out.update(region=region, source='Azure Retail Prices API', tiers={})
    try:
        for svc in ('Sentinel', 'Azure Monitor'):
            flt = f"serviceName eq '{svc}' and armRegionName eq '{region}' and priceType eq 'Consumption'"
            url = 'https://prices.azure.com/api/retail/prices?' + urllib.parse.urlencode({'$filter': flt})
            while url:
                d = json.load(urllib.request.urlopen(url, timeout=timeout))
                for i in d.get('Items', []):
                    key = METERS.get((i['serviceName'], i['meterName']))
                    if key and i.get('type') == 'Consumption':
                        out[key] = i['retailPrice']
                    m = re.match(r'^(\d+) GB Commitment Tier Capacity Reservation$', i['meterName'])
                    if svc == 'Sentinel' and m:
                        out['tiers'][int(m.group(1))] = i['retailPrice']
                url = d.get('NextPageLink')
        if not out['tiers']:
            raise ValueError('no commitment tiers returned')
        out['retrieved'] = __import__('datetime').date.today().isoformat()
        return out
    except Exception as e:  # offline or region not priced: say so, never silently
        p = dict(PINNED)
        p['source'] = f'pinned eastus list prices from {PINNED["retrieved"]} (Retail Prices API not reachable: {type(e).__name__})'
        return p


def analytics_rate(prices, capacity_gb):
    """Effective USD per analytics GB: the commitment tier's daily price / its GB, else pay-as-you-go."""
    try:
        cap = int(float(capacity_gb or 0))
    except ValueError:
        cap = 0
    if cap and cap in prices['tiers']:
        return prices['tiers'][cap] / cap, f'{cap} GB/day commitment tier'
    return prices['analytics_payg'], 'pay-as-you-go'


def plan_rate(prices, plan, capacity_gb):
    plan = (plan or '').lower()
    if plan == 'basic':
        return prices['basic_ingest'] + prices['basic_sentinel']
    if plan == 'auxiliary':
        return prices['lake_ingest'] + prices['lake_processing']
    return analytics_rate(prices, capacity_gb)[0]


LAKE_RATE = lambda prices: prices['lake_ingest'] + prices['lake_processing']


# ───────────────────────────── what reads a table ─────────────────────────────
def load_json(name):
    return json.loads((HERE / name).read_text(encoding='utf-8'))


class Dependencies:
    """Resolves analytics rules, hunting queries and functions to tables, through workspace functions (custom and ASIM
    parsers) and Microsoft's built-in ASIM parsers (asim_builtin_sources.json, inferred)."""

    def __init__(self, kit, asim=None):
        self.asim = asim or load_json('asim_builtin_sources.json')
        self.schema_tables = {}
        for t, schemas in self.asim['tableToSchemas'].items():
            for s in schemas:
                self.schema_tables.setdefault(s, set()).add(t)
        for s, t in self.asim.get('nativeTables', {}).items():
            self.schema_tables.setdefault(s, set()).add(t)
        self.builtin_by_name = {p['builtin']: set(p['tables']) for p in self.asim['parsers'].values() if p.get('builtin')}
        self.source = 'content_table_map' if kit.files.get('content_table_map.csv') else 'rule_table_map'
        # A 1.0 kit never read workspace functions, so its dependencies are incomplete by construction.
        self.complete = self.source == 'content_table_map' and kit.status('content_table_map') == 'ok'
        rows = kit.rows('content_table_map.csv') if self.source == 'content_table_map' else [
            dict(ContentType='AnalyticsRule', ContentName=r['RuleName'], Enabled=r['Enabled'], ReferenceType=r['ReferenceType'],
                 Reference=r['Reference'], MatchType=r['MatchType']) for r in kit.rows('rule_table_map.csv')]
        self.edges = {}       # (type, name) -> list of (refType, ref)
        self.enabled = {}
        for r in rows:
            if r.get('ReferenceType') in ('table', 'function') and r.get('MatchType') == 'text-only':
                continue
            k = (r['ContentType'], r['ContentName'])
            self.edges.setdefault(k, []).append((r['ReferenceType'], r['Reference']))
            self.enabled[k] = str(r.get('Enabled', '')).strip().lower() in ('true', '1', 'yes')
        self.funcs = {k[1]: v for k, v in self.edges.items() if k[0] == 'Function'}
        self.ueba = set()          # tables UEBA reads per the ARM setting
        self.ueba_maybe = set()    # tables UEBA may read from the Defender portal (not visible through ARM)
        for s in kit.rows('sentinel_settings.csv'):
            if s.get('Kind') == 'Ueba':
                self.ueba |= set(re.findall(r'[A-Za-z]\w+', s.get('DataSources') or ''))
                self.ueba_maybe = set(UEBA_MAY_READ) - self.ueba
        self.exports = {}
        for e in kit.rows('data_exports.csv'):
            if str(e.get('Enabled')).lower() == 'true':
                for t in re.findall(r'[A-Za-z]\w+', e.get('TableNames') or ''):
                    self.exports.setdefault(t, []).append(e.get('DestinationType') or 'export')

    def builtin_tables(self, name):
        if name in self.builtin_by_name:
            return set(self.builtin_by_name[name])
        m = re.match(r'^_(?:Im|ASim)_([A-Za-z]+?)(?:_|$)', name)
        if not m:
            return set()
        schema = m.group(1)
        schema = {'ProcessCreate': 'ProcessEvent', 'ProcessTerminate': 'ProcessEvent', 'Dhcp': 'DhcpEvent'}.get(schema, schema)
        return set(self.schema_tables.get(schema, ()))

    def tables_of(self, refs, seen=None, depth=0):
        """Tables reached from a list of (refType, ref), following functions. Returns {table: 'direct'|'parser'}."""
        seen = seen or set()
        out = {}
        for rt, ref in refs:
            if rt == 'table':
                out.setdefault(ref, 'direct' if depth == 0 else 'parser')
            elif rt == 'function' and ref not in seen:
                seen.add(ref)
                if ref in self.funcs:
                    for t in self.tables_of(self.funcs[ref], seen, depth + 1):
                        out.setdefault(t, 'parser')
                else:
                    for t in self.builtin_tables(ref):
                        out.setdefault(t, 'parser')
        return out

    def per_table(self):
        res = {}
        for (ctype, name), refs in self.edges.items():
            if ctype == 'Function':
                continue
            if ctype == 'AnalyticsRule' and not self.enabled.get((ctype, name)):
                continue
            for t, how in self.tables_of(refs).items():
                d = res.setdefault(t, dict(rules_direct=set(), rules_parser=set(), hunting=set(), workbooks=set(), summary_rules=set(), saved_searches=set()))
                if ctype == 'AnalyticsRule':
                    d['rules_direct' if how == 'direct' else 'rules_parser'].add(name)
                else:
                    d[{'HuntingQuery': 'hunting', 'Workbook': 'workbooks', 'SummaryRule': 'summary_rules'}.get(ctype, 'saved_searches')].add(name)
        return res


# ───────────────────────────── who can write a table ─────────────────────────────
class Writable:
    def __init__(self, features=None):
        self.f = (features or load_json('table_features.json'))['tables']

    def __call__(self, table):
        if table.endswith('_CL'):
            return 'custom'
        if table.startswith('ASim') and table.endswith('Logs'):
            return 'asim'
        if (self.f.get(table) or {}).get('logsIngestionApi'):
            return 'native'
        return 'no'

    def aux_ok(self, table):
        return table.endswith('_CL') or bool((self.f.get(table) or {}).get('auxiliary'))


# Whether the Logs Ingestion API accepts the table (Learn tables-features). A route into a Microsoft or ASIM table needs a
# DCR dataflow that produces that table's exact columns; that is possible, not yet built or proven for Abstract.
WRITE_WORDS = {'custom': 'Yes (custom table)', 'asim': 'Yes (ASIM table), via a DCR route', 'native': 'Yes (same Microsoft table), via a DCR route',
               'no': 'No: Microsoft connector only'}
# UEBA in the Defender portal also reads these (learn.microsoft.com/azure/sentinel/enable-entity-behavior-analytics, 2026-11-02);
# the ARM Ueba.dataSources enum lists only AuditLogs, AzureActivity, SecurityEvent, SigninLogs.
UEBA_MAY_READ = {'AADServicePrincipalSignInLogs', 'AADManagedIdentitySignInLogs', 'AWSCloudTrail', 'GCPAuditLogs', 'Okta_CL', 'DeviceLogonEvents',
                 'CommonSecurityLog', 'WindowsEvent', 'AWSGuardDuty'}


def suggest(name, per_day, billable, free, deps, ueba, writable, complete, days, aux_ok=True, plan=''):
    """(route, why). deps: dict from Dependencies.per_table() for this table, or {}."""
    reads = len(deps.get('rules_direct', ())) + len(deps.get('rules_parser', ()))
    if billable + free <= 0:
        return 'No data', f'No data in the last {days} days.'
    if name.lower().startswith('abstract'):
        return 'Keep native', 'Already sent by Abstract.'
    if billable == 0 and free > 0:
        return 'Keep native', 'Free to ingest in Sentinel.'
    if (plan or '').lower() == 'auxiliary' and not ueba and not (deps.get('rules_direct') or deps.get('rules_parser')):
        return 'Route through Abstract, lake only', 'Already on the lake-only (Auxiliary) plan; keep it there.'
    if writable == 'no':
        if ueba:
            return 'Keep native', 'UEBA reads or may read it, and only Microsoft\'s connector can write it.'
        if reads:
            return 'Keep native', 'Detections read it, and only Microsoft\'s connector can write it.'
        if complete and per_day >= 1:
            return 'To discuss', 'Only Microsoft\'s connector can write it and nothing found reads it: lower its tier or turn it down at the source.'
        return 'Keep native', 'Only Microsoft\'s connector can write it.'
    same = {'native': ' The same table can take Abstract\'s data through a DCR route (possible, not yet proven), so Microsoft content would keep working.',
            'asim': ' Abstract could write it ready-normalized through a DCR route (not yet proven).', 'custom': ''}[writable]
    if ueba:
        return 'Route through Abstract', 'UEBA reads or may read it: keep it in the analytics tier; Abstract trims what UEBA and detections do not use.' + same
    if reads:
        via = (' (some through ASIM or custom parsers; Microsoft\'s parsers for a schema read every source of it, so this may include vendors you do not have)'
               if deps.get('rules_parser') else '')
        return 'Route through Abstract', f'{reads} enabled detection(s) read it{via}: Abstract keeps the fields they use and drops the noise.' + same
    if not complete:
        return 'Review', 'Could not read everything that uses the tables, so it is not suggested for the lake or retirement.'
    users = [w for w, k in (('hunting queries', 'hunting'), ('workbooks', 'workbooks'), ('summary rules', 'summary_rules')) if deps.get(k)]
    if users:
        return 'Route through Abstract', f'{" and ".join(users).capitalize()} read it, but no enabled detection does.' + same
    if per_day >= 5 and aux_ok:
        return 'Route through Abstract, lake only', 'High volume and nothing found reads it: keep it searchable in the data lake at lake prices.'
    return 'Route through Abstract', 'Abstract can collect it, cut the noise and send Sentinel what is used.' + same


# ───────────────────────────── licence grants ─────────────────────────────
# Microsoft 365 E5/A5/F5/G5/E7 data grant: up to 5 MB per licensed user per day on these tables (offer FAQ, see SOURCES.md).
GRANT_TABLES = re.compile(r'^(SigninLogs|AuditLogs|AADNonInteractiveUserSignInLogs|AADServicePrincipalSignInLogs|AADManagedIdentitySignInLogs|'
                          r'AADProvisioningLogs|ADFSSignInLogs|McasShadowItReporting|InformationProtectionLogs_CL|Device(Events|FileEvents|ImageLoadEvents|Info|'
                          r'LogonEvents|NetworkEvents|NetworkInfo|ProcessEvents|RegistryEvents|FileCertificateInfo)|DynamicEventCollection|CloudAppEvents|'
                          r'Email(AttachmentInfo|Events|PostDeliveryEvents|UrlInfo)|Identity(LogonEvents|QueryEvents|DirectoryEvents)|AlertEvidence)$')
# Defender for Servers Plan 2: 500 MB per protected server per day on these tables (Defender for Cloud docs, see SOURCES.md).
SERVERS_TABLES = re.compile(r'^(SecurityAlert|SecurityBaseline|SecurityBaselineSummary|SecurityDetection|SecurityEvent|WindowsFirewall|ProtectionStatus|'
                            r'Update|UpdateSummary|MDCFileIntegrityMonitoringEvents|WindowsEvent|DeviceCustomFileEvents|DeviceCustomRegistryEvents)$')
GRANT_MB_PER_USER = 5
SERVERS_MB_PER_NODE = 500


def _yes(v):
    return str(v).strip().lower() in ('true', '1', 'yes')


def _num(v):
    try:
        return float(str(v).strip() or 0)
    except ValueError:
        return 0.0


def grants(kit, days):
    """Estimated daily data allowances from licences and Defender for Servers, and the eligible daily volume.
    An estimate: Microsoft applies grants on the invoice; benefits_used.csv (Operation table) is the measured figure."""
    lic = kit.rows('licenses.csv')
    users = sum(_num(r.get('ConsumedUnits')) for r in lic if _yes(r.get('SentinelGrantEligible')))
    p2_subs = {r.get('SubscriptionId') for r in kit.rows('defender_plans.csv') if r.get('Plan') == 'VirtualMachines' and (r.get('SubPlan') or '').upper() == 'P2'}
    servers = len({a.get('Computer') for a in kit.rows('agents.csv') if a.get('Computer')}) if p2_subs else 0
    tables = kit.rows('tables.csv')
    elig_user = sum(_num(t.get('BillableGB')) / days for t in tables if GRANT_TABLES.match(t.get('TableName') or ''))
    elig_srv = sum(_num(t.get('BillableGB')) / days for t in tables if SERVERS_TABLES.match(t.get('TableName') or ''))
    g_user, g_srv = users * GRANT_MB_PER_USER / 1024, servers * SERVERS_MB_PER_NODE / 1024
    return dict(licensed_users=int(users), grant_gb_day=g_user, eligible_user_gb_day=elig_user, covered_user_gb_day=min(g_user, elig_user),
                p2_subscriptions=sorted(p2_subs), servers=servers, servers_gb_day=g_srv, eligible_servers_gb_day=elig_srv,
                covered_servers_gb_day=min(g_srv, elig_srv), licenses_read=kit.status('licenses') == 'ok', defender_read=kit.status('defender_plans') == 'ok')


# ───────────────────────────── deployment readiness ─────────────────────────────
def readiness(kit, days=30):
    """One row per question that decides how template 1 and the Abstract destination are set up.
    status: Ready | Decide | Action | Blocker | Unknown. 'parameter' names the template-1 parameter it feeds."""
    rows = []
    add = lambda area, status, finding, parameter='', value='', why='': rows.append(dict(area=area, status=status, finding=finding, parameter=parameter, value=value, why=why))
    ws = (kit.rows('workspace.csv') or [{}])[0]
    tables = {t.get('TableName'): t for t in kit.rows('tables.csv')}
    loc = ws.get('Location') or ''
    add('Workspace', 'Ready' if ws.get('WorkspaceName') else 'Unknown', f"{ws.get('WorkspaceName', '?')} in {loc or '?'}", 'createWorkspace / workspaceName / existingWorkspaceLocation',
        f"false / {ws.get('WorkspaceName', '')} / {loc}", 'Use the existing workspace; the DCE and DCR must be in its region.')
    onboarded = str(ws.get('SentinelOnboarded')).lower() == 'true'
    asim_tables = sorted(n for n in tables if n and n.startswith('ASim') and n.endswith('Logs'))
    add('Microsoft Sentinel', 'Ready' if onboarded else ('Blocker' if ws.get('SentinelOnboarded') == 'False' else 'Unknown'),
        'Sentinel is on' if onboarded else 'Sentinel onboarding not confirmed', 'enableSentinel', 'false (already on)', 'The ASIM tables and content need Sentinel on the workspace.')
    add('ASIM tables', 'Ready' if len(asim_tables) >= 8 else ('Action' if onboarded else 'Unknown'),
        f'{len(asim_tables)} ASim tables exist', 'enableAsim / asimSchemas', 'true / [\'*\']' if len(asim_tables) >= 8 else 'deploy twice on a new workspace',
        'Existing Sentinel workspaces already have the ASim tables, so the first deploy succeeds. On a brand-new workspace the first deploy fails until Sentinel creates them (measured).')
    exists = 'AbstractEventLogs_CL' in tables
    add('Abstract table', 'Ready', 'AbstractEventLogs_CL already exists: the template updates it' if exists else 'AbstractEventLogs_CL does not exist yet: the template creates it',
        'customTableName', 'AbstractEventLogs_CL', 'Updating keeps data; columns removed from the schema are dropped.')
    rg = (ws.get('ResourceGroup') or '').lower()
    same_rg = lambda r: (r.get('ResourceGroup') or '').lower() == rg
    dce_names = {d.get('DceName') for d in kit.rows('dces.csv') if same_rg(d)}
    dcr_names = {f.get('DcrName') for f in kit.rows('dcr_dataflows.csv') if same_rg(f)}
    taken = sorted(({'abstract-dce'} & dce_names) | ({'abstract-dcr'} & dcr_names))
    add('Endpoint and rule names', 'Decide' if taken else 'Ready',
        f"{' and '.join(taken)} already exist in {ws.get('ResourceGroup')}: deploying replaces them" if taken else 'Default names are free in the workspace resource group',
        'dataCollectionEndpointName / dataCollectionRuleName', 'abstract-dce / abstract-dcr', 'A DCR with the same name in the same resource group is replaced on deploy.')
    # Network: Abstract runs in the cloud and must reach the DCE over the internet.
    pls = [p for p in kit.rows('private_link_scopes.csv') if _yes(p.get('IncludesThisWorkspace'))]
    private = [p for p in pls if (p.get('IngestionAccessMode') or '').lower() == 'privateonly']
    ing = (ws.get('PublicNetworkAccessForIngestion') or '').lower()
    if kit.status('network') != 'ok':
        add('Network', 'Unknown', 'Private link scopes not read', why='Read with Reader on the subscription that holds the private link scope.')
    elif private or ing == 'disabled':
        add('Network', 'Blocker', 'Ingestion is private-only for this workspace (' + ', '.join(p['Name'] for p in private) + (', workspace public ingestion disabled' if ing == 'disabled' else '') + ')',
            'DCE network access', 'decide with the customer network team',
            'Abstract sends from the internet. A private-only scope or disabled public ingestion stops it: allow public ingestion on the Abstract DCE, or plan a private path.')
    else:
        add('Network', 'Ready', 'Public ingestion is open for this workspace', why='Abstract reaches the DCE over HTTPS.')
    pol = [p for p in kit.rows('policy_assignments.csv') if _yes(p.get('MayBlockDeploy'))]
    add('Azure Policy', 'Unknown' if kit.status('policy_assignments') != 'ok' else ('Action' if pol else 'Ready'),
        ('; '.join(f"{p['DisplayName']} ({p.get('Effect') or p.get('Kind')})" for p in pol)) or 'No assignment that looks like a deployment blocker',
        'tags / location', '', 'Check allowed locations, required tags and resource-type or network restrictions against template 1 before deploying.')
    ro = [l for l in kit.rows('locks.csv') if (l.get('Level') or '') == 'ReadOnly']
    add('Resource locks', 'Blocker' if ro else ('Ready' if kit.status('locks') == 'ok' else 'Unknown'), 'ReadOnly lock: ' + ', '.join(l['Name'] for l in ro) if ro else 'No ReadOnly lock',
        why='A ReadOnly lock blocks every deployment in its scope.')
    perm = {p.get('Check'): _yes(p.get('Value')) for p in kit.rows('caller_permissions.csv')}
    if perm:
        ok = perm.get('CanDeployTemplates') and perm.get('CanAssignRoles')
        add('Who can deploy', 'Ready' if ok else 'Action', 'The person who ran the kit can deploy template 1 and assign its role' if ok else
            'The person who ran the kit cannot ' + ' and '.join(w for w, k in (('deploy templates', 'CanDeployTemplates'), ('assign roles', 'CanAssignRoles')) if not perm.get(k)),
            why='Template 1 needs Contributor and User Access Administrator (or Owner) on the resource group.')
    ts = {t.get('Setting'): t.get('Value') for t in kit.rows('tenant_settings.csv')}
    if 'UsersCanRegisterApps' in ts:
        can = _yes(ts['UsersCanRegisterApps'])
        add('App registration', 'Ready' if can else 'Action', 'Any member user can register the Abstract app' if can else 'Only an Application Administrator (or higher) can register the Abstract app',
            'principalId', 'service principal object ID', 'The app needs no Graph permissions; its only role is Monitoring Metrics Publisher on the DCR.')
    else:
        add('App registration', 'Unknown', 'Not read (Entra reads skipped or not permitted)', 'principalId', why='Ask who can create app registrations.')
    kv = [k for k in kit.rows('key_vaults.csv') if (k.get('PublicNetworkAccess') or '').lower() != 'disabled']
    add('Secret storage', 'Ready' if kv else 'Action', f'{len(kv)} reachable key vault(s), e.g. {kv[0]["Name"]}' if kv else 'No key vault found in the searched subscriptions',
        '--keyvault (app registration script)', kv[0]['Name'] if kv else 'create one', 'The script writes the app secret straight into Key Vault; it is never shown.')
    lake = ws.get('SentinelDataLakeResourceIds')
    add('Data lake', 'Ready' if lake not in (None, '', 'unknown') else 'Decide', 'Sentinel data lake onboarded' if lake not in (None, '', 'unknown') else 'Data lake onboarding not confirmed',
        'lakeTableName / lakeCategories', 'only if lake routes are wanted', 'Lake-only (Auxiliary) tables work without data lake onboarding but bill on the data lake meters once it is on.')
    deps = Dependencies(kit)
    reads_abstract = deps.per_table().get('AbstractEventLogs_CL', {})
    content_on_abstract = bool(reads_abstract.get('rules_direct') or reads_abstract.get('rules_parser') or reads_abstract.get('workbooks') or reads_abstract.get('hunting'))
    add('One copy only', 'Decide', 'Content reads the Abstract table' if content_on_abstract else 'Nothing found reads the Abstract table',
        'excludeAsimFromAbstractTable', 'false' if content_on_abstract else 'true',
        'With it on, ASIM-routed events are stored once, in their ASim table; content that reads only the Abstract table no longer sees them.')
    if deps.ueba:
        add('UEBA', 'Ready', 'UEBA reads ' + ', '.join(sorted(deps.ueba)), why='Keep those tables in the analytics tier.')
    g = grants(kit, days)
    if g['licenses_read']:
        add('Licence grant', 'Ready', f"{g['licensed_users']:,} E5/A5/F5/G5/E7 users: up to {g['grant_gb_day']:.1f} GB/day free on Entra and Defender XDR tables; "
            f"those tables bill {g['eligible_user_gb_day']:.2f} GB/day, so about {g['covered_user_gb_day']:.2f} GB/day is covered (estimate)",
            why='Applied on the invoice. benefits_used.csv shows what Microsoft actually applied.')
    if g['defender_read'] and g['p2_subscriptions']:
        add('Defender for Servers P2', 'Ready', f"P2 on {len(g['p2_subscriptions'])} subscription(s), {g['servers']} reporting servers: up to {g['servers_gb_day']:.1f} GB/day on SecurityEvent and related tables (estimate)",
            why='500 MB per protected server per day, pooled.')
    return rows
