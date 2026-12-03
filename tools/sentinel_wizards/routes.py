"""Every Sentinel deployment route, in menu order, and the one-deploy solution's menu.

A route names its template and lists the fields it shows, grouped into steps. A field is a parameter name, or a tuple
(name, {"showIf": {...}}) when it is shown only while other fields hold given values (a list: any of them), or
(name, {"required": True}) when the route needs a value the template's default leaves empty. Labels, help and the advanced flag
come from fields.py; type, default and allowed values from the template (model.py). Parameters a route sets itself are
in "fixed" and are never shown.
"""
from __future__ import annotations

from .fields import APP_BY_SCRIPT, CONTENT_PACK, DATAPLANE, DISCOVERY, PUSH, SOLUTION

APP_BY_GRAPH = "azure-destination-sentinel-app-by-graph"

GROUPS = [
    {"id": "solution", "label": "One-deploy solution",
     "intro": "One template, azure-destination-sentinel-solution, that builds the data plane, installs the Abstract content "
              "and can run the discovery scan. Pick what you want from the menu; each choice shows only the fields it "
              "needs and deploys only those parts."},
    {"id": "standalone", "label": "Standalone templates",
     "intro": "Each part on its own, for a customer who needs one piece, a different way to create the Abstract app, or "
              "the Microsoft Sentinel push connector."},
]

# The solution's menu: the switches each choice sets. Custom sets none and shows the three switches.
MENU = [
    {"id": "discovery-only", "label": "Discovery only",
     "pitch": "A read-only scan of a workspace that already runs Microsoft Sentinel. Nothing in the workspace changes.",
     "fixed": {"deployDataPlane": False, "deployContent": False, "deployDiscovery": True, "createWorkspace": False}},
    {"id": "dataplane", "label": "Data plane only",
     "pitch": "The workspace (new or yours), the Data Collection Endpoint and Rule, the Abstract table and the role for "
              "the Abstract app: everything Abstract needs to send.",
     "fixed": {"deployContent": False, "deployDiscovery": False}},
    {"id": "content", "label": "Content only",
     "pitch": "The Abstract rules, workbooks, parser and playbooks, installed into a workspace that already receives "
              "Abstract data.",
     "fixed": {"deployDataPlane": False, "deployDiscovery": False, "createWorkspace": False}},
    {"id": "dataplane-content", "label": "Data plane + content", "recommended": True,
     "pitch": "Everything Abstract needs to send, and the Abstract content that reads it, in one deployment.",
     "fixed": {"deployDiscovery": False}},
    {"id": "everything", "label": "Everything",
     "pitch": "The data plane, the Abstract content and the read-only discovery scan of the workspace.",
     "fixed": {"deployDiscovery": True}},
    {"id": "custom", "label": "Custom",
     "pitch": "Tick the parts you want: data plane, content and discovery.",
     "fixed": {}},
]


def _when(cond: dict, *names):
    """Each field also shown only while cond holds. A field's other keys (required, help, advanced) are kept."""
    return [(n, {"showIf": dict(cond)}) if isinstance(n, str)
            else (n[0], {**n[1], "showIf": {**cond, **n[1].get("showIf", {})}}) for n in names]


# The Abstract API key of the playbooks (solution and content pack): stored by the deployment in a new or existing Key
# Vault, or read from a secret URI you give (keyVaultMode None). A list in showIf means any of these values.
KEY_STORED = {"keyVaultMode": ["Create", "Existing"]}
# The key is required whenever the deployment stores it (main.bicep fails without it), and only then: it is shown only then.
API_KEY_FIELDS = ["keyVaultMode", *_when(KEY_STORED, ("abstractApiKey", {"required": True}), "keyVaultName",
                                         *_when({"keyVaultMode": "Create"}, "keyVaultNameSuffix"),
                                         "keyVaultSecretName", "grantPlaybookRoles",
                                         *_when({"grantPlaybookRoles": True}, "grantPlaybookResponder",
                                                "grantPlaybookSecretsUser")),
                  *_when({"keyVaultMode": "None"}, "keyVaultSecretUri")]

NEW_WS = {"createWorkspace": True}
OLD_WS = {"createWorkspace": False}

# ---------------------------------------------------------------------------------------------------- solution steps
S_SWITCHES = {"id": "parts", "label": "Parts", "intro": "Choose which parts this deployment builds.",
              "fields": ["deployDataPlane", "deployContent", "deployDiscovery"]}
S_WORKSPACE = {"id": "workspace", "label": "Workspace",
               "intro": "The Microsoft Sentinel workspace Abstract writes to: a new one, or one you already run.",
               "fields": ["createWorkspace", "workspaceName", *_when(NEW_WS, "workspaceRetentionDays"),
                          *_when(OLD_WS, "existingWorkspaceLocation"), "location", "tags"]}
S_WORKSPACE_EXISTING = {"id": "workspace", "label": "Workspace",
                        "intro": "The workspace that already runs Microsoft Sentinel.",
                        # With the data plane off the template needs the workspace's name (deployDataPlane's description),
                        # though its default is empty: required here, so a builder never leaves it out.
                        "fields": [("workspaceName", {"required": True}), "existingWorkspaceLocation", "location", "tags"]}
# Custom: the workspace's name is needed whenever the data plane is off (main.bicep noWorkspaceTarget), not otherwise.
S_WORKSPACE_CUSTOM = {**S_WORKSPACE, "fields": [("workspaceName", {"required": {"deployDataPlane": False}})
                                               if f == "workspaceName" else f for f in S_WORKSPACE["fields"]]}
S_APP = {"id": "app", "label": "Abstract app",
         "intro": "The Entra app Abstract signs in as. It gets one role, on the Data Collection Rule only.",
         "fields": ["appMode", *_when({"appMode": "Existing"}, "principalId"),
                    *_when({"appMode": "CreateWithScript"}, ("appManagedIdentityResourceId", {"required": True}),
                           "appDisplayName", "appKeyVaultMode",
                           *_when({"appKeyVaultMode": ["Create", "Existing"]}, "appKeyVaultName", "appSecretName"))]}
S_COLLECTION = {"id": "collection", "label": "Data collection",
                "intro": "The endpoint and rule Abstract sends every event to, and the Abstract table.",
                "fields": ["dataCollectionEndpointName", "dataCollectionRuleName", "excludeAsimFromAbstractTable",
                           "customTablePlan", "customTableRetentionDays", "enableDcrErrorLogs"]}
S_ASIM = {"id": "asim", "label": "ASIM",
          "intro": "Optional routes into Microsoft's ASIM tables, so Microsoft's ASIM content reads Abstract data.",
          "fields": ["enableAsim", *_when({"enableAsim": True}, "asimSchemas")]}
S_LAKE = {"id": "lake", "label": "Data lake",
          "intro": "An optional route of chosen event categories to a table on the Auxiliary (data lake) plan.",
          "fields": ["lakeTableName", "lakeCategories", "lakeRetentionDays"]}
S_VENDORS = {"id": "vendors", "label": "Vendor tables",
             "intro": "Optional routes into the tables Microsoft's own vendor solutions read.",
             "fields": ["nativeVendors", "laneFamilies", "matchLaneKey", "oktaDomain", "excludeNativeVendorsFromAsim",
                        "installContentHubSolutions"]}
S_CONTENT = {"id": "content", "label": "Content",
             "intro": "The Abstract content package: which items to install and which rules to turn on.",
             "fields": ["deployDataConnectors", "deployParsers", "deployAnalyticsRules",
                        *_when({"deployAnalyticsRules": True}, "enabledAnalyticsRules"),
                        "deployHuntingQueries", "deployWorkbooks", "deployDiscoveryWorkbook", "deployAutomationRules",
                        "enableAutomationRules"]}
S_PLAYBOOKS = {"id": "playbooks", "label": "Playbooks",
               "intro": "Three Logic Apps that call the Abstract API from an incident, and where the Abstract API key they "
                        "read is kept.",
               "fields": ["deployPlaybooks",
                          *_when({"deployPlaybooks": True}, "abstractBaseUrl", "abstractVendorAccountId",
                                 *API_KEY_FIELDS, "lookbackHours", "deployPlaybookAutomationRules",
                                 *_when(KEY_STORED, "createAbstractDestination",
                                        *_when({"createAbstractDestination": True}, "abstractDestinationName",
                                               "abstractDestinationActive", "abstractIntegrationId",
                                               "abstractClientId", "abstractClientSecret", "abstractClientSecretUri")))]}
S_DISCOVERY = {"id": "discovery", "label": "Discovery",
               "intro": "The read-only inventory of the workspace, written to a storage account in this resource group.",
               "fields": ["discoveryDays", "discoveryDeviceDays", "discoveryProfileTopTables",
                          "discoverySkipRuleQueryText", "discoverySkipContentQueryText", "discoveryDeployWorkbook",
                          "discoveryAssignSubscriptionReader", "discoveryGrantDeployerBlobRead",
                          "discoveryStorageAccountName", "discoverySendToAbstract",
                          *_when({"discoverySendToAbstract": True}, "discoveryAbstractSasUrl"),
                          "discoveryRbacWaitMinutes"]}

# Content without the data plane: the ASim_AbstractEvent parser and the content that reads vendor tables are built from
# these four settings (main.bicep parserReadsAsim, parserNativeVendors), so a content-only run must repeat what the
# deployment that built the data plane set, or the parser stops reading the ASim and vendor tables those events are in.
EXISTING_DP_NOTE = ("Describe the existing data plane: give the value the deployment that built it used, because the "
                    "ASim_AbstractEvent parser reads exactly the tables these settings name. A value that differs from "
                    "that deployment makes the parser miss, or double count, the events stored in the ASim and vendor "
                    "tables. Nothing in the data plane changes.")
EXISTING_DP_FIELDS = ["enableAsim", "excludeAsimFromAbstractTable", "nativeVendors", "excludeNativeVendorsFromAsim"]


def _existing_dp(name: str, extra: dict | None = None):
    from .fields import help_for
    return (name, {"help": f"{help_for(SOLUTION, name)['help']} {EXISTING_DP_NOTE}", "advanced": False, **(extra or {})})


S_EXISTING_DP = {"id": "existing", "label": "Existing data plane",
                 "intro": "Describe the data plane an earlier deployment built in this workspace. The parser this run "
                          "installs reads exactly the tables these settings name.",
                 "fields": [_existing_dp("enableAsim"),
                            _existing_dp("excludeAsimFromAbstractTable"),
                            _existing_dp("nativeVendors"), _existing_dp("excludeNativeVendorsFromAsim")]}
CUSTOM_DP_NOTE = (" With Data plane off and Content on, describe the existing data plane instead: give the value the "
                  "deployment that built it used, because the ASim_AbstractEvent parser reads exactly the tables these "
                  "settings name.")

DATAPLANE_STEPS = [S_APP, S_COLLECTION, S_ASIM, S_LAKE, S_VENDORS]
CONTENT_STEPS = [S_CONTENT, S_PLAYBOOKS]


def _gate(step: dict, cond: dict, keep: tuple = ()) -> dict:
    """The step with every field also shown only while cond holds (the Custom route's part switches). A field's other keys
    (required, help, advanced) are kept. Fields in keep are not gated: Custom also needs them with the part off."""
    out = []
    for f in step["fields"]:
        name, extra = (f, {}) if isinstance(f, str) else f
        if name in keep:
            from .fields import help_for
            out.append((name, {**extra, "help": help_for(SOLUTION, name)["help"] + CUSTOM_DP_NOTE, "advanced": False}))
            continue
        out.append((name, {**extra, "showIf": {**cond, **extra.get("showIf", {})}}))
    return {**step, "fields": out}


SOLUTION_STEPS = {
    "discovery-only": [S_WORKSPACE_EXISTING, S_DISCOVERY],
    "dataplane": [S_WORKSPACE, *DATAPLANE_STEPS],
    "content": [S_WORKSPACE_EXISTING, S_EXISTING_DP, *CONTENT_STEPS],
    "dataplane-content": [S_WORKSPACE, *DATAPLANE_STEPS, *CONTENT_STEPS],
    "everything": [S_WORKSPACE, *DATAPLANE_STEPS, *CONTENT_STEPS, S_DISCOVERY],
    "custom": [S_SWITCHES, S_WORKSPACE_CUSTOM,
               *[_gate(s, {"deployDataPlane": True}, keep=tuple(EXISTING_DP_FIELDS)) for s in DATAPLANE_STEPS],
               *[_gate(s, {"deployContent": True}) for s in CONTENT_STEPS], _gate(S_DISCOVERY, {"deployDiscovery": True})],
}
# Where each route's creates / never touches / permissions lists come from (template.yml of these templates, in order).
SOLUTION_META = {"discovery-only": [DISCOVERY], "everything": [SOLUTION, DISCOVERY]}

NEXT_CONNECT = [{"label": "Connect Abstract", "href": "#automate-connect-section"},
                {"label": "Send a test event", "href": "#automate-api-test"}]

NEXT_BY_MENU = {"discovery-only": [{"label": "Read the report", "href": "#discover-report"}], "content": []}

# ---------------------------------------------------------------------------------------------------- standalone steps
DP_WORKSPACE = {"id": "workspace", "label": "Workspace",
                "intro": "The Microsoft Sentinel workspace Abstract writes to: a new one, or one in this resource group.",
                "fields": ["createWorkspace", "workspaceName", *_when(OLD_WS, "existingWorkspaceLocation"),
                           *_when(NEW_WS, "workspaceRetentionDays", "workspaceSku", "enableSentinel"), "location"]}
DP_INGESTION = {"id": "ingestion", "label": "Data collection",
                "intro": "The endpoint, rule and table Abstract sends every event to.",
                "fields": ["customTableName", "dataCollectionEndpointName", "dataCollectionRuleName", "tableColumns",
                           "customTablePlan", "customTableRetentionDays", "enableDcrErrorLogs", "tagsByResource"]}
DP_ASIM = {"id": "asim", "label": "ASIM",
           "intro": "Optional routes into Microsoft's ASIM tables.",
           "fields": ["enableAsim", *_when({"enableAsim": True}, "asimSchemas", "excludeAsimFromAbstractTable")]}
DP_LAKE = {"id": "lake", "label": "Data lake",
           "intro": "An optional route of chosen event categories to a table on the Auxiliary (data lake) plan.",
           "fields": ["lakeTableName", "lakeCategories", "lakeRetentionDays"]}
DP_ACCESS = {"id": "access", "label": "Abstract app",
             "intro": "The app registration you created for Abstract. ARM cannot create one; create it first.",
             "fields": ["principalId", "grantMonitoringContributor"]}

ABS_ASIM = {**DP_ASIM, "fields": ["enableAsim", *_when({"enableAsim": True}, "asimSchemas")]}
ABS_INGESTION = {**DP_INGESTION, "fields": [*DP_INGESTION["fields"], "grantMonitoringContributor"]}
ABS_APP = {"id": "appreg", "label": "App registration",
           "intro": "A deployment script, running as your provisioning identity, creates the Abstract app and its secret.",
           "fields": ["managedIdentityResourceId", "keyVaultMode", *_when({"keyVaultMode": "Create"}, "keyVaultName"),
                      *_when({"keyVaultMode": "Existing"}, "existingKeyVaultResourceId"), "secretName",
                      "secretReaderObjectId", "secretValidityYears", "forceSecretRotation", "appDisplayName",
                      "azCliVersion"]}

CP_WORKSPACE = {"id": "workspace", "label": "Workspace",
                "intro": "The workspace that already runs Microsoft Sentinel and receives Abstract data.",
                "fields": ["workspace", "workspaceLocation", "customTableName"]}
CP_PLAYBOOKS = {"id": "automation", "label": "Playbooks",
                "intro": "The Abstract API settings the three playbooks use, and where the Abstract API key they read is "
                         "kept. Leave them empty to set them later.",
                "fields": ["abstractVendorAccountId", *API_KEY_FIELDS, "abstractBaseUrl", "lookbackHours"]}

DISC_WORKSPACE = {"id": "workspace", "label": "Workspace",
                  "intro": "The workspace to read. It can be in any resource group.",
                  "fields": ["workspaceName", "workspaceResourceGroup", "workspaceSubscriptionId"]}
DISC_SCAN = {"id": "scan", "label": "What to read",
             "intro": "The window the inventory reads, and what it leaves out of the output.",
             "fields": ["days", "skipRuleQueryText", "skipContentQueryText", "deviceDays", "profileTopTables"]}
DISC_OUTPUT = {"id": "output", "label": "Output",
               "intro": "Where the report goes and who can read it.",
               "fields": ["deployWorkbook", "grantDeployerBlobRead", "assignSubscriptionReader", "sendToAbstract",
                          *_when({"sendToAbstract": True}, "abstractSasUrl"), "storageAccountName"]}
DISC_RUN = {"id": "run", "label": "Run",
            "intro": "How the run itself behaves.",
            "fields": ["rbacWaitMinutes", "scriptRetention", "forceUpdateTag", "location", "tags"]}

PUSH_WORKSPACE = {"id": "workspace", "label": "Workspace",
                  "intro": "The workspace that runs Microsoft Sentinel, in this resource group.",
                  "fields": ["workspace", "workspace-location"]}

# The push package has no template.yml; these lists restate tools/sentinel_playbook/views/automate.py (push steps).
PUSH_META = {
    "creates": ["The Abstract push connector, its content and the lake table AbstractLake_CL, when the package is "
                "installed. Installing it sends nothing and creates no app.",
                "When someone selects Deploy on the connector page: an Entra app and client secret, a data collection "
                "endpoint if none exists, the data collection rule, the tables and the app's role on the rule."],
    "neverTouches": [],
    "permissions": [
        # Same resource kinds as the content pack, whose template.yml asks Contributor on the workspace's resource group.
        {"role": "Contributor", "where": "The workspace's resource group", "why": "Deployer: install the package."},
        {"role": "Application Developer", "where": "The Entra tenant",
         "why": "The person who selects Deploy on the connector page: create the app."},
        {"role": "Owner, or User Access Administrator", "where": "The workspace's resource group",
         "why": "The person who selects Deploy on the connector page: grant the app its role on the rule."},
    ],
}

STANDALONE = [
    {"id": "discovery", "label": "Discovery scan",
     "pitch": "A read-only inventory of any workspace in the subscription, written to a storage account you own.",
     "kind": "arm", "template": DISCOVERY, "steps": [DISC_WORKSPACE, DISC_SCAN, DISC_OUTPUT, DISC_RUN],
     "next": [{"label": "Read the report", "href": "#discover-report"}]},
    {"id": "dataplane-own-app", "label": "Data plane, your app",
     "pitch": "The workspace, endpoint, rule and table, with the role for an app registration you already created.",
     "kind": "arm", "template": DATAPLANE, "steps": [DP_WORKSPACE, DP_INGESTION, DP_ASIM, DP_LAKE, DP_ACCESS],
     "next": NEXT_CONNECT},
    {"id": "app-by-script", "label": "Data plane, app created by script",
     "pitch": "The data plane, plus a deployment script that creates the Abstract app and stores its secret in Key Vault.",
     "kind": "arm", "template": APP_BY_SCRIPT, "steps": [DP_WORKSPACE, ABS_INGESTION, ABS_ASIM, ABS_APP],
     "next": NEXT_CONNECT},
    # Not for customers: the build input of the solution's content (tools/sentinel-solution/build_content.py). It installs
    # the same content package id at an older version with older rules, so the builder never offers it ("public": False,
    # honoured by export.dashboard_data); forms.py still generates its form, and the tests still build the route.
    {"id": "content-pack", "label": "Content pack", "public": False,
     "pitch": "The Abstract connector tiles, parser, rules, workbooks and playbooks, into a workspace that already runs "
              "Microsoft Sentinel.",
     "kind": "arm", "template": CONTENT_PACK, "steps": [CP_WORKSPACE, CP_PLAYBOOKS], "next": []},
    {"id": "push-connector", "label": "Push connector (preview)",
     "pitch": "A Microsoft Sentinel data connector that builds the Azure side from its own page, app included.",
     "kind": "arm", "template": PUSH, "steps": [PUSH_WORKSPACE],
     "next": [{"label": "Connector steps", "href": "#automate-ccf"}]},
    {"id": "app-by-graph", "label": "Data plane, app created by Graph",
     "pitch": "The Abstract app created as you, with the Microsoft Graph Bicep extension, then the data plane. Command "
              "line only.",
     "kind": "cli", "template": APP_BY_GRAPH, "steps": [], "next": NEXT_CONNECT},
    {"id": "ingestion-api", "label": "Logs Ingestion API by hand",
     "pitch": "Build the endpoint, rule and table yourself and send with the API the Abstract destination uses.",
     "kind": "steps", "template": None, "steps": [],
     "next": [{"label": "The steps", "href": "#automate-api"}, {"label": "Send a test event", "href": "#automate-api-test"}]},
]

# A route with "public": False is built and tested like any other, but dashboard_data() leaves it out of the guide.
ROUTES = [
    *[{"id": m["id"], "group": "solution", "label": m["label"], "pitch": m["pitch"],
       "recommended": m.get("recommended", False), "kind": "arm", "template": SOLUTION, "fixed": m["fixed"],
       "steps": SOLUTION_STEPS[m["id"]], "meta": SOLUTION_META.get(m["id"], [SOLUTION]),
       "next": NEXT_BY_MENU.get(m["id"], NEXT_CONNECT)} for m in MENU],
    *[{"group": "standalone", "recommended": False, "fixed": {}, "meta": [r["template"]] if r["template"] else [], **r}
      for r in STANDALONE],
]
