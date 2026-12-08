#!/usr/bin/env python3
"""Build content.json, the Sentinel content half of the Abstract Security for Microsoft Sentinel solution.

Inputs (read, never edited):
  ../azure-destination-sentinel-content-pack/mainTemplate.json  the content pack's live resources
  content/rules/*.kql (in the template folder)                    the analytic rule queries, rewritten to read
                                                                 tables directly (no workspace functions)

Output: content.json, an ARM template that main.bicep deploys as a module after the data plane. For every item it
deploys a contentTemplate (so Content hub lists it under the solution) and, behind a deploy* switch, the live
resource with metadata linking it to the solution (so one deployment leaves everything running).

Left out on purpose: the Insights & Detections API connector (its Logic App is not
part of this solution), and the Security Copilot plugin and agent (YAML that ARM cannot deploy).

Run from the repo root: python3 tools/sentinel-solution/build_content.py [--check]
"""
import argparse
import copy
import json
import re
import subprocess
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HERE = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"     # the template folder
PACK = HERE.parent / "azure-destination-sentinel-content-pack" / "mainTemplate.json"
OUT = HERE / "content" / "content.json"
WORKBOOK_DIR = Path(__file__).resolve().parent / "content" / "workbooks"
PRICES = REPO / "tools" / "sentinel_playbook" / "prices.json"
sys.path.insert(0, str(Path(__file__).resolve().parent / "playbooks"))
import build_playbooks  # noqa: E402  (round 3: the Abstract connector and the playbooks built on it)
import content_text as ct  # noqa: E402  (the words of each content item)
CONNECTOR_DEPLOYMENT = "abstract-playbook-connector"

PACKAGE_ID = "ffb59bbb-ab7c-5964-8c86-22d7b5df331b"        # same package id as the content pack: this supersedes it
SOLUTION_ID = "abstractsecurity.abstract-security-sentinel"
# Round 7: 4.2.0. Every item's text changed (help text rewrite), Verdict and Enrich changed, High or Critical is deduplicated
# and the playbook automation rules moved. The version is checked against content/ReleaseNotes.md (test_rerun_contract.py).
# Round 10: 4.2.1. Customer text only: the API connector's help, the Source coverage and Scenarios texts, the automation
# rule list, the High or Critical rule's comment, and the Verdict comment without an empty Recommended actions line.
VERSION = "4.2.1"
NAME = "Abstract Security for Microsoft Sentinel"
NS = uuid.UUID("6f0b6b8e-5d2a-4c1e-9a55-2f0c5e1b7a10")      # namespace for the new content ids
# One tabbed workbook (content/workbooks/hub.py) replaces Pipeline Overview, Value & ROI, Data Health and Cost by Table.
HUB_WB_ID = str(uuid.uuid5(NS, "workbook/abstract-sentinel"))
HUB_TITLE = "Abstract Security for Microsoft Sentinel"
# The workbook JSON is far longer than one ARM expression may be (24,576 characters), so it is a variable and the
# expression only fills in this deployment's workspace and subscription (the workbook's default Workspace).
sys.path.insert(0, str(WORKBOOK_DIR))
import hub as hub_workbook  # noqa: E402  (the workbook is split into variables under ARM's literal limit)
HUB_DATA = hub_workbook.HUB_DATA
import suite as wb_suite  # noqa: E402  (round 5: the four workbooks, each its own variable)
WB_VARS = {"operations": "wbOperations", "detection": "wbDetection", "cost": "wbCost", "assessment": "wbAssessment"}


def wb_id_expr(key):
    return f"resourceId('Microsoft.Insights/workbooks', guid(parameters('workspace'),'{wb_suite.WORKBOOKS[key]['id']}'))"


def wb_data(key):
    """serializedData: the workbook's variable with this deployment's workspace, subscription and the four workbooks' ids."""
    expr = f"variables('{WB_VARS[key]}')"
    expr = f"replace(replace({expr}, '__WORKSPACE_ID__', resourceId('Microsoft.OperationalInsights/workspaces', parameters('workspace'))), '__SUBSCRIPTION_ID__', subscription().subscriptionId)"
    for k, v in wb_suite.WORKBOOKS.items():
        expr = f"replace({expr}, '{v['placeholder']}', {wb_id_expr(k)})"
    return f"[{expr}]"


CCF_PULL = REPO / "tools" / "sentinel-ccf" / "pull" / "mainTemplate.json"
CONNECTOR_ID = "a05f654e-4beb-537f-bc76-a086be9a1df8"
CUSTOM_CONNECTOR_ID = str(uuid.uuid5(NS, "connector/abstract-security-api"))

DROP_CONNECTOR = "AbstractSecurityInsightsAPI"
FINDING_RULE_ID = str(uuid.uuid5(uuid.UUID("6f0b6b8e-5d2a-4c1e-9a55-2f0c5e1b7a10"), "rule/abstract-finding"))
RULE_QUERIES = {"c0543ccb-b53d-5e56-917f-9210def2c413": "high-or-critical-event.kql",
                "7918c399-841e-5466-ade1-8dc5ac08a6c5": "auth-failures-then-success.kql",
                FINDING_RULE_ID: "abstract-finding.kql"}
RULE_VARS = {"c0543ccb-b53d-5e56-917f-9210def2c413": "ruleHighOrCritical", "7918c399-841e-5466-ade1-8dc5ac08a6c5": "ruleAuthFailures",
             FINDING_RULE_ID: "ruleFinding"}
# The key each rule is turned on by, in main.bicep's enabledAnalyticsRules. The live rule's enabled flag comes from the
# deployment, so a later deployment keeps a rule on instead of putting it back to disabled.
RULE_KEYS = {"c0543ccb-b53d-5e56-917f-9210def2c413": "high-or-critical", "7918c399-841e-5466-ade1-8dc5ac08a6c5": "repeated-auth-failures",
             FINDING_RULE_ID: "finding"}
PLAYBOOK_AUTOMATION = {"e4f5a6b7-8293-5daf-1f2a-3b4c5d6e7f80", "f5a6b7c8-93a4-5eb0-2a3b-4c5d6e7f8091"}
TUNE_AUTOMATION_ID = "f5a6b7c8-93a4-5eb0-2a3b-4c5d6e7f8091"
FINDING_DETAILS = {"AbstractInsightId": "AbstractInsightId", "RuleName": "RuleName", "AttackTechniques": "AttackTechniques"}


def rule_ids_with_source_address(res):
    """The analytics rules whose alerts carry SrcIpAddr, the one input Tune at Source builds a filter from (round 7,
    Round 6's evidence 585: the Finding rule maps DvcIpAddr and no SrcIpAddr, so Tune could never tune its incidents)."""
    ids = []
    for r in res:
        if r["type"].endswith("alertRules"):
            cid = r["name"].split("/")[-1].rstrip("')]")
            details = {**r["properties"].get("customDetails", {}), **RULE_DETAILS.get(cid, {})}
            if "SrcIpAddr" in details:
                ids.append(cid)
    if "SrcIpAddr" in FINDING_DETAILS:
        ids.append(FINDING_RULE_ID)
    return ids
# Each automation rule's place after automationRuleOrder: label, then Verdict, then Tune at source.
AUTOMATION_ORDER_OFFSET = {"d3e4f5a6-7182-5c9d-0e1f-2a3b4c5d6e7f": 0, "e4f5a6b7-8293-5daf-1f2a-3b4c5d6e7f80": 1,
                           "f5a6b7c8-93a4-5eb0-2a3b-4c5d6e7f8091": 2}
AUTOMATION_ORDER_DEFAULT = 900
PLAYBOOK_AUTOMATION_RES: list = []   # filled by build(): the two playbook automation rules and their metadata
PLAYBOOK_AUTOMATION_OUT = HERE / "content" / "playbook-automation.json"

# Round 7: each rule may later carry a second output, a Microsoft Defender XDR custom detection (research M1, V2, M9; the
# next round). The model is ready for it: a variant per rule id, off (None) for every rule until it is built. A variant will
# hold {"query", "frequency", "entityMapping", "impactedAssets"}. Nothing reads a variant yet.
DEFENDER_VARIANTS: dict[str, dict | None] = {}

# Health rules (new content, built from the High or Critical rule like the finding rule). They watch the pipeline, not
# threats, so they stay out of RULE_QUERIES: the tag, Verdict and Tune-at-source automation rules never act on them.
# "prefix" puts the shared AbstractRows function (content/rules/_abstract-rows.kql) in front of the rule's KQL.
HEALTH_RULES = [
    {"id": str(uuid.uuid5(NS, "rule/abstract-data-stopped")), "key": "data-stopped", "var": "ruleDataStopped",
     "file": "data-stopped-arriving.kql", "prefix": True,
     "props": {"displayName": "Abstract Security - Data stopped arriving", "severity": "Medium", "queryPeriod": "P2D",
               "description": ct.rule_description("data-stopped"),
               "alertDetailsOverride": {"alertDisplayNameFormat": "Abstract data stopped arriving: {{Source}} in {{SourceTable}}",
                                        "alertDescriptionFormat": "No events from {{Source}} in {{SourceTable}} for {{QuietHours}} "
                                                                  "hours. Events in the two days before: see the Events detail."},
               "customDetails": {"Source": "Source", "SourceTable": "SourceTable", "Events": "Events", "QuietHours": "QuietHours"}}},
    {"id": str(uuid.uuid5(NS, "rule/abstract-new-source")), "key": "new-source", "var": "ruleNewSource",
     "file": "new-source-seen.kql", "prefix": True,
     "props": {"displayName": "Abstract Security - New source seen", "severity": "Informational", "queryPeriod": "P14D",
               "description": ct.rule_description("new-source"),
               "alertDetailsOverride": {"alertDisplayNameFormat": "New Abstract source: {{Source}}",
                                        "alertDescriptionFormat": "First events from {{Source}} in 14 days ({{Events}} in the last "
                                                                  "hour), stored in {{Tables}}."},
               "customDetails": {"Source": "Source", "Tables": "Tables", "Events": "Events"}}},
    {"id": str(uuid.uuid5(NS, "rule/abstract-ingestion-errors")), "key": "ingestion-errors", "var": "ruleIngestionErrors",
     "file": "ingestion-errors.kql", "prefix": False,
     "props": {"displayName": "Abstract Security - Ingestion errors", "severity": "Medium", "queryPeriod": "PT1H",
               "description": ct.rule_description("ingestion-errors"),
               "alertDetailsOverride": {"alertDisplayNameFormat": "Azure refused Abstract events: {{OperationName}} on {{DcrName}}",
                                        "alertDescriptionFormat": "{{Errors}} errors on {{InputStreamId}}. Example: {{SampleMessage}}"},
               "customDetails": {"DcrName": "DcrName", "InputStreamId": "InputStreamId", "Errors": "Errors"},
               "entityMappings": [{"entityType": "AzureResource",
                                   "fieldMappings": [{"identifier": "ResourceId", "columnName": "DcrResourceId"}]}]}},
]
RULE_VARS.update({r["id"]: r["var"] for r in HEALTH_RULES})
RULE_KEYS.update({r["id"]: r["key"] for r in HEALTH_RULES})


def rule_text(rule):
    """A health rule's KQL as deployed: the shared AbstractRows function first when the rule calls it."""
    body = (HERE / "content" / "rules" / rule["file"]).read_text()
    return ((HERE / "content" / "rules" / "_abstract-rows.kql").read_text() + "\n" + body) if rule["prefix"] else body

# The parser reads where the deployment stored events: main.bicep passes parserReadsAsim and parserNativeVendors.
PARSER_KQL = HERE / "content" / "parsers" / "ASim_AbstractEvent.kql"
PARSER_QUERY = ("[replace(replace(variables('parserQuery'), '__ABSTRACT_READ_ASIM__', if(parameters('parserReadsAsim'), 'true', 'false')), "
                "'__ABSTRACT_NATIVE_VENDORS__', string(parameters('parserNativeVendors')))]")

NATIVE_VENDORS = "__ABSTRACT_NATIVE_VENDORS__"


def native_expr(variable):
    """An ARM expression: the KQL in that variable, with the deployment's vendor-table list filled in."""
    return f"[replace(variables('{variable}'), '{NATIVE_VENDORS}', string(parameters('parserNativeVendors')))]"


def health_expr(variable):
    """Like native_expr, but with every enabled vendor lane: the health rules and the mapping query must see a vendor table
    even when the deployment also keeps the event in the Abstract or ASIM tables (parserNativeVendors is empty then)."""
    return f"[replace(variables('{variable}'), '{NATIVE_VENDORS}', string(parameters('enabledNativeVendors')))]"


# Tiles that counted only AbstractEventLogs_CL now read the parser, so events the store-once routes moved are counted.
TABLE_ONLY = re.compile(r"AbstractEventLogs_CL(\s*\|\s*extend AbstractEvent = iff\(isnotnull\(column_ifexists\('AbstractEvent', "
                        r"dynamic\(null\)\)\), column_ifexists\('AbstractEvent', dynamic\(null\)\), pack_all\(\)\), "
                        r"Message = tostring\(column_ifexists\('Message', ''\)\))?")


def read_parser(query):
    """Point one workbook or hunting query at ASim_AbstractEvent. Enrichment percentages stay per row that can carry them."""
    q = TABLE_ONLY.sub("ASim_AbstractEvent", query)
    if "RiskScored = countif" in q:
        q = (q.replace("summarize Total = count(),", "summarize Total = count(), Carried = countif(AbstractSourceTable == 'AbstractEventLogs_CL'),")
             .replace("100.0*RiskScored/Total", "100.0*RiskScored/max_of(Carried, 1)")
             .replace("100.0*Tagged/Total", "100.0*Tagged/max_of(Carried, 1)")
             .replace("project ['Events']=Total,", "project ['Events']=Total, ['Events with enrichment fields']=Carried,"))
    return q


ASIM_TABLES = ["ASimAuditEventLogs", "ASimAuthenticationEventLogs", "ASimDnsActivityLogs", "ASimFileEventLogs",
               "ASimNetworkSessionLogs", "ASimProcessEventLogs", "ASimRegistryEventLogs", "ASimWebSessionLogs"]
LANE_ASIM_TABLES = ["ASimAlertEventLogs", "ASimDhcpEventLogs", "ASimUserManagementActivityLogs"]
# The lane tables a lane family's own rule writes are read too (a family rule has no catch-all): Abstract rows in
# SecurityEvent (SourceSystem 'Abstract'), the FDR lane's ASim rows (no AbstractEventId), AWSVPCFlow and the Umbrella tables.
ABSTRACT_ROWS = ("union isfuzzy=true (AbstractEventLogs_CL | project TimeGenerated), "
                 f"(union isfuzzy=true {', '.join(ASIM_TABLES + LANE_ASIM_TABLES)} "
                 "| where isnotnull(AdditionalFields.AbstractEventId) or "
                 f"(tostring(dynamic({NATIVE_VENDORS})) contains 'crowdstrike-fdr-' and EventProduct == 'Falcon Data Replicator') "
                 "| project TimeGenerated), "
                 f"(OktaV2_CL | where set_has_element(dynamic({NATIVE_VENDORS}), 'okta') | project TimeGenerated), "
                 "(union isfuzzy=true CommonSecurityLog, Syslog | where CollectorHostName == 'Abstract' | project TimeGenerated), "
                 f"(SecurityEvent | where set_has_element(dynamic({NATIVE_VENDORS}), 'windows-securityevent') and SourceSystem == 'Abstract' | project TimeGenerated), "
                 f"(AWSCloudTrail | where set_has_element(dynamic({NATIVE_VENDORS}), 'aws-cloudtrail') | project TimeGenerated), "
                 f"(AWSVPCFlow | where set_has_element(dynamic({NATIVE_VENDORS}), 'aws-vpcflow') | project TimeGenerated), "
                 f"(CrowdStrikeHostsV2_CL | where set_has_element(dynamic({NATIVE_VENDORS}), 'crowdstrike-hosts') | project TimeGenerated), "
                 "(union isfuzzy=true CiscoUmbrellaWebTraffic_CL, CiscoUmbrellaDNS_CL, CiscoUmbrellaCloudFirewall_CL "
                 f"| where tostring(dynamic({NATIVE_VENDORS})) contains 'cisco-umbrella-' | project TimeGenerated)")

ABBREV = {"AnalyticsRule": "ar", "HuntingQuery": "hq", "Parser": "pr", "Workbook": "wb", "Playbook": "pl",
          "DataConnector": "dc", "LogicAppsCustomConnector": "lc"}

SWITCH = {"DataConnector": "deployDataConnectors", "Parser": "deployParsers", "AnalyticsRule": "deployAnalyticsRules",
          "HuntingQuery": "deployHuntingQueries", "Workbook": "deployWorkbooks", "Playbook": "deployPlaybooks"}


# The Key Vault token audience of the deployment's cloud (https://vault.azure.net in Azure public), for each playbook's
# managed-identity call that reads the Abstract API key.
KEYVAULT_AUDIENCE = "[concat('https://', substring(environment().suffixes.keyvaultDns, 1))]"


def place_playbook(template):
    """A content-pack playbook template placed by a `location` parameter (the solution's location) instead of
    resourceGroup().location, and with the deployment cloud's Key Vault audience instead of the public-cloud host."""
    def fix(obj):
        if isinstance(obj, dict):
            return {k: (KEYVAULT_AUDIENCE if k == "audience" and v == "https://vault.azure.net" else fix(v))
                    for k, v in obj.items()}
        if isinstance(obj, list):
            return [fix(v) for v in obj]
        if isinstance(obj, str):
            return obj.replace("resourceGroup().location", "parameters('location')")
        return obj
    template = copy.deepcopy(template)
    template["resources"] = fix(template["resources"])
    template["parameters"]["location"] = {"type": "string", "metadata": {"description": "Region of the playbook's Logic App and API connection."}}
    return template


# Custom details are alert properties. Microsoft's Incident resource carries none (IncidentAdditionalData has alertProductNames,
# alertsCount, bookmarksCount, commentsCount, providerIncidentUrl and tactics only:
# https://learn.microsoft.com/rest/api/securityinsights/incidents/get), so the pack's playbooks, which read
# additionalData.customDetails on the incident, always took their "not found" branch. The incident trigger carries each
# alert's custom details as a JSON string under Alerts[n].properties.additionalData['Custom Details'], one array of values
# per key, which is how Microsoft's own incident-trigger playbooks read them (Azure/Azure-Sentinel @045d23ee,
# Solutions/Vectra XDR/Playbooks/VectraAddTagToEntity/azuredeploy.json). The playbooks read the first alert's first value.
INCIDENT_DETAIL = re.compile(r"triggerBody\(\)\?\['object'\]\?\['properties'\]\?\['additionalData'\]\?\['customDetails'\]\?\['(\w+)'\]")
ALERT_DETAIL = ("first(coalesce(json(string(coalesce(first(coalesce(triggerBody()?['object']?['properties']?['Alerts'], createArray()))"
                "?['properties']?['additionalData']?['Custom Details'], '{{}}')))?['{0}'], createArray('')))")

# Custom details the pack's rules lack that a playbook reads: Tune at source builds its filter from SrcIpAddr, a column
# both rules already project (and map to the IP entity). The Finding rule has no source address (DvcIpAddr is the device).
RULE_DETAILS = {"c0543ccb-b53d-5e56-917f-9210def2c413": {"SrcIpAddr": "SrcIpAddr"},
                "7918c399-841e-5466-ade1-8dc5ac08a6c5": {"SrcIpAddr": "SrcIpAddr"}}


def alert_custom_details(obj):
    """A playbook with every incident-level custom-detail read turned into a read of the first alert's custom details."""
    if isinstance(obj, dict):
        return {k: alert_custom_details(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [alert_custom_details(v) for v in obj]
    if isinstance(obj, str):
        return INCIDENT_DETAIL.sub(lambda m: ALERT_DETAIL.format(m.group(1)), obj)
    return obj


# keyVaultMode None with keyVaultSecretUri empty, which the solution allows, gives the playbooks an empty secret URI, and
# every run failed at Get_Abstract_key ("Required property 'uri' expects a value but got null", lab 2026-12-01). Each
# playbook now reads the key and calls Abstract only inside an If on that URI; without it the run adds one incident comment
# that says the key is not configured and how to set it, and succeeds. With a URI the gated actions are the pack's own.
# Each playbook's display title (brand.json playbooks.*.title): the Content hub item and the incident comments use it;
# the Logic App keeps its resource name (Abstract-Enrich-Incident, ...).
PLAYBOOK_TITLES = {k: v["title"] for k, v in json.loads((REPO / "tools/sentinel-solution/brand/brand.json").read_text())["playbooks"].items()}
PLAYBOOK_SHORT = {k: v.removeprefix("Abstract Security - ") for k, v in PLAYBOOK_TITLES.items()}
KEY_GATE = {"not": {"equals": ["@coalesce(parameters('keyVaultSecretUri'), '')", ""]}}
KEY_HOWTO = ("To configure it, redeploy the solution with keyVaultMode Create or Existing and the Abstract API key, or set "
             "keyVaultSecretUri to the Key Vault secret that holds the key (with keyVaultMode None, or in this playbook: Logic "
             "app &gt; Parameters); the playbook's managed identity needs Key Vault Secrets User on that secret.")
KEY_SKIPPED = {
    "Abstract-Enrich-Incident": "so this incident was not enriched with Abstract events.",
    "Abstract-Verdict": "so no ASTRO verdict was requested for this incident.",
    "Abstract-Tune-At-Source": ("so no tuning filter was created in Abstract for this incident (classified "
                                "<b>@{outputs('Read_classification')}</b>)."),
}
# Where the gate goes: the top of the workflow, or inside the If whose true branch is the only path that calls Abstract.
# Tune at source runs on every close of an Abstract incident and needs the key only for a false or benign positive.
KEY_GATE_INSIDE = {"Abstract-Tune-At-Source": "Is_false_positive"}


def gate_on_key(template):
    """A playbook template whose Key Vault read and Abstract calls run only when keyVaultSecretUri is set."""
    template = copy.deepcopy(template)
    name = template["parameters"]["PlaybookName"]["defaultValue"]
    wf = next(x for x in template["resources"] if x["type"] == "Microsoft.Logic/workflows")
    top = wf["properties"]["definition"]["actions"]
    inside = KEY_GATE_INSIDE.get(name)
    if inside:
        key = top.pop("Get_Abstract_key")
        for a in top.values():          # the actions that waited for the key and need none run first now
            if "Get_Abstract_key" in a.get("runAfter", {}):
                a["runAfter"] = {}
        branch = top[inside]["actions"]
        for a in branch.values():       # the branch's first actions wait for the key inside the gate instead
            if not a.get("runAfter"):
                a["runAfter"] = {"Get_Abstract_key": ["Succeeded"]}
        gated = {"Get_Abstract_key": key, **branch}
    else:
        gated = top
    comment = {"type": "ApiConnection",
               "inputs": {"host": {"connection": {"name": "@parameters('$connections')['azuresentinel']['connectionId']"}},
                          "method": "post", "path": "/Incidents/Comment",
                          "body": {"incidentArmId": "@triggerBody()?['object']?['id']",
                                   "message": (f"<p><b>Abstract Security</b>: {PLAYBOOK_SHORT[name]} ran, but the Abstract API key is not "
                                               f"configured (the playbook's keyVaultSecretUri is empty), {KEY_SKIPPED[name]}</p>"
                                               f"<p>{KEY_HOWTO}</p>")}}}
    gate = {"Abstract_key_configured": {"type": "If", "expression": copy.deepcopy(KEY_GATE), "actions": gated,
                                        "else": {"actions": {"Comment_key_not_configured": comment}}, "runAfter": {}}}
    if inside:
        top[inside]["actions"] = gate
    else:
        wf["properties"]["definition"]["actions"] = gate
    return template


def walk(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v)


def esc(obj):
    """Escape a nested template for storage inside a contentTemplate: ARM evaluates every string that starts with '['
    in the outer deployment, so an inner expression is written '[[' and stays text until Content hub deploys it."""
    if isinstance(obj, dict):
        return {k: esc(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [esc(v) for v in obj]
    if isinstance(obj, str) and obj.startswith("[") and not obj.startswith("[["):
        return "[" + obj
    return obj


def product_id(kind, content_id):
    return (f"[concat(take(variables('solutionId'),50),'-','{ABBREV[kind]}','-', uniqueString(concat("
            f"variables('solutionId'),'-','{kind}','-','{content_id}','-','{VERSION}')))]")


def source_block():
    return {"kind": "Solution", "name": NAME, "sourceId": PACKAGE_ID}


def metadata(kind, content_id, parent_id, name_suffix, depends=None, condition=None):
    r = {"type": "Microsoft.OperationalInsights/workspaces/providers/metadata",
         "apiVersion": "2023-04-01-preview",
         "name": f"[concat(parameters('workspace'),'/Microsoft.SecurityInsights/{name_suffix}')]",
         "location": "[parameters('workspaceLocation')]",
         "properties": {"parentId": parent_id, "contentId": content_id, "kind": kind, "version": VERSION,
                        "source": source_block(),
                        "author": {"name": "Abstract Security", "email": "support@abstract.security"},
                        "support": {"name": "Abstract Security", "tier": "Partner", "link": "https://abstract.security"}}}
    if depends:
        r["dependsOn"] = depends
    if condition:
        r["condition"] = condition
    return r


def content_template(kind, content_id, display, inner_resources, inner_params=None, description="", inner_vars=None):
    return {"type": "Microsoft.OperationalInsights/workspaces/providers/contentTemplates",
            "apiVersion": "2023-04-01-preview",
            "name": f"[concat(parameters('workspace'),'/Microsoft.SecurityInsights/{ABBREV[kind]}-{content_id}')]",
            "location": "[parameters('workspaceLocation')]",
            "dependsOn": ["[extensionResourceId(resourceId('Microsoft.OperationalInsights/workspaces', "
                          f"parameters('workspace')), 'Microsoft.SecurityInsights/contentPackages', '{PACKAGE_ID}')]"],
            "properties": {"description": description or f"{display} ({kind}) from {NAME} {VERSION}",
                           "mainTemplate": {"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
                                            "contentVersion": VERSION, "parameters": inner_params or {},
                                            "variables": inner_vars or {}, "resources": inner_resources},
                           "packageKind": "Solution", "packageVersion": VERSION, "packageName": NAME,
                           "packageId": PACKAGE_ID, "contentSchemaVersion": "3.0.0", "contentId": content_id,
                           "contentKind": kind, "displayName": display, "contentProductId": product_id(kind, content_id),
                           "id": product_id(kind, content_id), "version": VERSION}}


def own_workbook(filename):
    """A workbook written in this repo (content/workbooks), with the price datatable filled from prices.json."""
    prices = json.loads(PRICES.read_text())
    rows = ", ".join(f'"{t.capitalize()}", {v["ingest_per_gb"]}' for t, v in prices["tiers"].items())
    text = (WORKBOOK_DIR / filename).read_text().replace(
        "__PRICE_ROWS__", json.dumps(rows)[1:-1]).replace("__RETRIEVED__", prices["retrieved_utc"][:10])
    return json.loads(text)


def rewrite_connector(res):
    res = copy.deepcopy(res)
    ui = res["properties"]["connectorUiConfig"]
    ui["logo"] = "[variables('logo')]"
    ui["title"] = "Abstract Security"
    ui["descriptionMarkdown"] = ct.CONNECTOR_MARKDOWN
    ui["graphQueriesTableName"] = "AbstractEventLogs_CL"
    ui["graphQueries"] = [{"metricName": "Abstract events received", "legend": "Abstract events (Abstract, ASIM and vendor tables)",
                           "baseQuery": native_expr("connectorBase")}]
    ui["dataTypes"] = [{"name": "AbstractEventLogs_CL", "lastDataReceivedQuery": native_expr("connectorLast")}]
    ui["connectivityCriteria"] = [{"type": "IsConnectedQuery", "value": [native_expr("connectorConnected")]}]
    ui["instructionSteps"] = [{"title": a, "description": b} for a, b in ct.CONNECTOR_STEPS]
    return res


# The content pack's own key storage: its Key Vault, the secret and the nested deployment that grants the playbooks their
# roles. The solution does the same in main.bicep (playbook-grants.bicep), so none of it is copied into content.json.
KEY_STORAGE_TYPES = {"Microsoft.KeyVault/vaults", "Microsoft.KeyVault/vaults/secrets"}
KEY_STORAGE_DEPLOYMENTS = {"abstract-playbook-grants"}


def is_key_storage(resource):
    return resource["type"] in KEY_STORAGE_TYPES or (
        resource["type"] == "Microsoft.Resources/deployments" and resource["name"] in KEY_STORAGE_DEPLOYMENTS)


def build():
    pack = json.loads(PACK.read_text())
    res = [r for r in pack["resources"] if not is_key_storage(r)]
    logo = pack["parameters"]["logoUrl"]["defaultValue"]
    package = next(r for r in res if r["type"].endswith("contentPackages"))
    by_parent = {}
    for r in res:
        if r["type"].endswith("/metadata"):
            by_parent[r["properties"]["contentId"]] = r

    out_res, templates, criteria, playbook_names = [], [], [], []
    PLAYBOOK_AUTOMATION_RES.clear()

    def add_item(kind, content_id, display, live, live_meta_name, parent_id, live_condition, ct_resources,
                 ct_params=None, ct_vars=None):
        templates.append(content_template(kind, content_id, display, ct_resources, ct_params, ct.template_description(kind, display), ct_vars))
        criteria.append({"kind": kind, "contentId": content_id, "version": VERSION})
        if live is not None:
            for x in live:
                x["condition"] = live_condition
                out_res.append(x)
            out_res.append(metadata(kind, content_id, parent_id, live_meta_name,
                                    depends=[parent_id] if parent_id.startswith("[resourceId") or parent_id.startswith("[extensionResourceId") else None,
                                    condition=live_condition))

    for r in res:
        t = r["type"]
        p = r.get("properties", {})
        if t.endswith("contentPackages") or t.endswith("/metadata"):
            continue
        if t.endswith("dataConnectorDefinitions"):
            if r["name"].endswith(DROP_CONNECTOR + "')]"):
                continue
            live = rewrite_connector(r)
            pid = ("[resourceId('Microsoft.OperationalInsights/workspaces/providers/dataConnectorDefinitions', "
                   "parameters('workspace'),'Microsoft.SecurityInsights','AbstractSecurityConnector')]")
            ct_live = copy.deepcopy(live)
            ct_live.pop("condition", None)
            add_item("DataConnector", CONNECTOR_ID, live["properties"]["connectorUiConfig"]["title"], [live],
                     f"DataConnector-{CONNECTOR_ID}", pid, "[parameters('deployDataConnectors')]",
                     [ct_live, metadata("DataConnector", CONNECTOR_ID, pid, f"DataConnector-{CONNECTOR_ID}")])
        elif t.endswith("savedSearches"):
            name = r["name"].split("/")[-1].rstrip("')]")
            meta = next(m for m in by_parent.values()
                        if m["name"].endswith(("Parser-" if p.get("category") == "ASIM" else "HuntingQuery-")
                                              + m["properties"]["contentId"] + "')]")
                        and name in json.dumps(m.get("dependsOn", [])) + json.dumps(m["properties"].get("parentId", "")))
            kind = meta["properties"]["kind"]
            cid = meta["properties"]["contentId"]
            pid = f"[resourceId('Microsoft.OperationalInsights/workspaces/savedSearches', parameters('workspace'), '{name}')]"
            r = copy.deepcopy(r)
            if kind == "Parser":
                r["properties"]["query"] = PARSER_QUERY
            if name == "Abstract_DailyValueSummary":
                # The pack counted insights from AbstractInsights_CL, a table only the separate Insights API poller
                # (tools/sentinel-ccf pull) creates; this solution counts the findings its asim-alert lane writes instead.
                r["properties"]["query"] = (HERE / "content" / "hunting" / "daily-value-summary.kql").read_text()
                r["properties"]["tags"] = [{"name": "description", "value": ct.HUNTING[name]}]
            r["properties"].update(ct.hunting_tags(name, r["properties"]))
            live = copy.deepcopy(r)
            add_item(kind, cid, p["displayName"], [live], f"{kind}-{cid}", pid,
                     f"[parameters('{SWITCH[kind]}')]", [copy.deepcopy(r), metadata(kind, cid, pid, f"{kind}-{cid}")])
        elif t.endswith("alertRules"):
            cid = r["name"].split("/")[-1].rstrip("')]")
            live = copy.deepcopy(r)
            live["properties"]["query"] = native_expr(RULE_VARS[cid])
            live["properties"]["customDetails"] = {**live["properties"].get("customDetails", {}), **RULE_DETAILS.get(cid, {})}
            live["properties"]["description"] = ct.rule_description(RULE_KEYS[cid])
            pid = (f"[resourceId('Microsoft.OperationalInsights/workspaces/providers/alertRules', parameters('workspace'),"
                   f" 'Microsoft.SecurityInsights', '{cid}')]")
            tmpl = {"type": "Microsoft.SecurityInsights/AlertRuleTemplates", "name": cid,
                    "apiVersion": "2023-02-01-preview", "kind": "Scheduled",
                    "location": "[parameters('workspaceLocation')]", "properties": copy.deepcopy(live["properties"])}
            tmpl["properties"]["enabled"] = False
            live["properties"]["enabled"] = f"[contains(parameters('enabledAnalyticsRules'), '{RULE_KEYS[cid]}')]"
            # Not set: alertRuleTemplateName and templateVersion (research M4/P11). Measured in the lab (evidence 560-u2):
            # Azure refuses them on a rule an earlier version created ("already exists and was not created by a template.
            # Cannot add an  property to an existing rule"), so every upgrade would fail. The rule templates carry the version.
            add_item("AnalyticsRule", cid, p["displayName"], [live], f"AnalyticsRule-{cid}", pid,
                     "[parameters('deployAnalyticsRules')]",
                     [tmpl, metadata("AnalyticsRule", cid,
                                     f"[resourceId('Microsoft.SecurityInsights/AlertRuleTemplates', '{cid}')]",
                                     f"AnalyticsRule-{cid}")])
        elif t == "Microsoft.Insights/workbooks":
            continue      # the pack's Pipeline Overview and Value & ROI: replaced by the tabbed workbook below
        elif t == "Microsoft.Resources/deployments":
            meta = next(m for m in by_parent.values() if m["properties"]["kind"] == "Playbook"
                        and r["name"] in json.dumps(m))
            cid = meta["properties"]["contentId"]
            r = copy.deepcopy(r)
            p = r["properties"]
            # Round 3: the pack's HTTP playbooks are replaced by the ones built on the Abstract connector
            # (playbooks/build_playbooks.py). main.bicep passes the secret URI it chose as keyVaultSecretUri.
            name = p["parameters"]["PlaybookName"]["value"]
            p["template"] = ct.describe_playbook(build_playbooks.playbook_template(name))
            p["parameters"] = {"PlaybookName": {"value": name},
                               "abstractVendorAccountId": {"value": "[parameters('abstractVendorAccountId')]"},
                               "keyVaultSecretUri": {"value": "[parameters('keyVaultSecretUri')]"},
                               **{k: {"value": f"[parameters('{k}')]"} for k in build_playbooks.PLAYBOOKS[name]["extra"]},
                               "location": {"value": "[parameters('location')]"},
                               "abstractApiKey": {"value": "[parameters('abstractApiKey')]"},
                               # Review finding 1.2: per playbook, so one playbook's connection never decides another's.
                               "keepAbstractConnection": {"value": f"[or(parameters('keepAbstractConnections'), "
                                                                   f"contains(parameters('keepAbstractConnectionsFor'), '{name}'))]"}}
            inner = copy.deepcopy(p["template"])
            pb_name = inner["parameters"]["PlaybookName"]["defaultValue"]
            pid = f"[resourceId('Microsoft.Logic/workflows', '{pb_name}')]"
            live = copy.deepcopy(r)
            live["dependsOn"] = [f"[resourceId('Microsoft.Resources/deployments', '{CONNECTOR_DEPLOYMENT}')]"]
            # Content hub copy: the playbook's own template, escaped, with the deployment's values as defaults.
            ct_params = esc(inner["parameters"])
            for k, v in p["parameters"].items():
                if k in ("abstractApiKey", "keepAbstractConnection"):
                    continue
                if k in ct_params and "value" in v:
                    ct_params[k]["defaultValue"] = v["value"]
            ct_params["workspace"] = {"type": "string", "defaultValue": "[parameters('workspace')]"}
            pb_meta = esc(metadata("Playbook", cid, "[resourceId('Microsoft.Logic/workflows', parameters('PlaybookName'))]",
                                   f"Playbook-{cid}"))
            pb_meta["location"] = "[[parameters('location')]"
            playbook_names.append(pb_name)
            add_item("Playbook", cid, PLAYBOOK_TITLES[pb_name], [live], f"Playbook-{cid}", pid,
                     "[parameters('deployPlaybooks')]", esc(inner["resources"]) + [pb_meta], ct_params,
                     esc(inner.get("variables", {})))
            # the live metadata must wait for the nested deployment, not just the workflow id
            out_res[-1]["dependsOn"] = [f"[resourceId('Microsoft.Resources/deployments', '{r['name']}')]"]
        elif t.endswith("automationRules"):
            cid = r["name"].split("/")[-1].rstrip("')]")
            live = copy.deepcopy(r)
            # Round 7: our automation rules run after the customer's (research P3: Microsoft does not check for duplicate
            # orders, and equal orders run in random order). The order is a parameter, the base for the label rule.
            live["properties"]["order"] = f"[add(parameters('automationRuleOrder'), {AUTOMATION_ORDER_OFFSET[cid]})]"
            if cid in PLAYBOOK_AUTOMATION:
                # Round 7 (lab evidence 550): these two rules need Microsoft Sentinel Automation Contributor for Azure
                # Security Insights. In content.json their failure stopped the playbooks' grants and keys. They now live in
                # their own template, playbook-automation.json, which main.bicep deploys after the playbooks are ready.
                live["condition"] = "[parameters('deployPlaybookAutomationRules')]"
                live.pop("dependsOn", None)
            else:
                live["condition"] = "[parameters('deployAutomationRules')]"
                live["dependsOn"] = live.get("dependsOn", []) + [
                    f"[resourceId('Microsoft.OperationalInsights/workspaces/providers/alertRules', parameters('workspace'), "
                    f"'Microsoft.SecurityInsights', '{rid}')]" for rid in RULE_QUERIES]
            # Incidents from the finding rule are Abstract incidents too. Tune at source covers only the rules whose alerts
            # carry a source address, read from the rules themselves so the list cannot drift.
            def rule_ref(rid):
                return ("[resourceId('Microsoft.OperationalInsights/workspaces/providers/alertRules', parameters('workspace'), "
                        f"'Microsoft.SecurityInsights', '{rid}')]")
            for cond in live["properties"].get("triggeringLogic", {}).get("conditions", []):
                cp = cond.get("conditionProperties", {})
                if cp.get("propertyName") == "IncidentRelatedAnalyticRuleIds":
                    if cid == TUNE_AUTOMATION_ID:
                        cp["propertyValues"] = [rule_ref(rid) for rid in rule_ids_with_source_address(res)]
                    else:
                        cp["propertyValues"] = cp["propertyValues"] + [rule_ref(FINDING_RULE_ID)]
            live["properties"]["triggeringLogic"]["isEnabled"] = "[parameters('enableAutomationRules')]"
            target = PLAYBOOK_AUTOMATION_RES if cid in PLAYBOOK_AUTOMATION else out_res
            target.append(live)
            if cid in PLAYBOOK_AUTOMATION:
                # A copy content.json never deploys (condition false), with the default order written out, for the
                # installer's catalog: cli/build_cli.py reads the playbook automation rules from content.json. Round 6
                # owns that reader; once it reads playbook-automation.json this copy can go.
                legacy = copy.deepcopy(live)
                legacy["condition"] = "[equals(1, 0)]"
                legacy["comments"] = ("Not deployed. The live copy is in playbook-automation.json; this one is read by the "
                                      "installer's catalog builder.")
                legacy["properties"]["order"] = AUTOMATION_ORDER_DEFAULT + AUTOMATION_ORDER_OFFSET[cid]
                out_res.append(legacy)
            pid = (f"[resourceId('Microsoft.OperationalInsights/workspaces/providers/automationRules', "
                   f"parameters('workspace'), 'Microsoft.SecurityInsights', '{cid}')]")
            target.append(metadata("AutomationRule", cid, pid, f"AutomationRule-{cid}", depends=[pid],
                                   condition=live["condition"]))
        else:
            raise SystemExit(f"unhandled resource type {t}")

    # The Abstract API custom connector the playbooks call (round 3), deployed before them behind deployPlaybooks.
    conn_tmpl = ct.describe_custom_connector(build_playbooks.connector_template())
    conn = {"type": "Microsoft.Resources/deployments", "apiVersion": "2021-04-01", "name": CONNECTOR_DEPLOYMENT,
            "properties": {"mode": "Incremental", "expressionEvaluationOptions": {"scope": "inner"},
                           "template": conn_tmpl,
                           "parameters": {"location": {"value": "[parameters('location')]"},
                                          "abstractBaseUrl": {"value": "[parameters('abstractBaseUrl')]"}}}}
    conn_pid = f"[resourceId('Microsoft.Web/customApis', '{build_playbooks.CONNECTOR_NAME}')]"
    conn_ct_params = esc(conn_tmpl["parameters"])
    conn_ct_params["location"] = {"type": "string", "defaultValue": "[parameters('location')]"}
    conn_ct_params["abstractBaseUrl"]["defaultValue"] = "[parameters('abstractBaseUrl')]"
    conn_ct_params["workspace"] = {"type": "string", "defaultValue": "[parameters('workspace')]"}
    conn_meta = esc(metadata("LogicAppsCustomConnector", CUSTOM_CONNECTOR_ID,
                             "[resourceId('Microsoft.Web/customApis', parameters('connectorName'))]",
                             f"LogicAppsCustomConnector-{CUSTOM_CONNECTOR_ID}"))
    add_item("LogicAppsCustomConnector", CUSTOM_CONNECTOR_ID, "Abstract Security API connector", [conn],
             f"LogicAppsCustomConnector-{CUSTOM_CONNECTOR_ID}", conn_pid, "[parameters('deployPlaybooks')]",
             esc(conn_tmpl["resources"]) + [conn_meta], conn_ct_params)
    out_res[-1]["dependsOn"] = [f"[resourceId('Microsoft.Resources/deployments', '{CONNECTOR_DEPLOYMENT}')]"]

    # The companion rule for Abstract findings in ASimAlertEventLogs (new content, built from the High or Critical rule).
    base = next(r for r in res if r["type"].endswith("alertRules") and "c0543ccb-b53d-5e56-917f-9210def2c413" in r["name"])
    fr = copy.deepcopy(base)
    fr["name"] = base["name"].replace("c0543ccb-b53d-5e56-917f-9210def2c413", FINDING_RULE_ID)
    fp = fr["properties"]
    fp.update({"displayName": "Abstract Security - Finding", "severity": "Medium", "enabled": False,
               "description": ct.rule_description("finding"),
               "query": native_expr("ruleFinding"), "tactics": [],
               "alertDetailsOverride": {"alertDisplayNameFormat": "Abstract finding: {{AlertName}}",
                                        "alertDescriptionFormat": "{{AlertDescription}}", "alertSeverityColumnName": "EventSeverity"},
               "customDetails": dict(FINDING_DETAILS),
               "entityMappings": [{"entityType": "Account", "fieldMappings": [{"identifier": "Name", "columnName": "Username"}]},
                                  {"entityType": "Host", "fieldMappings": [{"identifier": "HostName", "columnName": "DvcHostname"}]},
                                  {"entityType": "IP", "fieldMappings": [{"identifier": "Address", "columnName": "DvcIpAddr"}]}]})
    fp["incidentConfiguration"]["groupingConfiguration"]["groupByEntities"] = ["Account", "Host"]
    fpid = (f"[resourceId('Microsoft.OperationalInsights/workspaces/providers/alertRules', parameters('workspace'),"
            f" 'Microsoft.SecurityInsights', '{FINDING_RULE_ID}')]")
    ftmpl = {"type": "Microsoft.SecurityInsights/AlertRuleTemplates", "name": FINDING_RULE_ID, "apiVersion": "2023-02-01-preview",
             "kind": "Scheduled", "location": "[parameters('workspaceLocation')]", "properties": copy.deepcopy(fp)}
    fr_live = copy.deepcopy(fr)
    fr_live["properties"]["enabled"] = f"[contains(parameters('enabledAnalyticsRules'), '{RULE_KEYS[FINDING_RULE_ID]}')]"
    add_item("AnalyticsRule", FINDING_RULE_ID, fp["displayName"], [fr_live], f"AnalyticsRule-{FINDING_RULE_ID}", fpid,
             "[parameters('deployAnalyticsRules')]",
             [ftmpl, metadata("AnalyticsRule", FINDING_RULE_ID, f"[resourceId('Microsoft.SecurityInsights/AlertRuleTemplates', '{FINDING_RULE_ID}')]",
                              f"AnalyticsRule-{FINDING_RULE_ID}")])

    # The health rules, built from the same base rule.
    for hr in HEALTH_RULES:
        rr = copy.deepcopy(base)
        rr["name"] = base["name"].replace("c0543ccb-b53d-5e56-917f-9210def2c413", hr["id"])
        rp = rr["properties"]
        rp.update({"enabled": False, "query": health_expr(hr["var"]), "tactics": [], "entityMappings": [],
                   "queryFrequency": "PT1H", "triggerOperator": "GreaterThan", "triggerThreshold": 0, **copy.deepcopy(hr["props"])})
        if not rp["entityMappings"]:
            del rp["entityMappings"]
        rp["incidentConfiguration"]["groupingConfiguration"] = {
            "enabled": False, "reopenClosedIncident": False, "lookbackDuration": "PT5H", "matchingMethod": "AllEntities",
            "groupByEntities": [], "groupByAlertDetails": [], "groupByCustomDetails": []}
        hpid = (f"[resourceId('Microsoft.OperationalInsights/workspaces/providers/alertRules', parameters('workspace'),"
                f" 'Microsoft.SecurityInsights', '{hr['id']}')]")
        htmpl = {"type": "Microsoft.SecurityInsights/AlertRuleTemplates", "name": hr["id"], "apiVersion": "2023-02-01-preview",
                 "kind": "Scheduled", "location": "[parameters('workspaceLocation')]", "properties": copy.deepcopy(rp)}
        hr_live = copy.deepcopy(rr)
        hr_live["properties"]["enabled"] = f"[contains(parameters('enabledAnalyticsRules'), '{hr['key']}')]"
        add_item("AnalyticsRule", hr["id"], rp["displayName"], [hr_live], f"AnalyticsRule-{hr['id']}", hpid,
                 "[parameters('deployAnalyticsRules')]",
                 [htmpl, metadata("AnalyticsRule", hr["id"], f"[resourceId('Microsoft.SecurityInsights/AlertRuleTemplates', '{hr['id']}')]",
                                  f"AnalyticsRule-{hr['id']}")])

    # Hunting query: sources stored only in the Abstract table (a mapping check; a rule cannot know which routes a customer
    # chose, so this is a query someone runs, not an alert).
    hq_id = str(uuid.uuid5(NS, "hunting/abstract-sources-only-in-abstract-table"))
    hq_name = "Abstract_SourcesOnlyInAbstractTable"
    hq = {"type": "Microsoft.OperationalInsights/workspaces/savedSearches", "apiVersion": "2022-10-01",
          "name": f"[concat(parameters('workspace'),'/{hq_name}')]",
          "dependsOn": ["[resourceId('Microsoft.OperationalInsights/workspaces/savedSearches', parameters('workspace'),'ASim_AbstractEvent')]"],
          "properties": {"etag": "*", "displayName": "Abstract Security - Sources stored only in the Abstract table",
                         "category": "Hunting Queries", "version": 2,
                         "query": health_expr("huntTableOnly"),
                         "tags": [{"name": "description",
                                   "value": ct.tag_value(ct.HUNTING[hq_name])}]}}
    hq_pid = f"[resourceId('Microsoft.OperationalInsights/workspaces/savedSearches', parameters('workspace'), '{hq_name}')]"
    add_item("HuntingQuery", hq_id, hq["properties"]["displayName"], [copy.deepcopy(hq)], f"HuntingQuery-{hq_id}", hq_pid,
             "[parameters('deployHuntingQueries')]", [copy.deepcopy(hq), metadata("HuntingQuery", hq_id, hq_pid, f"HuntingQuery-{hq_id}")])

    # The four workbooks (round 5), behind deployWorkbooks. Operations keeps the tabbed workbook's content id and
    # resource name, so an existing deployment updates that workbook in place instead of leaving it beside the new ones.
    for key, w in wb_suite.WORKBOOKS.items():
        w_res = {"type": "Microsoft.Insights/workbooks", "apiVersion": "2022-04-01",
                 "name": f"[guid(parameters('workspace'),'{w['id']}')]",
                 "location": "[parameters('workspaceLocation')]", "kind": "shared",
                 "properties": {"displayName": w["title"], "serializedData": wb_data(key), "version": "1.0", "category": "sentinel",
                                "sourceId": "[resourceId('Microsoft.OperationalInsights/workspaces', parameters('workspace'))]"}}
        w_pid = f"[{wb_id_expr(key)}]"
        add_item("Workbook", w["id"], w["title"], [copy.deepcopy(w_res)], f"Workbook-{w['id']}", w_pid, "[parameters('deployWorkbooks')]",
                 [w_res, metadata("Workbook", w["id"], w_pid, f"Workbook-{w['id']}")])

    # The Abstract API connector (CCF RestApiPoller), behind deployApiConnector: the package tools/sentinel-ccf/build.py
    # writes, deployed as it is (its own inner-scope template, so its escaped [[ expressions stay for Content hub).
    pull = json.loads(CCF_PULL.read_text())
    out_res.append({"type": "Microsoft.Resources/deployments", "apiVersion": "2022-09-01", "name": "abstract-api-connector",
                    "condition": "[parameters('deployApiConnector')]",
                    "properties": {"mode": "Incremental", "expressionEvaluationOptions": {"scope": "inner"},
                                   "parameters": {"workspace": {"value": "[parameters('workspace')]"},
                                                  "workspace-location": {"value": "[parameters('workspaceLocation')]"}},
                                   "template": pull}})

    # The package record.
    pkg = copy.deepcopy(package)
    # 2023-04-01-preview drops descriptionHtml on write, so Content hub showed an empty Description (measured
    # 2026-11-08); 2024-09-01 stores it.
    pkg["apiVersion"] = "2024-09-01"
    pp = pkg["properties"]
    pp.update({"version": VERSION, "displayName": NAME, "publisherDisplayName": "Abstract Security",
               "contentProductId": f"[concat(take(variables('solutionId'),50),'-','sl','-', uniqueString(concat(variables('solutionId'),'-','Solution','-','{PACKAGE_ID}','-','{VERSION}')))]",
               "id": f"[concat(take(variables('solutionId'),50),'-','sl','-', uniqueString(concat(variables('solutionId'),'-','Solution','-','{PACKAGE_ID}','-','{VERSION}')))]",
               "descriptionHtml": ct.PACKAGE_HTML,
               "dependencies": {"operator": "AND", "criteria": criteria}})
    pkg["properties"] = pp

    template = {
        "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
        "contentVersion": "1.0.0.0",
        "metadata": {"description": f"{NAME} content. Generated by scripts/build_content.py; do not edit."},
        "parameters": {
            "workspace": {"type": "string"},
            "workspaceLocation": {"type": "string"},
            "location": {"type": "string"},
            "abstractBaseUrl": ct.with_description(copy.deepcopy(pack["parameters"]["abstractBaseUrl"]), "abstractBaseUrl"),
            "abstractVendorAccountId": ct.with_description(copy.deepcopy(pack["parameters"]["abstractVendorAccountId"]), "abstractVendorAccountId"),
            "keyVaultSecretUri": ct.with_description(copy.deepcopy(pack["parameters"]["keyVaultSecretUri"]), "keyVaultSecretUri"),
            "lookbackHours": ct.with_description(copy.deepcopy(pack["parameters"]["lookbackHours"]), "lookbackHours"),
            "verdictConfidenceThreshold": {"type": "int", "defaultValue": 80, "minValue": 1, "maxValue": 100},
            "verdictCloseBenign": {"type": "bool", "defaultValue": False},
            **{s: {"type": "bool", "defaultValue": True} for s in
               ["deployDataConnectors", "deployParsers", "deployAnalyticsRules", "deployHuntingQueries",
                "deployWorkbooks", "deployPlaybooks", "deployAutomationRules", "deployApiConnector"]},
            "enabledAnalyticsRules": {"type": "array", "defaultValue": []},
            "automationRuleOrder": {"type": "int", "defaultValue": AUTOMATION_ORDER_DEFAULT, "minValue": 1, "maxValue": 998},
            "abstractApiKey": {"type": "securestring", "defaultValue": ""},
            "keepAbstractConnections": {"type": "bool", "defaultValue": False},
            "keepAbstractConnectionsFor": {"type": "array", "defaultValue": []},
            "enableAutomationRules": {"type": "bool", "defaultValue": False},
            "parserReadsAsim": {"type": "bool", "defaultValue": False},
            "parserNativeVendors": {"type": "array", "defaultValue": []},
            "enabledNativeVendors": {"type": "array", "defaultValue": []},
        },
        "variables": {"solutionId": SOLUTION_ID, "logo": logo, "parserQuery": PARSER_KQL.read_text(),
                      **{WB_VARS[k]: hub_workbook.workbook_variables(hub_workbook.compact(d))["hubWorkbook"] for k, d in wb_suite.built().items()},
                      "connectorBase": ABSTRACT_ROWS,
                      "connectorLast": ABSTRACT_ROWS + "\n| summarize Time = max(TimeGenerated)\n| where isnotempty(Time)",
                      "connectorConnected": ABSTRACT_ROWS + "\n| where TimeGenerated > ago(7d)\n| summarize LastLogReceived = max(TimeGenerated)"
                                                             "\n| project IsConnected = LastLogReceived > ago(3d)",
                      **{v: (HERE / "content" / "rules" / RULE_QUERIES[c]).read_text() for c, v in RULE_VARS.items() if c in RULE_QUERIES},
                      **{hr["var"]: rule_text(hr) for hr in HEALTH_RULES},
                      "huntTableOnly": (HERE / "content" / "rules" / "_abstract-rows.kql").read_text() + "\n"
                                       + (HERE / "content" / "hunting" / "sources-only-in-abstract-table.kql").read_text()},
        "resources": [pkg] + templates + out_res,
        "outputs": {"contentTemplateCount": {"type": "int", "value": len(templates)},
                    "packageId": {"type": "string", "value": PACKAGE_ID},
                    # Each playbook's system-assigned identity, for main.bicep's role grants. if() evaluates only the branch
                    # its start-time condition picks, so with deployPlaybooks false no playbook is referenced.
                    "playbookPrincipalIds": {"type": "array", "value": playbook_principals(playbook_names)}},
    }
    return json.dumps(template, indent=2) + "\n"


def playbook_automation_template():
    """playbook-automation.json: the automation rules that run Verdict and Tune at source, deployed by main.bicep after the
    playbooks, their grants and their keys, so a missing Sentinel automation role fails these rules and nothing else."""
    if not PLAYBOOK_AUTOMATION_RES:
        build()
    template = {
        "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
        "contentVersion": "1.0.0.0",
        "metadata": {"description": f"{NAME}: the automation rules that run the Verdict and Tune at source playbooks. "
                                    "Generated by build_content.py; do not edit."},
        "parameters": {
            "workspace": {"type": "string"},
            "workspaceLocation": {"type": "string"},
            "deployPlaybookAutomationRules": {"type": "bool", "defaultValue": True},
            "enableAutomationRules": {"type": "bool", "defaultValue": False},
            "automationRuleOrder": {"type": "int", "defaultValue": AUTOMATION_ORDER_DEFAULT, "minValue": 1, "maxValue": 998},
        },
        "variables": {},
        "resources": copy.deepcopy(PLAYBOOK_AUTOMATION_RES),
    }
    return json.dumps(template, indent=2) + "\n"


def playbook_principals(names):
    """[{name, principalId}] for each playbook, empty when deployPlaybooks is false."""
    # Read from each playbook deployment's own output, not from the Logic App: a reference() to a resource outside this
    # template carries no dependency, and ARM read the Logic Apps before their deployments ran (ResourceNotFound, lab
    # evidence 214). A deployment in this template is a dependency.
    rows = ", ".join(f"createObject('name', '{n}', 'principalId', reference(resourceId('Microsoft.Resources/deployments', "
                     f"'{build_playbooks.PLAYBOOKS[n]['deployment']}'), '2021-04-01').outputs.principalId.value)" for n in names)
    return f"[if(parameters('deployPlaybooks'), createArray({rows}), createArray())]"


def _brand_text(text):
    sys.path.insert(0, str(REPO / "tools/sentinel-solution/brand"))
    import apply_brand
    return apply_brand.brand_text(text, template=HERE.name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="exit 1 if content.json is stale")
    a = ap.parse_args()
    text = _brand_text(build())
    auto = _brand_text(playbook_automation_template())
    if a.check:
        if not OUT.is_file() or OUT.read_text() != text or not PLAYBOOK_AUTOMATION_OUT.is_file() \
                or PLAYBOOK_AUTOMATION_OUT.read_text() != auto:
            print("content/content.json or playbook-automation.json is stale: run tools/sentinel-solution/build_content.py",
                  file=sys.stderr)
            sys.exit(1)
        print("content.json current")
        return
    OUT.write_text(text)
    PLAYBOOK_AUTOMATION_OUT.write_text(auto)
    t = json.loads(text)
    print(f"content.json: {len(t['resources'])} resources, "
          f"{sum(r['type'].endswith('contentTemplates') for r in t['resources'])} contentTemplates")


if __name__ == "__main__":
    main()
