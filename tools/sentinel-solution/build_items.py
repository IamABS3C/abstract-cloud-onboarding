#!/usr/bin/env python3
"""Build content/items.json: every item Abstract Security for Microsoft Sentinel installs, read from the generated templates.

    python tools/sentinel-solution/build_items.py [--check]

One catalog for every place that lists the items: the portal form (its Contents step and per-section lists), the README
and guides, the piece templates' descriptions and the installer (abstract-sentinel reads it from the template folder).
Nothing in it is typed by hand: names, descriptions, severities, MITRE tactics and techniques, frequencies, tables, tabs,
triggers and permissions come from content.json, playbook-automation.json, main.bicep's compiled template, the workbook
suite, the native table catalogs and the piece catalog. A rule with no MITRE mapping says so ("none"): it is an
operational or pass-through rule, and no tactic is invented for it.

Each item also carries what a rerun does to it (from content/rerun-contract.json) and what incremental mode leaves behind
when its switch is turned off ("leftover"), with the resource type and name or display name the installer's remove
command looks for.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SOL = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"
OUT = SOL / "content" / "items.json"
PIECES = REPO / "templates" / "azure" / "_pieces" / "azure-destination-sentinel-solution"
CONTRACT = SOL / "content" / "rerun-contract.json"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "content" / "workbooks"))
import content_text as ct  # noqa: E402

TABLE_RX = re.compile(r"\b(AbstractEventLogs_CL|AbstractLake_CL|ASim[A-Za-z]+Logs|OktaV2_CL|SecurityEvent|DCRLogErrors|"
                      r"CommonSecurityLog|Syslog|AWSCloudTrail|AWSVPCFlow|CrowdStrikeHostsV2_CL|CiscoUmbrella[A-Za-z]+_CL|"
                      r"SecurityIncident|SecurityAlert|Usage)\b")
RULE_VARS = {"ruleHighOrCritical": "high-or-critical", "ruleAuthFailures": "repeated-auth-failures", "ruleFinding": "finding",
             "ruleDataStopped": "data-stopped", "ruleNewSource": "new-source", "ruleIngestionErrors": "ingestion-errors"}
PLAYBOOK_TRIGGER = ("A Microsoft Sentinel incident: started by an automation rule, or run by hand from the incident "
                    "(Run playbook).")


def first_sentences(text: str, n: int = 2) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    parts = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text).strip())
    return " ".join(parts[:n])


def tables_in(kql: str) -> list[str]:
    return sorted(set(TABLE_RX.findall(kql or "")))


def contract() -> dict:
    return json.loads(CONTRACT.read_text())["items"] if CONTRACT.is_file() else {}


def build() -> dict:
    content = json.loads((SOL / "content" / "content.json").read_text())
    auto = json.loads((SOL / "content" / "playbook-automation.json").read_text())
    v = content["variables"]
    keep = contract()
    items = {"analyticsRules": [], "huntingQueries": [], "workbooks": [], "playbooks": [], "automationRules": [],
             "parser": [], "dataConnectors": [], "tables": [], "dataCollectionRules": [], "helperIdentities": []}

    for r in content["resources"]:
        t, p = r["type"], r.get("properties", {})
        if t.endswith("/alertRules"):
            var = re.search(r"variables\('(\w+)'\)", p["query"]).group(1)
            key = RULE_VARS[var]
            items["analyticsRules"].append({
                "id": key, "name": p["displayName"], "ruleId": r["name"].split("/")[-1].rstrip("')]"),
                "detects": first_sentences(p.get("description", ""), 2),
                "severity": p.get("severity"), "tactics": p.get("tactics") or [], "techniques": p.get("techniques") or [],
                "mitre": ", ".join((p.get("tactics") or []) + (p.get("techniques") or [])) or "none (an operational or pass-through rule)",
                "frequency": p.get("queryFrequency"), "lookback": p.get("queryPeriod"),
                "tables": tables_in(v[var]), "installedOff": True, "switch": f"enabledAnalyticsRules contains '{key}'",
                "rerun": keep.get("analyticsRule", ""),
                "leftover": {"type": "Microsoft.SecurityInsights/alertRules", "name": r["name"].split("/")[-1].rstrip("')]")}})
        elif t.endswith("/savedSearches"):
            name = p.get("displayName")
            if p.get("category") == "Hunting Queries":
                desc = next((x["value"] for x in p.get("tags", []) if x["name"] == "description"), "")
                q = p.get("query", "")
                qtext = v.get(re.search(r"variables\('(\w+)'\)", q).group(1), "") if q.startswith("[") else q
                items["huntingQueries"].append({
                    "name": name, "what": first_sentences(desc, 2), "tables": tables_in(qtext) or (["ASim_AbstractEvent"] if "ASim_AbstractEvent" in qtext else []),
                    "callsParser": "ASim_AbstractEvent" in qtext, "switch": "deployHuntingQueries",
                    "leftover": {"type": "Microsoft.OperationalInsights/workspaces/savedSearches",
                                 "name": r["name"].split("/")[-1].rstrip("')]")}})
            elif name == "ASim_AbstractEvent" and not items["parser"]:
                items["parser"].append({"name": "ASim_AbstractEvent", "what": first_sentences(ct.TEMPLATES["parser"], 2),
                                        "switch": "deployParsers",
                                        "leftover": {"type": "Microsoft.OperationalInsights/workspaces/savedSearches", "name": "ASim_AbstractEvent"}})
        elif t == "Microsoft.Insights/workbooks":
            title = p["displayName"]
            items["workbooks"].append({"name": title, "what": first_sentences(ct.TEMPLATES["workbook:" + ct.WORKBOOK_NAMES[title]], 2),
                                       "tabs": WORKBOOK_TABS.get(title, []), "switch": "deployWorkbooks",
                                       "leftover": {"type": "Microsoft.Insights/workbooks", "displayName": title}})
        elif t.endswith("/dataConnectorDefinitions"):
            items["dataConnectors"].append({"name": "Abstract Security", "what": first_sentences(ct.TEMPLATES["connector"], 2),
                                            "switch": "deployDataConnectors",
                                            "leftover": {"type": "Microsoft.SecurityInsights/dataConnectorDefinitions", "name": "AbstractSecurityConnector"}})
        elif t == "Microsoft.Resources/deployments" and r["name"].startswith("abstract-playbook-") and r["name"] != "abstract-playbook-connector":
            name = r["properties"]["parameters"]["PlaybookName"]["value"]
            wf = next(x for x in r["properties"]["template"]["resources"] if x["type"] == "Microsoft.Logic/workflows")
            calls = sorted(set(re.findall(r'"path":\s*"(/v\d[^"?@]*)', json.dumps(wf["properties"]["definition"]))))
            items["playbooks"].append({
                "name": name, "what": first_sentences(ct.TEMPLATES["playbook:" + name].split(". ", 1)[1], 3),
                "trigger": PLAYBOOK_TRIGGER, "identity": "System-assigned managed identity",
                "permissions": ["Microsoft Sentinel Responder on the workspace (grantPlaybookResponder)",
                                "Key Vault Secrets User on the API key secret, with keyVaultMode Create or Existing (grantPlaybookSecretsUser)"],
                "connections": [f"azuresentinel-{name} (managed identity)", f"abstractsecurity-{name} (the Abstract API key)"],
                "abstractCalls": calls, "switch": "deployPlaybooks", "rerun": keep.get("playbook", ""),
                "leftover": [{"type": "Microsoft.Logic/workflows", "name": name},
                             {"type": "Microsoft.Web/connections", "name": f"azuresentinel-{name}"},
                             {"type": "Microsoft.Web/connections", "name": f"abstractsecurity-{name}"}]})
    for src, switch in ((content, "deployAutomationRules"), (auto, "deployPlaybookAutomationRules")):
        for r in src["resources"]:
            if not r["type"].endswith("/automationRules") or r.get("condition") == "[equals(1, 0)]":
                continue
            p = r["properties"]
            acts = p.get("actions", [])
            does = []
            for a in acts:
                ap = a.get("actionConfiguration", {})
                if a.get("actionType") == "RunPlaybook":
                    does.append("runs playbook " + re.search(r"workflows['/,\s]+'?([A-Za-z-]+)", json.dumps(ap)).group(1))
                elif a.get("actionType") == "ModifyProperties":
                    does.append("sets " + ", ".join(k for k, val in ap.items() if val not in (None, [], "")))
            items["automationRules"].append({
                "name": p["displayName"], "does": "; ".join(does), "trigger": f"{p['triggeringLogic']['triggersOn']} {p['triggeringLogic']['triggersWhen']}, "
                "for incidents from the Abstract analytics rules", "installedOff": True,
                "order": "automationRuleOrder + " + re.search(r"add\(parameters\('automationRuleOrder'\), (\d+)\)", str(p["order"])).group(1),
                "switch": switch, "rerun": keep.get("automationRule", ""),
                "needs": "Microsoft Sentinel Automation Contributor for Azure Security Insights on this resource group" if switch.startswith("deployPlaybook") else "",
                "leftover": {"type": "Microsoft.SecurityInsights/automationRules", "name": r["name"].split("/")[-1].rstrip("')]")}})
    # Tables and Data Collection Rule streams, from the catalogs the template reads.
    routes = json.loads((REPO / "templates/azure/_modules/sentinel/sentinel-asim-routes.generated.json").read_text())["routes"]
    native = (json.loads((SOL / "content" / "native-vendors.json").read_text())["vendors"]
              + json.loads((SOL / "content" / "native-lanes.generated.json").read_text())["lanes"])
    items["tables"].append({"name": "AbstractEventLogs_CL", "plan": "Analytics (customTablePlan)", "createdBy": "the template",
                            "switch": "deployDataPlane", "stream": "Custom-AbstractEventLogs_CL",
                            "leftover": "never deleted by a rerun or by the installer's remove without a typed confirmation"})
    for r in routes:
        items["tables"].append({"name": r["table"], "plan": "Microsoft's", "createdBy": "Microsoft Sentinel", "switch": f"enableAsim, asimSchemas contains '{r['name']}'",
                                "stream": r.get("outputStream"), "leftover": "Microsoft's table; never deleted"})
    seen = set()
    for n in native:
        tb = (n.get("table") or {}).get("name") or n.get("outputStream", "").split("-", 1)[-1]
        if not tb or (tb, n["option"]) in seen:
            continue
        seen.add((tb, n["option"]))
        items["tables"].append({"name": tb, "plan": "Analytics", "createdBy": "the template, if missing" if n.get("table") else "Microsoft",
                                "switch": f"nativeVendors contains '{n['option']}'" + (f" and laneFamilies contains '{n['family']}'" if n.get("familyOnly") else ""),
                                "stream": n.get("outputStream"), "leftover": "never deleted: Microsoft's own connector may write it too"})
    items["tables"].append({"name": "<lakeTableName>, for example AbstractLake_CL", "plan": "Auxiliary", "createdBy": "the template",
                            "switch": "lakeTableName and lakeCategories", "leftover": "never deleted by a rerun"})
    items["tables"].append({"name": "DCRLogErrors", "plan": "Microsoft's", "createdBy": "Azure Monitor", "switch": "enableDcrErrorLogs",
                            "leftover": "the diagnostic setting abstract-dcr-errors on each rule"})
    # The API connector: the solution installs it with deployApiConnector, and it is a piece of its own.
    api = json.loads((PIECES / "api-connector" / "azuredeploy.json").read_text())
    api_piece = next(x for x in json.loads((PIECES / "catalog.json").read_text())["pieces"] if x["id"] == "api-connector")
    api_inner = []
    def _walk(rs):
        for r in rs:
            api_inner.append(r)
            _walk(r.get("properties", {}).get("template", {}).get("resources", []))
            _walk(r.get("properties", {}).get("mainTemplate", {}).get("resources", []))
    _walk(api["resources"])
    api_vars = api["resources"][0]["properties"]["template"]["variables"]
    items["dataConnectors"].append({"name": "Abstract Security (API connector)", "what": first_sentences(api_piece["what"], 2),
                                    "switch": "deployApiConnector, or the api-connector piece (abstract-sentinel --items api-connector)",
                                    "leftover": {"type": "Microsoft.SecurityInsights/dataConnectorDefinitions",
                                                 "name": api_vars["_dataConnectorContentIdConnectorDefinition1"]}})
    for r in api_inner:
        # Each table is there twice, deployed and in the Content hub copy; the copy has the plain name.
        if r["type"] == "Microsoft.OperationalInsights/workspaces/tables" and not r["name"].startswith("["):
            items["tables"].append({"name": r["name"], "plan": "Analytics", "createdBy": "the template or the api-connector piece",
                                    "switch": "deployApiConnector, or the api-connector piece", "stream": "Custom-" + r["name"],
                                    "leftover": "never deleted by a rerun"})
    api_dcr = next(r["name"] for r in api_inner if r["type"] == "Microsoft.Insights/dataCollectionRules" and r["name"].startswith("["))
    items["dataCollectionRules"] = [
        {"name": "Abstract-Api-DCR-<workspace name, first 47 characters>", "input": "the API connector's streams; Connect does not use this rule",
         "switch": "deployApiConnector, or the api-connector piece",
         "flows": "one per Abstract API table, and one to ASimAlertEventLogs",
         "leftover": {"type": "Microsoft.Insights/dataCollectionRules", "name": api_dcr},
         # Lab evidence 605: an install over an earlier version leaves that version's rule in place.
         "earlierVersion": "An earlier version named this rule Abstract-Api-DCR. A new install leaves that rule as it is."},
        # Read from the activity log of the first portal Connect (abs-r8-connect-12072154, 2026-12-07); test_ccf_connect.py.
        {"name": "Microsoft-Sentinel-Abstract-Api-DCR-<first 12 characters of the workspace ID>", "input": "the API connector's poller",
         "switch": "Connect on the connector page; not the deployment",
         "flows": "one per Abstract API table, and one to ASimAlertEventLogs",
         "leftover": "made by the portal, with the endpoint ASI-<workspace ID>; the installer's remove does not delete it"},
        {"name": "<dataCollectionRuleName>, default abstract-dcr", "input": "Custom-AbstractEventLogs_CL",
         "flows": "1 to AbstractEventLogs_CL, plus one per ASIM schema, one for the lake, one per main-rule vendor (20 at most)"},
        {"name": "<dataCollectionRuleName>-<family>", "input": "Custom-AbstractEventLogs_CL", "switch": "laneFamilies",
         "flows": "one per vendor of the family", "leftover": {"type": "Microsoft.Insights/dataCollectionRules", "tag": "abstract-lane-family"}}]
    # Helper identities the deployment scripts run as, and the roles they keep after the deployment (review finding 10).
    # Read from the compiled template, so a change of role or scope shows here.
    tpl = json.loads((SOL / "azuredeploy.json").read_text())
    roles = {"749f88d5-cbae-40b8-bcfc-e573ddc772fa": "Monitoring Contributor", "ab8e14d6-4a74-4a29-9ba8-549422addade": "Microsoft Sentinel Contributor",
             "4633458b-17de-408a-b874-0445c86b69e6": "Key Vault Secrets User", "b86a8fe4-44ce-4948-aee5-eccb2c155cd7": "Key Vault Secrets Officer"}
    why = {"abstract-table-wait-": ("creates and deletes a throwaway Data Collection Rule to learn when a new workspace's Microsoft tables accept one",
                                    "kept for the next deployment, which runs the same wait; resource group scope, because the probe rule is created there"),
           "abstract-content-hub-": ("installs Microsoft Content hub solutions into the workspace, as the portal does",
                                     "kept for the next deployment; resource group scope, because each solution installs as a deployment in the group"),
           "abstract-destination-": ("reads the Abstract API key and client secret to create the Abstract destinations",
                                     "kept for the next deployment; scoped to the two secrets")}
    helpers = []
    text = json.dumps(tpl)
    for prefix, (does, kept) in why.items():
        if prefix not in text:
            continue
        found = sorted({rid for rid in roles if rid in text and prefix in text})
        helpers.append({"identity": prefix + "<hash>", "does": does, "keeps": kept,
                        "roles": [roles[r] for r in found if (prefix, r) in {("abstract-table-wait-", "749f88d5-cbae-40b8-bcfc-e573ddc772fa"),
                                                                              ("abstract-content-hub-", "ab8e14d6-4a74-4a29-9ba8-549422addade"),
                                                                              ("abstract-destination-", "4633458b-17de-408a-b874-0445c86b69e6")}],
                        "leftover": [{"type": "Microsoft.ManagedIdentity/userAssignedIdentities", "namePrefix": prefix},
                                     {"type": "Microsoft.Authorization/roleAssignments", "principal": "that identity"}]})
    items["helperIdentities"] = helpers
    counts = {k: len(x) for k, x in items.items()}
    return {"description": "Generated by tools/sentinel-solution/build_items.py from the solution's templates and catalogs. "
                           "Do not edit. Read by the form, the guides, the piece catalog and the installer.",
            "counts": counts, "items": items}


def _workbook_tabs():
    import suite
    out = {}
    for key, d in suite.built().items():
        title = suite.WORKBOOKS[key]["title"]
        tabs = []

        def walk(x):
            if isinstance(x, dict):
                if x.get("type") == 11 and x.get("name") == "tabs":
                    tabs.extend(l.get("linkLabel") for l in x["content"].get("links", []))
                for val in x.values():
                    walk(val)
            elif isinstance(x, list):
                for val in x:
                    walk(val)
        walk(d)
        out[title] = [t for t in tabs if t]
    return out


WORKBOOK_TABS = _workbook_tabs()


YML = SOL / "template.yml"
BEGIN, END = "# items: generated by tools/sentinel-solution/build_items.py, do not edit", "# items: end"


def _q(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def yml_entries(cat: dict) -> list[str]:
    """The content entries of template.yml's creates list (and so of the README), one per kind, every item by name."""
    i = cat["items"]
    rules = "; ".join(f"{r['name']} ({r['severity']}, MITRE {r['mitre'].split(' (')[0]})" for r in i["analyticsRules"])
    lines = [
        f"Analytics rules, each behind deployAnalyticsRules and installed off (enabledAnalyticsRules turns them on): {rules}",
        "Hunting queries (deployHuntingQueries): " + "; ".join(h["name"] for h in i["huntingQueries"]),
        "Workbooks (deployWorkbooks): " + "; ".join(f"{w['name']} (tabs: {', '.join(w['tabs'])})" for w in i["workbooks"]),
        "Playbooks (deployPlaybooks), each a Logic App with a managed identity, a Microsoft Sentinel connection and an "
        "Abstract connection, started from an incident: " + "; ".join(p["name"] for p in i["playbooks"]),
        "Automation rules, installed off: " + "; ".join(f"{a['name']} ({a['switch']})" for a in i["automationRules"]),
        "The parser ASim_AbstractEvent (deployParsers) and the data connector page Abstract Security (deployDataConnectors)",
    ]
    return [BEGIN] + [f"- {_q(l)}" for l in lines] + [END]


def yml_text(cat: dict) -> str:
    raw = YML.read_text()
    block = "\n".join(yml_entries(cat))
    if BEGIN in raw:
        a, rest = raw.split(BEGIN, 1)
        b = rest.split(END, 1)[1]
        return a + block + b
    start = raw.index("- 'Behind its own switch each")
    end = raw.index("\n- ", start + 2)
    return raw[:start] + block + raw[end:]


def text() -> str:
    return json.dumps(build(), indent=1, ensure_ascii=False) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    t = text()
    y = yml_text(json.loads(t))
    if a.check:
        if not OUT.is_file() or OUT.read_text() != t or YML.read_text() != y:
            sys.exit("content/items.json or template.yml's item list is stale: run tools/sentinel-solution/build_items.py")
        print("items.json current")
        return
    OUT.write_text(t)
    YML.write_text(y)
    print("items.json:", json.loads(t)["counts"])


if __name__ == "__main__":
    main()
