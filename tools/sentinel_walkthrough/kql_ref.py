"""Every KQL query the solution installs or runs, in full, with the words the guide shows beside it.

Sources, all of them the files the deployment itself uses:
- the analytics rules and hunting queries: their query in content/content.json (a rule's query is the variable the rule
  resource reads, the vendor-table placeholder left in, as the deployment fills it);
- the parser ASim_AbstractEvent: its query in content/content.json;
- the four workbooks: every query in their serializedData (content/content.json, wbOperations, wbDetection, wbCost and
  wbAssessment), by workbook and tab;
- the transformations: each vendor's and each family's dataflows from its piece (pieces/<id>/azuredeploy.json, which
  carries what azuredeploy.json computes), and the main rule's from azuredeploy.json itself, evaluated with
  tools/templates/armeval.py for the configuration stated beside it.

The tables and fields each query reads are read from the query, never written by hand: a table is a name the query
uses that is a table Abstract writes or Microsoft defines; a field is a name the query uses that is a column of one of those
tables. The plain words (what it detects, what a hit means, tuning) for rules, hunting queries and the parser are in
data/kql_notes.json; the words for workbook tiles and transformations are built from the tile's tab and title and the
piece's description.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SOLUTION = REPO / "templates/azure/azure-destination-sentinel-solution"
MODULES = REPO / "templates/azure/_modules/sentinel"
CONTENT = json.loads((SOLUTION / "content/content.json").read_text())
CATALOG = json.loads((SOLUTION.parent / "_pieces/azure-destination-sentinel-solution/catalog.json").read_text())
NOTES = json.loads((HERE / "data/kql_notes.json").read_text())

# Microsoft tables the queries read whose columns are not in this repository's table files: their commonly used columns,
# from Microsoft's table reference (learn.microsoft.com/azure/azure-monitor/reference/tables).
MS_COLUMNS = {
    "TimeGenerated", "Type", "_ResourceId", "TenantId", "SourceSystem", "Computer", "EventID", "Activity", "AdditionalFields",
    "EventVendor", "EventProduct", "EventSeverity", "EventResult", "EventResultDetails", "EventType", "EventOriginalType",
    "EventOriginalUid", "EventMessage", "EventCount", "EventSchema", "SrcIpAddr", "DstIpAddr", "DstPortNumber", "SrcGeoCountry",
    "TargetUsername", "ActorUsername", "TargetUserName", "IpAddress", "DvcHostname", "DvcIpAddr", "Username", "AlertName",
    "AlertDescription", "AttackTactics", "AttackTechniques", "RuleName", "DnsQuery", "Url", "HttpHost", "CollectorHostName",
    "DeviceVendor", "DeviceProduct", "LogSeverity", "SourceIP", "DestinationIP", "DestinationPort", "SourceUserName",
    "SyslogMessage", "SeverityLevel", "ProcessName", "HostIP", "HostName", "Facility", "InputStreamId", "OperationName", "Message",
    "DataType", "Quantity", "IsBillable", "_BilledSize", "_IsBillable", "IncidentNumber", "Title", "Status", "Classification",
    "Severity", "CreatedTime", "ClosedTime", "AlertIds", "Labels", "SentinelScope_CF", "ProviderName", "DisplayName", "AlertSeverity",
    "SystemAlertId", "ProductName", "Entities", "ExtendedProperties", "StartTime", "EndTime", "EventData", "Channel", "Level",
    "RecordType", "VpcId", "SrcAddr", "DstAddr", "Action", "Bytes", "Packets", "EventName", "EventSource", "AWSRegion",
    "UserIdentityArn", "UserIdentityType", "SourceIpAddress", "ErrorCode",
}
TABLE_RX = re.compile(r"\b(AbstractEventLogs_CL|AbstractLake_CL|ASim[A-Za-z]+Logs|CommonSecurityLog|Syslog|SecurityEvent|AWSCloudTrail|AWSVPCFlow|"
                      r"OktaV2_CL|CrowdStrikeHostsV2_CL|CiscoUmbrella[A-Za-z]+_CL|DCRLogErrors|SecurityIncident|SecurityAlert|Usage|"
                      r"SentinelHealth|Operation|ASim_AbstractEvent|AbstractRows)\b")


def _columns() -> set[str]:
    cols = {c["name"] for c in json.loads((MODULES / "sentinel-destination.schema.json").read_text())["streamColumns"]}
    tables = REPO / "docs/public/sentinel-walkthrough/files/tables"
    for f in tables.glob("*.json"):
        if f.name.endswith(".template.json"):
            continue
        try:
            d = json.loads(f.read_text())
        except ValueError:
            continue
        for c in (d.get("columns") or d.get("properties", {}).get("schema", {}).get("columns") or []):
            if isinstance(c, dict) and c.get("name"):
                cols.add(c["name"])
    return cols | MS_COLUMNS


COLUMNS = _columns()
STOP = {"where", "project", "extend", "summarize", "by", "let", "union", "and", "or", "not", "in", "has", "contains", "count",
        "source", "true", "false", "ago", "now", "bin", "tostring", "toint", "todouble", "dynamic", "datatable", "isfuzzy", "kind"}


def tables_in(kql: str) -> list[str]:
    seen = []
    for t in TABLE_RX.findall(kql):
        if t not in seen:
            seen.append(t)
    return seen


def fields_in(kql: str) -> list[str]:
    code = re.sub(r"(?m)//.*$", "", kql)
    code = re.sub(r'"(?:[^"\\]|\\.)*"', '""', code)          # string literals are values, not fields
    seen = []
    for w in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", code):
        if w in COLUMNS and w not in STOP and w not in seen and not TABLE_RX.fullmatch(w):
            seen.append(w)
    return seen


def _value(expr: str) -> str:
    """The text a content resource's query expression stands for: a literal, or the variable it reads (placeholders kept)."""
    if not expr.startswith("["):
        return expr
    m = re.search(r"variables\('([^']+)'\)", expr)
    if not m:
        raise ValueError(f"unexpected query expression {expr[:80]}")
    return CONTENT["variables"][m.group(1)]


PIECE = {p.get("ruleName") or p.get("savedSearch") or p["id"]: p for p in CATALOG["pieces"]}


def rules() -> list[dict]:
    out = []
    for r in CONTENT["resources"]:
        if not r["type"].endswith("alertRules"):
            continue
        pr = r["properties"]
        rid = re.search(r"'([a-z-]+)'\)\]$", pr["enabled"]).group(1)
        piece = next(p for p in CATALOG["pieces"] if p.get("ruleId") == rid)
        kql = _value(pr["query"])
        if "AbstractRows(" in kql and "let AbstractRows" not in kql:
            kql = (SOLUTION / "content/rules/_abstract-rows.kql").read_text().rstrip() + "\n" + kql
        out.append({"id": f"rule-{rid}", "kind": "Analytics rule", "title": pr["displayName"], "kql": kql, "piece": piece["id"],
                    "schedule": f"Runs every {pr['queryFrequency'][2:].lower()} over the last {pr['queryPeriod'][2:].lower()}; severity {pr['severity']}; installed off.",
                    **NOTES[f"rule-{rid}"]})
    return out


def hunting() -> list[dict]:
    out = []
    for r in CONTENT["resources"]:
        if not (r["type"].endswith("savedSearches") and "/Abstract_" in r["name"]):
            continue
        piece = next(p for p in CATALOG["pieces"] if p.get("savedSearch") and r["name"].endswith(f"/{p['savedSearch']}')]"))
        kql = _value(r["properties"]["query"])
        out.append({"id": piece["id"], "kind": "Hunting query", "title": r["properties"]["displayName"], "kql": kql, "piece": piece["id"],
                    **NOTES[piece["id"]]})
    return out


def parser() -> list[dict]:
    r = next(x for x in CONTENT["resources"] if x["type"].endswith("savedSearches") and x["name"].endswith("/ASim_AbstractEvent')]"))
    return [{"id": "parser", "kind": "Parser", "title": "ASim_AbstractEvent", "kql": CONTENT["variables"]["parserQuery"], "piece": "parser",
             **NOTES["parser"]}]


# The four workbooks: (content.json variable, short name, piece id), in the order the suite links them.
SUITE = [("wbOperations", "Operations", "workbook-operations"), ("wbDetection", "Detection & Response", "workbook-detection-response"),
         ("wbCost", "Cost & Value", "workbook-cost-value"), ("wbAssessment", "Discovery & Assessment", "workbook-assessment")]


def suite() -> list[tuple[str, str, dict]]:
    """(short name, piece id, workbook JSON) for each of the four workbooks."""
    return [(short, piece, json.loads(CONTENT["variables"][var])) for var, short, piece in SUITE]


def workbook(tab_words: dict[str, tuple[str, str]] | None = None) -> list[dict]:
    """Every query of the four Abstract workbooks, by tab. tab_words maps a tab's group name to (label, what it shows)."""
    out: list[dict] = []
    piece = "workbook"

    def add(tab, title, kql, arg=False):
        label, what = (tab_words or {}).get(tab, (tab, ""))
        n = sum(1 for x in out if x["tab"] == label) + 1
        shows = f"The tile {title} on the tab {label}." if title else f"A filter of the tab {label}."
        out.append({"id": f"wb-{re.sub(r'[^a-z0-9]+', '-', tab.lower())}-{n}", "kind": "Workbook query", "tab": label, "title": title or "Filter",
                    "kql": kql, "piece": piece, "arg": arg,
                    "what": shows + (" " + what if what else "") + (" It reads Azure Resource Graph, not the workspace." if arg else ""),
                    "hit": "Each row or point is what the title says, for the time range and the filters at the top of the workbook.",
                    "tuning": "Change the time range and the filters at the top (vendor, table, Abstract source); every tile on the tab follows them. "
                              "To change a tile, open the workbook, Edit, then the tile's Edit."})

    def walk(items, tab, depth):
        for it in items:
            c = it.get("content", {})
            if it.get("type") == 3 and c.get("query"):
                add(tab, c.get("title") or it.get("name") or "", c["query"], c.get("queryType") == 1)
            elif it.get("type") == 9:
                for p in c.get("parameters", []):
                    if p.get("query"):
                        add(tab, f"Filter: {p.get('label') or p.get('name')}", p["query"], p.get("queryType") == 1)
            elif it.get("type") == 12:
                walk(c.get("items", []), it.get("name") if depth == 0 else tab, depth + 1)
    for short, wb_piece, wb in suite():
        walk(wb["items"], f"top-{wb_piece}", 0)
    return out


def transformations() -> list[dict]:
    out = []
    for p in CATALOG["pieces"]:
        if p["group"] not in ("vendor", "family"):
            continue
        for i, f in enumerate(p["flows"], 1):
            table = f["outputStream"].split("-", 1)[1]
            out.append({"id": f"tx-{p['id']}-{i}", "kind": "Transformation", "group": p["group"], "title": f"{p['label']}: into {table}",
                        "kql": f["transformKql"], "piece": p["id"], "rule": p["rule"],
                        "what": f"The transformation the Data Collection Rule {p['rule']} runs on each event Abstract sends it, for {table}. "
                                "It keeps the events this table is for, leaves out the rest, and maps them to the table's columns.",
                        "hit": f"Each row it returns becomes a row of {table}. An event it drops is not stored by this rule.",
                        "tuning": "Keep it as deployed: Azure refuses a transformation over 15,360 characters, and the content that reads the table "
                                  "expects these columns. To change which events a table gets, change the routes in Abstract."})
    return out


def main_rule() -> list[dict]:
    """The main rule's dataflows as azuredeploy.json computes them with ASIM on for every schema, Store each event once on and no
    vendor tables: the default dataflow into AbstractEventLogs_CL and one per ASIM schema."""
    sys.path.insert(0, str(REPO))
    from tools.templates import armeval
    t = json.loads((SOLUTION / "azuredeploy.json").read_text())
    rules = armeval.data_collection_rules(t, {"deployContent": False, "createWorkspace": False, "workspaceName": "ws", "enableAsim": True,
                                              "excludeAsimFromAbstractTable": True})
    out = []
    for i, f in enumerate(rules["abstract-dcr"]["dataFlows"], 1):
        table = f["outputStream"].split("-", 1)[1]
        main = table == "AbstractEventLogs_CL"
        out.append({"id": f"tx-main-{i}", "kind": "Transformation", "group": "main", "title": f"Main rule abstract-dcr: into {table}",
                    "kql": f["transformKql"], "piece": None, "rule": "abstract-dcr",
                    "what": ("The main rule's default dataflow: every event no other dataflow on the rule stores goes to AbstractEventLogs_CL, one column per "
                             "top-level field." if main else
                             f"The main rule's ASIM dataflow for {table}: the events whose category maps to this schema, in Microsoft's ASIM columns, "
                             "with AdditionalFields.AbstractEventId set to the Abstract event id."),
                    "hit": f"Each row it returns becomes a row of {table}.",
                    "tuning": "Shown with ASIM on for every schema and Store each event once on, with no vendor tables; other choices change which events "
                              "each dataflow selects. Change it with the deployment's choices, not by hand."})
    return out


def all_items(tab_words=None) -> dict[str, list[dict]]:
    groups = {"Analytics rules": rules(), "Hunting queries": hunting(), "Parser": parser(), "Workbook queries": workbook(tab_words),
              "Transformations": transformations() + main_rule()}
    for items in groups.values():
        for it in items:
            it["tables"] = tables_in(it["kql"])
            it["fields"] = fields_in(it["kql"])
    return groups


if __name__ == "__main__":
    g = all_items()
    for k, v in g.items():
        print(k, len(v), sum(len(x["kql"]) for x in v), "characters")
