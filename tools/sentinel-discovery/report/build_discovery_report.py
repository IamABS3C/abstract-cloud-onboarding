"""Sentinel discovery report: turns the inventory kit's output (folder or zip) into one branded, editable workbook.

    <python with openpyxl> build_discovery_report.py <kit output folder or .zip> --customer "<Customer name>"
        [--tracker "<onboarding tracker>.xlsx"] [--out report.xlsx] [--today 2026-10-25] [--banners <dir>]

Sheets: Overview (KPIs, charts, what could not be read), Tables and decisions, Devices, Connectors and collection, Detections,
Cost and options (list-price ingestion cost by route, benefits applied, commitment tier, data lake, tables Microsoft finds unused).
The per-table suggestion, dependencies and cost come from assess.py (tested in test_assess.py). Prices come from the Azure Retail
Prices API for the workspace region, or --offline-prices for the pinned eastus list.
Every section is driven by summary.json areas[].status, so a table that was not read never reads as "nothing found".
The suggested route is a starting point for a conversation; the customer's decision column drives the charts.
Banners come from make_banners.cjs (same look as the onboarding tracker)."""
import argparse
import csv
import datetime as dt
import io
import json
import pathlib
import re
import subprocess
import sys
import zipfile

from openpyxl import Workbook
from openpyxl.chart import BarChart, DoughnutChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.legend import Legend
from openpyxl.chart.series import DataPoint
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.chart.text import RichText
from openpyxl.drawing.image import Image
from openpyxl.drawing.line import LineProperties
from openpyxl.drawing.text import CharacterProperties, Paragraph, ParagraphProperties, Font as DFont
from openpyxl.formatting.rule import CellIsRule, DataBarRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

import assess

HERE = pathlib.Path(__file__).parent

# ───────────────────────────── brand (same tokens as the onboarding tracker) ─────────────────────────────
# Light since 2026-11-01: customer documents use a white background, dark text and pink accents.
BG, SURF, SURF2, LINE = 'FFFFFF', 'FFFFFF', 'F7F6FA', 'E2E0E8'
INK, INK2, MUTED = '16151C', '4A4858', '6B6977'
PINK, PINK2, DEEP = 'FF216B', 'E8005D', 'C2004C'
TEAL, AMBER, BLUE = '0A8F62', 'A86A00', '1F7AC4'   # darkened brand accents, readable as text on white
INPUT = 'FFF1F6'                                  # cells the customer fills in
FONT = 'Arial'
SMALL_GB = '[=0]0;[<0.01]"< 0.01";#,##0.00'
fill = lambda c: PatternFill('solid', fgColor=c)
thin = Side(style='thin', color=LINE)


def f(size=12, bold=False, color=INK, italic=False):
    return Font(name=FONT, size=size, bold=bold, color=color, italic=italic)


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
        self.sample = bool(self.summary.get('sample'))

    def rows(self, name):
        text = self.files.get(name)
        return list(csv.DictReader(io.StringIO(text))) if text else []

    def status(self, area):
        """ok | partial | failed | table-absent | skipped | missing (area never recorded)."""
        return (self.areas.get(area) or {}).get('status') or ('ok' if not self.areas and self.rows(f'{area}.csv') else 'missing')

    def note(self, area):
        return (self.areas.get(area) or {}).get('note') or ''


def yes(v):
    return str(v).strip().lower() in ('true', '1', 'yes')


def num(v):
    try:
        return float(str(v).strip() or 0)
    except ValueError:
        return 0.0


def day(v):
    return str(v or '')[:10]


STATUS_WORDS = {
    'ok': None,
    'partial': 'Partly read: some calls failed, so this list may be incomplete.',
    'failed': 'Not read: the inventory could not read this. See "What could not be read" on the Overview.',
    'table-absent': 'Not present in this workspace.',
    'skipped': 'Skipped: a step it depends on did not complete.',
    'missing': 'Not in this inventory run.',
}

# ───────────────────────────── classification (suggestions, never decisions) ─────────────────────────────
MS_FIRST_PARTY = re.compile(r'^(Device\w*|Identity\w*|Email\w*|AAD\w*|SigninLogs|AuditLogs|OfficeActivity|AzureActivity|CloudAppEvents|SecurityAlert|SecurityIncident|'
                            r'Heartbeat|AzureDiagnostics|AzureMetrics|ThreatIntel\w*|Alert\w*|Behavior\w*|UrlClickEvents|MicrosoftGraphActivityLogs|Usage|Operation|'
                            r'SentinelHealth|SentinelAudit|Watchlist|Anomalies|LAQueryLogs|IntuneAuditLogs|IntuneDevices|AzureFirewall\w*|AZFW\w*|StorageBlobLogs|AppServiceHTTPLogs|DCRLogErrors|DCRLogTroubleshooting)$')
ROUTE_CANDIDATE = re.compile(r'^(CommonSecurityLog|Syslog|SecurityEvent|WindowsEvent|Event|DnsEvents|ASim\w+|W3CIISLog|WindowsFirewall|DhcpEvents|\w+_CL)$')
# Tables an ASIM parser family can read. Approximate by design: the report only uses it to avoid suggesting a table nothing reads.
ASIM_FAMILIES = {
    'NetworkSession': 'CommonSecurityLog Syslog DeviceNetworkEvents SecurityEvent WindowsEvent Event AzureDiagnostics VMConnection AWSVPCFlow WindowsFirewall',
    'Dns': 'DnsEvents ASimDnsActivityLogs CommonSecurityLog Syslog DeviceEvents DeviceNetworkEvents Event',
    'WebSession': 'CommonSecurityLog Syslog AzureDiagnostics W3CIISLog',
    'Authentication': 'SigninLogs AADNonInteractiveUserSignInLogs AADServicePrincipalSignInLogs AADManagedIdentitySignInLogs SecurityEvent WindowsEvent Syslog DeviceLogonEvents IdentityLogonEvents OfficeActivity AWSCloudTrail',
    'Process': 'SecurityEvent WindowsEvent Event DeviceProcessEvents DeviceEvents Syslog',
    'FileEvent': 'DeviceFileEvents SecurityEvent WindowsEvent Event AzureDiagnostics',
    'RegistryEvent': 'DeviceRegistryEvents SecurityEvent WindowsEvent Event',
    'AuditEvent': 'AzureActivity CommonSecurityLog Syslog SecurityEvent Event AWSCloudTrail OfficeActivity',
    'UserManagement': 'SecurityEvent WindowsEvent Syslog AuditLogs',
    'Dhcp': 'DhcpEvents Syslog',
}
# What a table usually is, as words to find the matching source in the onboarding tracker (Microsoft schema knowledge, customer-agnostic).
TABLE_HINTS = [(r'^SecurityEvent$|^WindowsEvent$', 'windows security events'), (r'^(SigninLogs|AADNonInteractiveUserSignInLogs)$', 'entra sign-in'),
               (r'^AuditLogs$', 'entra'), (r'^Device(?!Tvm)\w*Events$|^DeviceInfo$', 'defender endpoint'), (r'^DeviceTvm', 'defender vulnerability'),
               (r'^Identity\w+', 'defender identity'), (r'^CloudAppEvents$', 'defender cloud apps'), (r'^OfficeActivity$', 'office 365 audit'),
               (r'^(DnsEvents|ASimDnsActivityLogs)$', 'dns server'), (r'meraki', 'meraki'), (r'^Tenable', 'tenable vulnerability'), (r'^Abnormal', 'abnormal'),
               (r'^Email\w+', 'defender office'), (r'^SecurityAlert$', 'defender cloud')]
STOP = {'the', 'and', 'via', 'for', 'logs', 'log', 'microsoft', 'security', 'events', 'event', 'audit', 'per', 'other', 'firewalls', 'firewall', 'api', 'push', 'pull'}

CONNECTOR_NAMES = {'MicrosoftThreatProtection': 'Microsoft Defender XDR', 'MicrosoftDefenderAdvancedThreatProtection': 'Microsoft Defender for Endpoint',
                   'AzureAdvancedThreatProtection': 'Microsoft Defender for Identity', 'MicrosoftCloudAppSecurity': 'Microsoft Defender for Cloud Apps',
                   'OfficeATP': 'Microsoft Defender for Office 365', 'AzureActiveDirectoryIdentityProtection': 'Microsoft Entra ID Protection',
                   'AzureActiveDirectory': 'Microsoft Entra ID', 'Office365': 'Microsoft 365', 'AzureSecurityCenter': 'Microsoft Defender for Cloud',
                   'ThreatIntelligence': 'Threat intelligence platforms', 'ThreatIntelligenceTaxii': 'Threat intelligence (TAXII)', 'AzureActivity': 'Azure Activity'}
ROUTES = ['Route through Abstract', 'Route through Abstract, lake only', 'Keep native', 'Retire', 'Review', 'To discuss', 'No data']
DECISIONS = ['Route through Abstract', 'Route through Abstract, lake only', 'Keep native', 'Retire', 'To discuss']
ROUTE_COLOR = {'Route through Abstract': PINK, 'Route through Abstract, lake only': PINK2, 'Keep native': BLUE, 'Retire': MUTED, 'Review': AMBER, 'To discuss': INK2, 'No data': 'A9A7B3'}


def words(s):
    return {w for w in re.findall(r'[a-z0-9]+', s.lower().replace('big-ip', 'bigip').replace('sign-in', 'signin')) if len(w) > 1 and w not in STOP}


class Tracker:
    """Source names from the onboarding tracker's Data sources sheet, for the 'Matching tracker source' column."""
    def __init__(self, path):
        self.names = []
        if not path:
            return
        from openpyxl import load_workbook
        ws = load_workbook(path, read_only=True)['Data sources']
        rows = list(ws.iter_rows(min_row=1, max_row=200, max_col=1, values_only=True))
        hdr = next((i for i, (v,) in enumerate(rows) if v == 'Data source'), None)
        if hdr is not None:
            self.names = [v for (v,) in rows[hdr + 1:] if v and str(v).strip()]

    def match(self, text):
        q = words(text)
        if not q:
            return ''
        best, score = '', 0
        for n in self.names:
            s = len(q & words(n))
            if s > score or (s == score and s and len(n) < len(best)):
                best, score = n, s
        return best if score >= min(2, len(q)) else ''


# ───────────────────────────── workbook helpers ─────────────────────────────
def dark(ws, cols, rows, widths):
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.tabColor = PINK
    for c in range(1, cols + 1):
        ws.column_dimensions[get_column_letter(c)].width = widths.get(c, 14)
    for r in range(1, rows + 1):
        for c in range(1, cols + 1):
            ws.cell(r, c).fill = fill(BG)
            ws.cell(r, c).font = f()


def banner(ws, banners, key, width_px=1150):
    p = banners / f'banner-{key}.png'
    if not p.exists():
        ws.cell(1, 1, key.title()).font = f(22, True)
        return
    img = Image(str(p))
    ow, oh = img.width, img.height
    img.width, img.height = width_px, int(width_px * oh / ow)
    ws.add_image(img, 'A1')
    ws.row_dimensions[1].height = img.height * 0.75 + 4


def section(ws, r, title, sub='', span=10):
    ws.cell(r, 1, title).font = f(16, True)
    for c in range(1, span + 1):
        ws.cell(r, c).border = Border(bottom=Side(style='medium', color=PINK))
    if sub:
        ws.cell(r + 1, 1, sub).font = f(11, italic=True, color=MUTED)
    return r + (2 if sub else 1)


def header(ws, r, heads, color=PINK):
    for j, h in enumerate(heads, 1):
        c = ws.cell(r, j, h)
        c.font = f(12, True, BG)
        c.fill = fill(color)
        c.alignment = Alignment(vertical='center', wrap_text=True)
    ws.row_dimensions[r].height = 30


def put(ws, r, values, fmt=None, wrap_cols=()):
    for j, v in enumerate(values, 1):
        c = ws.cell(r, j, v)
        c.fill = fill(SURF if r % 2 else SURF2)
        c.border = Border(bottom=thin)
        c.font = f(12)
        c.alignment = Alignment(vertical='top', wrap_text=j in wrap_cols)
        if fmt and j in fmt:
            c.number_format = fmt[j]


def notice(ws, r, area_status_text):
    ws.cell(r, 1, area_status_text).font = f(12, True, AMBER)
    return r + 1


def color_words(ws, rng, mapping):
    for w, c in mapping.items():
        ws.conditional_formatting.add(rng, CellIsRule(operator='equal', formula=[f'"{w}"'], font=Font(name=FONT, color=c, bold=True)))


def dropdown(ws, rng, listname):
    d = DataValidation(type='list', formula1=f'=L_{listname}', allow_blank=True, showErrorMessage=False)
    d.add(rng)
    ws.add_data_validation(d)


def style_chart(ch, title):
    ch.title = title
    ch.style = 10
    ch.legend = None
    ch.height, ch.width = 8.5, 15.5
    cp = CharacterProperties(sz=1100, solidFill=INK2, latin=DFont(typeface=FONT))
    ch.graphical_properties = GraphicalProperties(solidFill=SURF, ln=LineProperties(solidFill=LINE))
    ch.plot_area.graphicalProperties = GraphicalProperties(solidFill=SURF, ln=LineProperties(noFill=True))
    ch.title.tx.rich.p[0].pPr = ParagraphProperties(defRPr=CharacterProperties(sz=1400, b=True, solidFill=INK, latin=DFont(typeface=FONT)))
    for ax in (getattr(ch, 'x_axis', None), getattr(ch, 'y_axis', None)):
        if ax is None:
            continue
        ax.txPr = RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), endParaRPr=cp)])
        ax.graphicalProperties = GraphicalProperties(ln=LineProperties(solidFill=LINE))
        ax.majorGridlines = None
        ax.delete = False
    return ch


def bar_chart(ws_data, cat_col, val_col, r_a, r_b, title, color, anchor, ws_to):
    ch = BarChart()
    ch.type, ch.grouping, ch.gapWidth = 'bar', 'clustered', 50
    ch.add_data(Reference(ws_data, min_col=val_col, min_row=r_a, max_row=r_b), titles_from_data=False)
    ch.set_categories(Reference(ws_data, min_col=cat_col, min_row=r_a, max_row=r_b))
    s = ch.series[0]
    s.graphicalProperties = GraphicalProperties(solidFill=color, ln=LineProperties(noFill=True))
    s.dLbls = DataLabelList()
    s.dLbls.showVal, s.dLbls.showSerName, s.dLbls.showCatName, s.dLbls.showLegendKey, s.dLbls.showPercent = True, False, False, False, False
    s.dLbls.numFmt = '#,##0.0'
    s.dLbls.txPr = RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=CharacterProperties(sz=1100, b=True, solidFill=INK)), endParaRPr=CharacterProperties())])
    style_chart(ch, title)
    ch.x_axis.scaling.orientation = 'maxMin'  # largest at the top
    ch.y_axis.delete = True
    ws_to.add_chart(ch, anchor)


def donut_chart(ws, cat_col, val_col, r_a, r_b, colors, title, anchor):
    ch = DoughnutChart()
    ch.holeSize = 55
    ch.add_data(Reference(ws, min_col=val_col, min_row=r_a, max_row=r_b), titles_from_data=False)
    ch.set_categories(Reference(ws, min_col=cat_col, min_row=r_a, max_row=r_b))
    s = ch.series[0]
    for i, colr in enumerate(colors):
        pt = DataPoint(idx=i)
        pt.graphicalProperties = GraphicalProperties(solidFill=colr, ln=LineProperties(solidFill=SURF))
        s.dPt.append(pt)
    style_chart(ch, title)
    ch.legend = Legend()
    ch.legend.position = 'r'
    ch.legend.txPr = RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=CharacterProperties(sz=1100, solidFill=INK2)), endParaRPr=CharacterProperties())])
    ws.add_chart(ch, anchor)


# ───────────────────────────── build ─────────────────────────────
def build(kit, customer, tracker, out, today, banners, prices=None):
    wb = Workbook()
    ws_o = wb.active
    ws_o.title = 'Overview'
    ws_t, ws_d, ws_c, ws_r, ws_x, ws_y = (wb.create_sheet(n) for n in ('Tables and decisions', 'Devices', 'Connectors and collection', 'Detections', 'Cost and options', 'Deployment readiness'))
    ws_l = wb.create_sheet('Lists')
    sample_note = 'SAMPLE DATA: invented except the largest table volumes. Do not share.' if kit.sample else ''

    # lists (hidden): drive the dropdowns
    dark(ws_l, 3, 20, {1: 34, 2: 34})
    for j, (name, items) in enumerate([('Decision', DECISIONS), ('Route', ROUTES)], 1):
        ws_l.cell(1, j, name).font = f(12, True, PINK)
        for i, v in enumerate(items, 2):
            ws_l.cell(i, j, v)
        L = get_column_letter(j)
        wb.defined_names[f'L_{name}'] = DefinedName(f'L_{name}', attr_text=f'Lists!${L}$2:${L}${len(items) + 1}')
    ws_l.sheet_state = 'hidden'

    # ── data prep ──
    tables = kit.rows('tables.csv')
    conns = kit.rows('data_connectors.csv')
    flows = kit.rows('dcr_dataflows.csv')
    rmap = kit.rows('rule_table_map.csv')
    rules = kit.rows('analytic_rules.csv')
    enabled_rules = {r['DisplayName'] for r in rules if yes(r.get('Enabled'))}
    live_conns = [c for c in conns if not (c.get('Kind') == 'StaticUI' and not (c.get('DataTypeStates') or c.get('UiDataTypeNames')))]
    tables_with_data = {t['TableName'] for t in tables if num(t.get('BillableGB')) + num(t.get('FreeGB')) > 0} | (
        {'CommonSecurityLog'} if kit.rows('cef_senders.csv') else set()) | ({'Syslog'} if kit.rows('syslog_senders.csv') else set())

    def conn_state(c):
        if c.get('DataTypeStates'):
            return 'Connected'
        fills = {x.strip() for x in (c.get('UiDataTypeNames') or '').split(';') if x.strip()}
        if c.get('LastUsageRecordUtcForUiDataTypes') or fills & tables_with_data:
            return 'Installed, its tables receive data'
        return 'Installed, no data in its tables'
    n_connected = sum(1 for c in live_conns if conn_state(c) != 'Installed, no data in its tables')
    by_table_conn = {}
    for c in conns:
        for t in filter(None, (c.get('UiDataTypeNames') or '').split(';') + [c.get('DestinationTable') or '']):
            by_table_conn.setdefault(t.strip(), set()).add(c.get('Title') or c.get('Name'))
    for fl in flows:
        if fl.get('OutputTable') and yes(fl.get('SendsToThisWorkspace', 'true')):
            by_table_conn.setdefault(fl['OutputTable'], set()).add(f"Collection rule {fl.get('DcrName')}")
    direct, via_asim = {}, {}
    for m in rmap:
        if not yes(m.get('Enabled')):
            continue
        if m.get('ReferenceType') == 'table' and m.get('MatchType') == 'table-position':
            direct.setdefault(m['Reference'], set()).add(m['RuleName'])
        elif m.get('ReferenceType') == 'function':
            fam = next((k for k in ASIM_FAMILIES if k.lower() in m['Reference'].lower()), None)
            for t in (ASIM_FAMILIES.get(fam) or '').split():
                via_asim.setdefault(t, set()).add(m['Reference'])

    asim_any = sorted({m['Reference'] for m in rmap if m.get('ReferenceType') == 'function' and yes(m.get('Enabled'))})
    # Assessment (assess.py): dependencies through parsers, who can write each table, list-price cost.
    deps_all = assess.Dependencies(kit)
    per_table = deps_all.per_table()
    can_write = assess.Writable()
    ws_row = (kit.rows('workspace.csv') or [{}])[0]
    prices = prices or assess.PINNED
    cap = ws_row.get('SentinelSolutionCapacityReservationLevelGB') or ws_row.get('LogAnalyticsCapacityReservationLevelGB') or ''
    a_rate, a_label = assess.analytics_rate(prices, cap)
    lake_rate = assess.LAKE_RATE(prices)
    classic = (ws_row.get('SentinelSolutionSku') or '').strip() not in ('', 'Unified')
    usage_rows = sum(1 for t in tables if num(t.get('BillableGB')) + num(t.get('FreeGB')) > 0)
    seen_elsewhere = sorted({n for n, ok in [('CommonSecurityLog', kit.rows('cef_senders.csv')), ('Syslog', kit.rows('syslog_senders.csv')),
                                             ('Heartbeat', kit.rows('agents.csv'))] if ok})
    usage_gap = '' if usage_rows or kit.status('tables') != 'ok' else (
        f'Azure has not recorded any usage for this workspace in the last {kit.days} days, so table volumes are not available. '
        'This is normal for a workspace created in the last day or two: volumes appear after its first complete day. '
        + (f'Other reads show data arriving in: {", ".join(seen_elsewhere)}.' if seen_elsewhere else ''))
    trows, no_data_builtin = [], 0
    for t in tables:
        name = t['TableName']
        bill, free = num(t.get('BillableGB')), num(t.get('FreeGB'))
        per_day = num(t.get('BillableGBPerDay')) or bill / kit.days
        n_direct, asim = len(direct.get(name, ())), sorted(via_asim.get(name, ()))
        if name.endswith('_CL') and not asim and asim_any:
            asim = ['vendor ASIM parsers (check)']
        has_data = yes(t.get('HasDataInWindow')) or bill + free > 0
        if not has_data and not name.endswith('_CL'):
            no_data_builtin += 1
            continue
        dd = per_table.get(name, {})
        wclass = can_write(name)
        if not has_data:
            route, why = 'No data', f'Custom table with no data in the last {kit.days} days.'
        else:
            route, why = assess.suggest(name, per_day, bill, free, dd, name in deps_all.ueba | deps_all.ueba_maybe, wclass, deps_all.complete, kit.days, can_write.aux_ok(name), t.get('Plan') or '')
        rate = assess.plan_rate(prices, t.get('Plan') or 'Analytics', cap)
        monthly = round(per_day * assess.DAYS_PER_MONTH * rate, 2)
        lake_monthly = round(per_day * assess.DAYS_PER_MONTH * lake_rate, 2) if wclass != 'no' and can_write.aux_ok(name) else None
        if deps_all.source == 'content_table_map':  # kit 1.1: resolved through parsers; 1.0 zips keep the old approximation
            n_direct, asim = len(dd.get('rules_direct', ())), sorted(dd.get('rules_parser', ()))
        hint = next((h for p, h in TABLE_HINTS if re.search(p, name, re.I)), name.replace('_CL', ''))
        trows.append(dict(name=name, gb=round(per_day, 4), plan=t.get('Plan') or '', path=(t.get('IngestionPath') or '').split(' (')[0],
                          feed='; '.join(sorted(by_table_conn.get(name, ()))), n_direct=n_direct, asim=', '.join(asim),
                          ret=t.get('TotalRetentionInDays') or t.get('RetentionInDays') or '', last=day(t.get('LastUsageRecordUtc')),
                          route=route, why=why, track=tracker.match(hint),
                          write=assess.WRITE_WORDS[wclass], other=', '.join(w for w, k in (('hunting', 'hunting'), ('workbooks', 'workbooks'), ('summary rules', 'summary_rules')) if dd.get(k)),
                          ueba='Yes' if name in deps_all.ueba else ('May' if name in deps_all.ueba_maybe else ''), exported=', '.join(deps_all.exports.get(name, [])),
                          monthly=monthly, lake_monthly=lake_monthly))
    trows.sort(key=lambda x: (-x['gb'], x['route'] == 'No data', x['name'].lower()))

    # ── Tables and decisions ──
    TW = {1: 40, 2: 12, 3: 11, 4: 13, 5: 16, 6: 38, 7: 13, 8: 30, 9: 12, 10: 13, 11: 30, 12: 56, 13: 30, 14: 18, 15: 30, 16: 34, 17: 30,
          18: 26, 19: 24, 20: 10, 21: 14, 22: 16, 23: 16}
    dark(ws_t, 23, max(60, len(trows) + 20), TW)
    banner(ws_t, banners, 'tables')
    ws_t.cell(2, 1, sample_note or f'Volumes are the average per day over the last {kit.days} days. "Suggested route" is a starting point; set "Your decision" and the Overview charts follow it.').font = f(12, italic=True, color=AMBER if sample_note else INK2)
    st = kit.status('tables')
    r = 4
    if STATUS_WORDS.get(st):
        r = notice(ws_t, r, f'Tables: {STATUS_WORDS[st]} {kit.note("tables")}'.strip())
    if usage_gap:
        c_ = ws_t.cell(r, 1, usage_gap)
        c_.font = f(12, True, AMBER)
        c_.alignment = Alignment(wrap_text=True, vertical='top')
        ws_t.merge_cells(start_row=r, start_column=1, end_row=r, end_column=12)
        ws_t.row_dimensions[r].height = 48
        r += 2
    TH = ['Table', 'GB per day', 'Share', 'Plan', 'Arrives through', 'Fed by', 'Detections reading it', 'Detections reading it through parsers', 'Retention (days)', 'Last data',
          'Suggested route', 'Why', 'Your decision', 'Owner', 'Notes', 'Matching tracker source', 'Route (yours, else suggested)',
          'Logs Ingestion API accepts it', 'Also read by', 'UEBA', 'Exported to', 'USD per month (list)', 'USD per month if lake only']
    header(ws_t, r, TH)
    T0 = r + 1
    TN = T0 + max(len(trows), 1) - 1
    for i, x in enumerate(trows):
        rr = T0 + i
        put(ws_t, rr, [x['name'], x['gb'], f'=IFERROR(B{rr}/SUM($B${T0}:$B${TN}),0)', x['plan'], x['path'], x['feed'], x['n_direct'], x['asim'], x['ret'], x['last'],
                       x['route'], x['why'], None, None, None, x['track'], f'=IF(M{rr}="",K{rr},M{rr})',
                       x['write'], x['other'], x['ueba'], x['exported'], x['monthly'], x['lake_monthly']],
            fmt={2: SMALL_GB, 3: '0.0%', 7: '0', 22: '#,##0', 23: '#,##0'}, wrap_cols=(6, 8, 12, 15))
        ws_t.cell(rr, 1).font = f(12, True)
        for j in (13, 14, 15):
            ws_t.cell(rr, j).fill = fill(INPUT)
    if not trows:
        put(ws_t, T0, ['No volumes yet: see the note above.' if usage_gap else 'No tables with data in this run.'] + [''] * 22)
    dropdown(ws_t, f'M{T0}:M{TN + 30}', 'Decision')
    color_words(ws_t, f'K{T0}:K{TN}', ROUTE_COLOR)
    color_words(ws_t, f'M{T0}:M{TN + 30}', ROUTE_COLOR)
    color_words(ws_t, f'Q{T0}:Q{TN}', ROUTE_COLOR)
    ws_t.freeze_panes = ws_t.cell(T0, 2)
    ws_t.auto_filter.ref = f'A{T0 - 1}:W{TN}'
    ws_t.column_dimensions['Q'].hidden = False
    asim_row = TN + 2
    ws_t.cell(asim_row, 1, '"Detections reading it" counts enabled rules that name the table. "Through parsers" lists enabled rules that reach it through a workspace parser or a Microsoft ASIM parser '
                           '(Microsoft\'s parser-to-table map is read from its public parser code, so treat it as a strong hint). ' +
                           ('' if deps_all.complete else 'This run could not read everything that uses the tables, so nothing is suggested for the lake or retirement. ') +
                           f'Costs are list prices ({prices.get("source")}, {prices.get("region")}, {prices.get("retrieved")}): analytics at {a_label}, ${a_rate:,.2f} per GB; lake only ${lake_rate:,.2f} per GB. '
                           'Discounts and benefits are not applied here; see Cost and options.').font = f(11, italic=True, color=MUTED)
    if no_data_builtin:
        ws_t.cell(asim_row + 1, 1, f'{no_data_builtin} built-in tables are defined in the workspace but received no data in the last {kit.days} days; they are left out.').font = f(11, italic=True, color=MUTED)

    # ── Devices ──
    DW = {1: 36, 2: 30, 3: 12, 4: 10, 5: 30, 6: 13, 7: 34, 8: 30, 9: 22}
    dark(ws_d, 9, 160, DW)
    banner(ws_d, banners, 'devices')
    ws_d.cell(2, 1, sample_note or f'Measured over the last {kit.device_days} complete day(s), shown per day. One row per CEF vendor and product, then one row per Syslog host.').font = f(12, italic=True, color=AMBER if sample_note else INK2)
    r = section(ws_d, 4, 'CEF devices (CommonSecurityLog)', 'Grouped by the vendor and product each device puts in its CEF header.', 9)
    cef = {}
    for x in kit.rows('cef_senders.csv'):
        k = ((x.get('DeviceVendor') or '').strip(), (x.get('DeviceProduct') or '').strip())
        a = cef.setdefault(k, dict(gb=0.0, dev=set(), col=set(), last=''))
        a['gb'] += num(x.get('BilledGB'))
        a['dev'].add(x.get('Computer') or '')
        a['col'].add(x.get('CollectorHostName') or '')
        a['last'] = max(a['last'], day(x.get('LastSeenUtc')))
    st = kit.status('cef_senders')
    if STATUS_WORDS.get(st):
        r = notice(ws_d, r, f'CEF devices: {STATUS_WORDS[st]} {kit.note("cef_senders")}'.strip())
    header(ws_d, r, ['Vendor', 'Product', 'GB per day', 'Devices', 'Collectors', 'Last seen', 'Matching tracker source', 'Your decision', 'Owner'])
    C0 = r + 1
    crow = sorted(cef.items(), key=lambda kv: -kv[1]['gb'])
    for i, ((v, p), a) in enumerate(crow):
        rr = C0 + i
        put(ws_d, rr, [v or '(vendor not set in the CEF header)', p or '(product not set)', round(a['gb'] / kit.device_days, 3), len(a['dev'] - {''}),
                       ', '.join(sorted(a['col'] - {''})), a['last'], tracker.match(f'{v} {p}') if (v or p) else '', None, None], fmt={3: SMALL_GB}, wrap_cols=(5,))
        ws_d.cell(rr, 1).font = f(12, True, AMBER if not v else INK)
        for j in (8, 9):
            ws_d.cell(rr, j).fill = fill(INPUT)
    CN = C0 + max(len(crow), 1) - 1
    if not crow and st == 'ok':
        put(ws_d, C0, ['No CEF devices sent data in the window.'] + [''] * 8)
    if crow:
        pass
    dropdown(ws_d, f'H{C0}:H{CN + 10}', 'Decision')
    color_words(ws_d, f'H{C0}:H{CN + 10}', ROUTE_COLOR)
    r = section(ws_d, CN + 3, 'Syslog hosts', '', 9)
    st = kit.status('syslog_senders')
    if STATUS_WORDS.get(st):
        r = notice(ws_d, r, f'Syslog hosts: {STATUS_WORDS[st]} {kit.note("syslog_senders")}'.strip())
    header(ws_d, r, ['Host', 'Processes', 'GB per day', 'Facility', 'Collector', 'Last seen', 'Matching tracker source', 'Your decision', 'Owner'], BLUE)
    S0 = r + 1
    srows = sorted(kit.rows('syslog_senders.csv'), key=lambda x: -num(x.get('BilledGB')))
    for i, x in enumerate(srows):
        rr = S0 + i
        host = x.get('HostName') or x.get('Computer') or ''
        put(ws_d, rr, [host, (x.get('ProcessNames') or '').strip('[]').replace('"', ''), round(num(x.get('BilledGB')) / kit.device_days, 3), x.get('Facility') or '',
                       x.get('CollectorHostName') or '', day(x.get('LastSeenUtc')), tracker.match(f"{host} {x.get('ProcessNames') or ''}"), None, None], fmt={3: SMALL_GB})
        for j in (8, 9):
            ws_d.cell(rr, j).fill = fill(INPUT)
    SN = S0 + max(len(srows), 1) - 1
    if not srows and st == 'ok':
        put(ws_d, S0, ['No Syslog hosts sent data in the window.'] + [''] * 8)
    dropdown(ws_d, f'H{S0}:H{SN + 10}', 'Decision')
    color_words(ws_d, f'H{S0}:H{SN + 10}', ROUTE_COLOR)
    ws_d.freeze_panes = 'A4'

    # ── Connectors and collection ──
    CW = {1: 42, 2: 46, 3: 16, 4: 16, 5: 30, 6: 14, 7: 14}
    dark(ws_c, 7, 260, CW)
    banner(ws_c, banners, 'connectors')
    if sample_note:
        ws_c.cell(2, 1, sample_note).font = f(12, italic=True, color=AMBER)
    r = section(ws_c, 4, 'Data connectors', 'Connected data connectors and the tables they fill. Health comes from the SentinelHealth table when it is switched on.', 7)
    st = kit.status('data_connectors')
    if STATUS_WORDS.get(st):
        r = notice(ws_c, r, f'Data connectors: {STATUS_WORDS[st]} {kit.note("data_connectors")}'.strip())
    health = {h.get('ConnectorName'): h for h in kit.rows('connector_health.csv')}
    hst = kit.status('connector_health')
    sh = next((t for t in tables if t.get('TableName') == 'SentinelHealth'), None)
    if hst == 'ok' and not health and (sh is None or not yes(sh.get('HasDataInWindow'))):
        hst = 'table-absent'  # the table exists but holds nothing: health monitoring is not switched on
    header(ws_c, r, ['Connector', 'Tables', 'Publisher', 'Last data', 'Health', 'Failures', 'Successes'])
    r += 1
    def ctitle(c):
        return c.get('Title') or CONNECTOR_NAMES.get(c.get('Name')) or CONNECTOR_NAMES.get(c.get('Kind')) or c.get('Name') or ''
    pages = sorted({ctitle(c) for c in conns if c not in live_conns} - {ctitle(c) for c in live_conns})
    for c in sorted(live_conns, key=lambda c: ctitle(c).lower()):
        title = ctitle(c)
        page_only = False
        h = health.get(title) or health.get(c.get('Name')) or {}
        if not h:  # SentinelHealth names some connectors <kind>-<data type>, e.g. MicrosoftThreatProtection-MTPAlerts
            parts = [v for k, v in health.items() if k and (k.startswith(f"{c.get('Kind')}-") or k.startswith(f"{c.get('Name')}-"))]
            if parts:
                h = dict(parts[0], LastStatus='Failure' if any(x.get('LastStatus') == 'Failure' for x in parts) else parts[0].get('LastStatus'))
        hword = conn_state(c) + '. Health: ' + (h.get('LastStatus') or ('monitoring off' if hst == 'table-absent' else 'not reported' if hst == 'ok' else 'not read'))
        put(ws_c, r, [title, (c.get('UiDataTypeNames') or c.get('DestinationTable') or c.get('DataTypeStates') or '').replace(';', ', ').replace('=enabled', ''), c.get('Publisher') or '',
                      day(c.get('LastUsageRecordUtcForUiDataTypes')), hword + (f": {h.get('LastReason')}" if h.get('LastReason') else ''),
                      h.get('Failures') or '', h.get('Successes') or ''], wrap_cols=(1, 2, 5))
        if '[Deprecated]' in title:
            ws_c.cell(r, 1).font = f(12, True, AMBER)
        if page_only:
            for j in (1, 5):
                ws_c.cell(r, j).font = f(12, color=MUTED)
        r += 1
    if not live_conns and kit.status('data_connectors') == 'ok':
        put(ws_c, r, ['No data connectors are set up.'] + [''] * 6)
        r += 1
    if pages:
        c_ = ws_c.cell(r, 1, 'Listed in the connector gallery with no connection set: ' + ', '.join(pages) + '.')
        c_.font = f(11, italic=True, color=MUTED)
        c_.alignment = Alignment(wrap_text=True, vertical='top')
        ws_c.merge_cells(start_row=r, start_column=1, end_row=r, end_column=7)
        ws_c.row_dimensions[r].height = 16 * (1 + len(c_.value) // 150)
        r += 1
    ws_c.conditional_formatting.add(f'E5:E{r}', FormulaRule(formula=['ISNUMBER(SEARCH("Failure",E5))'], font=Font(name=FONT, color=PINK, bold=True)))
    ws_c.conditional_formatting.add(f'E5:E{r}', FormulaRule(formula=['ISNUMBER(SEARCH("no data",E5))'], font=Font(name=FONT, color=AMBER)))
    ws_c.conditional_formatting.add(f'E5:E{r}', FormulaRule(formula=['OR(LEFT(E5,9)="Connected",ISNUMBER(SEARCH("receive data",E5)))'], font=Font(name=FONT, color=TEAL)))
    r = section(ws_c, r + 1, 'Agents', 'Machines that sent a heartbeat. The legacy Log Analytics agent (MMA) is retired by Microsoft; machines still on it need moving.', 7)
    st = kit.status('agents')
    if STATUS_WORDS.get(st):
        r = notice(ws_c, r, f'Agents: {STATUS_WORDS[st]} {kit.note("agents")}'.strip())
    header(ws_c, r, ['Machine', 'Agent', 'OS', 'Last heartbeat', 'Version', '', ''], BLUE)
    A0 = r + 1
    agents = sorted(kit.rows('agents.csv'), key=lambda a: (a.get('AgentType') != 'AMA', a.get('Computer') or ''))
    for i, a in enumerate(agents):
        agent = 'AMA' if a.get('AgentType') == 'AMA' else 'Legacy agent (MMA)' if (a.get('AgentType') or '').startswith('Direct') else (a.get('AgentType') or '')
        put(ws_c, A0 + i, [a.get('Computer'), agent, ' '.join(filter(None, [a.get('OSType'), a.get('OSName')])), day(a.get('LastHeartbeatUtc')), a.get('AgentVersion') or '', '', ''])
    if not agents and kit.status('agents') == 'ok':
        put(ws_c, A0, [f'No machine sent a heartbeat in the last {kit.days} days.'] + [''] * 6)
    AN = A0 + max(len(agents), 1) - 1
    color_words(ws_c, f'B{A0}:B{AN}', {'AMA': TEAL, 'Legacy agent (MMA)': AMBER})
    r = section(ws_c, AN + 2, 'Collection rules (DCRs) sending to this workspace', '', 7)
    st = kit.status('dcrs')
    if STATUS_WORDS.get(st):
        r = notice(ws_c, r, f'Collection rules: {STATUS_WORDS[st]} {kit.note("dcrs")}'.strip())
    here = [fl for fl in flows if yes(fl.get('SendsToThisWorkspace', 'true'))]
    elsewhere = len({fl.get('DcrId') for fl in flows} - {fl.get('DcrId') for fl in here})
    if elsewhere:
        ws_c.cell(r, 1, f'{elsewhere} other collection rule(s) in the same subscriptions send to a different workspace and are left out.').font = f(11, italic=True, color=MUTED)
        r += 1
    header(ws_c, r, ['Collection rule', 'Stream to table', 'Kind', 'Source type', 'Transformation', '', ''], BLUE)
    r += 1
    if not here and kit.status('dcrs') == 'ok':
        put(ws_c, r, ['No collection rule sends to this workspace.'] + [''] * 6)
        r += 1
    for fl in here:
        tk = (fl.get('TransformKql') or '').strip()
        put(ws_c, r, [fl.get('DcrName'), f"{fl.get('InputStream')} to {fl.get('OutputTable') or fl.get('OutputStream')}", fl.get('DcrKind') or '', fl.get('DataSourceTypes') or '',
                      'None (passes everything)' if tk in ('', 'source') else tk if len(tk) <= 160 else tk[:157] + '...', '', ''], wrap_cols=(2, 5))
        r += 1
    r = section(ws_c, r + 1, 'Content Hub solutions', 'Installed solutions; an update means newer connectors, parsers or rules are available.', 7)
    st = kit.status('content_hub')
    if STATUS_WORDS.get(st):
        r = notice(ws_c, r, f'Content Hub: {STATUS_WORDS[st]} {kit.note("content_hub")}'.strip())
    header(ws_c, r, ['Solution', 'Installed', 'Latest', 'Update available', '', '', ''], MUTED)
    H0 = r + 1
    hub = kit.rows('content_hub_solutions.csv')
    if not hub and kit.status('content_hub') == 'ok':
        put(ws_c, H0, ['No Content Hub solutions are installed.', '', '', '', '', '', ''])
    for i, s in enumerate(sorted(hub, key=lambda s: (not yes(s.get('UpdateAvailable')), s.get('DisplayName') or ''))):
        put(ws_c, H0 + i, [s.get('DisplayName'), s.get('InstalledVersion') or '', s.get('LatestCatalogVersion') or '', 'Yes' if yes(s.get('UpdateAvailable')) else 'No', '', '', ''], wrap_cols=(1,))
    color_words(ws_c, f'D{H0}:D{H0 + len(hub)}', {'Yes': AMBER, 'No': MUTED})
    ws_c.freeze_panes = 'A4'

    # ── Detections ──
    RW = {1: 52, 2: 16, 3: 12, 4: 12, 5: 46, 6: 30, 7: 30}
    dark(ws_r, 7, max(80, len(rules) + 20), RW)
    banner(ws_r, banners, 'detections')
    ws_r.cell(2, 1, sample_note or 'Tables are found by matching table names in each rule\'s query and then following the workspace parsers and Microsoft ASIM parsers it calls. Microsoft\'s parsers for a schema read every source of that schema.').font = f(12, italic=True, color=AMBER if sample_note else INK2)
    r = 4
    st = kit.status('analytic_rules')
    if STATUS_WORDS.get(st):
        r = notice(ws_r, r, f'Analytics rules: {STATUS_WORDS[st]} {kit.note("analytic_rules")}'.strip())
    header(ws_r, r, ['Rule', 'Kind', 'Enabled', 'Severity', 'Tables it reads', 'Parsers it calls, and the tables they read', 'Tactics'])
    R0 = r + 1
    for i, x in enumerate(sorted(rules, key=lambda x: (not yes(x.get('Enabled')), x.get('DisplayName') or ''))):
        refs = deps_all.edges.get(('AnalyticsRule', x.get('DisplayName')), [])
        reached = deps_all.tables_of(refs) if refs else {}
        funcs = [ref for t_, ref in refs if t_ == 'function'] or [f_ for f_ in (x.get('FunctionsReferenced') or '').split(';') if f_]
        via = sorted(t_ for t_, how in reached.items() if how == 'parser' and t_ in tables_with_data) or sorted(t_ for t_, how in reached.items() if how == 'parser')[:12]
        put(ws_r, R0 + i, [x.get('DisplayName'), x.get('Kind'), 'Yes' if yes(x.get('Enabled')) else 'No', x.get('Severity') or '',
                           (x.get('TablesReferenced') or '').replace(';', ', ') or ('Built in, no query' if x.get('Kind') in ('Fusion', 'MicrosoftSecurityIncidentCreation', 'MLBehaviorAnalytics', 'ThreatIntelligence') else ''),
                           (', '.join(funcs) + (f' → {", ".join(via)}' if via else '')) if funcs else '', (x.get('Tactics') or '').replace(';', ', ')], wrap_cols=(1, 5, 6, 7))
    RN = R0 + max(len(rules), 1) - 1
    color_words(ws_r, f'C{R0}:C{RN}', {'Yes': TEAL, 'No': MUTED})
    ws_r.freeze_panes = ws_r.cell(R0, 2)
    ws_r.auto_filter.ref = f'A{R0 - 1}:G{RN}'

    # ── Overview ──
    OW = {1: 3, 2: 24, 3: 24, 4: 24, 5: 24, 6: 24, 7: 24, 8: 3, 9: 3, 10: 3, 11: 3, 12: 3, 13: 3, 14: 3, 15: 3, 16: 3, 17: 36, 18: 14}
    dark(ws_o, 18, 90, OW)
    banner(ws_o, banners, 'overview')
    ws_name = next(iter(kit.rows('workspace.csv')), {})
    sku = ws_name.get('LogAnalyticsSku') or ''
    tier = f"{sku} {ws_name.get('LogAnalyticsCapacityReservationLevelGB')} GB/day" if sku == 'CapacityReservation' else sku or 'not read'
    ws_o.cell(2, 2, sample_note or f"Workspace {ws_name.get('WorkspaceName') or (kit.summary.get('parameters') or {}).get('workspaceName', '')}. "
                                  f"Pricing tier: {tier}. Sentinel pricing: {ws_name.get('SentinelSolutionSku') or 'not read'}. Retention: {ws_name.get('RetentionInDays') or '?'} days.").font = f(12, italic=True, color=AMBER if sample_note else INK2)
    T = "'Tables and decisions'"
    kpis = [('Billable GB / day', 'Not yet' if usage_gap else f'=SUM({T}!B{T0}:B{TN})', '[=0]0;[<0.1]"< 0.1";#,##0.0'),
            ('Billable tables', 'Not yet' if usage_gap else f'=COUNTIF({T}!B{T0}:B{TN},">0")', '0'),
            ('Connectors with data', n_connected, '0'),
            ('Enabled rules', len(enabled_rules), '0'),
            ('Agents AMA / legacy', f"{sum(1 for a in agents if a.get('AgentType') == 'AMA')} / {sum(1 for a in agents if (a.get('AgentType') or '').startswith('Direct'))}", '@'),
            ('CEF / Syslog sources', f'{len(cef)} / {len(srows)}', '@')]
    for j, (lab, val, fmt) in enumerate(kpis):
        c = 2 + j
        for rr in (4, 5, 6):
            ws_o.cell(rr, c).fill = fill(SURF)
        ws_o.cell(4, c).border = Border(top=Side(style='thick', color=[PINK, TEAL, BLUE, AMBER, PINK2, BLUE][j]))
        ws_o.cell(4, c, lab.upper()).font = f(10, True, MUTED)
        v = ws_o.cell(5, c, val)
        v.font = f(26, True)
        v.number_format = fmt
        v.alignment = Alignment(horizontal='left')
    ws_o.row_dimensions[5].height = 40
    # chart data (column Q/R): top tables, and GB per day by route (follows "Your decision")
    DC = 17
    ws_o.cell(4, DC, 'GB per day by route').font = f(12, True, PINK)
    for i, rt in enumerate(ROUTES):
        ws_o.cell(5 + i, DC, rt).font = f(11, color=INK2)
        v = ws_o.cell(5 + i, DC + 1, f'=SUMIF({T}!Q{T0}:Q{TN},Q{5 + i},{T}!B{T0}:B{TN})')
        v.font = f(11, True)
        v.number_format = '#,##0.0'
    ws_o.cell(8, 2, 'WHERE THE VOLUME IS').font = f(12, True, PINK)
    top = min(10, len(trows))
    if top:
        bar_chart(ws_t, 1, 2, T0, T0 + top - 1, f'Top {top} tables, GB per day', PINK, 'B9', ws_o)
    if usage_gap:
        c_ = ws_o.cell(9, 2, 'Volumes appear here once Azure has recorded a full day of usage. See "What could not be read" below.')
        c_.font = f(12, True, AMBER)
    else:
        donut_chart(ws_o, DC, DC + 1, 5, 4 + len(ROUTES), [ROUTE_COLOR[x] for x in ROUTES], 'GB per day by route', 'E9')
    rr = 12 if usage_gap else 27
    if crow:
        ws_o.cell(rr, 2, 'CEF DEVICES').font = f(12, True, PINK)
        bar_chart(ws_d, 2, 3, C0, C0 + min(8, len(crow)) - 1, 'CEF products, GB per day', BLUE, f'B{rr + 1}', ws_o)
        rr += 19
    # what could not be read
    rr = section(ws_o, rr, 'What could not be read', 'Anything below is missing from this report, not empty. Fixing it usually needs one more role and a re-run.', 7)
    gaps = [(a, v) for a, v in sorted(kit.areas.items()) if (v or {}).get('status') not in ('ok', None)]
    if usage_gap:
        gaps.insert(0, ('table volumes', {'status': 'missing', 'note': usage_gap}))
    errs = kit.rows('read_errors.csv')
    if not gaps and not errs:
        ws_o.cell(rr, 2, 'Everything was read.').font = f(12, True, TEAL)
    SHORT = {'partial': 'Partly read.', 'failed': 'Not read.', 'table-absent': 'Not present in this workspace.', 'skipped': 'Skipped.', 'missing': ''}
    roles = {}
    for e in errs:
        if e.get('SuggestedRole'):
            roles.setdefault(e.get('Area') or '', set()).add(e['SuggestedRole'])
    for a in sorted(set(roles) - {g for g, _ in gaps}):
        gaps.append((a, {'status': 'partial', 'note': ''}))
    for a, v in gaps:
        need = '; '.join(sorted(roles.get(a, ())))
        note = (v.get('note') or '').strip()
        text = ' '.join(x for x in [SHORT.get(v['status'], v['status']), note, f'Needs: {need}.' if need else ''] if x)
        ws_o.cell(rr, 2, a.replace('_', ' ').capitalize()).font = f(12, True)
        ws_o.cell(rr, 2).alignment = Alignment(vertical='top')
        c_ = ws_o.cell(rr, 3, text)
        c_.font = f(12, color=INK2 if v['status'] == 'table-absent' else AMBER)
        c_.alignment = Alignment(wrap_text=True, vertical='top')
        ws_o.merge_cells(start_row=rr, start_column=3, end_row=rr, end_column=7)
        ws_o.row_dimensions[rr].height = 16 * (1 + len(text) // 95)
        rr += 1
    ws_o.cell(rr + 1, 2, f"Read-only inventory, generated {day(kit.summary.get('generatedUtc')) or today}. Volumes from the Usage table over {kit.days} days.").font = f(10, italic=True, color=MUTED)

    # ── Cost and options ──
    dark(ws_x, 8, 120, {1: 46, 2: 18, 3: 18, 4: 60})
    banner(ws_x, banners, 'cost')
    ws_x.cell(2, 1, sample_note or 'List prices for the workspace region. Your invoice can be lower: discounts, commitment tiers and benefits are applied there.').font = f(12, italic=True, color=AMBER if sample_note else INK2)
    r = section(ws_x, 4, 'Ingestion cost at list price', 'Per month, from the average daily billable volume.', 4)
    header(ws_x, r, ['Route (yours, else suggested)', 'GB per day', 'USD per month', 'Note'])
    r += 1
    T = f"'{ws_t.title}'"
    x0 = r
    for rt in ROUTES:
        put(ws_x, r, [rt, f'=SUMIF({T}!Q{T0}:Q{TN},A{r},{T}!B{T0}:B{TN})', f'=SUMIF({T}!Q{T0}:Q{TN},A{r},{T}!V{T0}:V{TN})', ''], fmt={2: '#,##0.0', 3: '#,##0'})
        r += 1
    put(ws_x, r, ['Total', f'=SUM(B{x0}:B{r - 1})', f'=SUM(C{x0}:C{r - 1})', ''], fmt={2: '#,##0.0', 3: '#,##0'})
    ws_x.cell(r, 1).font = f(12, True)
    r += 1
    put(ws_x, r, ['Lake-only rows at lake price', f'=SUMIF({T}!Q{T0}:Q{TN},"Route through Abstract, lake only",{T}!B{T0}:B{TN})',
                  f'=SUMIF({T}!Q{T0}:Q{TN},"Route through Abstract, lake only",{T}!W{T0}:W{TN})',
                  'What those rows would cost in the Sentinel data lake instead of the analytics tier.'], fmt={2: '#,##0.0', 3: '#,##0'}, wrap_cols=(4,))
    ws_x.cell(r, 4).alignment = Alignment(wrap_text=True, vertical='top', indent=1)
    r += 2
    facts = [('Pricing', f'{"Classic" if classic else "Simplified"} pricing, {a_label}' + (f' (${a_rate:,.2f} per GB effective)' if cap else '') +
              ('. Classic-tier prices are missing from the public price list in most regions, so the figures above use simplified prices.' if classic else '.')),
             ('Commitment tier', 'Savings only reach the invoice when the daily total drops below a tier step; until then the tier is paid in full.' if cap else 'None: every GB is billed at the pay-as-you-go price.')]
    ben = kit.rows('benefits_used.csv')
    st_b = kit.status('benefits_used')
    facts.append(('Benefits already applied', '; '.join(f"{b.get('BenefitType')}: {num(b.get('BenefitGB')):,.1f} GB over {kit.days} days" for b in ben) if ben else
                  ('None recorded in the Operation table.' if st_b == 'ok' else 'Not read in this run (kit 1.0 or the Operation table was not readable).')))
    g = assess.grants(kit, kit.days)
    if g['licenses_read']:
        facts.append(('Licence grant (estimate)', f"{g['licensed_users']:,} users on E5, A5, F5, G5 or E7: up to {g['grant_gb_day']:.1f} GB per day free on the Entra and Defender XDR tables. "
                      f"Those tables bill {g['eligible_user_gb_day']:.2f} GB per day here, so about {g['covered_user_gb_day']:.2f} GB per day (${g['covered_user_gb_day'] * assess.DAYS_PER_MONTH * a_rate:,.0f} a month at the rate above) is covered."))
    else:
        facts.append(('Upper bound', 'Microsoft 365 E5/E7 and Defender for Servers benefits cover parts of SigninLogs, AuditLogs, the AAD*SignInLogs tables, SecurityEvent and the Defender XDR tables. '
                                     'Those rows above are before the benefit (licences were not read in this run).'))
    if g['defender_read'] and g['p2_subscriptions']:
        facts.append(('Defender for Servers P2 (estimate)', f"{g['servers']} reporting servers on P2 subscriptions: up to {g['servers_gb_day']:.1f} GB per day on SecurityEvent and related tables; "
                      f"those bill {g['eligible_servers_gb_day']:.2f} GB per day here."))
    lake_ids = ws_row.get('SentinelDataLakeResourceIds')
    facts.append(('Sentinel data lake', 'Not read in this run.' if lake_ids in (None, 'unknown') else ('Onboarded (onboarding resource found).' if lake_ids else
                  'Unknown: no onboarding resource was found, but since September 2026 the lake can be switched on from Table management without one. Check Table management.')))
    dv = [x for x in kit.rows('soc_recommendations.csv') if x.get('RecommendationTypeId') == 'Precision_DataValue' and x.get('State') == 'Active' and x.get('TableName')]
    facts.append(('Microsoft says unused', ', '.join(sorted({x['TableName'] for x in dv})) or ('No active data-value recommendations.' if kit.status('soc_recommendations') == 'ok' else 'Not read in this run.')))
    xdr = sorted(x['name'] for x in trows if re.match(r'^(Device|Email|Identity|CloudAppEvents|UrlClickEvents|AlertEvidence|AlertInfo)', x['name']) and x['gb'] > 0)
    if xdr:
        facts.append(('Defender XDR tables', f'{", ".join(xdr)}: only Microsoft\'s connector can write these. Defender keeps 30 days of this data for hunting without ingesting it into Sentinel.'))
    r = section(ws_x, r, 'What shapes the number', '', 4)
    for k_, v_ in facts:
        ws_x.cell(r, 1, k_).font = f(12, True)
        ws_x.cell(r, 1).alignment = Alignment(vertical='top')
        c_ = ws_x.cell(r, 2, v_)
        c_.font = f(12, color=INK2)
        c_.alignment = Alignment(wrap_text=True, vertical='top')
        ws_x.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
        ws_x.row_dimensions[r].height = 16 * (1 + len(v_) // 90)
        r += 1

    # ── Deployment readiness ──
    dark(ws_y, 6, 80, {1: 24, 2: 12, 3: 60, 4: 34, 5: 30, 6: 60})
    banner(ws_y, banners, 'readiness')
    ws_y.cell(2, 1, sample_note or 'What decides how template 1 and the Abstract destination are set up, from this run. Blocker = fix before deploying; Action = someone must do something; Decide = a choice for the customer.').font = f(12, italic=True, color=AMBER if sample_note else INK2)
    header(ws_y, 4, ['Area', 'Status', 'Finding', 'Template parameter', 'Suggested value', 'Why'])
    rd = assess.readiness(kit, kit.days)
    order = {'Blocker': 0, 'Action': 1, 'Decide': 2, 'Unknown': 3, 'Ready': 4}
    for i, x in enumerate(sorted(rd, key=lambda x: order.get(x['status'], 9))):
        put(ws_y, 5 + i, [x['area'], x['status'], x['finding'], x['parameter'], x['value'], x['why']], wrap_cols=(3, 4, 5, 6))
    color_words(ws_y, f'B5:B{5 + len(rd)}', {'Blocker': PINK, 'Action': AMBER, 'Decide': BLUE, 'Unknown': MUTED, 'Ready': TEAL})
    ws_y.freeze_panes = 'B5'

    for ws in (ws_o, ws_t, ws_d, ws_c, ws_r, ws_x, ws_y):
        ws.page_setup.orientation = 'landscape'
        ws.page_setup.fitToWidth = 1
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws_o.sheet_view.zoomScale = ws_t.sheet_view.zoomScale = 100
    wb.save(out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('kit')
    ap.add_argument('--customer', required=True)
    ap.add_argument('--tracker')
    ap.add_argument('--out')
    ap.add_argument('--today', default=dt.date.today().isoformat())
    ap.add_argument('--banners', help='folder with banner-*.png; rendered with make_banners.cjs when absent')
    ap.add_argument('--offline-prices', action='store_true', help='use the pinned eastus list prices instead of the Azure Retail Prices API')
    a = ap.parse_args()
    kit = Kit(a.kit)
    banners = pathlib.Path(a.banners) if a.banners else HERE / ('img-sample' if kit.sample else 'img')
    if not (banners / 'banner-readiness.png').exists():
        subprocess.run([sys.executable, str(HERE / 'make_banners.py'), a.customer, str(banners), a.today] + (['sample'] if kit.sample else []), check=True)
    out = a.out or str(HERE / f"{a.customer} - Sentinel discovery{' (SAMPLE)' if kit.sample else ''}.xlsx")
    region = ((kit.rows('workspace.csv') or [{}])[0].get('Location') or 'eastus')
    prices = assess.PINNED if a.offline_prices else assess.fetch_prices(region)
    print(build(kit, a.customer, Tracker(a.tracker), out, a.today, banners, prices))


if __name__ == '__main__':
    main()
