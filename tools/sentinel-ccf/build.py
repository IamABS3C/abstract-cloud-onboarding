#!/usr/bin/env python3
"""Build the Abstract CCF packages (push and pull) from the repo's own lane sources.

Push package (push/mainTemplate.json):
  A Content-hub-shaped solution, laid out like Microsoft's packaging tool output (createSolutionV3) and modelled
  file-for-file on Azure/Azure-Sentinel Solutions/Databahn/Package/mainTemplate.json @ 6acbb1dc:
    contentPackages
    contentTemplate  kind DataConnector          definition + metadata + DCR + tables   (deployed by the Deploy button)
    dataConnectorDefinitions + metadata                                                   (the gallery tile, deployed now)
    contentTemplate  kind ResourcesDataConnector the Push dataConnector, [[ escaped        (deployed by the Deploy button)
  The DCR carries Abstract's whole lane model on ONE input stream, Custom-AbstractEventLogs_CL, so the Abstract
  destination modal is configured exactly as for the template-built DCR:
    catch-all      -> Custom-AbstractEventLogs_CL     (_modules/sentinel/sentinel-destination.schema.json)
    8 ASIM routes  -> Microsoft-ASim*                 (_modules/sentinel/sentinel-asim-routes.generated.json)
    lake           -> Custom-AbstractLake_CL (Auxiliary plan)   (same selection logic as azure-destination-sentinel/main.bicep)
    okta           -> Custom-OktaV2_CL                (azure-destination-sentinel-solution/content/native-vendors.json)
    CEF            -> Microsoft-CommonSecurityLog     (NEW here; header mapping is INFERRED from the CEF spec)

Pull package (pull/mainTemplate.json): a RestApiPoller for GET /v1/insights/ into AbstractInsights_CL (column names
kept compatible with the existing workbook, which reads Severity_s / InsightId_s ...) and ASimAlertEventLogs.

Nothing here edits main.bicep or the solution; it only reads their JSON sources.
Run: python3 build.py   (writes push/ and pull/; deterministic, no network)
"""
import copy
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
AZ = HERE.parents[1] / "templates" / "azure"
SCHEMA = json.loads((AZ / "_modules/sentinel/sentinel-destination.schema.json").read_text())
ASIM = json.loads((AZ / "_modules/sentinel/sentinel-asim-routes.generated.json").read_text())["routes"]
NATIVE = json.loads((AZ / "azure-destination-sentinel-solution/content/native-vendors.json").read_text())["vendors"]

TABLE = "AbstractEventLogs_CL"
STREAM = f"Custom-{TABLE}"
LAKE = "AbstractLake_CL"
LAKE_CATEGORIES = ["network"]
DEST = "abstractSentinelWorkspace"
SOLUTION_ID = "abstractsecurity.abstract-sentinel-ccf"     # not a Marketplace offer id
SOLUTION_NAME = "Abstract Security CCF"
VERSION = "1.0.0"
DEF_ID = "AbstractSecurityPush"
CONN_ID = "AbstractSecurityPushConnections"
DCR_NAME = "Abstract-Push-DCR"

# ---------------------------------------------------------------- lane model (mirrors azure-destination-sentinel/main.bicep)
CEF_FLAG = "| extend _cef = tostring(event.original) startswith 'CEF:'"
NOT_CEF = "| where not(tostring(event.original) startswith 'CEF:')"


def tbl_cols(cols):
    return [{"name": c["name"], "type": "dateTime" if c["type"].lower() == "datetime" else c["type"].lower()} for c in cols]


def stream_cols(cols):
    return [{"name": c["name"], "type": c["type"].lower()} for c in cols]


body = SCHEMA["transformKql"][len("source\n"):]
# One home per normalized table: CEF-native events go to CommonSecurityLog (where the vendor's Microsoft content and
# Microsoft's own CSL-based ASIM parsers read them), so each ASIM route skips them. Lake = chosen categories no ASIM
# route takes and that are not CEF. The Abstract table keeps everything except the lake (excludeAsim off, as in the
# solution's default).
asim_flows = []
for r in ASIM:
    kql = r["transformKql"]
    assert kql.startswith("source\n")
    asim_flows.append({"streams": [STREAM], "destinations": [DEST],
                       "transformKql": "source\n" + NOT_CEF + "\n" + kql[len("source\n"):],
                       "outputStream": r["outputStream"]})
asim_any = "(" + " or ".join(r["selectedFlag"] for r in ASIM) + ")"
selection = [r["selectionKql"] for r in ASIM] + [
    CEF_FLAG,
    "| extend _lake_category = tolower(tostring(event.category))",
    "| extend _lake = (" + " or ".join(f"_lake_category has '{c}'" for c in LAKE_CATEGORIES) + f") and not({asim_any}) and not(_cef)",
]
sel_cols = [c for r in ASIM for c in [r["selectedFlag"]] + r["tempColumns"]] + ["_cef", "_lake", "_lake_category"]
catch_all = "source\n" + "\n".join(selection) + "\n| where not(_lake)\n| project-away " + ", ".join(sel_cols) + "\n" + body
lake_kql = "source\n" + "\n".join(selection) + "\n| where _lake\n| project-away " + ", ".join(sel_cols) + "\n" + body

# CEF header -> CommonSecurityLog. Header positions are the ArcSight CEF spec (CEF:Version|Vendor|Product|Version|
# SignatureID|Name|Severity|Extension). The ACS-column fallbacks are an INFERRED mapping, not lab-proven against a
# vendor's content.
csl_kql = "\n".join([
    "source",
    "| where tostring(event.original) startswith 'CEF:'",
    "| extend _h = split(tostring(event.original), '|')",
    "| project TimeGenerated = case(isnotnull(['timestamp']), ['timestamp'], isnotnull(ingested_time), ingested_time, now()),",
    "  DeviceVendor = tostring(_h[1]), DeviceProduct = tostring(_h[2]), DeviceVersion = tostring(_h[3]),",
    "  DeviceEventClassID = tostring(_h[4]), Activity = tostring(_h[5]), LogSeverity = tostring(_h[6]),",
    "  AdditionalExtensions = tostring(_h[7]),",
    "  SourceIP = tostring(source_ipv4), DestinationIP = tostring(dest_ipv4),",
    "  SourcePort = toint(source_port), DestinationPort = toint(dest_port),",
    "  Protocol = tostring(network.transport), DeviceAction = tostring(action),",
    "  SourceUserName = tostring(user_name), Message = tostring(message), EventOutcome = tostring(event.outcome),",
    "  Computer = tostring(host_name)",
])

okta = next(v for v in NATIVE if v["name"] == "okta")
flows = (
    [{"streams": [STREAM], "destinations": [DEST], "transformKql": catch_all, "outputStream": STREAM}]
    + asim_flows
    + [{"streams": [STREAM], "destinations": [DEST], "transformKql": lake_kql, "outputStream": f"Custom-{LAKE}"},
       {"streams": [STREAM], "destinations": [DEST], "transformKql": okta["transformKql"], "outputStream": okta["outputStream"]},
       {"streams": [STREAM], "destinations": [DEST], "transformKql": csl_kql, "outputStream": "Microsoft-CommonSecurityLog"}]
)
assert len(flows) <= 20, len(flows)        # Azure's per-DCR dataflow limit

DCE_ID = "[variables('dataCollectionEndpointId1')]"
WS_ID = "[variables('workspaceResourceId')]"

push_dcr = {
    "name": DCR_NAME,
    "apiVersion": "2022-06-01",
    "type": "Microsoft.Insights/dataCollectionRules",
    "location": "[parameters('workspace-location')]",
    "kind": None,
    "properties": {
        "dataCollectionEndpointId": DCE_ID,
        "streamDeclarations": {STREAM: {"columns": stream_cols(SCHEMA["streamColumns"])}},
        "destinations": {"logAnalytics": [{"workspaceResourceId": WS_ID, "name": DEST}]},
        "dataFlows": flows,
    },
}


def table(name, cols, plan=None, retention=None):
    props = {"schema": {"name": name, "columns": tbl_cols(cols)}}
    if plan:
        props["plan"] = plan
    if retention:
        props["totalRetentionInDays"] = retention
    return {"name": name, "apiVersion": "2025-07-01", "type": "Microsoft.OperationalInsights/workspaces/tables",
            "location": "[parameters('workspace-location')]", "kind": None, "properties": props}


push_tables = [
    table(TABLE, SCHEMA["tableColumns"]),
    table(LAKE, SCHEMA["tableColumns"], plan="Auxiliary", retention=365),
    table(okta["table"]["name"], okta["table"]["columns"]),
]

LOGO = json.loads((AZ / "azure-destination-sentinel-content-pack/content/connector/abstract-connector-definition.json")
                  .read_text())["parameters"]["logoUrl"]["defaultValue"]

asim_tables = [r["table"] for r in ASIM]
ui = {
    "id": DEF_ID,
    "title": "Abstract Security (Push, one-click lanes)",
    "publisher": "Abstract Security",
    "logo": LOGO,
    "descriptionMarkdown": (
        "**Abstract Security** pushes normalized, enriched, reduced security telemetry into Microsoft Sentinel. "
        "**Deploy** creates the Entra app and secret, the Data Collection Rule with every Abstract lane, the tables "
        "and the Monitoring Metrics Publisher role, in one click. One input stream "
        f"(`{STREAM}`) feeds: the Abstract table, eight ASIM tables (" + ", ".join(asim_tables) + "), "
        "CommonSecurityLog for CEF-native vendors, OktaV2_CL for Okta, and a lake-only table on the Auxiliary plan."),
    "graphQueries": [
        {"metricName": "Abstract events", "legend": TABLE, "baseQuery": TABLE},
        {"metricName": "Abstract CEF events", "legend": "CommonSecurityLog (Abstract)",
         "baseQuery": "CommonSecurityLog | where _ResourceId has 'Abstract-Push-DCR' or Type == 'CommonSecurityLog'"},
    ],
    "sampleQueries": [
        {"description": "Abstract events, last 24h", "query": f"{TABLE}\n| where TimeGenerated > ago(24h)\n| sort by TimeGenerated desc"},
        {"description": "Where Abstract events landed (every lane)", "query": "union withsource=Table " + ", ".join([TABLE, "CommonSecurityLog", "OktaV2_CL"] + asim_tables) + "\n| where TimeGenerated > ago(24h)\n| summarize Events = count() by Table"},
    ],
    "dataTypes": [{"name": TABLE, "lastDataReceivedQuery": f"{TABLE}\n| summarize Time = max(TimeGenerated)\n| where isnotempty(Time)"}],
    "connectivityCriteria": [{"type": "IsConnectedQuery", "value": [f"{TABLE}\n| summarize LastLogReceived = max(TimeGenerated)\n| project IsConnected = LastLogReceived > ago(7d)"]}],
    "availability": {"status": 1, "isPreview": True},
    "permissions": {
        "resourceProvider": [{"provider": "Microsoft.OperationalInsights/workspaces", "permissionsDisplayText": "read and write permissions are required.",
                              "providerDisplayName": "Workspace", "scope": "Workspace", "requiredPermissions": {"write": True, "read": True, "delete": True}}],
        "customs": [
            {"name": "Microsoft Entra", "description": "Permission to create an app registration in Microsoft Entra ID (Application Developer or higher)."},
            {"name": "Microsoft Azure", "description": "Permission to assign Monitoring Metrics Publisher on the data collection rule (Owner or User Access Administrator)."},
        ]},
    "instructionSteps": [
        {"title": "1. Create the Abstract lanes and the Entra app",
         "description": "Deploy creates the tables, the Data Collection Rule with every Abstract lane, an Entra application with a secret, and Monitoring Metrics Publisher for it on the rule.",
         "instructions": [
             {"type": "Markdown", "parameters": {"content": "#### One click\nSelect **Deploy**. Use the Microsoft Sentinel experience in the **Azure portal**: Microsoft documents that this step can fail from the Defender portal."}},
             {"type": "DeployPushConnectorButton", "parameters": {"label": "Deploy Abstract Security push connector resources",
                                                                  "applicationDisplayName": "Abstract Security Sentinel Push Connector"}},
         ]},
        {"title": "2. Paste these into the Abstract Azure Sentinel destination",
         "description": "Abstract > Integrations > Destinations > Azure Sentinel.",
         "instructions": [
             {"type": "CopyableLabel", "parameters": {"label": "Tenant ID (Directory ID)", "fillWith": ["TenantId"]}},
             {"type": "CopyableLabel", "parameters": {"label": "Client ID (Entra application ID)", "fillWith": ["ApplicationId"], "placeholder": "Deploy to get the application ID"}},
             {"type": "CopyableLabel", "parameters": {"label": "Client secret", "fillWith": ["ApplicationSecret"], "placeholder": "Deploy to get the secret"}},
             {"type": "CopyableLabel", "parameters": {"label": "Data Collection Endpoint URI", "fillWith": ["DataCollectionEndpoint"], "placeholder": "Deploy to get the DCE URI"}},
             {"type": "CopyableLabel", "parameters": {"label": "DCR Immutable ID", "fillWith": ["DataCollectionRuleId"], "placeholder": "Deploy to get the DCR immutable ID"}},
             {"type": "CopyableLabel", "parameters": {"label": "Log Stream Name", "value": STREAM}},
         ]},
    ],
}

# ---------------------------------------------------------------- package skeleton (Databahn @ 6acbb1dc, field for field)
COMMON_PARAMS = {
    "location": {"type": "string", "minLength": 1, "defaultValue": "[resourceGroup().location]",
                 "metadata": {"description": "Not used; workspace-location is."}},
    "workspace-location": {"type": "string", "defaultValue": "", "metadata": {"description": "Region of the Log Analytics workspace."}},
    "workspace": {"defaultValue": "", "type": "string", "metadata": {"description": "Log Analytics workspace with Microsoft Sentinel."}},
    "resourceGroupName": {"type": "string", "defaultValue": "[resourceGroup().name]", "metadata": {"description": "Resource group of the workspace."}},
    "subscription": {"type": "string", "defaultValue": "[last(split(subscription().id, '/'))]", "metadata": {"description": "Subscription of the workspace."}},
}
AUTHOR = {"name": "Abstract Security", "email": "[variables('_email')]"}
SUPPORT = {"name": "Abstract Security", "tier": "Partner", "link": "https://www.abstract.security"}
SOURCE = {"sourceId": "[variables('_solutionId')]", "name": "[variables('_solutionName')]", "kind": "Solution"}


def package(def_content_id, conn_content_id, ui_config, dcr, tables, data_connector, conn_params, description_html, ccp_version=VERSION):
    variables = {
        "email": "support@abstract.security", "_email": "[variables('email')]",
        "_solutionName": SOLUTION_NAME, "_solutionVersion": VERSION,
        "solutionId": SOLUTION_ID, "_solutionId": "[variables('solutionId')]",
        "workspaceResourceId": "[resourceId('microsoft.OperationalInsights/Workspaces', parameters('workspace'))]",
        "dataConnectorCCPVersion": ccp_version,
        "_dataConnectorContentIdConnectorDefinition1": def_content_id,
        "dataConnectorTemplateNameConnectorDefinition1": f"[concat(parameters('workspace'),'-dc-',uniquestring(variables('_dataConnectorContentIdConnectorDefinition1')))]",
        "_dataConnectorContentIdConnections1": conn_content_id,
        "dataConnectorTemplateNameConnections1": f"[concat(parameters('workspace'),'-dc-',uniquestring(variables('_dataConnectorContentIdConnections1')))]",
        "dataCollectionEndpointId1": "[concat('/subscriptions/',parameters('subscription'),'/resourceGroups/',parameters('resourceGroupName'),'/providers/Microsoft.Insights/dataCollectionEndpoints/',parameters('workspace'))]",
        "blanks": "[replace('b', 'b', '')]",
        "_solutioncontentProductId": "[concat(take(variables('_solutionId'),50),'-','sl','-', uniqueString(concat(variables('_solutionId'),'-','Solution','-',variables('_solutionId'),'-', variables('_solutionVersion'))))]",
    }
    definition = {
        "name": "[concat(parameters('workspace'),'/Microsoft.SecurityInsights/',variables('_dataConnectorContentIdConnectorDefinition1'))]",
        "apiVersion": "2022-09-01-preview",
        "type": "Microsoft.OperationalInsights/workspaces/providers/dataConnectorDefinitions",
        "location": "[parameters('workspace-location')]",
        "kind": "Customizable",
        "properties": {"connectorUiConfig": ui_config},
    }
    def_meta = {
        "name": "[concat(parameters('workspace'),'/Microsoft.SecurityInsights/',concat('DataConnector-', variables('_dataConnectorContentIdConnectorDefinition1')))]",
        "apiVersion": "2022-01-01-preview",
        "type": "Microsoft.OperationalInsights/workspaces/providers/metadata",
        "properties": {
            "parentId": "[extensionResourceId(resourceId('Microsoft.OperationalInsights/workspaces', parameters('workspace')), 'Microsoft.SecurityInsights/dataConnectorDefinitions', variables('_dataConnectorContentIdConnectorDefinition1'))]",
            "contentId": "[variables('_dataConnectorContentIdConnectorDefinition1')]",
            "kind": "DataConnector", "version": "[variables('dataConnectorCCPVersion')]",
            "source": SOURCE, "author": AUTHOR, "support": SUPPORT,
            "dependencies": {"criteria": [{"version": "[variables('dataConnectorCCPVersion')]", "contentId": "[variables('_dataConnectorContentIdConnections1')]", "kind": "ResourcesDataConnector"}]},
        },
    }
    def_template = {
        "type": "Microsoft.OperationalInsights/workspaces/providers/contentTemplates",
        "apiVersion": "2023-04-01-preview",
        "name": "[concat(parameters('workspace'),'/Microsoft.SecurityInsights/', variables('dataConnectorTemplateNameConnectorDefinition1'), variables('dataConnectorCCPVersion'))]",
        "location": "[parameters('workspace-location')]",
        "dependsOn": ["[extensionResourceId(resourceId('Microsoft.OperationalInsights/workspaces', parameters('workspace')), 'Microsoft.SecurityInsights/contentPackages', variables('_solutionId'))]"],
        "properties": {
            "contentId": "[variables('_dataConnectorContentIdConnectorDefinition1')]",
            "displayName": ui_config["title"], "contentKind": "DataConnector",
            "mainTemplate": {
                "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
                "contentVersion": "[variables('dataConnectorCCPVersion')]",
                "parameters": {}, "variables": {},
                "resources": [definition, def_meta] + ([dcr] if dcr else []) + tables,
            },
            "packageKind": "Solution", "packageVersion": "[variables('_solutionVersion')]", "packageName": "[variables('_solutionName')]",
            "contentProductId": "[concat(take(variables('_solutionId'), 50),'-','dc','-', uniqueString(concat(variables('_solutionId'),'-','DataConnector','-',variables('_dataConnectorContentIdConnectorDefinition1'),'-', variables('dataConnectorCCPVersion'))))]",
            "packageId": "[variables('_solutionId')]", "contentSchemaVersion": "3.0.0", "version": "[variables('dataConnectorCCPVersion')]",
        },
    }
    conn_meta = {
        "name": "[concat(parameters('workspace'),'/Microsoft.SecurityInsights/',concat('DataConnector-', variables('_dataConnectorContentIdConnections1')))]",
        "apiVersion": "2022-01-01-preview",
        "type": "Microsoft.OperationalInsights/workspaces/providers/metadata",
        "properties": {
            "parentId": "[extensionResourceId(resourceId('Microsoft.OperationalInsights/workspaces', parameters('workspace')), 'Microsoft.SecurityInsights/dataConnectors', variables('_dataConnectorContentIdConnections1'))]",
            "contentId": "[variables('_dataConnectorContentIdConnections1')]",
            "kind": "ResourcesDataConnector", "version": "[variables('dataConnectorCCPVersion')]",
            "source": SOURCE, "author": AUTHOR, "support": SUPPORT,
        },
    }
    conn_template = {
        "type": "Microsoft.OperationalInsights/workspaces/providers/contentTemplates",
        "apiVersion": "2023-04-01-preview",
        "name": "[concat(parameters('workspace'),'/Microsoft.SecurityInsights/', variables('dataConnectorTemplateNameConnections1'), variables('dataConnectorCCPVersion'))]",
        "location": "[parameters('workspace-location')]",
        "dependsOn": ["[extensionResourceId(resourceId('Microsoft.OperationalInsights/workspaces', parameters('workspace')), 'Microsoft.SecurityInsights/contentPackages', variables('_solutionId'))]"],
        "properties": {
            "contentId": "[variables('_dataConnectorContentIdConnections1')]",
            "displayName": ui_config["title"], "contentKind": "ResourcesDataConnector",
            "mainTemplate": {
                "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
                "contentVersion": "[variables('dataConnectorCCPVersion')]",
                "parameters": conn_params,
                "variables": {"_dataConnectorContentIdConnections1": "[variables('_dataConnectorContentIdConnections1')]"},
                "resources": [conn_meta, data_connector],
            },
            "packageKind": "Solution", "packageVersion": "[variables('_solutionVersion')]", "packageName": "[variables('_solutionName')]",
            "contentProductId": "[concat(take(variables('_solutionId'), 50),'-','rdc','-', uniqueString(concat(variables('_solutionId'),'-','ResourcesDataConnector','-',variables('_dataConnectorContentIdConnections1'),'-', variables('dataConnectorCCPVersion'))))]",
            "packageId": "[variables('_solutionId')]", "contentSchemaVersion": "3.0.0", "version": "[variables('dataConnectorCCPVersion')]",
        },
    }
    content_package = {
        "type": "Microsoft.OperationalInsights/workspaces/providers/contentPackages",
        "apiVersion": "2023-04-01-preview",
        "location": "[parameters('workspace-location')]",
        "properties": {
            "version": VERSION, "kind": "Solution", "contentSchemaVersion": "3.0.0",
            "displayName": SOLUTION_NAME, "publisherDisplayName": "Abstract Security",
            "descriptionHtml": description_html,
            "contentKind": "Solution", "contentProductId": "[variables('_solutioncontentProductId')]", "id": "[variables('_solutioncontentProductId')]",
            "contentId": "[variables('_solutionId')]", "parentId": "[variables('_solutionId')]",
            "source": {"kind": "Solution", "name": SOLUTION_NAME, "sourceId": "[variables('_solutionId')]"},
            "author": AUTHOR, "support": SUPPORT,
            "dependencies": {"operator": "AND", "criteria": [{"kind": "DataConnector", "contentId": "[variables('_dataConnectorContentIdConnections1')]", "version": "[variables('dataConnectorCCPVersion')]"}]},
            "firstPublishDate": "2026-11-08", "lastPublishDate": "2026-11-08",
            "providers": ["Abstract Security"], "categories": {"domains": ["Security - Others"]},
        },
        "name": "[concat(parameters('workspace'),'/Microsoft.SecurityInsights/', variables('_solutionId'))]",
    }
    outer_def = copy.deepcopy(definition)
    return {
        "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
        "contentVersion": "1.0.0.0",
        "parameters": COMMON_PARAMS,
        "variables": variables,
        "resources": [def_template, outer_def, copy.deepcopy(def_meta), conn_template, content_package],
        "outputs": {},
    }


push_connector = {
    "name": "[[concat(parameters('innerWorkspace'),'/Microsoft.SecurityInsights/', 'AbstractSecurityPushConnector', parameters('guidValue'))]",
    "apiVersion": "2023-02-01-preview",
    "type": "Microsoft.OperationalInsights/workspaces/providers/dataConnectors",
    "location": "[parameters('workspace-location')]",
    "kind": "Push",
    "properties": {
        "connectorDefinitionName": DEF_ID,
        "dcrConfig": {"streamName": STREAM,
                      "dataCollectionEndpoint": "[[parameters('dcrConfig').dataCollectionEndpoint]",
                      "dataCollectionRuleImmutableId": "[[parameters('dcrConfig').dataCollectionRuleImmutableId]"},
        "auth": {"type": "Push", "appId": "[[parameters('auth').appId]", "servicePrincipalId": "[[parameters('auth').servicePrincipalId]"},
        "request": {"RetryCount": 1},
        "response": {"eventsJsonPaths": ["$"]},
    },
}
push_conn_params = {
    "guidValue": {"defaultValue": "[[newGuid()]", "type": "securestring"},
    "innerWorkspace": {"defaultValue": "[parameters('workspace')]", "type": "securestring"},
    "auth": {"type": "object", "defaultValue": {"appId": "[[parameters('auth').appId]]", "servicePrincipalId": "[[parameters('auth').servicePrincipalId]]"}},
    "connectorDefinitionName": {"defaultValue": DEF_ID, "type": "securestring", "minLength": 1},
    "workspace": {"defaultValue": "[parameters('workspace')]", "type": "securestring"},
    "dcrConfig": {"defaultValue": {"dataCollectionEndpoint": "data collection Endpoint", "dataCollectionRuleImmutableId": "data collection rule immutableId"}, "type": "object"},
}
push_pkg = package(DEF_ID, CONN_ID, ui, push_dcr, push_tables, push_connector, push_conn_params,
                   "<p>Abstract Security push connector (CCF Push, preview). Deploy creates the Entra app, secret, DCR with every Abstract lane, tables and role.</p>")
# Measured 2026-11-08: the portal's Deploy PUTs the tables and then submits the DCR immediately. An Auxiliary table PUT
# answers 202 (asynchronous), so the DCR is rejected with InvalidOutputTable on the lake dataflow on the first click.
# Creating the Auxiliary table when the solution is installed means it exists before anyone clicks Deploy.
lake_install = {
    "name": f"[concat(parameters('workspace'),'/{LAKE}')]", "apiVersion": "2025-07-01",
    "type": "Microsoft.OperationalInsights/workspaces/tables",
    "properties": {"plan": "Auxiliary", "totalRetentionInDays": 365, "schema": {"name": LAKE, "columns": tbl_cols(SCHEMA["tableColumns"])}},
}
push_pkg["resources"].insert(0, lake_install)

# ---------------------------------------------------------------- pull (RestApiPoller) : Abstract insights
PULL_DEF = "AbstractSecurityInsightsPoller"
PULL_CONN = "AbstractSecurityInsightsPollerConnections"
PULL_STREAM = "Custom-AbstractInsightsRaw"
INSIGHTS = "AbstractInsights_CL"
# Raw columns are the InsightRead fields seen in the captured QA1 response (spec x-abstract-live-example, 2026-09-12).
raw_cols = [("id", "long"), ("nanoid", "string"), ("title", "string"), ("status", "string"), ("created_at", "datetime"),
            ("updated_at", "datetime"), ("created_by_entity_type", "string"), ("created_by_entity_id", "string"),
            ("created_by_user", "dynamic"), ("updated_by_user", "dynamic"), ("assignees", "dynamic"), ("severity", "string"),
            ("summary", "string"), ("categories", "dynamic"), ("mitre_attack_techniques", "dynamic"), ("count_events", "int"),
            ("priority_score", "dynamic"), ("resolution", "string"), ("verdict", "dynamic"), ("tags", "dynamic")]
# Column names keep the HTTP Data Collector suffixes the shipped workbook already reads (Severity_s, InsightId_s, ...),
# so moving from the Logic App to CCF does not break content.
insights_cols = [("TimeGenerated", "datetime"), ("InsightId_s", "string"), ("InsightNumericId_d", "real"), ("Title_s", "string"),
                 ("Status_s", "string"), ("Severity_s", "string"), ("PriorityScore_s", "string"), ("Summary_s", "string"),
                 ("Categories_s", "string"), ("MitreTechniques_s", "string"), ("CountEvents_d", "real"), ("Resolution_s", "string"),
                 ("CreatedBy_s", "string"), ("CreatedByEntityType_s", "string"), ("AbstractCreatedAt_t", "datetime"),
                 ("AbstractUpdatedAt_t", "datetime"), ("Raw", "dynamic")]
insights_kql = "\n".join([
    "source",
    "| project TimeGenerated = now(), InsightId_s = tostring(nanoid), InsightNumericId_d = todouble(['id']), Title_s = tostring(['title']),",
    "  Status_s = tostring(status), Severity_s = tostring(severity), PriorityScore_s = tostring(priority_score.score),",
    "  Summary_s = tostring(summary), Categories_s = strcat_array(categories, ','), MitreTechniques_s = tostring(mitre_attack_techniques),",
    "  CountEvents_d = todouble(count_events), Resolution_s = tostring(resolution), CreatedBy_s = tostring(created_by_user.username),",
    "  CreatedByEntityType_s = tostring(created_by_entity_type), AbstractCreatedAt_t = todatetime(created_at),",
    "  AbstractUpdatedAt_t = todatetime(updated_at),",
    "  Raw = bag_pack('id', ['id'], 'nanoid', nanoid, 'title', ['title'], 'status', status, 'severity', severity, 'categories', categories, 'mitre_attack_techniques', mitre_attack_techniques, 'resolution', resolution, 'verdict', verdict, 'tags', tags)",
])
# ASIM AlertEvent (schema 0.1, preview). EventUid stays empty: Azure assigns it.
alert_kql = "\n".join([
    "source",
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
    "  AdditionalFields = bag_pack('categories', categories, 'count_events', count_events, 'resolution', resolution, 'priority_score', priority_score, 'tags', tags)",
])
pull_dcr = {
    "name": "Abstract-Insights-DCR",
    "apiVersion": "2022-06-01",
    "type": "Microsoft.Insights/dataCollectionRules",
    "location": "[parameters('workspace-location')]",
    "kind": None,
    "properties": {
        "dataCollectionEndpointId": DCE_ID,
        "streamDeclarations": {PULL_STREAM: {"columns": [{"name": n, "type": t} for n, t in raw_cols]}},
        "destinations": {"logAnalytics": [{"workspaceResourceId": WS_ID, "name": DEST}]},
        "dataFlows": [
            {"streams": [PULL_STREAM], "destinations": [DEST], "transformKql": insights_kql, "outputStream": f"Custom-{INSIGHTS}"},
            {"streams": [PULL_STREAM], "destinations": [DEST], "transformKql": alert_kql, "outputStream": "Microsoft-ASimAlertEventLogs"},
        ],
    },
}
pull_tables = [table(INSIGHTS, [{"name": n, "type": t} for n, t in insights_cols])]
pull_ui = {
    "id": PULL_DEF,
    "title": "Abstract Security Insights (API poller)",
    "publisher": "Abstract Security",
    "logo": LOGO,
    "descriptionMarkdown": ("Polls Abstract Security **insights** (GET /v1/insights/) into `AbstractInsights_CL` (column names compatible with "
                            "the Abstract workbooks) and the ASIM `ASimAlertEventLogs` table. Microsoft runs the poller: nothing to host. "
                            "Replaces the Logic App that used the HTTP Data Collector API, whose support ended 2026-09-14."),
    "graphQueries": [{"metricName": "Abstract insights", "legend": INSIGHTS, "baseQuery": INSIGHTS}],
    "sampleQueries": [{"description": "Latest state of each insight", "query": f"{INSIGHTS}\n| summarize arg_max(TimeGenerated, *) by InsightId_s"}],
    "dataTypes": [{"name": INSIGHTS, "lastDataReceivedQuery": f"{INSIGHTS}\n| summarize Time = max(TimeGenerated)\n| where isnotempty(Time)"}],
    "connectivityCriteria": [{"type": "HasDataConnectors"}],
    "availability": {"status": 1, "isPreview": True},
    "permissions": {
        "resourceProvider": [{"provider": "Microsoft.OperationalInsights/workspaces", "permissionsDisplayText": "read and write permissions are required.",
                              "providerDisplayName": "Workspace", "scope": "Workspace", "requiredPermissions": {"write": True, "read": True, "delete": True}}],
        "customs": [{"name": "Abstract API key", "description": "An Abstract API key (POST /v1/api-keys/) and the vendor account id it belongs to."}]},
    "instructionSteps": [
        {"title": "Connect Abstract Security",
         "description": "Add one connection per Abstract vendor account.",
         "instructions": [
             {"type": "DataConnectorsGrid", "parameters": {"mapping": [{"columnName": "Endpoint", "columnValue": "properties.request.apiEndpoint"}], "menuItems": ["DeleteConnector"]}},
             {"type": "ContextPane", "parameters": {"isPrimary": True, "label": "Add Abstract account", "title": "Add Abstract account", "subtitle": "Abstract API key", "contextPaneType": "DataConnectorsContextPane",
                                                    "instructionSteps": [{"instructions": [
                 {"type": "Textbox", "parameters": {"label": "Abstract API base URL", "placeholder": "https://api.abstractsecurity.app", "type": "text", "name": "baseUrl"}},
                 {"type": "Textbox", "parameters": {"label": "Vendor account id (X-AS-Vendor-Account-ID)", "placeholder": "vendor account id", "type": "text", "name": "vendorAccountId"}},
                 {"type": "Textbox", "parameters": {"label": "API key", "placeholder": "API key", "type": "password", "name": "apiKey"}},
             ]}]}},
         ]},
    ],
}
pull_connector = {
    "name": "[[concat(parameters('innerWorkspace'),'/Microsoft.SecurityInsights/', 'AbstractInsightsPoller', parameters('guidValue'))]",
    "apiVersion": "2023-02-01-preview",
    "type": "Microsoft.OperationalInsights/workspaces/providers/dataConnectors",
    "location": "[parameters('workspace-location')]",
    "kind": "RestApiPoller",
    "properties": {
        "connectorDefinitionName": PULL_DEF,
        "isActive": True,
        "dataType": INSIGHTS,
        "dcrConfig": {"streamName": PULL_STREAM,
                      "dataCollectionEndpoint": "[[parameters('dcrConfig').dataCollectionEndpoint]",
                      "dataCollectionRuleImmutableId": "[[parameters('dcrConfig').dataCollectionRuleImmutableId]"},
        "auth": {"type": "APIKey", "ApiKey": "[[parameters('apiKey')]", "ApiKeyName": "Authorization", "ApiKeyIdentifier": "Bearer"},
        "request": {
            "apiEndpoint": "[[concat(parameters('baseUrl'), '/v1/insights/')]",
            "httpMethod": "GET",
            "headers": {"Accept": "application/json", "X-AS-Vendor-Account-ID": "[[parameters('vendorAccountId')]", "User-Agent": "Abstract-Sentinel-CCF"},
            # /v1/insights/ has no start/end timestamp filter, only day-granular created_date (spec, 2026-11-07 pull).
            "queryTimeFormat": "yyyy-MM-dd",
            "queryWindowInMin": 60,
            "queryParameters": {"created_date": "{_QueryWindowStartTime}", "sort": "-created_at", "page_size": "500"},
            "rateLimitQPS": 1,
            "paginatedCallsPerSecond": 1.0,
            "rateLimitConfig": {"evaluation": {"checkMode": "OnlyWhen429"}, "extraction": {"source": "DefaultHeaders"},
                                "retryStrategy": {"useResetOrRetryAfterHeaders": True}},
            "retryCount": 3,
            "timeoutInSeconds": 60,
        },
        # Measured: CountBasedPaging sends a first request with no page number, then page 1, then page 2, and /v1/insights/
        # treats "no page_number" as page 1. The lab poll that used it stored each of the 2 records twice, and with paging off once
        # (measured). Paging is therefore off; one call per poll returns the newest page_size records
        # of the day (sort=-created_at), so a day with more than page_size new insights loses the overflow.
        "response": {"eventsJsonPaths": ["$.insights"], "format": "json"},
    },
}
pull_conn_params = {
    "guidValue": {"defaultValue": "[[newGuid()]", "type": "securestring"},
    "innerWorkspace": {"defaultValue": "[parameters('workspace')]", "type": "securestring"},
    "connectorDefinitionName": {"defaultValue": PULL_DEF, "type": "securestring", "minLength": 1},
    "workspace": {"defaultValue": "[parameters('workspace')]", "type": "securestring"},
    "dcrConfig": {"defaultValue": {"dataCollectionEndpoint": "data collection Endpoint", "dataCollectionRuleImmutableId": "data collection rule immutableId"}, "type": "object"},
    "baseUrl": {"defaultValue": "https://api.abstractsecurity.app", "type": "string", "minLength": 1},
    "vendorAccountId": {"defaultValue": "vendorAccountId", "type": "securestring", "minLength": 1},
    "apiKey": {"defaultValue": "apiKey", "type": "securestring", "minLength": 1},
}

def _brand(doc):
    import sys
    sys.path.insert(0, str(HERE.parent / "sentinel-solution/brand"))
    import apply_brand
    return apply_brand.brand_document(doc)


if __name__ == "__main__":
    out = HERE / "push"
    out.mkdir(exist_ok=True)
    (out / "mainTemplate.json").write_text(json.dumps(_brand(push_pkg), indent=2) + "\n")
    # Source parts, laid out like an Azure-Sentinel Solutions/<name>/Data Connectors/<x>_ccf folder, for review.
    (out / "DCR.json").write_text(json.dumps(push_dcr, indent=2) + "\n")
    (out / "tables.json").write_text(json.dumps(push_tables, indent=2) + "\n")
    (out / "connectorDefinition.json").write_text(json.dumps(_brand({"kind": "Customizable", "properties": {"connectorUiConfig": ui}}), indent=2) + "\n")
    (out / "dataConnector.json").write_text(json.dumps(push_connector, indent=2) + "\n")

    pull = package(PULL_DEF, PULL_CONN, pull_ui, pull_dcr, pull_tables, pull_connector, pull_conn_params,
                   "<p>Abstract Security insights poller (CCF RestApiPoller).</p>")
    # The pull package must not share contentPackage ids with the push package when both go in one workspace.
    pull["variables"]["solutionId"] = SOLUTION_ID + "-insights"
    pull["variables"]["_solutionName"] = SOLUTION_NAME + " Insights"
    out = HERE / "pull"
    out.mkdir(exist_ok=True)
    (out / "mainTemplate.json").write_text(json.dumps(_brand(pull), indent=2) + "\n")
    (out / "DCR.json").write_text(json.dumps(pull_dcr, indent=2) + "\n")
    (out / "dataConnector.json").write_text(json.dumps(pull_connector, indent=2) + "\n")
    print(f"push: {len(flows)} dataflows -> " + ", ".join(f['outputStream'] for f in flows))
    print("pull: 2 dataflows -> Custom-AbstractInsights_CL, Microsoft-ASimAlertEventLogs")
