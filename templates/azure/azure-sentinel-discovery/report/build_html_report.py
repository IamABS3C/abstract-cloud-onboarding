"""Sentinel discovery report as one self-contained HTML page, from the inventory kit's output (folder or zip).

    python3 build_html_report.py <kit output folder or .zip> --out report.html [--offline-prices] [--prices-json file]

Python 3.9+ standard library only, so it runs in the Azure deployment-script CLI container as is. The per-table logic
(what reads a table, whether Abstract can write it, the suggested route, licence grants, readiness) is the kit's own
assess.py, tested in tools/sentinel-discovery/report/test_assess.py; this file maps it to the six Abstract routes and
adds the TCO. Every section is driven by summary.json areas[].status, so an area that was not read never reads as
"nothing found". Prices come from the Azure Retail Prices API (prices.azure.com) for the workspace region, each with the
exact request URL and the UTC time it was retrieved; --offline-prices uses assess.PINNED and says so on the page.
"""
import argparse
import csv
import datetime as dt
import html
import io
import json
import pathlib
import re
import sys
import urllib.parse
import urllib.request
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
# In the deployed bundle assess.py sits next to this file; in the repository it is the kit's own copy.
sys.path[:0] = [str(HERE)] + ([str(HERE.parents[3] / 'tools' / 'sentinel-discovery' / 'report')] if len(HERE.parents) > 3 else [])
import assess  # noqa: E402

PRICES_API = 'https://prices.azure.com/api/retail/prices'
# (serviceName, meterName) -> key. Simplified (unified) Sentinel pricing: "Pay-as-you-go Analysis" and the Sentinel commitment
# tiers include Log Analytics ingestion.
METERS = {
    ('Sentinel', 'Pay-as-you-go Analysis'): 'analytics_payg',
    ('Azure Monitor', 'Basic Logs Data Ingestion'): 'basic_ingest',
    ('Sentinel', 'Basic Logs Analysis'): 'basic_sentinel',
    ('Azure Monitor', 'Auxiliary Logs Data Ingestion'): 'aux_ingest',
    ('Sentinel', 'Classic Auxiliary Logs Analysis'): 'aux_classic_analysis',
    ('Sentinel', 'Data lake ingestion Data Processed'): 'lake_ingest',
    ('Sentinel', 'Data processing Data Processed'): 'lake_processing',
    ('Sentinel', 'Data lake storage Data Stored'): 'lake_storage_gb_month',
    ('Sentinel', 'Data lake query Data Analyzed'): 'lake_query',
    ('Log Analytics', 'Analytics Logs Data Retention'): 'analytics_retention_gb_month',
    ('Azure Monitor', 'Data Archive'): 'archive_gb_month',
}
METER_WORDS = {
    'analytics_payg': 'Analytics tier, pay-as-you-go (Sentinel simplified pricing, includes Log Analytics ingestion), per GB',
    'basic_ingest': 'Basic logs ingestion (Azure Monitor), per GB', 'basic_sentinel': 'Basic logs analysis (Sentinel), per GB',
    'aux_ingest': 'Auxiliary logs ingestion (Azure Monitor), per GB', 'aux_classic_analysis': 'Classic Auxiliary logs analysis (Sentinel), per GB',
    'lake_ingest': 'Data lake ingestion (Sentinel), per GB', 'lake_processing': 'Data lake processing (Sentinel), per GB',
    'lake_storage_gb_month': 'Data lake storage (Sentinel), per GB-month', 'lake_query': 'Data lake query (Sentinel), per GB analysed',
    'analytics_retention_gb_month': 'Analytics retention beyond the included 90 days (Log Analytics), per GB-month',
    'archive_gb_month': 'Long-term retention (Azure Monitor "Data Archive"), per GB-month',
}
TIER_RE = re.compile(r'^(\d+) GB Commitment Tier Capacity Reservation$')
INCLUDED_RETENTION_DAYS = 90       # Sentinel-enabled workspaces: analytics retention included up to 90 days
ASIM_WRITTEN = {'Authentication', 'NetworkSession', 'Dns', 'AuditEvent', 'FileEvent', 'ProcessEvent', 'RegistryEvent', 'WebSession'}
VENDOR_PROVEN = {'OktaV2_CL': 'okta (Abstract Security for Microsoft Sentinel solution, nativeVendors)'}
REDUCTIONS = (0.25, 0.40, 0.60)    # scenario inputs, not measurements

ROUTES = {
    'ASIM': ('ASIM', 'Abstract writes the event normalized into Microsoft\'s ASim table; Microsoft\'s built-in ASIM parsers and content read it.'),
    'VENDOR': ('Vendor table', 'Abstract writes the vendor\'s own table in the shape Microsoft\'s connector produces, so that vendor\'s Content hub content keeps working.'),
    'CSL': ('CSL', 'Abstract writes CommonSecurityLog directly through a DCR route, replacing the CEF forwarder.'),
    'ABSTRACT': ('Abstract table', 'Abstract writes AbstractEventLogs_CL (one column per ACS field); Abstract content reads it.'),
    'LAKE': ('Lake', 'Abstract writes a lake-only (Auxiliary plan) table: searchable with KQL at lake prices, no analytics rules.'),
    'MSFT': ('Leave on Microsoft\'s connector', 'Keep the Microsoft connector; Abstract does not route this table.'),
    'REVIEW': ('Review', 'Not enough was read to suggest a route.'),
    'NODATA': ('No data', 'No data in the window.'),
}


# ───────────────────────────── reading the kit ─────────────────────────────
class Kit:
    def __init__(self, src):
        p = pathlib.Path(src)
        self.files = {}
        if p.suffix.lower() == '.zip':
            with zipfile.ZipFile(p) as z:
                for n in z.namelist():
                    self.files[pathlib.PurePosixPath(n).name] = z.read(n).decode('utf-8-sig')
        else:
            for q in p.iterdir():
                if q.suffix in ('.csv', '.json'):
                    self.files[q.name] = q.read_text(encoding='utf-8-sig')
        self.summary = json.loads(self.files.get('summary.json') or '{}')
        self.areas = self.summary.get('areas') or {}
        params = self.summary.get('parameters') or {}
        self.days = int(params.get('days') or 30)
        self.device_days = int(params.get('deviceDays') or 1)

    def rows(self, name):
        text = self.files.get(name)
        return list(csv.DictReader(io.StringIO(text))) if text else []

    def status(self, area):
        return (self.areas.get(area) or {}).get('status') or ('ok' if not self.areas and self.rows(f'{area}.csv') else 'missing')

    def note(self, area):
        return (self.areas.get(area) or {}).get('note') or ''


STATUS_WORDS = {'partial': 'Partly read: some calls failed, so this list may be incomplete.',
                'failed': 'Not read: the inventory could not read this (see "What could not be read").',
                'table-absent': 'Not present in this workspace.', 'skipped': 'Skipped (not requested, or a step it depends on did not run).',
                'missing': 'Not in this inventory run.'}


def yes(v):
    return str(v).strip().lower() in ('true', '1', 'yes')


def num(v):
    try:
        return float(str(v).strip() or 0)
    except ValueError:
        return 0.0


def day(v):
    return str(v or '')[:10]


# ───────────────────────────── prices ─────────────────────────────
def fetch_prices(region, timeout=30, opener=urllib.request.urlopen):
    """List prices for a region, each meter with the request URL and the UTC retrieval time. Falls back to assess.PINNED."""
    region = (region or 'eastus').lower().replace(' ', '')
    out = dict(region=region, tiers={}, meters={}, requests=[], source='Azure Retail Prices API (prices.azure.com), anonymous, priceType Consumption')
    try:
        for svc in ('Sentinel', 'Azure Monitor', 'Log Analytics'):
            flt = f"serviceName eq '{svc}' and armRegionName eq '{region}' and priceType eq 'Consumption'"
            url = PRICES_API + '?' + urllib.parse.urlencode({'$filter': flt})
            while url:
                at = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
                d = json.load(opener(url, timeout=timeout))
                out['requests'].append(dict(url=url, retrieved=at, items=len(d.get('Items', []))))
                for i in d.get('Items', []):
                    if i.get('type') != 'Consumption' or not i.get('retailPrice'):
                        continue  # free-tier and zero rows (e.g. the first 5 GB) are not list prices
                    key = METERS.get((i['serviceName'], i['meterName']))
                    m = TIER_RE.match(i['meterName'])
                    if key:
                        out['meters'][key] = dict(price=i['retailPrice'], unit=i.get('unitOfMeasure'), meter=i['meterName'], service=i['serviceName'],
                                                  effective=(i.get('effectiveStartDate') or '')[:10], url=url, retrieved=at, currency=i.get('currencyCode', 'USD'))
                    elif svc == 'Sentinel' and m:
                        out['tiers'][int(m.group(1))] = dict(price=i['retailPrice'], effective=(i.get('effectiveStartDate') or '')[:10], url=url, retrieved=at)
                url = d.get('NextPageLink')
        missing = [k for k in ('analytics_payg', 'basic_ingest', 'basic_sentinel', 'lake_ingest', 'lake_processing') if k not in out['meters']]
        if not out['tiers'] or missing:
            raise ValueError(f'meters not returned: {missing or "commitment tiers"}')
        out['live'] = True
        return out
    except Exception as e:  # offline or region not priced: say so on the page, never silently
        return pinned_prices(f'{type(e).__name__}: {e}')


def pinned_prices(reason):
    p = assess.PINNED
    src = f'Pinned eastus list prices from {p["retrieved"]} in assess.py (Azure Retail Prices API not used: {reason})'
    meters = {k: dict(price=p[k], unit='', meter=k, service='', effective='', url=PRICES_API, retrieved=p['retrieved'], currency='USD')
              for k in ('analytics_payg', 'basic_ingest', 'basic_sentinel', 'lake_ingest', 'lake_processing', 'lake_storage_gb_month')}
    return dict(region=p['region'], tiers={k: dict(price=v, effective='', url=PRICES_API, retrieved=p['retrieved']) for k, v in p['tiers'].items()},
                meters=meters, requests=[], source=src, live=False)


def price(P, key, default=0.0):
    return (P['meters'].get(key) or {}).get('price', default)


def assess_prices(P):
    """The dict shape assess.py expects."""
    return dict(analytics_payg=price(P, 'analytics_payg'), basic_ingest=price(P, 'basic_ingest'), basic_sentinel=price(P, 'basic_sentinel'),
                lake_ingest=price(P, 'lake_ingest'), lake_processing=price(P, 'lake_processing'), lake_storage_gb_month=price(P, 'lake_storage_gb_month'),
                tiers={k: v['price'] for k, v in P['tiers'].items()})


def analytics_daily_cost(P, gb_day, tier=None):
    """USD per day for gb_day of analytics-tier billable ingestion. tier=None: pay-as-you-go. tier=C: C's daily price,
    and above C every extra GB at the tier's effective per-GB price (Microsoft's overage rule)."""
    payg = price(P, 'analytics_payg')
    if not tier:
        return gb_day * payg
    tp = P['tiers'][tier]['price']
    return tp if gb_day <= tier else tp + (gb_day - tier) * tp / tier


def best_fit(P, gb_day):
    """(daily cost, label) of the cheapest of pay-as-you-go and every commitment tier for this volume."""
    opts = [(analytics_daily_cost(P, gb_day), 'pay-as-you-go')] + [(analytics_daily_cost(P, gb_day, t), f'{t} GB/day tier') for t in sorted(P['tiers'])]
    return min(opts, key=lambda x: x[0])


# ───────────────────────────── routes ─────────────────────────────
def abstract_route(name, a_route, deps, writable, asim_map, plan=''):
    """Map assess.suggest()'s route to one of the six Abstract routes, with its proof status. assess decides WHETHER a
    table may leave the analytics tier or Microsoft's connector (its invariants are tested); this decides WHERE it goes."""
    schemas = set(asim_map.get('tableToSchemas', {}).get(name, []))
    if a_route == 'No data':
        return 'NODATA', ''
    if a_route == 'Keep native':
        if name.lower().startswith('abstract'):
            return ('LAKE' if plan.lower() == 'auxiliary' else 'ABSTRACT'), 'Already written by Abstract'
        return 'MSFT', ''
    if a_route in ('Review', 'To discuss'):
        return 'REVIEW', ''
    if a_route == 'Route through Abstract, lake only':
        return 'LAKE', 'Lab-proven (lake-only Auxiliary table through Abstract, 2026-11-02)'
    via_parser = bool(deps.get('rules_parser'))
    direct = bool(deps.get('rules_direct'))
    if writable == 'asim':
        return 'ASIM', ('Lab-proven (8 ASIM schemas through Abstract, 2026-11-02)' if schemas & ASIM_WRITTEN else
                        'Possible, not yet proven (schema not in the Abstract ASIM mappings)')
    if name == 'CommonSecurityLog':
        if via_parser and not direct:
            return 'ASIM', 'Lab-proven (8 ASIM schemas through Abstract, 2026-11-02)'
        return 'CSL', 'Possible, not yet proven (native-table DCR route)'
    if name in VENDOR_PROVEN:
        return 'VENDOR', 'Lab-proven: ' + VENDOR_PROVEN[name]
    if direct and writable in ('native', 'custom'):
        return 'VENDOR', 'Possible, not yet proven (same-table DCR route)'
    if via_parser and (schemas & ASIM_WRITTEN):
        return 'ASIM', 'Lab-proven (8 ASIM schemas through Abstract, 2026-11-02)'
    return 'ABSTRACT', 'Lab-proven (catch-all table through Abstract)'


# ───────────────────────────── analysis ─────────────────────────────
def analyse(kit, P):
    ap = assess_prices(P)
    deps = assess.Dependencies(kit)
    per = deps.per_table()
    can = assess.Writable()
    asim_map = deps.asim
    ws = (kit.rows('workspace.csv') or [{}])[0]
    cap = ws.get('SentinelSolutionCapacityReservationLevelGB') or ws.get('LogAnalyticsCapacityReservationLevelGB') or ''
    try:
        tier = int(float(cap)) if cap else None
    except ValueError:
        tier = None
    if tier and tier not in P['tiers']:
        tier = None
    lake_rate = price(P, 'lake_ingest') + price(P, 'lake_processing')
    rows, hidden = [], 0
    for t in kit.rows('tables.csv'):
        name = t['TableName']
        bill, free = num(t.get('BillableGB')), num(t.get('FreeGB'))
        has = yes(t.get('HasDataInWindow')) or bill + free > 0
        if not has and not name.endswith('_CL'):
            hidden += 1
            continue
        per_day = num(t.get('BillableGBPerDay')) or bill / kit.days
        dd = per.get(name, {})
        w = can(name)
        plan = t.get('Plan') or 'Analytics'
        ueba = name in deps.ueba | deps.ueba_maybe
        if not has:
            a_route, why = 'No data', f'Custom table with no data in the last {kit.days} days.'
        else:
            a_route, why = assess.suggest(name, per_day, bill, free, dd, ueba, w, deps.complete, kit.days, can.aux_ok(name), plan)
        route, proof = abstract_route(name, a_route, dd, w, asim_map, plan)
        if proof.startswith('Lab-proven'):  # assess.py's wording predates the lab proof of these routes
            why = why.split(' The same table can take')[0].split(' Abstract could write it ready-normalized')[0]
        plan_rate = assess.plan_rate(ap, plan, cap) if plan.lower() != 'analytics' else None
        ret = int(num(t.get('RetentionInDays')))
        total_ret = int(num(t.get('TotalRetentionInDays')) or ret)
        rows.append(dict(name=name, gb=per_day, free=free / kit.days, plan=plan, ret=ret, total_ret=total_ret, route=route, proof=proof, why=why,
                         a_route=a_route, write=assess.WRITE_WORDS[w], writable=w, aux_ok=can.aux_ok(name), plan_rate=plan_rate,
                         direct=sorted(dd.get('rules_direct', ())), parser=sorted(dd.get('rules_parser', ())), hunting=sorted(dd.get('hunting', ())),
                         workbooks=sorted(dd.get('workbooks', ())), summary=sorted(dd.get('summary_rules', ())),
                         ueba='Yes' if name in deps.ueba else ('May' if name in deps.ueba_maybe else ''),
                         exported=', '.join(deps.exports.get(name, [])), last=day(t.get('LastUsageRecordUtc')), ingest=(t.get('IngestionPath') or '').split(' (')[0],
                         grant=bool(assess.GRANT_TABLES.match(name)), servers=bool(assess.SERVERS_TABLES.match(name)),
                         lake_rate=lake_rate if (w != 'no' and can.aux_ok(name)) else None))
    rows.sort(key=lambda x: (-x['gb'], x['name'].lower()))
    return dict(rows=rows, hidden=hidden, deps=deps, ws=ws, tier=tier, cap=cap, lake_rate=lake_rate, ap=ap)


def table_costs(A, P, gb_of=lambda r: r['gb']):
    """Monthly list cost of the tables as they are: analytics volume priced together (tier or PAYG), Basic and Auxiliary per GB,
    plus steady-state retention. Returns dict of parts."""
    m = assess.DAYS_PER_MONTH
    an = sum(gb_of(r) for r in A['rows'] if r['plan'].lower() == 'analytics')
    other = sum(gb_of(r) * r['plan_rate'] for r in A['rows'] if r['plan'].lower() != 'analytics' and r['plan_rate'] is not None)
    ret = sum(gb_of(r) * max(0, r['ret'] - INCLUDED_RETENTION_DAYS) * price(P, 'analytics_retention_gb_month') for r in A['rows'] if r['plan'].lower() == 'analytics')
    longterm = sum(gb_of(r) * max(0, r['total_ret'] - r['ret']) * price(P, 'archive_gb_month') for r in A['rows'])
    return dict(analytics_gb=an, other_month=other * m, retention_month=ret + longterm)


def tco(kit, A, P):
    """Scenarios, monthly USD at list price. Measured: volumes, plans, retention, tier, benefits applied. Estimated: everything priced."""
    m = assess.DAYS_PER_MONTH
    benefit_gb_day = sum(num(b.get('BenefitGB')) for b in kit.rows('benefits_used.csv')) / kit.days
    tier = A['tier']

    def analytics_month(gb, use_tier):
        billed = max(0.0, gb - benefit_gb_day)
        if use_tier == 'best':
            c, label = best_fit(P, billed)
        else:
            c, label = analytics_daily_cost(P, billed, use_tier), (f'{use_tier} GB/day tier' if use_tier else 'pay-as-you-go')
        return c * m, label

    base = table_costs(A, P)
    now_an, now_label = analytics_month(base['analytics_gb'], tier)
    best_an, best_label = analytics_month(base['analytics_gb'], 'best')
    now_total = now_an + base['other_month'] + base['retention_month']
    lake_rate = A['lake_rate']
    storage = price(P, 'lake_storage_gb_month')

    def scenario(name, move_to_lake=(), reduce=0.0, remove=()):
        an_gb, lake_gb, other, removed, reduced = 0.0, 0.0, 0.0, 0.0, 0.0
        for r in A['rows']:
            g = r['gb']
            if r['name'] in remove:
                removed += g
                continue
            if r['name'] in move_to_lake:
                lake_gb += g
                continue
            if reduce and r['route'] in ('ASIM', 'VENDOR', 'CSL', 'ABSTRACT') and not r['grant'] and not r['servers']:
                reduced += g * reduce
                g *= (1 - reduce)
            if r['plan'].lower() == 'analytics':
                an_gb += g
            elif r['plan_rate'] is not None:
                other += g * r['plan_rate']
        an_month, label = analytics_month(an_gb, 'best')
        lake_month = lake_gb * lake_rate * m
        total = an_month + other * m + lake_month + base['retention_month']
        return dict(name=name, analytics_gb=an_gb, lake_gb=lake_gb, removed_gb=removed, reduced_gb=reduced, analytics_month=an_month,
                    analytics_label=label, other_month=other * m, lake_month=lake_month, retention_month=base['retention_month'], total=total,
                    vs_now=total - now_total, vs_best=total - (best_an + base['other_month'] + base['retention_month']),
                    lake_storage_month_upper=lake_gb * 365 * storage)

    to_lake = {r['name'] for r in A['rows'] if r['route'] == 'LAKE' and r['plan'].lower() != 'auxiliary'}
    unread = {r['name'] for r in A['rows'] if A['deps'].complete and r['route'] in ('ABSTRACT', 'LAKE') and not (r['direct'] or r['parser'] or r['hunting']
              or r['workbooks'] or r['summary'] or r['ueba']) and r['plan'].lower() != 'auxiliary' and r['gb'] > 0}
    sc = [scenario('Best-fit tier, nothing moved')]
    sc.append(scenario('Move the lake-only suggestions to the data lake', move_to_lake=to_lake))
    for red in REDUCTIONS:
        sc.append(scenario(f'Abstract reduces routed volume by {int(red * 100)}% (assumption) and lake moves', move_to_lake=to_lake, reduce=red))
    sc.append(scenario('Tables nothing reads leave Sentinel (kept by Abstract outside Microsoft)', remove=unread))
    return dict(now_total=now_total, now_analytics=now_an, now_label=now_label, best_analytics=best_an, best_label=best_label, base=base,
                benefit_gb_day=benefit_gb_day, scenarios=sc, to_lake=sorted(to_lake), unread=sorted(unread), tier=tier)


# ───────────────────────────── HTML ─────────────────────────────
E = html.escape


def money(v):
    if v is None:
        return '<span class="muted">n/a</span>'
    if abs(v) < 0.005:
        return '$0.00'
    if abs(v) < 100:
        return f'{"-" if v < 0 else ""}${abs(v):,.2f}'
    return f'{"-" if v < 0 else ""}${abs(v):,.0f}'


def rate(v):
    """A list price: never rounded away ($0.026 stays $0.026)."""
    if v >= 1:
        return f'${v:,.2f}'
    t = f'{v:.4f}'.rstrip('0')
    return '$' + (t + '0' if len(t.split('.')[1]) < 2 else t)


def gbs(v):
    if v == 0:
        return '0'
    if v < 0.001:
        return '&lt; 0.001'
    return f'{v:,.3f}' if v < 10 else f'{v:,.1f}'


def tbl(heads, rows, cls='', empty='Nothing found.', sortable=True, num_cols=()):
    h = ''.join(f'<th{" class=num" if i in num_cols else ""}>{E(x)}</th>' for i, x in enumerate(heads))
    if not rows:
        return f'<p class="empty">{E(empty)}</p>'
    body = ''.join('<tr>' + ''.join(f'<td{" class=num" if i in num_cols else ""}>{c}</td>' for i, c in enumerate(r)) + '</tr>' for r in rows)
    head = f'<thead><tr>{h}</tr></thead>' if any(heads) else ''
    return f'<div class="scroll"><table class="{cls}{" sortable" if sortable else ""}">{head}<tbody>{body}</tbody></table></div>'


def status_note(kit, *areas):
    out = []
    for a in areas:
        st = kit.status(a)
        if st in STATUS_WORDS:
            out.append(f'<p class="note warn"><b>{E(a)}</b>: {E(STATUS_WORDS[st])} {E(kit.note(a))}</p>')
    return ''.join(out)


def names(xs, limit=6):
    xs = list(xs)
    if not xs:
        return ''
    s = ', '.join(E(x) for x in xs[:limit])
    return s + (f' <span class="muted">+{len(xs) - limit} more</span>' if len(xs) > limit else '')


def route_badge(key):
    label = ROUTES[key][0]
    return f'<span class="badge r-{key.lower()}" title="{E(ROUTES[key][1])}">{E(label)}</span>'


def section(sid, title, intro, body):
    return f'<section id="{sid}"><h2>{E(title)}</h2>{f"<p class=intro>{intro}</p>" if intro else ""}{body}</section>'


CSS = """
:root{--bg:#ffffff;--surf:#f7f6fa;--line:#e2e0e8;--ink:#16151c;--ink2:#4a4858;--muted:#6b6977;--pink:#FF216B;--pink2:#E8005D;--deep:#C2004C;
--teal:#0a8f62;--amber:#a86a00;--blue:#1f7ac4;--red:#c2004c}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--ink)}
body{font:15px/1.5 Barlow,"Segoe UI",system-ui,-apple-system,Arial,sans-serif}
header.top{border-bottom:4px solid var(--pink);padding:20px 24px 14px;display:flex;gap:20px;align-items:center;flex-wrap:wrap}
header.top svg{height:30px;width:auto}header.top h1{font:600 26px/1.2 "Barlow Semi Condensed",Barlow,Arial,sans-serif;margin:0}
.sub{color:var(--ink2);font-size:14px}
nav{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);padding:8px 24px;z-index:5;overflow-x:auto;white-space:nowrap}
nav a{color:var(--ink2);text-decoration:none;margin-right:16px;font-size:13px;font-weight:600}nav a:hover{color:var(--deep)}
main{max-width:1400px;margin:0 auto;padding:8px 24px 48px}
section{margin-top:34px}h2{font:600 21px/1.25 "Barlow Semi Condensed",Barlow,Arial,sans-serif;border-left:4px solid var(--pink);padding-left:10px;margin:0 0 8px}
h3{font-size:16px;margin:20px 0 6px}.intro{color:var(--ink2);margin:0 0 12px;max-width:1000px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin-top:16px}
.kpi{border:1px solid var(--line);border-radius:8px;padding:12px 14px;background:var(--surf)}.kpi .v{font:600 24px/1.2 "Barlow Semi Condensed",Barlow,Arial,sans-serif}
.kpi .l{color:var(--ink2);font-size:13px}.kpi .t{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
.scroll{overflow-x:auto;border:1px solid var(--line);border-radius:6px}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:6px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{background:var(--surf);font-weight:600;position:sticky;top:0;cursor:pointer;white-space:nowrap}td.num,th.num{text-align:right;white-space:nowrap}
#t-tables td:nth-child(8){min-width:220px}#t-tables td:nth-child(10){min-width:300px}#t-tables td:nth-child(11){min-width:130px}tbody tr:hover{background:#fff1f6}.muted{color:var(--muted)}.empty{color:var(--muted);font-style:italic}
.note{padding:8px 12px;border-radius:6px;background:var(--surf);border:1px solid var(--line);font-size:13px}.warn{border-color:#f0c36d;background:#fff8e6}
.badge{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;font-weight:600;white-space:nowrap;border:1px solid}
.r-asim{color:#7a0035;border-color:#ff9cbd;background:#fff1f6}.r-vendor{color:#5b2a86;border-color:#c9a8ec;background:#f6f0fd}
.r-csl{color:#8a4b00;border-color:#f0c36d;background:#fff8e6}.r-abstract{color:var(--deep);border-color:var(--pink);background:#fff}
.r-lake{color:#0a6b4a;border-color:#7fd8b5;background:#effbf6}.r-msft{color:#1f5f99;border-color:#9cc8ee;background:#f0f7fd}
.r-review{color:var(--amber);border-color:#f0c36d;background:#fff}.r-nodata{color:var(--muted);border-color:var(--line);background:#fff}
.st-Blocker{color:var(--red);font-weight:700}.st-Action{color:var(--amber);font-weight:700}.st-Decide{color:var(--blue);font-weight:600}.st-Ready{color:var(--teal)}.st-Unknown{color:var(--muted)}
.label{display:inline-block;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.05em;padding:1px 6px;border-radius:4px;margin-right:6px}
.measured{background:#effbf6;color:#0a6b4a}.estimate{background:#fff8e6;color:#8a4b00}.inferred{background:#f0f7fd;color:#1f5f99}
input.filter{padding:6px 10px;border:1px solid var(--line);border-radius:6px;font:inherit;margin:6px 0 10px;width:min(360px,100%)}
footer{margin-top:40px;color:var(--muted);font-size:12px;border-top:1px solid var(--line);padding-top:12px}
code{font-family:"JetBrains Mono",ui-monospace,Menlo,monospace;font-size:12px}
@media (max-width:640px){main,header.top,nav{padding-left:16px;padding-right:16px}}
@media print{nav{display:none}th{position:static}.scroll{overflow:visible;border:0}section{break-inside:avoid-page}}
"""
JS = """
document.querySelectorAll('table.sortable th').forEach((th,i)=>th.addEventListener('click',()=>{const t=th.closest('table'),b=t.tBodies[0];
const rows=[...b.rows],asc=th.dataset.s!=='a';t.querySelectorAll('th').forEach(x=>delete x.dataset.s);th.dataset.s=asc?'a':'d';
const v=r=>{const s=r.cells[i].innerText.replace(/[$,<\\s]/g,'');const n=parseFloat(s);return isNaN(n)?r.cells[i].innerText.toLowerCase():n};
rows.sort((a,c)=>{const x=v(a),y=v(c);return (x>y?1:x<y?-1:0)*(asc?1:-1)});rows.forEach(r=>b.appendChild(r))}));
document.querySelectorAll('input.filter').forEach(inp=>inp.addEventListener('input',()=>{const q=inp.value.toLowerCase();
document.querySelectorAll(inp.dataset.target+' tbody tr').forEach(r=>r.style.display=r.innerText.toLowerCase().includes(q)?'':'none')}));
"""


def build(kit, P, logo_svg='', generated=None):
    generated = generated or dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    A = analyse(kit, P)
    T = tco(kit, A, P)
    ws = A['ws']
    S = kit.summary
    rows = A['rows']
    deps = A['deps']
    total_gb = sum(r['gb'] for r in rows)
    M = assess.DAYS_PER_MONTH
    secs = []

    # ── overview ──
    areas = kit.areas
    n_ok = sum(1 for a in areas.values() if a.get('status') == 'ok')
    rules = kit.rows('analytic_rules.csv')
    n_enabled = sum(1 for r in rules if yes(r.get('Enabled')))
    route_gb = {}
    for r in rows:
        route_gb[r['route']] = route_gb.get(r['route'], 0) + r['gb']
    runner = S.get('runner') or {}
    kp = [('measured', f'{gbs(total_gb)} GB', f'billable per day, average of {kit.days} days'),
          ('measured', str(sum(1 for r in rows if r['route'] != 'NODATA')), 'tables with data in the window'),
          ('estimate', money(T['now_total']), f'per month at list price ({E(T["now_label"])})'),
          ('estimate', money(min(s['total'] for s in T['scenarios'])), 'per month, lowest scenario below'),
          ('measured', f'{n_enabled} / {len(rules)}', 'analytics rules enabled / total'),
          ('measured', f'{n_ok} / {len(areas)}', 'inventory areas read completely')]
    tiles = ''.join(f'<div class="kpi"><div class="t">{t}</div><div class="v">{v}</div><div class="l">{l}</div></div>' for t, v, l in kp)
    ov = (f'<div class="kpis">{tiles}</div>'
          f'<p class="note"><span class="label measured">Measured</span>read from the workspace by the inventory kit. '
          f'<span class="label inferred">Inferred</span>derived from what was read (for example which tables a rule reaches through a parser). '
          f'<span class="label estimate">Estimate</span>measured volumes multiplied by dated list prices; not an invoice. '
          f'Suggested routes are a starting point for a conversation, not a decision.</p>')
    run = [('Workspace', f'{E(ws.get("WorkspaceName", "?"))} <span class="muted">({E(ws.get("ResourceGroup", ""))}, {E(ws.get("Location", ""))})</span>'),
           ('Subscription', E(ws.get('SubscriptionId', ''))),
           ('Inventory window', f'{kit.days} days ({E(S.get("generatedUtc", ""))} run); CEF and Syslog senders {kit.device_days} day'),
           ('Kit', f'{E(S.get("kitVersion", ""))}, read-only, {S.get("azCalls", "?")} API calls'),
           ('Ran as', f'{E(runner.get("identityType", ""))} in tenant {E(runner.get("tenantId", ""))}; {E(runner.get("azureCliVersion", ""))}; PowerShell {E(runner.get("powershell", ""))}'),
           ('Entra reads', 'Skipped (-SkipEntra): licence counts and the app-registration setting are not in this report' if (S.get('parameters') or {}).get('skipEntra') else 'Read'),
           ('Report built', E(generated))]
    ov += tbl(['', ''], [[f'<b>{a}</b>', b] for a, b in run], sortable=False)
    secs.append(section('overview', 'Overview', '', ov))

    # ── tables ──
    trs = []
    for r in rows:
        readers = []
        if r['direct']:
            readers.append(f'{len(r["direct"])} rule(s): ' + names(r['direct'], 3))
        if r['parser']:
            readers.append(f'{len(r["parser"])} rule(s) through parsers: ' + names(r['parser'], 3))
        for k, w in (('hunting', 'hunting'), ('workbooks', 'workbooks'), ('summary', 'summary rules')):
            if r[k]:
                readers.append(f'{w}: ' + names(r[k], 3))
        if r['ueba']:
            readers.append('UEBA' + (' (may read)' if r['ueba'] == 'May' else ''))
        now_m = (r['gb'] * (r['plan_rate'] if r['plan_rate'] is not None else assess.analytics_rate(A['ap'], A['cap'])[0]) * M)
        lake_m = r['gb'] * r['lake_rate'] * M if r['lake_rate'] is not None else None
        trs.append([f'<b>{E(r["name"])}</b>', gbs(r['gb']), gbs(r['free']), E(r['plan']), f'{r["ret"]} / {r["total_ret"]}', money(now_m), money(lake_m),
                    '<br>'.join(readers) or '<span class="muted">nothing found</span>', route_badge(r['route']),
                    f'{E(r["proof"])}<br><span class="muted">{E(r["why"])}</span>' if r['proof'] else f'<span class="muted">{E(r["why"])}</span>',
                    E(r['write']), E(r['last'])])
    intro = (f'One row per table with data in the last {kit.days} days (plus custom tables without data). <span class="label measured">Measured</span> volume, plan and retention. '
             f'<span class="label estimate">Estimate</span> cost per month at list price: analytics at {E(assess.analytics_rate(A["ap"], A["cap"])[1])} '
             f'({money(assess.analytics_rate(A["ap"], A["cap"])[0])}/GB), lake {money(A["lake_rate"])}/GB. '
             f'<span class="label inferred">Inferred</span> readers: enabled analytics rules that name the table, or reach it through a workspace parser or a Microsoft ASIM parser.')
    body = status_note(kit, 'tables', 'content_table_map') + '<input class="filter" data-target="#t-tables" placeholder="Filter tables">'
    body += tbl(['Table', 'Billable GB/day', 'Free GB/day', 'Plan', 'Retention days (interactive / total)', 'USD/month now', 'USD/month on the lake',
                 'Read by', 'Suggested Abstract route', 'Proof and why', 'Logs Ingestion API', 'Last data'], trs, empty='No tables with data.',
                num_cols=(1, 2, 5, 6)).replace('<table class="', '<table id="t-tables" class="', 1)
    if A['hidden']:
        body += f'<p class="muted">{A["hidden"]} built-in tables are defined but received no data in the window; they are left out.</p>'
    if not deps.complete:
        body += '<p class="note warn">The inventory could not read everything that uses the tables, so no table is suggested for the lake or for leaving Sentinel.</p>'
    legend = ''.join(f'<li>{route_badge(k)} {E(v[1])}</li>' for k, v in ROUTES.items())
    body += f'<h3>Route meanings</h3><ul class="intro">{legend}</ul>'
    rsum = [[route_badge(k), gbs(v), f'{(v / total_gb * 100 if total_gb else 0):.1f}%', str(sum(1 for r in rows if r['route'] == k))] for k, v in sorted(route_gb.items(), key=lambda kv: -kv[1])]
    body += '<h3>Volume by suggested route</h3>' + tbl(['Route', 'GB/day', 'Share', 'Tables'], rsum, sortable=False, num_cols=(1, 2, 3))
    secs.append(section('tables', 'Tables, cost and suggested routes', intro, body))

    # ── commitment tier and benefits ──
    g = assess.grants(kit, kit.days)
    ben = kit.rows('benefits_used.csv')
    body = tbl(['Setting', 'Value'], [
        ['Log Analytics pricing tier', E(ws.get('LogAnalyticsSku', '') or '?') + (f' ({E(ws.get("LogAnalyticsCapacityReservationLevelGB"))} GB/day)' if ws.get('LogAnalyticsCapacityReservationLevelGB') else '')],
        ['Sentinel pricing', E(ws.get('SentinelSolutionSku', '') or '?') + (' (simplified pricing)' if ws.get('SentinelSolutionSku') == 'Unified' else ' (classic pricing: the list prices here are the simplified ones, so the estimate differs from the bill)')
         + (f'; {E(ws.get("SentinelSolutionCapacityReservationLevelGB"))} GB/day commitment tier' if ws.get('SentinelSolutionCapacityReservationLevelGB') else '; no commitment tier (pay-as-you-go)')],
        ['Daily cap', 'none' if num(ws.get('DailyQuotaGb')) < 0 else f'{E(ws.get("DailyQuotaGb"))} GB'],
        ['Workspace retention', f'{E(ws.get("RetentionInDays", ""))} days'],
        ['Dedicated cluster', E(ws.get('ClusterResourceId') or 'none')],
        ['Best-fit tier for the measured volume', f'{E(T["best_label"])}: {money(T["best_analytics"])} per month vs {money(T["now_analytics"])} as configured <span class="label estimate">Estimate</span>'],
    ], sortable=False)
    body += '<h3>Benefits Microsoft applied (measured)</h3>' + status_note(kit, 'benefits_used')
    body += tbl(['Benefit', f'GB over {kit.days} days', 'Days with benefit', 'Last'], [[E(b.get('BenefitType', '')), gbs(num(b.get('BenefitGB'))), E(b.get('DaysWithBenefit', '')), E(day(b.get('LastUtc')))] for b in ben],
                empty=f'No benefit recorded in the Operation table in the last {kit.days} days (no Microsoft 365 E5 data grant or Defender for Servers allowance applied).', num_cols=(1, 2))
    lic = ('Not read: the inventory ran with -SkipEntra (the deployment identity cannot hold Entra Global Reader), so the number of E5/A5/F5/G5/E7 licences, '
           'and the grant they bring, is unknown here. The measured figure above is what Microsoft actually applied.') if not g['licenses_read'] else (
           f'{g["licensed_users"]:,} eligible licences: up to {g["grant_gb_day"]:.2f} GB/day free on Entra and Defender XDR tables, which bill {g["eligible_user_gb_day"]:.3f} GB/day.')
    p2 = (f'Defender for Servers Plan 2 on {len(g["p2_subscriptions"])} subscription(s) and {g["servers"]} reporting servers: up to {g["servers_gb_day"]:.2f} GB/day on SecurityEvent and related tables.'
          if g['p2_subscriptions'] else ('No subscription has Defender for Servers Plan 2.' if g['defender_read'] else 'Defender for Cloud plans were not read.'))
    dp = kit.rows('defender_plans.csv')
    body += f'<h3>Grants (inferred)</h3><p>{E(lic)}</p><p>{E(p2)}</p>'
    body += tbl(['Subscription', 'Defender plan', 'Tier', 'Sub-plan'], [[E(d.get('SubscriptionId', '')), E(d.get('Plan', '')), E(d.get('PricingTier', '')), E(d.get('SubPlan', ''))] for d in dp], empty='No Defender for Cloud plans found.')
    secs.append(section('tier', 'Commitment tier and benefits', 'What the workspace is billed on, and the allowances Microsoft applied. Moving a table that a grant already covers saves nothing.', body))

    # ── connectors ──
    conns = kit.rows('data_connectors.csv')
    health = {h.get('ConnectorName'): h for h in kit.rows('connector_health.csv')}
    with_data = {r['name'] for r in rows if r['gb'] > 0 or r['free'] > 0}
    crow = []
    for c in sorted(conns, key=lambda c: (c.get('Title') or c.get('Name') or '').lower()):
        tables_ = [x.strip() for x in (c.get('UiDataTypeNames') or c.get('DestinationTable') or '').split(';') if x.strip()]
        state = 'Connected' if c.get('DataTypeStates') else ('Installed, its tables receive data' if (c.get('LastUsageRecordUtcForUiDataTypes') or set(tables_) & with_data) else 'Installed, no data in its tables')
        h = health.get(c.get('Title')) or health.get(c.get('Name')) or {}
        hs = h.get('LastStatus') or ('not reported' if kit.status('connector_health') == 'ok' else 'not read')
        crow.append([f'<b>{E(c.get("Title") or c.get("Name") or "")}</b><br><span class="muted">{E(c.get("Kind", ""))}</span>', names(tables_, 5), E(state), E(day(c.get('LastUsageRecordUtcForUiDataTypes'))),
                     E(hs) + (f': {E(h.get("LastReason"))}' if h.get('LastReason') else ''), E(h.get('Failures', '')), E(c.get('Publisher', ''))])
    body = status_note(kit, 'data_connectors', 'connector_health')
    sh = next((r for r in rows if r['name'] == 'SentinelHealth'), None)
    if not health and not sh:
        body += '<p class="note">Connector health comes from the SentinelHealth table, which holds nothing here: "Auditing and health monitoring" is off in Sentinel settings. Not an error.</p>'
    body += tbl(['Connector', 'Tables', 'State (measured)', 'Last data', 'Health', 'Failures', 'Publisher'], crow, empty='No data connectors set up.')
    flows = [f for f in kit.rows('dcr_dataflows.csv') if yes(f.get('SendsToThisWorkspace', 'true'))]
    body += '<h3>Data collection rules sending to this workspace</h3>' + tbl(['DCR', 'Input stream', 'Output table', 'Kind', 'Resource group'],
            [[E(f.get('DcrName', '')), E(f.get('InputStream', '')), E(f.get('OutputTable', '')), E(f.get('DcrKind', '')), E(f.get('ResourceGroup', ''))] for f in flows], empty='No DCR dataflows into this workspace.')
    sol = kit.rows('content_hub_solutions.csv')
    body += '<h3>Content hub solutions</h3>' + tbl(['Solution', 'Installed', 'Latest', 'Update available', 'Publisher'],
            [[E(s.get('DisplayName', '')), E(s.get('InstalledVersion', '')), E(s.get('LatestCatalogVersion', '')), E(s.get('UpdateAvailable', '')), E(s.get('PublisherDisplayName', ''))] for s in sol], empty='No Content hub solutions installed.')
    secs.append(section('connectors', 'Connectors and health', 'Every connector set up in Sentinel, whether its tables receive data, and its health where SentinelHealth reports it.', body))

    # ── content ──
    crow = []
    for (ctype, name), refs in sorted(deps.edges.items(), key=lambda kv: (kv[0][0], kv[0][1].lower())):
        reach = deps.tables_of(refs)
        direct = sorted(t for t, how in reach.items() if how == 'direct')
        via = sorted(t for t, how in reach.items() if how == 'parser')
        funcs = sorted({ref for rt, ref in refs if rt == 'function'})
        crow.append([E(ctype), f'<b>{E(name)}</b>', 'Yes' if deps.enabled.get((ctype, name)) else ('No' if ctype == 'AnalyticsRule' else ''),
                     names(direct, 8) or '<span class="muted">none</span>', names(funcs, 5), names(via, 8)])
    fn = kit.rows('workspace_functions.csv')
    parsers = [f for f in fn if f.get('AsimSchema')]
    body = status_note(kit, 'analytic_rules', 'content_table_map', 'workspace_functions')
    counts = {}
    for r in kit.rows('content_table_map.csv'):
        counts.setdefault(r.get('ContentType'), set()).add(r.get('ContentName'))
    body += '<p>' + ', '.join(f'{len(v)} {E(k)}' for k, v in sorted(counts.items())) + f'; {len(parsers)} workspace ASIM parsers; {len(fn)} functions and saved searches in all.</p>'
    body += '<input class="filter" data-target="#t-content" placeholder="Filter content">'
    body += tbl(['Type', 'Name', 'Enabled', 'Tables read directly', 'Functions and parsers called', 'Tables reached through parsers (inferred)'], crow,
                empty='No content mapped.').replace('<table class="', '<table id="t-content" class="', 1)
    body += '<h3>Workspace ASIM and custom parsers</h3>' + tbl(['Function', 'ASIM schema', 'Source', 'Category'],
            [[E(f.get('FunctionAlias') or f.get('DisplayName') or ''), E(f.get('AsimSchema', '')), E(f.get('AsimSource', '')), E(f.get('Category', ''))] for f in parsers], empty='No workspace ASIM parsers (Microsoft\'s built-in _Im_ and _ASim_ parsers are always available and are resolved above).')
    rh = kit.rows('analytic_rule_health.csv')
    body += '<h3>Analytics rule health (SentinelHealth)</h3>' + tbl(['Rule', 'Kind', 'Runs', 'Failures', 'Last run'],
            [[E(h.get('RuleName', '')), E(h.get('RuleKind', '')), E(h.get('Runs', '')), E(h.get('Failures', '')), E(day(h.get('LastRunUtc')))] for h in rh], empty='No rule health rows (health monitoring off, or no runs).', num_cols=(2, 3))
    asim_note = (f'Microsoft\'s built-in parser-to-table map is pinned to Azure-Sentinel commit {E(str(deps.asim.get("commit", ""))[:12])} '
                 f'(retrieved {E(str(deps.asim.get("retrieved", "")))}); a schema parser reads every source of that schema, so "through parsers" can include vendors you do not have.')
    secs.append(section('content', 'Content and the tables it reads', 'Analytics rules, hunting queries, workbooks, summary rules and saved searches, with the tables each reads directly and through workspace or ASIM parsers. ' + asim_note, body))

    # ── UEBA and SOC optimization ──
    st_rows = kit.rows('sentinel_settings.csv')
    body = status_note(kit, 'sentinel_settings', 'soc_recommendations')
    body += tbl(['Setting', 'On', 'Data sources', 'Entity providers'], [[E(s.get('Kind') or s.get('Name') or ''), E(s.get('IsEnabled', '')), E((s.get('DataSources') or '').replace(';', ', ')), E(s.get('EntityProviders', ''))] for s in st_rows], empty='No Sentinel settings read.')
    if deps.ueba_maybe and deps.ueba:
        body += f'<p class="muted">UEBA in the Defender portal may also read: {names(sorted(deps.ueba_maybe), 12)} (not visible through Azure Resource Manager).</p>'
    soc = kit.rows('soc_recommendations.csv')
    unused = [s for s in soc if s.get('TableName')]
    body += '<h3>Tables Microsoft\'s SOC optimization finds unused</h3>' + tbl(['Table', 'Recommendation', 'State', 'Billable GB/day', 'Our suggested route'],
            [[f'<b>{E(s["TableName"])}</b>', E(s.get('Title', '')), E(s.get('State', '')), gbs(next((r['gb'] for r in rows if r['name'] == s['TableName']), 0.0)),
              route_badge(next((r['route'] for r in rows if r['name'] == s['TableName']), 'NODATA'))] for s in unused], empty='Microsoft lists no unused tables.', num_cols=(3,))
    other = [s for s in soc if not s.get('TableName')]
    body += '<h3>Other SOC optimization recommendations</h3>' + tbl(['Recommendation', 'Use case', 'State'], [[E(s.get('Title', '')), E(s.get('UseCaseName', '')), E(s.get('State', ''))] for s in other], empty='None.')
    secs.append(section('ueba', 'UEBA and SOC optimization', 'Tables UEBA reads stay in the analytics tier. Microsoft\'s own list of unused tables is shown next to our suggestion.', body))

    # ── CEF and Syslog ──
    cef = {}
    for x in kit.rows('cef_senders.csv'):
        k = ((x.get('DeviceVendor') or '').strip(), (x.get('DeviceProduct') or '').strip())
        a = cef.setdefault(k, dict(gb=0.0, dev=set(), col=set(), last=''))
        a['gb'] += num(x.get('BilledGB'))
        a['dev'].add(x.get('Computer') or '')
        a['col'].add(x.get('CollectorHostName') or '')
        a['last'] = max(a['last'], day(x.get('LastSeenUtc')))
    body = status_note(kit, 'cef_senders', 'syslog_senders')
    body += '<h3>CEF (CommonSecurityLog), per vendor and product</h3>' + tbl(['Vendor', 'Product', 'GB/day', 'Devices', 'Collectors', 'Last seen'],
            [[E(v or '(not set)'), E(p or '(not set)'), gbs(a['gb'] / kit.device_days), str(len(a['dev'] - {''})), names(sorted(a['col'] - {''}), 4), E(a['last'])] for (v, p), a in sorted(cef.items(), key=lambda kv: -kv[1]['gb'])],
            empty=f'No CEF device sent data in the last {kit.device_days} day(s).', num_cols=(2, 3))
    body += '<h3>Syslog hosts</h3>' + tbl(['Host', 'Facility', 'Processes', 'GB/day', 'Collector', 'Last seen'],
            [[E(x.get('HostName') or x.get('Computer') or ''), E(x.get('Facility', '')), E((x.get('ProcessNames') or '').strip('[]').replace('"', '')), gbs(num(x.get('BilledGB')) / kit.device_days), E(x.get('CollectorHostName', '')), E(day(x.get('LastSeenUtc')))]
             for x in sorted(kit.rows('syslog_senders.csv'), key=lambda x: -num(x.get('BilledGB')))], empty=f'No Syslog host sent data in the last {kit.device_days} day(s).', num_cols=(3,))
    secs.append(section('senders', 'CEF and Syslog senders', f'Measured over {kit.device_days} day(s). CEF devices are routes for the CSL or ASIM lanes; each Syslog host is a source Abstract can collect directly.', body))

    # ── data lake ──
    lake = ws.get('SentinelDataLakeResourceIds')
    aux = [r for r in rows if r['plan'].lower() == 'auxiliary']
    basic = [r for r in rows if r['plan'].lower() == 'basic']
    ex = kit.rows('data_exports.csv')
    body = status_note(kit, 'sentinel_data_lake', 'data_exports')
    body += tbl(['Item', 'State'], [
        ['Sentinel data lake', ('Onboarded: ' + E(lake)) if lake not in (None, '', 'unknown') else ('Not onboarded' if lake == '' else 'Unknown (not read)')],
        ['Auxiliary (lake-only) tables with data', names([r['name'] for r in aux], 10) or 'none'],
        ['Basic-plan tables with data', names([r['name'] for r in basic], 10) or 'none'],
        ['Data export rules', names([f'{e.get("Name")} to {e.get("DestinationType")}' for e in ex], 6) or 'none'],
    ], sortable=False)
    body += ('<p class="note">Lake-only (Auxiliary) tables work without data lake onboarding, and bill on the data lake meters once it is on. '
             'Analytics rules, ASIM parsers and custom detections do not run on lake-only tables.</p>')
    secs.append(section('lake', 'Data lake state', '', body))

    # ── readiness ──
    rd = readiness_rows(kit)
    order = {'Blocker': 0, 'Action': 1, 'Decide': 2, 'Unknown': 3, 'Ready': 4}
    rd.sort(key=lambda x: order.get(x['status'], 9))
    body = tbl(['Status', 'Area', 'Finding', 'Template parameter', 'Value', 'Why'],
               [[f'<span class="st-{E(x["status"])}">{E(x["status"])}</span>', f'<b>{E(x["area"])}</b>', E(x['finding']), f'<code>{E(x["parameter"])}</code>' if x['parameter'] else '', E(x['value']), E(x['why'])] for x in rd])
    nb = sum(1 for x in rd if x['status'] == 'Blocker')
    secs.append(section('readiness', 'Deployment readiness', f'{nb} blocker(s). Each row answers a question that decides how the Abstract Sentinel templates are set up in this workspace.', body))

    # ── TCO ──
    secs.append(section('tco', 'Total cost of ownership (estimate)', tco_intro(T, P), tco_body(kit, A, T, P)))

    # ── read errors ──
    errs = kit.rows('read_errors.csv')
    body = tbl(['Area', 'Class', 'What it means', 'Role that would grant it'], [[E(e.get('Area', '')), E(e.get('FailureClass', '')), E(e.get('Meaning', '')), E(e.get('SuggestedRole', ''))] for e in errs], empty='Everything was read.')
    st = sorted(((k, v.get('status'), v.get('rows')) for k, v in areas.items()), key=lambda x: (x[1] == 'ok', x[0]))
    body += '<h3>Area status</h3>' + tbl(['Area', 'Status', 'Rows'], [[E(k), E(s or ''), E(str(n))] for k, s, n in st], num_cols=(2,))
    secs.append(section('errors', 'What could not be read', f'{len(errs)} item(s). A missing area is never reported as "nothing found" above.', body))

    nav = ''.join(f'<a href="#{i}">{E(t)}</a>' for i, t in (('overview', 'Overview'), ('tables', 'Tables'), ('tier', 'Tier and benefits'), ('connectors', 'Connectors'),
                                                           ('content', 'Content'), ('ueba', 'UEBA and SOC optimization'), ('senders', 'CEF and Syslog'), ('lake', 'Data lake'),
                                                           ('readiness', 'Readiness'), ('tco', 'TCO'), ('errors', 'Not read')))
    title = f'Sentinel discovery: {ws.get("WorkspaceName", "workspace")}'
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="color-scheme" content="light"><title>{E(title)}</title><style>{CSS}</style></head><body>'
            f'<header class="top">{logo_svg}<div><h1>{E(title)}</h1><div class="sub">Microsoft Sentinel discovery report for Abstract Security. Read-only inventory; '
            f'estimates are labelled as such.</div></div></header><nav>{nav}</nav><main>{"".join(secs)}'
            f'<footer>Built from the Sentinel inventory kit output by build_html_report.py. Prices: {E(P["source"])}. '
            f'No log records are in this report: only names, counts, volumes and settings.</footer></main><script>{JS}</script></body></html>')


def readiness_rows(kit):
    """assess.readiness, except that 'Who can deploy' describes a person. When a read-only deployment identity ran the kit, its
    own rights say nothing about who can deploy the Abstract templates, so that row must not read as a finding."""
    rd = assess.readiness(kit, kit.days)
    runner = kit.summary.get('runner') or {}
    if 'deployment-script' in str(runner.get('azureCliVersion', '')):
        for x in rd:
            if x['area'] == 'Who can deploy':
                x.update(status='Unknown', finding='Not measured: the inventory ran as a read-only managed identity, whose rights say nothing about who will deploy the Abstract templates',
                         why='The Abstract templates need Contributor and User Access Administrator (or Owner) on the resource group.')
    return rd


def tco_intro(T, P):
    return ('<span class="label estimate">Estimate</span> from <span class="label measured">measured</span> volumes (the Usage table over the inventory window), '
            'the workspace\'s measured plans, retention, commitment tier and applied benefits, and the dated list prices below. '
            'List prices only: no enterprise agreement, reservation discount or currency conversion. Abstract\'s own subscription is not priced here.')


def tco_body(kit, A, T, P):
    M = assess.DAYS_PER_MONTH
    b = T['base']
    body = tbl(['Part', 'Monthly (list)'], [
        [f'Analytics tier, {gbs(b["analytics_gb"])} GB/day billable, less {gbs(T["benefit_gb_day"])} GB/day of applied benefits, as configured ({E(T["now_label"])})', money(T['now_analytics'])],
        ['Basic and Auxiliary tables', money(b['other_month'])],
        ['Retention beyond the included 90 days and long-term retention (steady state)', money(b['retention_month'])],
        ['<b>Now</b>', f'<b>{money(T["now_total"])}</b>'],
    ], sortable=False, num_cols=(1,))
    sr = []
    for s in T['scenarios']:
        sr.append([E(s['name']), gbs(s['analytics_gb']), gbs(s['lake_gb']), gbs(s['removed_gb']), E(s['analytics_label']), money(s['analytics_month']), money(s['lake_month']),
                   money(s['total']), money(s['vs_now'])])
    body += '<h3>Scenarios</h3>' + tbl(['Scenario', 'Analytics GB/day', 'Lake GB/day', 'Out of Sentinel GB/day', 'Best-fit analytics pricing', 'Analytics', 'Lake ingest + processing', 'Total / month', 'Change vs now'],
                                       sr, sortable=False, num_cols=(1, 2, 3, 5, 6, 7, 8))
    lake_s = T['scenarios'][1]
    out_s = T['scenarios'][-1]
    lake_word = ('saves ' + money(-lake_s['vs_now']) + ' a month') if lake_s['vs_now'] < -0.005 else 'saves nothing at this volume'
    out_word = ('saves ' + money(-out_s['vs_now']) + ' a month') if out_s['vs_now'] < -0.005 else 'saves nothing at this volume'
    body += (f'<p><b>Does moving bulk to the lake save money?</b> Moving the {len(T["to_lake"])} table(s) suggested for lake-only ({names(T["to_lake"], 8) or "none"}) {lake_word}. '
             f'Lake storage is extra: at most {money(lake_s["lake_storage_month_upper"])} a month after a year at {rate(price(P, "lake_storage_gb_month"))}/GB-month '
             f'if storage were billed on uncompressed volume (Microsoft bills compressed data, so this is an upper bound, not verified). </p>'
             f'<p><b>Does taking data out of Sentinel save money?</b> The {len(T["unread"])} table(s) nothing reads ({names(T["unread"], 8) or "none"}) leaving Sentinel {out_word} on the Microsoft bill; '
             'where that data is kept instead (Abstract storage or another destination) is priced separately.</p>')
    if T['tier']:
        body += (f'<p class="note">The workspace has a {T["tier"]} GB/day commitment tier. A reduction saves nothing until the volume falls below the tier and the tier is lowered; '
                 'the scenarios price each case at its cheapest tier, which assumes the tier is changed (a tier can be lowered 31 days after it was set).</p>')
    body += ('<p class="note"><b>The reduction percentages are scenario inputs, not measurements.</b> They apply only to tables routed through Abstract (ASIM, vendor table, CSL, '
             'Abstract table) that no Microsoft 365 E5 or Defender for Servers grant covers, because reducing volume that is free saves nothing. '
             'The actual reduction is measured per source once Abstract is collecting it. Retention is held at today\'s figure in every scenario.</p>')
    # price table with sources
    pr = []
    for k, w in METER_WORDS.items():
        mtr = P['meters'].get(k)
        if mtr:
            pr.append([E(w), rate(mtr['price']), E(mtr.get('meter', '')), E(mtr.get('effective', '')),
                       E(mtr.get('retrieved', '')), f'<code>{E(mtr.get("url", ""))}</code>'])
    for t in sorted(P['tiers']):
        v = P['tiers'][t]
        pr.append([f'Commitment tier {t} GB/day (Sentinel simplified), per day', money(v['price']) + f' <span class="muted">({money(v["price"] / t)}/GB)</span>', f'{t} GB Commitment Tier Capacity Reservation',
                   E(v.get('effective', '')), E(v.get('retrieved', '')), f'<code>{E(v.get("url", ""))}</code>'])
    body += f'<h3>List prices used ({E(P["region"])}, USD)</h3><p class="muted">{E(P["source"])}.</p>'
    body += tbl(['Meter', 'Price', 'Meter name', 'Effective from', 'Retrieved (UTC)', 'Source request'], pr, sortable=False, num_cols=(1,))
    body += ('<p class="muted">Pricing pages for reference: https://azure.microsoft.com/pricing/details/microsoft-sentinel/ and '
             'https://azure.microsoft.com/pricing/details/monitor/ (the Retail Prices API is the source of every number above).</p>')
    return body


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('kit')
    ap.add_argument('--out', default='report.html')
    ap.add_argument('--offline-prices', action='store_true')
    ap.add_argument('--prices-json', help='write the prices used (with URLs and retrieval times) to this file')
    ap.add_argument('--logo', default=str(HERE / 'abstract-logo-black.svg'))
    a = ap.parse_args()
    kit = Kit(a.kit)
    region = ((kit.rows('workspace.csv') or [{}])[0].get('Location') or 'eastus')
    P = pinned_prices('--offline-prices') if a.offline_prices else fetch_prices(region)
    logo = pathlib.Path(a.logo)
    svg = re.sub(r'<\?xml[^>]*\?>', '', logo.read_text(encoding='utf-8')) if logo.is_file() else ''
    page = build(kit, P, svg)
    pathlib.Path(a.out).write_text(page, encoding='utf-8')
    if a.prices_json:
        pathlib.Path(a.prices_json).write_text(json.dumps(P, indent=2, default=str), encoding='utf-8')
    A = analyse(kit, P)
    T = tco(kit, A, P)
    print(json.dumps(dict(out=a.out, bytes=len(page.encode()), prices_live=P.get('live', False), region=P['region'],
                          now_month=round(T['now_total'], 2), scenarios={s['name']: round(s['total'], 2) for s in T['scenarios']},
                          tables=len(A['rows']), billable_gb_day=round(sum(r['gb'] for r in A['rows']), 4))))


if __name__ == '__main__':
    main()
