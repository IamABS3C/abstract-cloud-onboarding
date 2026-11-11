#!/usr/bin/env python3
"""Writes abstract-data-health.json and abstract-cost-by-table.json. The cost prices stay a placeholder here;
build_content.py fills __PRICE_ROWS__ from tools/sentinel_playbook/prices.json when it builds content.json."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
RANGE = {"version": "KqlParameterItem/1.0", "name": "TimeRange", "label": "Time range", "type": 4, "isRequired": True,
         "value": {"durationMs": 86400000},
         "typeSettings": {"selectableValues": [{"durationMs": d} for d in (3600000, 14400000, 86400000, 259200000, 604800000, 2592000000)],
                          "allowCustom": True}}
CTX = {"timeContextFromParameter": "TimeRange"}
RES = "microsoft.operationalinsights/workspaces"


def text(md):
    return {"type": 1, "content": {"json": md}}


def kql(title, query, viz=None, size=1, extra=None):
    c = {"version": "KqlItem/1.0", "query": query, "size": size, "title": title, "timeContext": {"durationMs": 86400000},
         **CTX, "queryType": 0, "resourceType": RES}
    if viz:
        c["visualization"] = viz
    c.update(extra or {})
    return {"type": 3, "content": c}


def params(*items):
    return {"type": 9, "content": {"version": "KqlParameterItem/1.0", "parameters": list(items), "style": "pills",
                                   "queryType": 0, "resourceType": RES}}


ASIM_FILTER = 'where isnotempty(tostring(AdditionalFields.AbstractEventId))'
HEALTH_ROWS = f"""union isfuzzy=true
 (AbstractEventLogs_CL | where isnotempty(acs_type) | summarize Rows = count() by Table = "AbstractEventLogs_CL", Hour = bin(TimeGenerated, 1h)),
 (union withsource = Table ASim*Logs | {ASIM_FILTER} | summarize Rows = count() by Table, Hour = bin(TimeGenerated, 1h)),
 (CommonSecurityLog | where CollectorHostName == "Abstract" | summarize Rows = count() by Table = "CommonSecurityLog", Hour = bin(TimeGenerated, 1h)),
 (Syslog | where CollectorHostName == "Abstract" | summarize Rows = count() by Table = "Syslog", Hour = bin(TimeGenerated, 1h)),
 (AWSCloudTrail | summarize Rows = count() by Table = "AWSCloudTrail", Hour = bin(TimeGenerated, 1h)),
 (OktaV2_CL | summarize Rows = count() by Table = "OktaV2_CL", Hour = bin(TimeGenerated, 1h)),
 (CrowdStrikeHostsV2_CL | summarize Rows = count() by Table = "CrowdStrikeHostsV2_CL", Hour = bin(TimeGenerated, 1h))"""
ERRORS = "union isfuzzy=true DCRLogErrors, (datatable(TimeGenerated:datetime, OperationName:string, InputStreamId:string, Message:string)[])"

health = {"version": "Notebook/1.0", "styleSettings": {}, "items": [
    text("## Abstract Security - Data Health\nRows Abstract wrote into each table, per hour, and what Azure refused. "
         "`AWSCloudTrail`, `OktaV2_CL` and `CrowdStrikeHostsV2_CL` also count rows from Microsoft's own connector for that vendor, "
         "if it is still on. The `acs_type` filter leaves out the validation record."),
    params(RANGE),
    kql("Refused rows (green is none)",
        f"{ERRORS}\n| summarize ['Refused rows'] = countif(isnotempty(OperationName))\n| extend Status = iff(['Refused rows'] == 0, 'None refused', 'Rows refused')",
        "tiles", 4, {"tileSettings": {"titleContent": {"columnMatch": "Status", "formatter": 1},
                                      "leftContent": {"columnMatch": "Refused rows", "formatter": 18,
                                                      "formatOptions": {"thresholdsOptions": "colors",
                                                                        "thresholdsGrid": [{"operator": "==", "thresholdValue": "0", "representation": "green", "text": "{0}{1}"},
                                                                                           {"operator": "Default", "representation": "redBright", "text": "{0}{1}"}]}},
                                      "showBorder": True}}),
    kql("Rows per table per hour", HEALTH_ROWS + "\n| order by Table asc, Hour asc", "table", 0,
        {"gridSettings": {"filter": True}}),
    kql("Rows per hour, by table", HEALTH_ROWS + "\n| project Hour, Table, Rows", "timechart", 0),
    kql("Rows per table, whole range", HEALTH_ROWS + "\n| summarize Rows = sum(Rows), LastHour = max(Hour) by Table\n| order by Rows desc", "table", 1),
    kql("Refused by operation and stream",
        f"{ERRORS}\n| where isnotempty(OperationName)\n| summarize Rows = count(), Latest = max(TimeGenerated) by OperationName, InputStreamId, Message\n| order by Rows desc",
        "table", 1, {"noDataMessage": "Nothing refused in this range."}),
    text("A table that stops growing while Abstract still sends is the first sign of a refused or mis-routed stream: check the last table above "
         "against **Refused by operation and stream**.")]}

PLAN_PARAM = {"version": "KqlParameterItem/1.0", "name": "DefaultPlan", "label": "Table plan (estimate)", "type": 2, "isRequired": True,
              "value": "Analytics", "typeSettings": {"additionalResourceOptions": []},
              "jsonData": json.dumps([{"value": p, "label": p} for p in ("Analytics", "Basic", "Auxiliary", "Lake")])}
PRICES = 'datatable(Plan:string, UsdPerGb:real)[__PRICE_ROWS__]'
ABSTRACT_TABLES = ('dynamic(["AbstractEventLogs_CL","AbstractLake_CL","CommonSecurityLog","Syslog","AWSCloudTrail","OktaV2_CL","CrowdStrikeHostsV2_CL"])')
COST_BASE = f"""let prices = {PRICES};
Usage
| where DataType in ({ABSTRACT_TABLES}) or DataType startswith "ASim"
| extend Plan = iff(DataType == "AbstractLake_CL", "Auxiliary", "{{DefaultPlan}}")
| lookup prices on Plan
| extend GB = Quantity / 1024.0
| extend EstimatedUsd = iff(IsBillable, GB * UsdPerGb, 0.0)"""
USAGE_ALL = """let prices = __PRICES__;
Usage
| extend Plan = iff(DataType == "AbstractLake_CL", "Auxiliary", "{DefaultPlan}")
| lookup prices on Plan
| extend GB = Quantity / 1024.0
| extend EstimatedUsd = iff(IsBillable, GB * UsdPerGb, 0.0)""".replace("__PRICES__", PRICES)

cost = {"version": "Notebook/1.0", "styleSettings": {}, "items": [
    text("## Abstract Security - Cost by Table\nIngestion volume from the `Usage` table, priced at Azure list prices for East US "
         "(retail prices API, before any commitment tier or benefit). **Every dollar figure here is an estimate.** It covers ingestion only: "
         "retention beyond the included period is not counted, and Abstract's own price is not in it."),
    params(RANGE, PLAN_PARAM),
    text("The workbook cannot read a table's plan, so each table is priced on the plan chosen above (Analytics unless you change it). "
         "`AbstractLake_CL` is priced as Auxiliary. Change the plan to see the estimate if you moved tables to Basic or Auxiliary. "
         "`Usage` counts every row in a shared table such as `Syslog`, not only Abstract's."),
    kql("Estimated ingestion cost, all tables (estimate, USD)",
        USAGE_ALL + "\n| summarize ['Estimated USD (estimate)'] = round(sum(EstimatedUsd), 2), ['GB billable'] = round(sumif(GB, IsBillable), 2)",
        "tiles", 4, {"tileSettings": {"titleContent": {"columnMatch": "Estimated USD (estimate)", "formatter": 1},
                                      "leftContent": {"columnMatch": "GB billable", "formatter": 12}, "showBorder": True}}),
    kql("Usage by table and billable (estimate)",
        USAGE_ALL + "\n| summarize GB = round(sum(GB), 3), ['Estimated USD (estimate)'] = round(sum(EstimatedUsd), 2) by DataType, IsBillable, Plan, ['USD per GB (list)'] = UsdPerGb\n| order by ['Estimated USD (estimate)'] desc, GB desc",
        "table", 0, {"gridSettings": {"filter": True}}),
    kql("Tables Abstract writes to (estimate)",
        COST_BASE + "\n| summarize GB = round(sum(GB), 3), ['Estimated USD (estimate)'] = round(sum(EstimatedUsd), 2) by DataType, IsBillable, Plan\n| order by ['Estimated USD (estimate)'] desc",
        "table", 0),
    kql("Estimated cost per day, Abstract tables (estimate, USD)",
        COST_BASE + "\n| summarize ['Estimated USD (estimate)'] = sum(EstimatedUsd) by Day = bin(TimeGenerated, 1d), DataType\n| project Day, DataType, ['Estimated USD (estimate)']",
        "barchart", 0),
    text("Prices: Azure Retail Prices API, region eastus, retrieved __RETRIEVED__. Estimates change with your region, commitment tier and Microsoft's price list.")]}

(HERE / "abstract-data-health.json").write_text(json.dumps(health, indent=2) + "\n")
(HERE / "abstract-cost-by-table.json").write_text(json.dumps(cost, indent=2) + "\n")
