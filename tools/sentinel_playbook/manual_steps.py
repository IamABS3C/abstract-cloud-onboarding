"""Manual setup of every component the Abstract Microsoft Sentinel solution template deploys, without the template.

Each entry in COMPONENTS gives one component in three forms: Azure portal steps, Azure CLI and Azure PowerShell, with a
"done when" read-back per form. Everything a step sets (names, plans, retention, dataflows, transformations, role
definition ids, diagnostic categories, rule bodies) is read from templates/azure/azure-destination-sentinel-solution
and the data-plane module it reuses (templates/azure/azure-destination-sentinel), not from Microsoft defaults.

Files the steps load (the rule JSON, table columns, content bodies) are generated from the same template sources by
build_downloads(outdir). They carry placeholders (__SUBSCRIPTION_ID__ and the rest, see PLACEHOLDERS) that the
`fill` helper in PREAMBLE_AZ / PREAMBLE_PS replaces. The generated files match the template's DEFAULT choices for the
options that change their text (no vendor lanes, store-once off, no lake); DOWNLOAD_PARAMETER_SET records that. For any
other choice, the rule body comes from a what-if of the template (component "dcr", route "what-if").

Proof: tools/sentinel_playbook/manual_proof.json records each Azure CLI command run in the lab (exit status and the
read-back field). PowerShell is sourced from Microsoft Learn (URL per cmdlet in that file), not run.

`settings` lists azuredeploy.json parameter names; the settings reference anchors them as #set-<parameterName>.
"""
from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SOLUTION = REPO / "templates/azure/azure-destination-sentinel-solution"
MODULES = REPO / "templates/azure/_modules/sentinel"
DISCOVERY = REPO / "templates/azure/azure-destination-sentinel-discovery"

TABLE = "AbstractEventLogs_CL"
STREAM = "Custom-AbstractEventLogs_CL"
DESTINATION = "abstractSentinelWorkspace"          # the DCR's Log Analytics destination name in main.bicep and family-dcr.bicep

# Built-in role definition ids, as the template uses them.
ROLES = {
    "Monitoring Metrics Publisher": "3913510d-42f4-4e42-8a64-420c390055eb",
    "Key Vault Secrets User": "4633458b-17de-408a-b874-0445c86b69e6",
    "Microsoft Sentinel Responder": "3e150937-b8fe-4cfb-8069-0eaf05ecd056",
    "Microsoft Sentinel Automation Contributor": "f4c81013-99ee-4d62-a7ee-b3f1f648599a",
    "Reader": "acdd72a7-3385-48ef-bd42-f606fba81ae7",
    "Microsoft Sentinel Reader": "8d289c81-5878-46d4-8554-54e1e3d8b5cb",
    "Log Analytics Reader": "73c42c96-874c-492b-b04d-ab87d138a893",
    "Storage Blob Data Contributor": "ba92f5b4-2d11-453d-a403-e96b0029c9fe",
    "Storage Blob Data Reader": "2a2b9908-6ea1-4ae2-8e65-a410df84e7d1",
}
AZURE_SECURITY_INSIGHTS_APP_ID = "98785600-1bb7-4fb9-b9fa-19afe2c8a360"   # the same app in every tenant

PLACEHOLDERS = {
    "__SUBSCRIPTION_ID__": "SUB",
    "__RESOURCE_GROUP__": "RG",
    "__LOCATION__": "LOCATION",
    "__TENANT_ID__": "TENANT",
    "__WORKSPACE_RESOURCE_ID__": "WS_ID",
    "__DCE_RESOURCE_ID__": "DCE_ID",
    "__LAKE_TABLE__": "LAKE_TABLE",
    "__ABSTRACT_BASE_URL__": "ABSTRACT_BASE_URL",
    "__ABSTRACT_VENDOR_ACCOUNT_ID__": "ABSTRACT_VENDOR_ACCOUNT_ID",
    "__KEY_VAULT_SECRET_URI__": "KV_SECRET_URI",
}
DOWNLOAD_PARAMETER_SET = {
    "nativeVendors": [], "laneFamilies": [], "excludeAsimFromAbstractTable": False, "lakeCategories": [],
    "enabledAnalyticsRules": [], "enableAutomationRules": False, "lookbackHours": 24,
    "note": "Files match these template values. Other values change the rule's transformations and the content queries:"
            " take those bodies from a what-if of the template (component dcr).",
}

# ---------------------------------------------------------------------------------------------------------------------
# Shared preamble: the variables every block reads, and `fill`, which writes a download with its placeholders replaced.
# ---------------------------------------------------------------------------------------------------------------------
PREAMBLE_AZ = r'''# Run in bash (Azure Cloud Shell or a local shell with Azure CLI 2.60 or later).
SUB=<subscription-id>; RG=<resource-group>; LOCATION=<region>     # the workspace's region
WS=<workspace-name>; DCE=abstract-dce; DCR=abstract-dcr; TABLE=AbstractEventLogs_CL
DL=./abstract-manual          # folder holding this guide's downloads
OUT=./abstract-manual-filled  # filled copies are written here
az account set --subscription "$SUB"
TENANT=$(az account show --query tenantId -o tsv)
az extension add --name monitor-control-service --upgrade --only-show-errors   # az monitor data-collection
mkdir -p "$OUT"
fill() {  # fill <download> : copy with placeholders replaced; prints the filled path
  sed -e "s|__SUBSCRIPTION_ID__|$SUB|g" -e "s|__RESOURCE_GROUP__|$RG|g" -e "s|__LOCATION__|$LOCATION|g" \
      -e "s|__TENANT_ID__|$TENANT|g" -e "s|__WORKSPACE_RESOURCE_ID__|${WS_ID:-}|g" -e "s|__DCE_RESOURCE_ID__|${DCE_ID:-}|g" \
      -e "s|__LAKE_TABLE__|${LAKE_TABLE:-}|g" -e "s|__ABSTRACT_BASE_URL__|${ABSTRACT_BASE_URL:-https://api.abstractsecurity.app}|g" \
      -e "s|__ABSTRACT_VENDOR_ACCOUNT_ID__|${ABSTRACT_VENDOR_ACCOUNT_ID:-}|g" -e "s|__KEY_VAULT_SECRET_URI__|${KV_SECRET_URI:-}|g" \
      "$DL/$1" > "$OUT/$1" && echo "$OUT/$1"
}
ARM=https://management.azure.com   # jq is also used (preinstalled in Cloud Shell)'''

PREAMBLE_PS = r'''# Run in PowerShell 7 with the Az modules (Az.Accounts, Az.Resources, Az.OperationalInsights, Az.Monitor,
# Az.SecurityInsights, Az.KeyVault, Az.ApplicationInsights, Az.LogicApp).
$Sub = '<subscription-id>'; $Rg = '<resource-group>'; $Location = '<region>'
$Ws = '<workspace-name>'; $Dce = 'abstract-dce'; $Dcr = 'abstract-dcr'; $Table = 'AbstractEventLogs_CL'
$Dl = './abstract-manual'; $Out = './abstract-manual-filled'
Set-AzContext -Subscription $Sub | Out-Null
$Tenant = (Get-AzContext).Tenant.Id
New-Item -ItemType Directory -Force -Path $Out | Out-Null
function Fill([string]$Name) {   # copy of a download with its placeholders replaced; returns the filled path
  $t = Get-Content -Raw "$Dl/$Name"
  $map = @{ '__SUBSCRIPTION_ID__' = $Sub; '__RESOURCE_GROUP__' = $Rg; '__LOCATION__' = $Location; '__TENANT_ID__' = $Tenant
            '__WORKSPACE_RESOURCE_ID__' = $WsId; '__DCE_RESOURCE_ID__' = $DceId; '__LAKE_TABLE__' = $LakeTable
            '__ABSTRACT_BASE_URL__' = ($AbstractBaseUrl ?? 'https://api.abstractsecurity.app')
            '__ABSTRACT_VENDOR_ACCOUNT_ID__' = $AbstractVendorAccountId; '__KEY_VAULT_SECRET_URI__' = $KvSecretUri }
  foreach ($k in $map.Keys) { $t = $t.Replace($k, [string]$map[$k]) }
  Set-Content -Path "$Out/$Name" -Value $t -NoNewline; return "$Out/$Name"
}'''

# Lookups each block starts with, so a block can be run on its own.
_AZ_WS = 'WS_ID=$(az monitor log-analytics workspace show -g "$RG" -n "$WS" --query id -o tsv)'
_AZ_DCE = 'DCE_ID=$(az monitor data-collection endpoint show -g "$RG" -n "$DCE" --query id -o tsv)'
_AZ_DCR = 'DCR_ID=$(az monitor data-collection rule show -g "$RG" -n "$DCR" --query id -o tsv)'
_PS_WS = '$WsId = (Get-AzOperationalInsightsWorkspace -ResourceGroupName $Rg -Name $Ws).ResourceId'
_PS_DCE = '$DceId = (Get-AzDataCollectionEndpoint -ResourceGroupName $Rg -Name $Dce).Id'
_PS_DCR = '$DcrId = (Get-AzDataCollectionRule -ResourceGroupName $Rg -Name $Dcr).Id'
_SI = "providers/Microsoft.SecurityInsights"

# ---------------------------------------------------------------------------------------------------------------------
# Downloads, generated from the template sources
# ---------------------------------------------------------------------------------------------------------------------
_RULE_FILES = {   # alertRules id in content.json -> download name (option value of enabledAnalyticsRules)
    "c0543ccb-b53d-5e56-917f-9210def2c413": "high-or-critical",
    "7918c399-841e-5466-ade1-8dc5ac08a6c5": "repeated-auth-failures",
    "39247486-937c-5d06-bb48-49211a154781": "finding",
    "a8979ebf-506b-5961-8d6a-14d6c6d04cbb": "data-stopped",
    "6126efee-c110-5e32-9653-e66192fc6c77": "new-source",
    "8c0dfe7d-54e5-5356-8616-1709a3724040": "ingestion-errors",
}
_AUTOMATION_FILES = {   # automationRules id -> download stem (named by what each one does, not by display name)
    "d3e4f5a6-7182-5c9d-0e1f-2a3b4c5d6e7f": "automation-tag",
    "e4f5a6b7-8293-5daf-1f2a-3b4c5d6e7f80": "automation-run-verdict",
    "f5a6b7c8-93a4-5eb0-2a3b-4c5d6e7f8091": "automation-tune-at-source",
}
_WORKBOOKS = {"8035733e-31c0-5561-b0b0-121fafff0c54": "workbook-abstract", "d07cfab9-8d01-51ae-854f-d42da10b792f": "workbook-discovery"}
PLAYBOOKS = ["Abstract-Enrich-Incident", "Abstract-Verdict", "Abstract-Tune-At-Source"]
HUNTING = ["Abstract_RareProduct", "Abstract_HighRiskIdentities", "Abstract_DailyValueSummary", "Abstract_SourcesOnlyInAbstractTable"]


def _load(p: Path):
    return json.loads(p.read_text())


def _literal(s: str) -> str:
    """An ARM string that is not an expression; '[[' escapes a leading '['."""
    return s[1:] if s.startswith("[[") else s


def _resolve_vendors(text: str, vendors: list[str]) -> str:
    # ARM string() of an array is compact JSON.
    return text.replace("__ABSTRACT_NATIVE_VENDORS__", json.dumps(vendors, separators=(",", ":")))


def table_columns() -> list[dict]:
    """AbstractEventLogs_CL columns exactly as main.bicep sends them (dateTime with a capital T, the rest lower case)."""
    cols = _load(MODULES / "sentinel-destination.schema.json")["tableColumns"]
    return [{"name": c["name"], "type": "dateTime" if c["type"].lower() == "datetime" else c["type"].lower()} for c in cols]


def dcr_body(asim: bool) -> dict:
    """The main rule's body for the default choices: the catch-all, plus the eight ASIM dataflows when asim is true
    (store-once off, no lake, no vendor lanes: exactly what main.bicep builds for those values)."""
    schema = _load(MODULES / "sentinel-destination.schema.json")
    flows = [{"streams": [STREAM], "destinations": [DESTINATION], "transformKql": schema["transformKql"], "outputStream": STREAM}]
    if asim:
        for route in _load(MODULES / "sentinel-asim-routes.generated.json")["routes"]:
            flows.append({"streams": [STREAM], "destinations": [DESTINATION], "transformKql": route["transformKql"],
                          "outputStream": route["outputStream"]})
    return {"location": "__LOCATION__", "properties": {
        "dataCollectionEndpointId": "__DCE_RESOURCE_ID__",
        "streamDeclarations": {STREAM: {"columns": [{"name": c["name"], "type": c["type"].lower()} for c in schema["streamColumns"]]}},
        "destinations": {"logAnalytics": [{"workspaceResourceId": "__WORKSPACE_RESOURCE_ID__", "name": DESTINATION}]},
        "dataFlows": flows}}


def build_downloads(outdir: Path, vendors: list[str] | None = None, read_asim: bool = False) -> list[str]:
    """Write every file the manual steps load into outdir. Returns the file names."""
    vendors = vendors or []
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {}
    cols = table_columns()
    files["abstract-table.columns.txt"] = " ".join(f"{c['name']}={c['type']}" for c in cols) + "\n"
    files["abstract-table.json"] = json.dumps({"properties": {"schema": {"name": TABLE, "columns": cols}}}, indent=2)
    files["abstract-lake-table.json"] = json.dumps({"properties": {"plan": "Auxiliary", "totalRetentionInDays": 365,
                                                                   "schema": {"name": "__LAKE_TABLE__", "columns": cols}}}, indent=2)
    files["abstract-dcr.rule.json"] = json.dumps(dcr_body(asim=False), indent=2)
    files["abstract-dcr-asim.rule.json"] = json.dumps(dcr_body(asim=True), indent=2)
    files["abstract-dcr-errors.logs.json"] = json.dumps([{"category": "LogErrors", "enabled": True}])

    content = _load(SOLUTION / "content/content.json")
    var = content["variables"]
    ws_rule = "__WORKSPACE_RESOURCE_ID__/" + _SI + "/alertRules/"
    for r in content["resources"]:
        t, name, props = r["type"], r.get("name", ""), r.get("properties", {})
        if t.endswith("/savedSearches"):
            ss = name.split("/")[-1].rstrip("')]")
            if ss == "ASim_AbstractEvent":
                q = var["parserQuery"].replace("__ABSTRACT_READ_ASIM__", "true" if read_asim else "false")
                files["ASim_AbstractEvent.kql"] = _resolve_vendors(q, vendors)
            else:
                q = props["query"]
                q = _resolve_vendors(var["huntTableOnly"], vendors) if q.startswith("[replace(") else _literal(q)
                files[f"{ss}.kql"] = q
                body = {k: v for k, v in props.items() if k != "etag"}
                body["query"] = q
                files[f"{ss}.savedsearch.json"] = json.dumps({"properties": body}, indent=2)
        elif t.endswith("/alertRules"):
            rid = name.split("/")[-1].rstrip("')]")
            p = dict(props)
            var_name = p["query"].split("variables('")[1].split("')")[0]
            p["query"] = _resolve_vendors(var[var_name], vendors)
            p["enabled"] = False
            files[f"rule-{_RULE_FILES[rid]}.json"] = json.dumps({"kind": r["kind"], "properties": p}, indent=2)
        elif t.endswith("/automationRules"):
            aid = name.split("/")[-1].rstrip("')]")
            p = json.loads(json.dumps(props))
            p["triggeringLogic"]["isEnabled"] = False
            for c in p["triggeringLogic"]["conditions"]:
                vals = c["conditionProperties"].get("propertyValues", [])
                c["conditionProperties"]["propertyValues"] = [
                    ws_rule + v.split("'Microsoft.SecurityInsights', '")[1].split("'")[0] if v.startswith("[resourceId(") else v for v in vals]
            for a in p["actions"]:
                cfg = a.get("actionConfiguration", {})
                if "logicAppResourceId" in cfg:
                    la = cfg["logicAppResourceId"].split("'")[3]
                    cfg["logicAppResourceId"] = f"/subscriptions/__SUBSCRIPTION_ID__/resourceGroups/__RESOURCE_GROUP__/providers/Microsoft.Logic/workflows/{la}"
                    cfg["tenantId"] = "__TENANT_ID__"
            files[f"{_AUTOMATION_FILES[aid]}.json"] = json.dumps({"properties": p}, indent=2)
        elif t.endswith("/workbooks"):
            wid = name.split("'")[-2]
            data = props["serializedData"]
            if data.startswith("[replace("):
                data = var["hubWorkbook"].replace("__WORKSPACE_ID__", "__WORKSPACE_RESOURCE_ID__")
            files[f"{_WORKBOOKS[wid]}.json"] = _literal(data)
            files[f"{_WORKBOOKS[wid]}.meta.json"] = json.dumps({"displayName": props["displayName"], "category": props["category"],
                                                                "version": props["version"], "kind": r["kind"]}, indent=2)
        elif t.endswith("/dataConnectorDefinitions"):
            p = json.loads(json.dumps(props))
            ui = p["connectorUiConfig"]
            ui["logo"] = var["logo"]
            ui["graphQueries"][0]["baseQuery"] = _resolve_vendors(var["connectorBase"], vendors)
            ui["dataTypes"][0]["lastDataReceivedQuery"] = _resolve_vendors(var["connectorLast"], vendors)
            ui["connectivityCriteria"][0]["value"][0] = _resolve_vendors(var["connectorConnected"], vendors)
            files["data-connector.json"] = json.dumps({"kind": r["kind"], "properties": p}, indent=2)
        elif t == "Microsoft.Resources/deployments":
            tpl = props["template"]
            book = props["parameters"]["PlaybookName"]["value"]
            conn = f"azuresentinel-{book}"
            api = "/subscriptions/__SUBSCRIPTION_ID__/providers/Microsoft.Web/locations/__LOCATION__/managedApis/azuresentinel"
            c_props = dict(tpl["resources"][0]["properties"]); c_props["displayName"] = conn; c_props["api"] = {"id": api}
            files[f"playbook-{book}.connection.json"] = json.dumps({"location": "__LOCATION__", "kind": tpl["resources"][0].get("kind", "V1"),
                                                                    "properties": c_props}, indent=2)
            wf = tpl["resources"][1]["properties"]
            definition = json.loads(json.dumps(wf["definition"]).replace(
                "[concat('https://', substring(environment().suffixes.keyvaultDns, 1))]", "https://vault.azure.net"))
            params = {"$connections": {"value": {"azuresentinel": {
                "connectionId": f"/subscriptions/__SUBSCRIPTION_ID__/resourceGroups/__RESOURCE_GROUP__/providers/Microsoft.Web/connections/{conn}",
                "connectionName": conn, "id": api, "connectionProperties": {"authentication": {"type": "ManagedServiceIdentity"}}}}},
                "abstractBaseUrl": {"value": "__ABSTRACT_BASE_URL__"},
                "abstractVendorAccountId": {"value": "__ABSTRACT_VENDOR_ACCOUNT_ID__"},
                "keyVaultSecretUri": {"value": "__KEY_VAULT_SECRET_URI__"}}
            if "lookbackHours" in wf["parameters"]:
                params["lookbackHours"] = {"value": 24}
            files[f"playbook-{book}.workflow.json"] = json.dumps({"location": "__LOCATION__", "identity": {"type": "SystemAssigned"},
                                                                  "properties": {"state": wf["state"], "definition": definition,
                                                                                 "parameters": params}}, indent=2)
    files["workbook-discovery-inventory.json"] = (DISCOVERY / "payload/workbook.json").read_text()
    for n, text in files.items():
        assert "[parameters(" not in text and "[variables(" not in text and "[concat(" not in text, n
        (out / n).write_text(text)
    return sorted(files)


# ---------------------------------------------------------------------------------------------------------------------
# Components
# ---------------------------------------------------------------------------------------------------------------------
GLOBAL_SETTINGS = {
    "location": "The region every step uses ($LOCATION). The endpoint and rules must be in the workspace's region.",
    "tags": "Add --tags (az) or -Tag (PowerShell) to each create command when your policy requires tags.",
    "deployDataPlane": "Components 1 to 8. Skip them when the data plane already exists.",
    "deployContent": "Components 10 and 11.",
    "installContentHubSolutions": "By hand: Microsoft Sentinel > Content hub > the vendor's solution > Install, after component 4. The "
                                  "template's switch does the same install with a deployment script.",
    "createAbstractDestination": "By hand: in Abstract, one Azure Sentinel Destination per rule with the values component 8 lists, or "
                                 "scripts/connect-abstract.sh for the main rule. The template's switch does it through the Abstract API.",
    "abstractDestinationName": "The destination's name in Abstract (createAbstractDestination).",
    "abstractDestinationActive": "Whether a new destination starts active (createAbstractDestination).",
    "abstractIntegrationId": "The Azure Sentinel Destination version (createAbstractDestination).",
    "abstractClientId": "The app's Application (client) ID for the destinations, when the app is yours (createAbstractDestination).",
    "abstractClientSecret": "The app's client secret for the destinations, when the app is yours (createAbstractDestination).",
    "abstractClientSecretUri": "The Key Vault secret holding the app's client secret (createAbstractDestination).",
}

COMPONENTS: list[dict] = [
    # 1 ----------------------------------------------------------------------------------------------------------------
    {
        "id": "workspace",
        "title": "Log Analytics workspace and Microsoft Sentinel",
        "creates": [
            "Microsoft.OperationalInsights/workspaces <workspace-name>: SKU PerGB2018, retention 90 days "
            "(workspaceRetentionDays), features.enableLogAccessUsingOnlyResourcePermissions true. The template names it "
            "abstract-sentinel-<hash> when workspaceName is empty.",
            "Microsoft.SecurityInsights/onboardingStates 'default' on the workspace (api-version 2024-03-01): Microsoft Sentinel on.",
        ],
        "settings": ["createWorkspace", "workspaceName", "workspaceRetentionDays", "existingWorkspaceLocation", "location", "tags"],
        "portal": [
            "Search for Log Analytics workspaces › Create: subscription, resource group, name, region › Review + create › Create.",
            "The workspace › Settings › Usage and estimated costs › Data retention: 90 days (or your workspaceRetentionDays) › OK.",
            "Search for Microsoft Sentinel › Create › select the workspace › Add.",
            "Skip all three steps for an existing workspace that already runs Microsoft Sentinel; note its region for every later step.",
        ],
        "az": PREAMBLE_AZ + r'''
az group create -n "$RG" -l "$LOCATION" -o none
az monitor log-analytics workspace create -g "$RG" -n "$WS" -l "$LOCATION" --sku PerGB2018 --retention-time 90 -o none
''' + _AZ_WS + r'''
az rest --method put --url "$ARM$WS_ID/providers/Microsoft.SecurityInsights/onboardingStates/default?api-version=2024-03-01" \
  --body '{"properties":{}}' -o none''',
        "powershell": PREAMBLE_PS + r'''
New-AzResourceGroup -Name $Rg -Location $Location
New-AzOperationalInsightsWorkspace -ResourceGroupName $Rg -Name $Ws -Location $Location -Sku PerGB2018 -RetentionInDays 90
New-AzSentinelOnboardingState -ResourceGroupName $Rg -WorkspaceName $Ws -Name default''',
        "done_when": {
            "portal": {"check": "Microsoft Sentinel lists the workspace.", "proves": "Sentinel is on for it."},
            "az": {"check": 'az monitor log-analytics workspace show -g "$RG" -n "$WS" --query "{state:provisioningState,days:retentionInDays,rp:features.enableLogAccessUsingOnlyResourcePermissions}"; '
                            'az rest --method get --url "$ARM$WS_ID/providers/Microsoft.SecurityInsights/onboardingStates/default?api-version=2024-03-01" --query name -o tsv',
                   "proves": "state Succeeded, days 90, rp true; the second command prints default."},
            "powershell": {"check": "Get-AzSentinelOnboardingState -ResourceGroupName $Rg -WorkspaceName $Ws -Name default",
                           "proves": "An object named default is returned."},
        },
        "notes": [
            "workspaceRetentionDays: replace 90 in --retention-time / -RetentionInDays (7 to 730). The lab run proved the default.",
            "New workspaces get resource-context access (enableLogAccessUsingOnlyResourcePermissions true) by default; the read-back confirms it.",
            "The template never changes an existing workspace's SKU, retention, daily cap or network settings; neither do these steps.",
            "Microsoft creates the ASim tables a minute or two after Sentinel is switched on; component 4 with ASIM waits for them.",
            "The onboarding state can read back NotFound for about a minute after the PUT (seen in the lab run); read it again before acting.",
        ],
    },
    # 2 ----------------------------------------------------------------------------------------------------------------
    {
        "id": "dce",
        "title": "Data Collection Endpoint",
        "creates": ["Microsoft.Insights/dataCollectionEndpoints abstract-dce (dataCollectionEndpointName), in the workspace's "
                    "region, networkAcls.publicNetworkAccess Enabled (api-version 2024-03-11). Its logsIngestion.endpoint is "
                    "the Data Collection Endpoint value Abstract needs."],
        "settings": ["dataCollectionEndpointName", "location", "existingWorkspaceLocation", "tags"],
        "portal": [
            "Monitor › Settings › Data Collection Endpoints › Create: name abstract-dce, the workspace's resource group and region › Review + create › Create.",
            "abstract-dce › Overview: copy the Logs Ingestion URL.",
        ],
        "az": PREAMBLE_AZ + r'''
az monitor data-collection endpoint create -g "$RG" -n "$DCE" -l "$LOCATION" --public-network-access Enabled -o none''',
        "powershell": PREAMBLE_PS + r'''
New-AzDataCollectionEndpoint -ResourceGroupName $Rg -Name $Dce -Location $Location -NetworkAclsPublicNetworkAccess Enabled''',
        "done_when": {
            "portal": {"check": "abstract-dce › Overview shows a Logs Ingestion URL.", "proves": "The endpoint exists in that region."},
            "az": {"check": 'az monitor data-collection endpoint show -g "$RG" -n "$DCE" --query "{state:provisioningState,url:logsIngestion.endpoint,net:networkAcls.publicNetworkAccess}"',
                   "proves": "state Succeeded, url https://abstract-dce-....ingest.monitor.azure.com, net Enabled."},
            "powershell": {"check": "(Get-AzDataCollectionEndpoint -ResourceGroupName $Rg -Name $Dce).LogIngestionEndpoint",
                           "proves": "An https URL ending in .ingest.monitor.azure.com."},
        },
        "notes": ["The endpoint must be in the workspace's region; a mismatch fails the rule in component 4."],
    },
    # 3 ----------------------------------------------------------------------------------------------------------------
    {
        "id": "table",
        "title": "Custom table AbstractEventLogs_CL",
        "creates": [
            "Microsoft.OperationalInsights/workspaces/tables AbstractEventLogs_CL with 75 columns (download abstract-table.json "
            "or abstract-table.columns.txt; generated from _modules/sentinel/sentinel-destination.schema.json): TimeGenerated, one "
            "column per top-level key of the Abstract event, and acs_id / acs_type, which the rule's transformation fills from the "
            "payload's id and type keys.",
            "Plan: none sent when customTablePlan is Keep, so a new table is Analytics. Total retention: none sent when "
            "customTableRetentionDays is 0, so the table takes the workspace's.",
        ],
        "settings": ["customTablePlan", "customTableRetentionDays"],
        "portal": [
            "Log Analytics workspaces › the workspace › Tables › Create › New custom log (DCR-based): table name AbstractEventLogs, "
            "table plan Analytics, Create a new data collection rule abstract-dcr, endpoint abstract-dce › Next.",
            "Browse for files › all_fields.json. Transformation editor: paste all_fields.transform.txt › Run › Apply › Next › Create.",
            "To set plan or retention later: Tables › AbstractEventLogs_CL › ... › Manage table › Table plan, and Data retention "
            "settings › Total retention › Save.",
        ],
        "az": PREAMBLE_AZ + r'''
az monitor log-analytics workspace table create -g "$RG" --workspace-name "$WS" -n "$TABLE" \
  --columns $(cat "$DL/abstract-table.columns.txt") --plan Analytics -o none
# Only when you set customTableRetentionDays (az accepts up to 2556; use az rest with the body below for more):
# az monitor log-analytics workspace table update -g "$RG" --workspace-name "$WS" -n "$TABLE" --total-retention-time <days>
# Same table through the REST body the template sends (any plan, retention up to 4383):
# ''' + _AZ_WS + r''' && az rest --method put --url "$ARM$WS_ID/tables/$TABLE?api-version=2025-07-01" --body @"$DL/abstract-table.json"''',
        "powershell": PREAMBLE_PS + r'''
$cols = @{}
foreach ($c in (Get-Content -Raw "$Dl/abstract-table.json" | ConvertFrom-Json).properties.schema.columns) { $cols[$c.name] = $c.type }
New-AzOperationalInsightsTable -ResourceGroupName $Rg -WorkspaceName $Ws -TableName $Table -Column $cols -Plan Analytics
# Only when you set customTableRetentionDays:
# Update-AzOperationalInsightsTable -ResourceGroupName $Rg -WorkspaceName $Ws -TableName $Table -TotalRetentionInDays <days>''',
        "done_when": {
            "portal": {"check": "Tables lists AbstractEventLogs_CL with Type Custom table (DCR-based) and the plan you chose.", "proves": "The table exists."},
            "az": {"check": 'az monitor log-analytics workspace table show -g "$RG" --workspace-name "$WS" -n "$TABLE" --query "{plan:plan,cols:length(schema.columns),total:totalRetentionInDays}"',
                   "proves": "plan Analytics and cols 75 (the 75 includes TimeGenerated)."},
            "powershell": {"check": "(Get-AzOperationalInsightsTable -ResourceGroupName $Rg -WorkspaceName $Ws -TableName $Table).Plan",
                           "proves": "Analytics."},
        },
        "notes": [
            "customTablePlan: Keep means send no plan (a new table is Analytics); for Basic change --plan, for Auxiliary use the az rest body with \"plan\": \"Auxiliary\" added. customTableRetentionDays: the commented update line. The lab run proved Analytics with no retention.",
            "The portal route differs from the template: all_fields.json has 73 keys and no id or type, and all_fields.transform.txt only sets "
            "TimeGenerated, so the portal-built table has no acs_id column and acs_type is not filled from type. The Azure CLI and PowerShell "
            "routes build the template's exact 75 columns. To match the template after a portal build, load abstract-dcr.rule.json in component 4.",
            "Changing the plan is allowed once a week per table (Microsoft Learn, logs-table-plans). Shortening retention deletes older data.",
            "az table create accepts plan Analytics or Basic only; Auxiliary goes through az rest (component 8).",
        ],
    },
    # 4 ----------------------------------------------------------------------------------------------------------------
    {
        "id": "dcr",
        "title": "Data Collection Rule: catch-all, ASIM, vendor lanes and lane-family rules",
        "creates": [
            "Microsoft.Insights/dataCollectionRules abstract-dcr (dataCollectionRuleName), api-version 2024-03-11, in the workspace's region, "
            "on abstract-dce. One input stream Custom-AbstractEventLogs_CL (75 columns, from the schema file). One destination named "
            "abstractSentinelWorkspace (the workspace).",
            "Dataflow 1, the catch-all: Custom-AbstractEventLogs_CL to AbstractEventLogs_CL, with the schema's transformKql (sets TimeGenerated "
            "from timestamp, else ingested_time, else now(); renames id to acs_id and type to acs_type).",
            "With enableAsim: one dataflow per schema in asimSchemas (AuditEvent, Authentication, Dns, FileEvent, NetworkSession, ProcessEvent, "
            "RegistryEvent, WebSession) into Microsoft-ASim<schema> tables, transforms from _modules/sentinel/sentinel-asim-routes.generated.json.",
            "With excludeAsimFromAbstractTable, lakeTableName + lakeCategories, nativeVendors or matchLaneKey: the catch-all transformation is "
            "rewritten (selection flags, exclusions) and a lake dataflow and one dataflow per vendor lane are added. With nativeVendors okta or "
            "crowdstrike-hosts the template also creates OktaV2_CL / CrowdStrikeHostsV2_CL.",
            "With laneFamilies: one more rule per family, named abstract-dcr-<family> (family-dcr.bicep), on the same endpoint and stream, holding "
            "only that family's lanes (no catch-all, ASIM or lake), tagged abstract-lane-family=<family> and abstract-main-rule=abstract-dcr. "
            "Each family rule gets its own Monitoring Metrics Publisher grant (component 7) and DCRLogErrors setting (component 5).",
        ],
        "settings": ["dataCollectionRuleName", "enableAsim", "asimSchemas", "excludeAsimFromAbstractTable", "lakeTableName", "lakeCategories",
                     "nativeVendors", "laneFamilies", "matchLaneKey", "oktaDomain", "excludeNativeVendorsFromAsim", "location", "tags"],
        "portal": [
            "Catch-all only: the custom log wizard in component 3 already created abstract-dcr with one dataflow.",
            "Anything more (ASIM, vendor lanes, lake, store-once, family rules) has no portal wizard. Load the rule as JSON: search for "
            "Deploy a custom template › Build your own template in the editor › paste a template whose resources array holds the rule "
            "(type Microsoft.Insights/dataCollectionRules, apiVersion 2024-03-11, name abstract-dcr, and the location and properties of the "
            "filled abstract-dcr-asim.rule.json) › Save › choose the resource group › Review + create › Create.",
            "Or open an existing rule: Monitor › Data Collection Rules › abstract-dcr › Automation › Export template › Deploy, edit the "
            "dataFlows there, then Review + create. (Path not confirmed on Learn beyond 'Export template' and 'Deploy'.)",
            "Each lane-family rule is a separate rule built the same way, named abstract-dcr-<family>, with tags abstract-lane-family and "
            "abstract-main-rule.",
        ],
        "az": PREAMBLE_AZ + "\n" + _AZ_WS + "\n" + _AZ_DCE + r'''
PARAMS=""   # empty: the template's default routes. Set it to a parameters file for store-once, the lake, vendor lanes or lane families.
if [ -z "$PARAMS" ]; then
  # Without ASIM use RULE=abstract-dcr.rule.json. With enableAsim (all eight schemas) wait until Sentinel has created the ASim tables.
  RULE=abstract-dcr-asim.rule.json
  until az monitor log-analytics workspace table show -g "$RG" --workspace-name "$WS" -n ASimWebSessionLogs -o none 2>/dev/null; do sleep 30; done
  az monitor data-collection rule create -g "$RG" -n "$DCR" -l "$LOCATION" --rule-file "$(fill $RULE)" -o none
else
  # The template evaluates its own rule text for your choices; what-if reads and deploys nothing.
  # abstract-sentinel-solution.json is the solution template (azuredeploy.json) from this guide's downloads.
  az deployment group what-if -g "$RG" --template-file "$DL/abstract-sentinel-solution.json" --parameters @"$PARAMS" \
    --result-format FullResourcePayloads --no-pretty-print > "$OUT/whatif.json"
  # New vendor tables (OktaV2_CL, CrowdStrikeHostsV2_CL, ...), then every rule: the main rule and each abstract-dcr-<family>.
  for id in $(jq -r '.changes[] | select(.changeType=="Create") | .resourceId | select(test("/tables/[^/]+$"))' "$OUT/whatif.json"); do
    jq --arg id "$id" '.changes[] | select(.resourceId==$id) | .after | {properties: {schema: {name: .properties.schema.name, columns: .properties.schema.columns}}}' \
      "$OUT/whatif.json" > "$OUT/table.json"
    az rest --method put --url "$ARM$id?api-version=2025-07-01" --body @"$OUT/table.json" -o none
  done
  for id in $(jq -r '.changes[] | select(.changeType=="Create" or .changeType=="Modify") | .resourceId | select(test("/dataCollectionRules/[^/]+$"))' "$OUT/whatif.json"); do
    jq --arg id "$id" '.changes[] | select(.resourceId==$id) | .after | {location, properties: (.properties | {dataCollectionEndpointId, streamDeclarations, destinations, dataFlows})} + (if .tags then {tags} else {} end)' \
      "$OUT/whatif.json" > "$OUT/rule.json"
    az rest --method put --url "$ARM$id?api-version=2024-03-11" --body @"$OUT/rule.json" -o none
  done
fi''',
        "powershell": PREAMBLE_PS + "\n" + _PS_WS + "\n" + _PS_DCE + r'''
$Rule = Fill 'abstract-dcr-asim.rule.json'     # or 'abstract-dcr.rule.json' without ASIM
New-AzDataCollectionRule -ResourceGroupName $Rg -Name $Dcr -JsonFilePath $Rule
# Other choices (store-once, lake, vendor lanes, lane families): read the evaluated bodies from a what-if.
$wi = Get-AzResourceGroupDeploymentWhatIfResult -ResourceGroupName $Rg -TemplateFile "$Dl/abstract-sentinel-solution.json" `
        -TemplateParameterFile '<your-parameters-file>' -ResultFormat FullResourcePayloads
foreach ($c in $wi.Changes | Where-Object { $_.ChangeType -eq 'Create' -and $_.FullyQualifiedResourceId -match '/tables/[^/]+$' }) {
  $a = $c.After | ConvertTo-Json -Depth 40 | ConvertFrom-Json
  $body = @{ properties = @{ schema = @{ name = $a.properties.schema.name; columns = $a.properties.schema.columns } } } | ConvertTo-Json -Depth 40
  Invoke-AzRestMethod -Method PUT -Path "$($c.FullyQualifiedResourceId)?api-version=2025-07-01" -Payload $body
}
foreach ($c in $wi.Changes | Where-Object { $_.ChangeType -in 'Create','Modify' -and $_.FullyQualifiedResourceId -match '/dataCollectionRules/[^/]+$' }) {
  $a = $c.After | ConvertTo-Json -Depth 40 | ConvertFrom-Json
  $p = $a.properties
  $body = @{ location = $a.location; tags = $a.tags; properties = @{ dataCollectionEndpointId = $p.dataCollectionEndpointId
             streamDeclarations = $p.streamDeclarations; destinations = $p.destinations; dataFlows = $p.dataFlows } } | ConvertTo-Json -Depth 40
  Invoke-AzRestMethod -Method PUT -Path "$($c.FullyQualifiedResourceId)?api-version=2024-03-11" -Payload $body
}
# The property names Changes, ChangeType, FullyQualifiedResourceId and After are those of the what-if result object; Learn's
# cmdlet page does not list them, so check them on your Az version (sourced, not run).''',
        "done_when": {
            "portal": {"check": "Monitor › Data Collection Rules › abstract-dcr › Overview › JSON View: immutableId, and dataFlows lists one entry per route.",
                       "proves": "The rule exists with the routes you loaded."},
            "az": {"check": 'az monitor data-collection rule show -g "$RG" -n "$DCR" --query "{id:immutableId,flows:length(dataFlows),out:dataFlows[].outputStream}"',
                   "proves": "id dcr-...; flows 1 without ASIM, 9 with all eight schemas, more with the what-if route (11 for ASIM + store-once + lake + okta); out starts with Custom-AbstractEventLogs_CL. A rerun keeps the same id."},
            "powershell": {"check": "(Get-AzDataCollectionRule -ResourceGroupName $Rg -Name $Dcr).ImmutableId",
                           "proves": "A value starting dcr-."},
        },
        "notes": [
            "asimSchemas: abstract-dcr-asim.rule.json holds all eight schemas; for a subset delete the other ASim dataflows from it, or use the what-if route. The lab proved the default download (9 dataflows) and the what-if route for ASIM + store-once + lake + okta (11). Lane-family rules were not exercised.",
            "Azure allows 20 dataflows per rule and 15,360 characters per transformation. The main rule uses 1 catch-all, 1 per ASIM schema, 1 for "
            "the lake and 1 per vendor lane that stays on it.",
            "The portal's custom log wizard makes one dataflow per table. Multiple dataflows on one rule (ASIM, lanes, lake) are set only through "
            "the rule's JSON.",
            "The downloads match the template's defaults (DOWNLOAD_PARAMETER_SET). Store-once, the lake and vendor lanes rewrite the catch-all "
            "transformation, so for those take the rule from the what-if; never hand-edit the KQL.",
            "Abstract needs four values per rule: tenant ID, the endpoint URL (component 2), the rule's immutableId and the stream name "
            "Custom-AbstractEventLogs_CL. A family rule needs its own Abstract destination.",
            "Azure replaces a rule of the same name. Check Monitor › Data Collection Rules before creating abstract-dcr-<family>.",
        ],
    },
    # 5 ----------------------------------------------------------------------------------------------------------------
    {
        "id": "dcr-errors",
        "title": "DCRLogErrors diagnostic setting on the rule",
        "creates": ["Microsoft.Insights/diagnosticSettings abstract-dcr-errors on abstract-dcr (and on each family rule): log category "
                    "LogErrors enabled, sent to the workspace. Rows land in DCRLogErrors."],
        "settings": ["enableDcrErrorLogs"],
        "portal": ["Monitor › Data Collection Rules › abstract-dcr › Monitoring › Diagnostic settings › Add diagnostic setting: name "
                   "abstract-dcr-errors, category Log Errors, Send to Log Analytics workspace › the workspace › Save."],
        "az": PREAMBLE_AZ + "\n" + _AZ_WS + "\n" + _AZ_DCR + r'''
az monitor diagnostic-settings create --name abstract-dcr-errors --resource "$DCR_ID" --workspace "$WS_ID" \
  --logs @"$DL/abstract-dcr-errors.logs.json" -o none''',
        "powershell": PREAMBLE_PS + "\n" + _PS_WS + "\n" + _PS_DCR + r'''
$log = New-AzDiagnosticSettingLogSettingsObject -Category LogErrors -Enabled $true
New-AzDiagnosticSetting -Name abstract-dcr-errors -ResourceId $DcrId -WorkspaceId $WsId -Log $log''',
        "done_when": {
            "portal": {"check": "abstract-dcr › Diagnostic settings lists abstract-dcr-errors.", "proves": "Errors will reach DCRLogErrors."},
            "az": {"check": 'az monitor diagnostic-settings show --name abstract-dcr-errors --resource "$DCR_ID" --query "logs[?category==\'LogErrors\'].enabled | [0]"',
                   "proves": "true."},
            "powershell": {"check": "(Get-AzDiagnosticSetting -ResourceId $DcrId -Name abstract-dcr-errors).Log",
                           "proves": "Category LogErrors, Enabled True."},
        },
        "notes": ["The ingestion API answers 204 before it validates; a rejected row shows up only in DCRLogErrors, a few minutes later. "
                  "Each rule needs its own setting."],
    },
    # 6 ----------------------------------------------------------------------------------------------------------------
    {
        "id": "app",
        "title": "Entra app registration and client secret for Abstract",
        "creates": [
            "Not created by the template (ARM cannot create app registrations). azure-destination-sentinel/scripts/new-app-registration.sh "
            "does it: a single-tenant app (AzureADMyOrg), tag abstract:sentinel-destination, its service principal, and a client secret "
            "(display name abstract-sentinel-secret, 1 year, appended so existing secrets survive).",
            "No API permissions or admin consent: the app only receives the role in component 7.",
        ],
        "settings": ["principalId", "appMode", "appManagedIdentityResourceId", "appDisplayName", "appKeyVaultMode", "appKeyVaultName",
                     "appSecretName"],
        "portal": [
            "Microsoft Entra admin center › Entra ID › App registrations › New registration: name (for example Abstract-Sentinel-App), "
            "Accounts in this organizational directory only › Register.",
            "The app › Overview: copy Application (client) ID and Directory (tenant) ID.",
            "The app › Certificates & secrets › Client secrets › New client secret: description abstract-sentinel-secret, expiry 12 months › Add. "
            "Copy the Value now; it is shown once.",
            "Entra ID › Enterprise applications › the app › Overview: copy Object ID. This is principalId, not the client ID.",
        ],
        "az": PREAMBLE_AZ + r'''
APP_NAME=Abstract-Sentinel-App
APP_ID=$(az ad app create --display-name "$APP_NAME" --sign-in-audience AzureADMyOrg --query appId -o tsv)
az rest --method patch --url "https://graph.microsoft.com/v1.0/applications(appId='$APP_ID')" \
  --headers "Content-Type=application/json" --body '{"tags":["abstract:sentinel-destination"]}'
SP_OID=$(az ad sp create --id "$APP_ID" --query id -o tsv)
# The secret goes into a variable, never to the screen or a file. Enter it in the Abstract destination, then unset it.
CLIENT_SECRET=$(az ad app credential reset --id "$APP_ID" --append --display-name abstract-sentinel-secret --years 1 --query password -o tsv)''',
        "powershell": PREAMBLE_PS + r'''
$App = New-AzADApplication -DisplayName 'Abstract-Sentinel-App' -SignInAudience AzureADMyOrg
$Sp  = New-AzADServicePrincipal -ApplicationId $App.AppId
$Cred = New-AzADAppCredential -ApplicationId $App.AppId -EndDate (Get-Date).AddYears(1)
# $Cred.SecretText holds the value (property name not listed on the Learn page; confirm in your Az version). Do not print it.''',
        "done_when": {
            "portal": {"check": "App registrations › the app › Certificates & secrets lists abstract-sentinel-secret with an expiry date.",
                       "proves": "The app and secret exist."},
            "az": {"check": 'az ad sp show --id "$APP_ID" --query "{sp:id,app:appId}"; az ad app credential list --id "$APP_ID" --query "[].displayName"',
                   "proves": "sp is the object ID for principalId; the list contains abstract-sentinel-secret."},
            "powershell": {"check": "Get-AzADServicePrincipal -ApplicationId $App.AppId | Select-Object Id, AppId",
                           "proves": "Id is the object ID for principalId."},
        },
        "notes": [
            "Needs rights to register an app in the tenant.",
            "Abstract takes the client ID, the client secret value and the tenant ID. Store the secret in Key Vault or a password manager, never in a file that syncs.",
            "principalId is the service principal's object ID. The client ID fails with PrincipalNotFound or grants nothing.",
        ],
    },
    # 7 ----------------------------------------------------------------------------------------------------------------
    {
        "id": "dcr-role",
        "title": "Monitoring Metrics Publisher for the Abstract app on the rule(s)",
        "creates": ["Microsoft.Authorization/roleAssignments: role 3913510d-42f4-4e42-8a64-420c390055eb (Monitoring Metrics Publisher), "
                    "principal principalId, principalType ServicePrincipal, scope the Data Collection Rule only. One per family rule as well."],
        "settings": ["principalId"],
        "portal": ["Monitor › Data Collection Rules › abstract-dcr › Access control (IAM) › Add › Add role assignment: Monitoring Metrics "
                   "Publisher › Next › User, group, or service principal › Select members › the Abstract app › Review + assign. Repeat on each "
                   "abstract-dcr-<family> rule."],
        "az": PREAMBLE_AZ + "\n" + _AZ_DCR + r'''
SP_OID=$(az ad sp show --id "$APP_ID" --query id -o tsv)     # APP_ID from component 6
az role assignment create --assignee-object-id "$SP_OID" --assignee-principal-type ServicePrincipal \
  --role 3913510d-42f4-4e42-8a64-420c390055eb --scope "$DCR_ID" -o none''',
        "powershell": PREAMBLE_PS + "\n" + _PS_DCR + r'''
New-AzRoleAssignment -ObjectId $Sp.Id -ObjectType ServicePrincipal -RoleDefinitionName 'Monitoring Metrics Publisher' -Scope $DcrId''',
        "done_when": {
            "portal": {"check": "abstract-dcr › Access control (IAM) › Role assignments lists the app under Monitoring Metrics Publisher.", "proves": "The app can send."},
            "az": {"check": 'az role assignment list --assignee "$SP_OID" --scope "$DCR_ID" --query "[].roleDefinitionName" -o tsv',
                   "proves": "Monitoring Metrics Publisher."},
            "powershell": {"check": "Get-AzRoleAssignment -ObjectId $Sp.Id -Scope $DcrId | Select-Object RoleDefinitionName",
                           "proves": "Monitoring Metrics Publisher."},
        },
        "notes": ["Allow up to 30 minutes for the role to take effect (Microsoft Learn, logs ingestion tutorial).",
                  "The role lets the app send through this rule only; it cannot read data or change the rule. Deployer needs Owner or User Access Administrator."],
    },
    # 8 ----------------------------------------------------------------------------------------------------------------
    {
        "id": "lake",
        "title": "Data lake table (Auxiliary plan)",
        "creates": ["Microsoft.OperationalInsights/workspaces/tables <lakeTableName>: plan Auxiliary, totalRetentionInDays lakeRetentionDays "
                    "(default 365), the same 75 columns as AbstractEventLogs_CL. Created only when lakeTableName and lakeCategories are both set. "
                    "The lake dataflow and the catch-all's matching exclusion are in the rule (component 4, what-if route)."],
        "settings": ["lakeTableName", "lakeCategories", "lakeRetentionDays"],
        "portal": ["Log Analytics workspaces › the workspace › Tables › Create › New custom log (DCR-based): table name without _CL, Table plan "
                   "Auxiliary / Lake › then as in component 3. The wizard's own dataflow does not carry the template's category selection: "
                   "replace the rule from the what-if route in component 4."],
        "az": PREAMBLE_AZ + "\n" + _AZ_WS + r'''
LAKE_TABLE=AbstractLake_CL                     # your lakeTableName
az rest --method put --url "$ARM$WS_ID/tables/$LAKE_TABLE?api-version=2025-07-01" --body @"$(fill abstract-lake-table.json)" -o none''',
        "powershell": PREAMBLE_PS + "\n" + _PS_WS + r'''
$LakeTable = 'AbstractLake_CL'
Invoke-AzRestMethod -Method PUT -Path "$WsId/tables/$LakeTable`?api-version=2025-07-01" -Payload (Get-Content -Raw (Fill 'abstract-lake-table.json'))''',
        "done_when": {
            "portal": {"check": "Tables lists the table with plan Auxiliary.", "proves": "The lake table exists."},
            "az": {"check": 'az monitor log-analytics workspace table show -g "$RG" --workspace-name "$WS" -n "$LAKE_TABLE" --query "{plan:plan,total:totalRetentionInDays}"',
                   "proves": "plan Auxiliary, total 365."},
            "powershell": {"check": "(Get-AzOperationalInsightsTable -ResourceGroupName $Rg -WorkspaceName $Ws -TableName $LakeTable).Plan",
                           "proves": "Auxiliary."},
        },
        "notes": ["lakeRetentionDays: edit totalRetentionInDays (365) in abstract-lake-table.json, 30 to 4383.",
                  "No cmdlet or az table command creates an Auxiliary table: Microsoft Learn says to use az rest (REST, api-version 2025-07-01 here).",
                  "The /query API and the portal's Logs page show 0 rows for an Auxiliary table even when it holds data; count with the /search API.",
                  "Analytics rules, ASIM parsers and this solution's content do not run on lake rows."],
    },
    # 9 ----------------------------------------------------------------------------------------------------------------
    {
        "id": "keyvault",
        "title": "Key Vault and the Abstract API key secret",
        "creates": [
            "keyVaultMode Create: Microsoft.KeyVault/vaults abskvs-<hash> (or keyVaultName), SKU standard, RBAC authorization, soft delete 7 days, "
            "purge protection on, public network access Enabled.",
            "keyVaultMode Create or Existing: secret abstract-api-key (keyVaultSecretName) holding abstractApiKey, contentType 'Abstract API key', "
            "written through ARM (Microsoft.KeyVault/vaults/secrets), so the deployer needs no data-plane role.",
            "The playbooks read https://<vault>.vault.azure.net/secrets/<name>?api-version=7.4 (output abstractApiKeySecretUri).",
        ],
        "settings": ["keyVaultMode", "abstractApiKey", "keyVaultName", "keyVaultNameSuffix", "keyVaultSecretName", "keyVaultSecretUri"],
        "portal": [
            "Create a resource › Key Vault › Create: resource group, a unique name, region, pricing tier Standard, Days to retain deleted vaults 7, "
            "Purge protection Enable; Access configuration: Azure role-based access control › Review + create › Create.",
            "The vault › Access control (IAM) › Add role assignment: Key Vault Secrets Officer for yourself (to add the secret).",
            "The vault › Objects › Secrets › Generate/Import: name abstract-api-key, value the Abstract API key, content type Abstract API key › Create.",
            "The secret › Secret Identifier: copy it without the version and add ?api-version=7.4 (keyVaultSecretUri).",
        ],
        "az": PREAMBLE_AZ + r'''
KV=<vault-name>    # 3 to 24 letters, digits and hyphens, unique in Azure
az keyvault create -g "$RG" -n "$KV" -l "$LOCATION" --sku standard --enable-rbac-authorization true \
  --retention-days 7 --enable-purge-protection true --public-network-access Enabled -o none
KV_ID=$(az keyvault show -g "$RG" -n "$KV" --query id -o tsv)
# Written through ARM as the template does: no data-plane role needed. The key is read from a prompt into a 0600 file.
read -rs -p "Abstract API key: " ABSTRACT_API_KEY; echo
BODY=$(mktemp); chmod 600 "$BODY"
jq -n --arg v "$ABSTRACT_API_KEY" '{properties:{value:$v,contentType:"Abstract API key"}}' > "$BODY"; unset ABSTRACT_API_KEY
az rest --method put --url "$ARM$KV_ID/secrets/abstract-api-key?api-version=2026-02-01" --body @"$BODY" -o none; rm -f "$BODY"
KV_SECRET_URI="https://$KV.vault.azure.net/secrets/abstract-api-key?api-version=7.4"''',
        "powershell": PREAMBLE_PS + r'''
$Kv = '<vault-name>'
New-AzKeyVault -ResourceGroupName $Rg -Name $Kv -Location $Location -Sku Standard -EnablePurgeProtection `
  -SoftDeleteRetentionInDays 7 -PublicNetworkAccess Enabled           # RBAC authorization is the default
# Set-AzKeyVaultSecret is a data-plane call: first give yourself Key Vault Secrets Officer on the vault.
New-AzRoleAssignment -SignInName (Get-AzContext).Account.Id -RoleDefinitionName 'Key Vault Secrets Officer' -Scope (Get-AzKeyVault -VaultName $Kv).ResourceId
$Key = Read-Host -AsSecureString -Prompt 'Abstract API key'
Set-AzKeyVaultSecret -VaultName $Kv -Name abstract-api-key -SecretValue $Key -ContentType 'Abstract API key'
$KvSecretUri = "https://$Kv.vault.azure.net/secrets/abstract-api-key?api-version=7.4"''',
        "done_when": {
            "portal": {"check": "The vault › Objects › Secrets lists abstract-api-key, Enabled.", "proves": "The key is stored."},
            "az": {"check": 'az keyvault show -n "$KV" --query "{rbac:properties.enableRbacAuthorization,purge:properties.enablePurgeProtection,days:properties.softDeleteRetentionInDays}"; '
                            'az rest --method get --url "$ARM$KV_ID/secrets/abstract-api-key?api-version=2026-02-01" --query properties.secretUri -o tsv',
                   "proves": "rbac true, purge true, days 7; the second prints https://<vault>.vault.azure.net/secrets/abstract-api-key (no value is returned)."},
            "powershell": {"check": "Get-AzKeyVaultSecret -VaultName $Kv -Name abstract-api-key | Select-Object Name, Enabled, ContentType",
                           "proves": "Enabled True, ContentType Abstract API key."},
        },
        "notes": [
            "Purge protection cannot be turned off, and a deleted vault keeps its name for the 7-day retention; deleting the resource group does "
            "not free it. Redeploying with the same generated name then fails with VaultAlreadyExists (keyVaultNameSuffix).",
            "Never put the key on a command line or in a file that syncs; the steps read it from a prompt.",
            "With keyVaultMode None the template stores nothing; the playbooks read keyVaultSecretUri, or run without the Abstract API.",
        ],
    },
    # 10 ---------------------------------------------------------------------------------------------------------------
    {
        "id": "content",
        "title": "Content: parser, analytics rules, hunting queries, workbooks, data connector page, automation rule",
        "creates": [
            "Workspace function ASim_AbstractEvent (savedSearch, category ASIM, function alias ASim_AbstractEvent). Its text depends on store-once "
            "and the vendor lanes; the download is the default (reads AbstractEventLogs_CL only).",
            "Six Scheduled analytics rules with the template's fixed IDs, all disabled unless named in enabledAnalyticsRules: "
            "Abstract Security - High or Critical event (c0543ccb-…), Abstract - Repeated auth failures followed by success (7918c399-…), "
            "Abstract Security - Finding (39247486-…), Abstract Security - Data stopped arriving (a8979ebf-…), Abstract Security - New source seen "
            "(6126efee-…), Abstract Security - Ingestion errors (8c0dfe7d-…). api-version 2023-02-01-preview.",
            "Four hunting queries (savedSearches, category Hunting Queries): Abstract_RareProduct, Abstract_HighRiskIdentities, "
            "Abstract_DailyValueSummary, Abstract_SourcesOnlyInAbstractTable.",
            "Workbooks (kind shared, category sentinel, sourceId the workspace): Abstract Security for Microsoft Sentinel and Abstract Security - "
            "Sentinel Discovery.",
            "Data connector page AbstractSecurityConnector (dataConnectorDefinitions, kind Customizable, api-version 2022-09-01-preview), title "
            "Abstract Security (Security Data Pipeline).",
            "Automation rule Abstract - Tag & prioritize Abstract-originated incidents (d3e4f5a6-…, order 1): on incident created by the Finding, "
            "High or Critical and Repeated auth failures rules, add label Abstract Security. Disabled unless enableAutomationRules.",
            "The template also writes a contentPackages entry, one contentTemplate per item and metadata that link the items to the package "
            "'Abstract Security for Microsoft Sentinel'. The manual route does not: the items work, but show as custom content, not under the package.",
        ],
        "settings": ["deployContent", "deployParsers", "deployAnalyticsRules", "enabledAnalyticsRules", "deployHuntingQueries", "deployWorkbooks",
                     "deployDiscoveryWorkbook", "deployDataConnectors", "deployAutomationRules", "enableAutomationRules"],
        "portal": [
            "Parser: Logs › paste ASim_AbstractEvent.kql › Save › Save as function: Function name ASim_AbstractEvent, Legacy category ASIM › Save.",
            "Hunting queries: Microsoft Sentinel › Threat management › Hunting › Queries › New query: name and query from each "
            "Abstract_*.kql, description and tactics from the tags in its .savedsearch.json › Create.",
            "Analytics rules: no portal form carries the entity mappings and incident settings; use Microsoft Sentinel › Analytics › Import "
            "with an ARM template file holding the rule-*.json bodies (up to 50 rules per file). Imported rules get the template's IDs only if "
            "the file sets them.",
            "Workbooks: Microsoft Sentinel › Threat management › Workbooks › Add workbook › Edit › Advanced Editor (</>) › Gallery Template: "
            "paste workbook-abstract.json (filled) › Apply › Save as Abstract Security for Microsoft Sentinel. Repeat with workbook-discovery.json. "
            "(Pasting JSON into the Advanced Editor is not described on Learn; it describes copying out.)",
            "Data connector page: no portal form. Use the Azure CLI or PowerShell step.",
            "Automation rule: Microsoft Sentinel › Configuration › Automation › Create › Automation rule: When incident is created, condition "
            "Analytic rule name contains the three rules above, action Add tags › Abstract Security, order 1 › Apply.",
        ],
        "az": PREAMBLE_AZ + "\n" + _AZ_WS + r'''
SI="$ARM$WS_ID/providers/Microsoft.SecurityInsights"
az monitor log-analytics workspace saved-search create -g "$RG" --workspace-name "$WS" -n ASim_AbstractEvent \
  --category ASIM --display-name ASim_AbstractEvent --func-alias ASim_AbstractEvent --saved-query @"$DL/ASim_AbstractEvent.kql" -o none
for q in Abstract_RareProduct Abstract_HighRiskIdentities Abstract_DailyValueSummary Abstract_SourcesOnlyInAbstractTable; do
  az rest --method put --url "$ARM$WS_ID/savedSearches/$q?api-version=2022-10-01" --body @"$DL/$q.savedsearch.json" -o none
done
for r in high-or-critical:c0543ccb-b53d-5e56-917f-9210def2c413 repeated-auth-failures:7918c399-841e-5466-ade1-8dc5ac08a6c5 \
         finding:39247486-937c-5d06-bb48-49211a154781 data-stopped:a8979ebf-506b-5961-8d6a-14d6c6d04cbb \
         new-source:6126efee-c110-5e32-9653-e66192fc6c77 ingestion-errors:8c0dfe7d-54e5-5356-8616-1709a3724040; do
  az rest --method put --url "$SI/alertRules/${r#*:}?api-version=2023-02-01-preview" --body @"$DL/rule-${r%%:*}.json" -o none
done
for w in workbook-abstract workbook-discovery; do
  az monitor app-insights workbook create -g "$RG" -n "$(uuidgen | tr A-Z a-z)" -l "$LOCATION" --kind shared --category sentinel \
    --display-name "$(jq -r .displayName "$DL/$w.meta.json")" --version 1.0 --source-id "$WS_ID" \
    --serialized-data @"$(fill $w.json)" -o none
done
az rest --method put --url "$SI/dataConnectorDefinitions/AbstractSecurityConnector?api-version=2022-09-01-preview" \
  --body @"$DL/data-connector.json" -o none
az rest --method put --url "$SI/automationRules/d3e4f5a6-7182-5c9d-0e1f-2a3b4c5d6e7f?api-version=2023-02-01-preview" \
  --body @"$(fill automation-tag.json)" -o none''',
        "powershell": PREAMBLE_PS + "\n" + _PS_WS + r'''
$Si = "$WsId/providers/Microsoft.SecurityInsights"
New-AzOperationalInsightsSavedSearch -ResourceGroupName $Rg -WorkspaceName $Ws -SavedSearchId ASim_AbstractEvent -DisplayName ASim_AbstractEvent `
  -Category ASIM -FunctionAlias ASim_AbstractEvent -Query (Get-Content -Raw "$Dl/ASim_AbstractEvent.kql")
foreach ($q in 'Abstract_RareProduct','Abstract_HighRiskIdentities','Abstract_DailyValueSummary','Abstract_SourcesOnlyInAbstractTable') {
  $m = (Get-Content -Raw "$Dl/$q.savedsearch.json" | ConvertFrom-Json).properties; $tags = @{}; foreach ($t in $m.tags) { $tags[$t.name] = $t.value }
  New-AzOperationalInsightsSavedSearch -ResourceGroupName $Rg -WorkspaceName $Ws -SavedSearchId $q -DisplayName $m.displayName `
    -Category 'Hunting Queries' -Query (Get-Content -Raw "$Dl/$q.kql") -Tag $tags
}
# New-AzSentinelAlertRule has no parameters for every property these rules set (entity mappings, alert details), so PUT the bodies.
$rules = @{ 'high-or-critical'='c0543ccb-b53d-5e56-917f-9210def2c413'; 'repeated-auth-failures'='7918c399-841e-5466-ade1-8dc5ac08a6c5'
            'finding'='39247486-937c-5d06-bb48-49211a154781'; 'data-stopped'='a8979ebf-506b-5961-8d6a-14d6c6d04cbb'
            'new-source'='6126efee-c110-5e32-9653-e66192fc6c77'; 'ingestion-errors'='8c0dfe7d-54e5-5356-8616-1709a3724040' }
foreach ($k in $rules.Keys) {
  Invoke-AzRestMethod -Method PUT -Path "$Si/alertRules/$($rules[$k])?api-version=2023-02-01-preview" -Payload (Get-Content -Raw "$Dl/rule-$k.json")
}
# New-AzApplicationInsightsWorkbook has no -Kind; Sentinel lists kind shared workbooks, so PUT the workbook.
foreach ($w in 'workbook-abstract','workbook-discovery') {
  $m = Get-Content -Raw "$Dl/$w.meta.json" | ConvertFrom-Json
  $body = @{ location = $Location; kind = 'shared'; properties = @{ displayName = $m.displayName; category = 'sentinel'; version = '1.0'
             sourceId = $WsId; serializedData = (Get-Content -Raw (Fill "$w.json")) } } | ConvertTo-Json -Depth 5
  Invoke-AzRestMethod -Method PUT -Path "/subscriptions/$Sub/resourceGroups/$Rg/providers/Microsoft.Insights/workbooks/$([guid]::NewGuid())?api-version=2022-04-01" -Payload $body
}
# No cmdlet for data connector definitions.
Invoke-AzRestMethod -Method PUT -Path "$Si/dataConnectorDefinitions/AbstractSecurityConnector?api-version=2022-09-01-preview" -Payload (Get-Content -Raw "$Dl/data-connector.json")
Invoke-AzRestMethod -Method PUT -Path "$Si/automationRules/d3e4f5a6-7182-5c9d-0e1f-2a3b4c5d6e7f?api-version=2023-02-01-preview" -Payload (Get-Content -Raw (Fill 'automation-tag.json'))''',
        "done_when": {
            "portal": {"check": "Logs › Functions › ASim_AbstractEvent; Sentinel › Analytics lists six Abstract rules (Disabled); Hunting lists four "
                                "Abstract queries; Workbooks › My workbooks lists two; Data connectors lists Abstract Security (Security Data Pipeline); "
                                "Automation lists the tag rule.", "proves": "Every item is installed."},
            "az": {"check": 'az monitor log-analytics workspace saved-search show -g "$RG" --workspace-name "$WS" -n ASim_AbstractEvent --query functionAlias -o tsv; '
                            'az rest --method get --url "$SI/alertRules?api-version=2023-02-01-preview" --query "length(value[?starts_with(properties.displayName, \'Abstract\')])"; '
                            'az monitor log-analytics workspace saved-search list -g "$RG" --workspace-name "$WS" --query "length([?category==\'Hunting Queries\'])"; '
                            'az resource list -g "$RG" --resource-type Microsoft.Insights/workbooks --query "[?kind==\'shared\'] | length(@)"; '
                            'az rest --method get --url "$SI/automationRules/d3e4f5a6-7182-5c9d-0e1f-2a3b4c5d6e7f?api-version=2023-02-01-preview" --query properties.order; '
                            'az rest --method get --url "$SI/dataConnectorDefinitions/AbstractSecurityConnector?api-version=2022-09-01-preview" --query kind -o tsv',
                   "proves": "ASim_AbstractEvent; 6 rules; 4 hunting queries; 2 workbooks (more if the resource group holds others); order 1; Customizable."},
            "powershell": {"check": "Get-AzSentinelAlertRule -ResourceGroupName $Rg -WorkspaceName $Ws | Where-Object DisplayName -like 'Abstract*' | Measure-Object",
                           "proves": "Count 6."},
        },
        "notes": [
            "enabledAnalyticsRules and enableAutomationRules: the rule and automation files ship disabled. To turn one on, set .properties.enabled (rules) or .properties.triggeringLogic.isEnabled (automation) to true with jq before the PUT, or turn it on under Analytics / Automation.",
            "The automation rules match incidents by the analytics rules' resource IDs. Rules created by hand in the portal get new IDs, so the "
            "tag rule's condition must name those rules instead.",
            "Workbook resource names are new GUIDs here; the template derives them with guid(). A later template run therefore adds a second copy "
            "rather than updating these.",
            "The parser, rule and hunting texts in the downloads are for store-once off and no vendor lanes. With other choices, take them from "
            "the what-if (the template substitutes the lane list and the store-once flag into them).",
            "The discovery template's own workbook, Sentinel inventory (<workspace>), is a third workbook (workbook-discovery-inventory.json; "
            "discoveryDeployWorkbook), covered by component 12.",
        ],
    },
    # 11 ---------------------------------------------------------------------------------------------------------------
    {
        "id": "playbooks",
        "title": "Playbooks, their API connections and roles, and the automation rules that run them",
        "creates": [
            "Three Logic Apps (Microsoft.Logic/workflows, api-version 2017-07-01, state Enabled, system-assigned identity): Abstract-Enrich-Incident, "
            "Abstract-Verdict, Abstract-Tune-At-Source. Trigger: Microsoft Sentinel incident (ApiConnectionWebhook /incident-creation). Parameters "
            "abstractBaseUrl, abstractVendorAccountId, keyVaultSecretUri, and lookbackHours (Enrich only, default 24).",
            "One API connection per playbook: Microsoft.Web/connections azuresentinel-<playbook> (api-version 2016-06-01, kind V1, managed API "
            "azuresentinel, parameterValueType Alternative), used with managed-identity authentication.",
            "Roles for each playbook identity (playbook-grants.bicep): Microsoft Sentinel Responder (3e150937-b8fe-4cfb-8069-0eaf05ecd056) on the "
            "workspace; Key Vault Secrets User (4633458b-17de-408a-b874-0445c86b69e6) on the secret only, not the vault.",
            "Automation rules (deployPlaybookAutomationRules): e4f5a6b7-… order 2, incident created by the three Abstract incident rules, Run "
            "playbook Abstract-Verdict; f5a6b7c8-… order 3, incident updated with status changed to Closed, Run playbook Abstract-Tune-At-Source. "
            "Disabled unless enableAutomationRules.",
            "Prerequisite the template does not grant: Microsoft Sentinel Automation Contributor (f4c81013-99ee-4d62-a7ee-b3f1f648599a) on the "
            "playbooks' resource group for the Azure Security Insights app (98785600-1bb7-4fb9-b9fa-19afe2c8a360), about 10 minutes before.",
        ],
        "settings": ["deployPlaybooks", "deployPlaybookAutomationRules", "enableAutomationRules", "abstractBaseUrl", "abstractVendorAccountId",
                     "keyVaultSecretUri", "lookbackHours", "grantPlaybookRoles", "grantPlaybookResponder", "grantPlaybookSecretsUser"],
        "portal": [
            "Microsoft Sentinel › Settings › Settings › Playbook permissions › Configure permissions: tick the resource group › Apply "
            "(grants Microsoft Sentinel Automation Contributor to Azure Security Insights).",
            "No portal form loads a Logic App's full definition with its connection: create each playbook with the Azure CLI or PowerShell step, "
            "or Deploy a custom template › Build your own template in the editor with the connection and workflow bodies.",
            "Each Logic App › Settings › Identity › System assigned › On › Save (the CLI and PowerShell bodies already set it).",
            "Workspace › Access control (IAM) › Add role assignment: Microsoft Sentinel Responder › Managed identity › Logic App › the three playbooks › Review + assign.",
            "Key vault › Objects › Secrets › abstract-api-key › Access control (IAM) › Add role assignment: Key Vault Secrets User › Managed "
            "identity › Logic App › the three playbooks › Review + assign.",
            "Microsoft Sentinel › Configuration › Automation › Create › Automation rule: When incident is created, Analytic rule name contains the "
            "Finding, High or Critical and Repeated auth failures rules, action Run playbook › Abstract-Verdict, order 2. A second rule: When "
            "incident is updated, Status changed to Closed, action Run playbook › Abstract-Tune-At-Source, order 3.",
        ],
        "az": PREAMBLE_AZ + "\n" + _AZ_WS + r'''
# Once, about 10 minutes before the automation rules:
ASI_OID=$(az ad sp show --id 98785600-1bb7-4fb9-b9fa-19afe2c8a360 --query id -o tsv)
az role assignment create --assignee-object-id "$ASI_OID" --assignee-principal-type ServicePrincipal \
  --role f4c81013-99ee-4d62-a7ee-b3f1f648599a --scope "/subscriptions/$SUB/resourceGroups/$RG" -o none
ABSTRACT_VENDOR_ACCOUNT_ID=<vendor-account-id>; KV_SECRET_URI=<secret-uri-with-api-version>   # from component 9; may be empty
RGP="$ARM/subscriptions/$SUB/resourceGroups/$RG/providers"
for p in Abstract-Enrich-Incident Abstract-Verdict Abstract-Tune-At-Source; do
  az rest --method put --url "$RGP/Microsoft.Web/connections/azuresentinel-$p?api-version=2016-06-01" --body @"$(fill playbook-$p.connection.json)" -o none
  az rest --method put --url "$RGP/Microsoft.Logic/workflows/$p?api-version=2017-07-01" --body @"$(fill playbook-$p.workflow.json)" -o none
  PID_=$(az rest --method get --url "$RGP/Microsoft.Logic/workflows/$p?api-version=2017-07-01" --query identity.principalId -o tsv)
  az role assignment create --assignee-object-id "$PID_" --assignee-principal-type ServicePrincipal \
    --role 3e150937-b8fe-4cfb-8069-0eaf05ecd056 --scope "$WS_ID" -o none
  [ -n "${KV_ID:-}" ] && az role assignment create --assignee-object-id "$PID_" --assignee-principal-type ServicePrincipal \
    --role 4633458b-17de-408a-b874-0445c86b69e6 --scope "$KV_ID/secrets/abstract-api-key" -o none
done
SI="$ARM$WS_ID/providers/Microsoft.SecurityInsights"
az rest --method put --url "$SI/automationRules/e4f5a6b7-8293-5daf-1f2a-3b4c5d6e7f80?api-version=2023-02-01-preview" --body @"$(fill automation-run-verdict.json)" -o none
az rest --method put --url "$SI/automationRules/f5a6b7c8-93a4-5eb0-2a3b-4c5d6e7f8091?api-version=2023-02-01-preview" --body @"$(fill automation-tune-at-source.json)" -o none''',
        "powershell": PREAMBLE_PS + "\n" + _PS_WS + r'''
$Asi = Get-AzADServicePrincipal -ApplicationId 98785600-1bb7-4fb9-b9fa-19afe2c8a360
New-AzRoleAssignment -ObjectId $Asi.Id -ObjectType ServicePrincipal -RoleDefinitionName 'Microsoft Sentinel Automation Contributor' -Scope "/subscriptions/$Sub/resourceGroups/$Rg"
$AbstractVendorAccountId = '<vendor-account-id>'; $KvSecretUri = '<secret-uri-with-api-version>'
$Rgp = "/subscriptions/$Sub/resourceGroups/$Rg/providers"
foreach ($p in 'Abstract-Enrich-Incident','Abstract-Verdict','Abstract-Tune-At-Source') {
  # No cmdlet creates the API connection; New-AzLogicApp has no managed-identity parameter. PUT both.
  Invoke-AzRestMethod -Method PUT -Path "$Rgp/Microsoft.Web/connections/azuresentinel-$p`?api-version=2016-06-01" -Payload (Get-Content -Raw (Fill "playbook-$p.connection.json"))
  Invoke-AzRestMethod -Method PUT -Path "$Rgp/Microsoft.Logic/workflows/$p`?api-version=2017-07-01" -Payload (Get-Content -Raw (Fill "playbook-$p.workflow.json"))
  $PrincipalId = ((Invoke-AzRestMethod -Path "$Rgp/Microsoft.Logic/workflows/$p`?api-version=2017-07-01").Content | ConvertFrom-Json).identity.principalId
  New-AzRoleAssignment -ObjectId $PrincipalId -ObjectType ServicePrincipal -RoleDefinitionName 'Microsoft Sentinel Responder' -Scope $WsId
  if ($Kv) { New-AzRoleAssignment -ObjectId $PrincipalId -ObjectType ServicePrincipal -RoleDefinitionName 'Key Vault Secrets User' `
               -Scope "$((Get-AzKeyVault -VaultName $Kv).ResourceId)/secrets/abstract-api-key" }
}
$Si = "$WsId/providers/Microsoft.SecurityInsights"
New-AzSentinelAutomationRule -ResourceGroupName $Rg -WorkspaceName $Ws -Id e4f5a6b7-8293-5daf-1f2a-3b4c5d6e7f80 -JsonFilePath (Fill 'automation-run-verdict.json')
New-AzSentinelAutomationRule -ResourceGroupName $Rg -WorkspaceName $Ws -Id f5a6b7c8-93a4-5eb0-2a3b-4c5d6e7f8091 -JsonFilePath (Fill 'automation-tune-at-source.json')
# If -JsonFilePath refuses the body, PUT it: Invoke-AzRestMethod -Method PUT -Path "$Si/automationRules/<id>?api-version=2023-02-01-preview" -Payload (...)''',
        "done_when": {
            "portal": {"check": "Microsoft Sentinel › Automation › Active playbooks lists the three; each Logic App › Identity shows System assigned On; "
                                "the workspace's Access control (IAM) shows them as Microsoft Sentinel Responder.", "proves": "Playbooks can run and update incidents."},
            "az": {"check": 'az logic workflow list -g "$RG" --query "[?starts_with(name,\'Abstract-\')].{n:name,s:state,id:identity.type}"; '
                            'az role assignment list --scope "$WS_ID" --role 3e150937-b8fe-4cfb-8069-0eaf05ecd056 --query "length([])"; '
                            'az rest --method get --url "$SI/automationRules?api-version=2023-02-01-preview" --query "value[].properties.order"',
                   "proves": "three playbooks Enabled with SystemAssigned; 3; orders include 2 and 3."},
            "powershell": {"check": "Get-AzLogicApp -ResourceGroupName $Rg | Where-Object Name -like 'Abstract-*' | Select-Object Name, State",
                           "proves": "Three rows, State Enabled."},
        },
        "notes": [
            "lookbackHours is 24 in playbook-Abstract-Enrich-Incident.workflow.json (parameters.lookbackHours.value); enableAutomationRules: set .properties.triggeringLogic.isEnabled to true in the two automation files before the PUT. In the lab run the RunPlaybook automation rules were accepted right after the Azure Security Insights grant; keep the 10-minute wait anyway.",
            "Without Microsoft Sentinel Automation Contributor for Azure Security Insights the automation rules fail with 'Missing required "
            "permissions for Microsoft Sentinel on the playbook resource'. Allow about 10 minutes after granting it.",
            "With no key (keyVaultSecretUri empty) the playbooks still run and add an incident comment saying the key is not configured; they still need Microsoft Sentinel Responder.",
            "Azure refuses a second assignment of a role an identity already holds on a scope (RoleAssignmentExists): skip a grant that exists.",
            "The connection body uses the public-cloud Key Vault audience https://vault.azure.net (the template derives it from environment()).",
            "Learn still marks managed-identity authentication for the Microsoft Sentinel connector as preview.",
        ],
    },
    # 12 ---------------------------------------------------------------------------------------------------------------
    {
        "id": "discovery",
        "title": "Discovery (Sentinel inventory)",
        "creates": [
            "A user-assigned identity abstract-sentinel-discovery-<id>; a storage account (StorageV2, Standard_LRS, Hot, public blob access off, "
            "shared-key access off, OAuth by default, TLS 1.2, HTTPS only) with container sentinel-discovery; Storage Blob Data Contributor on "
            "that container for the identity; Storage Blob Data Reader on it for the deployer (discoveryGrantDeployerBlobRead).",
            "Reader, Microsoft Sentinel Reader and Log Analytics Reader for the identity on the workspace's resource group; Reader on the "
            "subscription (discoveryAssignSubscriptionReader).",
            "Two deployment scripts: an Azure PowerShell script (Az 14.0, timeout 2 h) that runs Get-SentinelInventory.ps1 read-only with "
            "-SkipEntra and uploads inventory.zip, the CSVs and summary.json; an Azure CLI script (2.75.0) that builds report.html with "
            "build_html_report.py and, with discoverySendToAbstract, PUTs inventory.zip and report.html to the SAS URL.",
            "The workbook Sentinel inventory (<workspace>) (discoveryDeployWorkbook).",
        ],
        "settings": ["deployDiscovery", "discoveryDays", "discoveryDeviceDays", "discoveryProfileTopTables", "discoverySkipRuleQueryText",
                     "discoverySkipContentQueryText", "discoveryDeployWorkbook", "discoverySendToAbstract", "discoveryAbstractSasUrl",
                     "discoveryStorageAccountName", "discoveryAssignSubscriptionReader", "discoveryGrantDeployerBlobRead", "discoveryRbacWaitMinutes"],
        "portal": [
            "By hand there is no need for the identity, storage or deployment scripts: run the inventory as yourself.",
            "Azure portal › Cloud Shell (PowerShell): upload Get-SentinelInventory.ps1 › run it as in the PowerShell form. It reads only (GET, "
            "Resource Graph and Log Analytics queries) and writes a zip to the current folder.",
            "To keep the in-Azure layout instead, create the identity, storage account, container and roles as in the Azure CLI form; deployment "
            "scripts have no portal form outside a template.",
        ],
        "az": PREAMBLE_AZ + "\n" + _AZ_WS + r'''
# The run itself needs PowerShell 7 and the Azure CLI (the kit reads through `az rest`), signed in as you:
#   pwsh ./Get-SentinelInventory.ps1 -SubscriptionId "$SUB" -ResourceGroup "$RG" -WorkspaceName "$WS" \
#        -Days 30 -DeviceDays 1 -ProfileTopTables 15 [-SkipRuleQueryText] [-SkipContentQueryText] [-SkipEntra]
#   python3 build_html_report.py sentinel-inventory-*.zip --out report.html   (the report builder from the discovery kit)
# The in-Azure layout the template builds, if you want the output in a storage account:
SA=<storage-account-name>      # 3 to 24 lowercase letters and digits
az identity create -g "$RG" -n abstract-sentinel-discovery -l "$LOCATION" -o none
MI_OID=$(az identity show -g "$RG" -n abstract-sentinel-discovery --query principalId -o tsv)
az storage account create -g "$RG" -n "$SA" -l "$LOCATION" --kind StorageV2 --sku Standard_LRS --access-tier Hot \
  --allow-blob-public-access false --allow-shared-key-access false --min-tls-version TLS1_2 --https-only true -o none
az storage container-rm create -g "$RG" --storage-account "$SA" -n sentinel-discovery --public-access off -o none
C_ID=$(az storage container-rm show -g "$RG" --storage-account "$SA" -n sentinel-discovery --query id -o tsv)
az role assignment create --assignee-object-id "$MI_OID" --assignee-principal-type ServicePrincipal --role ba92f5b4-2d11-453d-a403-e96b0029c9fe --scope "$C_ID" -o none
for role in acdd72a7-3385-48ef-bd42-f606fba81ae7 8d289c81-5878-46d4-8554-54e1e3d8b5cb 73c42c96-874c-492b-b04d-ab87d138a893; do
  az role assignment create --assignee-object-id "$MI_OID" --assignee-principal-type ServicePrincipal --role "$role" \
    --scope "/subscriptions/$SUB/resourceGroups/$RG" -o none
done
# Subscription Reader (discoveryAssignSubscriptionReader): --role acdd72a7-3385-48ef-bd42-f606fba81ae7 --scope "/subscriptions/$SUB"
az monitor app-insights workbook create -g "$RG" -n "$(uuidgen | tr A-Z a-z)" -l "$LOCATION" --kind shared --category sentinel \
  --display-name "Sentinel inventory ($WS)" --version Notebook/1.0 --source-id "$WS_ID" --serialized-data @"$DL/workbook-discovery-inventory.json" -o none''',
        "powershell": PREAMBLE_PS + r'''
# PowerShell 7 and the Azure CLI, signed in as you (the kit calls `az rest`; it uses no Az module):
./Get-SentinelInventory.ps1 -SubscriptionId $Sub -ResourceGroup $Rg -WorkspaceName $Ws -Days 30 -DeviceDays 1 -ProfileTopTables 15
# In-Azure layout:
New-AzUserAssignedIdentity -ResourceGroupName $Rg -Name abstract-sentinel-discovery -Location $Location
New-AzStorageAccount -ResourceGroupName $Rg -Name '<storage-account-name>' -Location $Location -SkuName Standard_LRS -Kind StorageV2 `
  -AllowBlobPublicAccess $false -AllowSharedKeyAccess $false -MinimumTlsVersion TLS1_2 -EnableHttpsTrafficOnly $true
$ctx = New-AzStorageContext -StorageAccountName '<storage-account-name>' -UseConnectedAccount
New-AzStorageContainer -Name sentinel-discovery -Context $ctx -Permission Off''',
        "done_when": {
            "portal": {"check": "The run ends with a zip and summary.json; summary.json lists areas read and read errors.",
                       "proves": "The inventory finished; read_errors.csv names any area that was not read."},
            "az": {"check": 'az role assignment list --assignee "$MI_OID" --all --query "[].roleDefinitionName" -o tsv; '
                            'az storage account show -g "$RG" -n "$SA" --query "{pub:allowBlobPublicAccess,key:allowSharedKeyAccess}"',
                   "proves": "Storage Blob Data Contributor, Reader, Microsoft Sentinel Reader, Log Analytics Reader; pub false, key false."},
            "powershell": {"check": "Get-ChildItem ./sentinel-inventory-*/summary.json", "proves": "The file exists."},
        },
        "notes": [
            "The template's deployment scripts cannot be run by hand outside a template; running the kit as yourself gives the same output with "
            "your own rights (Reader, Microsoft Sentinel Reader and Log Analytics Reader are enough).",
            "-SkipEntra skips the two Entra reads (licence counts, app-registration setting) that need Global Reader.",
            "With shared keys off, even an Owner needs Storage Blob Data Reader on the container to open the report.",
            "A workspace created the same day has nothing to inventory until its first complete day.",
        ],
    },
]


def setting_coverage() -> tuple[set[str], set[str]]:
    """(covered, missing) azuredeploy.json parameters across COMPONENTS and GLOBAL_SETTINGS."""
    params = set(_load(SOLUTION / "azuredeploy.json")["parameters"])
    covered = set(GLOBAL_SETTINGS) | {s for c in COMPONENTS for s in c["settings"]}
    return covered & params, params - covered
