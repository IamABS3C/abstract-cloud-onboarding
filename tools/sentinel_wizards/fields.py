"""Label and help text of every parameter the Sentinel routes show, shared by the portal forms and the playbook builder.

Every statement here is taken from the template code: the Bicep @description of the parameter, the main.bicep logic, the
deployment scripts, or the template.yml. Types, defaults, allowed values, min and max are never written here: model.py
reads them from the compiled template. Two presentation keys sit beside the text:

  labels   display labels for allowed values (the values themselves come from the template)
  offer    a subset of the template's allowed values that the forms and the builder offer (only where the others fail)

HELP holds one entry per parameter name; HELP_BY_TEMPLATE overrides an entry, key by key, where one name means something
else in another template. The tooltip is rendered as help, "Find it: ...", "Example: ...", then "Default: ..." (model.py).
"""
from __future__ import annotations

DATAPLANE = "azure-destination-sentinel"
APP_BY_SCRIPT = "azure-destination-sentinel-app-by-script"
CONTENT_PACK = "azure-destination-sentinel-content-pack"
DISCOVERY = "azure-destination-sentinel-discovery"
SOLUTION = "azure-destination-sentinel-solution"
PUSH = "sentinel-ccf-push"           # tools/sentinel-ccf/push/mainTemplate.json, a Content hub package with no template.yml

H = dict  # an entry: label, help, find_it, example, advanced (+ labels, offer)

HELP: dict[str, dict] = {
    # ------------------------------------------------------------------------------------------------ placement
    "location": H(
        label="Region",
        help="The Azure region of a new workspace and of the Data Collection Endpoint and Rule. Change it only when the "
             "resource group's region is not where the data should live. Every Abstract resource must sit in the "
             "workspace's region, and moving it later means a new workspace.",
        find_it="Azure portal > Resource groups > your group > Overview > Location",
        example="eastus", advanced=True),
    "tags": H(
        label="Tags",
        help="Tags put on every resource the deployment creates that supports tags. Set them when your policy requires "
             "tags such as owner or cost centre, because Azure Policy can refuse an untagged deployment. An existing "
             "workspace keeps its own tags.",
        find_it="Azure portal > Policy > Assignments, for the tags your subscription requires",
        example='{"owner": "secops"}', advanced=True),
    "tagsByResource": H(
        label="Tags per resource type",
        help="Tags for one kind of resource only, keyed by the full Azure resource type, added to the tags every created "
             "resource gets. Use it when the workspace, the endpoint and the rule need different tags.",
        find_it="Azure portal > each created resource > Tags",
        example='{"Microsoft.Insights/dataCollectionRules": {"owner": "secops"}}', advanced=True),

    # ------------------------------------------------------------------------------------------------ workspace
    "createWorkspace": H(
        label="Create a new workspace",
        help="On creates a Log Analytics workspace and switches Microsoft Sentinel on. Off uses a workspace that already "
             "runs Microsoft Sentinel in this resource group, and nothing about that workspace (pricing tier, "
             "retention, daily cap, network) is changed. A new workspace is a new billable resource, and pointing "
             "Abstract at a second workspace splits your data.",
        find_it="Azure portal > Microsoft Sentinel, which lists every workspace that runs it with its resource group",
        example=None, advanced=False),
    "workspaceName": H(
        label="Workspace name",
        help="The Log Analytics workspace Abstract writes to. For a new workspace, leave it empty to generate "
             "abstract-sentinel-<suffix>, or give 4 to 63 letters, digits and hyphens; the name cannot be changed "
             "later. For an existing workspace, its exact name: it must be in this resource group, or the deployment "
             "fails.",
        find_it="Azure portal > Log Analytics workspaces > Name",
        example="sentinel-prod", advanced=False),
    "workspaceRetentionDays": H(
        label="Retention of a new workspace",
        help="How many days a new workspace keeps data searchable, 7 to 730. Used only when the deployment creates the "
             "workspace; an existing workspace is never changed. The Abstract table's own retention is a separate "
             "setting.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Usage and estimated costs > Data retention",
        example="180", advanced=True),
    "workspaceSku": H(
        label="Pricing tier of a new workspace",
        help="The pricing tier the deployment gives a new workspace. PerGB2018 is the standard pay-as-you-go tier, and "
             "the only one offered here, as in the earlier form: the template sets no capacity reservation level. "
             "An existing workspace keeps its tier.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Usage and estimated costs",
        example="PerGB2018", advanced=True,
        labels={"PerGB2018": "Pay-as-you-go (PerGB2018)"}, offer=["PerGB2018"]),
    "enableSentinel": H(
        label="Switch Microsoft Sentinel on",
        help="Switches Microsoft Sentinel on for a new workspace. Used only when the deployment creates the workspace; an "
             "existing workspace is assumed to run Microsoft Sentinel already. Turned off, the ASIM tables and every "
             "Microsoft Sentinel feature are missing from the new workspace.",
        find_it="Azure portal > Microsoft Sentinel > the workspace",
        example=None, advanced=True),
    "existingWorkspaceLocation": H(
        label="Region of the existing workspace",
        help="The region of the existing workspace, when it differs from the deployment's region. The Data Collection "
             "Endpoint and Rule must be in the workspace's region, and a mismatch fails the deployment. Leave it empty "
             "for a new workspace, or when the workspace is in the deployment's region.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Overview > Location",
        example="eastus2", advanced=False),

    # ------------------------------------------------------------------------------------------------ data collection
    "dataCollectionEndpointName": H(
        label="Data Collection Endpoint name",
        help="The name of the endpoint Abstract sends to; its URL is a deployment output you enter in Abstract. Change it "
             "when a resource of that name already exists in the resource group for something else, because a "
             "same-named endpoint is updated in place.",
        find_it="Azure portal > Monitor > Settings > Data Collection Endpoints",
        example="abstract-dce-prod", advanced=True),
    "dataCollectionRuleName": H(
        label="Data Collection Rule name",
        help="The name of the rule that routes Abstract's stream into the tables. Keep it across redeploys: the rule then "
             "keeps its immutable ID and Abstract keeps sending. A new name creates a second rule with a new ID, which "
             "the Abstract destination must then be changed to, and a same-named rule made for something else is "
             "replaced.",
        find_it="Azure portal > Monitor > Settings > Data Collection Rules",
        example="abstract-dcr-prod", advanced=True),
    "customTableName": H(
        label="Abstract table name",
        help="The custom table that receives every Abstract event. It must end in _CL. The log stream name you enter in "
             "Abstract is Custom-<this name>, so changing it means changing the destination in Abstract too.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Tables",
        example="AbstractEventLogs_CL", advanced=True),
    "tableColumns": H(
        label="Table columns (JSON)",
        help="Leave it empty to use the generated Abstract Common Schema: one column per top-level key of the event "
             "Abstract sends, with a rule transformation that sets TimeGenerated. Supply columns only for a custom "
             "payload shape; the rule then uses these columns and the transformation below, and the ASIM routes need "
             "the generated schema.",
        find_it=None,
        example='[{"name": "TimeGenerated", "type": "datetime"}, {"name": "Message", "type": "string"}]', advanced=True),
    "transformKql": H(
        label="Transformation for custom columns",
        help="The rule's KQL transformation, used only when table columns are supplied. The generated schema carries its "
             "own transformation, so leave it at source unless you supplied columns.",
        find_it="Azure portal > Monitor > Data Collection Rules > the rule > Data sources",
        example="source | extend TimeGenerated = now()", advanced=True),
    "enableDcrErrorLogs": H(
        label="Record ingestion errors in DCRLogErrors",
        help="Sends the rule's ingestion errors (refused requests, malformed rows, transformation and limit errors) to "
             "the DCRLogErrors table. Leave it on: the ingestion API answers before it validates, so without it data "
             "Azure drops is invisible to you and to Abstract. Turn it off only if another diagnostic setting already "
             "collects these errors.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Logs > DCRLogErrors",
        example=None, advanced=True),
    "customTablePlan": H(
        label="Plan of the Abstract table",
        help="The table plan of the Abstract table. Keep leaves an existing table's plan alone and creates a new table as "
             "Analytics, so a redeploy never changes it by accident. Analytics runs analytics rules and the Abstract "
             "content; Basic has limited queries; Auxiliary is the data lake tier, with no analytics rules or alerts. "
             "A plan set here applies to the whole table.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Tables > the Abstract table > Plan",
        example="Analytics", advanced=True,
        labels={"Keep": "Keep (a new table starts on Analytics)", "Analytics": "Analytics", "Basic": "Basic",
                "Auxiliary": "Auxiliary (data lake)"}),
    "customTableRetentionDays": H(
        label="Total retention of the Abstract table",
        help="Total retention of the Abstract table in days. 0 sends no retention: an existing table keeps its own and a "
             "new one takes the workspace's. Shortening it deletes data older than the new value.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Tables > the Abstract table > Total retention",
        example="365", advanced=True),

    # ------------------------------------------------------------------------------------------------ ASIM and lake
    "enableAsim": H(
        label="Also write Microsoft's ASIM tables",
        help="Also writes each event into the Microsoft ASim table for its schema (ASimAuthenticationEventLogs, "
             "ASimNetworkSessionLogs and the others), mapped from the Abstract Common Schema, so Microsoft's ASIM "
             "analytics rules, hunting queries and workbooks see Abstract data. Expect new alerts, and duplicates "
             "where a Microsoft connector already collects the same vendor. Needs Microsoft Sentinel on the workspace.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Tables, the ASim tables",
        example=None, advanced=False),
    "asimSchemas": H(
        label="ASIM schemas",
        help="The ASIM schemas to write when ASIM is on, one ASim table each: AuditEvent, Authentication, Dns, FileEvent, "
             "NetworkSession, ProcessEvent, RegistryEvent and WebSession. Narrow the list to bring ASIM in one schema "
             "at a time. Each schema is one dataflow of the 20 a rule allows.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Tables, the ASim tables",
        example='["Authentication", "NetworkSession"]', advanced=False),
    "excludeAsimFromAbstractTable": H(
        label="Store each event once",
        help="An event that a vendor table or an ASim table stores is not also written to the Abstract table, so it is "
             "stored and billed once. It works with vendor tables alone, with ASIM alone, or with both; events nothing "
             "else takes still land in the Abstract table. For vendor tables it also needs Store each vendor event once "
             "(on by default). Queries of your own that read only the Abstract table stop seeing those events.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Logs, query the Abstract table",
        example=None, advanced=False),
    "fallbackTable": H(
        label="Fallback table",
        help="Which events also go to the fallback table, the Abstract table. When needed: the events no vendor table, "
             "family table, ASim table or lake takes, so each event is stored once. Always: every event, as well as its own "
             "table. Off: none; an event no other table takes is dropped. Empty keeps what Store each event once says, so a "
             "redeploy without it changes nothing.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Logs, query the Abstract table",
        example="whenNeeded", advanced=False),
    "fallbackExcludeKql": H(
        label="Events another dataflow stores (fallback table)",
        help="A KQL condition selecting the events the extra dataflows store, used only to keep them out of the fallback "
             "table when it is set to When needed. The one-deploy solution sets it; leave it empty when deploying this "
             "template on its own.",
        find_it=None,
        example="tostring(vendor) =~ 'okta'", advanced=True),
    "asimExcludeKql": H(
        label="Events another dataflow stores",
        help="A KQL condition selecting events that one of the extra dataflows stores. Those events skip the ASIM routes "
             "and the lake, so each is stored once. It must match exactly what that dataflow takes, or events are lost "
             "or stored twice. The one-deploy solution sets it; leave it empty when deploying this template on its own.",
        find_it=None,
        example="tostring(event.category) has 'iam'", advanced=True),
    "lakeTableName": H(
        label="Lake table name",
        help="A second custom table on the Auxiliary (data lake) plan, for events nothing in Microsoft Sentinel needs to "
             "alert on. Set it together with the lake categories; empty turns the lake route off. Analytics rules, ASIM "
             "parsers and the Abstract content do not run on lake rows. It must end in _CL, and an existing table must "
             "already be on the Auxiliary plan.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Tables",
        example="AbstractLake_CL", advanced=True),
    "lakeCategories": H(
        label="Event categories for the lake",
        help="The Abstract event categories sent to the lake table instead of the Abstract table. An event matches when "
             "its event.category contains one of them, so network also takes network_traffic. Events an ASIM route "
             "takes never go to the lake. Empty turns the lake route off.",
        find_it="Abstract > your pipeline, the event.category field of the events you route",
        example='["network", "dns"]', advanced=True),
    "lakeRetentionDays": H(
        label="Total retention of the lake table",
        help="Total retention of the lake table in days, 30 to 4383. Used only when the lake route is on.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Tables > the lake table > Manage table",
        example="730", advanced=True),
    "additionalTables": H(
        label="Extra tables",
        help="Extra tables to create before the rule, for the extra dataflows, each {name, columns}. The one-deploy "
             "solution sets it for the vendor tables; leave it empty when deploying this template on its own.",
        find_it=None, example='[{"name": "OktaV2_CL", "columns": []}]', advanced=True),
    "additionalDataFlows": H(
        label="Extra dataflows",
        help="Extra dataflows on the Abstract stream, each {transformKql, outputStream}. Azure allows 20 dataflows per "
             "rule, counting the catch-all, the ASIM routes and the lake route. The one-deploy solution sets it; leave "
             "it empty when deploying this template on its own.",
        find_it=None, example='[{"transformKql": "source", "outputStream": "Custom-OktaV2_CL"}]', advanced=True),
    "waitForStreams": H(
        label="Tables to wait for",
        help="Microsoft-* output streams written by other rules of the same deployment, so a new workspace's tables are "
             "waited for once, before any rule. The one-deploy solution sets it for its family rules; leave it empty when "
             "deploying this template on its own.",
        find_it=None, example='["Microsoft-SecurityEvent"]', advanced=True),

    # ------------------------------------------------------------------------------------------------ access
    "principalId": H(
        label="Abstract app's service principal Object ID",
        help="The Object ID of the service principal Abstract signs in as. It gets Monitoring Metrics Publisher on the "
             "Data Collection Rule only, which is all the Logs Ingestion API needs. Not the Application (client) ID, "
             "which fails with PrincipalNotFound or grants nothing. Empty skips the grant, and Abstract gets HTTP 403 "
             "until someone grants the role.",
        find_it="Microsoft Entra ID > Enterprise applications > the Abstract app > Overview > Object ID",
        example="00000000-0000-0000-0000-000000000000", advanced=False),
    "principalType": H(
        label="Principal type",
        help="The kind of principal the role is granted to. ServicePrincipal avoids a PrincipalNotFound error on an app "
             "created minutes earlier. Change it only to grant the role to a user or a group.",
        find_it=None, example="ServicePrincipal", advanced=True),
    "grantMonitoringContributor": H(
        label="Also grant Monitoring Contributor on the rule",
        help="Off by default: sending data needs only Monitoring Metrics Publisher, which is always granted. Monitoring "
             "Contributor would let a leaked Abstract credential rewrite or delete the rule and its error-log setting. "
             "Turn it on only if your Abstract setup asks for it.",
        find_it="Azure portal > Monitor > Data Collection Rules > the rule > Access control (IAM)",
        example=None, advanced=True),

    # ------------------------------------------------------------------------------------------------ app by script
    "managedIdentityResourceId": H(
        label="Provisioning identity",
        help="The full resource ID of the user-assigned managed identity the deployment script runs as to create the "
             "Abstract app. It can be in another resource group or subscription. Before the deployment a Global "
             "Administrator must grant it Microsoft Graph Application.ReadWrite.All with admin consent, once per tenant, "
             "or the script cannot create the app.",
        find_it="Azure portal > Managed Identities > the identity > Properties > Id",
        example="/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-identity/providers/"
                "Microsoft.ManagedIdentity/userAssignedIdentities/abstract-deployer",
        advanced=False),
    "appMode": H(
        label="Where the Abstract app comes from",
        help="Existing uses principalId, an app you registered or one Abstract gave you; nothing is created in Entra. "
             "CreateWithScript registers the app, its service principal and, with a Key Vault, its client secret, by a "
             "deployment script that runs as a user-assigned identity holding Microsoft Graph Application.ReadWrite.All "
             "with admin consent (tier-0: remove the permission after onboarding). The new service principal gets every "
             "Monitoring Metrics Publisher grant. Deployment scripts need a storage account and container instances in "
             "this resource group, which Azure Policy can block.",
        find_it="Microsoft Entra ID > App registrations",
        example="CreateWithScript", advanced=False,
        labels={"Existing": "Use an app I already have", "CreateWithScript": "Create it with a deployment script"}),
    "appManagedIdentityResourceId": H(
        label="Resource ID of the app-creation identity",
        help="The user-assigned managed identity the app-creation script runs as. It must already hold Microsoft Graph "
             "Application.ReadWrite.All with admin consent, or the script stops before it creates anything.",
        find_it="Azure portal > Managed Identities > the identity > Properties > Resource ID",
        example="/subscriptions/<subscription-id>/resourceGroups/<rg>/providers/Microsoft.ManagedIdentity/userAssignedIdentities/abstract-app-creator",
        advanced=False),
    "appKeyVaultMode": H(
        label="Where the app's client secret is kept",
        help="Create makes a Key Vault in this resource group and the script stores the client secret in it; Existing uses "
             "a vault in this resource group; None creates no secret, and you create one in Entra afterwards. Only the "
             "secret's URI is ever output, never its value.",
        find_it="Azure portal > Key vaults",
        example="Create", advanced=False,
        labels={"Create": "Create a new Key Vault", "Existing": "Use a Key Vault in this resource group",
                "None": "No Key Vault: create the secret in Entra afterwards"}),
    "appKeyVaultName": H(
        label="Key Vault for the app's client secret",
        help="Create: the new vault's name, empty for abskv-<suffix>. Existing: a vault in this resource group with Azure "
             "RBAC.",
        find_it="Azure portal > Key vaults",
        example="abstract-app-kv", advanced=True),
    "appSecretName": H(
        label="Client secret name in Key Vault",
        help="The name of the Key Vault secret that holds the app's client secret.",
        find_it="Key vaults > the vault > Objects > Secrets",
        example="abstract-sentinel-client-secret", advanced=True),
    "installContentHubSolutions": H(
        label="Install each vendor's Microsoft solution from Content hub",
        help="Installs, for every vendor in nativeVendors, the Microsoft solution Content hub lists for it, as Content hub "
             "> Install does, after the tables exist. It adds connector pages, rule templates, hunting queries, workbooks "
             "and parsers, and no Data Collection Rule, table or polling connector, so Microsoft's collection for the "
             "vendor stays off. Vendors with no recorded solution are skipped and listed in contentHubSkippedLanes.",
        find_it="Microsoft Sentinel > Content hub > Installed",
        example=None, advanced=False),
    "createAbstractDestination": H(
        label="Create the Abstract destinations",
        help="Creates, through the Abstract API, the Abstract Azure Sentinel Destination for the main rule and one per lane "
             "family rule, with the API key the playbooks use. No routes. A destination with the same name is updated in "
             "place; a name used twice in Abstract stops the deployment. Needs keyVaultMode Create or Existing, the "
             "vendor account ID and the app's client secret.",
        find_it="Abstract > Pipelines > Integrations > Configured",
        example=None, advanced=False),
    "abstractDestinationName": H(
        label="Destination name in Abstract",
        help="The main rule's destination name; each lane family rule's is this name plus -<family>. Empty gives "
             "sentinel-<workspace name>. A rerun finds the destination by this name.",
        find_it="Abstract > Pipelines > Integrations > Configured",
        example="sentinel-prod", advanced=False),
    "abstractDestinationActive": H(
        label="Create the destinations switched on",
        help="Off creates new destinations inactive, for a staged roll-out or an instance near its cap on active "
             "configurations. An existing destination keeps its state.",
        find_it="Abstract > the destination > Active",
        example=None, advanced=True),
    "abstractIntegrationId": H(
        label="Abstract integration version",
        help="default.azure_sentinel_destination.<version>, pinned so a rerun is repeatable, or latest. An update never "
             "changes an existing destination's version.",
        find_it="Abstract > Pipelines > Integrations > Available",
        example="latest", advanced=True),
    "abstractClientId": H(
        label="Application (client) ID of the Abstract app",
        help="For an app you registered yourself (appMode Existing): the client ID the destinations sign in with. Required "
             "with createAbstractDestination; not the Object ID. Ignored with CreateWithScript.",
        find_it="Microsoft Entra ID > App registrations > the app > Overview > Application (client) ID",
        example="00000000-0000-0000-0000-000000000000", advanced=False),
    "abstractClientSecret": H(
        label="Client secret of the Abstract app",
        help="For an app you registered yourself (appMode Existing): the client secret the destinations sign in with. A "
             "secure parameter, never in outputs or history. Ignored with CreateWithScript, which reads its own Key Vault "
             "secret.",
        find_it="Microsoft Entra ID > App registrations > the app > Certificates & secrets",
        example=None, advanced=False),
    "abstractClientSecretUri": H(
        label="Key Vault secret holding the client secret",
        help="Instead of abstractClientSecret: the secret's URI, without a version, for a vault in this resource group with "
             "Azure RBAC. The deployment grants its script identity Key Vault Secrets User on that secret only.",
        find_it="Key vaults > the vault > Secrets > the secret > Secret Identifier",
        example="https://abstract-kv.vault.azure.net/secrets/abstract-sentinel-client-secret", advanced=True),
    "appDisplayName": H(
        label="App registration name",
        help="The display name of the Entra app the script creates for Abstract. A redeploy reuses an app only when it is "
             "the only one with this name and carries the abstract:sentinel-destination tag; otherwise the script stops. "
             "Keep the default unless your naming standard needs another name.",
        find_it="Microsoft Entra ID > App registrations",
        example="Abstract-Sentinel-App", advanced=True),
    "secretValidityYears": H(
        label="Client secret validity",
        help="How many years the client secret the script creates stays valid, when a Key Vault holds it. A re-run of "
             "this template creates a new secret once the existing one expires within 30 days; enter the new value "
             "in Abstract.",
        find_it="Microsoft Entra ID > App registrations > the app > Certificates & secrets",
        example="1", advanced=True, labels={"1": "1 year", "2": "2 years"}),
    "secretReaderObjectId": H(
        label="Who may read the secret",
        help="The Object ID of a user or group that gets Key Vault Secrets User on the vault, so they can read the client "
             "secret and paste it into Abstract. Empty grants no one. Used only when a Key Vault holds the secret.",
        find_it="Microsoft Entra ID > Users or Groups > the user or group > Overview > Object ID",
        example="11111111-1111-1111-1111-111111111111", advanced=False),
    "azCliVersion": H(
        label="Azure CLI version of the script",
        help="The Azure CLI image the deployment script runs in. Check the version is available before changing it, or "
             "the script cannot start.",
        find_it=None, example="2.60.0", advanced=True),
    "secretName": H(
        label="Secret name",
        help="The name of the Key Vault secret that holds the client secret. Used only when a Key Vault holds it. A "
             "redeploy reads this name to decide whether a valid secret already exists.",
        find_it="Azure portal > Key vaults > the vault > Objects > Secrets",
        example="abstract-sentinel-client-secret", advanced=True),
    "forceSecretRotation": H(
        label="Create a new client secret now",
        help="Leave it off. The script creates a secret only when none exists or the existing one expires within 30 days, "
             "so a re-run is safe. On creates a new secret on this run: Abstract keeps using the old one until you "
             "enter the new value in Abstract.",
        find_it="Microsoft Entra ID > App registrations > the app > Certificates & secrets",
        example=None, advanced=True),
    "keyVaultMode": H(
        label="Where the client secret is kept",
        help="Create makes a new Key Vault and stores the client secret in it; Existing stores it in a vault you name; "
             "None creates no secret, and you create one in Entra after the deployment and copy its value once.",
        find_it="Azure portal > Key vaults",
        example="Create", advanced=False,
        labels={"Create": "Create a new Key Vault", "Existing": "Use an existing Key Vault",
                "None": "No Key Vault: create the secret in Entra afterwards"}),
    "keyVaultName": H(
        label="New Key Vault name",
        help="The name of the new Key Vault, 3 to 24 lowercase letters, digits and hyphens, unique across Azure. Leave it "
             "empty to generate abskv-<suffix>. Used only when the deployment creates the vault.",
        find_it="Azure portal > Key vaults",
        example="abskv-secops", advanced=False),
    "existingKeyVaultResourceId": H(
        label="Existing Key Vault",
        help="The full resource ID of the vault that will hold the client secret. Used only with an existing vault. The "
             "provisioning identity gets Key Vault Secrets Officer on it, to store the secret.",
        find_it="Azure portal > Key vaults > the vault > Properties > Resource ID",
        example="/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-secops/providers/"
                "Microsoft.KeyVault/vaults/kv-secops",
        advanced=False),

    # ------------------------------------------------------------------------------------------------ content
    "workspace": H(
        label="Microsoft Sentinel workspace",
        help="The workspace the content is installed into. It must already run Microsoft Sentinel and be in this resource "
             "group, because every item is created under it. Nothing it already has is changed; the content only adds "
             "its own items.",
        find_it="Azure portal > Microsoft Sentinel, the workspace name",
        example="sentinel-prod", advanced=False),
    "workspaceLocation": H(
        label="Region of the workspace",
        help="The region of the workspace, given to the content package, the connector definitions and the other "
             "items this template creates under the workspace. The form reads it from the workspace you pick, so it "
             "always matches.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Overview > Location",
        example="eastus", advanced=False),
    "logoUrl": H(
        label="Connector tile logo",
        help="The logo shown on the connector tile. The default is the Abstract Security mark embedded in the template, "
             "so nothing is loaded from the internet. Leave it.",
        find_it="Azure portal > Microsoft Sentinel > Data connectors", example=None, advanced=True),
    "deployDataConnectors": H(
        label="Data connector tile",
        help="Installs the data connector tile Abstract Security. Its status counts Abstract "
             "rows in the Abstract table and the ASim tables. It has no effect on data; turn it off only if you do not "
             "want the tile.",
        find_it="Azure portal > Microsoft Sentinel > Data connectors", example=None, advanced=True),
    "deployParsers": H(
        label="ASim_AbstractEvent parser",
        help="Installs the workspace function ASim_AbstractEvent, which reads every Abstract event wherever the routes "
             "stored it and gives it ASIM column names. The hunting queries and the Abstract Security for Microsoft "
             "Sentinel workbook read it, so turning it off breaks them.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Logs > Functions", example=None, advanced=True),
    "deployAnalyticsRules": H(
        label="Analytics rules",
        help="Installs the analytics rules Abstract Security - Finding, Abstract Security - High or Critical event and "
             "Abstract Security - Repeated auth failures followed by success, and the health rules Data stopped arriving, New source "
             "seen and Ingestion errors. Each is on or off as the next setting says.",
        find_it="Azure portal > Microsoft Sentinel > Analytics", example=None, advanced=True),
    "enabledAnalyticsRules": H(
        label="Analytics rules to turn on",
        help="The analytics rules that run: finding (one incident per Abstract finding), high-or-critical (high or "
             "critical Abstract events), repeated-auth-failures (failed sign-ins followed by a success), data-stopped (a "
             "source quiet for 3 hours), new-source (a source seen for the first time in 14 days) and ingestion-errors "
             "(events Azure refused). Every "
             "deployment sets each rule on or off from this list, so choose them here rather than in Microsoft "
             "Sentinel, or the next deployment turns them off. An enabled rule runs every hour and can create incidents.",
        find_it="Azure portal > Microsoft Sentinel > Analytics",
        example='["finding"]', advanced=False,
        labels={"finding": "Abstract finding: one incident per Abstract finding",
                "high-or-critical": "High or critical Abstract event",
                "repeated-auth-failures": "Repeated sign-in failures followed by a success",
                "data-stopped": "Health: a source stopped sending for 3 hours",
                "new-source": "Health: a new source appeared",
                "ingestion-errors": "Health: Azure refused Abstract events"}),
    "deployHuntingQueries": H(
        label="Hunting queries",
        help="Installs the hunting queries Rare or newly-seen product activity, High cumulative-risk identities, Daily "
             "volume and aggregation summary and Sources stored only in the Abstract table. They run only when someone runs them.",
        find_it="Azure portal > Microsoft Sentinel > Hunting > Queries", example=None, advanced=True),
    "deployWorkbooks": H(
        label="Workbook",
        help="Installs the workbook Abstract Security for Microsoft Sentinel, with tabs for " + "overview, sources and coverage, data health, security activity, detections and response, and cost and volume. It queries only when "
             "opened.",
        find_it="Azure portal > Microsoft Sentinel > Workbooks > My workbooks", example=None, advanced=True),
    "deployAutomationRules": H(
        label="Automation rule",
        help="Installs the automation rule Abstract Security - Label Abstract incidents, which labels incidents from "
             "this solution's rules. It is on or off as the next setting says.",
        find_it="Azure portal > Microsoft Sentinel > Automation", example=None, advanced=True),
    "enableAutomationRules": H(
        label="Turn the automation rules on",
        help="Turns on the automation rules the deployment installs: Abstract Security - Label Abstract incidents and, "
             "with the playbook rules, Run ASTRO Verdict and Tune at source. Every deployment sets them on or off from "
             "this value, so set it here rather than in Microsoft Sentinel, or the next deployment turns them off.",
        find_it="Azure portal > Microsoft Sentinel > Automation", example=None, advanced=False),
    "deployPlaybooks": H(
        label="Playbooks",
        help="Installs the playbooks Abstract-Enrich-Incident, Abstract-Verdict and Abstract-Tune-At-Source, Logic Apps "
             "that call the Abstract API with the key in Key Vault. Each playbook's managed identity needs Key Vault "
             "Secrets User on the secret and Microsoft Sentinel Responder on the workspace, or its runs fail. The "
             "deployment grants both when it stores the key in a Key Vault and the grant setting is on; otherwise grant "
             "them after the deployment.",
        find_it="Azure portal > Microsoft Sentinel > Automation > Active playbooks", example=None, advanced=False),
    "deployPlaybookAutomationRules": H(
        label="Automation rules that run the playbooks",
        help="Installs the automation rules Run ASTRO Verdict and Tune at source. The deployment fails unless Azure "
             "Security Insights (app ID 98785600-1bb7-4fb9-b9fa-19afe2c8a360) holds Microsoft Sentinel Automation "
             "Contributor on this resource group, granted about 10 minutes earlier.",
        find_it="Azure portal > Resource groups > this group > Access control (IAM) > Role assignments",
        example=None, advanced=True),
    "abstractBaseUrl": H(
        label="Abstract API base URL",
        help="The Abstract API the playbooks call. Change it only for a non-production Abstract environment, as Abstract "
             "tells you. A wrong URL makes every playbook call fail.",
        find_it="The address of your Abstract API, as given by Abstract",
        example="https://api.abstractsecurity.app", advanced=True),
    "abstractVendorAccountId": H(
        label="Abstract vendor account ID",
        help="Your Abstract tenant's vendor account ID, which the playbooks send as x-as-vendor-account-id to select your "
             "tenant. Leave it empty to set it later in each playbook's parameters; until then the playbooks' "
             "Abstract calls fail.",
        find_it="Abstract > your account settings, or ask Abstract",
        example="AbCdEf1234", advanced=False),
    "keyVaultSecretUri": H(
        label="Key Vault secret holding the Abstract API key",
        help="The URI of a Key Vault secret you already hold the Abstract API key in, with ?api-version, as the "
             "playbooks call it at run time. Used only when the deployment does not store the key itself (Store the "
             "Abstract API key: None); when it stores the key, it points the playbooks at that secret instead. Leave it "
             "empty to set it later; until then the playbooks' Abstract calls fail. On a rerun that installs the "
             "playbooks again, give the URI the playbooks use now (the abstractApiKeySecretUri output of the earlier "
             "deployment): a rerun that neither stores the key nor gives a URI sets the playbooks' secret URI to empty.",
        find_it="Azure portal > Key vaults > the vault > Objects > Secrets > the secret > Secret Identifier, then add "
                "?api-version=7.4",
        example="https://myvault.vault.azure.net/secrets/abstract-api-key?api-version=7.4", advanced=False),
    "abstractApiKey": H(
        label="Abstract API key",
        help="The API key Abstract issued for your tenant. The deployment writes it into the Key Vault as a secret, which "
             "the playbooks read at run time. Required when the key is stored in a new or existing Key Vault, and not "
             "used otherwise. It is a secure parameter: it never appears in the deployment's inputs, outputs or history. "
             "A rerun that stores the key needs it again and writes a new version of the secret. Anyone who can read the "
             "secret can call the Abstract API as your tenant.",
        find_it="The API key Abstract issued for your tenant, or ask Abstract",
        example=None, advanced=False),
    "keyVaultSecretName": H(
        label="Secret name",
        help="The name of the Key Vault secret that holds the Abstract API key, 1 to 127 letters, digits and hyphens. "
             "Used only when the deployment stores the key. A secret of that name already in the vault gets a new "
             "version, and the playbooks read the latest version. Keep the default unless your naming standard says "
             "otherwise.",
        find_it="Azure portal > Key vaults > the vault > Objects > Secrets",
        example="abstract-api-key", advanced=True),
    "grantPlaybookRoles": H(
        label="Grant the playbooks their roles",
        help="Gives each playbook's managed identity Key Vault Secrets User on the stored secret only (not the vault) and "
             "Microsoft Sentinel Responder on the workspace, the two roles the playbooks need to run. Applies only when "
             "the deployment stores the key; with no Key Vault, nothing is granted. Needs Owner, or User Access "
             "Administrator, on this resource group, or the deployment fails. Turn it off only if your team grants roles "
             "another way; until both roles are granted, the playbooks fail. It is the master switch: the two switches "
             "below leave out one role each.",
        find_it="Azure portal > Key vaults > the vault > Objects > Secrets > the secret > Access control (IAM), and the "
                "workspace > Access control (IAM)",
        example=None, advanced=False),
    "grantPlaybookResponder": H(
        label="Grant Microsoft Sentinel Responder",
        help="With the playbooks' roles granted, gives each playbook Microsoft Sentinel Responder on the workspace. Turn it "
             "off when the playbooks already hold that role from an assignment made outside this deployment: Azure refuses "
             "a second assignment of the same role to the same identity on the same scope (RoleAssignmentExists) and the "
             "deployment fails. It applies to all three playbooks, so if only some of them hold the role, grant it to the "
             "others yourself and turn this off.",
        find_it="Azure portal > the workspace > Access control (IAM) > Role assignments",
        example=None, advanced=False),
    "grantPlaybookSecretsUser": H(
        label="Grant Key Vault Secrets User",
        help="With the playbooks' roles granted, gives each playbook Key Vault Secrets User on the stored secret. Turn it "
             "off when the playbooks already hold that role on the secret from an assignment made outside this "
             "deployment, which would otherwise fail with RoleAssignmentExists. It applies to all three playbooks, so if "
             "only some of them hold the role, grant it to the others yourself and turn this off.",
        find_it="Azure portal > Key vaults > the vault > Objects > Secrets > the secret > Access control (IAM)",
        example=None, advanced=False),
    "keyVaultNameSuffix": H(
        label="Key Vault name suffix",
        help="Text mixed into the generated Key Vault name when the deployment creates the vault and no name is given, so "
             "a redeploy gets a new name. Set it after deleting the resource group or the vault: purge protection keeps a "
             "deleted vault, and its name, for 7 days, and the same generated name then fails with VaultAlreadyExists. "
             "Empty keeps the name earlier runs generated.",
        find_it="Azure portal > Key vaults > Manage deleted vaults",
        example="2", advanced=True),
    "deployApiConnector": H(
        label="Abstract API connector",
        help="Installs the Abstract Security (API connector) data connector page, with its four tables, "
             "Data Collection Rule and endpoint. No poller runs until someone opens the connector and selects Connect with an Abstract API key. "
             "Keep it on, so the connector is ready when you want Abstract insights and rule data in Sentinel.",
        find_it="Azure portal > Microsoft Sentinel > Data connectors > Abstract Security (API connector)",
        example=None, advanced=True),
    "grantSentinelAutomationRole": H(
        label="Grant the Sentinel automation role",
        help="Assigns Microsoft Sentinel Automation Contributor on this resource group to Azure Security Insights, so "
             "automation rules can start the playbooks. It needs Owner or User Access Administrator here. Leave it off "
             "when the role is already assigned, because a second assignment fails with RoleAssignmentExists.",
        find_it="Azure portal > Resource groups > your group > Access control (IAM) > Role assignments",
        example=None, advanced=False),
    "sentinelAutomationPrincipalId": H(
        label="Azure Security Insights object ID",
        help="The object ID of Azure Security Insights in your tenant, for the automation role grant. It differs in every "
             "tenant. Read it with az ad sp show --id 98785600-1bb7-4fb9-b9fa-19afe2c8a360 --query id -o tsv.",
        find_it="Azure portal > Microsoft Entra ID > Enterprise applications > Azure Security Insights > Object ID",
        example="00000000-0000-0000-0000-000000000000", advanced=True),
    "automationRuleOrder": H(
        label="Automation rule order",
        help="The run order of this solution's automation rules: the label rule takes this number and the playbook rules "
             "the next two. Sentinel runs lower numbers before higher ones, so 900 lets your own automation rules run before ours.",
        find_it="Azure portal > Microsoft Sentinel > Automation > Automation rules > Order",
        example="900", advanced=True),
    "keepAbstractConnections": H(
        label="Keep the playbooks' Abstract connections",
        help="Leaves each playbook's existing Abstract connection, and the API key on it, as it is. Turn it on for a "
             "rerun with no Key Vault key, when the key was set on the connections by hand. On a new install keep it off.",
        find_it="Azure portal > API connections > abstractsecurity-Abstract-Enrich-Incident",
        example=None, advanced=True),
    "keepAbstractConnectionsFor": H(
        label="Keep these playbooks' Abstract connections",
        help="Names the playbooks whose existing Abstract connection, and the API key on it, stay as they are, for example "
             "Abstract-Enrich-Incident. The form fills it with each playbook whose connection already exists. It is ignored "
             "when this deployment stores the key in Key Vault. The default, an empty list, keeps none.",
        find_it="Azure portal > API connections > abstractsecurity-<playbook>",
        example='["Abstract-Enrich-Incident"]', advanced=True),
    "lookbackHours": H(
        label="Enrich-incident lookback",
        help="How many hours of Abstract data the Abstract-Enrich-Incident playbook reads around an incident. Raise it "
             "for slow-moving investigations; a longer window makes each run slower.",
        find_it="Azure portal > Logic apps > Abstract-Enrich-Incident > Parameters",
        example="72", advanced=True),
    "verdictConfidenceThreshold": H(
        label="Verdict: least confidence to act on",
        help="The ASTRO confidence, 1 to 100, at or above which the Abstract-Verdict playbook records the verdict on the "
             "incident and acts on it. Below it the playbook only comments; a confidence of 0 is never acted on.",
        find_it="Azure portal > Logic apps > Abstract-Verdict > Parameters",
        example="90", advanced=True),
    "verdictCloseBenign": H(
        label="Verdict: close benign and false positives",
        help="Lets the Abstract-Verdict playbook close an incident whose verdict is benign or a false positive at or above "
             "the confidence above, with the matching classification. Off, it only comments.",
        find_it="Azure portal > Logic apps > Abstract-Verdict > Parameters",
        example="true", advanced=True),

    # ------------------------------------------------------------------------------------------------ solution
    "nativeVendors": H(
        label="Vendor tables",
        help="Vendors and Microsoft tables the solution also writes to, one dataflow per lane, so Microsoft's own Content "
             "hub content works on Abstract-delivered data: okta, crowdstrike-hosts (not a default), csl-cef, csl-acs, syslog, "
             "aws-cloudtrail, asim-alert, asim-dhcp and asim-user-management on the main rule or their family's rule; and, "
             "only with their family in Lane families, windows-securityevent (opt-in), crowdstrike-fdr, aws-vpcflow, "
             "zscaler-nss-web, syslog-appliances and cisco-umbrella. Use an entry instead of, not as well as, Microsoft's own "
             "connector for that vendor, or every event arrives twice. An unsupported name stops the deployment before any change.",
        find_it="Azure portal > Microsoft Sentinel > Content hub, the vendor's solution",
        example='["okta", "csl-cef"]', advanced=False),
    "laneFamilies": H(
        label="Lane families with their own rule",
        help="Lane families that get a Data Collection Rule of their own on the same endpoint: csl, syslog, windows, "
             "cloud, endpoint, saas. A listed family's lanes run on <rule>-<family> instead of the main rule, freeing the "
             "main rule's 20 dataflows and 15,360-character transformations; lanes added with families need theirs listed. "
             "Each family rule is a separate Abstract Sentinel destination (output laneDataCollectionRules), and Abstract "
             "must send that family's sources to it, because a family rule keeps only what its lanes select. Empty keeps "
             "every lane on the main rule, as before.",
        find_it="Azure portal > Monitor > Data Collection Rules",
        example='["endpoint", "cloud"]', advanced=True),
    "matchLaneKey": H(
        label="Match the lane key Abstract stamps",
        help="Each vendor lane also takes a record whose ext.abstract_lane (set by a SET_FIELD function on the Abstract route) "
             "is that lane's name, such as okta or crowdstrike-fdr-auth. A record with no key, or any other value, is selected "
             "by the lanes' own conditions as with this off. A stamped record the lane's own later checks refuse (asim-alert "
             "keeps only findings; most lanes keep only the last 2 days) is stored nowhere, so stamp only records the lane's "
             "conditions also take. Each transformation carries the key test as well as the "
             "conditions, so it is longer. Off keeps every rule as before.",
        find_it="Logs, AbstractEventLogs_CL | where isnotempty(ext.abstract_lane)",
        example="true", advanced=True),
    "oktaDomain": H(
        label="Okta domain",
        help="Your Okta org domain, written to the DomainName column of OktaV2_CL as Microsoft's own Okta connector does. "
             "Used only with okta in the vendor tables. Microsoft's Okta content does not filter on it, so empty "
             "works, but the column is then empty.",
        find_it="The address you sign in to Okta with, without https://",
        example="example.okta.com", advanced=False),
    "excludeNativeVendorsFromAsim": H(
        label="Store each vendor event once",
        help="An event a vendor table takes is not also written to the ASim tables or the lake, and, with ASIM events "
             "stored once, not to the Abstract table either. Turn it off only if you need that vendor in Microsoft's "
             "ASIM content as well as in the vendor's own solution; the same event is then stored and billed twice.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Logs, query the vendor table",
        example=None, advanced=True),
    "deployDataPlane": H(
        label="Deploy the data plane",
        help="Builds what Abstract sends to: the workspace (new or existing), Microsoft Sentinel on a new workspace, the "
             "Data Collection Endpoint, the Abstract table, the Data Collection Rule and its role for the Abstract app. "
             "Turn it off only to install content against a workspace that already has it. Off needs "
             "an existing workspace in this resource group, or the deployment fails.",
        find_it="Azure portal > Monitor > Settings > Data Collection Rules",
        example=None, advanced=False),
    "deployContent": H(
        label="Deploy the content",
        help="Installs the Microsoft Sentinel content: the data connector page, the ASim_AbstractEvent parser, analytics "
             "rules, hunting queries, workbooks, automation rules and playbooks, each behind its own switch. The "
             "analytics rules query the Abstract table, so content needs the data plane in the same workspace, from "
             "this deployment or an earlier one.",
        find_it="Azure portal > Microsoft Sentinel > Content hub > Installed",
        example=None, advanced=False),

    # ------------------------------------------------------------------------------------------------ discovery
    "workspaceResourceGroup": H(
        label="Workspace resource group",
        help="The resource group of the workspace to read. It can differ from the resource group the discovery "
             "resources go in; the discovery identity gets Reader, Microsoft Sentinel Reader and Log Analytics Reader "
             "there, so you need the rights to assign roles in it.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Overview > Resource group",
        example="rg-sentinel", advanced=False),
    "workspaceSubscriptionId": H(
        label="Workspace subscription",
        help="The subscription of the workspace to read. It can differ from the deployment's subscription; you need the "
             "rights to assign roles there when the identity gets Reader on it.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Overview > Subscription ID",
        example="00000000-0000-0000-0000-000000000000", advanced=False),
    "assignSubscriptionReader": H(
        label="Reader on the workspace's subscription",
        help="Gives the discovery identity Reader on the workspace's subscription, which it needs to list data "
             "collection rules, endpoints, Microsoft Sentinel workbooks and playbooks. Off: those areas are recorded "
             "as not read, and you need no rights on the subscription.",
        find_it="Azure portal > Subscriptions > the subscription > Access control (IAM)",
        example=None, advanced=False),
    "storageAccountName": H(
        label="Report storage account name",
        help="The storage account the report is written to, 3 to 24 lowercase letters and digits, unique across Azure. "
             "Empty generates a name. It is created with public blob access and shared-key access off.",
        find_it="Azure portal > Storage accounts",
        example="absdiscsecops", advanced=True),
    "grantDeployerBlobRead": H(
        label="Let me open the report",
        help="Gives the person deploying Storage Blob Data Reader on the report container, so they can open the report. "
             "Shared keys are off on the account, so the Owner role alone cannot read the files.",
        find_it="Azure portal > Storage accounts > the account > Containers > sentinel-discovery",
        example=None, advanced=False),
    "days": H(
        label="Look-back window",
        help="How many days back the inventory reads volume, health, agents and rules, 1 to 90. A longer window gives a "
             "steadier picture of ingestion and takes longer to read.",
        find_it=None, example="30", advanced=False),
    "deviceDays": H(
        label="Sender breakdown window",
        help="How many days of CommonSecurityLog and Syslog the inventory scans for the sender breakdowns, 1 to 7. These "
             "read the raw tables, so leave it at 1.",
        find_it=None, example="1", advanced=True),
    "profileTopTables": H(
        label="Tables to profile",
        help="How many of the largest Analytics-plan tables are broken down by two columns, 0 to 50. 0 turns the "
             "breakdown off.",
        find_it=None, example="15", advanced=True),
    "skipRuleQueryText": H(
        label="Leave out analytics rule KQL",
        help="Leaves the KQL text of analytics rules out of the output. The rule-to-table mapping is still produced. "
             "Turn it on if the queries must not leave the workspace in the report.",
        find_it=None, example=None, advanced=False),
    "skipContentQueryText": H(
        label="Leave out function and hunting KQL",
        help="Leaves the KQL text of functions, hunting queries and saved searches out of the output. The "
             "content-to-table mapping is still produced.",
        find_it=None, example=None, advanced=False),
    "deployWorkbook": H(
        label="Install the inventory workbook",
        help="Installs the Sentinel inventory workbook for the workspace, attached to it; the workbook resource goes in "
             "this resource group. It queries only when opened.",
        find_it="Azure portal > Microsoft Sentinel > Workbooks > My workbooks", example=None, advanced=False),
    "sendToAbstract": H(
        label="Send a copy to Abstract",
        help="Off by default, and then nothing leaves your tenant. On sends exactly two files over HTTPS to the SAS URL "
             "Abstract gave you: inventory.zip (the CSVs and summary.json, with resource names and IDs, table volumes, "
             "computer names and IP addresses from Heartbeat, device vendors and products, and rule and function KQL "
             "unless left out) and report.html. No log records, watchlist items or credentials are in either file.",
        find_it=None, example=None, advanced=False),
    "abstractSasUrl": H(
        label="Abstract SAS URL",
        help="The HTTPS SAS URL of the container Abstract gave you, used only when sending a copy to Abstract. It needs "
             "write permission on that container only. The template takes it as a secure string, so the deployment's "
             "history does not show it.",
        find_it="The URL Abstract sent you", example=None, advanced=False),
    "scriptRetention": H(
        label="Keep script logs for",
        help="How long Azure keeps the deployment script resources and their logs after a run, as an ISO 8601 duration "
             "of 1 to 26 hours. The report in your storage account is not affected.",
        find_it="Azure portal > Resource groups > this group > Deployment scripts", example="PT26H", advanced=True),
    "rbacWaitMinutes": H(
        label="Wait for role assignments",
        help="Minutes to wait for the role assignments to take effect before the deployment fails, 1 to 45. Raise it if "
             "a run fails because a new role has not reached the identity yet.",
        find_it=None, example="30", advanced=True),
    "forceUpdateTag": H(
        label="Run again tag",
        help="Change this value to run the discovery again on a redeploy. The default, the deployment time, runs it on "
             "every deployment.",
        find_it=None, example="run-2", advanced=True),

    # ------------------------------------------------------------------------------------------------ push connector
    "workspace-location": H(
        label="Region of the workspace",
        help="The region of the workspace, given to the connector's content and the lake table the package creates "
             "under the workspace. The form reads it from the workspace you pick, so it always matches.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Overview > Location",
        example="eastus", advanced=False),
    "resourceGroupName": H(
        label="Resource group of the workspace",
        help="The resource group of the workspace. The package sets it to the deployment's resource group, which is "
             "where the workspace must be.",
        find_it=None, example="rg-sentinel", advanced=True),
    "subscription": H(
        label="Subscription of the workspace",
        help="The subscription of the workspace. The package sets it to the deployment's subscription.",
        find_it=None, example="00000000-0000-0000-0000-000000000000", advanced=True),
}

# keyVaultMode and keyVaultName of the solution and the content pack: the vault that stores the Abstract API key for the
# playbooks (main.bicep / mainTemplate keyVaultMode). The same names on app-by-script mean the vault of the Entra app's client
# secret, so these replace every key of that entry, labels included.
_API_KEY_VAULT = {
    "keyVaultMode": dict(
        label="Store the Abstract API key",
        help="Where this deployment stores the Abstract API key the playbooks call Abstract with. None stores nothing: "
             "the playbooks read the secret the Key Vault secret URI names, or nothing until you set it, and you grant "
             "their roles yourself. Create makes a Key Vault in this resource group (Azure RBAC permissions, soft delete "
             "with 7-day retention, purge protection on, public network access enabled) and writes the key into it. "
             "Existing writes the key into a vault in this resource group, which must use Azure RBAC permissions for "
             "the role grants to apply. With Create or Existing the secret URI is ignored. A rerun with None and no "
             "secret URI clears the secret URI of the playbooks it installs again, so on a rerun store the key again or "
             "give the URI the playbooks use now. A rerun with Create applies the new-vault settings to the vault again "
             "and so reopens a vault you locked down; once the vault exists, use Existing.",
        find_it="Azure portal > Key vaults, filtered to this resource group",
        example="Create", advanced=False,
        labels={"None": "Not now: use a secret URI, or set it later", "Create": "In a new Key Vault",
                "Existing": "In an existing Key Vault in this resource group"}),
    "keyVaultName": dict(
        label="Key Vault name",
        help="With Create, the name of the new vault: 3 to 24 letters, digits and hyphens, unique across Azure; leave it "
             "empty to generate abskvs-<suffix> from this resource group and the name suffix. With Existing, the "
             "exact name of a vault in "
             "this resource group, which the deployment then needs. Used only when the deployment stores the key. Purge "
             "protection keeps a deleted vault's name reserved for its 7-day retention, so the name cannot be reused "
             "at once.",
        find_it="Azure portal > Key vaults > Name",
        example="abstract-sentinel-kv", advanced=False),
}

HELP_BY_TEMPLATE: dict[str, dict[str, dict]] = {
    DATAPLANE: {
        "principalId": dict(
            help="The Object ID of the service principal Abstract signs in as. It gets Monitoring Metrics Publisher on the "
                 "Data Collection Rule, which is all the Logs Ingestion API needs. Not the Application (client) ID, "
                 "which fails with PrincipalNotFound or grants nothing. Empty skips the role assignments, and Abstract "
                 "gets HTTP 403 until someone grants the role."),
        # The form offers the endpoint and rule as new-or-existing with a collision check on every setup depth, as the
        # solution's form does: hidden behind Show every setting, a same-named rule made for something else would be
        # replaced with no warning.
        "dataCollectionEndpointName": dict(advanced=False),
        "dataCollectionRuleName": dict(advanced=False),
        # On its own this template has no vendor tables (asimExcludeKql is set only by the solution), so store-once is about
        # the ASIM routes here, and the form asks it only with ASIM on.
        "excludeAsimFromAbstractTable": dict(
            label="Store ASIM events once",
            help="With ASIM on, an event an ASIM route takes is not also written to the Abstract table, so it is stored "
                 "once, in its ASim table, instead of twice. Turn it on once your content reads the ASim tables. Queries "
                 "of your own that read only the Abstract table stop seeing those events."),
    },
    APP_BY_SCRIPT: {
        "location": dict(help="The Azure region of the workspace, the Data Collection Endpoint and Rule, the Key Vault and "
                              "the deployment script. The endpoint and rule must sit in the workspace's region."),
        "dataCollectionEndpointName": dict(advanced=False),
        "dataCollectionRuleName": dict(advanced=False),
    },
    CONTENT_PACK: {
        "customTableName": dict(
            label="Abstract table read by the content",
            help="The custom table the Abstract destination writes to, which the connector tile, the parser and the "
                 "workbooks read. Change it only if the data plane was deployed with another table name; a wrong name "
                 "leaves the content reading an empty table."),
        "workspaceLocation": dict(advanced=False),
        **{k: dict(v) for k, v in _API_KEY_VAULT.items()},
    },
    SOLUTION: {k: dict(v) for k, v in _API_KEY_VAULT.items()},
    DISCOVERY: {
        "location": dict(help="The region of the resources this template creates: the identity, the storage account and "
                              "the deployment scripts. The workspace it reads can be in any region."),
        "workspaceName": dict(
            label="Workspace to read",
            help="The Log Analytics workspace with Microsoft Sentinel to inventory. It is only read: no setting, table, "
                 "rule or data in it changes. The form lists every workspace that runs Microsoft Sentinel in the "
                 "subscription, in any resource group.",
            find_it="Azure portal > Microsoft Sentinel, the workspace name"),
        "tags": dict(help="Tags put on the resources this template creates: the identity, the storage account, the "
                          "deployment scripts and the workbook. Set them when your policy requires tags; Azure Policy "
                          "can refuse an untagged deployment."),
    },
    PUSH: {
        "location": dict(label="Region (not used)",
                         help="Not used by the package: the workspace's region is. It stays at the resource group's region."),
        "workspace": dict(
            help="The workspace the push connector is installed into. It must run Microsoft Sentinel and be in this "
                 "resource group, because the connector, its content and the lake table are created under it. The form "
                 "lists the workspaces that run Microsoft Sentinel in this resource group."),
    },
}

# Form-only controls: the portal forms use them to pick a parameter's value (new or existing, a live list, a picker, or a
# typed fallback). They are not template parameters, so the builder never shows them; the parameter they feed keeps its
# HELP entry. Same keys and tooltip format as HELP (help, then Find it, Example and Default).
CONTROLS: dict[str, dict] = {
    "principalIdMode": H(
        label="How to identify the Abstract app",
        help="Pick the app searches your app registrations (or registers a new one) and sends its service principal "
             "Object ID. Enter the Object ID is for an app you cannot search for, such as a multitenant app Abstract "
             "provides. Skip deploys everything except the role grant, and Abstract gets HTTP 403 until someone grants "
             "Monitoring Metrics Publisher on the Data Collection Rule.",
        find_it="Microsoft Entra ID > Enterprise applications", example=None, default="Pick the app"),
    "principalIdApp": H(
        label="Abstract app registration",
        help="The selector always asks for a credential. This template does not read it and does not store it. Create the "
             "app's client secret in Microsoft Entra ID > App registrations > the app > Certificates & secrets, and "
             "enter it in Abstract, not here.",
        find_it="Microsoft Entra ID > App registrations", example=None),
    "dceMode": H(
        label="Data Collection Endpoint",
        help="Create new for a first install. Use existing to run again over the endpoint an earlier run created: the "
             "deployment re-applies this template's settings to it (public network access on, these tags), and other "
             "rules that use it keep working. The endpoint must be in the workspace's region.",
        find_it="Azure portal > Monitor > Settings > Data Collection Endpoints", example=None, default="Create new"),
    "dceNameNew": H(
        label="New endpoint name",
        help="The name of the new Data Collection Endpoint. Its URL, a deployment output you enter in Abstract, is derived "
             "from it. The form refuses a name already used by an endpoint in this resource group.",
        find_it="Azure portal > Monitor > Settings > Data Collection Endpoints", example="abstract-dce-prod",
        default="abstract-dce"),
    "dceExisting": H(
        label="Existing endpoint",
        help="The Data Collection Endpoints in this resource group, read live from Azure Resource Graph, each with its "
             "region. The deployment re-applies its settings and keeps its URL. One in another region than the "
             "workspace cannot be used.",
        find_it="Azure portal > Monitor > Settings > Data Collection Endpoints", example="abstract-dce"),
    "dcrMode": H(
        label="Data Collection Rule",
        help="Create new for a first install. Use existing only for a rule an earlier run of this template or the "
             "solution created: the deployment replaces the rule's stream declarations, destinations and dataflows, and "
             "keeps its immutable ID, so Abstract keeps sending without a change.",
        find_it="Azure portal > Monitor > Settings > Data Collection Rules", example=None, default="Create new"),
    "dcrNameNew": H(
        label="New rule name",
        help="The name of the new Data Collection Rule. Its immutable ID, a deployment output, is what you enter in "
             "Abstract. The form refuses a name already used by a rule in this resource group.",
        find_it="Azure portal > Monitor > Settings > Data Collection Rules", example="abstract-dcr-prod",
        default="abstract-dcr"),
    "dcrExisting": H(
        label="Existing rule",
        help="The Data Collection Rules in this resource group, read live from Azure Resource Graph, each marked as an "
             "Abstract rule (it declares the Abstract table's stream) or not. Deploying replaces the rule's definition and "
             "keeps its immutable ID; whatever a rule that is not an Abstract rule collects today stops.",
        find_it="Azure portal > Monitor > Settings > Data Collection Rules", example="abstract-dcr"),
    "lakeCategoriesOther": H(
        label="Other lake categories",
        help="Further event categories, separated by commas, for values the list does not have. Leave it empty unless "
             "your Abstract pipelines set their own event.category values. A category nothing sets matches no events.",
        find_it="Abstract > your pipeline, the event.category field of the events you route", example="dns, endpoint"),
    "managedIdentityResourceIdMode": H(
        label="How to choose the provisioning identity",
        help="Pick lists the user-assigned managed identities you can see, in every subscription. Enter the resource ID "
             "is for an identity the list does not show, such as one in a subscription you cannot browse.",
        find_it="Azure portal > Managed Identities", example=None, default="Pick from a list"),
    "managedIdentityResourceIdPick": H(
        label="Provisioning identity",
        help="The user-assigned managed identity the deployment script runs as. A Global Administrator must have granted "
             "it Microsoft Graph Application.ReadWrite.All with admin consent, once per tenant, or the script cannot "
             "create the app. The list does not show whether that grant exists.",
        find_it="Azure portal > Managed Identities > the identity > Properties > Id", example="abstract-deployer"),
    "existingKeyVaultResourceIdMode": H(
        label="How to choose the Key Vault",
        help="Pick lists the Key Vaults you can see, in every subscription. Enter the resource ID is for a vault the list "
             "does not show. The provisioning identity gets Key Vault Secrets Officer on the vault you choose.",
        find_it="Azure portal > Key vaults", example=None, default="Pick from a list"),
    "existingKeyVaultResourceIdPick": H(
        label="Existing Key Vault",
        help="The vault that will hold the client secret. It must use Azure role-based access control for its data plane, "
             "because the deployment grants Key Vault Secrets Officer on it, and the deployment does not change its other "
             "settings.",
        find_it="Azure portal > Key vaults > the vault > Properties > Resource ID", example="kv-secops"),
    "secretReaderObjectIdMode": H(
        label="How to choose who may read the secret",
        help="Nobody for now grants no one, and you grant Key Vault Secrets User later. Enter the Object ID is for a user "
             "or a group, the usual choice: no documented form control lists users or groups, so type the ID. Pick an "
             "app is for an app registration (service principal) that reads the secret, such as an automation account.",
        find_it="Microsoft Entra ID > Users or Groups > the user or group > Overview > Object ID, or in Cloud Shell: "
                "az ad signed-in-user show --query id -o tsv",
        example=None, default="Nobody for now"),
    "secretReaderObjectIdApp": H(
        label="App that may read the secret",
        help="The selector always asks for a credential. This template does not read it and does not store it. The "
             "deployment grants Key Vault Secrets User on the vault to the selected app's service principal.",
        find_it="Microsoft Entra ID > App registrations", example=None),
    # The content pack's Abstract API key (forms.pk_api_key_*), mirroring the solution form's Playbooks tab.
    "apiKeyMode": H(
        label="Store my Abstract API key now",
        help="Where the playbooks read the Abstract API key at run time. Later stores nothing and asks for nothing, so the "
             "deployment never waits on a key; the playbooks fail at their first Abstract call until a secret is set. In "
             "a new Key Vault creates a vault in this resource group and writes the key you enter into it; in an "
             "existing Key Vault writes it into a vault in this resource group. With either, the key travels only as a "
             "secure parameter, never in the outputs or the deployment history, and the deployment can grant each "
             "playbook the two roles it needs. I already have a secret points the playbooks at a secret you made "
             "yourself, and you grant their roles.",
        find_it="Azure portal > Key vaults > the vault > Objects > Secrets", example=None, default="Later"),
    "keyVaultNameNew": H(
        label="New Key Vault name",
        help="The name of the vault this deployment creates in this resource group, in the resource group's region, with "
             "Azure RBAC permissions, soft delete (7 days) and purge protection on. Key Vault names are unique across Azure "
             "and cannot be changed. Purge protection keeps a deleted vault, and its name, for 7 days: after a resource "
             "group or vault is deleted the same name fails until then, so pick another. A vault already in this resource "
             "group is refused: creating it again would reset its network settings, so choose In an existing Key Vault. "
             "The form checks the name with Azure, and against the deleted vaults of this subscription, as you type.",
        find_it="Azure portal > Key vaults, and Key vaults > Manage deleted vaults", example="abstract-sentinel-kv"),
    "keyVaultNameExisting": H(
        label="Existing Key Vault in this resource group",
        help="The Key Vaults in this resource group, read live from Azure Resource Graph, each with its region and "
             "permission model. The key is written into the vault you pick as a new secret, or a new version of it; "
             "nothing else in the vault changes. A vault that uses access policies instead of Azure RBAC permissions does "
             "not take the role grants.",
        find_it="Azure portal > Key vaults, filtered to this resource group", example="abstract-sentinel-kv"),
    "keyVaultSecretUriMode": H(
        label="How to find your secret",
        help="Pick a secret lists the Key Vaults you can see, in every subscription, and the secrets of the one you "
             "choose. Enter the URI is for a vault the list does not show, or a secret you cannot list. The key itself "
             "never enters this deployment: the playbooks read the secret at run time.",
        find_it="Azure portal > Key vaults > the vault > Objects > Secrets", example=None, default="Pick a secret"),
    "keyVaultSecretUriPick": H(
        label="Key Vault holding the secret",
        help="The vault that holds the Abstract API key secret. The deployment does not change it. Each playbook's "
             "managed identity needs Key Vault Secrets User on the secret to read it, which you grant after the "
             "deployment.",
        find_it="Azure portal > Key vaults", example="kv-secops"),
    "keyVaultSecretUriSecret": H(
        label="Secret holding the Abstract API key",
        help="The secrets of the chosen vault, listed through Azure Resource Manager: names and URIs only, values are "
             "never read. The playbooks read the latest version of the secret you pick on every run, so rotating the key "
             "needs no redeploy.",
        find_it="Azure portal > Key vaults > the vault > Objects > Secrets", example="abstract-api-key"),
    "workspaceSubscriptionManual": H(
        label="Workspace subscription",
        help="The subscriptions you can see, read live from Azure Resource Manager. The discovery identity gets Reader on "
             "the one you choose when Reader on the workspace subscription is on, so you need the rights to assign roles "
             "there.",
        find_it="Azure portal > Subscriptions", example="00000000-0000-0000-0000-000000000000"),
    "workspaceResourceGroupManual": H(
        label="Workspace resource group",
        help="The resource groups of the chosen subscription, read live from Azure Resource Manager. The discovery "
             "identity gets Reader, Microsoft Sentinel Reader and Log Analytics Reader on the one you choose.",
        find_it="Azure portal > Log Analytics workspaces > the workspace > Overview > Resource group", example="rg-sentinel"),
    "workspaceNameManual": H(
        label="Workspace to read",
        help="The Log Analytics workspaces in the chosen resource group, read live from Azure Resource Manager. Choose "
             "the one that runs Microsoft Sentinel. It is only read.",
        find_it="Azure portal > Microsoft Sentinel, the workspace name", example="sentinel-prod"),
}


def _merge(base: dict, over: dict | None) -> dict:
    out = dict(base)
    out.update(over or {})
    return out


def help_for(template: str, name: str) -> dict:
    """The entry for one parameter of one template, overrides applied. KeyError when the name has no entry."""
    return _merge(HELP[name], HELP_BY_TEMPLATE.get(template, {}).get(name))
