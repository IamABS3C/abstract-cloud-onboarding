"""Build ../Sentinel-Inventory-Workbook.json from the marked blocks in ../queries.kql, so the workbook,
the standalone queries and (via check_kql.py) the script all carry the same KQL.

Only item kinds and query types shown on Microsoft Learn are used:
  type 1 text, type 9 parameters (param type 6 subscription picker, ARG-backed), type 11 links with style "tabs",
  type 3 query with queryType 0 (Logs, resourceType microsoft.operationalinsights/workspaces) and
  queryType 1 (Azure Resource Graph, resourceType microsoft.resourcegraph/resources, crossComponentResources),
  conditionalVisibility on selectedTab, showExportToExcel. Sources: workbooks-samples, workbooks-create-workbook.
No ARM-endpoint (queryType 12) items: see SOURCES.md for why Content Hub and the full rule list stay in the script.
Run: python3 -I build_workbook.py
"""
import json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
src = open(os.path.join(KIT, 'queries.kql'), encoding='utf-8').read()
blocks = {}
for m in re.finditer(r'^// @query (\S+) (\S+) engine=(\w+)\n(.*?)^// @end', src, re.S | re.M):
    qid, name, engine, body = m.groups()
    lines = [l for l in body.splitlines() if not l.lstrip().startswith('//')]
    blocks[qid] = {'name': name, 'engine': engine, 'kql': '\n'.join(lines).strip()}

DAY_MS = 86400000
HEALTH = 'Turn it on in Microsoft Sentinel > Settings > Auditing and health monitoring.'
# What an empty grid means, per query, so no tile is a blank box (2026-11-25: 7 of 17 were blank in a lab workspace).
NODATA = {
    'A1': 'No ingestion recorded in the last 30 complete days.',
    'A3': 'No ingestion recorded in the last 30 complete days.',
    'A4': 'No SentinelHealth rows: health monitoring is off or covers none of these connectors. ' + HEALTH,
    'A2': 'No ingestion recorded in the last 31 days.',
    'B1': 'No data collection rule with a dataflow in the selected subscriptions, or this account cannot read them.',
    'B2': 'No machine is associated with a data collection rule in the selected subscriptions. Agentless and API-based collection have none.',
    'B3': 'No data collection endpoint in the selected subscriptions.',
    'B4': 'No Microsoft Sentinel workspace in the selected subscriptions.',
    'A6': 'No agent sent a heartbeat in 31 days: no Azure Monitor Agent or legacy agent reports to this workspace.',
    'A7': 'CommonSecurityLog received nothing yesterday: no CEF sender reports to this workspace.',
    'A8': 'Syslog received nothing yesterday: no Syslog sender reports to this workspace.',
    'A5': 'No SentinelHealth rows for analytics rules: health monitoring is off. ' + HEALTH,
    'A10': 'No billable ingestion in the last 30 complete days.',
    'A9': 'No data ingestion benefit was applied in the last 31 days (none is recorded in the Operation table).',
    'B6': 'No Microsoft Sentinel workbook in the selected subscriptions.',
    'B7': 'No playbook triggered by Microsoft Sentinel in the selected subscriptions.',
    'B5': 'The Microsoft Sentinel data lake is not onboarded in the selected subscriptions.',
}


def text(md, tab=None, name=None, style=None):
    item = {'type': 1, 'content': {'json': md}, 'name': name or ('text - ' + str(len(items)))}
    if style:
        item['content']['style'] = style
    if tab:
        item['conditionalVisibility'] = {'parameterName': 'selectedTab', 'comparison': 'isEqualTo', 'value': tab}
    return item


def la(qid, title, tab, days):
    b = blocks[qid]
    assert b['engine'] == 'la', qid
    return {'type': 3, 'content': {'version': 'KqlItem/1.0', 'query': b['kql'], 'size': 0, 'title': title,
                                   'timeContext': {'durationMs': days * DAY_MS},
                                   'showExportToExcel': True, 'queryType': 0, 'resourceType': 'microsoft.operationalinsights/workspaces',
                                   'visualization': 'table', 'gridSettings': {'filter': True},
                                   'noDataMessage': NODATA[qid], 'noDataMessageStyle': 3},
            'conditionalVisibility': {'parameterName': 'selectedTab', 'comparison': 'isEqualTo', 'value': tab},
            'name': f'{qid} {b["name"]}'}


def arg(qid, title, tab):
    b = blocks[qid]
    assert b['engine'] == 'arg', qid
    return {'type': 3, 'content': {'version': 'KqlItem/1.0', 'query': b['kql'], 'size': 0, 'title': title,
                                   'showExportToExcel': True, 'queryType': 1, 'resourceType': 'microsoft.resourcegraph/resources',
                                   'crossComponentResources': ['{Subscription}'], 'visualization': 'table', 'gridSettings': {'filter': True},
                                   'noDataMessage': NODATA[qid], 'noDataMessageStyle': 3},
            'conditionalVisibility': {'parameterName': 'selectedTab', 'comparison': 'isEqualTo', 'value': tab},
            'name': f'{qid} {b["name"]}'}


items = []
items.append(text(
    '## Sentinel inventory (read-only)\n'
    'Open this from **Microsoft Sentinel > Workbooks** (or the Log Analytics workspace > Workbooks) so the Logs tabs run against that workspace. '
    'Each grid has **Export to Excel** in its toolbar.\n\n'
    'Not in this workbook, by design: the **Content Hub** list and the **full analytics rule list with the tables each rule reads**. '
    'They need Azure Resource Manager list calls that page through results, and Learn does not document the workbook format for paged ARM results. '
    '`Get-SentinelInventory.ps1` collects both (`content_hub_solutions.csv`, `analytic_rules.csv`, `rule_table_map.csv`).', name='header', style='info'))
items.append({'type': 9, 'content': {'version': 'KqlParameterItem/1.0', 'crossComponentResources': ['value::all'], 'parameters': [{
    'id': 'b3c1c6f2-6a43-4f57-9a0e-5f3f0d7d1a01', 'version': 'KqlParameterItem/1.0', 'name': 'Subscription',
    'type': 6, 'isRequired': True, 'multiSelect': True, 'quote': "'", 'delimiter': ',',
    'query': "resources\n| where type =~ 'microsoft.insights/datacollectionrules' or type =~ 'microsoft.operationalinsights/workspaces'\n| summarize count() by subscriptionId\n| order by subscriptionId asc\n| project subscriptionId, label=subscriptionId, selected=true",
    'crossComponentResources': ['value::all'], 'value': [], 'typeSettings': {'additionalResourceOptions': [], 'showDefault': False},
    'timeContext': {'durationMs': DAY_MS}, 'queryType': 1, 'resourceType': 'microsoft.resourcegraph/resources'}],
    'style': 'above', 'queryType': 1, 'resourceType': 'microsoft.resourcegraph/resources'}, 'name': 'parameters'})
tabs = [('tables', 'Tables & volume'), ('connectors', 'Connectors & health'), ('dcrs', 'DCRs'), ('agents', 'Agents'),
        ('senders', 'CEF/Syslog senders'), ('rules', 'Analytic rules'), ('cost', 'Cost & benefits'), ('content', 'Workbooks, playbooks & lake')]
items.append({'type': 11, 'content': {'version': 'LinkItem/1.0', 'style': 'tabs', 'links': [
    {'cellValue': 'selectedTab', 'linkTarget': 'parameter', 'linkLabel': label, 'subTarget': key, 'style': 'link'} for key, label in tabs]},
    'name': 'tabs'})

items.append(text('Billable and free GB per table, last 30 complete days (Usage table). Table plan, retention and Classic vs DCR-based are not in any log table; the script reads them from the Tables API.', 'tables'))
items.append(la('A1', 'Billable and free GB per table, last 30 complete days', 'tables', 32))
items.append(la('A3', 'GB per day per table', 'tables', 32))

items.append(text('SentinelHealth covers selected connectors only, and only when **Settings > Auditing and health monitoring** is on. "Failed to resolve table" means it is off. The second grid is the last Usage record per table: the "last data" signal the script joins to each connector.', 'connectors'))
items.append(la('A4', 'Data connector health (SentinelHealth)', 'connectors', 31))
items.append(la('A2', 'Last data received per table (Usage)', 'connectors', 31))

items.append(text('Data collection rules, endpoints and associations in the selected subscriptions (Azure Resource Graph). Only resources this account can read are shown.', 'dcrs'))
items.append(arg('B1', 'DCR dataflows: input stream to output table, transform, destinations', 'dcrs'))
items.append(arg('B2', 'DCR associations: which machine feeds which DCR', 'dcrs'))
items.append(arg('B3', 'Data collection endpoints', 'dcrs'))
items.append(arg('B4', 'Sentinel workspaces, Sentinel and Log Analytics pricing tier', 'dcrs'))

items.append(la('A6', 'Agents reporting (Heartbeat): AMA vs legacy agent', 'agents', 31))

items.append(text('One complete day (yesterday) on purpose: CommonSecurityLog and Syslog are large. For more days, run the same query day by day.', 'senders'))
items.append(la('A7', 'CommonSecurityLog by vendor, product, device and collector (yesterday)', 'senders', 2))
items.append(la('A8', 'Syslog by computer, host, collector and facility (yesterday)', 'senders', 2))

items.append(text('Rule runs and failures from SentinelHealth (needs health monitoring on). The complete rule list, with the tables each rule query names, comes from the script.', 'rules'))
items.append(la('A5', 'Analytics rule runs and failures (SentinelHealth)', 'rules', 31))

items.append(text('List price per table, before benefits and discounts. Change **PricePerGB** in the query (Edit) to your region or commitment tier. '
                  'Benefits already applied (Microsoft 365 E5 data grant, Defender for Servers) come from the Operation table: the Usage table does not show them.', 'cost'))
items.append(la('A10', 'Billable GB per day and list USD per month, per table', 'cost', 32))
items.append(la('A9', 'Data ingestion benefits applied (Operation table)', 'cost', 31))

items.append(text('Sentinel workbooks and playbooks in the selected subscriptions, and whether the Sentinel data lake onboarding resource exists. '
                  'The queries inside workbooks, workspace functions and ASIM parsers, hunting queries, UEBA settings and Microsoft\'s SOC optimization list need Azure Resource Manager calls: the script reads them.', 'content'))
items.append(arg('B6', 'Sentinel workbooks and the workspace each reads', 'content'))
items.append(arg('B7', 'Playbooks triggered by Microsoft Sentinel', 'content'))
items.append(arg('B5', 'Sentinel data lake onboarding resource', 'content'))

wb = {'version': 'Notebook/1.0', 'items': items, 'styleSettings': {},
      '$schema': 'https://github.com/Microsoft/Application-Insights-Workbooks/blob/master/schema/workbook.json'}
with open(os.path.join(KIT, 'Sentinel-Inventory-Workbook.json'), 'w', encoding='utf-8') as f:
    json.dump(wb, f, indent=2)
    f.write('\n')
print('workbook items:', len(items), 'query blocks available:', sorted(blocks))
