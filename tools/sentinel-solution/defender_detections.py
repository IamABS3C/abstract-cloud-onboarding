"""Four of the six analytics rules as Microsoft Defender XDR custom detections: one optional template, PREVIEW, not proven live.

pieces/build_pieces.py writes the result to templates/azure/_pieces/azure-destination-sentinel-solution/defender-detections/.
The solution's own template, form, Terraform and content never read this module (test_defender_detections_r10.py).

One source: every detection is made from the rule's own resource in content/content.json. The query is that rule's query
expression over that rule's variable; the severity, entities, custom details, title and MITRE mapping are the rule's. What
this file adds is in VARIANTS, and is limited to what Defender needs and the rule does not have.

Route: the Microsoft Security Bicep extension (Microsoft.Security/detectionRules@2026-06-01-preview), in the shape Microsoft's
own Okta package ships (Azure/Azure-Sentinel @37f1b58a, Solutions/Okta Single Sign-On/Package/mainTemplate.json): an
inner-scope nested deployment with language version 2.0 for each detection, so the outer template stays an ordinary one.
Left out on purpose: contentProvenance, which the published extension types do not have, and the Content hub registration
(contentTemplates of kind CustomDetection), whose provider support Microsoft's V3.1 packaging README calls unverified.

Sources, read 2026-12-07:
  https://learn.microsoft.com/azure/sentinel/ci-cd-custom-content#deploy-custom-detection-rules-as-code-preview
  https://learn.microsoft.com/defender-xdr/custom-detection-rules
  https://learn.microsoft.com/azure/sentinel/transition-custom-detections
  https://learn.microsoft.com/azure/sentinel/microsoft-sentinel-defender-portal
  https://learn.microsoft.com/graph/api/security-rulesroot-post-detectionrules?view=graph-rest-1.0
  mcr.microsoft.com/bicep/extensions/microsoftsecurity:v1.0.4 (the extension's published types)
"""
from __future__ import annotations

import copy
import re

import content_text as ct

ID = "defender-detections"
LABEL = "Defender XDR custom detections (PREVIEW)"
SCHEMA = "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#"
TYPE = "Microsoft.Security/detectionRules@2026-06-01-preview"

# By the rule's enabledAnalyticsRules key. eventTime: the query column that holds the event's time when the query returns no
# TimeGenerated. Without Timestamp or TimeGenerated, Defender dates the alert by its lookback window, not by the event.
VARIANTS: dict[str, dict] = {
    "high-or-critical": {},
    "repeated-auth-failures": {"eventTime": "SuccessTime"},
    "finding": {},
    "ingestion-errors": {"eventTime": "LastError"},
}
_HISTORY = ("an hourly detection reads 4 hours, and neither the extension nor Microsoft Graph v1.0 can set the lookback (Graph beta "
            "can). It also has no user, device, address or resource to map, and Defender requires an entity mapping.")
NOT_EXPRESSIBLE: dict[str, str] = {
    "data-stopped": "It compares the last 3 hours with two days of history every hour; " + _HISTORY,
    "new-source": "It compares the last hour with 14 days of history every hour; " + _HISTORY,
}

# Sentinel entity type and identifier: the extension's collection and column property (its published types).
ENTITY = {("IP", "Address"): ("ips", "addressColumn"), ("Account", "Name"): ("accounts", "nameColumn"),
          ("Host", "HostName"): ("hosts", "nameColumn"), ("AzureResource", "ResourceId"): ("azureResources", "resourceIdColumn")}

# ------------------------------------------------------------------------------------------------------------------ words
NEEDS = ("Microsoft 365 E5, or another licence that includes Microsoft Defender XDR. The Microsoft Sentinel workspace connected to the "
         "Microsoft Defender portal as the primary workspace. To deploy: Contributor on the resource group, Microsoft Sentinel "
         "Contributor on the workspace, and Security Administrator in Microsoft Entra ID, or Detection tuning (Manage) in Defender. "
         "An administrator may also have to consent to the Microsoft Graph permission CustomDetection.ReadWrite.All for the tool "
         "you deploy with. Status and remove in the installer need that permission too.")
WHAT = ("PREVIEW: this has not been tested in a live Defender tenant, and the Microsoft extension it uses is in preview. It creates four "
        "Microsoft Defender XDR custom detections, all turned off, from the same queries as the analytics rules High or Critical "
        "event, Repeated auth failures followed by success, Finding, and Ingestion errors. Data stopped arriving and New source "
        "seen stay analytics rules, because they need more history than an hourly detection can read. Turn on one form of a rule, "
        "never both: with the analytics rule and its detection on, you get duplicate alerts.")
DIFFERENT = ("What differs from the analytics rules: a run raises at most 150 alerts; a finding's alert is always Medium instead of "
             "taking the finding's own severity; Defender groups the alerts into incidents itself; and the solution's automation "
             "rules (label, ASTRO Verdict, Tune at source) do not start on these alerts.")
RERUN = ("The detections belong to the tenant, not to the resource group: deleting the group leaves them. Deploying this again sets all "
         "four back to off and replaces edits made in Defender.")
RULE_NOTE = ("PREVIEW. The same query as the analytics rule of this name. It needs Microsoft 365 E5 or another licence with Defender XDR, "
             "and the Microsoft Sentinel workspace connected to the Defender portal. Keep the analytics rule off while this is on, or "
             "you get duplicate alerts. Deploying the template again turns this off.")


def entity_mappings(mappings: list[dict]) -> dict:
    out: dict[str, list] = {}
    for e in mappings:
        entry, coll = {}, None
        for f in e["fieldMappings"]:
            key = (e["entityType"], f["identifier"])
            if key not in ENTITY:
                raise SystemExit(f"defender_detections: no Defender identifier for {key}; add it to ENTITY from the extension's types")
            coll, prop = ENTITY[key]
            entry[prop] = f["columnName"]
        rows = out.setdefault(coll, [])
        rows.append({"id": f"{coll}{len(rows) + 1}", **entry})
    return out


def rules(content: dict) -> dict[str, dict]:
    """{enabledAnalyticsRules key: rule resource} in VARIANTS order."""
    found = {}
    for r in content["resources"]:
        if r["type"].endswith("/alertRules"):
            found[re.search(r"'([a-z-]+)'\)\]$", r["properties"]["enabled"]).group(1)] = r
    if set(found) != set(VARIANTS) | set(NOT_EXPRESSIBLE):
        raise SystemExit(f"defender_detections: rules {sorted(found)}: put each one in VARIANTS or in NOT_EXPRESSIBLE with the reason")
    return {k: found[k] for k in VARIANTS}


def detection(key: str, rule: dict) -> dict:
    p = rule["properties"]
    over = p.get("alertDetailsOverride", {})
    alert = {"title": over.get("alertDisplayNameFormat", p["displayName"]),
             "description": over.get("alertDescriptionFormat", ct.first_sentence(ct.RULES[key])),
             "severity": p["severity"].lower(),
             "entityMappings": entity_mappings(p["entityMappings"]),
             "customDetails": copy.deepcopy(p["customDetails"])}
    if p.get("tactics"):
        # Defender takes one tactic for each detection.
        alert["tactics"] = [{"tactic": p["tactics"][0], "techniques": [{"technique": t} for t in p.get("techniques", [])]}]
    return {"id": "xdr-" + rule["name"].split("/")[-1].rstrip("')]"), "displayName": f"{p['displayName']} (custom detection)",
            "description": f"{ct.first_sentence(ct.RULES[key])} {RULE_NOTE}", "status": "disabled",
            "queryCondition": {"queryText": "[parameters('queryText')]"}, "schedule": {"frequency": p["queryFrequency"]},
            "detectionAction": {"alertTemplate": alert}}


def detections(content: dict) -> list[dict]:
    """Each detection's id and name, for the installer's status and remove."""
    return [{"id": d["id"], "name": d["displayName"]} for d in (detection(k, r) for k, r in rules(content).items())]


def template(content: dict) -> dict:
    variables, params, resources = {}, {}, []
    for key, rule in rules(content).items():
        query = rule["properties"]["query"]
        var = re.search(r"variables\('(\w+)'\)", query).group(1)
        variables[var] = content["variables"][var]
        for name in re.findall(r"parameters\('(\w+)'\)", query):
            params[name] = copy.deepcopy(content["parameters"][name])
        when = VARIANTS[key].get("eventTime")
        if when:
            variables[f"{var}Time"] = f"\n| extend TimeGenerated = {when}"
            query = f"[concat({query[1:-1]}, variables('{var}Time'))]"
        # The finished query is a variable: arm-ttk reads an array parameter inside a parameter value as that value's type.
        variables[f"{var}Query"] = query
        resources.append({
            "type": "Microsoft.Resources/deployments", "apiVersion": "2025-04-01", "name": f"abstract-defender-{key}",
            "properties": {"mode": "Incremental", "expressionEvaluationOptions": {"scope": "inner"},
                           "parameters": {"queryText": {"value": f"[variables('{var}Query')]"}},
                           "template": {"$schema": SCHEMA, "languageVersion": "2.0", "contentVersion": "1.0.0.0",
                                        "parameters": {"queryText": {"type": "string"}},
                                        "imports": {"MicrosoftSecurity": {"provider": "MicrosoftSecurity", "version": "1.0.0"}},
                                        "resources": {"detectionRule": {"import": "MicrosoftSecurity", "type": TYPE,
                                                                        "properties": detection(key, rule)}}}}})
    for name, text in {
        "parserNativeVendors": "Lists the vendor tables Abstract fills in this workspace, by option name, for example [\"okta\",\"csl-cef\"]. "
                               "The queries then read them too. We recommend the same list as the Abstract deployment's nativeVendors, "
                               "because a vendor left out is missed. The default is none.",
        "enabledNativeVendors": "Takes the same list as parserNativeVendors. We recommend the same value, so that every query reads the same "
                                "tables. The default is none."}.items():
        params[name]["metadata"] = {"description": text}
    return {"$schema": SCHEMA, "contentVersion": "1.0.0.0",
            "metadata": {"description": f"{WHAT} {DIFFERENT} {RERUN} Needs: {NEEDS}"},
            "parameters": params, "variables": variables, "resources": resources}
