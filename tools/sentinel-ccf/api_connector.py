"""The Abstract API connector (CCF RestApiPoller): four pollers, one connector page, one Data Collection Rule.

Imported by build.py, which wraps it in the Content-hub package skeleton (pull/mainTemplate.json). Every endpoint and
field here was read from the merged spec (Abstracts APIPhany/openapi/openapi.complete.json) and then captured from a
real tenant before it was written down (lab/evidence 350-353):

  poller     endpoint                                   table                 what it is for
  insights   GET /v1/insights/?sort=-created_at         AbstractInsights_CL   every insight's latest state, with its
                                                        ASimAlertEventLogs    detected / investigated / closed times
  rules      GET /v3/rules/ (paged, 500 a page)         AbstractRules_CL      the rule list: enabled, state, severity, MITRE
  volume     GET /v1/dashboard/metrics?timeframe=1D     AbstractVolume_CL     hourly data volume, reduction and findings
  mttx       GET /v1/insights/dashboard/mttx            AbstractMttx_CL       Abstract's own MTTD / MTTA / MTTI / MTTR

Measured facts the design rests on (2026-12-05, evidence 350-353):
- /v1/insights/ has no time filter except day-granular created_date, so it is not paged (a walk would read the whole
  insight history every poll). One call takes the newest 1000 by created_at (1000 is the API's maximum page size).
  It sorts by -created_at, not -updated_at: insights never updated have a null updated_at, which sorts first with no
  tie-breaker and reshuffles between calls (API-RESEARCH.md, measured on QA1 2026-12-05). Each poll re-sends that
  page, so the workbooks read the latest row per insight (arg_max). The ASIM alert flow keeps insights updated in the
  last 20 minutes on a 15-minute poll; the 5-minute overlap protects against late polls, so insights updated in the
  5 minutes before a poll land twice. Readers that need one row per insight should use
  `arg_max(TimeGenerated, *) by EventOriginalUid`.
- /v3/rules/ is walked with CountBasedPaging, 500 a page, page numbers from 1 (zeroBasedIndexing false; the API answers
  page_number=0 with 422) and sorted by created_at ascending. Never by name: names repeat and the sort has no
  tie-breaker, so a page boundary repeats one rule and misses another (API-RESEARCH.md). No totalResultsJsonPath or
  hasNextFlagJsonPath: the API has neither a page count nor a has-next flag, and CCF stops on a short page.
- /v3/rules/ returns no hit count per rule (sort_by=finding_count is accepted, no count field comes back), and
  /v2/rules/metrics needs rule ids, which one poller cannot supply. Hits per rule are counted in Sentinel instead,
  from insights whose created_by_entity_type is 'rule' (created_by_entity_id is the rule's nanoid).
- /v3/pipelines/metrics/ needs pipeline ids (no id returns {}), so per-pipeline in/out cannot be polled by one call;
  /v1/dashboard/metrics returns the tenant-wide hourly series as flat arrays, which a poller can take.
"""
import copy


DEF_ID = "AbstractSecurityApi"
CONN_ID = "AbstractSecurityApiConnections"
SOLUTION_NAME = "Abstract Security API connector"
TITLE = "Abstract Security (API connector)"
# The rule in the stored contentTemplate, which is the one the portal's Connect reads. Connect writes its own rule from it,
# Microsoft-Sentinel-<this name>-<first 12 characters of the workspace's customer id>: 32 characters more, of Azure's 64.
# So this name is short and fixed, and Connect's rule is still one per workspace (test_ccf_connect.py).
DCR_NAME = "Abstract-Api-DCR"
# The rule the deployment itself makes. One per workspace: a fixed name let a second workspace in the same resource group
# take the first one's rule over (lab evidence 603). DCR names are at most 64 characters, so the workspace is cut at 47.
DEPLOYED_DCR_NAME = "[concat('Abstract-Api-DCR-', take(parameters('workspace'), 47))]"
DEFAULT_BASE = "https://api.abstractsecurity.app"
DEST = "abstractSentinelWorkspace"
DCE_ID = "[variables('dataCollectionEndpointId1')]"
WS_ID = "[variables('workspaceResourceId')]"

INSIGHTS, RULES, VOLUME, MTTX = "AbstractInsights_CL", "AbstractRules_CL", "AbstractVolume_CL", "AbstractMttx_CL"

# Poll intervals (minutes) and page sizes as shipped. The lab proof ran the same pollers with a 5-minute window so two
# cycles fit in the test (lab/prove_api_connector.py --window).
WINDOWS = {"insights": 15, "rules": 60, "volume": 60, "mttx": 60}
INSIGHTS_PAGE = 1000
RULES_PAGE = 500

# ------------------------------------------------------------------------------------------------ stream declarations
STREAMS = {
    "insights": ("Custom-AbstractApiInsights", [
        ("id", "long"), ("nanoid", "string"), ("title", "string"), ("status", "string"), ("severity", "string"),
        ("summary", "string"), ("created_at", "datetime"), ("updated_at", "datetime"), ("detected_at", "datetime"),
        ("investigation_started_at", "datetime"), ("verdict_at", "datetime"), ("closed_at", "datetime"),
        ("reopened_at", "datetime"), ("created_by_entity_type", "string"), ("created_by_entity_id", "string"),
        ("created_by_user", "dynamic"), ("assignees", "dynamic"), ("categories", "dynamic"),
        ("mitre_attack_techniques", "dynamic"), ("count_events", "int"), ("priority_score", "dynamic"),
        ("resolution", "string"), ("verdict", "dynamic"), ("tags", "dynamic")]),
    "rules": ("Custom-AbstractApiRules", [
        ("nanoid", "string"), ("engine_rule_id", "string"), ("name", "string"), ("description", "string"),
        ("tags", "dynamic"), ("state", "string"), ("severity", "string"), ("type", "string"), ("rule_type", "string"),
        ("event_categories", "dynamic"), ("mitre_attack_techniques", "dynamic"), ("is_enabled", "boolean"),
        ("is_applied", "boolean"), ("execution_mode", "string"), ("run_on", "string"), ("created_at", "datetime"),
        ("updated_at", "datetime"), ("rule_version", "int"), ("tuning_filters", "dynamic"),
        ("base_shared_content_id", "string")]),
    "volume": ("Custom-AbstractApiVolume", [("id", "string"), ("type", "string"), ("key", "string"), ("data", "real")]),
    "mttx": ("Custom-AbstractApiMttx", [("mttd", "dynamic"), ("mtta", "dynamic"), ("mtti", "dynamic"), ("mttr", "dynamic"),
                                        ("investigations", "int")]),
}

# ------------------------------------------------------------------------------------------------- table columns
COLUMNS = {
    INSIGHTS: [("TimeGenerated", "datetime"), ("InsightId_s", "string"), ("InsightNumericId_d", "real"), ("Title_s", "string"),
               ("Status_s", "string"), ("Severity_s", "string"), ("PriorityScore_s", "string"), ("Summary_s", "string"),
               ("Categories_s", "string"), ("MitreTechniques_s", "string"), ("CountEvents_d", "real"), ("Resolution_s", "string"),
               ("CreatedBy_s", "string"), ("CreatedByEntityType_s", "string"), ("CreatedByEntityId_s", "string"),
               ("AbstractCreatedAt_t", "datetime"), ("AbstractUpdatedAt_t", "datetime"), ("DetectedAt_t", "datetime"),
               ("InvestigationStartedAt_t", "datetime"), ("VerdictAt_t", "datetime"), ("ClosedAt_t", "datetime"),
               ("ReopenedAt_t", "datetime"), ("Tags_s", "string"), ("Raw", "dynamic")],
    RULES: [("TimeGenerated", "datetime"), ("RuleId_s", "string"), ("EngineRuleId_s", "string"), ("Name_s", "string"),
            ("Description_s", "string"), ("Severity_s", "string"), ("State_s", "string"), ("Type_s", "string"),
            ("RuleType_s", "string"), ("Enabled_b", "boolean"), ("Applied_b", "boolean"), ("ExecutionMode_s", "string"),
            ("RunOn_s", "string"), ("Managed_b", "boolean"), ("Tags_s", "string"), ("EventCategories_s", "string"),
            ("MitreTechniques", "dynamic"), ("TuningFilterCount_d", "real"), ("RuleVersion_d", "real"),
            ("AbstractCreatedAt_t", "datetime"), ("AbstractUpdatedAt_t", "datetime")],
    VOLUME: [("TimeGenerated", "datetime"), ("Metric_s", "string"), ("Hour_t", "datetime"), ("Value_d", "real")],
    MTTX: [("TimeGenerated", "datetime"), ("Timeframe_s", "string"), ("MttdSeconds_d", "real"), ("MttdCount_d", "real"),
           ("MttaSeconds_d", "real"), ("MttaCount_d", "real"), ("MttiSeconds_d", "real"), ("MttiCount_d", "real"),
           ("MttrSeconds_d", "real"), ("MttrCount_d", "real"), ("Investigations_d", "real")],
}

# ------------------------------------------------------------------------------------------------ transformations
# TimeGenerated is the poll time for every table: the row is a snapshot of the API at that moment.
INSIGHTS_KQL = "\n".join([
    "source",
    "| project TimeGenerated = now(), InsightId_s = tostring(nanoid), InsightNumericId_d = todouble(['id']), Title_s = tostring(['title']),",
    "  Status_s = tostring(status), Severity_s = tostring(severity), PriorityScore_s = tostring(priority_score.score),",
    "  Summary_s = tostring(summary), Categories_s = strcat_array(categories, ','), MitreTechniques_s = tostring(mitre_attack_techniques),",
    "  CountEvents_d = todouble(count_events), Resolution_s = tostring(resolution), CreatedBy_s = tostring(created_by_user.username),",
    "  CreatedByEntityType_s = tostring(created_by_entity_type), CreatedByEntityId_s = tostring(created_by_entity_id),",
    "  AbstractCreatedAt_t = todatetime(created_at), AbstractUpdatedAt_t = todatetime(updated_at),",
    "  DetectedAt_t = todatetime(detected_at), InvestigationStartedAt_t = todatetime(investigation_started_at),",
    "  VerdictAt_t = todatetime(verdict_at), ClosedAt_t = todatetime(closed_at), ReopenedAt_t = todatetime(reopened_at),",
    "  Tags_s = strcat_array(tags, ','),",
    "  Raw = bag_pack('id', ['id'], 'nanoid', nanoid, 'status', status, 'severity', severity, 'resolution', resolution, 'verdict', verdict, 'tags', tags)",
])
# ASIM AlertEvent (schema 0.1). Keeps insights updated in the last 20 minutes on a 15-minute poll: the 5-minute overlap
# protects against late polls and repeats updates from the last 5 minutes before a poll. Readers that need one row per
# insight should use `arg_max(TimeGenerated, *) by EventOriginalUid`.
# AbstractEventId and AbstractInsightId carry the insight's nanoid, so the Finding rule sees these alerts and the Verdict
# playbook gets an insight id it can use (round 7).
ALERT_KQL = "\n".join([
    "source",
    "| where todatetime(updated_at) > now() - 20m",
    "| extend _sev = tolower(tostring(severity))",
    "| project TimeGenerated = todatetime(updated_at), EventStartTime = todatetime(created_at), EventEndTime = todatetime(updated_at),",
    "  EventCount = toint(1), EventType = 'Alert', EventSubType = 'Threat', EventResult = 'NA', EventSchemaVersion = '0.1',",
    "  EventProduct = 'Abstract Security', EventVendor = 'Abstract Security', EventOriginalUid = tostring(nanoid),",
    "  EventOriginalType = tostring(created_by_entity_type), EventOriginalSeverity = tostring(severity),",
    "  EventSeverity = case(_sev in ('critical', 'high'), 'High', _sev == 'medium', 'Medium', _sev == 'low', 'Low', 'Informational'),",
    "  EventMessage = tostring(summary), AlertId = tostring(nanoid), AlertName = tostring(['title']), AlertDescription = tostring(summary),",
    "  AlertOriginalStatus = tostring(status),",
    "  AlertStatus = case(tolower(tostring(status)) == 'open', 'New', tolower(tostring(status)) in ('closed', 'resolved'), 'Closed', 'In Progress'),",
    "  AlertVerdict = tostring(verdict), AttackTechniques = tostring(mitre_attack_techniques),",
    "  DetectionMethod = tostring(created_by_entity_type), RuleName = tostring(created_by_entity_id),",
    "  AdditionalFields = bag_pack('AbstractEventId', tostring(nanoid), 'AbstractInsightId', tostring(nanoid), 'categories', categories, 'count_events', count_events, 'resolution', resolution, 'priority_score', priority_score, 'tags', tags)",
])
RULES_KQL = "\n".join([
    "source",
    "| project TimeGenerated = now(), RuleId_s = tostring(nanoid), EngineRuleId_s = tostring(engine_rule_id), Name_s = tostring(['name']),",
    "  Description_s = tostring(description), Severity_s = tostring(severity), State_s = tostring(state), Type_s = tostring(['type']),",
    "  RuleType_s = tostring(rule_type), Enabled_b = tobool(is_enabled), Applied_b = tobool(is_applied),",
    "  ExecutionMode_s = tostring(execution_mode), RunOn_s = tostring(run_on), Managed_b = isnotempty(tostring(base_shared_content_id)),",
    "  Tags_s = strcat_array(tags, ','), EventCategories_s = strcat_array(event_categories, ','), MitreTechniques = mitre_attack_techniques,",
    "  TuningFilterCount_d = todouble(array_length(tuning_filters)), RuleVersion_d = todouble(rule_version),",
    "  AbstractCreatedAt_t = todatetime(created_at), AbstractUpdatedAt_t = todatetime(updated_at)",
])
VOLUME_KQL = "\n".join([
    "source",
    "| project TimeGenerated = now(), Metric_s = tostring(['type']), Hour_t = todatetime(['key']), Value_d = todouble(data)",
])
MTTX_KQL = "\n".join([
    "source",
    "| project TimeGenerated = now(), Timeframe_s = '30d',",
    "  MttdSeconds_d = todouble(mttd.seconds), MttdCount_d = todouble(mttd['count']),",
    "  MttaSeconds_d = todouble(mtta.seconds), MttaCount_d = todouble(mtta['count']),",
    "  MttiSeconds_d = todouble(mtti.seconds), MttiCount_d = todouble(mtti['count']),",
    "  MttrSeconds_d = todouble(mttr.seconds), MttrCount_d = todouble(mttr['count']),",
    "  Investigations_d = todouble(investigations)",
])


def flow(stream_key, kql, out):
    return {"streams": [STREAMS[stream_key][0]], "destinations": [DEST], "transformKql": kql, "outputStream": out}


DCR = {
    "name": DCR_NAME,
    "apiVersion": "2022-06-01",
    "type": "Microsoft.Insights/dataCollectionRules",
    "location": "[parameters('workspace-location')]",
    "kind": None,
    "properties": {
        "dataCollectionEndpointId": DCE_ID,
        "streamDeclarations": {name: {"columns": [{"name": c, "type": t} for c, t in cols]} for name, cols in STREAMS.values()},
        "destinations": {"logAnalytics": [{"workspaceResourceId": WS_ID, "name": DEST}]},
        "dataFlows": [
            flow("insights", INSIGHTS_KQL, f"Custom-{INSIGHTS}"),
            flow("insights", ALERT_KQL, "Microsoft-ASimAlertEventLogs"),
            flow("rules", RULES_KQL, f"Custom-{RULES}"),
            flow("volume", VOLUME_KQL, f"Custom-{VOLUME}"),
            flow("mttx", MTTX_KQL, f"Custom-{MTTX}"),
        ],
    },
}


def _table(name, cols):
    return {"name": name, "apiVersion": "2025-07-01", "type": "Microsoft.OperationalInsights/workspaces/tables",
            "location": "[parameters('workspace-location')]", "kind": None,
            "properties": {"schema": {"name": name, "columns": [
                {"name": c, "type": "dateTime" if t == "datetime" else t} for c, t in cols]}}}


TABLES = [_table(n, c) for n, c in COLUMNS.items()]


def deployable(package_resources=None):
    """The DCR and the tables as top-level resources of the package (the mainTemplate copies are never deployed)."""
    tables = []
    for t in TABLES:
        x = copy.deepcopy(t)
        x["name"] = f"[concat(parameters('workspace'), '/{t['name']}')]"
        x.pop("kind", None)
        tables.append(x)
    # The DCR names a data collection endpoint called after the workspace, the CCF convention ("Only one DCE is created
    # per log analytics workspace DCR deployment. Every DCR deployed for a Microsoft Sentinel workspace uses the same
    # DCE", learn.microsoft.com/azure/sentinel/create-codeless-connector). Nothing else creates it: measured 2026-12-06,
    # the DCR is refused with InvalidEndpoint on a Sentinel workspace without it (lab evidence 603). So this package
    # makes it, public, in the workspace's region; a workspace that already has one keeps it under the same name.
    dce = {"type": "Microsoft.Insights/dataCollectionEndpoints", "apiVersion": "2022-06-01",
           "name": "[parameters('workspace')]", "location": "[parameters('workspace-location')]",
           "properties": {"networkAcls": {"publicNetworkAccess": "Enabled"}}}
    dcr = copy.deepcopy(DCR)
    dcr["name"] = DEPLOYED_DCR_NAME
    dcr.pop("kind", None)
    dcr["dependsOn"] = ([f"[resourceId('Microsoft.OperationalInsights/workspaces/tables', parameters('workspace'), '{t['name']}')]"
                         for t in TABLES] + ["[resourceId('Microsoft.Insights/dataCollectionEndpoints', parameters('workspace'))]"])
    return tables + [dce, dcr]

# ------------------------------------------------------------------------------------------------------- pollers
REQUESTS = {
    # key: (path, query parameters, events JSON paths, data type)
    "insights": ("/v1/insights/", {"sort": "-created_at", "page_size": str(INSIGHTS_PAGE)}, ["$.insights"], INSIGHTS),
    "rules": ("/v3/rules/", {"page_number": "1", "page_size": str(RULES_PAGE), "sort_by": "created_at", "sort_order": "ASC"}, ["$.items"], RULES),
    "volume": ("/v1/dashboard/metrics", {"timeframe": "1D"},
               ["$.dashboard_metrics.data_volume.value", "$.dashboard_metrics.data_reduction.value",
                "$.dashboard_metrics.total_findings.value"], VOLUME),
    "mttx": ("/v1/insights/dashboard/mttx", {"timeframe": "30d"}, ["$"], MTTX),
}

# Paging, rules only. The earlier "first page twice" (ASSESSMENT.md, 2026-11-08; evidence 363) left zeroBasedIndexing
# unset, so CCF counted from 0 (no page number, then 1) against an API that counts from 1. The other pollers make one
# call per window.
PAGING = {
    "rules": {"pagingType": "CountBasedPaging", "pageNumberParaName": "page_number", "pageSize": RULES_PAGE,
              "pageSizeParameterName": "page_size", "zeroBasedIndexing": False},
}


def poller(key, window=None):
    path, params, paths, data_type = REQUESTS[key]
    return {
        "name": f"[[concat(parameters('innerWorkspace'),'/Microsoft.SecurityInsights/', 'AbstractApi{key.capitalize()}', parameters('guidValue'))]",
        "apiVersion": "2023-02-01-preview",
        "type": "Microsoft.OperationalInsights/workspaces/providers/dataConnectors",
        "location": "[parameters('workspace-location')]",
        "kind": "RestApiPoller",
        "properties": {
            "connectorDefinitionName": DEF_ID,
            "isActive": True,
            "dataType": data_type,
            "dcrConfig": {"streamName": STREAMS[key][0],
                          "dataCollectionEndpoint": "[[parameters('dcrConfig').dataCollectionEndpoint]",
                          "dataCollectionRuleImmutableId": "[[parameters('dcrConfig').dataCollectionRuleImmutableId]"},
            # Abstract takes the key as "Authorization: Bearer <key>" (measured: CCF sends exactly that, evidence 354).
            "auth": {"type": "APIKey", "ApiKey": "[[parameters('apiKey')]", "ApiKeyName": "Authorization", "ApiKeyIdentifier": "Bearer"},
            "request": {
                # Blank or missing means Abstract's own address. A codeless connector text box has no documented default value.
                "apiEndpoint": f"[[concat(if(empty(parameters('baseUrl')), '{DEFAULT_BASE}', parameters('baseUrl')), '{path}')]",
                "httpMethod": "GET",
                "headers": {"Accept": "application/json", "X-AS-Vendor-Account-ID": "[[parameters('vendorAccountId')]",
                            "User-Agent": "Abstract-Sentinel-CCF"},
                "queryWindowInMin": window or WINDOWS[key],
                "queryParameters": params,
                "rateLimitQPS": 1,
                "rateLimitConfig": {"evaluation": {"checkMode": "OnlyWhen429"}, "extraction": {"source": "DefaultHeaders"},
                                    "retryStrategy": {"useResetOrRetryAfterHeaders": True}},
                "retryCount": 3,
                "timeoutInSeconds": 120,
            },
            "response": {"eventsJsonPaths": paths, "format": "json"},
            **({"paging": PAGING[key]} if key in PAGING else {}),
        },
    }


POLLERS = [poller(k) for k in REQUESTS]

CONN_PARAMS = {
    "guidValue": {"defaultValue": "[[newGuid()]", "type": "securestring"},
    "innerWorkspace": {"defaultValue": "[parameters('workspace')]", "type": "securestring"},
    "connectorDefinitionName": {"defaultValue": DEF_ID, "type": "securestring", "minLength": 1},
    "workspace": {"defaultValue": "[parameters('workspace')]", "type": "securestring"},
    "dcrConfig": {"defaultValue": {"dataCollectionEndpoint": "data collection Endpoint", "dataCollectionRuleImmutableId": "data collection rule immutableId"}, "type": "object"},
    "baseUrl": {"defaultValue": "", "type": "string"},   # optional in the form; the pollers fall back to DEFAULT_BASE
    "vendorAccountId": {"defaultValue": "vendorAccountId", "type": "securestring", "minLength": 1},
    "apiKey": {"defaultValue": "apiKey", "type": "securestring", "minLength": 1},
}

LATEST = {INSIGHTS: "InsightId_s", RULES: "RuleId_s"}
UI = {
    "id": DEF_ID,
    "title": TITLE,
    "publisher": "Abstract Security",
    "logo": None,   # build.py sets the hosted logo
    "descriptionMarkdown": (
        "Brings Abstract Security's own records into Microsoft Sentinel so the Abstract workbooks can compare both sides: "
        f"insights with their detected, investigated and closed times (`{INSIGHTS}`, and `ASimAlertEventLogs`), the rule list "
        f"with MITRE ATT&CK techniques (`{RULES}`), the hourly series of Abstract's dashboard metrics (`{VOLUME}`), and Abstract's mean times to "
        f"detect, acknowledge, investigate and resolve (`{MTTX}`). Microsoft runs the poller: nothing to host. Each row is a "
        "snapshot at poll time; read the latest row per id."),
    "graphQueries": [{"metricName": "Abstract API rows", "legend": t, "baseQuery": t} for t in COLUMNS],
    "sampleQueries": [
        {"description": "Latest state of each insight", "query": f"{INSIGHTS}\n| summarize arg_max(TimeGenerated, *) by InsightId_s"},
        {"description": "Latest rule list", "query": f"{RULES}\n| summarize arg_max(TimeGenerated, *) by RuleId_s"},
        {"description": "Insights per rule (hits)", "query": f"{INSIGHTS}\n| summarize arg_max(TimeGenerated, *) by InsightId_s\n"
                                                             "| where CreatedByEntityType_s == 'rule'\n| summarize Insights = count() by CreatedByEntityId_s"},
    ],
    "dataTypes": [{"name": t, "lastDataReceivedQuery": f"{t}\n| summarize Time = max(TimeGenerated)\n| where isnotempty(Time)"} for t in COLUMNS],
    "connectivityCriteria": [{"type": "HasDataConnectors"}],
    "availability": {"status": 1, "isPreview": True},
    "permissions": {
        "resourceProvider": [{"provider": "Microsoft.OperationalInsights/workspaces", "permissionsDisplayText": "read and write permissions are required.",
                              "providerDisplayName": "Workspace", "scope": "Workspace", "requiredPermissions": {"write": True, "read": True, "delete": True}}],
        "customs": [{"name": "Abstract API key", "description": "An Abstract API key and the vendor account id it belongs to. The connector uses it to read "
                                                               "insights, rules and metrics, and nothing else."}]},
    "instructionSteps": [
        {"title": "Connect Abstract Security",
         "description": "Add one connection per Abstract vendor account. Each connection starts four pollers: insights every "
                        f"{WINDOWS['insights']} minutes, the rule list, hourly volume and mean times every {WINDOWS['rules']} minutes.",
         "instructions": [
             {"type": "DataConnectorsGrid", "parameters": {"mapping": [{"columnName": "Endpoint", "columnValue": "properties.request.apiEndpoint"}], "menuItems": ["DeleteConnector"]}},
             {"type": "ContextPane", "parameters": {"isPrimary": True, "label": "Add Abstract account", "title": "Add Abstract account", "subtitle": "Abstract API key", "contextPaneType": "DataConnectorsContextPane",
                                                    "instructionSteps": [{"instructions": [
                 {"type": "Textbox", "parameters": {"label": f"Abstract API base URL (optional, blank uses {DEFAULT_BASE})", "placeholder": DEFAULT_BASE, "type": "text", "name": "baseUrl",
                                                    "validations": {"required": False}}},
                 {"type": "Textbox", "parameters": {"label": "Vendor account id (X-AS-Vendor-Account-ID)", "placeholder": "vendor account id", "type": "text", "name": "vendorAccountId"}},
                 {"type": "Textbox", "parameters": {"label": "API key", "placeholder": "API key", "type": "password", "name": "apiKey"}},
             ]}]}},
         ]},
    ],
}
DESCRIPTION_HTML = ("<p>Abstract Security API connector (Codeless Connector Framework, RestApiPoller). Polls Abstract insights, the rule "
                    "list, the hourly dashboard metric series and Abstract's mean times into four tables, for the Abstract workbooks.</p>")
