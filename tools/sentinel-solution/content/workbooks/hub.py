#!/usr/bin/env python3
"""Writes abstract-sentinel.json: the "Abstract Security for Microsoft Sentinel" workbook.

One tabbed workbook replaces Pipeline Overview, Value & ROI, Data Health and Cost by Table (2026-11-25). Round 3
(2026-12-04) replaced the Overview tab with The case. Eight tabs: The case, Sources & coverage, Data health, Security activity, Detections & response, Cost & volume, Compare
workspaces, How to use.

Rules every tile follows (tests: tools/sentinel_wizards/tests/test_hub_workbook.py; live gate: hub_gate.py):
- Every event tile reads the ASim_AbstractEvent workspace function through BASE, so all tiles count the same way and an
  analyst can reuse the same function in Logs and hunting. Columns the older content-pack parser lacks
  (AbstractSourceTable, AbstractDataset) are read with column_ifexists, so the same JSON works with both parsers.
- The filters (time range, vendor, table, Abstract source) apply to every event tile. Clicking a row sets a Selected*
  parameter that opens a drill-down grid; its default is "All", and the drill-down shows only when a row is selected.
- Every query tile has a noDataMessage that says what an empty result means, so no tile is ever a blank box.
- Plain titles, no claims: dollar figures are labelled estimates at list price with the price date; aggregation is shown
  only as measured from aggregation_count.

build_content.py fills __PRICE_ROWS__ and __RETRIEVED__ from tools/sentinel_playbook/prices.json, and the brand pass puts
the hosted logo on the first text item.
"""
import json
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "abstract-sentinel.json"
RES = "microsoft.operationalinsights/workspaces"

# ---------------------------------------------------------------------------------------------------------------- base
# The filtered event set. Vendor, Table and Dataset are multi-select parameters whose "All" value is '*'.
BASE_ALL = """ASim_AbstractEvent
| extend Table = tostring(column_ifexists('AbstractSourceTable', 'AbstractEventLogs_CL')),
         Dataset = tostring(column_ifexists('AbstractDataset', '')),
         Vendor = iff(isempty(EventVendor), 'Unknown', EventVendor),
         Product = iff(isempty(EventProduct), 'Unknown', EventProduct),
         Ingested = ingestion_time()
| extend Source = strcat(Vendor, ' / ', Product),
         SrcIp = iff(SrcIpAddr matches regex @'^\\d{1,3}(\\.\\d{1,3}){3}:\\d+$', tostring(split(SrcIpAddr, ':')[0]), SrcIpAddr),
         DstIp = iff(DstIpAddr matches regex @'^\\d{1,3}(\\.\\d{1,3}){3}:\\d+$', tostring(split(DstIpAddr, ':')[0]), DstIpAddr),
         Category = tostring(AbstractEvent.event.category),
         Outcome = tostring(AbstractEvent.event.outcome)
| extend Result = case(EventResult in~ ('Failure', 'Failed', 'Fail', 'Deny', 'Denied', 'Drop', 'Block', 'Blocked') or Outcome =~ 'failure', 'Failure',
                       EventResult =~ 'Success' or Outcome =~ 'success', 'Success', 'Not reported')"""
FILTERS = """
| where "*" in ({Vendor}) or Vendor in ({Vendor})
| where "*" in ({Table}) or Table in ({Table})
| where "*" in ({Dataset}) or Dataset in ({Dataset})"""
BASE = BASE_ALL + FILTERS
# A failure in ASIM terms (failed sign-in, denied or blocked connection, failed call), or event.outcome failure on rows kept
# in AbstractEventLogs_CL, whose EventResult carries the ACS action instead.
FAILED = "Result == 'Failure'"
# Identity placeholders that are not a person or an account: Windows null SIDs, dashes, vendor empties.
REAL_USER = ("isnotempty(ActorUsername) and ActorUsername !in~ ('-', 'S-1-0-0', 'NULL SID', 'N/A', 'NA', 'unknown', '(null)', 'null', "
             "'ANONYMOUS LOGON')")
# By ASIM table where the solution routes events there, and by ACS event.category where they stay in AbstractEventLogs_CL.
AUTH = ("(Table in ('ASimAuthenticationEventLogs', 'OktaV2_CL') or EventType in~ ('Logon', 'Logoff', 'Elevate') "
        "or Category has 'authentication')")
ADMIN = "(Table in ('ASimAuditEventLogs', 'ASimUserManagementActivityLogs') or Category has_any ('iam', 'configuration'))"
# A session is any row with both addresses and a destination port: firewall records kept in AbstractEventLogs_CL are often
# categorised 'threat' or 'web', not 'network' (measured 2026-11-25 on FortiGate).
NET = ("(Table in ('ASimNetworkSessionLogs', 'CommonSecurityLog', 'AWSVPCFlow', 'CiscoUmbrellaCloudFirewall_CL') or Category has 'network' "
       "or (isnotnull(DstPortNumber) and isnotempty(SrcIp) and isnotempty(DstIp)))")
# Addresses that have no real location: private (RFC 1918 and others) and documentation ranges (RFC 5737). Never mapped.
LOCATABLE = ("isnotempty(SrcIp) and ipv4_is_match(SrcIp, SrcIp) and not(ipv4_is_private(SrcIp)) "
             "and not(ipv4_is_in_any_range(SrcIp, '192.0.2.0/24', '198.51.100.0/24', '203.0.113.0/24', '127.0.0.0/8', '169.254.0.0/16', '100.64.0.0/10'))")
# Errors the Data Collection Rule logged for the Abstract stream. Azure can fold repeated errors into one record, so these
# count error records, not rows.
DCR_ERRORS = ("union isfuzzy=true DCRLogErrors, "
              "(datatable(TimeGenerated:datetime, OperationName:string, InputStreamId:string, Message:string)[])\n"
              "| where InputStreamId contains 'Abstract'")   # has matches whole terms; 'Abstract' is not one in Custom-AbstractEventLogs_CL
ABSTRACT_INCIDENTS = """SecurityIncident
| summarize arg_max(TimeGenerated, *) by IncidentNumber, TenantId
| where Title has 'Abstract' or tostring(AdditionalData) has 'Abstract'"""
ASIM_TABLES = ["ASimAuthenticationEventLogs", "ASimAuditEventLogs", "ASimUserManagementActivityLogs", "ASimNetworkSessionLogs",
               "ASimDnsActivityLogs", "ASimWebSessionLogs", "ASimFileEventLogs", "ASimProcessEventLogs", "ASimRegistryEventLogs",
               "ASimDhcpEventLogs", "ASimAlertEventLogs"]
PRICES = 'datatable(Plan:string, UsdPerGb:real)[__PRICE_ROWS__]'

# Brand colours as the workbook's named chart colours: pink (#FF216B), turquoise (#01e69d), yellow (#f5c61e), blue (#2e9bf0).
# One red only (redBright) for failed, denied and High; orange for Medium. AbstractEventLogs_CL is always pink.
PINK, TEAL, AMBER, BLUE, RED, GREEN, GRAY, ORANGE = "pink", "turquoise", "yellow", "blue", "redBright", "green", "gray", "orange"
SEVERITY = (("High", RED), ("Medium", ORANGE), ("Low", BLUE), ("Informational", GRAY))
ABSTRACT_SERIES = ("AbstractEventLogs_CL", PINK)


# ------------------------------------------------------------------------------------------------------------ builders
def text(md, name, style=None, visible=None):
    item = {"type": 1, "content": {"json": md}, "name": name}
    if style:
        item["content"]["style"] = style
    if visible:
        item["conditionalVisibilities" if isinstance(visible, list) else "conditionalVisibility"] = visible
    return item


def guide(md, name, tab):
    """Guidance text shown on one tab while 'Show guidance' is Yes."""
    return text(md, name, "info", [{"parameterName": "Tab", "comparison": "isEqualTo", "value": tab},
                                   {"parameterName": "Guidance", "comparison": "isEqualTo", "value": "Yes"}])


def kql(name, title, query, viz, nodata, size=0, width=None, extra=None, visible=None):
    c = {"version": "KqlItem/1.0", "query": query, "size": size, "title": title, "noDataMessage": nodata,
         "noDataMessageStyle": 3, "timeContextFromParameter": "TimeRange", "queryType": 0, "resourceType": RES,
         "crossComponentResources": ["{Workspace}"], "visualization": viz}
    c.update(extra or {})
    for ep in c.get("exportedParameters", [])[:1]:
        c["query"] += f"\n| extend _key = base64_encode_tostring(tostring(['{ep['fieldName']}']))"
    item = {"type": 3, "content": c, "name": name}
    if width:
        item["customWidth"] = str(width)
    if visible:
        item["conditionalVisibility"] = visible
    return item


ARG = "microsoft.resourcegraph/resources"
# Every table the solution can write Abstract events to (the lake table's default name; a deployment can rename it).
ABSTRACT_TABLES = ["AbstractEventLogs_CL", "AbstractLake_CL", "ASimAuditEventLogs", "ASimAuthenticationEventLogs",
                   "ASimDnsActivityLogs", "ASimFileEventLogs", "ASimNetworkSessionLogs", "ASimProcessEventLogs",
                   "ASimRegistryEventLogs", "ASimWebSessionLogs", "ASimAlertEventLogs", "ASimDhcpEventLogs",
                   "ASimUserManagementActivityLogs", "OktaV2_CL", "CrowdStrikeHostsV2_CL", "CommonSecurityLog", "Syslog",
                   "AWSCloudTrail",
                   # the tables only a lane family's own rule writes (laneFamilies)
                   "SecurityEvent", "AWSVPCFlow", "CiscoUmbrellaWebTraffic_CL", "CiscoUmbrellaDNS_CL",
                   "CiscoUmbrellaCloudFirewall_CL"]
TABLES_IN = ", ".join(f"'{t}'" for t in ABSTRACT_TABLES)
# Abstract rows read from the tables themselves, never through ASim_AbstractEvent: a query over several workspaces that
# each define that function fails (FunctionNameError, measured 2026-11-26), so the compare tab cannot call it.
DIRECT_ROWS = (
    "union isfuzzy=true\n"
    "    (AbstractEventLogs_CL | project TimeGenerated, TenantId, Table = 'AbstractEventLogs_CL',\n"
    "        Source = strcat(tostring(column_ifexists('vendor', '')), ' / ', tostring(column_ifexists('product', '')))),\n"
    "    (union isfuzzy=true " + ", ".join(t for t in ABSTRACT_TABLES if t.startswith("ASim")) + "\n"
    "        | where isnotnull(AdditionalFields.AbstractEventId)\n"
    "        | project TimeGenerated, TenantId, Table = Type, Source = strcat(EventVendor, ' / ', EventProduct)),\n"
    "    (union isfuzzy=true CommonSecurityLog, Syslog\n"
    "        | where CollectorHostName == 'Abstract'\n"
    "        | project TimeGenerated, TenantId, Table = Type,\n"
    "            Source = iff(Type == 'Syslog', strcat('Syslog / ', ProcessName), strcat(DeviceVendor, ' / ', DeviceProduct))),\n"
    # The windows family's rows carry SourceSystem 'Abstract'. The other family-only tables (the FDR lane's ASim rows,
    # AWSVPCFlow, the Umbrella tables) carry no Abstract marker, and this tab has no deployment's lane list to gate them on,
    # so it leaves them out rather than count Microsoft's own connector's rows as Abstract's.
    "    (SecurityEvent | where SourceSystem == 'Abstract'\n"
    "        | project TimeGenerated, TenantId, Table = 'SecurityEvent', Source = 'Microsoft / Windows')")


def arg(name, title, query, viz, nodata, size=0, width=None, extra=None, visible=None):
    """An Azure Resource Graph tile: reads resources in the selected subscriptions, with no time range."""
    c = {"version": "KqlItem/1.0", "query": query, "size": size, "title": title, "noDataMessage": nodata,
         "noDataMessageStyle": 3, "queryType": 1, "resourceType": ARG, "crossComponentResources": ["{Subscription}"],
         "visualization": viz}
    c.update(extra or {})
    item = {"type": 3, "content": c, "name": name}
    if width:
        item["customWidth"] = str(width)
    if visible:
        item["conditionalVisibility"] = visible
    return item


def compare(name, title, query, viz, nodata, width=None, extra=None):
    """A compare-tab tile: KQL over every workspace picked in Workspaces to compare."""
    return kql(name, title, query, viz, nodata, width=width,
               extra={"crossComponentResources": ["{CompareWorkspaces}"], **(extra or {})})


def group(name, tab, items):
    return {"type": 12, "name": name, "conditionalVisibility": {"parameterName": "Tab", "comparison": "isEqualTo", "value": tab},
            "content": {"version": "NotebookGroup/1.0", "groupType": "editable", "items": items}}


def selected(param):
    return {"parameterName": param + "Key", "comparison": "isNotEqualTo", "value": "All"}


def series(*pairs):
    return {"chartSettings": {"seriesLabelSettings": [{"seriesName": s, "color": c} for s, c in pairs]}}


def num(col, palette=PINK):
    return {"columnMatch": col, "formatter": 12, "formatOptions": {"palette": palette},
            "numberFormat": {"unit": 17, "options": {"style": "decimal", "maximumFractionDigits": 1}}}


def bar(col, palette=PINK, max_=None, width=None):
    opts = {"min": 0, "palette": palette}
    if max_ is not None:
        opts["max"] = max_
    if width:
        opts["customColumnWidthSetting"] = width
    return {"columnMatch": col, "formatter": 3, "formatOptions": opts}


def spark(col, palette=PINK, width=None):
    opts = {"min": 0, "palette": palette}
    if width:
        opts["customColumnWidthSetting"] = width
    return {"columnMatch": col, "formatter": 9, "formatOptions": opts}


def text_col(col, width):
    return {"columnMatch": col, "formatter": 0, "formatOptions": {"customColumnWidthSetting": width}}


def hidden(col):
    return {"columnMatch": col, "formatter": 5}


def thresholds(col, grid):
    return {"columnMatch": col, "formatter": 18, "formatOptions": {"thresholdsOptions": "icons", "thresholdsGrid": grid}}


STATUS_ICONS = [{"operator": "==", "thresholdValue": "Flowing", "representation": "success", "text": "{0}{1}"},
                {"operator": "==", "thresholdValue": "Dropping", "representation": "2", "text": "{0}{1}"},
                {"operator": "==", "thresholdValue": "Silent", "representation": "4", "text": "{0}{1}"},
                {"operator": "Default", "representation": "info", "text": "{0}{1}"}]
ROUTE_ICONS = [{"operator": "==", "thresholdValue": "One deployment", "representation": "success", "text": "{0}{1}"},
               {"operator": "Default", "representation": "2", "text": "{0}{1}"}]


def grid(formatters=None, export=None, filter_=True, sort=None, labels=None):
    g = {"gridSettings": {"formatters": formatters or [], "filter": filter_}}
    if sort:
        g["gridSettings"]["sortBy"] = [{"itemKey": sort, "sortOrder": 2}]
    if labels:
        g["gridSettings"]["labelSettings"] = [{"columnId": k, "label": v} for k, v in labels.items()]
    if export:
        field, param = export
        # The display value for titles, and a base64 key for queries: base64 has no quote, so a clicked value cannot
        # change the drill-down's KQL however the sender spelled it.
        g["exportedParameters"] = [{"fieldName": field, "parameterName": param, "defaultValue": "All"},
                                   {"fieldName": "_key", "parameterName": param + "Key", "defaultValue": "All"}]
        g["gridSettings"]["formatters"].append(hidden("_key"))
    return g


def tiles(title_col="Metric", value_col="Value", detail_col="Detail", palette=PINK):
    return {"tileSettings": {"titleContent": {"columnMatch": title_col, "formatter": 1},
                             "leftContent": num(value_col, palette),
                             "secondaryContent": {"columnMatch": detail_col, "formatter": 1},
                             "showBorder": True, "size": "auto"}}



# ---------------------------------------------------------------------------------------------------------- parameters
def p_list(name, label, column, description):
    return {"version": "KqlParameterItem/1.0", "name": name, "label": label, "type": 2, "description": description,
            "multiSelect": True, "quote": "'", "delimiter": ",",
            "query": f"{BASE_ALL}\n| summarize Events = count() by {column}\n| order by Events desc\n| project value = {column}, label = {column}",
            "crossComponentResources": ["{Workspace}"],
            "typeSettings": {"additionalResourceOptions": ["value::all"], "selectAllValue": "*", "showDefault": False},
            "timeContext": {"durationMs": 0}, "timeContextFromParameter": "TimeRange",
            "defaultValue": "value::all", "queryType": 0, "resourceType": RES}


PARAMS = {"type": 9, "name": "parameters", "content": {"version": "KqlParameterItem/1.0", "style": "pills", "queryType": 0, "resourceType": RES, "parameters": [
    {"version": "KqlParameterItem/1.0", "name": "Subscription", "type": 6, "isRequired": True, "multiSelect": True,
     "description": "Subscriptions to list workspaces from.",
     "query": "summarize by subscriptionId\n| project value = strcat('/subscriptions/', subscriptionId), label = subscriptionId",
     "crossComponentResources": ["value::all"], "value": ["/subscriptions/__SUBSCRIPTION_ID__"],
     "typeSettings": {"additionalResourceOptions": [], "showDefault": False},
     "queryType": 1, "resourceType": "microsoft.resourcegraph/resources"},
    # One workspace at a time, by measurement: Log Analytics refuses a query across two workspaces that both define
    # ASim_AbstractEvent ("FunctionNameError: Detected multiple functions with the same name", 2026-11-26, two lab
    # workspaces with the solution installed), and almost every tile calls that function.
    {"version": "KqlParameterItem/1.0", "name": "Workspace", "type": 5, "isRequired": True, "multiSelect": False,
     "description": "The workspace to read. It needs the ASim_AbstractEvent function, which this solution installs. "
                    "One workspace at a time: Log Analytics refuses a query across two workspaces that both define the function.",
     "query": "where type =~ 'microsoft.operationalinsights/workspaces'\n| project id",
     "crossComponentResources": ["{Subscription}"], "value": "__WORKSPACE_ID__",
     "typeSettings": {"resourceTypeFilter": {RES: True}, "additionalResourceOptions": [], "showDefault": False},
     "queryType": 1, "resourceType": "microsoft.resourcegraph/resources"},
    {"version": "KqlParameterItem/1.0", "name": "TimeRange", "label": "Time range", "type": 4, "isRequired": True,
     "value": {"durationMs": 604800000},
     "typeSettings": {"selectableValues": [{"durationMs": d} for d in (3600000, 14400000, 43200000, 86400000, 259200000, 604800000,
                                                                       1209600000, 2592000000, 5184000000, 7776000000)],
                      "allowCustom": True}},
    p_list("Vendor", "Vendor", "Vendor", "Vendors to include. Filled from the events in the time range."),
    p_list("Table", "Table", "Table", "Sentinel tables Abstract wrote these events into."),
    p_list("Dataset", "Abstract source", "Dataset", "The Abstract source configuration that sent the events (empty for vendor tables such as CommonSecurityLog)."),
    {"version": "KqlParameterItem/1.0", "name": "Guidance", "label": "Show guidance", "type": 10, "isRequired": True,
     "jsonData": json.dumps([{"value": "Yes", "label": "Yes", "selected": True}, {"value": "No", "label": "No"}]),
     "typeSettings": {"showDefault": False}},
]}}

TABS = [("case", "The case"), ("sources", "Sources & coverage"), ("health", "Data health"), ("activity", "Security activity"),
        ("detections", "Detections & response"), ("cost", "Cost & volume"), ("workspaces", "Compare workspaces"), ("help", "How to use")]
TAB_LINKS = {"type": 11, "name": "tabs", "content": {"version": "LinkItem/1.0", "style": "tabs", "links": [
    {"id": f"tab-{k}", "cellValue": "Tab", "linkTarget": "parameter", "linkLabel": label, "subTarget": k, "style": "link"}
    for k, label in TABS]}}

HEADER = text(
    "## Abstract Security for Microsoft Sentinel\n"
    "Every event Abstract delivered to this workspace, wherever the solution stored it: the Abstract table, the Microsoft ASIM "
    "tables and the vendor tables. Pick a tab, then narrow it with the filters above. Click a row in any grid to open its events.",
    "header")

# ------------------------------------------------------------------------------------------------------------ the case
# One tab that makes the case from the workspace's own data (round 3): what Abstract delivered and where it was stored,
# what store-once kept out of the Abstract table, coverage, delivery health and lag, which rules fire on the data, the
# incidents and ASTRO verdicts, and the trends. Every number is measured from this workspace except the two marked
# estimated (bytes and dollars store-once kept out), whose method is written on the tile.
_PRICES_JSON = json.loads((HERE.parents[2] / "sentinel_playbook" / "prices.json").read_text())
ANALYTICS_PRICE = _PRICES_JSON["tiers"]["analytics"]["ingest_per_gb"]
# Every Abstract row with its table, source, billed size, id and delivery lag, through ASim_AbstractEvent (which keeps
# each stored row's _BilledSize and ingestion_time(), measured 2026-12-04 on the lab workspace). Lean on purpose: ARM caps
# the whole workbook at 131,072 characters, and every tile carries its query.
STORED_ROWS = """ASim_AbstractEvent
| extend Table = tostring(column_ifexists('AbstractSourceTable', 'AbstractEventLogs_CL')), Vendor = iff(isempty(EventVendor), 'Unknown', EventVendor)
| where ("*" in ({Vendor}) or Vendor in ({Vendor})) and ("*" in ({Table}) or Table in ({Table}))
| extend Source = strcat(Vendor, ' / ', EventProduct), Bytes = _BilledSize, Id = AbstractEventId, Ingested = ingestion_time()
| extend LagMin = (Ingested - TimeGenerated) / 1m"""
FAMILY = """| extend Family = case(Table == 'AbstractEventLogs_CL', 'Abstract table', Table == 'AbstractLake_CL', 'Lake', Table == 'CommonSecurityLog', 'csl',
    Table == 'Syslog', 'syslog', Table == 'SecurityEvent', 'windows', Table startswith 'AWS', 'cloud',
    Table startswith 'CrowdStrike' or Table in ('ASimProcessEventLogs', 'ASimFileEventLogs', 'ASimRegistryEventLogs'), 'endpoint',
    Table startswith 'Okta' or Table startswith 'CiscoUmbrella', 'saas', Table startswith 'ASim', 'ASIM', 'other')"""
# Store-once: an Abstract row in an ASim table whose id is not also in AbstractEventLogs_CL was stored once. Its saved
# copy is sized as the average AbstractEventLogs_CL row in the range (the row it would have been), or as its own row
# when the Abstract table is empty.
STORE_ONCE = f"""let rows = materialize({STORED_ROWS});
let abstractIds = rows | where Table == 'AbstractEventLogs_CL' and isnotempty(Id) | distinct Id;
let avgAbstractRow = toscalar(rows | where Table == 'AbstractEventLogs_CL' | summarize avg(Bytes));
let elsewhere = rows | where Table startswith 'ASim' and isnotempty(Id)
| join kind=leftouter (abstractIds | extend AlsoInAbstract = true) on Id
| extend StoredOnce = isnull(AlsoInAbstract)
| extend SavedBytes = iff(StoredOnce, coalesce(avgAbstractRow, todouble(Bytes)), 0.0);"""
PRICE_PARAM = {"type": 9, "name": "case-params", "content": {"version": "KqlParameterItem/1.0", "style": "pills", "queryType": 0,
               "resourceType": RES, "parameters": [
    {"version": "KqlParameterItem/1.0", "name": "PricePerGB", "label": "Price per GB (USD)", "type": 1, "isRequired": True,
     "value": str(ANALYTICS_PRICE),
     "description": f"The price used for every dollar estimate on this tab. Default: Analytics ingestion at Azure list price, "
                    f"East US ({ANALYTICS_PRICE} USD per GB, retrieved {_PRICES_JSON['retrieved_utc'][:10]}). Set your own after any "
                    "commitment tier or benefit."},
    {"version": "KqlParameterItem/1.0", "name": "Rules", "label": "Data Collection Rules", "type": 5, "isRequired": True,
     "multiSelect": True, "quote": "'", "delimiter": ",",
     "description": "The Abstract Data Collection Rules whose received and dropped rows the 'Received by the rules' tiles chart.",
     # Only the Abstract rules that write to the workspace picked above, so another workspace's rules never count here.
     "query": "where type =~ 'microsoft.insights/datacollectionrules'\n| where name startswith 'abstract-dcr' or isnotempty(tostring(tags['abstract-lane-family']))\n"
              "| mv-expand d = properties.destinations.logAnalytics\n| where tolower(tostring(d.workspaceResourceId)) == tolower('{Workspace}')\n| distinct id",
     "crossComponentResources": ["{Subscription}"], "value": ["value::all"],
     "typeSettings": {"resourceTypeFilter": {"microsoft.insights/datacollectionrules": True}, "additionalResourceOptions": ["value::all"],
                      "showDefault": False},
     "queryType": 1, "resourceType": ARG}]}}


def dcr_metrics(name, title, metrics, chart, width=None):
    """An Azure Monitor metrics tile over the picked Data Collection Rules (what the rules received, before storage)."""
    item = {"type": 10, "name": name, "content": {
        "version": "MetricsItem/2.0", "size": 0, "chartType": chart, "resourceType": "microsoft.insights/datacollectionrules",
        "metricScope": 0, "resourceParameter": "Rules", "resourceIds": ["{Rules}"], "timeContextFromParameter": "TimeRange",
        "timeContext": {"durationMs": 604800000}, "title": title,
        "noDataMessage": "No metrics for the picked rules in this time range: nothing was sent to them, or no rule is picked.",
        "metrics": [{"namespace": "microsoft.insights/datacollectionrules", "metric": f"microsoft.insights/datacollectionrules--{m}",
                     "aggregation": 1, "columnName": label} for m, label in metrics],
        "gridSettings": {"rowLimit": 10000}}}
    if width:
        item["customWidth"] = str(width)
    return item


CASE = group("tab-case", "case", [
    guide("**The case.** What Abstract delivers to this workspace, read from its own data: where each Abstract event was stored, what "
          "store-once kept out of the Abstract table, coverage, delivery lag, which rules fire on the data, and what the "
          "playbooks decided. Dollar figures are estimates at the price set below.", "g-case", "case"),
    PRICE_PARAM,
    kql("v-kpi", "", f"""{STORE_ONCE}
let inc = {ABSTRACT_INCIDENTS};
let errors = {DCR_ERRORS} | where isnotempty(OperationName);
union (rows | summarize Value = todouble(count()) | extend Order = 1, Metric = 'Events stored', Detail = 'Abstract rows, all tables'),
      (rows | summarize Value = todouble(dcount(Table)) | extend Order = 2, Metric = 'Tables', Detail = 'Abstract wrote to'),
      (rows | summarize Value = todouble(dcount(Source)) | extend Order = 3, Metric = 'Sources', Detail = 'vendor and product'),
      (elsewhere | summarize Value = todouble(countif(StoredOnce)) | extend Order = 4, Metric = 'Stored once', Detail = 'rows kept out of the Abstract table'),
      (elsewhere | summarize Value = round(sum(SavedBytes) / 1073741824.0, 3) | extend Order = 5, Metric = 'GB not stored twice', Detail = 'estimated'),
      (elsewhere | summarize Value = round(sum(SavedBytes) / 1073741824.0 * todouble('{{PricePerGB}}'), 2) | extend Order = 6, Metric = 'USD not spent', Detail = 'estimated, at the price below'),
      (rows | summarize Value = round(percentile(LagMin, 50), 1) | extend Order = 7, Metric = 'Median delivery lag', Detail = 'minutes, event to stored'),
      (errors | summarize Value = todouble(count()) | extend Order = 8, Metric = 'DCR error records', Detail = 'on the Abstract stream'),
      (inc | summarize Value = todouble(count()) | extend Order = 9, Metric = 'Abstract incidents', Detail = 'in this range'),
      (inc | mv-expand L = Labels | where tostring(L.labelName) startswith 'ASTRO verdict: ' and tostring(L.labelName) != 'ASTRO verdict: below threshold'
           | summarize Value = todouble(dcount(IncidentNumber)) | extend Order = 10, Metric = 'ASTRO verdicts', Detail = 'recorded on incidents')
| order by Order asc
| project Metric, Value, Detail""", "tiles",
        "No Abstract rows in this time range for these filters. Widen the time range or set the filters to All.", size=3,
        extra=tiles()),
    text("#### Delivered and stored", "v-h-delivered"),
    dcr_metrics("v-received", "Received by the rules (Azure Monitor metrics, before transformation)",
                [("RowsReceived_Count", "Rows received"), ("RowsDropped_Count", "Rows dropped"), ("UncompressedBytesIn", "Bytes received")],
                0, width=50),
    kql("v-stored", "Stored by Sentinel, by table", """let rows = materialize(__ROWS__);
let total = toscalar(rows | count);
rows
| summarize Rows = count(), GB = round(sum(Bytes) / 1073741824.0, 3), Sources = dcount(Source) by Table
| extend ['Share %'] = round(100.0 * Rows / total, 1)
| order by Rows desc""".replace("__ROWS__", STORED_ROWS), "table", "No Abstract rows in this time range.", width=50,
        extra=grid([text_col("Table", "30%"), bar("Rows"), bar("GB", AMBER),
                    dict(bar("Share %", PINK, 100), numberFormat={"unit": 0, "options": {"style": "decimal", "maximumFractionDigits": 1}})])),
    dcr_metrics("v-received-time", "Rows received by the rules over time",
                [("RowsReceived_Count", "Rows received"), ("RowsDropped_Count", "Rows dropped")], 2, width=50),
    text("#### Store-once", "v-h-store-once"),
    kql("v-store-once", "Stored once, by table (estimate of what a second copy would have cost)", f"""{STORE_ONCE}
elsewhere
| summarize ['Rows in table'] = count(), ['Stored once'] = countif(StoredOnce), ['Also in the Abstract table'] = countif(not(StoredOnce)),
            ['GB not stored twice'] = round(sum(SavedBytes) / 1073741824.0, 4) by Table
| extend ['USD not spent'] = round(['GB not stored twice'] * todouble('{{PricePerGB}}'), 2)
| order by ['Stored once'] desc""", "table",
        "No Abstract rows in an ASim table in this time range: store-once has nothing to keep out (it needs ASIM routes or "
        "asim-* lanes, with excludeAsimFromAbstractTable on).", width=60,
        extra=grid([text_col("Table", "28%"), bar("Stored once", TEAL), bar("Also in the Abstract table", RED), bar("GB not stored twice", AMBER),
                    bar("USD not spent", AMBER)])),
    kql("v-store-once-time", "GB not stored twice, per day (estimate)", f"""{STORE_ONCE}
elsewhere
| summarize GB = round(sum(SavedBytes) / 1073741824.0, 4) by bin(TimeGenerated, 1d)""", "barchart",
        "No store-once rows in this time range.", width=40, extra=series(("GB", TEAL))),
    text("*Method.* A row in an ASim table counts as stored once when its Abstract event id is not also in AbstractEventLogs_CL. "
         "Its second copy is sized as the average AbstractEventLogs_CL row in the range (or as its own row when that table is "
         "empty) and priced at the price above. Vendor tables carry no Abstract event id, so their rows are not counted here.", "v-method"),
    text("#### Coverage", "v-h-coverage"),
    kql("v-coverage", "Sources by table (rows)", f"""{STORED_ROWS}
| summarize Rows = count() by Source, Table
| evaluate pivot(Table, sum(Rows))""", "table", "No Abstract rows in this time range.", width=60,
        extra=grid([text_col("Source", "30%")], sort=None)),
    kql("v-family", "Rows by family", f"{STORED_ROWS}\n{FAMILY}\n| summarize Rows = count() by Family\n| order by Rows desc",
        "piechart", "No Abstract rows in this time range.", width=40,
        extra=series(("Abstract table", PINK), ("ASIM", BLUE), ("csl", TEAL), ("syslog", AMBER), ("windows", GREEN),
                     ("cloud", ORANGE), ("endpoint", RED), ("saas", GRAY))),
    kql("v-vendors", "Vendors, products and where they landed", f"""{STORED_ROWS}
| summarize Rows = count(), Tables = make_set(Table), First = min(TimeGenerated), Last = max(TimeGenerated) by Vendor, Product = EventProduct
| extend Tables = strcat_array(Tables, ', ')
| order by Rows desc""", "table", "No Abstract rows in this time range.",
        extra=grid([text_col("Vendor", "16%"), text_col("Product", "18%"), bar("Rows"), text_col("Tables", "30%")])),
    text("#### Delivery health and lag", "v-h-health"),
    kql("v-lag", "Delivery lag by table, minutes from event time to stored", f"""{STORED_ROWS}
| summarize Rows = count(), P50 = round(percentile(LagMin, 50), 1), P95 = round(percentile(LagMin, 95), 1), P99 = round(percentile(LagMin, 99), 1),
            ['Last stored'] = max(Ingested) by Table
| order by P95 desc""", "table", "No Abstract rows in this time range.", width=50,
        extra=grid([text_col("Table", "32%"), bar("P50", TEAL), bar("P95", AMBER), bar("P99", RED)])),
    kql("v-lag-time", "Delivery lag over time (P50 and P95, minutes)",
        f"{STORED_ROWS}\n| summarize P50 = percentile(LagMin, 50), P95 = percentile(LagMin, 95) by bin(Ingested, {{TimeRange:grain}})",
        "timechart", "No Abstract rows in this time range.", width=50, extra=series(("P50", TEAL), ("P95", AMBER))),
    kql("v-gaps", "Longest silence per source (hours with no rows, inside its active span)", f"""{STORED_ROWS}
| summarize by Source, Hour = bin(Ingested, 1h)
| order by Source asc, Hour asc
| extend Gap = iff(prev(Source) == Source, (Hour - prev(Hour)) / 1h - 1, 0.0)
| summarize ['Longest silence (h)'] = max(Gap), ['Silent hours'] = sum(Gap), ['Active hours'] = count(), ['Last row'] = max(Hour) by Source
| order by ['Longest silence (h)'] desc
| take 15""", "table", "No Abstract rows in this time range.", width=50,
        extra=grid([text_col("Source", "36%"), bar("Longest silence (h)", RED), bar("Active hours", TEAL)])),
    text("#### Detections and response", "v-h-detections"),
    kql("v-rules", "Alerts on Abstract data: Abstract rules and Microsoft rules", f"""let abstractTables = dynamic([{TABLES_IN}]);
SecurityAlert
| extend Origin = iff(AlertName startswith 'Abstract' or ProviderName has 'Abstract', 'Abstract rules', 'Microsoft and other rules')
| extend Q = tostring(parse_json(ExtendedProperties)['Query'])
| where Origin == 'Abstract rules' or Q has_any (abstractTables)
| summarize Alerts = count() by bin(TimeGenerated, {{TimeRange:grain}}), Origin""", "barchart",
        "No analytics rule raised an alert on Abstract data in this time range. Rules are off until you turn them on "
        "(enabledAnalyticsRules, or Content hub templates).", width=50,
        extra=series(("Abstract rules", PINK), ("Microsoft and other rules", BLUE))),
    kql("v-rules-top", "Rules that fired", f"""let abstractTables = dynamic([{TABLES_IN}]);
SecurityAlert
| extend Origin = iff(AlertName startswith 'Abstract' or ProviderName has 'Abstract', 'Abstract', 'Microsoft or other')
| extend Q = tostring(parse_json(ExtendedProperties)['Query'])
| where Origin == 'Abstract' or Q has_any (abstractTables)
| summarize Alerts = count(), Last = max(TimeGenerated) by Rule = AlertName, Origin
| order by Alerts desc
| take 20""", "table", "No analytics rule raised an alert on Abstract data in this time range.", width=50,
        extra=grid([text_col("Rule", "48%"), bar("Alerts")])),
    kql("v-verdicts", "Incidents and ASTRO verdicts", f"""{ABSTRACT_INCIDENTS}
| extend Verdict = tostring(Labels)
| mv-expand L = Labels
| extend Verdict = iff(tostring(L.labelName) startswith 'ASTRO verdict: ', substring(tostring(L.labelName), 15), '')
| summarize Verdict = max(Verdict), Status = any(Status), Classification = any(Classification), Severity = any(Severity) by IncidentNumber
| extend Verdict = iff(isempty(Verdict), 'No ASTRO verdict', Verdict)
| summarize Incidents = count(), Open = countif(Status != 'Closed'), Closed = countif(Status == 'Closed'),
            ['Closed as false or benign'] = countif(Classification in ('FalsePositive', 'BenignPositive')) by Verdict
| order by Incidents desc""", "table",
        "No incident from Abstract data in this time range. The ASTRO Verdict playbook labels each incident it records a "
        "verdict on (ASTRO verdict: <verdict>).", width=50,
        extra=grid([text_col("Verdict", "34%"), bar("Incidents"), bar("Open", AMBER), bar("Closed", TEAL)])),
    text("#### Trends", "v-h-trends"),
    kql("v-trend-family", "Rows per day, by family", f"{STORED_ROWS}\n{FAMILY}\n| summarize Rows = count() by bin(TimeGenerated, 1d), Family",
        "barchart", "No Abstract rows in this time range.", width=50,
        extra={"chartSettings": {"showLegend": True, "seriesLabelSettings": [
            {"seriesName": s, "color": c} for s, c in (("Abstract table", PINK), ("ASIM", BLUE), ("csl", TEAL), ("syslog", AMBER),
                                                        ("windows", GREEN), ("cloud", ORANGE), ("endpoint", RED), ("saas", GRAY))]}}),
    ])


# ---------------------------------------------------------------------------------------------------- sources/coverage
SOURCES = group("tab-sources", "sources", [
    guide("**Sources & coverage.** One row per source. *Minutes since last event* turns amber after an hour and red after a day. "
          "The *% with* columns show how often the source fills the fields detections rely on, and *Normalization gaps* "
          "counts values outside Microsoft's ASIM set: both are parser or mapping gaps to raise with Abstract. Click a row to see its latest events.", "g-sources", "sources"),
    kql("src-grid", "Sources", f"""let b = materialize({BASE});
let trend = b
| make-series Trend = count() default = 0 on TimeGenerated from {{TimeRange:start}} to {{TimeRange:end}} step {{TimeRange:grain}} by Source;
b
| summarize Events = count(), Tables = strcat_array(make_set(Table, 8), ', '), ['Abstract source'] = strcat_array(make_set_if(Dataset, isnotempty(Dataset), 3), ', '),
            LastSeen = max(TimeGenerated), ['% with user'] = round(100.0 * countif(isnotempty(ActorUsername)) / count(), 0),
            ['% with source IP'] = round(100.0 * countif(isnotempty(SrcIp)) / count(), 0),
            ['% with result'] = round(100.0 * countif(isnotempty(EventResult) and EventResult != 'NA') / count(), 0),
            ['% with severity'] = round(100.0 * countif(isnotempty(EventSeverity)) / count(), 0) by Source
| extend ['Minutes since last event'] = datetime_diff('minute', now(), LastSeen)
| join kind=leftouter trend on Source
| project Source, Events, Trend, ['Minutes since last event'], Tables, ['Abstract source'], ['% with user'], ['% with source IP'], ['% with result'], ['% with severity']
| order by Events desc""", "table", "No sources sent events in this time range.",
        extra=grid([text_col("Source", "22ch"), bar("Events", width="20ch"), spark("Trend", width="12ch"), text_col("Tables", "26ch"),
                    thresholds("Minutes since last event", [
                        {"operator": "<=", "thresholdValue": "60", "representation": "success", "text": "{0}{1}"},
                        {"operator": "<=", "thresholdValue": "1440", "representation": "2", "text": "{0}{1}"},
                        {"operator": "Default", "representation": "4", "text": "{0}{1}"}]),
                    bar("% with user", TEAL, 100), bar("% with source IP", TEAL, 100),
                    bar("% with result", TEAL, 100), bar("% with severity", TEAL, 100)],
                   export=("Source", "SelectedSource"), sort="Events")),
    kql("src-drill", "Latest events from {SelectedSource}",
        f"{BASE}\n| where base64_encode_tostring(Source) == '{{SelectedSourceKey}}'\n| top 200 by TimeGenerated desc\n"
        "| project TimeGenerated, Table, EventType, EventResult, EventSeverity, ActorUsername, SrcIp, DstIp, DstPortNumber, EventMessage, AbstractEventId",
        "table", "No events from this source in the time range.", visible=selected("SelectedSource"), extra=grid()),
    kql("src-asim", "Microsoft ASIM schemas: which carry Abstract events", f"""let schemas = datatable(Table:string){json.dumps(ASIM_TABLES).replace('"', "'")};
let seen = union withsource = Table isfuzzy=true {", ".join(ASIM_TABLES)}, (datatable(TimeGenerated:datetime)[])
| extend _af = column_ifexists('AdditionalFields', dynamic(null))
| where isnotempty(tostring(_af.AbstractEventId))
| extend Vendor = iff(isempty(tostring(column_ifexists('EventVendor', ''))), 'Unknown', tostring(column_ifexists('EventVendor', ''))),
         Dataset = tostring(_af.AbstractDataset){FILTERS}
| summarize Events = count(), Vendors = dcount(Vendor), ['Vendors seen'] = strcat_array(make_set(Vendor, 8), ', '), LastSeen = max(TimeGenerated) by Table;
schemas
| join kind=leftouter seen on Table
| project Schema = Table, Events = coalesce(Events, 0), Vendors = coalesce(Vendors, 0), ['Vendors seen'], LastSeen,
          Status = iff(coalesce(Events, 0) > 0, 'Receiving Abstract events', 'No Abstract events')
| order by Events desc""", "table", "The ASIM schema list could not be read.", width=50,
        extra=grid([bar("Events", TEAL),
                    thresholds("Status", [{"operator": "==", "thresholdValue": "Receiving Abstract events", "representation": "success", "text": "{0}{1}"},
                                          {"operator": "Default", "representation": "info", "text": "{0}{1}"}])])),
    kql("src-datasets", "Abstract sources (configurations) sending to this workspace",
        f"{BASE}\n| where isnotempty(Dataset)\n| summarize Events = count(), Sources = dcount(Source), LastSeen = max(TimeGenerated) by ['Abstract source'] = Dataset\n| order by Events desc",
        "table", "No event in this time range carries an Abstract source name: vendor tables such as CommonSecurityLog do not keep it.",
        width=50, extra=grid([bar("Events")])),
    kql("src-quality", "Normalization gaps by source (ASIM and vendor tables)", f"""{BASE}
| where Table != 'AbstractEventLogs_CL'
| summarize Events = count(),
            ['Severity outside ASIM'] = countif(isnotempty(EventSeverity) and EventSeverity !in ('Informational', 'Low', 'Medium', 'High')),
            ['Result outside ASIM'] = countif(isnotempty(EventResult) and EventResult !in ('Success', 'Failure', 'Partial', 'NA')),
            ['Address with a port'] = countif(SrcIpAddr matches regex @':\\d+$' and SrcIpAddr !contains '::'),
            ['Severity values'] = strcat_array(make_set_if(EventSeverity, isnotempty(EventSeverity) and EventSeverity !in ('Informational', 'Low', 'Medium', 'High'), 6), ', ') by Source
| where ['Severity outside ASIM'] + ['Result outside ASIM'] + ['Address with a port'] > 0
| order by ['Severity outside ASIM'] + ['Result outside ASIM'] + ['Address with a port'] desc""", "table",
        "Every source in this time range uses ASIM's severity and result values and plain addresses.",
        extra=grid([bar("Severity outside ASIM", AMBER), bar("Result outside ASIM", AMBER), bar("Address with a port", AMBER)],
                   export=("Source", "SelectedSource"))),
    kql("src-vendor-time", "Events over time, by vendor",
        f"{BASE}\n| summarize Events = count() by bin(TimeGenerated, {{TimeRange:grain}}), Vendor", "timechart",
        "No events in this time range."),
])

# -------------------------------------------------------------------------------------------------------- data health
HEALTH = group("tab-health", "health", [
    guide("**Data health.** *DCR error records* are errors the Data Collection Rule logged for the Abstract stream: rows it rejected never reach a table, and Azure can fold repeated errors into one record. *Delay* is the time "
          "from the event's own timestamp to when Sentinel stored it. A source marked *Silent* sent events earlier in the range but "
          "nothing in the last hour; *Dropping* sent less than half as much in the second half of the time range as in the first.", "g-health", "health"),
    kql("h-kpi", "", f"""let refused = {DCR_ERRORS}
| where isnotempty(OperationName)
| summarize Value = todouble(count()) | extend Order = 1, Metric = 'DCR error records', Detail = 'on the Abstract stream';
let b = materialize({BASE});
let status = b
| summarize LastSeen = max(TimeGenerated) by Source
| summarize Value = todouble(countif(LastSeen < ago(1h))) | extend Order = 2, Metric = 'Silent sources', Detail = 'nothing in the last hour';
let delay = b
| extend DelayMin = (Ingested - TimeGenerated) / 1m
| where DelayMin >= 0
| summarize p50 = percentile(DelayMin, 50), p95 = percentile(DelayMin, 95);
union refused, status,
      (delay | project Value = round(p50, 1), Order = 3, Metric = 'Median delay', Detail = 'minutes, event to stored'),
      (delay | project Value = round(p95, 1), Order = 4, Metric = '95th percentile delay', Detail = 'minutes, event to stored')
| order by Order asc
| project Metric, Value, Detail""", "tiles", "No events in this time range, so there is nothing to measure.", size=3,
        extra=tiles(palette=TEAL)),
    kql("h-sources", "Sources: flowing, dropping or silent", f"""let rangeStart = {{TimeRange:start}};
let rangeEnd = {{TimeRange:end}};
let mid = rangeStart + (rangeEnd - rangeStart) / 2;
{BASE}
| summarize LastSeen = max(TimeGenerated), ['Second half'] = countif(TimeGenerated >= mid),
            ['First half'] = countif(TimeGenerated < mid), Events = count() by Source
| extend ['Change %'] = iff(['First half'] == 0, real(null), round(100.0 * (['Second half'] - ['First half']) / ['First half'], 0))
| extend Status = case(LastSeen < ago(1h), 'Silent', isnotnull(['Change %']) and ['Change %'] < -50, 'Dropping', 'Flowing')
| project Status, Source, LastSeen, ['First half'], ['Second half'], ['Change %'], Events
| order by Status desc, Events desc""", "table", "No events in this time range.", width=60,
        extra=grid([thresholds("Status", STATUS_ICONS), bar("Events", TEAL)], export=("Source", "SelectedSource"))),
    kql("h-rows", "Rows stored per table, over time",
        f"{BASE}\n| summarize Rows = count() by bin(TimeGenerated, {{TimeRange:grain}}), Table", "timechart",
        "No events in this time range.", extra=series(ABSTRACT_SERIES)),
    kql("h-refused", "Data Collection Rule errors on the Abstract stream: operation and message", f"""{DCR_ERRORS}
| where isnotempty(OperationName)
| summarize Rows = count(), Latest = max(TimeGenerated) by OperationName, InputStreamId, Message
| order by Latest desc""", "table",
        "No Data Collection Rule error on the Abstract stream in this time range. (Errors are recorded only when the rule's diagnostic setting "
        "sends DCRLogErrors to this workspace; the solution sets that up.)", width=50, extra=grid()),
    kql("h-duplicates", "Events stored more than once in the same table", f"""{BASE}
| where isnotempty(AbstractEventId)
| summarize Copies = count() by AbstractEventId, Table
| where Copies > 1
| summarize ['Events stored twice or more'] = count(), ['Extra rows'] = sum(Copies - 1) by Table""", "table",
        "No event was stored twice in the same table in this time range.", width=50, extra=grid()),
    # A main rule and its lane family rules (tag abstract-main-rule) are one deployment, each event going to one of them,
    # so two rules of one deployment writing the same table (the main rule's ASIM routes and the endpoint family's FDR lanes)
    # are not a conflict. Two deployments, or a workspace transformation, are.
    arg("h-routes", "Data collection rules that write to the Abstract tables in this workspace", f"""resources
| where type =~ 'microsoft.insights/datacollectionrules'
| mv-expand dest = properties.destinations.logAnalytics
| where tolower(tostring(dest.workspaceResourceId)) == tolower('{{Workspace}}')
| extend RuleKind = iff(isempty(tostring(kind)), 'Standard', tostring(kind)), Rule = name,
         Deployment = tolower(iff(isnotempty(tostring(tags['abstract-main-rule'])), tostring(tags['abstract-main-rule']), name))
| mv-expand df = properties.dataFlows
| extend Output = tostring(df.outputStream), Streams = strcat_array(df.streams, ', '), Transform = tostring(df.transformKql)
| extend Table = iff(isnotempty(Output), replace_regex(Output, @'^(Custom|Microsoft)-', ''), replace_regex(Streams, @'^.*Microsoft-Table-', ''))
| where Table in~ ({TABLES_IN}) or Table endswith '_SPLT'
| summarize Rules = make_set(Rule), Kinds = make_set(RuleKind), Deployments = dcount(Deployment), Dataflows = count(),
            Transformed = countif(isnotempty(Transform) and Transform != 'source') by Table
| extend Rules = strcat_array(Rules, ', '), Kinds = strcat_array(Kinds, ', ')
| extend Check = iff(Kinds has 'WorkspaceTransforms' or Deployments > 1,
                     'More than one deployment shapes this table: check their combined effect', 'One deployment')
| project Check, Table, Rules, Kinds, Dataflows, ['With a transformation'] = Transformed
| order by Check asc, Table asc""", "table",
        "No data collection rule in the selected subscriptions writes to an Abstract table in this workspace.", width=60,
        extra=grid([thresholds("Check", ROUTE_ICONS)])),
    kql("h-split", "Tables split by a Defender portal rule (_SPLT)", """Usage
| where DataType endswith '_SPLT'
| summarize GB = round(sum(Quantity) / 1024, 3), LastSeen = max(TimeGenerated) by DataType
| order by GB desc""", "table",
        "No split tables in this time range: no Defender portal split rule wrote to this workspace.", width=40, extra=grid()),
])

# ---------------------------------------------------------------------------------------------------- security activity
ACTIVITY = group("tab-activity", "activity", [
    guide("**Security activity.** Sign-ins, administrative changes, network sessions, DNS and web traffic from every source Abstract "
          "delivers, in Microsoft's ASIM terms. Click a user or an address to open its events.", "g-activity", "activity"),
    text("### Sign-ins", "h-auth"),
    kql("a-auth-time", "Sign-ins over time",
        f"{BASE}\n| where {AUTH}\n| extend Result = iff({FAILED}, 'Failed', 'Succeeded')\n"
        f"| summarize Events = count() by bin(TimeGenerated, {{TimeRange:grain}}), Result", "timechart",
        "No sign-in events in this time range for these filters.", width=50, extra=series(("Succeeded", TEAL), ("Failed", RED))),
    kql("a-auth-users", "Users with failed sign-ins", f"""{BASE}
| where {AUTH} and {REAL_USER}
| summarize Failed = countif({FAILED}), Succeeded = countif(not({FAILED})), ['Source IPs'] = dcount(SrcIp),
            Sources = strcat_array(make_set(Source, 4), ', '), ['Last failure'] = maxif(TimeGenerated, {FAILED}) by User = ActorUsername
| where Failed > 0
| top 50 by Failed desc""", "table", "No user had a failed sign-in in this time range.", width=50,
        extra=grid([bar("Failed", RED), bar("Succeeded", TEAL)], export=("User", "SelectedUser"))),
    kql("a-auth-geo", "Failed sign-ins by country (public source addresses)", f"""{BASE}
| where {AUTH} and {FAILED} and {LOCATABLE}
| extend Country = tostring(geo_info_from_ip_address(SrcIp).country)
| where isnotempty(Country)
| summarize Failed = count(), ['Source IPs'] = dcount(SrcIp) by Country""", "map",
        "No failed sign-in came from a public address with a known location in this time range. Private and documentation "
        "addresses (RFC 1918, RFC 5737) have no location and are left off the map.", width=50,
        extra={"mapSettings": {"locInfo": "CountryRegion", "locInfoColumn": "Country", "sizeSettings": "Failed", "sizeAggregation": "Sum",
                               "legendMetric": "Failed", "legendAggregation": "Sum",
                               "itemColorSettings": {"nodeColorField": "Failed", "colorAggregation": "Sum", "type": "heatmap",
                                                     "heatmapPalette": "yellowOrangeRed"}}}),
    kql("a-auth-ips", "Source addresses with failed sign-ins", f"""{BASE}
| where {AUTH} and {FAILED} and isnotempty(SrcIp)
| summarize Failed = count(), Users = dcount(ActorUsername), ['Users tried'] = strcat_array(make_set_if(ActorUsername, {REAL_USER}, 5), ', '), Last = max(TimeGenerated) by ['Source IP'] = SrcIp
| extend Country = iff(ipv4_is_private(['Source IP']) or ipv4_is_in_any_range(['Source IP'], '192.0.2.0/24', '198.51.100.0/24', '203.0.113.0/24'), '', tostring(geo_info_from_ip_address(['Source IP']).country))
| top 50 by Failed desc""", "table", "No failed sign-in recorded a source address in this time range.", width=50,
        extra=grid([bar("Failed", RED)], export=("Source IP", "SelectedIp"))),
    kql("a-user-drill", "Events for user {SelectedUser}", f"""{BASE}
| where base64_encode_tostring(ActorUsername) == '{{SelectedUserKey}}' or base64_encode_tostring(TargetUsername) == '{{SelectedUserKey}}'
| top 200 by TimeGenerated desc
| project TimeGenerated, Source, Table, EventType, EventResult, SrcIp, DstIp, EventMessage, AbstractEventId""", "table",
        "No events for this user in the time range.", visible=selected("SelectedUser"), extra=grid()),
    kql("a-ip-drill", "Events from address {SelectedIp}", f"""{BASE}
| where base64_encode_tostring(SrcIp) == '{{SelectedIpKey}}' or base64_encode_tostring(DstIp) == '{{SelectedIpKey}}'
| top 200 by TimeGenerated desc
| project TimeGenerated, Source, Table, EventType, EventResult, ActorUsername, SrcIp, DstIp, DstPortNumber, EventMessage""", "table",
        "No events for this address in the time range.", visible=selected("SelectedIp"), extra=grid()),
    text("### Administrative and account changes", "h-admin"),
    kql("a-admin-ops", "Most frequent operations",
        f"{BASE}\n| where {ADMIN}\n| extend Operation = iff(isempty(EventType), 'Unknown', EventType)\n"
        "| summarize Events = count() by Operation, Source\n| top 20 by Events desc", "categoricalbar",
        "No administrative or account-change events in this time range.", width=50, extra=series(("Events", BLUE))),
    kql("a-admin-actors", "Who made the changes", f"""{BASE}
| where {ADMIN} and {REAL_USER}
| summarize Events = count(), Operations = dcount(EventType), Failed = countif({FAILED}), Sources = strcat_array(make_set(Source, 4), ', '), Last = max(TimeGenerated) by Actor = ActorUsername
| top 50 by Events desc""", "table", "No administrative event named the user who made it in this time range.", width=50,
        extra=grid([bar("Events", BLUE), bar("Failed", RED)], export=("Actor", "SelectedUser"))),
    text("### Network sessions", "h-net"),
    kql("a-net-ports", "Top destination ports",
        f"{BASE}\n| where {NET} and isnotnull(DstPortNumber)\n| summarize Sessions = count(), Denied = countif({FAILED}) by Port = tostring(DstPortNumber)\n| top 15 by Sessions desc",
        "table", "No network session recorded a destination port in this time range.", width=50,
        extra=grid([bar("Sessions", TEAL), bar("Denied", RED)], filter_=False)),
    kql("a-net-talkers", "Top conversations", f"""{BASE}
| where {NET} and isnotempty(SrcIp) and isnotempty(DstIp)
| summarize Sessions = count(), Denied = countif({FAILED}), Ports = dcount(DstPortNumber), Sources = strcat_array(make_set(Source, 3), ', ') by ['Source IP'] = SrcIp, ['Destination IP'] = DstIp
| top 50 by Sessions desc""", "table", "No network session in this time range had both addresses.", width=50,
        extra=grid([bar("Sessions", TEAL), bar("Denied", RED)], export=("Source IP", "SelectedIp"))),
    text("### DNS and web", "h-dns"),
    kql("a-dns", "Most queried domains", f"""{BASE}
| extend Domain = coalesce(tostring(AbstractEvent.DnsQuery), tostring(AbstractEvent.dns.question.name))
| where isnotempty(Domain)
| summarize Queries = count(), Failed = countif({FAILED}), Sources = strcat_array(make_set(Source, 4), ', ') by Domain
| top 25 by Queries desc""", "table", "No DNS events from Abstract in this time range.", width=50,
        extra=grid([bar("Queries", TEAL), bar("Failed", RED)])),
    kql("a-web", "Web requests by site", f"""{BASE}
| extend Site = coalesce(tostring(AbstractEvent.UrlHostname), tostring(parse_url(tostring(AbstractEvent.Url)).Host),
                         tostring(AbstractEvent.url.domain), tostring(AbstractEvent.destination.domain),
                         tostring(parse_url(tostring(AbstractEvent.url.full)).Host), tostring(parse_url(tostring(AbstractEvent.url.original)).Host))
| where isnotempty(Site)
| summarize Requests = count(), Blocked = countif({FAILED} or tostring(AbstractEvent.DvcAction) in~ ('Deny', 'Block', 'Drop')),
            Sources = strcat_array(make_set(Source, 4), ', ') by Site
| top 25 by Requests desc""", "table", "No web events from Abstract in this time range.", width=50,
        extra=grid([bar("Requests", BLUE), bar("Blocked", RED)])),
])

# ------------------------------------------------------------------------------------------------ detections & response
DETECTIONS = group("tab-detections", "detections", [
    guide("**Detections & response.** Alerts and incidents raised in Microsoft Sentinel from Abstract data, and the findings Abstract's own "
          "detections delivered (when a route from Abstract Findings sends them here). Incidents marked false or benign positive are candidates for the Tune at source "
          "playbook, which creates an Abstract tuning filter for the incident's source IP. It suppresses matching findings once it is applied to the rule in Abstract.", "g-detections", "detections"),
    kql("d-kpi", "", f"""let inc = {ABSTRACT_INCIDENTS};
let alerts = SecurityAlert | where AlertName has 'Abstract' or ProviderName has 'Abstract' or tostring(ExtendedProperties) has 'Abstract';
union (alerts | summarize Value = todouble(count()) | extend Order = 1, Metric = 'Abstract alerts', Detail = 'raised in Sentinel'),
      (inc | summarize Value = todouble(countif(Status != 'Closed')) | extend Order = 2, Metric = 'Open incidents', Detail = 'from Abstract data'),
      (inc | summarize Value = todouble(countif(Status == 'Closed')) | extend Order = 3, Metric = 'Closed incidents', Detail = 'in this range'),
      (inc | where Status == 'Closed' and isnotempty(ClosedTime) | summarize Value = round(todouble(percentile((ClosedTime - CreatedTime) / 1h, 50)), 1), Closed = count()
           | extend Order = 4, Metric = 'Median time to close', Detail = iff(Closed == 0, 'none closed in this range', 'hours') | project-away Closed),
      (inc | summarize Value = todouble(countif(Classification in ('FalsePositive', 'BenignPositive'))) | extend Order = 5, Metric = 'False or benign positives', Detail = 'tune at source')
| order by Order asc
| project Metric, Value, Detail""", "tiles", "No Abstract alerts or incidents in this time range.", size=3,
        extra=tiles(palette=PINK)),
    kql("d-upstream", "Abstract findings delivered (ASimAlertEventLogs)", """union isfuzzy=true
  (ASimAlertEventLogs | where isnotempty(tostring(AdditionalFields.AbstractEventId)) | project TimeGenerated, Finding = tostring(column_ifexists('AlertName', column_ifexists('EventMessage', ''))), Severity = tostring(column_ifexists('AlertSeverity', column_ifexists('EventSeverity', ''))), EventVendor),
  (datatable(TimeGenerated:datetime, Finding:string, Severity:string, EventVendor:string)[])
| summarize Findings = count(), Last = max(TimeGenerated) by Finding, Severity
| top 25 by Findings desc""", "table",
        "No Abstract findings were delivered in this time range. Abstract sends findings to Sentinel through a route from its "
        "Abstract Findings source to this destination, and the solution's asim-alert route stores them here.", width=50, extra=grid([bar("Findings")])),
    kql("d-incidents", "Incidents from Abstract data", f"""{ABSTRACT_INCIDENTS}
| extend Age = iff(Status == 'Closed', ClosedTime - CreatedTime, now() - CreatedTime)
| project Incident = strcat('#', IncidentNumber), Title, Severity, Status, Owner = tostring(Owner.assignedTo), Classification,
          Created = CreatedTime, ['Age (hours)'] = round(Age / 1h, 1), Link = IncidentUrl
| order by Created desc""", "table", "No incident from Abstract data in this time range.",
        extra=grid([{"columnMatch": "Link", "formatter": 7, "formatOptions": {"linkTarget": "Url", "linkLabel": "Open"}},
                    {"columnMatch": "Severity", "formatter": 18, "formatOptions": {"thresholdsOptions": "colors", "thresholdsGrid": [
                        *[{"operator": "==", "thresholdValue": sev, "representation": col, "text": "{0}{1}"} for sev, col in SEVERITY[:3]],
                        {"operator": "Default", "representation": GRAY, "text": "{0}{1}"}]}}])),
    kql("d-tune", "Tune-at-source candidates (false or benign positives)", f"""{ABSTRACT_INCIDENTS}
| where Classification in ('FalsePositive', 'BenignPositive')
| summarize Incidents = count(), Last = max(ClosedTime) by Title, Classification
| order by Incidents desc""", "table",
        "No incident from Abstract data was closed as a false or benign positive in this time range.", width=50,
        extra=grid([bar("Incidents", AMBER)])),
    ])

# -------------------------------------------------------------------------------------------------------- cost & volume
PLAN_PARAM = {"type": 9, "name": "cost-params", "content": {"version": "KqlParameterItem/1.0", "style": "pills", "queryType": 0,
              "resourceType": RES, "parameters": [
    {"version": "KqlParameterItem/1.0", "name": "DefaultPlan", "label": "Price tables as", "type": 2, "isRequired": True, "value": "Analytics",
     "description": "The workbook cannot read a table's plan, so every table is priced on this plan; AbstractLake_CL is priced as Auxiliary.",
     "typeSettings": {"additionalResourceOptions": [], "showDefault": False},
     "jsonData": json.dumps([{"value": p, "label": p} for p in ("Analytics", "Basic", "Auxiliary", "Lake")])}]}}
PRICES_LET = f"let prices = {PRICES};"
USAGE_ROWS = """Usage
| where IsBillable
| extend Plan = iff(DataType == 'AbstractLake_CL', 'Auxiliary', '{DefaultPlan}')
| lookup prices on Plan
| extend GB = Quantity / 1024.0, Usd = Quantity / 1024.0 * UsdPerGb
| extend Abstract = DataType in ('AbstractEventLogs_CL', 'AbstractLake_CL', 'CommonSecurityLog', 'Syslog', 'AWSCloudTrail', 'OktaV2_CL', 'CrowdStrikeHostsV2_CL', 'SecurityEvent', 'AWSVPCFlow', 'CiscoUmbrellaWebTraffic_CL', 'CiscoUmbrellaDNS_CL', 'CiscoUmbrellaCloudFirewall_CL') or DataType startswith 'ASim'"""
USAGE = PRICES_LET + "\n" + USAGE_ROWS
COST = group("tab-cost", "cost", [
    guide("**Cost & volume.** Billable ingestion from the `Usage` table, priced at Azure list prices for East US (Azure Retail Prices "
          "API, before any commitment tier or benefit). **Every dollar figure is an estimate**, for ingestion only: retention beyond the "
          "included period and Abstract's own price are not in it. *Abstract tables* are the tables this solution writes to; shared tables "
          "such as `Syslog` count every row, not only Abstract's.", "g-cost", "cost"),
    PLAN_PARAM,
    kql("c-kpi", "", f"""{PRICES_LET}
let u = materialize({USAGE_ROWS});
let days = max_of(1.0, ({{TimeRange:end}} - {{TimeRange:start}}) / 1d);
union (u | summarize Value = round(sum(GB), 2) | extend Order = 1, Metric = 'Billable GB', Detail = 'all tables'),
      (u | summarize Value = round(sum(Usd), 2) | extend Order = 2, Metric = 'Estimated USD', Detail = 'all tables, list price'),
      (u | summarize Value = round(sum(Usd) / days * 30.4, 2) | extend Order = 3, Metric = 'Estimated USD a month', Detail = 'at this range\\'s daily rate'),
      (u | summarize Value = round(100.0 * sumif(GB, Abstract) / max_of(sum(GB), 0.000001), 1) | extend Order = 4, Metric = 'Abstract share', Detail = '% of billable GB')
| order by Order asc
| project Metric, Value, Detail""", "tiles", "No billable ingestion in this time range.", size=3, extra=tiles(palette=AMBER)),
    kql("c-per-day", "Billable GB per day, by table",
        f"{USAGE}\n| summarize GB = round(sum(GB), 3) by Day = bin(TimeGenerated, 1d), DataType", "barchart",
        "No billable ingestion in this time range.", width=60, extra={"chartSettings": {"showLegend": True, **series(ABSTRACT_SERIES)["chartSettings"]}}),
    kql("c-share", "Abstract tables and everything else",
        f"{USAGE}\n| summarize GB = round(sum(GB), 3) by Kind = iff(Abstract, 'Abstract tables', 'Other tables')", "piechart",
        "No billable ingestion in this time range.", width=40, extra=series(("Abstract tables", PINK), ("Other tables", GRAY))),
    kql("c-tables", "Billable ingestion by table (estimate)", f"""let events = {BASE}
| summarize Events = count() by DataType = Table;
{USAGE}
| summarize GB = round(sum(GB), 3), ['Estimated USD'] = round(sum(Usd), 2) by DataType, Plan, ['USD per GB'] = UsdPerGb, Abstract
| join kind=leftouter events on DataType
| extend ['Abstract events'] = coalesce(Events, 0), ['Events per MB'] = iff(GB > 0, round(coalesce(Events, 0) / (GB * 1024.0), 0), real(null))
| project Table = DataType, GB, ['Estimated USD'], ['Abstract events'], ['Events per MB'], Plan, ['USD per GB']
| order by ['Estimated USD'] desc""", "table", "No billable ingestion in this time range.",
        extra=grid([bar("GB", AMBER), bar("Estimated USD", AMBER)], sort="Estimated USD")),
    kql("c-aggregation", "Events aggregated before delivery (measured)", f"""{BASE}
| summarize Rows = count(), Represented = sum(iff(isnull(EventCount) or EventCount < 1, 1.0, EventCount))
| extend ['Source events per stored row'] = round(Represented / Rows, 2)
| extend Measured = iff(Represented > Rows, strcat(tostring(round(Represented - Rows, 0)), ' source events arrived folded into fewer rows'),
                         'No events were aggregated before delivery in this range')
| project ['Stored rows'] = Rows, ['Source events they represent'] = Represented, ['Source events per stored row'], Measured""", "table",
        "No events in this time range.", extra=grid()),
    text("Prices: Azure Retail Prices API, region eastus, retrieved __RETRIEVED__. Estimates change with your region, commitment tier "
         "and Microsoft's price list.", "c-prices"),
    text("**Microsoft Sentinel data lake.** Analytics-tier data mirrored to the data lake with the same retention is not billed "
         "again. Onboarding to the data lake moves search jobs, Auxiliary logs (the Abstract lake table is one) and long-term "
         "retention onto data lake meters, which Microsoft says can raise costs. A query cannot see whether this workspace is "
         "onboarded, so check that in the Defender portal before comparing these figures with your bill. Sources: "
         "[data lake connectors](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-lake-connectors), "
         "[data lake onboarding](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-lake-onboarding).", "c-lake", "warning"),
])

# ------------------------------------------------------------------------------------------------- compare workspaces
CMP_PARAM = {"type": 9, "name": "cmp-params", "content": {"version": "KqlParameterItem/1.0", "style": "pills", "queryType": 0,
    "resourceType": RES, "parameters": [
    {"version": "KqlParameterItem/1.0", "name": "CompareWorkspaces", "label": "Workspaces to compare", "type": 5,
     "isRequired": True, "multiSelect": True, "quote": "'", "delimiter": ",",
     "description": "Workspaces to compare side by side. These tiles read the tables directly, so they work across workspaces.",
     "query": "where type =~ 'microsoft.operationalinsights/workspaces'\n| project id", "crossComponentResources": ["{Subscription}"],
     "value": ["__WORKSPACE_ID__"],
     "typeSettings": {"resourceTypeFilter": {RES: True}, "additionalResourceOptions": [], "showDefault": False},
     "queryType": 1, "resourceType": ARG}]}}

WORKSPACES = group("tab-workspaces", "workspaces", [
    guide("**Compare workspaces.** Pick several workspaces above this tab's tiles. These tiles read the Abstract tables directly "
          "rather than `ASim_AbstractEvent`, because Log Analytics refuses a query across workspaces that each define that function. "
          "The Vendor, Table and Abstract source filters do not apply here. *Workspace ID* is the workspace's customer ID; the first "
          "grid matches it to a name.", "g-workspaces", "workspaces"),
    CMP_PARAM,
    arg("cw-list", "Workspaces picked", """resources
| where type =~ 'microsoft.operationalinsights/workspaces'
| where id in~ ({CompareWorkspaces})
| project Workspace = name, ['Workspace ID'] = tostring(properties.customerId), Region = location,
          ['Pricing tier'] = tostring(properties.sku.name), ['Retention (days)'] = toint(properties.retentionInDays),
          ['Dedicated cluster'] = iff(isnotempty(tostring(properties.features.clusterResourceId)), 'Linked', 'None'),
          ['Resource group'] = resourceGroup""", "table", "Pick at least one workspace above.", extra=grid()),
    compare("cw-summary", "Abstract events by workspace", f"""{DIRECT_ROWS}
| summarize Events = count(), Sources = dcount(Source), Tables = dcount(Table), LastEvent = max(TimeGenerated) by ['Workspace ID'] = TenantId
| extend ['Minutes since last event'] = round((now() - LastEvent) / 1m, 0)
| order by Events desc""", "table", "No Abstract events in the picked workspaces in this time range.",
        extra=grid([bar("Events", PINK)])),
    compare("cw-tables", "Abstract events by workspace and table", f"""{DIRECT_ROWS}
| summarize Events = count(), LastEvent = max(TimeGenerated) by ['Workspace ID'] = TenantId, Table
| order by ['Workspace ID'] asc, Events desc""", "table", "No Abstract events in the picked workspaces in this time range.",
        width=60, extra=grid([bar("Events", PINK)])),
    compare("cw-billable", "Billable GB in the Abstract tables, by workspace", f"""Usage
| where DataType in ({TABLES_IN}) or DataType endswith '_SPLT'
| summarize GB = round(sum(Quantity) / 1024, 3) by ['Workspace ID'] = TenantId, Table = DataType
| order by GB desc""", "table", "No billable ingestion into the Abstract tables in this time range.", width=40,
        extra=grid([bar("GB", AMBER)])),
    compare("cw-errors", "Data Collection Rule errors on the Abstract stream, by workspace", f"""{DCR_ERRORS}
| where isnotempty(OperationName)
| summarize Rows = count(), Latest = max(TimeGenerated) by ['Workspace ID'] = TenantId, OperationName
| order by Latest desc""", "table",
        "No Data Collection Rule error on the Abstract stream in the picked workspaces in this time range.", extra=grid()),
])

# ----------------------------------------------------------------------------------------------------------- how to use
HELP = group("tab-help", "help", [
    text("""### How this workbook counts
- Every event tile reads the **`ASim_AbstractEvent`** workspace function, which this solution installs. It returns each Abstract event once, wherever the deployment stored it, with Microsoft ASIM column names, plus `AbstractSourceTable` (the table) and `AbstractDataset` (the Abstract source).
- The **Vendor**, **Table** and **Abstract source** filters apply to every event tile. The cost tiles read the `Usage` table, which has no vendor.
- **Click a row** in a grid to open its events below the grid. Clear it by clicking the row again.
- A tile with nothing to show says why, in place of a chart.
- **One workspace at a time.** Log Analytics refuses a query across two workspaces that both define `ASim_AbstractEvent`, so pick each workspace in turn. The **Compare workspaces** tab reads the tables directly and takes several at once.

### Reuse the same data in Logs and hunting
```kusto
// Every Abstract event in the last day, by source
ASim_AbstractEvent
| where TimeGenerated > ago(1d)
| summarize Events = count() by EventVendor, EventProduct, AbstractSourceTable
```
```kusto
// Failed sign-ins by user, across every source Abstract delivers
ASim_AbstractEvent
| where TimeGenerated > ago(1d)
| where EventResult =~ 'Failure' and isnotempty(ActorUsername)
| summarize Failures = count(), Sources = make_set(EventProduct) by ActorUsername
| order by Failures desc
```
```kusto
// One Abstract event in full, by its id
ASim_AbstractEvent
| where AbstractEventId == '<id from any grid>'
| project TimeGenerated, AbstractSourceTable, AbstractEvent
```

### What is measured and what is estimated
- Counts, delays, coverage percentages and aggregation are measured from the stored events.
- Dollar figures are estimates at Azure list price for East US; they cover ingestion only.

### Help
Questions or help: email support@abstract.security or use https://www.abstract.security/contact-us.""", "help-text"),
])

WORKBOOK = {"version": "Notebook/1.0", "styleSettings": {"paddingStyle": "wide"},
            "items": [HEADER, PARAMS, TAB_LINKS, CASE, SOURCES, HEALTH, ACTIVITY, DETECTIONS, COST, WORKSPACES, HELP],
            "fallbackResourceIds": ["__WORKSPACE_ID__"],
            "fromTemplateId": "sentinel-AbstractSecurity"}


REPO = HERE.parents[3]
PACK_DIR = REPO / "templates" / "azure" / "azure-destination-sentinel-content-pack"
NS = uuid.UUID("6f0b6b8e-5d2a-4c1e-9a55-2f0c5e1b7a10")         # build_content.py's namespace for new content ids
HUB_ID = str(uuid.uuid5(NS, "workbook/abstract-sentinel"))      # the same content id in the solution and the pack
TITLE = "Abstract Security for Microsoft Sentinel"
OLD_PACK_WORKBOOKS = ("d67cbed4-8474-5230-8f45-e06905417e1b", "e1f2a3b4-5c6d-5e7f-8a9b-0c1d2e3f4a5b")   # Pipeline Overview, Value & ROI
# ARM caps a string at 131,072 characters, both as a literal ("template language expression literal limit exceeded") and
# as an expression's result ("exceeds the maximum length limit"), both measured 2026-12-04 (lab evidence 214b): the
# workbook therefore ships as one compact JSON string, and the build fails before it reaches that size. The margin covers
# the workspace and subscription ids the expression puts in place of the placeholders.
ARM_STRING_LIMIT = 131072
WORKBOOK_LIMIT = ARM_STRING_LIMIT - 2000
HUB_VARS = ["hubWorkbook"]
HUB_DATA = ("[replace(replace(variables('hubWorkbook'), '__WORKSPACE_ID__', "
            "resourceId('Microsoft.OperationalInsights/workspaces', parameters('workspace'))), "
            "'__SUBSCRIPTION_ID__', subscription().subscriptionId)]")


def compact(doc):
    return json.dumps(doc, separators=(",", ":"))


def workbook_variables(text):
    """The workbook JSON as the template variable hubWorkbook; refuses a workbook ARM would refuse."""
    if len(text) >= WORKBOOK_LIMIT:
        raise SystemExit(f"the workbook is {len(text)} characters; ARM refuses a string of {ARM_STRING_LIMIT} or more "
                         f"(limit here {WORKBOOK_LIMIT}, leaving room for the ids). Make tiles share less text or move a tab out.")
    return {"hubWorkbook": text}


def workbook_text(variables):
    return variables["hubWorkbook"]


def filled():
    """The workbook with the price table filled from prices.json, as build_content.own_workbook fills it."""
    prices = json.loads((REPO / "tools" / "sentinel_playbook" / "prices.json").read_text())
    rows = ", ".join(f'"{t.capitalize()}", {v["ingest_per_gb"]}' for t, v in prices["tiers"].items())
    return json.loads(OUT.read_text().replace("__PRICE_ROWS__", json.dumps(rows)[1:-1])
                      .replace("__RETRIEVED__", prices["retrieved_utc"][:10]))


def _brand(doc):
    """The same brand pass every generator runs before writing (logo header on the workbook's first text item)."""
    import sys
    sys.path.insert(0, str(REPO / "tools" / "sentinel-solution" / "brand"))
    import apply_brand
    return apply_brand.brand_document(doc, template=PACK_DIR.name)


def sync_pack(check=False):
    """Put this workbook in the content pack in place of Pipeline Overview and Value & ROI. Returns True when changed."""
    path = PACK_DIR / "mainTemplate.json"
    before = path.read_text()
    doc = json.loads(before)
    wb_pid = f"[resourceId('Microsoft.Insights/workbooks', guid(parameters('workspace'),'{HUB_ID}'))]"
    keep, meta_tmpl = [], None
    for r in doc["resources"]:
        if r["type"] == "Microsoft.Insights/workbooks":
            continue
        if r["type"].endswith("/metadata") and "/Workbook-" in r["name"]:
            meta_tmpl = meta_tmpl or r
            continue
        keep.append(r)
    wb = {"type": "Microsoft.Insights/workbooks", "apiVersion": "2022-04-01", "name": f"[guid(parameters('workspace'),'{HUB_ID}')]",
          "location": "[parameters('workspaceLocation')]", "kind": "shared",
          "properties": {"displayName": TITLE, "serializedData": HUB_DATA, "version": "1.0", "category": "sentinel",
                         "sourceId": "[resourceId('Microsoft.OperationalInsights/workspaces', parameters('workspace'))]"}}
    meta = json.loads(json.dumps(meta_tmpl))
    meta["name"] = f"[concat(parameters('workspace'),'/Microsoft.SecurityInsights/Workbook-{HUB_ID}')]"
    meta["dependsOn"] = [wb_pid]
    meta["properties"].update({"parentId": wb_pid, "contentId": HUB_ID})
    at = next(i for i, r in enumerate(keep) if r["type"].endswith("dataConnectorDefinitions"))
    keep[at:at] = [wb, meta]
    doc["resources"] = keep
    for k in [k for k in doc["variables"] if k.startswith("hubWorkbook")]:
        del doc["variables"][k]
    doc["variables"].update(workbook_variables(compact(filled())))
    pkg = next(r for r in keep if r["type"].endswith("contentPackages"))
    crit = [c for c in pkg["properties"]["dependencies"]["criteria"] if c.get("kind") != "Workbook"]
    crit.append({"kind": "Workbook", "contentId": HUB_ID, "version": "1.0.0"})
    pkg["properties"]["dependencies"]["criteria"] = crit
    after = json.dumps(_brand(doc), indent=2, ensure_ascii=False) + "\n"
    # The Content hub source folder carries the workbook as its own ARM template, like the rest of content/.
    src_dir = PACK_DIR / "content" / "workbooks"
    src = {"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#", "contentVersion": "1.0.0.0",
           "metadata": {"title": f"{TITLE} workbook", "author": "Abstract Security - support@abstract.security",
                        "description": "One tabbed workbook over every Abstract event in the workspace: the case, sources and coverage, "
                                       "data health, security activity, detections and response, cost and volume."},
           "parameters": {"workspaceName": {"type": "string"}, "workbookDisplayName": {"type": "string", "defaultValue": TITLE}},
           "variables": {"workbookId": "[guid(parameters('workspaceName'), 'abstract-sentinel-workbook')]",
                         "workbook": json.dumps(filled())},
           "resources": [{"type": "Microsoft.Insights/workbooks", "apiVersion": "2022-04-01", "name": "[variables('workbookId')]",
                          "location": "[resourceGroup().location]", "kind": "shared",
                          "properties": {"displayName": "[parameters('workbookDisplayName')]",
                                         "serializedData": "[replace(replace(variables('workbook'), '__WORKSPACE_ID__', resourceId('Microsoft.OperationalInsights/workspaces', parameters('workspaceName'))), '__SUBSCRIPTION_ID__', subscription().subscriptionId)]",
                                         "version": "1.0", "category": "sentinel",
                                         "sourceId": "[resourceId('Microsoft.OperationalInsights/workspaces', parameters('workspaceName'))]"}}]}
    src_text = json.dumps(_brand(src), indent=2, ensure_ascii=False) + "\n"
    src_path = src_dir / "abstract-sentinel.workbook.json"
    old_srcs = [f for f in src_dir.glob("*.workbook.json") if f.name != src_path.name]
    changed = after != before or not src_path.exists() or src_path.read_text() != src_text or bool(old_srcs)
    if not check:
        path.write_text(after)
        src_path.write_text(src_text)
        for f in old_srcs:
            f.unlink()
    return changed


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", action="store_true", help="also put the workbook in the content pack's mainTemplate.json")
    ap.add_argument("--check", action="store_true", help="exit 1 if abstract-sentinel.json (or, with --pack, the pack) is stale")
    a = ap.parse_args()
    text = json.dumps(WORKBOOK, indent=2) + "\n"
    stale = not OUT.exists() or OUT.read_text() != text
    if not a.check:
        OUT.write_text(text)
        print(f"wrote {OUT.name}")
    if a.pack:
        stale = sync_pack(a.check) or stale
        print("content pack " + (("stale" if stale else "current") if a.check else "updated"))
    if a.check and stale:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
