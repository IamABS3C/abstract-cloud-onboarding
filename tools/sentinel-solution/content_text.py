"""The words a customer reads about each content item of Abstract Security for Microsoft Sentinel, kept apart from the
code that builds content.json.

build_content.py looks each text up here, one line per item, and pieces/build_pieces.py reads the same texts for the
catalog of single-item templates. Every fact is the template's own: the rule queries in content/rules, the hunting
queries, the playbook definitions in playbooks/build_playbooks.py and main.bicep. Analytics rule descriptions are ASCII
and at most 5,000 characters (test_content_text.py), and start with "Identifies", as Microsoft asks of rule and
hunting query descriptions.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------------------------------------- analytics rules
# Keyed by the rule's enabledAnalyticsRules value. "body" is what the rule does; RULE_SOLUTION and RULE_PIECE say how
# its on/off state is set, by the full solution or by the single-rule piece.
RULES: dict[str, str] = {
    "finding": (
        "Identifies Abstract Security findings that reach ASimAlertEventLogs through the asim-alert vendor table, and "
        "Abstract insights that the Abstract API connector's alert flow writes there. "
        "It runs every hour over the last hour and raises one alert per finding or insight, with its own name, description "
        "and severity. AbstractInsightId, RuleName and AttackTechniques are custom details. The ASTRO Verdict playbook reads "
        "AbstractInsightId, and asks for a verdict when it is an insight id, which the connector's alerts carry and "
        "findings do not. With both sources on, an insight and each of its findings raise separate alerts, so use one. Account, host and IP are mapped as entities, and alerts for the same account and host within "
        "5 hours join one incident. It needs asim-alert in nativeVendors, or the Abstract API connector's alert flow, to have anything to read. We recommend it whenever "
        "findings reach Sentinel, because each Abstract finding then becomes an alert. With High or Critical event on as "
        "well, one finding can raise two incidents."),
    "high-or-critical": (
        "Identifies Abstract Security events of High or Critical severity wherever the routes stored them: "
        "AbstractEventLogs_CL, the ASim tables, and OktaV2_CL, CommonSecurityLog and Syslog when those vendor tables are "
        "enabled. It runs every hour over the last hour and raises one alert per event. AbstractInsightId is a custom "
        "detail for the Verdict playbook, and SrcIpAddr one for the Tune at source playbook. Source IP and account are "
        "mapped as entities, and alerts for the same IP and account within 5 hours join one incident. We recommend it when "
        "Abstract findings do not reach Sentinel, so that high-severity events still raise incidents. Its alert volume follows "
        "how many high-severity events your sources send."),
    "repeated-auth-failures": (
        "Identifies a likely successful brute force or password spray. It looks for 10 or more failed sign-ins from one source "
        "IP within 10 minutes, followed by a success from the same IP within the next 10 minutes. It reads authentication events in "
        "AbstractEventLogs_CL and ASimAuthenticationEventLogs. It also reads OktaV2_CL and SecurityEvent (4624 and 4625) "
        "when those vendor tables are enabled. It reads the tables directly and calls no workspace function. It runs every hour "
        "over the last hour and maps to MITRE ATT&CK T1110 (Credential Access). Source IP and account are mapped as "
        "entities, and alerts for the same IP and account within 5 hours join one incident. Success and failure come from "
        "the event's outcome. Tune the EventResult terms in the query to your products, because a product that reports "
        "other words is never counted."),
    "data-stopped": (
        "Identifies sources (vendor and product) that sent at least 20 events to a table in the last two days and have been "
        "quiet there for 3 to 4 hours. One alert per source and table, so that each silence alerts once. It reads every table "
        "the routes write, through a function inside the query. It needs no parser. Microsoft's SentinelHealth "
        "table covers connectors that poll, not data that Abstract sends, so this rule watches that data. A source that "
        "sends in bursts or pauses on purpose alerts too: raise the quiet window in the query (3 hours) if that is normal "
        "for it."),
    "new-source": (
        "Identifies sources (vendor and product) whose earliest Abstract event in 14 days arrived in the last hour. It catches "
        "a new integration, a changed route or a newly enabled product. One alert per source, with the tables its events "
        "landed in. Severity is Informational, because a new source is a change to confirm rather than a threat. On a new "
        "workspace every source is new once, so expect a burst of alerts in the hours after the install."),
    "ingestion-errors": (
        "Identifies events Azure refused on the Abstract stream in the last hour because of their schema, size or "
        "transformation, read from DCRLogErrors. One alert per Data Collection Rule, stream and operation, with the error "
        "count and a sample message. The rule is mapped as an Azure resource. It needs enableDcrErrorLogs on the rule, "
        "because DCRLogErrors stays empty without that diagnostic setting. A refused event is stored nowhere, so treat an "
        "alert as data loss until the cause is fixed."),
}
RULE_SOLUTION = ("It is installed off. Each deployment of the solution, an identical rerun included, sets it on or off "
                 "from enabledAnalyticsRules, so a change made in Microsoft Sentinel > Analytics is reset on the next run.")
RULE_PIECE = ("This template installs it on or off from enableRule. Its portal form keeps a rule that is on in the workspace "
              "turned on. Called directly, a rerun sets the enabled state from enableRule, so pass true to keep it on.")


def rule_description(key: str) -> str:
    return f"{RULES[key]} {RULE_SOLUTION}"


# ---------------------------------------------------------------------------------------------------------- hunting queries
# Keyed by the saved search's name.
HUNTING: dict[str, str] = {
    "Abstract_RareProduct": (
        "Identifies products and sources in Abstract events that are rare (fewer than 50 events in 14 days) and newly seen "
        "in the last 3 days: a new integration, a changed route or a newly enabled logging source. It reads the "
        "ASim_AbstractEvent parser. Run it after onboarding a source, to confirm that what arrived was expected."),
    "Abstract_HighRiskIdentities": (
        "Identifies identities whose summed Abstract risk score over 7 days is above 100 and whose events come from at least "
        "two products. It reads the ASim_AbstractEvent parser. Use it to pick identities for a closer look; the threshold "
        "of 100 is in the query, so raise it if the list is long."),
    "Abstract_DailyValueSummary": (
        "Identifies, per day, the events represented and ingested, the aggregation ratio, the GB ingested, Abstract findings "
        "in ASimAlertEventLogs (all and High) and incidents. It reads the ASim_AbstractEvent parser. Use it to track "
        "volume and aggregation over time."),
    "Abstract_SourcesOnlyInAbstractTable": (
        "Identifies sources whose Abstract events in the last day were stored in AbstractEventLogs_CL and nowhere else, with "
        "the ASIM table their event category points to. Either no route is enabled for that schema, or the route's "
        "selection does not match these events. It reads the tables directly, so it runs without the parser. Run it after "
        "changing routes, to find sources that missed their ASIM table."),
}

# ------------------------------------------------------------------------------------------------------------- data connector
CONNECTOR_MARKDOWN = (
    "**Abstract Security** sends normalized security events to Microsoft Sentinel through the Azure Monitor Logs "
    "Ingestion API. This solution created the Data Collection Endpoint, the Data Collection Rule and the tables. Events "
    "land in AbstractEventLogs_CL and, when those routes are on, in Microsoft's ASIM tables and the vendor tables you "
    "chose. The status below counts Abstract rows in all of them, and shows Connected while rows arrived in the last 3 "
    "days. This page collects nothing itself.")
CONNECTOR_STEPS: list[tuple[str, str]] = [
    ("1. Azure side: done by this solution",
     "The deployment created the Data Collection Endpoint, the Data Collection Rule, AbstractEventLogs_CL and the routes "
     "you chose. It granted the Abstract app Monitoring Metrics Publisher on the Data Collection Rule. The deployment's "
     "outputs list the three values Abstract needs: Resource groups > your group > Deployments > the deployment > Outputs."),
    ("2. Configure the destination in Abstract",
     "In Abstract, add the **Azure Sentinel Destination** integration. Enter the app's Client ID, Client Secret and Tenant "
     "ID, then three deployment outputs: **Data Collection Rule ID** (dataCollectionRuleImmutableId), **Data Collection "
     "Endpoint** (dataCollectionEndpointUrl) and **Log Stream Name** (Custom-AbstractEventLogs_CL). With "
     "createAbstractDestination on, the deployment already created the destination, and this step is done."),
    ("3. Route data and confirm",
     "Route a pipeline to the destination. The graph above starts within minutes. ASim tables take 10 to 20 minutes after "
     "the Data Collection Rule is created or changed. If nothing arrives, query DCRLogErrors for events Azure refused."),
]

# -------------------------------------------------------------------------------- Content hub item descriptions (contentTemplates)
# The item's name is shown beside its description, so a description never repeats it.
TEMPLATES: dict[str, str] = {
    "connector": ("Data connector page for the events Abstract Security sends to Microsoft Sentinel. Its status counts "
                  "Abstract rows in AbstractEventLogs_CL, the ASim tables and the vendor tables. It collects nothing and "
                  "has no ingestion cost."),
    "parser": ("Workspace function that reads every Abstract event wherever the routes stored it and gives it ASIM column "
               "names. Three of the four hunting queries and the Operations and Detection & Response workbooks read it."),
    "custom-connector": ("Logic Apps custom connector for the Abstract Security API, which the three playbooks call. It "
                         "holds no key: each playbook's connection abstractsecurity-<playbook> carries the API key as "
                         "Bearer <key>."),
    "rule": ("Analytics rule over Abstract Security data. Installed off: review it, then turn it on with the solution's "
             "enabledAnalyticsRules, because each deployment resets its enabled state from that list."),
    "hunting": "Hunting query over Abstract Security data. It costs nothing until someone runs it.",
    # workbooks, by wb_suite.WORKBOOKS key
    "workbook:operations": (
        "Workbook on whether Abstract data is arriving and healthy: ingestion delay, Data Collection Rule errors, connector, "
        "rule and playbook health, and the Abstract destination. It reads the ASim_AbstractEvent parser. It queries data "
        "when opened and costs nothing otherwise."),
    "workbook:detection": (
        "Workbook on detection and response over Abstract data: rules with MITRE ATT&CK, firing, silent and noisy rules, MTTD "
        "and MTTR, automation and ASIM use. It reads the ASim_AbstractEvent parser. It queries data when opened and costs "
        "nothing otherwise."),
    "workbook:cost": (
        "Workbook on cost and value: billable volume, table plans and retention, duplicate data, commitment tiers, routing "
        "options, scenarios and a comparison of Abstract and Sentinel. It queries data when opened and costs nothing otherwise."),
    "workbook:assessment": (
        "Workbook that assesses a Sentinel workspace: inventory, a SOC scorecard and portability. It works on any Sentinel "
        "workspace, with or without Abstract data. It queries data when opened and costs nothing otherwise."),
    # playbooks, by Logic App name
    "playbook:Abstract-Enrich-Incident": (
        "Logic App that adds Abstract context to an incident. When an incident starts it, it searches the Abstract API for "
        "events from the last lookbackHours (24 by default) that share one of the incident's IP addresses, accounts or "
        "hosts, and adds up to 25 of them to the incident as a comment. An incident with none of those entities is not "
        "searched, and the comment says so. It uses the Microsoft Sentinel incident trigger, and this "
        "solution installs no automation rule for it. Run it from an incident or an automation rule of your own. Its "
        "managed identity needs Microsoft Sentinel Responder on the workspace. The API key goes on its connection "
        "abstractsecurity-Abstract-Enrich-Incident. Without a key it adds a comment saying so and calls nothing."),
    "playbook:Abstract-Verdict": (
        "Logic App that asks Abstract's ASTRO for a verdict on an incident. It reads AbstractInsightId from the incident's "
        "alert custom details, requests the verdict, and adds the verdict, confidence, summary and recommended actions as "
        "a comment. At or above verdictConfidenceThreshold (80 by default) it labels the incident. It raises severity to High "
        "on a malicious verdict. With verdictCloseBenign, it closes a benign or false positive one. Below it, it labels the "
        "incident below threshold and changes nothing else. The automation rule Run ASTRO Verdict on Abstract incidents "
        "starts it on new incidents from this solution's rules. Its managed identity needs Microsoft Sentinel Responder on "
        "the workspace, and the API key goes on its connection abstractsecurity-Abstract-Verdict."),
    "playbook:Abstract-Tune-At-Source": (
        "Logic App that tunes a noisy source in Abstract. When an incident is closed as a false positive or benign positive, "
        "it reads SrcIpAddr from the incident's alert custom details and creates a rule tuning filter in Abstract for that address, or reuses "
        "the one it made before. It comments the result and labels the incident. Attached to a rule in Abstract, the filter "
        "stops that rule alerting on the address and keeps every other alert. Other classifications do nothing. The "
        "automation rule Tune at source on closed Abstract incidents starts it, on incidents from the rules whose alerts carry "
        "SrcIpAddr (High or Critical event, Repeated auth failures followed by success). Its managed identity needs Microsoft "
        "Sentinel Responder on the workspace, and the API key goes on its connection abstractsecurity-Abstract-Tune-At-Source."),
}

# The Abstract Security API custom connector's own description (Microsoft.Web/customApis), shown in the Logic Apps designer.
CUSTOM_CONNECTOR_API = ("Abstract Security API: event search, ASTRO verdicts and rule tuning filters, for the Abstract "
                        "Security playbooks. Each connection carries the API key as Bearer <key>.")

# ------------------------------------------------------------------------------------------------- content.json parameters
# The parameters the content pack supplies, shown in each playbook's own template.
PARAMS: dict[str, str] = {
    "abstractBaseUrl": ("Sets the Abstract API base URL the playbooks and the Abstract Security API connector call. Keep the "
                        "default, https://api.abstractsecurity.app, unless Abstract gives you another environment, so the "
                        "calls reach your tenant."),
    "abstractVendorAccountId": ("Takes your Abstract vendor account ID, which the playbooks send as x-as-vendor-account-id "
                                "to select your tenant. We recommend filling it in now, so that the playbooks work from the "
                                "start. Left empty, set it later under Logic app > Parameters; until then the playbooks' "
                                "Abstract calls fail."),
    "keyVaultSecretUri": (
        "Takes the URI of the Key Vault secret that holds the Abstract API key, with ?api-version, for example "
        "https://<vault>.vault.azure.net/secrets/abstract-api-key?api-version=7.4. The playbooks call Abstract when it is "
        "set and never read the secret themselves: the key goes on each playbook's connection abstractsecurity-<playbook> "
        "as Bearer <key>. A deployment with keyVaultMode Create or Existing sets that connection from the secret it stored. "
        "Empty, each run adds an incident comment that the key is not configured and calls nothing. We recommend setting "
        "it together with the key on the connection, so that the playbook calls Abstract."),
    "lookbackHours": ("Sets how many hours of Abstract events the Enrich Incident playbook searches. Keep the default, 24, "
                      "because a longer window makes each run slower."),
}
# The parameters each playbook's own nested template declares (playbooks/build_playbooks.py), shown in Content hub.
PLAYBOOK_PARAMS: dict[str, str] = {
    "keyVaultSecretUri": PARAMS["keyVaultSecretUri"],
    "location": ("Sets the region of the playbook's Logic App and its two API connections. Keep the workspace's region, "
                 "so that the playbook sits with the workspace it serves."),
}

# ---------------------------------------------------------------------------------------------------------- the package
PACKAGE_HTML = (
    "<p><strong>Abstract Security for Microsoft Sentinel</strong> sets up, in one Azure deployment, the Data Collection "
    "Endpoint, Data Collection Rule and <code>AbstractEventLogs_CL</code> table that receive Abstract Security events "
    "through the Azure Monitor Logs Ingestion API. Optional routes write events into Microsoft's ASIM tables, an "
    "Auxiliary-plan lake table and vendor tables.</p>"
    "<p>It also installs Microsoft Sentinel content for that data, each item behind its own switch: a data connector page "
    "that shows whether Abstract rows are arriving; the <code>ASim_AbstractEvent</code> parser; six analytics rules, "
    "installed off, that read the tables directly and call no workspace function, as Defender custom detections require "
    "(Abstract findings, high or critical events, repeated sign-in failures followed by a success, and three health rules "
    "for data that stopped arriving, a new source and ingestion errors); four hunting queries; four workbooks that link "
    "to each other (Operations, Detection &amp; Response, Cost &amp; Value, and Discovery &amp; Assessment); the Abstract "
    "API connector that polls Abstract insights, rules, volume and mean times; three playbooks that call the Abstract API "
    "from an incident; and three automation rules.</p>"
    "<p>A rerun adds and updates and never deletes. Each run sets the analytics rules and automation rules on or off from "
    "its parameters. The portal form and the Deploy to Azure buttons add or update; the installer's remove command, "
    "<code>abstract-sentinel remove</code>, removes items.</p>")


# ---------------------------------------------------------------------------------------------------------- lookups
RULE_NAMES = {"Abstract Security - Finding": "finding", "Abstract Security - High or Critical event": "high-or-critical",
              "Abstract Security - Repeated auth failures followed by success": "repeated-auth-failures",
              "Abstract Security - Data stopped arriving": "data-stopped", "Abstract Security - New source seen": "new-source",
              "Abstract Security - Ingestion errors": "ingestion-errors"}
HUNTING_NAMES = {"Abstract Security - Rare or newly-seen product activity": "Abstract_RareProduct",
                 "Abstract Security - High cumulative-risk identities": "Abstract_HighRiskIdentities",
                 "Abstract Security - Daily volume and aggregation summary": "Abstract_DailyValueSummary",
                 "Abstract Security - Sources stored only in the Abstract table": "Abstract_SourcesOnlyInAbstractTable"}
WORKBOOK_NAMES = {"Abstract Security for Microsoft Sentinel: Operations": "operations",
                  "Abstract Security for Microsoft Sentinel: Detection & Response": "detection",
                  "Abstract Security for Microsoft Sentinel: Cost & Value": "cost",
                  "Abstract Security for Microsoft Sentinel: Discovery & Assessment": "assessment"}
PLAYBOOK_NAMES = {"Abstract Security - Enrich Incident": "Abstract-Enrich-Incident",
                  "Abstract Security - ASTRO Verdict": "Abstract-Verdict",
                  "Abstract Security - Tune at Source": "Abstract-Tune-At-Source"}


def first_sentence(text: str) -> str:
    return text.split(". ", 1)[0].rstrip(".") + "."


def template_description(kind: str, display: str) -> str:
    """The Content hub description of one content item, by its kind and display name."""
    if kind == "DataConnector":
        return TEMPLATES["connector"]
    if kind == "Parser":
        return TEMPLATES["parser"]
    if kind == "LogicAppsCustomConnector":
        return TEMPLATES["custom-connector"]
    if kind == "AnalyticsRule":
        return f"{first_sentence(RULES[RULE_NAMES[display]])} {TEMPLATES['rule']}"
    if kind == "HuntingQuery":
        return f"{first_sentence(HUNTING[HUNTING_NAMES[display]])} {TEMPLATES['hunting']}"
    if kind == "Workbook":
        return TEMPLATES["workbook:" + WORKBOOK_NAMES[display]]
    if kind == "Playbook":
        return TEMPLATES["playbook:" + PLAYBOOK_NAMES[display]]
    raise KeyError(f"no description for {kind} {display}")


TAG_MAX = 256   # Azure refuses a longer saved-search tag value ("TagValue ... greater than the MaxLength", lab evidence 560-u2)


def tag_value(text: str) -> str:
    """The longest run of whole sentences of the text that fits a tag value; the full text is in the Content hub item."""
    out = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        if len(out) + len(sentence) + (1 if out else 0) > TAG_MAX:
            break
        out = f"{out} {sentence}".strip()
    return out or text[:TAG_MAX]


def hunting_tags(name: str, props: dict) -> dict:
    """{"tags": ...} for a saved search listed in HUNTING, its description from there and in the same place; {} otherwise."""
    if name not in HUNTING:
        return {}
    tags = props.get("tags", [])
    value = tag_value(HUNTING[name])
    out = [dict(t, value=value) if t.get("name") == "description" else t for t in tags]
    if not any(t.get("name") == "description" for t in tags):
        out = [{"name": "description", "value": value}] + out
    return {"tags": out}


def with_description(param: dict, name: str, table: dict = PARAMS) -> dict:
    """A parameter definition with its description from the table."""
    return {**param, "metadata": {**param.get("metadata", {}), "description": table[name]}}


def describe_playbook(template: dict) -> dict:
    """A playbook's nested template with its parameter descriptions from PLAYBOOK_PARAMS."""
    for name, text in PLAYBOOK_PARAMS.items():
        if name in template["parameters"]:
            template["parameters"][name] = with_description(template["parameters"][name], name, PLAYBOOK_PARAMS)
    return template


def describe_custom_connector(template: dict) -> dict:
    """The custom connector's template with its customApis description from CUSTOM_CONNECTOR_API."""
    for r in template["resources"]:
        if r["type"] == "Microsoft.Web/customApis":
            r["properties"]["description"] = CUSTOM_CONNECTOR_API
    return template
