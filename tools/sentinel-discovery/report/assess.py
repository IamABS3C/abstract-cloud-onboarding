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
