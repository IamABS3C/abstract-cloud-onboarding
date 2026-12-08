#!/usr/bin/env python3
"""Writes the four Abstract Security for Microsoft Sentinel workbooks and the assessment query catalog.

  Operations              data arriving per table, ingestion delay, DCR and transformation errors, connector health,
                          playbook and automation runs, the Abstract destination's health (the tabs hub.py built)
  Detection & Response    every analytics rule and hunting query with MITRE, firing / silent / noisy rules, tuning
                          candidates, MTTD and MTTR trended, automation coverage, ASIM parser use, the Abstract side
  Cost & Value            billable GB per table, plans and retention, duplicate data, automation run cost, commitment
                          tier against pay-as-you-go, routing options per source family, scenarios, the comparison
  Discovery & Assessment  inventory, SOC assessment scorecard, portability (what depends on Microsoft-only features),
                          source coverage (sources on generic ingestion, what leaving them generic costs, collection gaps)

One workbook could not hold all of this: ARM refuses a string of 131,072 characters or more (hub.py, measured
2026-12-04), and the tabbed workbook was already at 127,263. Each workbook here is its own ARM variable, checked
against the same limit, and links to the other three.

Every tile written here is also an entry in ../../../sentinel-discovery/assessment-catalog.json, so the installer runs
the same queries (see tools/sentinel-discovery/README.md, "Assessment catalog"). Each entry carries what to do next and,
where an empty result is possible, a control query that proves the empty result is real.

Rules every new tile follows:
- It says what to do next: a "Next step" column computed per row, or the tile's noDataMessage.
- A number is Measured (read from this workspace) or Modelled (a price or a rate you set, with its source). Tiles say which.
- Microsoft facts quoted on a tile come from learn.microsoft.com pages listed in facts/assessment-facts.json with dates.

Run: python3 suite.py [--check]
"""
from __future__ import annotations

import copy
import json
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hub  # noqa: E402  (the shared builders and the tabs moved here from the tabbed workbook)
from hub import (AMBER, BLUE, GRAY, PINK, RED, TEAL, ORANGE, RES, ARG, bar, grid, group, hidden, kql, num, series,  # noqa: E402
                 text, text_col, tiles)

REPO = HERE.parents[3]
CATALOG = REPO / "tools" / "sentinel-discovery" / "assessment-catalog.json"
PRICES = json.loads((REPO / "tools" / "sentinel_playbook" / "prices.json").read_text())
TIERS = json.loads((HERE / "commitment-tiers.json").read_text())
NS = uuid.UUID("6f0b6b8e-5d2a-4c1e-9a55-2f0c5e1b7a10")     # build_content.py's namespace
OUTS = {}

# --------------------------------------------------------------------------------------------- the four workbooks
# Operations keeps the tabbed workbook's content id, so a deployment that had the tabbed workbook updates it in place
# instead of leaving it beside the new ones.
WORKBOOKS = {
    "operations": {"title": "Abstract Security for Microsoft Sentinel: Operations", "id": str(uuid.uuid5(NS, "workbook/abstract-sentinel")),
                   "file": "abstract-operations.json", "placeholder": "__WB_OPERATIONS__"},
    "detection": {"title": "Abstract Security for Microsoft Sentinel: Detection & Response", "id": str(uuid.uuid5(NS, "workbook/abstract-detection")),
                  "file": "abstract-detection.json", "placeholder": "__WB_DETECTION__"},
    "cost": {"title": "Abstract Security for Microsoft Sentinel: Cost & Value", "id": str(uuid.uuid5(NS, "workbook/abstract-cost")),
             "file": "abstract-cost.json", "placeholder": "__WB_COST__"},
    # Internal names say "assessment": the solution template names no Discovery feature (tools/templates/tests/
    # test_sentinel_no_discovery.py); only the title Matt asked for carries the word.
    "assessment": {"title": "Abstract Security for Microsoft Sentinel: Discovery & Assessment", "id": str(uuid.uuid5(NS, "workbook/abstract-discovery")),
                   "file": "abstract-assessment.json", "placeholder": "__WB_ASSESSMENT__"},
}
SHORT = {"operations": "Operations", "detection": "Detection & Response", "cost": "Cost & Value", "assessment": "Discovery & Assessment"}

ENTRIES: list[dict] = []          # the catalog

sys.path.insert(0, str(REPO / "tools" / "sentinel-ccf"))
import api_connector  # noqa: E402  (the API connector's tables: their columns make the empty fallback)


def ABS(table):
    """An Abstract API connector table, or an empty table with its columns when the connector is not installed."""
    cols = ", ".join(f"{c}:{'bool' if t == 'boolean' else t}" for c, t in api_connector.COLUMNS[table])
    return f"union isfuzzy=true {table}, (datatable({cols})[])"



def entry(wb, tab, item, engine, next_step, control=None, role=None, cost=None, expect_empty=None):
    """Register a tile in the catalog. control: a KQL (la) query whose non-zero answer proves an empty tile is real."""
    c = item["content"]
    ENTRIES.append({
        "id": item["name"], "workbook": wb, "tab": tab, "title": c.get("title") or item["name"], "engine": engine,
        "query": json.loads(c["query"]) if engine in ("arm", "merge") else c["query"],
        "visualization": c.get("visualization"), "next_step": next_step, "empty_means": c.get("noDataMessage"),
        "control": control, "expect_empty": expect_empty,
        "role": role or {"la": "Log Analytics Reader on the workspace", "arg": "Reader on the subscription",
                         "arm": "Microsoft Sentinel Reader on the workspace", "merge": "Microsoft Sentinel Reader and Log Analytics Reader"}[engine],
        "cost": cost or ("Not charged: Analytics-plan tables only." if engine == "la" else "Not charged: a management read."),
    })
    return item


def T(wb, tab, name, title, query, viz, nodata, next_step, width=None, extra=None, control=None, size=0, expect_empty=None):
    """A Log Analytics tile over {Workspace} in {TimeRange}."""
    return entry(wb, tab, kql(name, title, query, viz, nodata, size=size, width=width, extra=extra), "la", next_step,
                 control=control, expect_empty=expect_empty)


def A(wb, tab, name, title, query, viz, nodata, next_step, width=None, extra=None):
    """A Resource Graph tile over {Subscription}."""
    return entry(wb, tab, hub.arg(name, title, query, viz, nodata, width=width, extra=extra), "arg", next_step)


def M(wb, tab, name, title, path, api, columns, nodata, next_step, table_path="$.value", width=None, extra=None, visible=None):
    """An Azure Resource Manager tile: GET {Workspace}<path>, rows from table_path, one column per (jsonpath, name)."""
    q = {"version": "ARMEndpoint/1.0", "data": None, "headers": [], "method": "GET", "path": "{Workspace}" + path,
         "urlParams": [{"key": "api-version", "value": api}], "batchDisabled": False,
         "transformers": [{"type": "jsonpath", "settings": {"tablePath": table_path,
                                                            "columns": [{"path": p, "columnid": n} for p, n in columns]}}]}
    c = {"version": "KqlItem/1.0", "query": json.dumps(q), "size": 0, "title": title, "noDataMessage": nodata,
         "noDataMessageStyle": 3, "queryType": 12, "visualization": "table"}
    c.update(extra or {})
    item = {"type": 3, "content": c, "name": name}
    if width:
        item["customWidth"] = str(width)
    if visible:
        item["conditionalVisibility"] = visible
    return entry(wb, tab, item, "arm", next_step)


NEVER = {"parameterName": "Tab", "comparison": "isEqualTo", "value": "__never__"}   # a data step that is never shown


def MERGE(wb, tab, name, title, left, right, left_col, right_col, columns, nodata, next_step, extra=None):
    """A workbook merge of two hidden steps (left outer join). columns: (side, original, shown)."""
    mid = str(uuid.uuid5(NS, f"merge/{name}"))
    q = {"version": "Merge/1.0", "merges": [{"id": mid, "mergeType": "leftouter", "leftTable": left, "rightTable": right,
                                             "leftColumn": left_col, "rightColumn": right_col}],
         "projectRename": [{"originalName": f"[{left if side == 'L' else right}].{orig}", "mergedName": shown, "fromId": mid}
                           for side, orig, shown in columns]}
    c = {"version": "KqlItem/1.0", "query": json.dumps(q), "size": 0, "title": title, "noDataMessage": nodata,
         "noDataMessageStyle": 3, "queryType": 7, "visualization": "table"}
    c.update(extra or {})
    return entry(wb, tab, {"type": 3, "content": c, "name": name}, "merge", next_step)


def links(current):
    """The bar that links the four workbooks; __WB_*__ become each workbook's resource id at deployment."""
    return {"type": 11, "name": "suite-links", "content": {"version": "LinkItem/1.0", "style": "paragraph", "links": [
        {"id": f"open-{k}", "linkTarget": "WorkbookTemplate", "linkLabel": ("> " if k == current else "") + SHORT[k], "style": "link",
         "workbookContext": {"componentIdSource": "workbook", "resourceIdsSource": "workbook", "templateIdSource": "static",
                             "templateId": v["placeholder"], "typeSource": "workbook", "gallerySource": "workbook"}}
        for k, v in WORKBOOKS.items()]}}


def header(key, lead):
    return text(f"## {WORKBOOKS[key]['title']}\n{lead}", "header")


def tabs(items):
    return {"type": 11, "name": "tabs", "content": {"version": "LinkItem/1.0", "style": "tabs", "links": [
        {"id": f"tab-{k}", "cellValue": "Tab", "linkTarget": "parameter", "linkLabel": label, "subTarget": k, "style": "link"}
        for k, label in items]}}


def retab(group_item, new_tab=None):
    """Reuse one of hub.py's tab groups (unchanged queries, already gated by hub_gate.py)."""
    g = json.loads(json.dumps(group_item))
    if new_tab:
        g["conditionalVisibility"]["value"] = new_tab
    return g


def doc(items):
    return {"version": "Notebook/1.0", "styleSettings": {"paddingStyle": "wide"}, "items": items,
            "fallbackResourceIds": ["__WORKSPACE_ID__"], "fromTemplateId": "sentinel-AbstractSecurity"}


# ------------------------------------------------------------------------------------------- shared parameter sets
def _p(name, label, ptype, **kw):
    return {"version": "KqlParameterItem/1.0", "name": name, "label": label, "type": ptype, **kw}


SUB_WS_TIME = [hub.PARAMS["content"]["parameters"][0], {**hub.PARAMS["content"]["parameters"][1],
               "description": "The workspace to assess. Any Sentinel workspace: these tabs do not need the Abstract solution."},
               hub.PARAMS["content"]["parameters"][2]]
ANALYTICS_PRICE = PRICES["tiers"]["analytics"]["ingest_per_gb"]
PRICE_SOURCE = f"Azure Retail Prices API, eastus, retrieved {PRICES['retrieved_utc'][:10]}"
LEAN_PARAMS = {"type": 9, "name": "parameters", "content": {"version": "KqlParameterItem/1.0", "style": "pills", "queryType": 0,
               "resourceType": RES, "parameters": SUB_WS_TIME + [
    _p("PricePerGB", "Analytics price per GB (USD)", 1, isRequired=True, value=str(ANALYTICS_PRICE),
       description=f"Modelled. Default: pay-as-you-go Analytics at list price ({PRICE_SOURCE}). Set your own after discounts."),
    # Round 7 (review finding 8): the cost and assessment tabs gate their guidance banners on Guidance, which only the
    # Operations and Detection workbooks declared, so 11 banners could never show.
    next(p for p in hub.PARAMS["content"]["parameters"] if p["name"] == "Guidance"),
]}}
COST_PARAMS = json.loads(json.dumps(LEAN_PARAMS))
COST_PARAMS["content"]["parameters"] += [
    _p("ReductionPct", "Reduction before ingest (%)", 1, isRequired=True, value="30",
       description="Modelled, entered by you: the share of volume a pipeline removes before ingest. 30 is a placeholder, "
                   "not a measurement. With the Abstract API connector installed, the measured rate shows on the Scenarios tab."),
    _p("KeepPct", "Raw data still needed in Analytics (%)", 1, isRequired=True, value="20",
       description="Modelled, entered by you: for the first-tier scenario, the share of raw volume that rules, hunting or "
                   "compliance still need in the Analytics tier. 20 is a placeholder."),
]

# ---------------------------------------------------------------------------------------- reusable query fragments
USAGE_BY_TABLE = """Usage
| where TimeGenerated {TimeRange}
| summarize BillableGB = sumif(Quantity, IsBillable) / 1000.0, FreeGB = sumif(Quantity, not(IsBillable)) / 1000.0,
            LastRecord = max(EndTime) by Table = DataType"""
DAYS = "let days = max_of(1.0, ({TimeRange:end} - {TimeRange:start}) / 1d);"
# Source families for routing and scenarios. Defender XDR advanced hunting tables, by Microsoft's table names.
FAMILY_CASE = """case(Table in ('SecurityEvent', 'WindowsEvent', 'Event', 'WindowsFirewall', 'SysmonEvent') or Table startswith 'ASimProcess' or Table startswith 'ASimRegistry' or Table startswith 'ASimFile', 'Windows and endpoint',
     Table startswith 'Device' or Table startswith 'Email' or Table startswith 'Identity' or Table in ('CloudAppEvents', 'AlertInfo', 'AlertEvidence', 'UrlClickEvents', 'OfficeActivity'), 'Defender and Microsoft 365',
     Table in ('AzureActivity', 'AzureDiagnostics', 'SigninLogs', 'AADNonInteractiveUserSignInLogs', 'AuditLogs', 'AADServicePrincipalSignInLogs', 'AADManagedIdentitySignInLogs', 'MicrosoftGraphActivityLogs') or Table startswith 'AZ' or Table startswith 'Storage' or Table startswith 'AKS', 'Azure and Entra ID',
     Table in ('CommonSecurityLog', 'Syslog') or Table startswith 'ASimNetwork' or Table startswith 'ASimDns' or Table startswith 'ASimWeb' or Table startswith 'AWSVPC', 'Network, CEF and Syslog',
     Table endswith '_CL', 'Custom and SaaS (_CL)',
     Table in ('SecurityAlert', 'SecurityIncident', 'SentinelHealth', 'SentinelAudit', 'Usage', 'Operation', 'Heartbeat'), 'Sentinel and workspace',
     Table startswith 'ASim', 'Normalized (ASIM)',
     'Other')"""
DEFENDER_TABLES = ("'DeviceEvents', 'DeviceProcessEvents', 'DeviceNetworkEvents', 'DeviceFileEvents', 'DeviceRegistryEvents', "
                   "'DeviceLogonEvents', 'DeviceImageLoadEvents', 'DeviceInfo', 'DeviceNetworkInfo', 'DeviceFileCertificateInfo', "
                   "'EmailEvents', 'EmailAttachmentInfo', 'EmailUrlInfo', 'EmailPostDeliveryEvents', 'IdentityLogonEvents', "
                   "'IdentityQueryEvents', 'IdentityDirectoryEvents', 'IdentityInfo', 'CloudAppEvents', 'AlertInfo', 'AlertEvidence', 'UrlClickEvents'")
TABLE_EXISTS = lambda tables: ("union isfuzzy=true " + ", ".join(f"({t} | take 1 | extend T = '{t}')" for t in tables) +
                               ", (datatable(T:string)[]) | summarize Present = dcount(T)")

# ================================================================================================== OPERATIONS
OPS = "operations"
OPS_TABS = [("ingest", "Data arriving"), ("connectors", "Connectors & automation"), ("health", "Abstract destination"),
            ("sources", "Abstract sources"), ("case", "What Abstract delivered"), ("workspaces", "Compare workspaces")]
OPS_INGEST = group("tab-ingest", "ingest", [
    hub.guide("**Data arriving.** Every table in the workspace, not only Abstract's: billable volume from `Usage`, how late rows "
              "arrive (ingestion time minus event time), and the errors Data Collection Rules logged. Each row says what to do next.",
              "g-ingest", "ingest"),
    T(OPS, "ingest", "o-tables", "Tables: volume, last record and trend (Measured)", f"""{DAYS}
let mid = {{TimeRange:start}} + ({{TimeRange:end}} - {{TimeRange:start}}) / 2;
Usage
| where TimeGenerated {{TimeRange}}
| summarize GB = round(sum(Quantity) / 1000.0, 3), Billable = max(toint(IsBillable)), LastRecord = max(EndTime),
            First = sumif(Quantity, StartTime < mid), Second = sumif(Quantity, StartTime >= mid) by Table = DataType
| extend ['GB a day'] = round(GB / days, 3), ['Change %'] = iff(First > 0, round(100.0 * (Second - First) / First, 0), real(null)),
         ['Hours since last record'] = round((now() - LastRecord) / 1h, 1)
| extend ['Next step'] = case(['Hours since last record'] > 24, 'Silent for a day: check the connector or forwarder that feeds it',
                              ['Change %'] < -50, 'Volume halved: confirm a source was not lost',
                              ['Change %'] > 100, 'Volume doubled: find the new source before it reaches the bill',
                              Billable == 0, 'Free table: no action',
                              'Flowing')
| project Table, ['GB a day'], GB, ['Change %'], ['Hours since last record'], Billable = Billable == 1, ['Next step']
| order by GB desc""", "table", "Usage has no rows in this time range: the workspace received no data, or Usage is not readable. "
      "Widen the time range.", "Fix tables marked silent first, then the largest change.",
      extra=grid([bar("GB a day", AMBER), num("Change %", BLUE), text_col("Next step", "35%")], sort="GB"),
      control="Usage | take 1 | count"),
    T(OPS, "ingest", "o-delay", "Ingestion delay by table, last hour (Measured)", """union withsource = _Tbl *
| where ingestion_time() > ago(1h)
| extend Table = _Tbl
| extend DelayMin = (ingestion_time() - TimeGenerated) / 1m
| where DelayMin between (-60.0 .. 10080.0)
| summarize Rows = count(), ['p50 min'] = round(percentile(DelayMin, 50), 1), ['p95 min'] = round(percentile(DelayMin, 95), 1),
            ['Max min'] = round(max(DelayMin), 1) by Table
| extend ['Next step'] = case(['p95 min'] > 60, 'Late by more than an hour: scheduled rules with a 5-minute lookback will miss these rows; add ingestion_time() to their filters or raise the lookback',
                              ['p95 min'] > 15, 'Late by more than 15 minutes: check the collector or the source batching',
                              'On time')
| order by ['p95 min'] desc""", "table", "No rows arrived in the last hour. Check Data arriving above.",
      "Raise lookbacks or fix batching for tables late by more than an hour.",
      extra=grid([bar("p95 min", RED), text_col("Next step", "40%")]), control="union * | where ingestion_time() > ago(1d) | take 1 | count"),
    T(OPS, "ingest", "o-dcr-errors", "Data Collection Rule and transformation errors (Measured)", """union isfuzzy=true DCRLogErrors, (datatable(TimeGenerated:datetime, OperationName:string, InputStreamId:string, Message:string, _ResourceId:string)[])
| where TimeGenerated {TimeRange}
| extend Rule = tostring(split(_ResourceId, '/')[-1])
| summarize Records = count(), Last = max(TimeGenerated), Example = take_any(substring(Message, 0, 200)) by Rule, InputStreamId, OperationName
| extend ['Next step'] = case(OperationName has 'Transform', 'Fix the transformation: rows that fail it are dropped',
                              OperationName has 'Ingestion', 'Fix the schema or the sender: rows that do not match the stream are dropped',
                              'Read the example and fix the rule')
| order by Records desc""", "table",
      "No Data Collection Rule error in this time range. That is the healthy result only if error logging is on for each rule: "
      "check that DCRLogErrors exists (the control below) and that each rule has a diagnostic setting.",
      "Fix each rule with errors; rows behind them never reached a table.", extra=grid([bar("Records", RED), text_col("Example", "30%")]),
      control="union isfuzzy=true DCRLogErrors, (datatable(TimeGenerated:datetime)[]) | count", expect_empty="healthy when error logging is on"),
    A(OPS, "ingest", "o-dcr-logging", "Data Collection Rules and where their errors go", """where type =~ 'microsoft.insights/datacollectionrules'
| extend Flows = array_length(properties.dataFlows), Kind = tostring(kind)
| mv-expand d = properties.destinations.logAnalytics
| summarize Workspaces = make_set(tostring(split(tostring(d.workspaceResourceId), '/')[-1])), Flows = max(Flows) by Rule = name, Kind, resourceGroup
| extend ['Next step'] = iff(Flows >= 18, 'Near the 20-dataflow limit: split the rule before adding a route', 'Turn on error logging if this rule has none')
| order by Flows desc""", "table", "No Data Collection Rule in the picked subscriptions.", "Split rules near the dataflow limit."),
])
SENTINEL_HEALTH = "union isfuzzy=true SentinelHealth, (datatable(TimeGenerated:datetime, SentinelResourceType:string, SentinelResourceName:string, Status:string, Description:string, OperationName:string, ExtendedProperties:dynamic, SentinelResourceKind:string)[])"
OPS_CONNECTORS = group("tab-connectors", "connectors", [
    hub.guide("**Connectors & automation.** From `SentinelHealth`, which exists only when *Auditing and health monitoring* is on in "
              "Sentinel settings. Playbook run failures come from Logic Apps diagnostics (`AzureDiagnostics`, category WorkflowRuntime), "
              "which each Logic App must send to this workspace.", "g-conn", "connectors"),
    T(OPS, "connectors", "o-conn-health", "Data connectors: last status (Measured)", f"""{SENTINEL_HEALTH}
| where TimeGenerated {{TimeRange}} and SentinelResourceType == 'Data connector'
| summarize Failures = countif(Status != 'Success'), Checks = count(), arg_max(TimeGenerated, Status, Description) by Connector = SentinelResourceName, Kind = SentinelResourceKind
| extend ['Next step'] = case(Status != 'Success', strcat('Failing now: ', Description), Failures > 0, 'Failed earlier in the range: watch it', 'Healthy')
| project Connector, Kind, Status, Failures, Checks, Last = TimeGenerated, ['Next step']
| order by Failures desc""", "table",
      "No connector health records. Turn on Auditing and health monitoring in Sentinel settings; until then connector failures are invisible.",
      "Fix failing connectors; turn on health monitoring if this is empty.", extra=grid([bar("Failures", RED), text_col("Next step", "35%")]),
      control=f"{SENTINEL_HEALTH} | count"),
    T(OPS, "connectors", "o-rule-health", "Analytics rule runs: failures and partial runs (Measured)", f"""{SENTINEL_HEALTH}
| where TimeGenerated {{TimeRange}} and SentinelResourceType == 'Analytics Rule'
| summarize Runs = count(), Failed = countif(Status == 'Failure'), Partial = countif(Status == 'PartialSuccess'),
            Last = max(TimeGenerated), Reason = take_anyif(Description, Status != 'Success') by Rule = SentinelResourceName
| extend ['Next step'] = case(Failed > 0, 'Rule failed to run: open it and fix the query or its permissions',
                              Partial > 0, 'Partial runs: some results were not processed; check its alert limit and entity mapping', 'Healthy')
| order by Failed desc, Partial desc""", "table", "No analytics rule runs recorded. Health monitoring may be off, or no scheduled rule ran.",
      "Fix failing rules first: they detect nothing.", extra=grid([bar("Failed", RED), bar("Partial", ORANGE), text_col("Next step", "30%")]),
      control=f"{SENTINEL_HEALTH} | count"),
    T(OPS, "connectors", "o-automation-runs", "Automation rules and the playbooks they started (Measured)", f"""{SENTINEL_HEALTH}
| where TimeGenerated {{TimeRange}} and SentinelResourceType in ('Automation rule', 'Playbook')
| extend P = parse_json(tostring(ExtendedProperties))
| extend Ok = toint(P.ActionsTriggeredSuccessfully), Total = toint(P.TotalActions)
| summarize Runs = count(), Failed = countif(Status != 'Success'), ['Actions failed'] = sum(max_of(0, Total - Ok)),
            Playbooks = make_set(tostring(split(tostring(P.TriggeredPlaybooks[0].WorkflowId), '/')[-1]), 5), Last = max(TimeGenerated)
            by Type = SentinelResourceType, Name = SentinelResourceName
| extend ['Next step'] = iff(Failed > 0 or ['Actions failed'] > 0, 'Open the failed run: a playbook or permission is broken', 'Healthy')
| order by Failed desc, Runs desc""", "table", "No automation or playbook runs in this time range.",
      "Fix rules whose actions fail; a playbook that never starts protects nothing.",
      extra=grid([bar("Runs", TEAL), bar("Failed", RED), text_col("Next step", "25%")]), control=f"{SENTINEL_HEALTH} | count"),
    T(OPS, "connectors", "o-logic-runs", "Logic App runs and failures (Measured, needs Logic App diagnostics)", """union isfuzzy=true AzureDiagnostics, (datatable(TimeGenerated:datetime, ResourceProvider:string, Category:string, OperationName:string, status_s:string, resource_workflowName_s:string, Resource:string)[])
| where TimeGenerated {TimeRange} and ResourceProvider =~ 'MICROSOFT.LOGIC' and Category == 'WorkflowRuntime' and OperationName endswith 'workflowRunCompleted'
| summarize Runs = count(), Failed = countif(status_s == 'Failed') by Workflow = coalesce(resource_workflowName_s, Resource)
| extend ['Failure %'] = round(100.0 * Failed / Runs, 1), ['Next step'] = iff(Failed > 0, 'Open the run history of this Logic App and fix the failing action', 'Healthy')
| order by Failed desc""", "table",
      "No Logic App run records. Logic Apps do not send run history to a workspace unless a diagnostic setting sends "
      "WorkflowRuntime here; add one to each playbook to see failures.", "Add Logic App diagnostics, then fix failing playbooks.",
      extra=grid([bar("Runs", TEAL), bar("Failed", RED)]),
      control="union isfuzzy=true (AzureDiagnostics | where ResourceProvider =~ 'MICROSOFT.LOGIC' | take 1), (datatable(x:int)[]) | count",
      expect_empty="no Logic App sends WorkflowRuntime diagnostics to the lab workspace"),
    A(OPS, "connectors", "o-logic-apps", "Logic Apps in the picked subscriptions", """where type =~ 'microsoft.logic/workflows'
| extend State = tostring(properties.state), Sentinel = tostring(properties.definition.triggers) has 'Microsoft_Sentinel' or tostring(properties.definition.triggers) has 'azuresentinel'
| project Workflow = name, resourceGroup, State, ['Sentinel trigger'] = Sentinel, location
| extend ['Next step'] = case(State != 'Enabled', 'Disabled: delete it or turn it on', not(['Sentinel trigger']), 'Not started by Sentinel: confirm what runs it', 'Send its run history to the workspace')""",
      "table", "No Logic App in the picked subscriptions.", "Send each Sentinel playbook's run history to the workspace."),
])
OPERATIONS = doc([header(OPS, "Is data arriving, on time and without errors, and is automation running? Every row says what to do next."),
                  links(OPS), hub.PARAMS, tabs(OPS_TABS), OPS_INGEST, OPS_CONNECTORS, retab(hub.HEALTH), retab(hub.SOURCES),
                  retab(hub.CASE), retab(hub.WORKSPACES)])

# ========================================================================================= DETECTION & RESPONSE
DET = "detection"
DET_TABS = [("rules", "Rules & MITRE"), ("firing", "Firing, silent, noisy"), ("mttx", "MTTD & MTTR"), ("automation", "Automation & ASIM"),
            ("abstract", "Abstract side"), ("activity", "Security activity"), ("detections", "Abstract detections")]
RULE_COLS = [("$.name", "RuleId"), ("$.properties.displayName", "Rule"), ("$.kind", "Kind"), ("$.properties.enabled", "Enabled"),
             ("$.properties.severity", "Severity"), ("$.properties.tactics", "Tactics"), ("$.properties.techniques", "Techniques"),
             ("$.properties.queryFrequency", "Every"), ("$.properties.queryPeriod", "Looks back"), ("$.properties.alertRuleTemplateName", "Template"),
             ("$.properties.lastModifiedUtc", "Modified")]
ALERTS_BY_RULE = """SecurityAlert
| where TimeGenerated {TimeRange}
| summarize arg_max(TimeGenerated, *) by SystemAlertId
| extend RuleId = tostring(split(AlertType, '_')[-1])
| join kind=leftouter (SecurityIncident | where TimeGenerated {TimeRange} | summarize arg_max(TimeGenerated, *) by IncidentNumber
    | mv-expand AlertId = AlertIds to typeof(string) | project AlertId, Classification, Status) on $left.SystemAlertId == $right.AlertId
| summarize Alerts = dcount(SystemAlertId), Closed = countif(Status == 'Closed'), ['False or benign'] = countif(Classification in ('FalsePositive', 'BenignPositive')),
            LastAlert = max(TimeGenerated) by RuleId
| extend ['FP %'] = iff(Closed > 0, round(100.0 * ['False or benign'] / Closed, 0), real(null))"""
DET_RULES = group("tab-rules", "rules", [
    hub.guide("**Rules & MITRE.** Every analytics rule and hunting query in the workspace, read from Microsoft Sentinel (Azure Resource "
              "Manager), with its MITRE ATT&CK tactics and techniques. A rule with no tactic does not count toward coverage.", "g-rules", "rules"),
    M(DET, "rules", "d-rules", "Analytics rules (Microsoft Sentinel)", "/providers/Microsoft.SecurityInsights/alertRules", "2024-03-01", RULE_COLS,
      "No analytics rule in this workspace: nothing turns data into alerts. Enable rule templates for the sources you collect.",
      "Map every enabled rule to a MITRE tactic; turn on templates for sources with no rule.", extra=grid([hidden("RuleId")])),
    T(DET, "rules", "d-mitre", "Alerts by MITRE tactic (Measured)", """SecurityAlert
| where TimeGenerated {TimeRange}
| summarize arg_max(TimeGenerated, *) by SystemAlertId
| mv-expand Tactic = split(Tactics, ', ') to typeof(string)
| extend Tactic = iff(isempty(Tactic), '(no tactic)', Tactic)
| summarize Alerts = count(), Rules = dcount(AlertName) by Tactic
| extend ['Next step'] = iff(Tactic == '(no tactic)', 'Add MITRE tactics to these rules so coverage can be measured', 'Covered by alerts in this range')
| order by Alerts desc""", "table", "No alerts in this time range, so no tactic was observed.", "Tag every rule with its tactic.",
      width=50, extra=grid([bar("Alerts", PINK)]), control="SecurityAlert | take 1 | count"),
    M(DET, "rules", "d-hunting", "Hunting queries and saved searches", "/savedSearches", "2020-08-01",
      [("$.properties.displayName", "Query"), ("$.properties.category", "Category"), ("$.properties.tags", "Tags"),
       ("$.properties.functionAlias", "Function")],
      "No saved search or hunting query in this workspace.", "Turn hunting queries that find things into scheduled rules.", width=50),
])
DET_FIRING = group("tab-firing", "firing", [
    hub.guide("**Firing, silent, noisy.** Each enabled rule joined with the alerts it raised in the time range and how its incidents "
              "were closed. *Silent* is enabled with no alert: check that its tables still receive data. *Noisy* is many alerts with "
              "most closed as false or benign positive: tune it.", "g-firing", "firing"),
    M(DET, "firing", "d-rules-data", "", "/providers/Microsoft.SecurityInsights/alertRules", "2024-03-01", RULE_COLS[:5],
      "No analytics rule.", "(data step for d-firing)", visible=NEVER),
])
# The alerts data step is shown nowhere; it is defined separately so it can carry conditionalVisibility.
_alerts_step = kql("d-alerts-data", "", ALERTS_BY_RULE, "table", "No alerts in this time range.", visible=NEVER)
entry(DET, "firing", _alerts_step, "la", "(data step for d-firing)", control="SecurityAlert | take 1 | count")
DET_FIRING["content"]["items"] += [
    _alerts_step,
    MERGE(DET, "firing", "d-firing", "Every rule with its alerts and closures (Measured)", "d-rules-data", "d-alerts-data", "RuleId", "RuleId",
          [("L", "Rule", "Rule"), ("L", "Kind", "Kind"), ("L", "Enabled", "Enabled"), ("L", "Severity", "Severity"), ("R", "Alerts", "Alerts"),
           ("R", "Closed", "Closed"), ("R", "False or benign", "False or benign"), ("R", "FP %", "FP %"), ("R", "LastAlert", "Last alert")],
          "No analytics rule.", "Enabled rules with no alert: check their tables. Rules with FP % above 50: tune or retire.",
          extra=grid([bar("Alerts", PINK), bar("FP %", RED, 100)], sort="Alerts")),
    T(DET, "firing", "d-noisy", "Tuning candidates: most alerts closed as false or benign (Measured)", ALERTS_BY_RULE + """
| join kind=leftouter (SecurityAlert | where TimeGenerated {TimeRange} | summarize Name = take_any(AlertName) by RuleId = tostring(split(AlertType, '_')[-1])) on RuleId
| where Closed >= 3
| extend ['Next step'] = case(['FP %'] >= 80, 'Retire or rewrite: almost every closure is false or benign',
                              ['FP %'] >= 50, 'Tune: add exclusions for the entities behind the false positives',
                              Alerts > 100 and ['FP %'] < 50, 'High volume: group alerts into fewer incidents', 'Keep')
| project Rule = Name, Alerts, Closed, ['False or benign'], ['FP %'], ['Next step']
| order by ['FP %'] desc, Alerts desc""", "table",
      "No rule has three or more closed incidents in this range, so no tuning candidate can be measured yet. Widen the time range.",
      "Tune or retire rules above 50% false or benign.", extra=grid([bar("FP %", RED, 100), text_col("Next step", "35%")]),
      control="SecurityIncident | where Status == 'Closed' | take 1 | count"),
    T(DET, "firing", "d-alerts-trend", "Alerts per day by severity (Measured)", """SecurityAlert
| where TimeGenerated {TimeRange}
| summarize arg_max(TimeGenerated, *) by SystemAlertId
| summarize Alerts = count() by bin(TimeGenerated, 1d), AlertSeverity""", "barchart", "No alerts in this time range.",
      "A rising High line needs staffing or tuning.", extra=series(("High", RED), ("Medium", ORANGE), ("Low", BLUE), ("Informational", GRAY)),
      control="SecurityAlert | take 1 | count"),
]
INCIDENTS = """let inc = SecurityIncident
| where TimeGenerated {TimeRange}
| summarize arg_max(TimeGenerated, *) by IncidentNumber
| mv-expand AlertId = AlertIds to typeof(string)
| join kind=leftouter (SecurityAlert | where TimeGenerated > {TimeRange:start} - 30d | summarize FirstAlertActivity = min(StartTime) by SystemAlertId) on $left.AlertId == $right.SystemAlertId
| summarize arg_max(TimeGenerated, *), FirstActivity = min(coalesce(FirstActivityTime, FirstAlertActivity)) by IncidentNumber
| extend MttdMin = (CreatedTime - FirstActivity) / 1m, MttrHours = iff(Status == 'Closed', (ClosedTime - CreatedTime) / 1h, real(null)),
         Provider = ProviderName;"""
DET_MTTX = group("tab-mttx", "mttx", [
    hub.guide("**MTTD and MTTR**, Measured from this workspace. MTTD is first activity (the incident's FirstActivityTime, or the "
              "earliest StartTime of its alerts) to incident created. MTTR is incident created to closed. The Abstract side, from "
              "the Abstract API connector, is on the *Abstract side* tab.", "g-mttx", "mttx"),
    T(DET, "mttx", "d-mttx-kpi", "", INCIDENTS + """
union (inc | summarize Value = todouble(count()) | extend Order = 1, Metric = 'Incidents', Detail = 'in the range'),
      (inc | summarize Value = round(percentile(MttdMin, 50), 1) | extend Order = 2, Metric = 'MTTD median', Detail = 'minutes, activity to incident'),
      (inc | summarize Value = round(percentile(MttdMin, 90), 1) | extend Order = 3, Metric = 'MTTD p90', Detail = 'minutes'),
      (inc | where isnotnull(MttrHours) | summarize Value = round(percentile(MttrHours, 50), 2) | extend Order = 4, Metric = 'MTTR median', Detail = 'hours, created to closed'),
      (inc | where isnotnull(MttrHours) | summarize Value = round(percentile(MttrHours, 90), 2) | extend Order = 5, Metric = 'MTTR p90', Detail = 'hours'),
      (inc | summarize Value = round(100.0 * countif(Status != 'Closed') / count(), 1) | extend Order = 6, Metric = 'Still open', Detail = '% of incidents')
| order by Order asc
| project Metric, Value, Detail""", "tiles", "No incidents in this time range.", "Bring MTTR down by closing or automating the open backlog.",
      size=3, extra=tiles(palette=TEAL), control="SecurityIncident | take 1 | count"),
    T(DET, "mttx", "d-mttx-trend", "MTTD and MTTR per week (Measured)", INCIDENTS + """
inc
| summarize ['MTTD median (min)'] = percentile(MttdMin, 50), ['MTTR median (h)'] = percentile(MttrHours, 50) by bin(CreatedTime, 7d)""",
      "linechart", "No incidents in this time range.", "Watch the trend after each tuning change.", width=50,
      control="SecurityIncident | take 1 | count"),
    T(DET, "mttx", "d-mttx-sev", "By severity and provider (Measured)", INCIDENTS + """
inc
| summarize Incidents = count(), ['MTTD median (min)'] = round(percentile(MttdMin, 50), 1), Closed = countif(Status == 'Closed'),
            ['MTTR median (h)'] = round(percentile(MttrHours, 50), 2) by Severity, Provider
| extend ['Next step'] = case(Severity == 'High' and ['MTTR median (h)'] > 24, 'High incidents take over a day to close: automate triage for them',
                              Closed == 0, 'None closed: work or auto-close the backlog', 'Within range')
| order by Incidents desc""", "table", "No incidents in this time range.", "Automate triage where High MTTR exceeds a day.", width=50,
      control="SecurityIncident | take 1 | count"),
    T(DET, "mttx", "d-dup-incidents", "Alerts in more than one incident (Measured)", """SecurityIncident
| where TimeGenerated {TimeRange}
| summarize arg_max(TimeGenerated, *) by IncidentNumber
| mv-expand AlertId = AlertIds to typeof(string)
| where isnotempty(AlertId)
| summarize Incidents = dcount(IncidentNumber), Providers = make_set(ProviderName) by AlertId
| summarize ['Alerts'] = count(), ['In two or more incidents'] = countif(Incidents > 1), ['Providers seen'] = make_set(Providers)
| extend ['Next step'] = iff(['In two or more incidents'] > 0, 'The same alert is worked twice: merge those incidents and check the incident creation rules', 'No alert is in two incidents')""",
      "table", "No incident carries alert ids in this range.", "Merge incidents that share alerts.", width=50,
      control="SecurityIncident | take 1 | count"),
])
DET_AUTOMATION = group("tab-automation", "automation", [
    hub.guide("**Automation & ASIM.** Which incidents an automation rule touched (`SentinelHealth`), the automation rules themselves, "
              "and which ASIM parsers the workspace has. A rule written against an ASIM parser (`_Im_*`, `_ASim_*`) keeps working when "
              "a source changes connector; a rule written against one vendor table does not.", "g-auto", "automation"),
    T(DET, "automation", "d-auto-coverage", "Incidents an automation rule acted on (Measured)", f"""let touched = {SENTINEL_HEALTH}
| where TimeGenerated {{TimeRange}} and SentinelResourceType == 'Automation rule'
| extend IncidentNumber = toint(parse_json(tostring(ExtendedProperties)).IncidentNumber)
| summarize Rules = make_set(SentinelResourceName, 5) by IncidentNumber;
SecurityIncident
| where TimeGenerated {{TimeRange}}
| summarize arg_max(TimeGenerated, *) by IncidentNumber
| join kind=leftouter touched on IncidentNumber
| summarize Incidents = count(), Automated = countif(isnotnull(IncidentNumber1)) by Severity
| extend ['Automated %'] = round(100.0 * Automated / Incidents, 1)
| extend ['Next step'] = iff(['Automated %'] < 50, 'Most incidents get no automation: add an automation rule for this severity', 'Covered')""",
      "table", "No incidents in this time range.", "Add automation rules where coverage is under 50%.", width=50,
      extra=grid([bar("Automated %", TEAL, 100)]), control="SecurityIncident | take 1 | count"),
    M(DET, "automation", "d-auto-rules", "Automation rules", "/providers/Microsoft.SecurityInsights/automationRules", "2024-03-01",
      [("$.properties.displayName", "Rule"), ("$.properties.order", "Order"), ("$.properties.triggeringLogic.isEnabled", "Enabled"),
       ("$.properties.triggeringLogic.triggersOn", "On"), ("$.properties.triggeringLogic.triggersWhen", "When"),
       ("$.properties.actions[*].actionType", "Actions")],
      "No automation rule: every incident is handled by hand.", "Add automation rules for triage and closure.", width=50),
    M(DET, "automation", "d-asim-functions", "ASIM and other parsers saved in this workspace", "/savedSearches", "2020-08-01",
      [("$.properties.functionAlias", "Function"), ("$.properties.category", "Category"), ("$.properties.displayName", "Name")],
      "No workspace function. Microsoft's built-in ASIM parsers (_Im_*, _ASim_*) are still available; workspace parsers are not.",
      "Write new rules against ASIM parsers so they survive a connector change.", table_path="$.value[?(@.properties.functionAlias)]"),
    T(DET, "automation", "d-asim-tables", "ASIM tables that hold data (Measured)", """Usage
| where TimeGenerated {TimeRange} and DataType startswith 'ASim'
| summarize GB = round(sum(Quantity) / 1000.0, 3), Last = max(EndTime) by Table = DataType
| extend ['Next step'] = 'ASIM rules and hunting queries over this schema read it without a vendor parser'
| order by GB desc""", "table", "No ASIM table holds data: every rule reads a vendor table, or uses parsers over vendor tables.",
      "Route normalized data to ASIM tables to let one rule cover many vendors.", control="Usage | take 1 | count"),
])
NO_CONNECTOR = "empty until the Abstract API connector is connected; the control shows whether its table exists"
ABS_INSIGHTS = ABS("AbstractInsights_CL") + " | where isnotempty(InsightId_s) | summarize arg_max(TimeGenerated, *) by InsightId_s"
DET_ABSTRACT = group("tab-abstract", "abstract", [
    hub.guide("**Abstract side.** From the Abstract API connector (`AbstractInsights_CL`, `AbstractRules_CL`, `AbstractMttx_CL`): the "
              "rules Abstract runs, the insights they raised and Abstract's own mean times. Empty until the connector is connected.",
              "g-abs", "abstract"),
    T(DET, "abstract", "d-abs-mttx", "Abstract mean times, latest poll (Measured by Abstract, 30-day window)", ABS("AbstractMttx_CL") + """
| top 1 by TimeGenerated desc
| project Polled = TimeGenerated, ['MTTD (min)'] = round(MttdSeconds_d / 60, 2), ['MTTA (h)'] = round(MttaSeconds_d / 3600, 2),
          ['MTTI (min)'] = round(MttiSeconds_d / 60, 2), ['MTTR (h)'] = round(MttrSeconds_d / 3600, 2), ['Insights measured'] = MttdCount_d,
          ['Resolved measured'] = MttrCount_d, Investigations = Investigations_d""", "table",
      "No row from the Abstract API connector. Connect it on the Data connectors page (Abstract Security (API connector)).",
      "Compare with Sentinel's MTTD and MTTR on the MTTD & MTTR tab.", control=TABLE_EXISTS(["AbstractMttx_CL"]), expect_empty=NO_CONNECTOR),
    T(DET, "abstract", "d-abs-rules", "Abstract rules and their insights (Measured)", f"""let hits = {ABS_INSIGHTS}
| where CreatedByEntityType_s == 'rule' | summarize Insights = count(), Open = countif(Status_s != 'closed') by RuleId_s = CreatedByEntityId_s;
{ABS("AbstractRules_CL")}
| where isnotempty(RuleId_s)
| summarize arg_max(TimeGenerated, *) by RuleId_s
| join kind=leftouter hits on RuleId_s
| extend Insights = coalesce(Insights, 0), Tactics = array_length(MitreTechniques)
| summarize Rules = count(), Enabled = countif(Enabled_b), ['With MITRE'] = countif(Tactics > 0), Firing = countif(Insights > 0),
            ['Insights raised'] = sum(Insights) by Severity = Severity_s
| extend ['Next step'] = 'Rules that fire in Abstract need no copy in Sentinel: send their insights instead of the raw events'
| order by Rules desc""", "table", "No row from the Abstract API connector.", "Count which detections already run in Abstract.",
      control=TABLE_EXISTS(["AbstractRules_CL"]), expect_empty=NO_CONNECTOR),
    T(DET, "abstract", "d-abs-insights", "Abstract insights by status and severity (Measured)", f"""{ABS_INSIGHTS}
| summarize Insights = count(), Closed = countif(Status_s == 'closed'),
            ['Median hours to close'] = round(percentile((ClosedAt_t - AbstractCreatedAt_t) / 1h, 50), 2)
            by Severity_s, Source = CreatedByEntityType_s
| order by Insights desc""", "table", "No row from the Abstract API connector.", "Close or automate the open insights.",
      control=TABLE_EXISTS(["AbstractInsights_CL"]), expect_empty=NO_CONNECTOR),
])
DETECTION = doc([header(DET, "Which detections exist, which fire, which are noise, and how fast incidents are found and closed. "
                             "Every row says what to do next."),
                 links(DET), hub.PARAMS, tabs(DET_TABS), DET_RULES, DET_FIRING, DET_MTTX, DET_AUTOMATION, DET_ABSTRACT,
                 retab(hub.ACTIVITY), retab(hub.DETECTIONS)])

# ================================================================================================== COST & VALUE
COST = "cost"
COST_TABS = [("volume", "Billable volume"), ("plans", "Plans & retention"), ("dup", "Duplicate data"), ("automation-cost", "Automation cost"),
             ("tier", "Commitment tier"), ("routing", "Routing options"), ("scenarios", "Scenarios"), ("compare", "Abstract and Sentinel")]
PRICE_ROWS = ", ".join(f"'{t}', {v['ingest_per_gb']}, {v['retention_per_gb_month']}" for t, v in PRICES["tiers"].items())
PRICES_LET = f"let price = datatable(Tier:string, IngestUsdPerGb:real, RetentionUsdPerGbMonth:real)[{PRICE_ROWS}];"
TIER_ROWS = ", ".join(f"{t['gb_per_day']}, {t['usd_per_day']}" for t in TIERS["tiers"])
COST_VOLUME = group("tab-volume", "volume", [
    hub.guide(f"**Billable volume.** Measured from `Usage` (GB = 10^9 bytes). Dollar figures are Modelled at the price above "
              f"({PRICE_SOURCE}). Free tables (`IsBillable` false) are shown and cost nothing.", "g-vol", "volume"),
    T(COST, "volume", "c-vol-kpi", "", f"""{DAYS}
let u = Usage | where TimeGenerated {{TimeRange}};
union (u | summarize Value = round(sumif(Quantity, IsBillable) / 1000.0 / days, 2) | extend Order = 1, Metric = 'Billable GB a day', Detail = 'Measured'),
      (u | summarize Value = round(sumif(Quantity, not(IsBillable)) / 1000.0 / days, 2) | extend Order = 2, Metric = 'Free GB a day', Detail = 'Measured, not billed'),
      (u | summarize Value = round(sumif(Quantity, IsBillable) / 1000.0 / days * todouble('{{PricePerGB}}') * 30.4, 0) | extend Order = 3, Metric = 'USD a month', Detail = 'Modelled at the price above'),
      (u | where IsBillable | summarize Value = todouble(dcount(DataType)) | extend Order = 4, Metric = 'Billable tables', Detail = 'Measured')
| order by Order asc | project Metric, Value, Detail""", "tiles", "Usage has no rows in this range.", "Start with the largest table below.",
      size=3, extra=tiles(palette=AMBER), control="Usage | take 1 | count"),
    T(COST, "volume", "c-vol-tables", "Billable GB per table and source family", f"""{DAYS}
Usage
| where TimeGenerated {{TimeRange}}
| summarize Billable = sumif(Quantity, IsBillable) / 1000.0, Free = sumif(Quantity, not(IsBillable)) / 1000.0 by Table = DataType
| extend Family = {FAMILY_CASE}
| extend ['Billable GB a day'] = round(Billable / days, 3), ['Free GB a day'] = round(Free / days, 3),
         ['USD a month (Modelled)'] = round(Billable / days * todouble('{{PricePerGB}}') * 30.4, 0)
| extend ['Next step'] = case(Billable == 0, 'Free: keep',
                              ['Billable GB a day'] > 10 and Family in ('Network, CEF and Syslog', 'Windows and endpoint'), 'Large and verbose: reduce or route to a lower tier (see Routing options)',
                              ['Billable GB a day'] > 10, 'Large: check which rules read it before moving it',
                              'Small: no action')
| project Table, Family, ['Billable GB a day'], ['Free GB a day'], ['USD a month (Modelled)'], ['Next step']
| order by ['Billable GB a day'] desc""", "table", "Usage has no rows in this range.", "Reduce or re-tier the largest verbose tables.",
      extra=grid([bar("Billable GB a day", AMBER), bar("USD a month (Modelled)", AMBER), text_col("Next step", "30%")]),
      control="Usage | take 1 | count"),
    T(COST, "volume", "c-vol-trend", "Billable GB per day by family", f"""Usage
| where TimeGenerated {{TimeRange}} and IsBillable
| extend Table = DataType
| extend Family = {FAMILY_CASE}
| summarize GB = round(sum(Quantity) / 1000.0, 3) by bin(StartTime, 1d), Family""", "barchart", "No billable data in this range.",
      "Watch for families that grow without a new source.", control="Usage | take 1 | count"),
])
COST_PLANS = group("tab-plans", "plans", [
    hub.guide("**Plans & retention**, read from the workspace's table settings (Azure Resource Manager). Analytics keeps alerts and "
              "full query; Basic supports simple log alerts and charges per query; Auxiliary / Lake supports no alerts and slower "
              "queries (Microsoft Learn, *Azure Monitor Logs: table feature comparison*, 2026-09-02). The data lake tier mirrors "
              "Analytics data with the same retention (Microsoft Learn, *Microsoft Sentinel data lake overview*).", "g-plans", "plans"),
    M(COST, "plans", "c-plans", "Every table: plan, retention and total retention", "/tables", "2022-10-01",
      [("$.name", "Table"), ("$.properties.plan", "Plan"), ("$.properties.retentionInDays", "Analytics retention (days)"),
       ("$.properties.totalRetentionInDays", "Total retention (days)"), ("$.properties.archiveRetentionInDays", "Long-term (days)"),
       ("$.properties.schema.tableType", "Type"), ("$.properties.schema.tableSubType", "Sub type")],
      "No tables readable. You need Log Analytics Reader on the workspace.", "Move verbose tables no rule reads to Basic or Auxiliary.",
      extra=grid(filter_=True)),
    A(COST, "plans", "c-workspace", "Workspace pricing, cap and data lake marker", """where type =~ 'microsoft.operationalinsights/workspaces'
| project Workspace = name, resourceGroup, Sku = tostring(properties.sku.name), ['Commitment GB a day'] = toint(properties.sku.capacityReservationLevel),
          ['Daily cap GB'] = todouble(properties.workspaceCapping.dailyQuotaGb), ['Retention (days)'] = toint(properties.retentionInDays),
          ['Simplified Sentinel billing'] = tobool(properties.features.unifiedSentinelBillingOnly)
| extend ['Next step'] = case(['Daily cap GB'] > 0, 'A daily cap drops data after it is reached: confirm it is intended',
                              Sku =~ 'CapacityReservation', 'On a commitment tier: compare it with the volume on the Commitment tier tab',
                              'Pay-as-you-go: compare with the Commitment tier tab')""", "table", "No workspace in the picked subscriptions.",
      "Check the cap and the tier against measured volume."),
    T(COST, "plans", "c-plan-split", "Billable GB by plan (Measured)", f"""{DAYS}
Usage
| where TimeGenerated {{TimeRange}} and IsBillable
| extend Plan = case(DataType endswith '_SPLT', 'Data lake split', Solution has 'Auxiliary' or DataType == 'AbstractLake_CL', 'Auxiliary', 'Analytics or Basic')
| summarize ['GB a day'] = round(sum(Quantity) / 1000.0 / days, 3) by Plan""", "piechart", "No billable data.", "Read with the table list above.",
      width=40, control="Usage | take 1 | count"),
])
# Exact duplicates within one table: the same row content (every column but ingestion bookkeeping) more than once in a
# one-hour window. Ingestion-time columns differ between copies, so they are left out of the hash.
DUP_SKIP = "('Usage', 'Heartbeat', 'Operation', 'SentinelHealth', 'AzureMetrics', 'SecurityIncident', 'SecurityAlert', 'SentinelAudit')"
# The last hour that holds data (not the last hour of the clock), so a workspace whose feeds paused is still measured.
DUP_LAST = f"let lastData = toscalar(union withsource = _T * | where TimeGenerated > ago(1d) and _T !in {DUP_SKIP} | summarize max(TimeGenerated));"
DUP_WITHIN = DUP_LAST + """
union withsource = _Tbl *
| where TimeGenerated between ((lastData - 1h) .. lastData)
| extend Table = _Tbl
| where Table !in """ + DUP_SKIP + """
| extend Row = bag_remove_keys(pack_all(true), dynamic(['TenantId', 'SourceSystem', '_ResourceId', 'MG', 'ManagementGroupName', 'TimeCollected', 'Type', '_ItemId', '_BilledSize', '_IsBillable', '_Tbl', 'Table']))
| summarize Copies = count(), Bytes = sum(estimate_data_size(Row)) by Table, H = hash_sha256(tostring(Row))
| summarize Rows = sum(Copies), ['Extra copies'] = sumif(Copies - 1, Copies > 1), ['Extra bytes'] = sumif(Bytes * (Copies - 1) / Copies, Copies > 1) by Table"""
DUP_PAIRS = f"""let window = 1d;
let se = union isfuzzy=true (SecurityEvent | where TimeGenerated > ago(window) | project Host = tolower(tostring(split(Computer, '.')[0])), Id = tostring(EventID), T = bin(TimeGenerated, 1s)), (datatable(Host:string, Id:string, T:datetime)[]);
let we = union isfuzzy=true (WindowsEvent | where TimeGenerated > ago(window) | project Host = tolower(tostring(split(Computer, '.')[0])), Id = tostring(EventID), T = bin(TimeGenerated, 1s)), (datatable(Host:string, Id:string, T:datetime)[]);
let asimauth = union isfuzzy=true (ASimAuthenticationEventLogs | where TimeGenerated > ago(window) | project Host = tolower(tostring(split(DvcHostname, '.')[0])), Id = tostring(EventOriginalType), T = bin(TimeGenerated, 1s)), (datatable(Host:string, Id:string, T:datetime)[]);
let csl = union isfuzzy=true (CommonSecurityLog | where TimeGenerated > ago(window) | project K = strcat(DeviceVendor, '|', DeviceProduct, '|', Activity, '|', SourceIP, '|', DestinationIP), T = bin(TimeGenerated, 1s)), (datatable(K:string, T:datetime)[]);
let sys_cef = union isfuzzy=true (Syslog | where TimeGenerated > ago(window) and SyslogMessage has 'CEF:' | project T = bin(TimeGenerated, 1s), Host = tolower(Computer)), (datatable(T:datetime, Host:string)[]);
let dev = union isfuzzy=true (DeviceProcessEvents | where TimeGenerated > ago(window) | distinct Host = tolower(tostring(split(DeviceName, '.')[0]))), (datatable(Host:string)[]);
let off = union isfuzzy=true (OfficeActivity | where TimeGenerated > ago(window) | project Op = Operation, T = bin(TimeGenerated, 1m), U = tolower(UserId)), (datatable(Op:string, T:datetime, U:string)[]);
let cae = union isfuzzy=true (CloudAppEvents | where TimeGenerated > ago(window) | project Op = ActionType, T = bin(TimeGenerated, 1m), U = tolower(tostring(RawEventData.UserId))), (datatable(Op:string, T:datetime, U:string)[]);
union
 (se | join kind=inner we on Host, Id, T | summarize Matched = count() | extend Pair = 'SecurityEvent and WindowsEvent', A = 'SecurityEvent', B = 'WindowsEvent', Key = 'computer, event id, second'),
 (se | join kind=inner asimauth on Host, Id, T | summarize Matched = count() | extend Pair = 'SecurityEvent and ASimAuthenticationEventLogs', A = 'SecurityEvent', B = 'ASimAuthenticationEventLogs', Key = 'computer, event id, second'),
 (csl | summarize Copies = count() by K, T | summarize Matched = sumif(Copies - 1, Copies > 1) | extend Pair = 'CommonSecurityLog twice', A = 'CommonSecurityLog', B = 'CommonSecurityLog', Key = 'vendor, product, activity, addresses, second'),
 (sys_cef | summarize Matched = count() | extend Pair = 'CEF in Syslog as well as CommonSecurityLog', A = 'Syslog', B = 'CommonSecurityLog', Key = 'CEF lines stored in Syslog'),
 (se | distinct Host | join kind=inner dev on Host | summarize Matched = count() | extend Pair = 'Hosts in SecurityEvent and Defender DeviceProcessEvents', A = 'SecurityEvent', B = 'DeviceProcessEvents', Key = 'host name (hosts, not rows)'),
 (off | join kind=inner cae on Op, T, U | summarize Matched = count() | extend Pair = 'OfficeActivity and CloudAppEvents', A = 'OfficeActivity', B = 'CloudAppEvents', Key = 'operation, user, minute')"""
COST_DUP = group("tab-dup", "dup", [
    hub.guide("**Duplicate data**, Measured. *Exact copies* hashes every row of the last hour per table and counts rows that arrived more "
              "than once. *Overlapping pairs* matches the same activity in two tables (computer, event id and second; or operation, "
              "user and minute). A pair with 0 matches is real only when both tables hold data: the *Tables present* column says so. "
              "Free per Microsoft Learn (*Plan costs and understand pricing and billing*, ms.date 2026-04-01): AzureActivity, "
              "SentinelHealth, OfficeActivity (SharePoint, Exchange, Teams), SecurityIncident and SecurityAlert from the Defender products. "
              "A copy of a free table costs nothing; a copy of a billed table costs its GB.", "g-dup", "dup"),
    T(COST, "dup", "c-dup-within", "Exact copies inside one table, in the last hour that holds data (Measured)", f"""{DUP_WITHIN}
| extend ['Copy %'] = round(100.0 * ['Extra copies'] / Rows, 2), ['Extra MB an hour'] = round(['Extra bytes'] / 1e6, 3)
| extend ['USD a month if it holds (Modelled)'] = round(['Extra bytes'] / 1e9 * 24 * 30.4 * todouble('{{PricePerGB}}'), 2)
| extend ['Next step'] = iff(['Extra copies'] > 0, 'The same row arrives more than once: find the second collector or the retrying sender and remove it', 'No copies')
| order by ['Extra copies'] desc""", "table", "No rows in the last day.", "Remove the second path for any table with copies.",
      extra=grid([bar("Copy %", RED, 100), bar("USD a month if it holds (Modelled)", AMBER), text_col("Next step", "30%")]),
      control=DUP_LAST + " union withsource = _Tbl * | where TimeGenerated between ((lastData - 1h) .. lastData) and _Tbl !in " + DUP_SKIP + " | count"),
    T(COST, "dup", "c-dup-pairs", "Overlapping pairs, last day (Measured)", f"""{DUP_PAIRS}
| join kind=leftouter (Usage | where TimeGenerated > ago(1d) | summarize GB = sum(Quantity) / 1000.0, Billable = max(toint(IsBillable)) by DataType) on $left.B == $right.DataType
| join kind=leftouter (union withsource = Tab * | where TimeGenerated > ago(1d) | summarize by Tab) on $left.A == $right.Tab
| join kind=leftouter (union withsource = Tab2 * | where TimeGenerated > ago(1d) | summarize by Tab2) on $left.B == $right.Tab2
| extend ['Tables present'] = case(isnotempty(Tab) and isnotempty(Tab2), 'both', isnotempty(Tab), strcat('only ', A), isnotempty(Tab2), strcat('only ', B), 'neither')
| extend ['GB a day of the second table'] = round(GB, 3), ['Second table billed'] = Billable == 1
| extend ['Next step'] = case(['Tables present'] != 'both', 'Cannot overlap here: one table is empty',
                              Matched == 0, 'Both hold data and nothing matches: no duplicate',
                              ['Second table billed'], 'Same activity stored twice and billed: keep one path (see Routing options)',
                              'Overlap is in a free table: no cost, but analysts see it twice')
| project Pair, Matched, Key, ['Tables present'], ['GB a day of the second table'], ['Second table billed'], ['Next step']""", "table",
      "The pair query returned nothing.", "Keep one path for every billed pair with matches.",
      extra=grid([bar("Matched", RED), text_col("Next step", "30%")]), control="Usage | take 1 | count"),
    T(COST, "dup", "c-dup-azure", "AzureDiagnostics categories next to resource-specific tables (Measured)", """let rs = Usage | where TimeGenerated {TimeRange} and (DataType startswith 'AZ' or DataType startswith 'AzureFirewall' or DataType in ('AZKVAuditLogs', 'AGWAccessLogs', 'AGWFirewallLogs', 'StorageBlobLogs'))
| summarize ResourceSpecificGB = sum(Quantity) / 1000.0 by DataType;
union isfuzzy=true AzureDiagnostics, (datatable(TimeGenerated:datetime, ResourceProvider:string, Category:string, _BilledSize:real)[])
| where TimeGenerated {TimeRange}
| summarize DiagnosticsGB = round(sum(_BilledSize) / 1e9, 3) by ResourceProvider, Category
| extend ['Resource-specific tables with data'] = toscalar(rs | summarize make_set(DataType))
| extend ['Next step'] = 'Move this category to its resource-specific table in the diagnostic setting, then stop sending it to AzureDiagnostics'""",
      "table", "No AzureDiagnostics rows in this range: no resource sends the legacy format here, so there is nothing to double.",
      "Use resource-specific tables, never both.",
      control="union isfuzzy=true (AzureDiagnostics | take 1), (datatable(x:int)[]) | count",
      expect_empty="no resource sends AzureDiagnostics to the lab workspace"),
    T(COST, "dup", "c-dup-alerts", "Alerts from more than one provider for the same activity (Measured)", """SecurityAlert
| where TimeGenerated {TimeRange}
| summarize arg_max(TimeGenerated, *) by SystemAlertId
| summarize Providers = dcount(ProviderName), Alerts = count(), ProviderList = make_set(ProviderName) by AlertName, CompromisedEntity, W = bin(StartTime, 10m)
| summarize ['Activity windows'] = count(), ['With alerts from 2+ providers'] = countif(Providers > 1), ['Alerts in those'] = sumif(Alerts, Providers > 1),
            Providers = make_set(ProviderList)
| extend ['Next step'] = iff(['With alerts from 2+ providers'] > 0, 'Two products alert on the same activity: let the unified portal correlate them, or turn one rule off', 'No double alerting')""",
      "table", "No alerts in this range.", "Turn off rules that repeat a Defender product's alert.", width=50, control="SecurityAlert | take 1 | count"),
    T(COST, "dup", "c-dup-portal", "Incidents by provider: is the workspace in the Defender portal? (Measured)", """SecurityIncident
| where TimeGenerated {TimeRange}
| summarize arg_max(TimeGenerated, *) by IncidentNumber
| summarize Incidents = count(), Alerts = sum(array_length(AlertIds)) by ProviderName
| extend ['Reading'] = iff(ProviderName == 'Microsoft XDR', 'Incidents are created by the Defender portal: alerts from Sentinel rules and Defender products are correlated there', 'Incidents are created in Sentinel: Defender incidents arrive through the Defender XDR connector')""",
      "table", "No incidents in this range.", "In the Defender portal, correlation already merges alerts; count what still lands twice above.",
      width=50, control="SecurityIncident | take 1 | count"),
])
COST_AUTOMATION = group("tab-automation-cost", "automation-cost", [
    hub.guide("**Automation cost.** Logic App runs are billed per action execution by Azure Logic Apps (pricing linked from Microsoft "
              "Learn, *Plan costs and understand pricing and billing*). Run counts are Measured from `SentinelHealth` and, where sent, "
              "Logic App diagnostics. Connector pollers that run as Azure Functions are billed by Azure Functions.", "g-autocost", "automation-cost"),
    T(COST, "automation-cost", "c-playbook-runs", "Playbook starts per day (Measured)", f"""{SENTINEL_HEALTH}
| where TimeGenerated {{TimeRange}} and SentinelResourceType == 'Automation rule'
| mv-expand Pb = parse_json(tostring(ExtendedProperties)).TriggeredPlaybooks
| extend Playbook = tostring(split(tostring(Pb.WorkflowId), '/')[-1])
| where isnotempty(Playbook)
| summarize Starts = count() by bin(TimeGenerated, 1d), Playbook""", "barchart", "No playbook started by an automation rule in this range.",
      "Playbooks that start on every incident are the ones to price first.", control=f"{SENTINEL_HEALTH} | count"),
    A(COST, "automation-cost", "c-functions", "Function apps and Logic Apps that may poll for Sentinel", """where type in~ ('microsoft.web/sites', 'microsoft.logic/workflows')
| extend Kind = iff(type =~ 'microsoft.web/sites', tostring(kind), 'logic app'), Plan = tostring(properties.sku)
| where Kind has 'functionapp' or Kind == 'logic app'
| project Name = name, Kind, resourceGroup, State = tostring(properties.state), Plan
| extend ['Next step'] = iff(Kind has 'functionapp', 'A function connector bills compute and storage: check whether a codeless connector replaces it', 'Price its runs in Cost Management')""",
      "table", "No function app or Logic App in the picked subscriptions.", "Replace function-app pollers with codeless connectors where one exists."),
])
COST_TIER = group("tab-tier", "tier", [
    hub.guide(f"**Commitment tier.** Measured daily billable GB priced on each simplified Sentinel tier and on pay-as-you-go. Modelled, "
              f"list prices from the {TIERS['source'].split(',')[0]}, eastus, retrieved {TIERS['retrieved_utc'][:10]}. A tier bills its "
              "daily amount whether used or not; usage above it bills at the tier's effective rate (Microsoft Learn, *Plan costs and "
              "understand pricing and billing*). Commitment tiers cover Analytics only (Microsoft Learn, *Azure Monitor Logs cost "
              "calculations*, 2026-09-02).", "g-tier", "tier"),
    T(COST, "tier", "c-tier", "Daily cost on each tier, at measured volume (Modelled)", f"""let tiers = datatable(Tier:int, UsdPerDay:real)[0, 0.0, {TIER_ROWS}];
let payg = todouble('{{PricePerGB}}');
let daily = Usage | where TimeGenerated {{TimeRange}} and IsBillable | summarize GB = sum(Quantity) / 1000.0 by Day = bin(StartTime, 1d);
let avg = toscalar(daily | summarize avg(GB));
let p90 = toscalar(daily | summarize percentile(GB, 90));
tiers
| extend Option = iff(Tier == 0, 'Pay-as-you-go', strcat(Tier, ' GB a day'))
| extend ['USD a day at average'] = round(iff(Tier == 0, avg * payg, max_of(UsdPerDay, avg * UsdPerDay / Tier)), 2),
         ['USD a day at p90'] = round(iff(Tier == 0, p90 * payg, max_of(UsdPerDay, p90 * UsdPerDay / Tier)), 2),
         ['Average GB a day'] = round(avg, 2)
| extend Best = ['USD a day at average'] == toscalar(tiers | extend c = iff(Tier == 0, avg * payg, max_of(UsdPerDay, avg * UsdPerDay / Tier)) | summarize min(round(c, 2)))
| extend ['Next step'] = iff(Best, 'Cheapest at your average volume', '')
| project Option, ['Average GB a day'], ['USD a day at average'], ['USD a day at p90'], ['Next step']
| order by ['USD a day at average'] asc""", "table", "No billable data in this range.",
      "Move to the cheapest option only when the p90 day also favours it; lowering a tier waits 31 days.",
      extra=grid([bar("USD a day at average", AMBER)]), control="Usage | take 1 | count"),
])
COST_ROUTING = group("tab-routing", "routing", [
    hub.guide("**Routing options**, per source family. GB is Measured; every cost is Modelled at list prices "
              f"({PRICE_SOURCE}): Analytics at the price above, Basic {PRICES['tiers']['basic']['ingest_per_gb']}, Auxiliary "
              f"{PRICES['tiers']['auxiliary']['ingest_per_gb']}, data lake tier {PRICES['tiers']['lake']['ingest_per_gb']} USD per GB. "
              "What each option gives up is from Microsoft Learn (*Azure Monitor Logs: table feature comparison* and *Configure a table "
              "plan*, both retrieved 2026-12-05): Basic keeps simple log alerts only; Auxiliary / Lake stops alerts for the table; both "
              "charge per query. The rules that read each table are listed on the Discovery & Assessment workbook.", "g-route", "routing"),
    T(COST, "routing", "c-routing", "Where each family's data could land, and what it costs (Modelled)", f"""{DAYS}
{PRICES_LET}
let analytics = todouble('{{PricePerGB}}');
let basic = toscalar(price | where Tier == 'basic' | project IngestUsdPerGb);
let aux = toscalar(price | where Tier == 'auxiliary' | project IngestUsdPerGb);
let lake = toscalar(price | where Tier == 'lake' | project IngestUsdPerGb);
Usage
| where TimeGenerated {{TimeRange}} and IsBillable
| extend Table = DataType
| extend Family = {FAMILY_CASE}
| summarize ['GB a day'] = round(sum(Quantity) / 1000.0 / days, 3), Tables = make_set(Table, 8) by Family
| extend ['Vendor or ASIM table, Analytics'] = round(['GB a day'] * analytics * 30.4, 0),
         ['Abstract custom table, Analytics'] = round(['GB a day'] * analytics * 30.4, 0),
         ['Basic plan'] = round(['GB a day'] * basic * 30.4, 0),
         ['Auxiliary plan'] = round(['GB a day'] * aux * 30.4, 0),
         ['Data lake tier only'] = round(['GB a day'] * lake * 30.4, 0)
| extend ['Gives up when moved off Analytics'] = case(Family == 'Defender and Microsoft 365', 'Defender correlation and advanced hunting read these in Defender; keep them where Defender writes them',
                                                      Family == 'Windows and endpoint', 'Windows Security Events rules and UEBA read SecurityEvent; Auxiliary stops their alerts',
                                                      Family == 'Azure and Entra ID', 'Entra ID rules and UEBA read sign-in logs; keep sign-ins in Analytics',
                                                      Family == 'Network, CEF and Syslog', 'Vendor solution rules read CommonSecurityLog; Basic keeps simple alerts only',
                                                      'Custom rules on these tables stop alerting on Auxiliary')
| project Family, ['GB a day'], ['Vendor or ASIM table, Analytics'], ['Abstract custom table, Analytics'], ['Basic plan'], ['Auxiliary plan'], ['Data lake tier only'], ['Gives up when moved off Analytics'], Tables
| order by ['GB a day'] desc""", "table", "No billable data in this range.",
      "Move the families whose rules you can rewrite or retire; keep Defender and identity data in Analytics.",
      extra=grid([bar("GB a day", AMBER), text_col("Gives up when moved off Analytics", "25%")]), control="Usage | take 1 | count"),
    text("**Abstract storage only.** Abstract keeps a search index and archives (source: `abstract-storage` in the assessment facts "
         "file); data kept only there is not searchable from Sentinel, so any rule, hunting query or workbook over it must move "
         "with it. Its price is Abstract's and is not in this workbook.", "c-route-abstract", "info"),
])
VOLUME_MEASURED = ABS("AbstractVolume_CL") + """
| where isnotempty(Metric_s)
| summarize arg_max(TimeGenerated, Value_d) by Metric_s, Hour_t
| summarize Total = sum(Value_d) by Metric_s"""
COST_SCENARIOS = group("tab-scenarios", "scenarios", [
    hub.guide("**Scenarios.** Volume is Measured from `Usage`; the reduction and keep rates are Modelled from the parameters above, "
              "which you set. Abstract capabilities each scenario relies on are cited in the facts file; none is priced here, because "
              "Abstract's price is not public in this repository. Detections to move first are counted on the Discovery & Assessment "
              "workbook's Portability tab.", "g-scen", "scenarios"),
    T(COST, "scenarios", "c-abs-reduction", "Reduction Abstract measured on its own pipelines (Measured by Abstract, from the API connector)",
      VOLUME_MEASURED + """
| evaluate pivot(Metric_s, sum(Total))
| extend ['Data volume GB'] = round(todouble(column_ifexists('Data Volume', real(null))) / 1e9, 2),
         ['Data reduction GB'] = round(todouble(column_ifexists('Data Reduction', real(null))) / 1e9, 2),
         Findings = round(todouble(column_ifexists('Total Findings', real(null))), 0)
| project ['Data volume GB'], ['Data reduction GB'], Findings""", "table",
      "No row from the Abstract API connector, so the reduction rate is the Modelled one you set above.",
      "Use the measured figures from your Abstract tenant in place of the placeholder rate.", control=TABLE_EXISTS(["AbstractVolume_CL"]), expect_empty=NO_CONNECTOR),
    T(COST, "scenarios", "c-scenarios", "Four scenarios at this workspace's volume (Modelled)", f"""{DAYS}
{PRICES_LET}
let analytics = todouble('{{PricePerGB}}');
let aux = toscalar(price | where Tier == 'auxiliary' | project IngestUsdPerGb);
let red = todouble('{{ReductionPct}}') / 100.0;
let keep = todouble('{{KeepPct}}') / 100.0;
let u = Usage | where TimeGenerated {{TimeRange}} and IsBillable | extend Table = DataType | extend Family = {FAMILY_CASE};
let gb = toscalar(u | summarize sum(Quantity) / 1000.0 / days);
let keepFamilies = toscalar(u | where Family in ('Defender and Microsoft 365', 'Azure and Entra ID') | summarize sum(Quantity) / 1000.0 / days);
let alerts = toscalar(SecurityAlert | where TimeGenerated {{TimeRange}} | summarize sum(_BilledSize) / 1e9 / days);
datatable(Order:int, Scenario:string, Changes:string)[
 0, 'Today', 'Measured volume at the Analytics price',
 1, '1. Reduce and shape before ingest', 'Everything still reaches Sentinel, after the reduction rate you set',
 2, '2. Abstract as first tier', 'Sentinel receives findings plus the raw share you keep for rules, hunting and compliance',
 3, '3. Keep Sentinel, re-tier', 'Defender, Microsoft 365, Azure and Entra ID stay in Analytics; everything else moves to Auxiliary',
 4, '4. Phased', 'Step 1 is scenario 1; step 2 moves detections (Portability tab) and lowers to scenario 2; step 3 optionally retires Sentinel ingestion']
| extend ['GB a day into Analytics'] = case(Order == 0, gb, Order == 1, gb * (1 - red), Order == 2, gb * keep + alerts, Order == 3, keepFamilies, Order == 4, gb * (1 - red), real(null)),
         ['GB a day into Auxiliary'] = case(Order == 3, gb - keepFamilies, 0.0)
| extend ['USD a month (Modelled)'] = round((['GB a day into Analytics'] * analytics + ['GB a day into Auxiliary'] * aux) * 30.4, 0)
| extend ['Change vs today'] = round(['USD a month (Modelled)'] - toscalar(print round(gb * analytics * 30.4, 0)), 0)
| project Scenario, ['GB a day into Analytics'] = round(['GB a day into Analytics'], 2), ['GB a day into Auxiliary'] = round(['GB a day into Auxiliary'], 2), ['USD a month (Modelled)'], ['Change vs today'], Changes
| order by Scenario asc""", "table", "No billable data in this range.",
      "Set the two rates to your own measurements, then pick a scenario and check its rules on the Portability tab.",
      extra=grid([bar("USD a month (Modelled)", AMBER), text_col("Changes", "35%")]), control="Usage | take 1 | count"),
])
COMPARE = group("tab-compare", "compare", [
    hub.guide("**Abstract and Sentinel, side by side**, in four roles. Sentinel figures are Measured from this workspace; Abstract figures "
              "are Measured from the Abstract API connector when it is connected; costs are Modelled. The Abstract installer writes the same "
              "comparison as JSON and HTML.", "g-cmp", "compare"),
    T(COST, "compare", "c-compare", "Four roles (Measured where a source exists, Modelled for cost)", f"""{DAYS}
let gb = toscalar(Usage | where TimeGenerated {{TimeRange}} and IsBillable | summarize sum(Quantity) / 1000.0 / days);
let sentinelAlerts = toscalar(SecurityAlert | where TimeGenerated {{TimeRange}} | summarize dcount(SystemAlertId));
let sentinelRules = toscalar(SecurityAlert | where TimeGenerated {{TimeRange}} and ProviderName == 'ASI Scheduled Alerts' | summarize dcount(tostring(split(AlertType, '_')[-1])));
let inc = SecurityIncident | where TimeGenerated {{TimeRange}} | summarize arg_max(TimeGenerated, *) by IncidentNumber;
let mttr = toscalar(inc | where Status == 'Closed' | summarize percentile((ClosedTime - CreatedTime) / 1h, 50));
let mttd = toscalar(inc | where isnotnull(FirstActivityTime) | summarize percentile((CreatedTime - FirstActivityTime) / 1m, 50));
let absRules = toscalar({ABS("AbstractRules_CL")} | summarize arg_max(TimeGenerated, *) by RuleId_s | summarize iff(count() > 0, countif(Enabled_b), long(null)));
let absM = {ABS("AbstractMttx_CL")} | summarize arg_max(TimeGenerated, *);
let absMttd = toscalar(absM | project MttdSeconds_d / 60);
let absMttr = toscalar(absM | project MttrSeconds_d / 3600);
let absVol = toscalar({ABS("AbstractVolume_CL")} | where Metric_s == 'Data Volume' | summarize arg_max(TimeGenerated, Value_d) by Hour_t | summarize iff(count() > 0, sum(Value_d) / 1e9, real(null)));
datatable(Order:int, Role:string, Measure:string)[
 1, 'Data pipeline', 'GB a day reaching Sentinel',
 2, 'Data pipeline', 'GB in Abstract pipelines, last day',
 3, 'SIEM storage', 'USD a month at the Analytics price',
 4, 'Detections', 'Analytics rules that raised an alert',
 5, 'Detections', 'Alerts in the range',
 6, 'Detections', 'Enabled Abstract rules',
 7, 'SOC automation', 'MTTD median, Sentinel (minutes)',
 8, 'SOC automation', 'MTTD, Abstract (minutes)',
 9, 'SOC automation', 'MTTR median, Sentinel (hours)',
 10, 'SOC automation', 'MTTR, Abstract (hours)']
| extend Value = case(Order == 1, round(gb, 2), Order == 2, round(absVol, 2), Order == 3, round(gb * todouble('{{PricePerGB}}') * 30.4, 0),
                      Order == 4, todouble(sentinelRules), Order == 5, todouble(sentinelAlerts), Order == 6, todouble(absRules),
                      Order == 7, round(mttd, 1), Order == 8, round(absMttd, 2), Order == 9, round(mttr, 2), Order == 10, round(absMttr, 2), real(null))
| extend Label = case(Order == 3, 'Modelled', isnull(Value) and Order == 7, 'No data: no Sentinel incidents with activity time', isnull(Value) and Order == 9, 'No data: no closed Sentinel incidents', isnull(Value), 'No source: connect the Abstract API connector', 'Measured')
| project Role, Measure, Value, Label
| order by Role asc""", "table", "Nothing to compare in this range.", "Connect the Abstract API connector to fill the Abstract rows.",
      extra=grid([text_col("Measure", "35%")]), control="Usage | take 1 | count"),
])
COST_WB = doc([header(COST, "What the workspace costs, what is stored twice, and what each routing choice would cost and give up. "
                            "Every number is labelled Measured or Modelled."),
               links(COST), COST_PARAMS, tabs(COST_TABS), COST_VOLUME, COST_PLANS, COST_DUP, COST_AUTOMATION, COST_TIER, COST_ROUTING,
               COST_SCENARIOS, COMPARE])

# ======================================================================================== DISCOVERY & ASSESSMENT
DISC = "assessment"
DISC_TABS = [("inventory", "Inventory"), ("scorecard", "SOC scorecard"), ("portability", "Portability"), ("coverage", "Source coverage")]
DISC_INVENTORY = group("tab-inventory", "inventory", [
    hub.guide("**Inventory.** What is in this workspace: tables and volume, analytics rules, hunting queries, automation, Content hub "
              "solutions, data connectors, Logic Apps and the licensing signals Microsoft leaves in the data. The Abstract installer "
              "runs the same reads and writes them to one file.", "g-inv", "inventory"),
    T(DISC, "inventory", "a-inv-kpi", "", f"""{DAYS}
let u = Usage | where TimeGenerated {{TimeRange}};
union (u | summarize Value = todouble(dcount(DataType)) | extend Order = 1, Metric = 'Tables with data', Detail = 'Measured'),
      (u | where IsBillable | summarize Value = round(sum(Quantity) / 1000.0 / days, 2) | extend Order = 2, Metric = 'Billable GB a day', Detail = 'Measured'),
      (u | where DataType endswith '_CL' | summarize Value = todouble(dcount(DataType)) | extend Order = 3, Metric = 'Custom tables', Detail = 'with data'),
      (u | where DataType startswith 'ASim' | summarize Value = todouble(dcount(DataType)) | extend Order = 4, Metric = 'ASIM tables', Detail = 'with data'),
      (u | where DataType in ({DEFENDER_TABLES}) | summarize Value = todouble(dcount(DataType)) | extend Order = 5, Metric = 'Defender XDR tables', Detail = 'with data'),
      (SecurityAlert | where TimeGenerated {{TimeRange}} | summarize Value = todouble(dcount(tostring(split(AlertType, '_')[-1]))) | extend Order = 6, Metric = 'Alerting rules', Detail = 'raised an alert'),
      (SecurityIncident | where TimeGenerated {{TimeRange}} | summarize Value = todouble(dcount(IncidentNumber)) | extend Order = 7, Metric = 'Incidents', Detail = 'Measured')
| order by Order asc | project Metric, Value, Detail""", "tiles", "Usage has no rows in this range.", "Read each list below.", size=3,
      extra=tiles(palette=BLUE), control="Usage | take 1 | count"),
    M(DISC, "inventory", "a-solutions", "Content hub solutions installed", "/providers/Microsoft.SecurityInsights/contentPackages", "2024-03-01",
      [("$.properties.displayName", "Solution"), ("$.properties.version", "Version"), ("$.properties.contentKind", "Kind"),
       ("$.properties.isPreview", "Preview"), ("$.properties.publisherDisplayName", "Publisher")],
      "No Content hub solution installed.", "Update solutions with a newer version; remove ones whose tables are empty.", width=50),
    M(DISC, "inventory", "a-connectors", "Data connectors", "/providers/Microsoft.SecurityInsights/dataConnectors", "2025-07-01-preview",
      [("$.name", "Connector"), ("$.kind", "Kind")], "No data connector record.", "Remove connectors whose tables hold no data.", width=50),
    M(DISC, "inventory", "a-rules", "Analytics rules", "/providers/Microsoft.SecurityInsights/alertRules", "2024-03-01", RULE_COLS[1:9],
      "No analytics rule.", "Count these on the Portability tab before moving any data.", width=50),
    M(DISC, "inventory", "a-automation", "Automation rules", "/providers/Microsoft.SecurityInsights/automationRules", "2024-03-01",
      [("$.properties.displayName", "Rule"), ("$.properties.triggeringLogic.isEnabled", "Enabled"), ("$.properties.actions[*].actionType", "Actions")],
      "No automation rule.", "Each one that runs a playbook must move with the incidents it acts on.", width=50),
    M(DISC, "inventory", "a-watchlists", "Watchlists (definitions only)", "/providers/Microsoft.SecurityInsights/watchlists", "2024-03-01",
      [("$.properties.displayName", "Watchlist"), ("$.properties.provider", "Provider"), ("$.properties.itemsSearchKey", "Key")],
      "No watchlist.", "Watchlists that rules join to must move with those rules.", width=50),
    M(DISC, "inventory", "a-settings", "Sentinel settings (UEBA, anomalies, entity analytics)", "/providers/Microsoft.SecurityInsights/settings", "2024-10-01-preview",
      [("$.name", "Setting"), ("$.kind", "Kind"), ("$.properties.isEnabled", "Enabled"), ("$.properties.dataSources", "Data sources")],
      "No settings readable.", "UEBA reads specific tables: keep them in Analytics while it is on.", width=50),
    T(DISC, "inventory", "a-licensing", "Licensing signals in the data (Measured)", """union isfuzzy=true
 (Usage | where TimeGenerated {TimeRange} and DataType in ('SecurityEvent', 'WindowsEvent') | summarize GB = sum(Quantity) / 1000.0 | extend Signal = 'Windows events (Defender for Servers Plan 2 allowance applies to these when the Security solution is on the workspace)'),
 (Usage | where TimeGenerated {TimeRange} and not(IsBillable) | summarize GB = sum(Quantity) / 1000.0 | extend Signal = 'Free data (excluded tables and benefits)'),
 (SecurityIncident | where TimeGenerated {TimeRange} and ProviderName == 'Microsoft XDR' | summarize GB = todouble(count()) | extend Signal = 'Incidents created by the Defender portal (count, not GB)'),
 (Operation | where TimeGenerated {TimeRange} and Detail has 'Benefit' | summarize GB = todouble(count()) | extend Signal = 'Benefit records in Operation (count)')
| project Signal, Value = round(GB, 3)""", "table", "No licensing signal in this range.",
      "Price with the benefits that apply; Usage alone overstates billable volume when a benefit covers it.", width=50,
      control="Usage | take 1 | count"),
])
DISC_SCORE = group("tab-scorecard", "scorecard", [
    hub.guide("**SOC assessment scorecard.** Each check is Measured from this workspace and scored Pass, Watch or Fail with the next step. "
              "The installer adds the checks that need Azure Resource Manager (rules without MITRE, disabled rules, solutions out of "
              "date) to its own scorecard.", "g-score", "scorecard"),
    T(DISC, "scorecard", "a-score", "Scorecard (Measured)", f"""{DAYS}
let u = Usage | where TimeGenerated {{TimeRange}};
let uN = toscalar(u | count);
let health = toscalar({SENTINEL_HEALTH} | where TimeGenerated {{TimeRange}} | count);
let connFail = iff(health > 0, toscalar({SENTINEL_HEALTH} | where TimeGenerated {{TimeRange}} and SentinelResourceType == 'Data connector' | summarize arg_max(TimeGenerated, Status) by SentinelResourceName | summarize countif(Status != 'Success')), long(null));
let ruleFail = iff(health > 0, toscalar({SENTINEL_HEALTH} | where TimeGenerated {{TimeRange}} and SentinelResourceType == 'Analytics Rule' | summarize dcountif(SentinelResourceName, Status == 'Failure')), long(null));
let silent = toscalar(u | summarize Last = max(EndTime) by DataType | summarize iff(count() > 0, countif(Last < ago(24h)), long(null)));
let inc = SecurityIncident | where TimeGenerated {{TimeRange}} | summarize arg_max(TimeGenerated, *) by IncidentNumber;
let incN = toscalar(inc | count);
let open = toscalar(inc | summarize countif(Status != 'Closed'));
let fp = toscalar(inc | where Status == 'Closed' | summarize iff(count() > 0, 100.0 * countif(Classification in ('FalsePositive', 'BenignPositive')) / count(), real(null)));
let notactic = toscalar(SecurityAlert | where TimeGenerated {{TimeRange}} | summarize arg_max(TimeGenerated, *) by SystemAlertId | summarize iff(count() > 0, 100.0 * countif(isempty(Tactics)) / count(), real(null)));
let dcrN = toscalar(union isfuzzy=true DCRLogErrors, (datatable(TimeGenerated:datetime)[]) | where TimeGenerated {{TimeRange}} | count);
let dcrHas = toscalar(union isfuzzy=true (DCRLogErrors | take 1), (datatable(TimeGenerated:datetime)[]) | count);
let dcrErr = iff(dcrN > 0 or (uN > 0 and dcrHas > 0), dcrN, long(null));
let asim = toscalar(u | where DataType startswith 'ASim' | summarize dcount(DataType));
let auto = toscalar({SENTINEL_HEALTH} | where TimeGenerated {{TimeRange}} and SentinelResourceType == 'Automation rule' | summarize dcount(tostring(parse_json(tostring(ExtendedProperties)).IncidentNumber)));
datatable(Order:int, Check:string)[1, 'Health monitoring on', 2, 'Data connectors healthy', 3, 'Analytics rules run without failure', 4, 'No silent table', 5, 'No ingestion errors',
  6, 'Incidents worked', 7, 'False or benign closures', 8, 'Alerts mapped to MITRE', 9, 'Normalized (ASIM) data', 10, 'Incidents with automation']
| extend Value = case(Order == 1, todouble(health), Order == 2, todouble(connFail), Order == 3, todouble(ruleFail), Order == 4, todouble(silent), Order == 5, todouble(dcrErr),
                      Order == 6, iff(incN > 0, round(100.0 * open / incN, 1), real(null)), Order == 7, round(fp, 1), Order == 8, round(100 - notactic, 1), Order == 9, todouble(asim),
                      Order == 10, iff(incN > 0, round(100.0 * auto / incN, 1), real(null)), real(null))
| extend Unit = case(Order == 1, 'health records', Order in (2, 3, 4), 'failing or silent', Order == 5, 'error records', Order == 6, '% still open', Order == 7, '% of closures', Order == 8, '% of alerts', Order == 9, 'ASIM tables with data', '% of incidents')
| extend Score = case(isnull(Value), 'No data', Order == 1, iff(Value > 0, 'Pass', 'Fail'), Order in (2, 3, 4, 5), iff(Value == 0, 'Pass', iff(Value < 3, 'Watch', 'Fail')),
                      Order == 6, iff(Value < 25, 'Pass', iff(Value < 60, 'Watch', 'Fail')), Order == 7, iff(Value < 30, 'Pass', iff(Value < 60, 'Watch', 'Fail')),
                      Order == 8, iff(Value >= 90, 'Pass', iff(Value >= 60, 'Watch', 'Fail')), Order == 9, iff(Value > 0, 'Pass', 'Watch'), iff(Value >= 50, 'Pass', iff(Value >= 20, 'Watch', 'Fail')))
| extend ['Next step'] = case(Score == 'Pass', 'Keep',
                              Order == 1, 'Turn on Auditing and health monitoring in Sentinel settings', Order == 2, 'Fix the failing connectors (Operations, Connectors & automation)',
                              Order == 3, 'Fix the failing rules (Operations)', Order == 4, 'Find why tables went silent (Operations, Data arriving)', Order == 5, 'Fix the rules with errors (Operations)',
                              Order == 6, 'Work or auto-close the backlog', Order == 7, 'Tune the noisy rules (Detection & Response, Firing)', Order == 8, 'Add MITRE tactics to rules',
                              Order == 9, 'Normalize data into ASIM tables so rules cover many sources', 'Add automation rules for the most common incidents')
| project Check, Value, Unit, Score, ['Next step']
| order by Score asc""", "table", "Nothing to score.", "Fix every Fail, then every Watch.",
      extra=grid([hub.thresholds("Score", [{"operator": "==", "thresholdValue": "Pass", "representation": "success", "text": "{0}{1}"},
                                            {"operator": "==", "thresholdValue": "Watch", "representation": "2", "text": "{0}{1}"},
                                            {"operator": "==", "thresholdValue": "Fail", "representation": "4", "text": "{0}{1}"},
                                            {"operator": "Default", "representation": "info", "text": "{0}{1}"}]), text_col("Next step", "35%")]),
      control="Usage | take 1 | count"),
])
DISC_PORT = group("tab-portability", "portability", [
    hub.guide("**Portability**: what in this workspace depends on features only Microsoft's platform provides, each counted from the "
              "tenant. Custom rules and hunting queries are written in KQL against Microsoft tables; automations are Logic Apps started "
              "by Sentinel; ASIM parsers are Microsoft functions; Defender XDR tables are written by Defender; the data lake tier is "
              "Sentinel's. Each count is what would need rewriting, moving or replacing before data leaves Sentinel.", "g-port", "portability"),
    T(DISC, "portability", "a-port-data", "Data that depends on Microsoft features (Measured)", f"""{DAYS}
let u = Usage | where TimeGenerated {{TimeRange}} | summarize GB = sum(Quantity) / 1000.0 / days, Billable = max(toint(IsBillable)) by DataType;
union (u | where DataType in ({DEFENDER_TABLES}) | summarize Count = dcount(DataType), GB = sum(GB) | extend Item = 'Defender XDR tables with data', Why = 'Written by Defender; Defender correlation and advanced hunting read them'),
      (u | where DataType startswith 'ASim' | summarize Count = dcount(DataType), GB = sum(GB) | extend Item = 'ASIM tables with data', Why = 'Read through Microsoft ASIM parsers'),
      (u | where DataType endswith '_SPLT' or DataType == 'AbstractLake_CL' | summarize Count = dcount(DataType), GB = sum(GB) | extend Item = 'Data lake split and Auxiliary tables', Why = 'Read with data lake KQL or search jobs'),
      (u | where DataType endswith '_CL' and DataType != 'AbstractLake_CL' | summarize Count = dcount(DataType), GB = sum(GB) | extend Item = 'Custom tables', Why = 'Schemas defined in this workspace'),
      (u | where Billable == 0 | summarize Count = dcount(DataType), GB = sum(GB) | extend Item = 'Free tables', Why = 'Free only inside Sentinel (Microsoft Learn, billing)'),
      (SecurityAlert | where TimeGenerated {{TimeRange}} and ProviderName == 'ASI Scheduled Alerts' | summarize Count = dcount(tostring(split(AlertType, '_')[-1])), GB = real(null) | extend Item = 'Custom scheduled rules that raised alerts', Why = 'KQL over Microsoft tables'),
      ({SENTINEL_HEALTH} | where TimeGenerated {{TimeRange}} and SentinelResourceType == 'Automation rule' | summarize Count = dcount(SentinelResourceName), GB = real(null) | extend Item = 'Automation rules that ran', Why = 'Sentinel automation; their playbooks are Logic Apps')
| extend ['GB a day'] = round(GB, 3)
| extend ['Next step'] = case(Count == 0, 'Nothing to move', Item startswith 'Defender', 'Keep in Defender; send Abstract findings alongside',
                              Item startswith 'Custom scheduled', 'Rewrite or replace each before its tables move',
                              Item startswith 'Automation', 'Rebuild each playbook where incidents will be worked',
                              Item startswith 'Free', 'Leave in Sentinel: moving free data adds cost', 'Re-map before moving')
| project Item, Count, ['GB a day'], Why, ['Next step']""", "table", "Nothing measured in this range.",
      "Plan each move against its count.", extra=grid([bar("Count", BLUE), text_col("Next step", "30%")]), control="Usage | take 1 | count"),
    M(DISC, "portability", "a-port-hunting", "Hunting queries and functions (Azure Resource Manager)", "/savedSearches", "2020-08-01",
      [("$.properties.displayName", "Query"), ("$.properties.category", "Category"), ("$.properties.functionAlias", "Function")],
      "No saved search.", "Each hunting query is KQL against Microsoft tables: rewrite or retire it before its tables move.", width=50),
    M(DISC, "portability", "a-port-rules", "Analytics rules by kind (Azure Resource Manager)", "/providers/Microsoft.SecurityInsights/alertRules", "2024-03-01",
      [("$.properties.displayName", "Rule"), ("$.kind", "Kind"), ("$.properties.enabled", "Enabled")],
      "No analytics rule.", "Fusion, ML and Microsoft security rules stay with Microsoft; scheduled and NRT rules can be rewritten.", width=50),
])
# Source coverage: sources on generic ingestion (CEF, Syslog, custom tables, forwarded Windows events), what leaving each generic
# costs, and the collection gaps. The KQL and the recognition table live in tools/sentinel-discovery/source_coverage.py and
# source-coverage.json; compare.py adds what Log Analytics cannot read (rules, hunting queries, parsers, installed solutions).
sys.path.insert(0, str(REPO / "tools" / "sentinel-discovery"))
import source_coverage as sc  # noqa: E402

CARD_TILES = {"tileSettings": {"titleContent": {"columnMatch": "Source", "formatter": 1},
                               "subtitleContent": {"columnMatch": "Fields", "formatter": 1},
                               "leftContent": num("Value", PINK),
                               "secondaryContent": {"columnMatch": "Card", "formatter": 1},
                               "showBorder": True, "size": "auto"}}
DISC_COVERAGE = group("tab-coverage", "coverage", [
    text("**Source coverage.** What this tab adds to SOC optimization: sources that reach this workspace through generic "
         "ingestion with no vendor connector (CEF in `CommonSecurityLog`, `Syslog`, forwarded Windows events in `WindowsEvent` and "
         "custom `_CL` tables), collection gaps (hosts that send no logs, sources missing whole classes of events), whether each "
         "source's users and hosts join your identity and asset data, and custom tables still on the retired HTTP Data Collector "
         "API. " + sc.SOC_OPTIMIZATION + " Data stored twice is on the Cost & Value workbook's Duplicate data tab.\n\n"
         "Each source is named by the vendor and product its own rows carry. Unparsed means user, action and outcome are all "
         "empty (for Syslog, every field is in the message text). The value score ranks the sources: 35 for volume, 35 for the "
         "unparsed share, 30 for users and hosts touched. Every number is Measured from this workspace. The comparison report that "
         "the Abstract installer writes (compare.py, run from a repository checkout) adds the analytics rules and hunting queries "
         "that read each source and the content each Content hub solution ships.", "g-coverage"),
    T(DISC, "coverage", "a-cov-kpi", "", sc.kpi(), "tiles", "No CEF, Syslog, forwarded Windows events or custom table rows in this range.",
      "Read the cards and the ranked list below.", size=3, control=sc.SOURCE_CONTROL,
      extra={"tileSettings": {**tiles(palette=BLUE)["tileSettings"], "leftContent": {**num("Value", BLUE), "numberFormat": {
          "unit": 17, "options": {"style": "decimal", "maximumFractionDigits": 3}}}}}),
    T(DISC, "coverage", "a-cov-cards", "Sources by value: what each gives today (Measured)", sc.cards(), "tiles",
      "No source on generic ingestion in this range.", "Start with the first card: parse it, then map its users and hosts.",
      extra=CARD_TILES, control=sc.SOURCE_CONTROL),
])
_cov_data = kql("a-cov-data", "", sc.per_source(), "table", "No source on generic ingestion in this range.", visible=NEVER)
entry(DISC, "coverage", _cov_data, "la", "(data step for a-cov-sources)", control=sc.SOURCE_CONTROL)
DISC_COVERAGE["content"]["items"] += [
    _cov_data,
    M(DISC, "coverage", "a-cov-installed", "", "/providers/Microsoft.SecurityInsights/contentPackages", "2024-03-01",
      [("$.properties.displayName", "Solution"), ("$.properties.version", "Version")], "No Content hub solution installed.",
      "(data step for a-cov-sources)", visible=NEVER),
    MERGE(DISC, "coverage", "a-cov-sources", "Sources on generic ingestion, ranked by value (Measured)", "a-cov-data", "a-cov-installed",
          "SolutionName", "Solution",
          [("L", "Rank", "Rank"), ("L", "Source", "Source"), ("L", "Table", "Table"), ("L", "GB a day", "GB a day"), ("L", "Events", "Events"),
           ("L", "Unparsed %", "Unparsed %"), ("L", "User empty %", "User empty %"), ("L", "Host empty %", "Host empty %"),
           ("L", "IP empty %", "IP empty %"), ("L", "Action empty %", "Action empty %"), ("L", "Outcome empty %", "Outcome empty %"),
           ("L", "Users", "Users"), ("L", "Hosts", "Hosts"), ("L", "Value", "Value"), ("L", "Solution to look for", "Content hub solution"),
           ("R", "Version", "Installed version"), ("L", "Parser", "Parser to look for"), ("L", "Abstract", "Abstract"),
           ("L", "Delivered by", "Delivered by"), ("L", "Next step", "Next step")],
          "No source on generic ingestion in this range.",
          "Work down the list: parse the unparsed sources, install the Content hub solution where one exists, map users and hosts.",
          extra={"gridSettings": {**grid([bar("Value", PINK, 100), bar("Unparsed %", RED, 100), text_col("Next step", "25%")])["gridSettings"],
                                  "sortBy": [{"itemKey": "Rank", "sortOrder": 1}]}}),
    T(DISC, "coverage", "a-cov-identity", "Joins your identity and asset data (Measured)", sc.identity(), "table",
      "No identity or asset data (IdentityInfo, SigninLogs, AADSignInEventsBeta, Heartbeat, DeviceInfo, watchlists) to join to.",
      "Normalise user and host names, or add the source's users and hosts to IdentityInfo or a watchlist.", width=50,
      control=sc.REFERENCE_CONTROL, expect_empty="no source user or host to compare, or no identity and asset data"),
    T(DISC, "coverage", "a-cov-blast", "Blast radius: users and hosts each source touches (Measured)", sc.blast(), "table",
      "No user or host in these sources.", "Sources that touch many users and hosts but are unparsed are the first to fix.", width=50,
      control=sc.SOURCE_CONTROL),
    T(DISC, "coverage", "a-cov-partial", "Collection gaps: sources sending part of their events (Measured)", sc.partial(), "table",
      "No gap: every source with a parsed action sends more than one kind of event.",
      "Turn on the missing log types on the device.", width=50, control=sc.SOURCE_CONTROL,
      expect_empty="every source with a parsed action sends both allowed and blocked events"),
    T(DISC, "coverage", "a-cov-silent", "Collection gaps: hosts that send no logs (Measured)", sc.silent_hosts(), "table",
      "No host in Heartbeat, DeviceInfo or sign-in data is missing from the logs.",
      "Add a data collection rule, or confirm the host should not be collected.", width=50,
      control=sc.HOST_CONTROL, expect_empty="every host in the asset and sign-in data also sends logs"),
    text(sc.CLASSIC_TEXT, "coverage-classic-text"),
    M(DISC, "coverage", "a-cov-classic", "Custom tables on the retired HTTP Data Collector API (Azure Resource Manager)", "/tables", "2022-10-01",
      [("$.name", "Table"), ("$.properties.schema.tableType", "Type"), ("$.properties.schema.tableSubType", "Subtype"),
       ("$.properties.plan", "Plan"), ("$.properties.retentionInDays", "Retention (days)")],
      "No classic custom table: every custom table here is fed through a data collection rule.",
      "Move each to a data collection rule; first list the rules, hunting queries, workbooks, playbooks and parsers that read it.",
      width=50, table_path=sc.CLASSIC_PATH),
    M(DISC, "coverage", "a-cov-parsers", "Parsers in this workspace (saved functions)", "/savedSearches", "2020-08-01",
      [("$.properties.functionAlias", "Function"), ("$.properties.displayName", "Name"), ("$.properties.category", "Category")],
      "No saved function.", "A source whose parser is listed here can be read at query time; the parse is repeated by every query.",
      width=50, table_path="$.value[?(@.properties.functionAlias)]"),
]

ASSESSMENT_WB = doc([header(DISC, "What is in this workspace, how the SOC scores, what depends on Microsoft-only features, and how each "
                              "source on generic ingestion is covered. Works on any "
                              "Sentinel workspace, with or without Abstract."),
                 links(DISC), LEAN_PARAMS, tabs(DISC_TABS), DISC_INVENTORY, DISC_SCORE, DISC_PORT, DISC_COVERAGE])

ALL = {OPS: OPERATIONS, DET: DETECTION, COST: COST_WB, DISC: ASSESSMENT_WB}


# ------------------------------------------------------------------------------------------------------- build
ROLES = ["Data pipeline", "Detections", "SIEM storage", "SOC automation"]


def built():
    """Each workbook's JSON, branded. No workbook carries a list of Abstract claims (Matt Herbert, 2026-12-05): the facts file
    keeps their sources, and the Abstract value story is a later, data-driven Source coverage view. Each call returns its own
    copies: the logo goes into the copy, never into ALL, so a second call in the same process does not add a second logo."""
    sys.path.insert(0, str(REPO / "tools" / "sentinel-solution" / "brand"))
    import apply_brand
    brand = json.loads((REPO / "tools" / "sentinel-solution" / "brand" / "brand.json").read_text())
    logo = apply_brand.light_logo_img(brand, apply_brand.hosted_logo_url(brand, "azure-destination-sentinel-solution", brand["hosting"]["formLogoFile"]))
    out = {}
    for k, d in copy.deepcopy(ALL).items():
        first = d["items"][0]
        first["content"]["json"] = logo + "\n\n" + first["content"]["json"]
        out[k] = d
    return out


def catalog():
    return {"version": 1, "generated_by": "tools/sentinel-solution/content/workbooks/suite.py",
            "placeholders": {"{Workspace}": "workspace resource id", "{Subscription}": "subscription resource id(s)",
                             "{TimeRange}": "a time filter: '> ago(7d)' style, or between(start .. end)",
                             "{TimeRange:start}": "range start (datetime)", "{TimeRange:end}": "range end (datetime)",
                             "{PricePerGB}": "Analytics price per GB (USD)", "{ReductionPct}": "modelled reduction (%)", "{KeepPct}": "modelled keep share (%)",
                             "{Vendor}/{Table}/{Dataset}": "not used by catalog entries"},
            "defaults": {"PricePerGB": str(ANALYTICS_PRICE), "ReductionPct": "30", "KeepPct": "20", "TimeRange": "7d"},
            "workbooks": {k: {"title": v["title"], "file": v["file"], "content_id": v["id"]} for k, v in WORKBOOKS.items()},
            "entries": ENTRIES}


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    stale = False
    for k, d in built().items():
        t = json.dumps(d, indent=2) + "\n"
        p = HERE / WORKBOOKS[k]["file"]
        n = len(hub.compact(d))
        if n >= hub.WORKBOOK_LIMIT:
            raise SystemExit(f"{k}: {n} characters, over the ARM limit margin {hub.WORKBOOK_LIMIT}")
        if not p.exists() or p.read_text() != t:
            stale = True
            if not a.check:
                p.write_text(t)
        print(f"{k}: {n} characters, {sum(1 for e in ENTRIES if e['workbook'] == k)} catalog tiles")
    c = json.dumps(catalog(), indent=1) + "\n"
    if not CATALOG.exists() or CATALOG.read_text() != c:
        stale = True
        if not a.check:
            CATALOG.write_text(c)
    if a.check and stale:
        raise SystemExit("stale: run python3 suite.py")


if __name__ == "__main__":
    main()
