"""Authored text of the Sentinel setup playbook: the quick start's facts and each chapter's framing.

Every fact here restates the template's README, its parameter descriptions or the content model; nothing is new.
Provenance stays in the model and in proof.json, never on the page.
"""
TITLE = "Abstract Security for Microsoft Sentinel"
SHORT = "Sentinel setup playbook"

WHAT = ("One Azure deployment prepares Microsoft Sentinel to receive your Abstract data in the tables Microsoft's own content reads, "
        "installs the Abstract content, and can register the app, install the Content hub solutions and create the Abstract destination for you.")

WHAT_SHORT = "Abstract sends your events to a Data Collection Rule through the Logs Ingestion API; the rule writes each one to the table Microsoft's content for that vendor reads."

FLOW = [("Your sources", ""), ("Abstract pipelines", "qa"), ("Logs Ingestion API", ""), ("Data Collection Rule", "qc"), ("Sentinel tables", "")]

# party, what it needs, who provides it
NEED = [
    ("Azure", "A subscription and one resource group. Owner on the resource group, or Contributor with User Access Administrator, so the deployment can grant the Abstract app its one role. With Discovery on, it also grants Reader on the subscription, so you need Owner or User Access Administrator there, or clear that setting.",
     "Your Azure administrator"),
    ("Microsoft Sentinel", "A Log Analytics workspace with Microsoft Sentinel in that resource group. The template creates one, or uses the one you name.",
     "The template, or your Sentinel administrator"),
    ("Microsoft Entra ID", "One app registration that Abstract signs in as, with a client secret. The template registers it when you choose that, or you register it yourself.",
     "The template, or an Application Administrator"),
    ("Abstract", "The Azure Sentinel Destination integration, and your sources already collected in Abstract. To have the template create the destination: an Abstract API key and your vendor account ID.",
     "Your Abstract administrator"),
    ("Each vendor", "Nothing new on the vendor side. For the vendor tables that rebuild Microsoft's row from the original record, Store Raw Events is On for that source in Abstract.",
     "Your Abstract administrator"),
    ("Microsoft Content hub", "The Microsoft solution for each vendor whose table you fill, so its rules, workbooks and parsers read Abstract's rows. The template installs them when you choose that.",
     "The template, or your Sentinel administrator"),
]

ROLES = [
    ("Owner, or Contributor with User Access Administrator", "The resource group", "You, to deploy: create the resources and grant the Abstract app its role on the Data Collection Rule. With Discovery on, the deployment also grants Reader on the subscription: you need Owner or User Access Administrator there, or clear that setting."),
    ("Monitoring Metrics Publisher", "The Data Collection Rule only", "The Abstract app. Monitoring Metrics Publisher on this rule is the only role this deployment gives the app. Its only data actions are Metrics/Write and Telemetry/Write; it has no action to read log data or change the rule. The deployment grants it."),
    ("Rights to register an app", "The Entra tenant", "You, when you register the Abstract app yourself."),
    ("Microsoft Graph Application.ReadWrite.All, granted once", "The Entra tenant", "Only when the template registers the app: the managed identity its script runs as. Remove the permission after onboarding."),
    ("Microsoft Sentinel Contributor", "The resource group", "Only when the template installs Content hub solutions: an identity the deployment creates. The deployment grants it."),
    ("Key Vault Secrets User", "The API key secret and the client secret", "Only when the template creates the Abstract destinations: an identity the deployment creates. The deployment grants it on those two secrets only."),
    ("Microsoft Sentinel Automation Contributor", "The resource group, for Azure Security Insights", "Only when the playbook automation rules are installed. Grant it about ten minutes before the deployment."),
    ("Key Vault Secrets User and Microsoft Sentinel Responder", "The API key secret and the workspace", "Each playbook's managed identity, only when the playbooks are installed. The deployment grants Microsoft Sentinel Responder whenever it installs the playbooks, and Key Vault Secrets User only when it stores the key."),
]

COUNTS = [("1", "deployment, run again to change a choice"), ("1", "Data Collection Endpoint"), ("1", "Data Collection Rule, plus one per lane family you split off"),
          ("1", "custom table, AbstractEventLogs_CL"), ("6", "analytics rules, installed off"), ("2", "workbooks, with 4 hunting queries")]

ADDED = [
    "A Data Collection Endpoint (abstract-dce) and a Data Collection Rule (abstract-dcr) that Abstract sends to.",
    "The custom table AbstractEventLogs_CL, and the vendor tables your choices write (OktaV2_CL, CrowdStrikeHostsV2_CL, the three Cisco Umbrella tables): created if missing. Every run also sets those tables' columns to the template's schema.",
    "Monitoring Metrics Publisher for the Abstract app, on the rule only.",
    "A diagnostic setting that sends the rule's ingestion errors to DCRLogErrors.",
    "The content package Abstract Security for Microsoft Sentinel: a data connector tile, the ASim_AbstractEvent parser, six analytics rules (off), four hunting queries and two workbooks.",
    "Installed by default unless you clear it: the three playbooks (Logic Apps with a Sentinel connection) and the tag-and-prioritise automation rule (off).",
    "Only if you choose them: a Key Vault for the Abstract API key, the app registration, the Content hub solutions, the Abstract destinations and the discovery inventory.",
]
KEPT = [
    "Your analytics rules, automation rules, hunting queries, workbooks, playbooks and parsers. With Install the Content hub solutions on, a selected vendor's solution installed at an older version is reinstalled at Content hub's current version.",
    "The pricing tier, retention, daily cap, access mode and network settings of an existing workspace.",
    "Every other table. Microsoft's ASIM tables, AWSCloudTrail, CommonSecurityLog and Syslog only gain rows when you choose those routes.",
    "Every other Data Collection Rule, Data Collection Endpoint and diagnostic setting.",
    "Microsoft's own data connectors: none is connected, so Microsoft's collection for a vendor stays off.",
    "Your routes in Abstract. The template can create destinations; you connect the sources.",
]

# method id, name, best for, what you need, how to undo
WAYS = [
    ("template-portal", "Deploy to Azure form", "Most teams. Every choice is a labelled field with its own help, and nothing is installed on your machine.",
     "A browser and the rights above.", "Delete the rule, the endpoint and the content it created. Delete the resource group only when it holds nothing else. Also delete the Entra app the template registered and the Abstract destinations it created. A deleted Key Vault keeps its name for 7 days."),
    ("template-cli", "ARM template with the Azure CLI", "Repeatable deployments from a shell or a pipeline, with a parameters file you keep.",
     "Azure CLI 2.60 or later, or Cloud Shell.", "The same as the form."),
    ("template-powershell", "ARM template with Azure PowerShell", "Teams that run Azure from PowerShell.",
     "The Az module, or Cloud Shell.", "The same as the form."),
    ("bicep", "Bicep source", "Teams that keep infrastructure as Bicep and want to read or extend the source.",
     "Azure CLI with Bicep, and a clone of the template repository.", "The same as the form."),
    ("manual-portal", "By hand in the Azure portal", "Understanding every resource, or environments where template deployments are not allowed.",
     "A browser.", "Delete each resource you created."),
    ("manual-cli", "By hand with the Azure CLI", "Building one resource at a time from a shell.", "Azure CLI 2.60 or later.", "Delete each resource you created."),
    ("manual-powershell", "By hand with Azure PowerShell", "Building one resource at a time from PowerShell.", "The Az module.", "Delete each resource you created."),
]
RECOMMEND = ("Use the ARM template, through the Deploy to Azure form. It is the complete deployment: one run builds the Azure side, the vendor tables and the content, "
             "counts each rule's dataflows before it changes anything, and can also register the app, install the Content hub solutions and create the Abstract destination. "
             "Running it again with other choices is how you change anything later.")

ONE_PATH = ("One path per data set, never both. When Abstract fills a vendor's table, install that vendor's Microsoft solution for its rules, workbooks and parsers, "
            "and leave the solution's own data connector disconnected. Connect it as well and every event arrives twice.")

MS_PAGES = [
    ("Logs Ingestion API in Azure Monitor", "https://learn.microsoft.com/en-us/azure/azure-monitor/logs/logs-ingestion-api-overview"),
    ("Data collection rules in Azure Monitor", "https://learn.microsoft.com/en-us/azure/azure-monitor/essentials/data-collection-rule-overview"),
    ("Data collection transformations", "https://learn.microsoft.com/en-us/azure/azure-monitor/essentials/data-collection-transformations"),
    ("Microsoft Sentinel Content hub", "https://learn.microsoft.com/en-us/azure/sentinel/sentinel-solutions-deploy"),
    ("Advanced Security Information Model (ASIM)", "https://learn.microsoft.com/en-us/azure/sentinel/normalization"),
    ("Log Analytics table plans", "https://learn.microsoft.com/en-us/azure/azure-monitor/logs/data-platform-logs#table-plans"),
    ("Deploy resources with ARM templates and the portal", "https://learn.microsoft.com/en-us/azure/azure-resource-manager/templates/deploy-portal"),
    ("Preview changes with what-if", "https://learn.microsoft.com/en-us/azure/azure-resource-manager/templates/deploy-what-if"),
]

KEEP_CURRENT = [
    "The health analytics rules Data stopped arriving, New source seen and Ingestion errors watch the feed once you turn them on.",
    "The data connector tile Abstract Security (Security Data Pipeline) shows whether Abstract rows are arriving.",
    "To change a choice, deploy again with the same deployment name and the new values. Keep the rule's name, so it keeps its ID and Abstract keeps sending.",
    "A redeploy deletes no Azure resource. Remove a family rule or a playbook you no longer want by hand. What a rerun writes again is listed under Scenarios, in chapter 01.",
]

DONE_WHEN = [
    "The deployment reports Succeeded and its outputs list the endpoint, the rule ID and the stream.",
    "Abstract shows the Azure Sentinel Destination after Validate passes, with your sources routed to it.",
    "Each table you chose returns Abstract rows, and DCRLogErrors returns none.",
]

# id, number, stage (plan|build|route|prove), tab label, title words [(text, highlighted)], lede
CHAPTERS = [
    ("arm", "01", "build", "Deploy with ARM", [("Deploy with the", False), ("ARM template", True)],
     "The Deploy to Azure form tab by tab with every field, the same deployment from the Azure CLI, PowerShell and Bicep, the three things the template can do for you, and everything it creates."),
    ("sources", "02", "plan", "Sources and tables", [("Sources and", False), ("tables", True)],
     "Every vendor option, the Microsoft table it fills, its lane family and the Content hub solution that reads it."),
    ("ingestion", "03", "plan", "Ingestion and storage", [("Ingestion and", False), ("storage", True)],
     "Storing each event once, Microsoft's ASIM tables, the data lake and table plans, lane families and the limit of 20 dataflows a rule."),
    ("content", "04", "build", "Content", [("The Abstract", False), ("content", True)],
     "The parser, analytics rules, workbooks, hunting queries, the data connector tile, the playbooks and the one API key they share."),
    ("connect", "05", "route", "Connect Abstract", [("Connect", False), ("Abstract", True)],
     "The settings file with where each value is in the portal, the destination three ways, and the routes."),
    ("verify", "06", "prove", "Verify", [("Check it", False), ("worked", True)],
     "One query for each table you chose, and the error table that shows rows Azure refused."),
    ("byhand", "07", "build", "By hand", [("Build it", False), ("by hand", True)],
     "Every component created one at a time, in the Azure portal, with the Azure CLI or with Azure PowerShell."),
    ("reference", "08", "prove", "Reference", [("Files and", False), ("settings", True)],
     "Every file in this guide with what it is and where it goes, and every setting of the template."),
]
STAGE_COLOR = {"plan": "var(--amber)", "build": "var(--pink)", "route": "var(--teal)", "prove": "var(--blue)"}
STAGE_NAME = {"plan": "Plan", "build": "Build", "route": "Route", "prove": "Prove"}

FIRST_DEPLOY = ("A route into one of Microsoft Sentinel's own tables (CommonSecurityLog, the ASIM tables) needs that table to exist, and Microsoft Sentinel creates "
                "them shortly after it is switched on. On a new workspace, deploy, then deploy again with the same inputs once the tables exist: in the portal, open the "
                "deployment and select Redeploy. A rerun with the same inputs succeeds: the rule keeps its ID and the app script reuses its own app. "
                "With keyVaultMode Create or Existing it writes a new version of the key. If the first run reports InvalidOutputTable, that is this case.")

OPTINS_NOTE = ("With all three on, a deployment (run twice on a new workspace, as the last part of this chapter describes) registers the app, installs the solutions "
               "and creates the destinations, one for each rule. The identity that registers the app must exist first.")

PARSER = ("A workspace function that reads Abstract's events in the ASIM shape. Three of the four hunting queries and the Abstract workbook use it; the analytics rules "
          "and the query Sources stored only in the Abstract table read the tables directly. Install it before the hunting queries and the workbook.")

RAW_NOT_NEEDED = {
    "asim-dhcp": "Maps from the parsed Abstract fields. Store Raw Events is not needed (DHCP uses the raw line only when message is empty).",
    "asim-user-management": "Maps from the parsed Abstract fields. Store Raw Events is not needed, except for Oracle events, whose additional details it reads from the original record.",
}
RERUN = [
    "each rule's stream, destinations and dataflows;",
    "the endpoint's settings (public network access Enabled);",
    "the columns of the tables it creates;",
    "the template's own analytics rules, hunting queries and workbooks (edits to them are replaced) and the Abstract rules' on or off state;",
    "with keyVaultMode Create or Existing, a new version of the API key secret;",
    "with keyVaultMode Create, and with appMode CreateWithScript and its default appKeyVaultMode Create, that vault's network settings back to open;",
    "with createAbstractDestination, the setting updates a destination of the same name in place and keeps its active state.",
]

OUTPUT_EXTRA = {
    "abstractApiKeySecretUri": "The Key Vault secret that holds the Abstract API key, for other automation to reuse.",
    "abstractAppClientId": "Client ID in the Abstract destination, when the template registered the app.",
    "abstractAppPrincipalId": "The service principal that holds Monitoring Metrics Publisher on each rule.",
    "abstractClientSecretUri": "The Key Vault secret that holds the app's client secret. The value itself is never an output.",
    "contentHubSolutions": "Each Content hub solution the deployment installed, with its version and status.",
    "contentHubSkippedLanes": "Vendors you selected that have no recorded Content hub solution.",
    "abstractDestinations": "Each Abstract destination the deployment created or updated: name, configuration ID and rule.",
    "abstractDestination": "tenant_id, data_collection_endpoint, data_collection_rule_id and log_stream_name, plus client_id when the template registered the app or you gave abstractClientId.",
    "abstractCommands": "The two script commands for this deployment: one writes the settings file, one creates the destination.",
}

INGESTION_INTRO = {
    "store-once": ("Store each event once", "With Store each event once on and Keep each vendor event in its vendor table only on (the default), AbstractEventLogs_CL keeps only "
                   "what no other route on the main rule took. A family rule keeps only what its vendor routes select."),
    "asim": ("Microsoft's ASIM tables", "With ASIM on, each event that maps to a schema is written to that schema's ASim table, where Microsoft's normalised content reads it. "
             "Choose all schemas or the ones you use."),
    "families": ("Lane families and the 20-dataflow limit", "Azure allows 20 dataflows in one Data Collection Rule. The main rule uses one for the catch-all, one for each ASIM schema, "
                 "one for the lake and one for each vendor lane that stays on it. A lane family moved to its own rule frees that room: the rule is named abstract-dcr-<family>. "
                 "The template counts each rule before it changes anything and stops when a rule would pass 20."),
    "destinations": ("One destination per rule", "Abstract sends to a rule through one Azure Sentinel Destination. The main rule is one destination; each lane family rule is one more, "
                     "with the same app, endpoint and stream and its own rule ID. Send each source to one rule only."),
}

# ---------------------------------------------------------------------------------------------------------------------
# Scenarios: what happens to what you already have. Each answer restates the template's code (main.bicep and its
# modules), its README (Never touches, Prerequisites) or a recorded deployment; none is a new measurement.
# (id, title, the short answer, the points)
# ---------------------------------------------------------------------------------------------------------------------
SCENARIOS = [
    ("workspace", "A new workspace, or one that already runs Microsoft Sentinel",
     "The template creates a workspace with Microsoft Sentinel, or adds Abstract to the one you name.",
     ["New: leave createWorkspace on. The template creates the workspace, switches Microsoft Sentinel on and names the workspace itself unless you set workspaceName.",
      "Existing: set createWorkspace to false and workspaceName to the workspace. It must be in the resource group you deploy to and already run Microsoft Sentinel. When it is in another region than the resource group, set existingWorkspaceLocation to its region: the endpoint and the rule are created there.",
      "An existing workspace keeps its pricing tier, retention, daily cap, access mode, network settings and workspace transformation rule. The template does not set them.",
      "On a new workspace, deploy, then redeploy once Microsoft Sentinel has created its own tables."]),
    ("own-content", "You already have your own rules, workbooks, hunting queries or playbooks",
     "The template installs and updates only its own content, under its own fixed names. Yours is not changed.",
     ["Its own content: the package Abstract Security for Microsoft Sentinel, the six Abstract analytics rules, the four Abstract hunting queries, the two workbooks, the three Abstract playbooks and the Abstract automation rules.",
      "Every deployment sets each of the six Abstract analytics rules on or off from enabledAnalyticsRules, and the Abstract automation rules from enableAutomationRules. An Abstract rule you switched on in Microsoft Sentinel and left out of the parameter is switched off again by the next deployment.",
      "To keep your choice, put it in the parameters file: list the rule in enabledAnalyticsRules, and set enableAutomationRules. On the form, tick the same rules on the Content tab each time.",
      "With Discovery on, it reads your rules, functions and hunting queries, with their KQL unless you leave it out, into the report. With Install the Content hub solutions on, a selected vendor's solution installed at an older version is reinstalled."]),
    ("edited", "You edited one of the template's own rules or workbooks",
     "A redeploy writes the template's definition of that item again, so the edit is replaced.",
     ["The template deploys each of its rules and workbooks under a fixed name, so the next deployment sets the item back to the template's definition.",
      "To keep a change, save your version under another name (duplicate the rule, or Save as for the workbook) and leave the template's item off, or clear that kind of content on the Content tab (Analytics rules, Hunting queries, or the workbook's switch). The analytics-rules switch covers all six rules."]),
    ("same-names", "You already have a rule, endpoint or table with the same name",
     "The template takes over a resource that has the name it uses. Give its resources other names to avoid that.",
     ["A Data Collection Rule named abstract-dcr: its stream declarations, destinations and dataflows are replaced with the template's. A Data Collection Endpoint named abstract-dce is updated in place, with public network access set to Enabled. Set dataCollectionRuleName and dataCollectionEndpointName to other names when those names are yours.",
      "A table named AbstractEventLogs_CL, or one of the vendor tables the template creates: every run sets its columns to the template's schema.",
      "A family rule, abstract-dcr-<family>: the form (on the Vendor tables tab) and deploy.sh stop when a rule of that name exists without the two tags the template gives its own family rules. A deployment run another way has no such check, so look in Monitor, Data Collection Rules first."]),
    ("vendors", "You add, remove or move a vendor later",
     "Redeploy with the new choice. The main rule keeps its ID, so its destination in Abstract stays as it is.",
     ["Add a vendor: add it to nativeVendors and redeploy with the same rule name. Its route is added to the rule. In Abstract, set Store Raw Events to On for that source when its vendor table needs it; no destination changes, unless the vendor runs only on a family rule.",
      "Remove a vendor on the main rule: take it out of nativeVendors and redeploy. Its route leaves the rule, and its events land in AbstractEventLogs_CL, or in the table of the next vendor or ASIM route that selects them. A table the template created for it stays, with its data.",
      "Remove a vendor on a family rule: first route its sources to the main destination, because the family rule drops what its routes no longer select. If it was the family's last vendor, the family rule stays as it was, with its old routes, until you delete it.",
      "Move a family to its own rule: add the family to laneFamilies and redeploy. Its vendors' routes leave the main rule and a new rule, abstract-dcr-<family>, holds them. In Abstract, create a destination for the new rule and move those vendors' routes to it.",
      "Take a family back: remove it from laneFamilies and redeploy. Its routes return to the main rule. The family rule and its role assignment stay until you delete them; in Abstract, move the routes back to the main destination first, then delete the family destination and the rule."]),
    ("ms-connector", "A Microsoft connector already collects the same vendor",
     "One path per data set, never both.",
     ["Abstract and Microsoft's connector would both write the vendor's table, and every event would arrive twice. Choose one path for each vendor: disconnect Microsoft's connector for a vendor Abstract sends, or leave that vendor out of nativeVendors.",
      "Installing the vendor's Content hub solution adds its connector page, analytics rule and workbook templates, hunting queries and parsers, and switches no collection on. A solution already installed at an older version is reinstalled at the current one."]),
    ("several", "More than one workspace, region or subscription",
     "One deployment for each workspace.",
     ["The workspace has to be in the resource group you deploy to, so deploy once in each workspace's resource group and subscription.",
      "The endpoint and the rule are created in the workspace's region.",
      "Each deployment has its own rule, so each needs its own destination in Abstract. Two workspaces in one resource group need different dataCollectionEndpointName and dataCollectionRuleName values, and a deployment name of their own."]),
    ("rerun", "You run the same deployment again",
     "A rerun with the same inputs succeeds and keeps the rule's ID.",
     ["The rule keeps its ID, so Abstract keeps sending. When the template registered the app, its script finds and reuses that app.",
      "@@RERUN@@",
      "It deletes no Azure resource. Remove a family rule or a playbook you no longer want by hand."]),
]
SCENARIO_LINE = "Already have a workspace, rules of your own, or a rule with the same name? See what the deployment does in each case."

# ---------------------------------------------------------------------------------------------------------------------
# How many Abstract destinations
# ---------------------------------------------------------------------------------------------------------------------
DEST_RULE = ("One Abstract Azure Sentinel Destination for each Data Collection Rule. With no family rule, one destination is enough. "
             "Each family rule needs its own: the same app, endpoint and stream name (Custom-AbstractEventLogs_CL), and its own rule ID.")
DEST_ROUTE = ("Route each source to exactly one destination: the one whose rule holds its vendor table. A source sent to the main rule and to a family rule "
              "is stored twice, and a family rule drops any event its vendor routes do not select.")
DEST_NAMES = ("Name them as the template does: a base name for the main rule's destination, and the base name with the family for each family rule's "
              "(sentinel-prod, sentinel-prod-endpoint). The template's default base name is sentinel-<workspace name>.")
DEST_VALUES = ("The settings script writes one set of six rows for each rule, so each destination's values come from its own rows. In the deployment's outputs, "
               "abstractDestination holds the main rule's values and laneDataCollectionRules holds each family rule's.")
DEST_WHEN = [
    "Azure allows 20 dataflows in one rule. The template counts each rule before it changes anything and stops when a rule would pass 20, so move a family to its own rule when the main rule is near 20.",
    "Azure allows 15,360 characters in one transformation. That limit is checked when the template is built, with every vendor on; it is not counted at deployment.",
    "Microsoft's limits for the Logs Ingestion API apply to each rule: 2 GB a minute and 12,000 requests a minute for one Data Collection Rule, and 1 MB for one call. A family with heavy volume on its own rule has those limits to itself.",
    "Some vendors run only on a family rule ({family_only}). Choose their family under Lane families as well, or the deployment stops.",
]
MS_LIMITS = ("Azure Monitor service limits", "https://learn.microsoft.com/en-us/azure/azure-monitor/fundamentals/service-limits")

# Form fields whose own help is a validation message or names internals: the page's text for them, from the template's code.
FIELD_TEXT = {
    "workspaceMode": {"consequence": "With Use existing, Abstract's tables and content are added to the workspace, and the vendor tables you select (OktaV2_CL, CrowdStrikeHostsV2_CL, the Cisco Umbrella tables) get the template's columns even if they exist. Nothing else in it changes. It must be in the resource group chosen above."},
    "sp": {"what": "Picks the app registration Abstract signs in as, or registers a new one, and passes its service principal Object ID to the deployment.",
           "when": "you registered the app yourself: select Change selection and pick it by its name.",
           "consequence": "The selector also asks for a credential. The deployment does not read or store it; with no app picked, the role is not granted and Abstract cannot send until you grant it."},
}

SCENARIOS = [(a, b, c, ["A rerun writes these again: " + " ".join(RERUN) + " Once a vault exists, rerun with Existing." if x == "@@RERUN@@" else x for x in d]) for a, b, c, d in SCENARIOS]
