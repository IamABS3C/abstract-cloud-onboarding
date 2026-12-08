#!/usr/bin/env python3
"""The Abstract API custom connector and the three playbooks built on it (round 3), as nested ARM templates.

build_content.py calls connector_template() and playbook_template(name) and places them in content.json: the connector
as its own nested deployment (and a Content hub LogicAppsCustomConnector item), each playbook as the nested deployment
the content pack used to supply.

Every Abstract path, method, header and body field here is in the merged API spec
(Abstracts APIPhany/openapi/openapi.complete.json), read 2026-12-04:

  POST /v1/streamviewer/search             GetEvents -> Events; 429 when every concurrent search slot is taken
  POST /v1/ase/workflows/verdict           VerdictWorkflowRequest {insight_id} -> 202 VerdictTaskResponse {task_id}
  GET  /v1/ase/workflows/verdict/{task_id} 200 VerdictWorkflowResponse {verdict, confidence 0..100, summary, ...};
                                           202 while running; 404 for an unknown task
  GET  /v2/rule-tuning-filters/            page_number, page_size -> 200 Page {items: [{nanoid, title, tuning_filter_combination}]}
  POST /v2/rule-tuning-filters/            TuningFilterCombinationCreate {title, tuning_filter_combination} -> 201 {nanoid}

Each takes the tenant in x-as-vendor-account-id and the API key as "Authorization: Bearer <key>".

How the playbooks are built:
  * The key is the Key Vault secret the destination script uses. main.bicep hands it to each playbook's Abstract
    connection through a Key Vault reference (playbook-connections.bicep, getSecret), so it never appears in a template,
    a parameter file or a run. A Logic App cannot send an Authorization header to a custom connector as an operation
    parameter (401 "Not authenticated", lab evidence 215), so the connector declares API-key security on that header.
    After rotating the secret, redeploy to refresh the connections.
  * Microsoft Sentinel is reached through the azuresentinel connection with the playbook's managed identity.
  * Every Abstract call and the Key Vault read retry with exponential backoff, four tries in all (the first call and
    three retries), which covers 408, 429 and 5xx.
  * The calls run inside a Try scope. A Catch scope runs when Try fails or times out: it comments the incident with each
    failed step and its HTTP status, then ends the run as Failed, so a failure is never silent.
  * ASTRO Verdict and Tune at Source label the incident (Abstract verdict: <verdict>, Abstract verdict: below threshold,
    Abstract tuning filter created), which the workbook counts from SecurityIncident.
  * ASTRO Verdict acts only when the confidence is at least verdictConfidenceThreshold (default 80), above 0, and the
    verdict is one the API documents. Below that it comments that no verdict was recorded and changes nothing.
  * Tune at Source writes the filter in the engine's own shape (the one the Abstract console writes). A tuning filter
    KEEPS what it matches, so the filter for a false-positive address is "address empty, or not this address": the rule
    stops alerting on that address only (QA1 proof, lab evidence 242). Before creating, it lists the tenant's filters and
    reuses one with the same title or the same address, so a retried run or a second incident never makes a duplicate.
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tools.templates import homes  # noqa: E402  the public homes (tools/templates/homes.json)


def _icon_uri():
    """The custom connector's icon: the lockup published in the solution's folder, in its public home."""
    return homes.raw_file("templates/azure/azure-destination-sentinel-solution/abstract-logo-black.svg")

# --------------------------------------------------------------------------------------------- constants
CONNECTOR_NAME = "Abstract-Security-API"
RETRY = {"type": "exponential", "count": 3, "interval": "PT10S", "minimumInterval": "PT5S", "maximumInterval": "PT2M"}
SECURE_IN = {"secureData": {"properties": ["inputs"]}}
SENTINEL = "@parameters('$connections')['azuresentinel']['connectionId']"
ABSTRACT = "@parameters('$connections')['abstractsecurity']['connectionId']"
INCIDENT = "@triggerBody()?['object']?['id']"
KEY_HEADER = {"x-as-vendor-account-id": "@parameters('abstractVendorAccountId')"}
# VerdictType in the spec: the unified taxonomy and the legacy upper-case values.
MALICIOUS = ["True-Positive Malicious", "MALICIOUS"]
FALSE_POSITIVE = ["False-Positive", "FALSE_POSITIVE"]
BENIGN = ["True-Positive Benign", "BENIGN", "Non-Actionable", "Resolved"]
SUSPICIOUS = ["Suspicious", "SUSPICIOUS"]
KNOWN_VERDICTS = MALICIOUS + FALSE_POSITIVE + BENIGN + SUSPICIOUS


def alert_detail(key):
    """The first alert's first value of a custom detail (incidents carry none; alerts do, as a JSON string)."""
    return ("first(coalesce(json(string(coalesce(first(coalesce(variables('Alerts'), createArray()))"
            f"?['properties']?['additionalData']?['Custom Details'], '{{}}')))?['{key}'], createArray('')))")


# --------------------------------------------------------------------------------------------- the connector
def _op(op_id, summary, description, params, responses):
    return {"operationId": op_id, "summary": summary, "description": description, "x-ms-visibility": "important",
            "consumes": ["application/json"], "produces": ["application/json"],
            "parameters": [
                {"name": "x-as-vendor-account-id", "in": "header", "required": True, "type": "string",
                 "x-ms-summary": "Vendor account ID", "description": "The Abstract tenant (vendor account ID)."},
            ] + params,
            "responses": responses}


def _obj(props, required=None):
    s = {"type": "object", "properties": props}
    if required:
        s["required"] = required
    return s


VERDICT_TASK = _obj({"task_id": {"type": "string"}, "insight_id": {"type": "string"}, "status": {"type": "string"},
                     "message": {"type": "string"}, "analysis_status": {"type": "string"}, "expected_start_at": {"type": "string"}},
                    ["task_id"])
VERDICT = _obj({"success": {"type": "boolean"}, "message": {"type": "string"}, "thread_id": {"type": "string"},
                "insight_id": {"type": "string"}, "verdict": {"type": "string", "enum": KNOWN_VERDICTS},
                "confidence": {"type": "integer", "minimum": 0, "maximum": 100}, "summary": {"type": "string"},
                "evidence": {"type": "array", "items": _obj({"type": {"type": "string"}, "description": {"type": "string"},
                                                              "weight": {"type": "string"}})},
                "recommended_actions": {"type": "array", "items": {"type": "string"}},
                "total_events_analyzed": {"type": "integer"}, "iocs_enriched": {"type": "integer"},
                "execution_time_ms": {"type": "number"}},
               ["thread_id", "insight_id", "verdict", "confidence", "summary"])

SWAGGER_PATHS = {
    "/v1/streamviewer/search": {"post": _op(
        "SearchEvents", "Search events", "Runs a search over the tenant's events and returns the matching rows. Refused with "
        "429 when every concurrent search slot is in use.",
        [{"name": "body", "in": "body", "required": True, "schema": _obj({
            "start_time": {"type": "string", "format": "date-time"}, "end_time": {"type": "string", "format": "date-time"},
            "page_number": {"type": "integer", "default": 1}, "page_size": {"type": "integer", "default": 30, "maximum": 10000},
            "selected_fields": {"type": "array", "items": {"type": "string"}}, "kql_query": {"type": "string"},
            "order_by": {"type": "string"}, "order_type": {"type": "string", "enum": ["asc", "desc"]}})}],
        {"200": {"description": "The matching events", "schema": _obj({"events": {"type": "array", "items": {"type": "object"}},
                                                                         "metadata": {"type": "object"}}, ["events", "metadata"])},
         "429": {"description": "Every concurrent search slot is in use"}})},
    "/v1/ase/workflows/verdict": {"post": _op(
        "StartVerdict", "Start an ASTRO verdict", "Starts the verdict workflow for an Abstract insight and returns its task_id "
        "(HTTP 202). The workflow typically takes 2 to 4 minutes.",
        [{"name": "body", "in": "body", "required": True, "schema": _obj({"insight_id": {"type": "string"}}, ["insight_id"])}],
        {"202": {"description": "Started", "schema": VERDICT_TASK}, "404": {"description": "Insight not found"}})},
    "/v1/ase/workflows/verdict/{task_id}": {"get": _op(
        "GetVerdict", "Get an ASTRO verdict", "Returns the verdict once the workflow completed (HTTP 200), the task status "
        "while it runs (HTTP 202), or 404 for an unknown task.",
        [{"name": "task_id", "in": "path", "required": True, "type": "string", "x-ms-summary": "Task ID"}],
        {"200": {"description": "Completed", "schema": VERDICT}, "202": {"description": "Still running", "schema": VERDICT_TASK},
         "404": {"description": "Unknown task"}})},
    "/v2/rule-tuning-filters/": {"get": _op(
        "ListTuningFilters", "List tuning filters", "Returns the tenant's tuning filters, newest at the top. Tune at Source reads "
        "it to reuse a filter it made before instead of creating a duplicate.",
        [{"name": "page_number", "in": "query", "required": False, "type": "integer", "default": 1},
         {"name": "page_size", "in": "query", "required": False, "type": "integer", "default": 1000}],
        {"200": {"description": "The filters", "schema": _obj({"items": {"type": "array", "items": _obj({
            "nanoid": {"type": "string"}, "title": {"type": "string"}, "tuning_filter_combination": {"type": "object"},
            "applied_rule_count": {"type": "integer"}})}, "total_count": {"type": "integer"}}, ["items"])}}),
                                  "post": _op(
        "CreateTuningFilter", "Create a tuning filter", "Defines a tuning filter combination. It suppresses findings on the "
        "rules it is attached to and no others; creating it changes no rule.",
        [{"name": "body", "in": "body", "required": True,
          "schema": _obj({"title": {"type": "string"}, "tuning_filter_combination": {"type": "object"}},
                         ["title", "tuning_filter_combination"])}],
        {"201": {"description": "Created", "schema": _obj({"nanoid": {"type": "string"}, "title": {"type": "string"},
                                                           "tuning_filter_combination": {"type": "object"},
                                                           "applied_rule_count": {"type": "integer"}}, ["nanoid", "title"])}})},
}


def swagger():
    return {"swagger": "2.0",
            "info": {"title": "Abstract Security", "version": "1.0",
                     "description": "Abstract Security API operations used by the Abstract Security for Microsoft Sentinel playbooks."},
            "host": "[replace(replace(parameters('abstractBaseUrl'), 'https://', ''), '/', '')]",
            "basePath": "/", "schemes": ["https"], "consumes": ["application/json"], "produces": ["application/json"],
            "paths": copy.deepcopy(SWAGGER_PATHS), "definitions": {},
            # The key is the connection's: a Logic App cannot pass an Authorization header to a custom connector as an
            # operation parameter (the API answered 401 "Not authenticated", lab evidence 215).
            "securityDefinitions": {"api_key": {"type": "apiKey", "in": "header", "name": "Authorization"}},
            "security": [{"api_key": []}]}


def connector_template():
    """Nested template: the Microsoft.Web/customApis Abstract connector."""
    return {
        "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
        "contentVersion": "1.0.0.0",
        "parameters": {
            "connectorName": {"type": "string", "defaultValue": CONNECTOR_NAME},
            "location": {"type": "string", "metadata": {"description": "Region of the connector; the playbooks that use it are in the same region."}},
            "abstractBaseUrl": {"type": "string", "defaultValue": "https://api.abstractsecurity.app"},
        },
        "resources": [{
            "type": "Microsoft.Web/customApis", "apiVersion": "2016-06-01", "name": "[parameters('connectorName')]",
            "location": "[parameters('location')]",
            "properties": {
                "displayName": "Abstract Security",
                "description": "Abstract Security API: search events, ASTRO verdicts and tuning filters, for the Abstract Security playbooks.",
                "iconUri": _icon_uri(),
                "brandColor": "#FF216B",
                "apiType": "Rest",
                "backendService": {"serviceUrl": "[parameters('abstractBaseUrl')]"},
                "swagger": swagger(),
                "capabilities": [],
                "connectionParameters": {"api_key": {"type": "securestring", "uiDefinition": {
                    "displayName": "API key", "description": "Bearer and the Abstract API key: Bearer <key>.",
                    "tooltip": "The Abstract API key, prefixed with Bearer and a space.",
                    "constraints": {"tabIndex": 2, "clearText": False, "required": "true"}}}},
            },
        }],
        "outputs": {"connectorId": {"type": "string", "value": "[resourceId('Microsoft.Web/customApis', parameters('connectorName'))]"}},
    }


# --------------------------------------------------------------------------------------------- workflow pieces
def sentinel_comment(message, run_after=None):
    a = {"type": "ApiConnection",
         "inputs": {"host": {"connection": {"name": SENTINEL}}, "method": "post", "path": "/Incidents/Comment",
                    "body": {"incidentArmId": INCIDENT, "message": message}, "retryPolicy": copy.deepcopy(RETRY)}}
    a["runAfter"] = run_after or {}
    return a


def sentinel_update(body, run_after=None):
    return {"type": "ApiConnection", "runAfter": run_after or {},
            "inputs": {"host": {"connection": {"name": SENTINEL}}, "method": "put", "path": "/Incidents",
                       "body": {"incidentArmId": INCIDENT, **body}, "retryPolicy": copy.deepcopy(RETRY)}}


def sentinel_label(tag_expr, run_after=None):
    """Adds an incident label. Labels are in SecurityIncident (comments are not), so the workbook counts verdicts by them."""
    return sentinel_update({"tagsToAdd": {"TagsToAdd": [{"Tag": tag_expr}]}}, run_after)


def abstract_call(method, path, body=None, run_after=None, async_off=False, queries=None):
    inputs = {"host": {"connection": {"name": ABSTRACT}}, "method": method, "path": path,
              "headers": dict(KEY_HEADER), "retryPolicy": copy.deepcopy(RETRY)}
    if queries:
        inputs["queries"] = queries
    if body is not None:
        inputs["body"] = body
    a = {"type": "ApiConnection", "inputs": inputs, "runAfter": run_after or {},
         "runtimeConfiguration": copy.deepcopy(SECURE_IN)}
    if async_off:
        # A 202 is the answer here (task started, or still running), not an invitation to poll a Location header.
        a["operationOptions"] = "DisableAsyncPattern"
    return a


def catch(title):
    """Runs when Try fails or times out: comment each failed step and its HTTP status, then fail the run."""
    return {
        "Failed_steps": {
            "type": "Query", "runAfter": {},
            "inputs": {"from": "@result('Try')",
                       "where": "@and(not(equals(item()?['status'], 'Succeeded')), not(equals(item()?['status'], 'Skipped')))"}},
        "Failure_lines": {
            "type": "Select", "runAfter": {"Failed_steps": ["Succeeded"]},
            "inputs": {"from": "@body('Failed_steps')",
                       "select": "@concat(item()?['name'], ': ', item()?['status'], if(empty(string(coalesce(item()?['outputs']?['statusCode'], ''))), '', concat(' (HTTP ', string(item()?['outputs']?['statusCode']), ')')), if(empty(coalesce(item()?['code'], '')), '', concat(', ', item()?['code'])))"}},
        "Comment_failure": sentinel_comment(
            f"<p><b>{title}</b> failed, so this incident was not updated by it.</p>"
            "<p>@{join(body('Failure_lines'), '<br>')}</p>"
            "<p>Calls that timed out or got HTTP 408, 429 or a server error were retried with exponential backoff, four tries "
            "in all; other errors are not retried. Open the Logic App's run history for "
            "the details; the API key is never shown there. Common causes: no key on the playbook's Abstract connection, "
            "or a wrong or expired one (HTTP 401: redeploy the solution with the key in Key Vault, or edit the API "
            "connection abstractsecurity-&lt;playbook&gt;), a wrong vendor account ID (HTTP 403 or 404), or the Abstract "
            "API busy (HTTP 429).</p>",
            {"Failure_lines": ["Succeeded"]}),
        "Fail_the_run": {"type": "Terminate", "runAfter": {"Comment_failure": ["Succeeded", "Failed"]},
                         "inputs": {"runStatus": "Failed", "runError": {"code": "AbstractCallFailed",
                                                                        "message": f"{title}: an Abstract call failed; see the incident comment."}}},
    }


def try_catch(title, try_actions, run_after=None):
    return {
        "Try": {"type": "Scope", "actions": try_actions, "runAfter": run_after or {}},
        "Catch": {"type": "Scope", "actions": catch(title), "runAfter": {"Try": ["Failed", "TimedOut"]}},
    }


KEY_HOWTO = ("To configure it, redeploy the solution with keyVaultMode Create or Existing and the Abstract API key: the "
             "deployment sets the key on this playbook's Abstract connection. Or set it yourself on the API connection "
             "abstractsecurity-&lt;playbook&gt; (Edit API connection, API key: Bearer and the key) and set keyVaultSecretUri "
             "under Logic app &gt; Parameters to the secret that holds it.")


def key_gate(title, skipped, actions):
    return {"Abstract_key_configured": {
        "type": "If", "runAfter": {},
        "expression": {"not": {"equals": ["@coalesce(parameters('keyVaultSecretUri'), '')", ""]}},
        "actions": actions,
        "else": {"actions": {"Comment_key_not_configured": sentinel_comment(
            f"<p><b>Abstract Security</b>: {title} ran, but the Abstract API key is not configured (the playbook's "
            f"keyVaultSecretUri is empty), {skipped}</p><p>{KEY_HOWTO}</p>")}}}}


# --------------------------------------------------------------------------------------------- alerts that arrive late
# Round 6 measured it: Sentinel's runPlaybook and automation rules can start a playbook with no alerts on the incident
# (3 of 5 first runs); a retry 60 s later always carried the alert. So each playbook keeps the alerts (and Enrich the
# entities, which come from the alerts) in a variable seeded from the trigger, and when the trigger carried none it reads
# them from the incident through Azure Resource Manager, as its managed identity (Microsoft Sentinel Responder on the
# workspace), every 20 seconds for at most 6 tries. A failed or empty read leaves the playbook to its own "nothing mapped"
# comment, never a failed run.
TRIGGER_ALERTS = "triggerBody()?['object']?['properties']?['Alerts']"
TRIGGER_ENTITIES = "triggerBody()?['object']?['properties']?['relatedEntities']"
INCIDENT_API = "2024-03-01"
ALERT_ENTITY_API = "2024-01-01-preview"   # lab evidence 599: 2024-03-01 answers Forbidden for entities/{systemAlertId}
LISTED = "coalesce(body('List_incident_alerts')?['value'], createArray())"
ALERT_ENTITY_URI = ("@{concat('https://management.azure.com', first(split(toLower(" + INCIDENT[1:] + "), "
                    "'/providers/microsoft.securityinsights/')), '/providers/Microsoft.SecurityInsights/entities/', "
                    "first(" + LISTED + ")?['properties']?['systemAlertId'], '?api-version=" + ALERT_ENTITY_API + "')}")
ALERT_TRIES, ALERT_DELAY_S = 6, 20


def incident_post(what):
    """POST <incident>/alerts or /entities through ARM with the playbook's managed identity."""
    return {"type": "Http", "runAfter": {},
            "inputs": {"method": "POST",
                       "uri": f"@{{concat('https://management.azure.com', {INCIDENT[1:]}, '/{what}?api-version={INCIDENT_API}')}}",
                       "authentication": {"type": "ManagedServiceIdentity", "audience": "https://management.azure.com/"},
                       "retryPolicy": copy.deepcopy(RETRY)}}


def context_variables(entities=False):
    """Top-level variables (Logic Apps declares variables at the top level only)."""
    v = {"Init_alerts": {"type": "InitializeVariable", "runAfter": {},
                         "inputs": {"variables": [{"name": "Alerts", "type": "array",
                                                   "value": f"@coalesce({TRIGGER_ALERTS}, createArray())"}]}}}
    if entities:
        v["Init_entities"] = {"type": "InitializeVariable", "runAfter": {"Init_alerts": ["Succeeded"]},
                              "inputs": {"variables": [{"name": "Entities", "type": "array",
                                                        "value": f"@coalesce({TRIGGER_ENTITIES}, createArray())"}]}}
    return v


def wait_for_alerts(entities=False):
    """One If: when the trigger carried no alerts, read them again (bounded), and Enrich its entities after them.
    Whatever follows runs after it on Succeeded or Failed."""
    loop = {
        "Delay_before_read": {"type": "Wait", "runAfter": {}, "inputs": {"interval": {"count": ALERT_DELAY_S, "unit": "Second"}}},
        "List_incident_alerts": dict(incident_post("alerts"), runAfter={"Delay_before_read": ["Succeeded"]}),
        # The incident's alert list carries no custom details (lab evidence 599: additionalData holds DetectionSource and
        # the product names only). The alert read as a SecurityAlert entity does, under properties.additionalData
        # ['Custom Details'], the same place as the trigger's alerts; that read needs api-version ALERT_ENTITY_API.
        "Has_alert_now": {
            "type": "If", "runAfter": {"List_incident_alerts": ["Succeeded", "Failed", "TimedOut"]},
            "expression": {"greater": [f"@length({LISTED})", 0]},
            "actions": {
                "Get_alert_entity": {
                    "type": "Http", "runAfter": {},
                    "inputs": {"method": "GET", "uri": ALERT_ENTITY_URI,
                               "authentication": {"type": "ManagedServiceIdentity", "audience": "https://management.azure.com/"},
                               "retryPolicy": copy.deepcopy(RETRY)}},
                "Set_alerts": {"type": "SetVariable", "runAfter": {"Get_alert_entity": ["Succeeded"]},
                               "inputs": {"name": "Alerts", "value": "@createArray(body('Get_alert_entity'))"}}},
            "else": {"actions": {}}},
    }
    then = {"Read_alerts_again": {"type": "Until", "runAfter": {},
                                  "expression": "@greater(length(variables('Alerts')), 0)",
                                  "limit": {"count": ALERT_TRIES, "timeout": "PT6M"}, "actions": loop}}
    if entities:
        # Read only when the trigger had none, so a failed read never wipes entities the trigger carried (a variable's
        # new value cannot name the variable itself; the deployment refuses that).
        then["No_entities"] = {
            "type": "If", "runAfter": {"Read_alerts_again": ["Succeeded", "Failed", "TimedOut"]},
            "expression": {"equals": ["@length(variables('Entities'))", 0]},
            "actions": {
                "List_incident_entities": incident_post("entities"),
                "Set_entities": {"type": "SetVariable", "runAfter": {"List_incident_entities": ["Succeeded", "Failed", "TimedOut"]},
                                 "inputs": {"name": "Entities", "value": "@coalesce(body('List_incident_entities')?['entities'], createArray())"}}},
            "else": {"actions": {}}}
        # The alerts loop runs only when the trigger had no alerts.
        then = {"Alerts_missing": {"type": "If", "runAfter": {}, "expression": {"equals": ["@length(variables('Alerts'))", 0]},
                                   "actions": {"Read_alerts_again": then.pop("Read_alerts_again")}, "else": {"actions": {}}},
                **{k: dict(v, runAfter={"Alerts_missing": ["Succeeded", "Failed", "TimedOut"]}) for k, v in then.items()}}
    cond = {"equals": ["@length(variables('Alerts'))", 0]}
    if entities:
        cond = {"or": [cond, {"equals": ["@length(variables('Entities'))", 0]}]}
    return {"Wait_for_alerts": {"type": "If", "runAfter": {}, "expression": cond, "actions": then, "else": {"actions": {}}}}


AFTER_WAIT = {"Wait_for_alerts": ["Succeeded", "Failed", "TimedOut"]}
WAITED = (" The playbook read the incident's alerts again for about two minutes when it started with none; a rule "
          "that maps nothing still has nothing to read.")


def _after(actions, dep):
    """Chains a dict of actions so that every root action (runAfter {}) runs after dep."""
    return {k: (dict(a, runAfter=dict(dep)) if not a.get("runAfter") else a) for k, a in actions.items()}


# --------------------------------------------------------------------------------------------- the three playbooks
ENTITIES = "coalesce(variables('Entities'), createArray())"


def entity_values(name, kind, prop):
    """A Filter and a Select: the incident's entities of one kind, as a list of one property. An account is sent as
    name@suffix when Sentinel split its UPN (lab evidence 595: quinn.lee alone matched no Abstract user_name)."""
    sel = f"@coalesce(item()?['properties']?['{prop}'], '')"
    if kind == "account":
        sel = ("@if(empty(coalesce(item()?['properties']?['upnSuffix'], '')), coalesce(item()?['properties']?['accountName'], ''), "
               "concat(item()?['properties']?['accountName'], '@', item()?['properties']?['upnSuffix']))")
    return {
        # Review finding 2.1: an entity without the property (an account mapped by SID, a host with no name) is left out,
        # and an IPv6 address never goes to the Ipv4 fields.
        f"Filter_{name}": {"type": "Query", "runAfter": {},
                           "inputs": {"from": f"@{ENTITIES}", "where": (
                               f"@and(equals(toLower(coalesce(item()?['kind'], '')), '{kind}'), "
                               f"not(empty(coalesce(item()?['properties']?['{prop}'], '')))"
                               + (", not(contains(coalesce(item()?['properties']?['address'], ''), ':'))" if kind == "ip" else "")
                               + ")")}},
        f"Select_{name}": {"type": "Select", "runAfter": {f"Filter_{name}": ["Succeeded"]},
                           "inputs": {"from": f"@body('Filter_{name}')", "select": sel}},
    }


def in_list(field, ftype, name):
    """One IS_IN_LIST condition over a Select's values, or none when the incident has no entity of that kind. IS_IN_LIST
    takes a comma-separated value; it is the operator that filters reliably on every field (EQUALS and CONTAINS on
    user_name can return the whole corpus)."""
    vals = f"join(body('Select_{name}'), ',')"
    return (f"if(empty(body('Select_{name}')), json('[]'), createArray(json(concat('{{\"field\":\"{field}\",\"field_type\":"
            f"\"{ftype}\",\"field_operation\":\"IS_IN_LIST\",\"value\":\"', replace(replace({vals}, '\\', '\\\\'), '\"', ''), '\"}}'))))")


def enrich_actions():
    """Round 7 (review finding 5): the search is scoped to the incident's entities: its IP addresses (source or
    destination), accounts and hosts. An incident with none of them is not searched, and the comment says so."""
    events = "coalesce(body('Search_Abstract_events')?['events'], json('[]'))"
    conds = (f"union({in_list('source_ipv4', 'Ipv4', 'IPs')}, {in_list('dest_ipv4', 'Ipv4', 'IPs')}, "
             f"{in_list('user_name', 'String', 'Accounts')}, {in_list('host_name', 'String', 'Hosts')})")
    gather = {**entity_values("IPs", "ip", "address"), **entity_values("Accounts", "account", "accountName"),
              **entity_values("Hosts", "host", "hostName")}
    search = {
        "Compute_window": {"type": "Compose", "runAfter": {},
                           "inputs": {"start_time": "@{addHours(utcNow(), mul(parameters('lookbackHours'), -1))}",
                                      "end_time": "@{utcNow()}"}},
        "Search_Abstract_events": abstract_call("post", "/v1/streamviewer/search", {
            "page_size": 25,
            "selected_fields": ["id", "@@timestamp", "severity", "product", "vendor", "message", "source_ipv4", "dest_ipv4",
                                "user_name", "host_name"],
            "condition": {"operator": "OR", "conditions": "@outputs('Entity_conditions')", "groups": []},
            "start_time": "@{outputs('Compute_window')['start_time']}", "end_time": "@{outputs('Compute_window')['end_time']}"},
            {"Compute_window": ["Succeeded"]}),
        "Add_comment_to_incident": sentinel_comment(
            "<h3>Abstract Security - Enrich Incident</h3><p>Abstract events from the last @{parameters('lookbackHours')} "
            "hours that share an entity with this incident (IP addresses: @{join(body('Select_IPs'), ', ')}; accounts: "
            "@{join(body('Select_Accounts'), ', ')}; hosts: @{join(body('Select_Hosts'), ', ')}): "
            f"<b>@{{length({events})}}</b> returned (at most 25). The matches:</p>"
            f"<pre>@{{substring(string({events}), 0, min(2800, length(string({events}))))}}</pre>",
            {"Search_Abstract_events": ["Succeeded"]}),
    }
    scoped = {
        **gather,
        "Entity_conditions": {"type": "Compose", "runAfter": {"Select_IPs": ["Succeeded"], "Select_Accounts": ["Succeeded"],
                                                              "Select_Hosts": ["Succeeded"]},
                              "inputs": f"@{conds}"},
        "Has_entities": {
            "type": "If", "runAfter": {"Entity_conditions": ["Succeeded"]},
            "expression": {"greater": ["@length(outputs('Entity_conditions'))", 0]},
            "actions": try_catch("Abstract Security - Enrich Incident", search),
            "else": {"actions": {"Comment_no_entities": sentinel_comment(
                "<p><b>Abstract Security - Enrich Incident</b>: this incident has no IP address, account or host entity, "
                "so there was nothing to search Abstract for. Map entities on the analytics rule to use this playbook." + WAITED + "</p>")}}},
    }
    gated = key_gate("Enrich Incident", "so this incident was not enriched with Abstract events.", scoped)
    return {**context_variables(entities=True),
            **_after(wait_for_alerts(entities=True), {"Init_entities": ["Succeeded"]}),
            **_after(gated, AFTER_WAIT)}


def verdict_actions():
    v = "coalesce(body('Get_verdict')?['verdict'], '')"
    c = "int(coalesce(body('Get_verdict')?['confidence'], 0))"
    verdict_comment = ("<h3>Abstract Security - ASTRO Verdict</h3><p><b>Verdict:</b> @{body('Get_verdict')?['verdict']} &nbsp; "
                       "<b>Confidence:</b> @{body('Get_verdict')?['confidence']}% (threshold @{parameters('verdictConfidenceThreshold')}%)</p>"
                       "<p>@{coalesce(body('Get_verdict')?['summary'], '')}</p>"
                       # No recommended actions: the line is left out rather than printed as [].
                       "@{if(empty(coalesce(body('Get_verdict')?['recommended_actions'], json('[]'))), '', "
                       "concat('<p><b>Recommended actions:</b></p><pre>', string(body('Get_verdict')?['recommended_actions']), '</pre>'))}"
                       "<p><i>Events analyzed: @{coalesce(body('Get_verdict')?['total_events_analyzed'], 0)} · IOCs enriched: "
                       "@{coalesce(body('Get_verdict')?['iocs_enriched'], 0)} · Abstract insight @{outputs('Get_Abstract_insight_id')}</i></p>")
    act = {
        "Comment_verdict": sentinel_comment(verdict_comment),
        "Label_verdict": sentinel_label(f"@{{concat('Abstract verdict: ', {v})}}", {"Comment_verdict": ["Succeeded"]}),
        "Malicious_raise_severity": {
            "type": "If", "runAfter": {"Label_verdict": ["Succeeded"]},
            "expression": {"or": [{"equals": [f"@{v}", x]} for x in MALICIOUS]},
            "actions": {"Update_incident_severity": sentinel_update({"severity": "High"})},
            "else": {"actions": {"Benign_close": {
                "type": "If", "runAfter": {},
                "expression": {"and": [{"equals": ["@parameters('verdictCloseBenign')", True]},
                                       {"or": [{"equals": [f"@{v}", x]} for x in FALSE_POSITIVE + BENIGN]}]},
                "actions": {"Close_incident": sentinel_update({
                    "status": "Closed",
                    "classification": {
                        "ClassificationAndReason": f"@{{if(or(equals({v}, 'False-Positive'), equals({v}, 'FALSE_POSITIVE')), 'FalsePositive - IncorrectAlertLogic', 'BenignPositive - SuspiciousButExpected')}}",
                        "ClassificationReasonText": f"@{{concat('Closed by Abstract Security - ASTRO Verdict: ', {v}, ' at ', string({c}), '% confidence (threshold ', string(parameters('verdictConfidenceThreshold')), '%).')}}"}})},
                "else": {"actions": {}}}}}},
    }
    guard = {
        "Verdict_ready": {
            "type": "If", "runAfter": {"Poll_until_complete": ["Succeeded"]},
            "expression": {"equals": ["@outputs('Get_verdict')?['statusCode']", 200]},
            "actions": {"Confidence_guard": {
                "type": "If", "runAfter": {},
                # Act only on a documented verdict, above 0 and at least the threshold. Confidence 0 is what the API
                # returns for an insight nothing examined, so it is never acted on whatever the threshold.
                "expression": {"and": [
                    {"greater": [f"@{c}", 0]},
                    {"greaterOrEquals": [f"@{c}", "@parameters('verdictConfidenceThreshold')"]},
                    {"or": [{"equals": [f"@{v}", x]} for x in KNOWN_VERDICTS]}]},
                "actions": act,
                "else": {"actions": {"Label_below_threshold": sentinel_label("Abstract verdict: below threshold",
                                                                              {"Comment_below_threshold": ["Succeeded"]}),
                                     "Comment_below_threshold": sentinel_comment(
                    "<p><b>Abstract Security - ASTRO Verdict</b>: ASTRO answered <b>@{coalesce(body('Get_verdict')?['verdict'], 'no verdict')}</b> "
                    "at <b>@{coalesce(body('Get_verdict')?['confidence'], 0)}%</b> confidence, below the "
                    "@{parameters('verdictConfidenceThreshold')}% threshold (a confidence of 0 is never acted on). No verdict was "
                    "recorded and the incident was not changed. Abstract insight @{outputs('Get_Abstract_insight_id')}.</p>")}}}},
            "else": {"actions": {"Comment_still_running": sentinel_comment(
                "<p><b>Abstract Security - ASTRO Verdict</b>: the verdict for Abstract insight @{outputs('Get_Abstract_insight_id')} "
                "was still running after 15 minutes. No verdict was recorded; see the insight in Abstract.</p>")}}},
    }
    try_actions = {
        "Start_verdict_workflow": abstract_call("post", "/v1/ase/workflows/verdict",
                                                {"insight_id": "@{outputs('Get_Abstract_insight_id')}"},
                                                {}, async_off=True),
        "Poll_until_complete": {
            "type": "Until", "runAfter": {"Start_verdict_workflow": ["Succeeded"]},
            "expression": "@equals(outputs('Get_verdict')?['statusCode'], 200)",
            "limit": {"count": 60, "timeout": "PT15M"},
            "actions": {
                "Delay_15s": {"type": "Wait", "runAfter": {}, "inputs": {"interval": {"count": 15, "unit": "Second"}}},
                "Get_verdict": abstract_call(
                    "get", "/v1/ase/workflows/verdict/@{encodeURIComponent(body('Start_verdict_workflow')?['task_id'])}",
                    None, {"Delay_15s": ["Succeeded"]}, async_off=True)}},
        **guard,
    }
    # Round 7 (review finding 2): ASTRO verdicts are for Abstract insights, whose ids are 10-character nanoids. A finding
    # or event id (26 characters, as the High or Critical rule and the destination's findings carry; measured on QA1:
    # finding events have rule, matched_rules and related_events but no insight id) is not sent.
    is_insight = {"Is_insight_id": {
        "type": "If", "runAfter": {},
        "expression": {"equals": ["@length(string(outputs('Get_Abstract_insight_id')))", 10]},
        "actions": try_catch("Abstract Security - ASTRO Verdict", try_actions),
        "else": {"actions": {"Comment_not_an_insight": sentinel_comment(
            "<p><b>Abstract Security - ASTRO Verdict</b> ran, but <code>AbstractInsightId</code> on this incident is "
            "<code>@{outputs('Get_Abstract_insight_id')}</code>, an Abstract event or finding id, not an insight id "
            "(10 characters). ASTRO verdicts are for insights, so no verdict was requested. Open the matching insight in "
            "Abstract for its verdict.</p>")}}}}
    body = {"Has_insight_id": {
        "type": "If", "runAfter": {},
        "expression": {"not": {"equals": ["@outputs('Get_Abstract_insight_id')", ""]}},
        "actions": is_insight,
        "else": {"actions": {"Comment_no_mapping": sentinel_comment(
            "<p><b>Abstract Security - ASTRO Verdict</b> ran, but no <code>AbstractInsightId</code> custom detail was found "
            "on this incident's alerts, so no verdict was requested. The Abstract Security - Finding rule maps it; map it on "
            "other rules to use this playbook with them." + WAITED + "</p>")}}}}
    return {**context_variables(),
            **_after(wait_for_alerts(), {"Init_alerts": ["Succeeded"]}),
            "Get_Abstract_insight_id": {"type": "Compose", "runAfter": dict(AFTER_WAIT), "inputs": f"@{alert_detail('AbstractInsightId')}"},
            **{k: dict(a, runAfter={"Get_Abstract_insight_id": ["Succeeded"]})
               for k, a in key_gate("ASTRO Verdict", "so no ASTRO verdict was requested for this incident.", body).items()}}


# The analytics rules whose alerts carry SrcIpAddr. build_content.py derives the Tune automation rule's scope from the
# rules themselves; test_tune_scope_r7.py fails when this list and that scope differ.
SOURCE_ADDRESS_RULES = ["Abstract Security - High or Critical event",
                        "Abstract Security - Repeated auth failures followed by success"]
P_AVRO = "security.abs.rules.avro.state."
# The filter list is read newest first; a page this size covers every filter a tenant is likely to hold.
FILTER_PAGE = 1000


def keep_unless_ip(kind):
    """The engine's own tuning-filter shape (what the Abstract console writes; GET /v2/rule-tuning-filters/ on ACME and
    QA1). A tuning filter KEEPS what it matches: a finding is created only for events the filter matches (lab evidence
    242). So "stop alerting on this address" is: the address is empty, or it is not this address. An event with no
    address keeps alerting."""
    field = {"field_path": f"source_ip{kind}", "field_type": f"IP{kind.upper()}"}
    unary, binary = f"{P_AVRO}Compare_IP{kind}", f"{P_AVRO}Compare_IP{kind}_IP{kind}"
    return {"order": 0, "operator": "ALL", "conditions": [], "combinations": [{
        "order": 0, "operator": "ANY",
        "conditions": [
            {"field": field, "order": 0, "comparison": {unary: {"operator": "IS_NULL"}}},
            {"field": field, "order": 1, "comparison": {unary: {"operator": "IS_EMPTY"}}},
            {"field": field, "order": 2, "comparison": {binary: {"target": {"string": "@{outputs('Filter_address')}"},
                                                                  "operator": "DOES_NOT_EQUAL"}}}],
        "combinations": [], "jqConditions": [], "modelConditions": [], "orderedConditions": []}],
        "jqConditions": [], "modelConditions": [], "orderedConditions": []}


def tune_actions():
    # SrcIpAddr is coalesce(source_ipv4, source_ipv6, source_address); an IPv4 address can carry a :port.
    is_v4 = "contains(outputs('Get_source_ip'), '.')"
    title = "@{concat('Sentinel false positive: stop alerting on source address ', outputs('Filter_address'))}"
    match = ("@or(equals(item()?['title'], outputs('Filter_title')), "
             "and(contains(string(item()?['tuning_filter_combination']), 'DOES_NOT_EQUAL'), "
             "contains(string(item()?['tuning_filter_combination']), concat('\"', outputs('Filter_address'), '\"'))))")
    created = "body('Create_tuning_filter')?['nanoid']"
    existing = "first(body('Same_filter'))?['nanoid']"
    try_actions = {
        "List_tuning_filters": abstract_call("get", "/v2/rule-tuning-filters/", None, {}, queries={"page_size": FILTER_PAGE}),
        "Same_filter": {"type": "Query", "runAfter": {"List_tuning_filters": ["Succeeded"]},
                        "inputs": {"from": "@coalesce(body('List_tuning_filters')?['items'], json('[]'))", "where": match}},
        "Already_exists": {
            "type": "If", "runAfter": {"Same_filter": ["Succeeded"]},
            "expression": {"greater": ["@length(body('Same_filter'))", 0]},
            # A retried run, or a second incident for the same address, finds the filter it made before.
            "actions": {},
            "else": {"actions": {"Create_tuning_filter": abstract_call(
                "post", "/v2/rule-tuning-filters/",
                {"title": "@{outputs('Filter_title')}",
                 "tuning_filter_combination": f"@if({is_v4}, outputs('Keep_unless_ipv4'), outputs('Keep_unless_ipv6'))"}, {})}}},
        "Comment_result": sentinel_comment(
            "<h3>Abstract Security - Tune at Source</h3><p>Incident classified <b>@{outputs('Read_classification')}</b>. "
            f"Abstract tuning filter <b>@{{coalesce({created}, {existing})}}</b> @{{if(greater(length(body('Same_filter')), 0), "
            "'already existed for this address (an earlier incident or an earlier run of this one), so no new one was created', "
            "'was created')}. A rule it is attached to stops creating "
            "findings for source address @{outputs('Filter_address')} and keeps alerting on every other address and on events "
            "with no address. It changes nothing until it is attached to a rule in Abstract (Rules &gt; the rule &gt; Tuning "
            "filters).</p>",
            {"Already_exists": ["Succeeded"]}),
        "Label_tuned": sentinel_label("Abstract tuning filter created", {"Comment_result": ["Succeeded"]}),
    }
    prep = {
        "Filter_address": {"type": "Compose", "runAfter": {},
                           "inputs": f"@{{if({is_v4}, first(split(outputs('Get_source_ip'), ':')), outputs('Get_source_ip'))}}"},
        "Filter_title": {"type": "Compose", "runAfter": {"Filter_address": ["Succeeded"]}, "inputs": title},
        "Keep_unless_ipv4": {"type": "Compose", "runAfter": {"Filter_title": ["Succeeded"]}, "inputs": keep_unless_ip("v4")},
        "Keep_unless_ipv6": {"type": "Compose", "runAfter": {"Keep_unless_ipv4": ["Succeeded"]}, "inputs": keep_unless_ip("v6")},
    }
    has_ip = {"Has_source_ip": {
        "type": "If", "runAfter": {},
        "expression": {"not": {"equals": ["@outputs('Get_source_ip')", ""]}},
        "actions": {**prep, **try_catch("Abstract Security - Tune at Source", try_actions, {"Keep_unless_ipv6": ["Succeeded"]})},
        "else": {"actions": {"Comment_no_ip": sentinel_comment(
            "<p><b>Abstract Security - Tune at Source</b> ran (incident classified <b>@{outputs('Read_classification')}</b>), "
            "but this incident's alerts carry no source address (no <code>SrcIpAddr</code> custom detail), so no tuning "
            "filter was created. The rules whose alerts carry one are " + " and ".join(SOURCE_ADDRESS_RULES) + "; the "
            "automation rule runs this playbook on their incidents alone. For other incidents, tune the rule in "
            "Abstract." + WAITED + "</p>")}}}}
    gated = key_gate("Tune at Source", "so no tuning filter was created in Abstract for this incident (classified "
                     "<b>@{outputs('Read_classification')}</b>).", has_ip)
    return {
        **context_variables(),
        "Read_classification": {"type": "Compose", "runAfter": {"Init_alerts": ["Succeeded"]},
                                "inputs": "@coalesce(triggerBody()?['object']?['properties']?['classification'], '')"},
        "Is_false_positive": {
            "type": "If", "runAfter": {"Read_classification": ["Succeeded"]},
            "expression": {"or": [{"equals": ["@outputs('Read_classification')", "FalsePositive"]},
                                  {"equals": ["@outputs('Read_classification')", "BenignPositive"]}]},
            "actions": {**wait_for_alerts(),
                        "Get_source_ip": {"type": "Compose", "runAfter": dict(AFTER_WAIT), "inputs": f"@{alert_detail('SrcIpAddr')}"},
                        **{k: dict(a, runAfter={"Get_source_ip": ["Succeeded"]}) for k, a in gated.items()}},
            "else": {"actions": {}}},
    }


PLAYBOOKS = {
    "Abstract-Enrich-Incident": {"deployment": "abstract-playbook-enrich", "actions": enrich_actions,
                                 "extra": {"lookbackHours": {"type": "int", "defaultValue": 24}}},
    "Abstract-Verdict": {"deployment": "abstract-playbook-verdict", "actions": verdict_actions,
                         "extra": {"verdictConfidenceThreshold": {"type": "int", "defaultValue": 80, "minValue": 1, "maxValue": 100},
                                   "verdictCloseBenign": {"type": "bool", "defaultValue": False}}},
    "Abstract-Tune-At-Source": {"deployment": "abstract-playbook-tune", "actions": tune_actions, "extra": {}},
}


def playbook_template(name):
    """Nested template for one playbook: its two connections and the Logic App."""
    pb = PLAYBOOKS[name]
    extra = copy.deepcopy(pb["extra"])
    params = {
        "PlaybookName": {"type": "string", "defaultValue": name},
        "abstractVendorAccountId": {"type": "string"},
        "keyVaultSecretUri": {"type": "string", "metadata": {"description": "Key Vault secret URI of the Abstract API key (with ?api-version). The playbook calls Abstract when it is set; it does not read the secret. The key is on the playbook's Abstract connection, written from Key Vault at deployment, so after rotating the secret run the deployment again."}},
        **extra,
        "connectorName": {"type": "string", "defaultValue": CONNECTOR_NAME},
        "location": {"type": "string", "metadata": {"description": "Region of the playbook's Logic App and API connections."}},
        # Round 7 (lab evidence 550): the connection used to be written with no key on every deployment, which blanked a key
        # set earlier. The key now goes on in the same write, and keepAbstractConnection leaves an existing connection alone.
        "abstractApiKey": {"type": "securestring", "defaultValue": "", "metadata": {"description": (
            "The Abstract API key, set on the playbook's Abstract connection as Bearer <key> in the same write that creates it. "
            "Empty writes the connection with no key, unless keepAbstractConnection is true.")}},
        "keepAbstractConnection": {"type": "bool", "defaultValue": False, "metadata": {"description": (
            "True leaves the playbook's existing Abstract connection, and the key on it, as it is. Use it on a rerun that "
            "gives no key, so the key set earlier is not wiped. False writes the connection, with abstractApiKey when given.")}},
    }
    wf_params = {"$connections": {"type": "Object"}, "abstractVendorAccountId": {"type": "string"},
                 "keyVaultSecretUri": {"type": "string"}}
    wf_values = {"abstractVendorAccountId": {"value": "[parameters('abstractVendorAccountId')]"},
                 "keyVaultSecretUri": {"value": "[parameters('keyVaultSecretUri')]"}}
    for k, v in extra.items():
        wf_params[k] = {"type": "Int" if v["type"] == "int" else "Bool"}
        wf_values[k] = {"value": f"[parameters('{k}')]"}
    return {
        "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
        "contentVersion": "1.0.0.0",
        "parameters": params,
        "variables": {"AzureSentinelConnectionName": "[concat('azuresentinel-', parameters('PlaybookName'))]",
                      "AbstractConnectionName": "[concat('abstractsecurity-', parameters('PlaybookName'))]"},
        "resources": [
            {"type": "Microsoft.Web/connections", "apiVersion": "2016-06-01", "name": "[variables('AzureSentinelConnectionName')]",
             "location": "[parameters('location')]", "kind": "V1",
             "properties": {"displayName": "[variables('AzureSentinelConnectionName')]", "customParameterValues": {},
                            "parameterValueType": "Alternative",
                            "api": {"id": "[concat('/subscriptions/', subscription().subscriptionId, '/providers/Microsoft.Web/locations/', parameters('location'), '/managedApis/azuresentinel')]"}}},
            {"type": "Microsoft.Web/connections", "apiVersion": "2016-06-01", "name": "[variables('AbstractConnectionName')]",
             "location": "[parameters('location')]", "condition": "[not(parameters('keepAbstractConnection'))]",
             "properties": {"displayName": "[variables('AbstractConnectionName')]",
                            "parameterValues": "[if(empty(parameters('abstractApiKey')), json('{}'), createObject('api_key', concat('Bearer ', parameters('abstractApiKey'))))]",
                            "api": {"id": "[resourceId('Microsoft.Web/customApis', parameters('connectorName'))]"}}},
            {"type": "Microsoft.Logic/workflows", "apiVersion": "2019-05-01", "name": "[parameters('PlaybookName')]",
             "location": "[parameters('location')]", "identity": {"type": "SystemAssigned"},
             "tags": {"hidden-SentinelTemplateName": name, "hidden-SentinelTemplateVersion": "2.0"},
             "dependsOn": ["[resourceId('Microsoft.Web/connections', variables('AzureSentinelConnectionName'))]",
                           "[resourceId('Microsoft.Web/connections', variables('AbstractConnectionName'))]"],
             "properties": {
                 "state": "Enabled",
                 "definition": {
                     "$schema": "https://schema.management.azure.com/providers/Microsoft.Logic/schemas/2016-06-01/workflowdefinition.json#",
                     "contentVersion": "1.0.0.0", "parameters": wf_params,
                     "triggers": {"Microsoft_Sentinel_incident": {
                         "type": "ApiConnectionWebhook",
                         "inputs": {"body": {"callback_url": "@{listCallbackUrl()}"},
                                    "host": {"connection": {"name": SENTINEL}}, "path": "/incident-creation"}}},
                     "actions": pb["actions"](), "outputs": {}},
                 "parameters": {
                     "$connections": {"value": {
                         "azuresentinel": {"connectionId": "[resourceId('Microsoft.Web/connections', variables('AzureSentinelConnectionName'))]",
                                           "connectionName": "[variables('AzureSentinelConnectionName')]",
                                           "id": "[concat('/subscriptions/', subscription().subscriptionId, '/providers/Microsoft.Web/locations/', parameters('location'), '/managedApis/azuresentinel')]",
                                           "connectionProperties": {"authentication": {"type": "ManagedServiceIdentity"}}},
                         "abstractsecurity": {"connectionId": "[resourceId('Microsoft.Web/connections', variables('AbstractConnectionName'))]",
                                              "connectionName": "[variables('AbstractConnectionName')]",
                                              "id": "[resourceId('Microsoft.Web/customApis', parameters('connectorName'))]"}}},
                     **wf_values}}},
        ],
        "outputs": {"principalId": {"type": "string",
                                    "value": "[reference(resourceId('Microsoft.Logic/workflows', parameters('PlaybookName')), '2019-05-01', 'full').identity.principalId]"}},
    }


if __name__ == "__main__":
    print(json.dumps({"connector": connector_template(), **{n: playbook_template(n) for n in PLAYBOOKS}}, indent=1)[:4000])
