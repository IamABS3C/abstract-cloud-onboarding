"""Authored text of the Sentinel setup playbook: the method cards, the upfront facts the Reference holds, and the framing of each block.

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
    ("Azure", "A subscription and one resource group. Owner on the resource group, or Contributor with User Access Administrator, so the deployment can grant the Abstract app its one role.",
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
    ("Owner, or Contributor with User Access Administrator", "The resource group", "You, to deploy: create the resources and grant the Abstract app its role on the Data Collection Rule."),
    ("Monitoring Metrics Publisher", "The Data Collection Rule", "The Abstract app. The deployment gives the app this one role, on the rule and nowhere else. It lets the app send data (Metrics/Write and Telemetry/Write). It has no action to read log data or change the rule."),
    ("Rights to register an app", "The Entra tenant", "You, when you register the Abstract app yourself."),
    ("Microsoft Graph Application.ReadWrite.All, granted once", "The Entra tenant", "When the template registers the app: the managed identity its script runs as. Remove the permission after onboarding."),
    ("Microsoft Sentinel Contributor", "The resource group", "When the template installs Content hub solutions: an identity the deployment creates. The deployment grants it."),
    ("Key Vault Secrets User", "The API key secret and the client secret", "When the template creates the Abstract destinations: an identity the deployment creates. The deployment grants it on those two secrets and nothing else."),
    ("Microsoft Sentinel Automation Contributor", "The resource group, for Azure Security Insights", "Microsoft Sentinel, so it can start a playbook from an automation rule or when you run one on an incident. The form can grant it (Playbooks tab). Without it, the form leaves out the two playbook automation rules and says so. From a command line or the installer, the deployment ends Failed: the one part that fails is abstract-sentinel-playbook-automation, and everything else, the playbooks included, is created. Grant the role and deploy again, or deploy again with deployPlaybookAutomationRules set to false. Without it, running a playbook by hand stops with 'Missing required permissions for Microsoft Sentinel on the playbook resource'. A new grant takes about ten minutes to apply."),
    ("Key Vault Secrets User and Microsoft Sentinel Responder", "The API key secret and the workspace", "Each playbook's managed identity, when the playbooks are installed. The deployment grants Microsoft Sentinel Responder with the playbooks, and Key Vault Secrets User when it stores the key."),
    ("Azure Resource Manager for template deployment (a vault setting)", "The Key Vault that holds the Abstract API key", "When the deployment stores the key: the playbooks' Abstract connections take it through a Key Vault reference. A vault the deployment creates has it on; turn it on for an existing vault: Key vault › Settings › Access configuration."),
]

COUNTS = [("1", "deployment, run again to change a choice"), ("1", "Data Collection Endpoint"), ("1", "Data Collection Rule, plus one per lane family you split off"),
          ("1", "custom table, AbstractEventLogs_CL"), ("6", "analytics rules, installed off"), ("4", "workbooks, linked to each other, and 4 hunting queries")]

ADDED = [
    "A Data Collection Endpoint (abstract-dce) and a Data Collection Rule (abstract-dcr) that Abstract sends to.",
    "The custom table AbstractEventLogs_CL, and the vendor tables your choices write (OktaV2_CL, CrowdStrikeHostsV2_CL, the three Cisco Umbrella tables): created if missing. Every run also sets those tables' columns to the template's schema.",
    "Monitoring Metrics Publisher for the Abstract app, on the rule and nowhere else.",
    "A diagnostic setting that sends the rule's ingestion errors to DCRLogErrors.",
    "The content package Abstract Security for Microsoft Sentinel: a data connector tile, the ASim_AbstractEvent parser, six analytics rules (off), four hunting queries and four workbooks, linked to each other: Operations, Detection & Response, Cost & Value, and Discovery & Assessment.",
    "Installed by default unless you clear it: the three playbooks, Abstract Security - Enrich Incident (Logic App Abstract-Enrich-Incident), Abstract Security - ASTRO Verdict (Logic App Abstract-Verdict) and Abstract Security - Tune at Source (Logic App Abstract-Tune-At-Source), each with a Sentinel connection, and the automation rule Abstract Security - Label Abstract incidents (off).",
    "If you choose them: a Key Vault for the Abstract API key, the app registration, the Content hub solutions, and the Abstract destinations.",
]
KEPT = [
    "Your analytics rules, automation rules, hunting queries, workbooks, playbooks and parsers. With Install the Content hub solutions on, a selected vendor's solution installed at an older version is reinstalled at Content hub's current version.",
    "The pricing tier, retention, daily cap, access mode and network settings of an existing workspace.",
    "Every other table. Microsoft's ASIM tables, AWSCloudTrail, CommonSecurityLog and Syslog gain rows when you choose those routes, and their columns stay as they are.",
    "Every other Data Collection Rule, Data Collection Endpoint and diagnostic setting.",
    "Microsoft's own data connectors: none is connected, so Microsoft's collection for a vendor stays off.",
    "Your routes in Abstract. The template can create destinations; you connect the sources.",
]

# The four ways to set it up, one card each: method id, name, what it is for, what you need, how to undo.
# The model keeps nine method ids; the page shows four. The installer card shows its Bash and PowerShell starts as two tabs
# (menu-cli, menu-powershell); the infrastructure-as-code card shows the Azure CLI and Azure PowerShell commands as two
# tabs (template-cli, template-powershell) and points to the Bicep source.
WAYS = [
    ("template-portal", "Deploy to Azure form", "Most teams. A portal form with its own help on every field, and nothing to install on your machine.",
     "A browser and the rights above.", "Delete the rule, the endpoint and the content it created. Delete the resource group when it holds nothing else. Also delete the Entra app the template registered and the Abstract destinations it created. A deleted Key Vault keeps its name for 7 days."),
    ("menu-cli", "Guided installer (abstract-sentinel)", "One line in Azure Cloud Shell, PowerShell or Bash, starts a menu that asks each question with a default, previews every change and checks the result.",
     "Azure Cloud Shell, or PowerShell 7 or Bash signed in to Azure. The Bash start installs PowerShell 7 for you when it is missing.",
     "Remove items, on the main menu, takes out what the tool created, after a preview."),
    ("template-cli", "Infrastructure as code", "Pipelines and repeatable runs: the ARM template, or its Bicep source, with a parameters file you keep.",
     "The Azure CLI 2.60 or later, or the Az PowerShell module. Cloud Shell has both.", "The same as the form."),
    ("manual-portal", "By hand in the portal", "Teams that must click through each resource, or where template deployments are not allowed.",
     "A browser.", "Delete each resource you created."),
]
# The earlier menu scripts are hand-offs to abstract-sentinel now; named once, in the Reference, for people with old links.
OLD_NAMES_LEAD = ("The earlier menu scripts still work for anyone with an old link or a saved command: each one installs abstract-sentinel when it is "
                  "missing and hands every option it took over to it.")
OLD_NAMES = [
    ("abstract-sentinel-menu.sh", "Starts abstract-sentinel from Bash."),
    ("abstract-sentinel-menu.ps1", "Starts abstract-sentinel from PowerShell."),
]
OLD_LINKS = ("A link to the earlier Azure CLI, Azure PowerShell or Bicep sections opens Infrastructure as code; a link to the by-hand Azure CLI "
             "or Azure PowerShell sections opens By hand in the portal; a link to either menu opens the Guided installer.")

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
    "The data connector tile Abstract Security shows whether Abstract rows are arriving.",
    "To change a choice, deploy again with the same deployment name and the new values. Keep the rule's name, so it keeps its ID and Abstract keeps sending.",
    "To update, remove an item or uninstall, see Update, change or remove in the Reference. It says what each one keeps.",
]

DONE_WHEN = [
    "The deployment reports Succeeded and its outputs list the endpoint, the rule ID and the stream.",
    "Abstract shows the Azure Sentinel Destination after Validate passes, with your sources routed to it.",
    "Each table you chose returns Abstract rows, and DCRLogErrors returns none.",
]

# The method cards at the top of the page: method id, the #hash that opens it, the card title, its one line.
_BEST = {w[0]: w[2] for w in WAYS}   # each card's line is what that way is for, as the methods table says it
CARDS = [
    ("template-portal", "form", "Deploy to Azure form", _BEST["template-portal"]),
    ("menu-cli", "installer", "Guided installer (abstract-sentinel)", _BEST["menu-cli"]),
    ("template-cli", "iac", "Infrastructure as code", _BEST["template-cli"]),
    ("manual-portal", "by-hand", "By hand in the portal", _BEST["manual-portal"]),
]
# A method or a #link of the earlier nine-card page opens the card that now holds its steps.
OLD_METHODS = {"template-powershell": "template-cli", "bicep": "template-cli", "manual-cli": "manual-portal",
               "manual-powershell": "manual-portal", "menu-powershell": "menu-cli"}
OLD_HASHES = {"azure-cli": "template-cli", "bicep": "template-cli", "powershell": "template-cli", "by-hand-portal": "manual-portal",
              "by-hand-cli": "manual-portal", "by-hand-powershell": "manual-portal", "menu-cli": "menu-cli", "menu-powershell": "menu-cli"}
# The three template switches under Options: answer key, its On value, the words on the page.
EXTRAS = [("appMode", "CreateWithScript", "Register the Abstract app"), ("installContentHub", True, "Install the Content hub solutions"),
          ("createDestination", True, "Create the Abstract destinations")]

FIRST_DEPLOY = ("A route into one of Microsoft Sentinel's own tables (CommonSecurityLog, SecurityEvent, Syslog, the ASIM tables) needs that table to exist, and "
                "Microsoft Sentinel creates them shortly after it is switched on. On a workspace the deployment creates, it waits for them: a "
                "deployment script asks Azure to accept a temporary Data Collection Rule that writes to exactly those tables, retries until Azure does (up to 20 "
                "minutes), deletes it, and then creates the rules. One run is enough. If it still stops with InvalidOutputTable, deploy again with the same values. A rerun with the same inputs succeeds: the rule keeps its ID and the app "
                "script reuses its own app. With keyVaultMode Create or Existing it writes a new version of the key.")

OPTINS_NOTE = ("With all three on, one deployment registers the app, installs the solutions "
               "and creates the destinations, one for each rule. Create the identity that registers the app before you deploy.")

PARSER = ("A workspace function that reads Abstract's events in the ASIM shape. Three of the four hunting queries and two of the workbooks, Operations and Detection & Response, use it; the analytics rules "
          "and the query Sources stored only in the Abstract table read the tables directly. Install it before the hunting queries and the workbooks.")

RAW_NOT_NEEDED = {
    "asim-dhcp": "Maps from the parsed Abstract fields. Store Raw Events is not needed (DHCP uses the raw line when message is empty).",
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
    "store-once": ("Store each event once", "With the fallback table at When no other table takes the event, AbstractEventLogs_CL keeps "
                   "what no other route on the main rule took, so each event is stored once. A family rule keeps what its vendor routes select and drops the rest."),
    "asim": ("Microsoft's ASIM tables", "With ASIM on, each event that maps to a schema is written to that schema's ASim table, where Microsoft's normalised content reads it. "
             "Choose all schemas or the ones you use."),
    "families": ("Lane families and the 20-dataflow limit", "Azure allows 20 dataflows in one Data Collection Rule. The main rule uses one for the catch-all, one for each ASIM schema, "
                 "one for the lake and one for each vendor lane that stays on it. A lane family moved to its own rule frees that room: the rule is named abstract-dcr-<family>. "
                 "The template counts each rule before it changes anything and stops when a rule would pass 20."),
    "destinations": ("One destination per rule", "Abstract sends to a rule through one Azure Sentinel Destination. The main rule is one destination; each lane family rule is one more, "
                     "with the same app, endpoint and stream and its own rule ID. Send each source to one rule, not to two."),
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
      "One deployment is enough on a new workspace: it waits until Microsoft Sentinel has created its own tables."]),
    ("own-content", "You already have your own rules, workbooks, hunting queries or playbooks",
     "The template installs and updates its own content, under its own fixed names. Yours is not changed.",
     ["Its own content: the package Abstract Security for Microsoft Sentinel, the six Abstract analytics rules, the four Abstract hunting queries, the four Abstract workbooks, the three Abstract playbooks and the Abstract automation rules.",
      "Every deployment sets each of the six Abstract analytics rules on or off from enabledAnalyticsRules, and the Abstract automation rules from enableAutomationRules. An Abstract rule you switched on in Microsoft Sentinel and left out of the parameter is switched off again by the next deployment.",
      "To keep your choice, put it in the parameters file: list the rule in enabledAnalyticsRules, and set enableAutomationRules. On the form, tick the same rules on the Content tab each time.",
      "With Install the Content hub solutions on, a selected vendor's solution installed at an older version is reinstalled."]),
    ("edited", "You edited one of the template's own rules or workbooks",
     "A redeploy writes the template's definition of that item again, so the edit is replaced.",
     ["The template deploys each of its rules and workbooks under a fixed name, so the next deployment sets the item back to the template's definition.",
      "To keep a change, save your version under another name (duplicate the rule, or Save as for the workbook) and leave the template's item off, or clear that kind of content on the Content tab (Analytics rules, Hunting queries or Workbooks). The analytics-rules switch covers all six rules."]),
    ("same-names", "You already have a rule, endpoint or table with the same name",
     "The template takes over a resource that has the name it uses. Give its resources other names to avoid that.",
     ["A Data Collection Rule named abstract-dcr: its stream declarations, destinations and dataflows are replaced with the template's. A Data Collection Endpoint named abstract-dce is updated in place, with public network access set to Enabled. Set dataCollectionRuleName and dataCollectionEndpointName to other names when those names are yours.",
      "A table named AbstractEventLogs_CL, or one of the vendor tables the template creates: every run sets its columns to the template's schema.",
      "A family rule, abstract-dcr-<family>: the form (on the Vendor tables tab) and deploy.sh stop when a rule of that name exists without the two tags the template gives its own family rules. A deployment run another way has no such check, so look in Monitor, Data Collection Rules before you deploy."]),
    ("vendors", "You add, remove or move a vendor later",
     "Redeploy with the new choice. The main rule keeps its ID, so its destination in Abstract stays as it is.",
     ["Add a vendor: add it to nativeVendors and redeploy with the same rule name. Its route is added to the rule. In Abstract, set Store Raw Events to On for that source when its vendor table needs it; no destination changes, unless the vendor needs a family rule of its own.",
      "Remove a vendor on the main rule: take it out of nativeVendors and redeploy. Its route leaves the rule, and its events land in AbstractEventLogs_CL, or in the table of the next vendor or ASIM route that selects them. A table the template created for it stays, with its data.",
      "Remove a vendor on a family rule: route its sources to the main destination before you redeploy, because the family rule drops what its routes no longer select. If it was the family's last vendor, the family rule stays as it was, with its old routes, until you delete it.",
      "Move a family to its own rule: add the family to laneFamilies and redeploy. Its vendors' routes leave the main rule and a new rule, abstract-dcr-<family>, holds them. In Abstract, create a destination for the new rule and move those vendors' routes to it.",
      "Take a family back: remove it from laneFamilies and redeploy. Its routes return to the main rule. The family rule and its role assignment stay until you delete them; in Abstract, move the routes back to the main destination, then delete the family destination and the rule."]),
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
    "Some vendors always need a family rule ({family_only}). Choose their family under Lane families as well, or the deployment stops.",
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

# Microsoft Learn's best practice for vendor content, one line each, keyed by the point's number in
# data/best-practice.json (which holds the Learn URL and the quote each line restates). Point 4's ordering is Abstract's
# recommendation, not Microsoft's: Learn says to turn on the rules for your connected sources and use SOC optimization.
BEST_PRACTICE = {
    1: "Install vendor content from Content hub. A solution installs templates; some content types need another step after the install.",
    2: "Create each active analytics rule from its template: Analytics › Rule templates › Create rule (in the Defender portal, Investigation & response › Detection › Analytics).",
    3: "Track template versions. A rule made from a template is not updated when the template changes.",
    4: "Abstract's recommendation: start with the high-fidelity rules, the high-severity rules that read your vendor's table as Abstract fills it, then widen. Microsoft Learn says to turn on the rules for your connected sources and to use SOC optimization and the MITRE page to find gaps.",
    5: "After the deployment, check your MITRE ATT&CK coverage on the Microsoft Sentinel MITRE page.",
    6: "Query through the parser, the vendor's function or ASIM, rather than the raw table. The built-in ASIM parsers are in every workspace.",
    7: "Manage ASIM parsers with the Sources_by_SourceType watchlist, the disabled-parsers list and custom unifying parsers.",
    8: "Keep allow-lists, VIP users and high-value assets in watchlists, and reference them from rules instead of hard-coding exceptions.",
    9: "Start from Microsoft's watchlist templates, such as VIP Users and High Value Assets (preview).",
    10: "Collect each source one way. Do not also run Microsoft's own connector for a source Abstract already sends into the same table, or its rows arrive twice.",
    11: "Tune with automation rules, for example closing known benign positives, instead of editing the rule.",
    12: "Use the analytics rule tuning recommendations (preview).",
    13: "Microsoft lists its built-in content that uses ASIM, the rules and workbooks that read the ASIM tables.",
}

# Every identity the deployment creates or uses, from the Bicep: content-hub.bicep, abstract-destination.bicep,
# playbook-grants.bicep, app-script.bicep and main.bicep / family-dcr.bicep. Identity, created when, granted, why.
IDENTITIES = [
    ("abstract-content-hub-<hash>, a user-assigned managed identity", "Install the Content hub solutions is on (installContentHubSolutions)",
     "Microsoft Sentinel Contributor on the resource group",
     "The deployment script that installs the Content hub solutions runs as it. Microsoft Sentinel Contributor is the role Microsoft documents for installing Content hub solutions."),
    ("abstract-destination-<hash>, a user-assigned managed identity", "Create the Abstract destinations is on (createAbstractDestination)",
     "Key Vault Secrets User on two secrets: the Abstract API key, and the app's client secret when it is in Key Vault",
     "The deployment script that creates the destinations through the Abstract API runs as it and reads those two secrets, nothing else in the vault."),
    ("The system-assigned identity of each playbook: Abstract-Enrich-Incident, Abstract-Verdict and Abstract-Tune-At-Source", "The playbooks are installed (deployPlaybooks)",
     "Microsoft Sentinel Responder on the workspace; Key Vault Secrets User on the Abstract API key secret, when the deployment stores the key",
     "The Microsoft Sentinel connection needs Responder to update incidents, add comments and labels. The Abstract API key is on each playbook's Abstract connection, set from Key Vault by the deployment."),
    ("abstract-app-creator, the user-assigned managed identity you create", "Register the Abstract app (appMode CreateWithScript)",
     "Microsoft Graph Application.ReadWrite.All, which you grant; the deployment adds Key Vault Secrets Officer on the vault that receives the client secret",
     "The deployment script registers the Abstract app as this identity and writes the client secret into Key Vault. Remove the Graph permission after onboarding."),
    ("The Abstract app's service principal", "Always: the app you register, or the one the deployment registers",
     "Monitoring Metrics Publisher on each Data Collection Rule",
     "Abstract signs in as it to send events through the Logs Ingestion API; the role has no action that reads log data or changes the rule."),
]


# When something stops: what the reader sees, why, and what to do (round 3 hardening and the rebuilt playbooks).
TROUBLESHOOT = [
    ("A deployment on a new workspace waits two or three minutes at abstract-table-wait",
     "The deployment script waits until Microsoft Sentinel's tables accept a rule. It is normal; it stops with the table it waited for after 20 minutes."),
    ("A deployment script fails: abstract-table-wait, abstract-content-hub-install, abstract-destination or abstract-create-app",
     "Each script runs at most 30 minutes and retries throttling, server errors and role assignments that are still propagating. A failed script's container is kept for an hour so its log can be read: Resource group › the deployment script › Logs. Azure Policy that denies deployment scripts or storage accounts stops them; ask for an exemption on this resource group."),
    ("A playbook adds a comment that it failed, and its run shows Failed",
     "The comment names the step and the HTTP status. 401: the key on the playbook's Abstract connection is missing or wrong (redeploy with the key in Key Vault, or edit the API connection abstractsecurity-<playbook>). 403 or 404: a wrong vendor account ID in the Logic App's parameters. 429: the Abstract API was busy; calls that time out or get 408, 429 or a server error are retried four times."),
    ("ASTRO Verdict comments that no verdict was recorded",
     "ASTRO's confidence was below verdictConfidenceThreshold (default 80), or 0. The playbook records a verdict, raises severity or closes the incident at or above the threshold, and never at 0."),
    ("The deployment stops at abstract-sentinel-content with a Key Vault reference refused",
     "The vault that holds the key does not allow template deployment. Turn on Azure Resource Manager for template deployment (Key vault › Access configuration) and deploy again. The portal form checks this before it lets you deploy."),
    ("A reinstall of a rule you removed fails with \"was recently deleted\"",
     "Microsoft Sentinel holds the id of a removed analytics rule for about an hour and will not create it again until then. Nothing is wrong with the setup: wait, then run the same deployment or installer command again. A rerun changes nothing that already succeeded."),
    ("A deployment fails part way, or stops with InvalidOutputTable",
     "Deploy again with the same values. In the portal: Resource group › Deployments › the failed deployment › Redeploy. From the installer or a command, run the same command again. What already succeeded stays as it is, and the rule keeps its ID, so Abstract keeps sending."),
    ("The form is a plain list of parameters, with no tabs",
     "The portal asked whether you trust the authors' code and the answer was No. Close the page, select Deploy to Azure again, and choose Yes, I trust the authors."),
    ("The Detection & Response workbook's tab Abstract side is empty",
     "The Abstract Security (API connector) data connector is not connected, or connected a few minutes ago. Connect it with your vendor account id and API key; the tables AbstractInsights_CL, AbstractRules_CL, AbstractVolume_CL and AbstractMttx_CL then fill."),
    ("Tune at Source comments that the incident carries no source address",
     "Its alerts have no source address to build a filter from. Tune at Source works on incidents from the rules High or Critical event and Repeated auth failures followed by success. For another incident, tune the rule in Abstract."),
    ("A command-line deployment ends Failed, and the failed part is abstract-sentinel-playbook-automation",
     "Microsoft Sentinel has no right to run playbooks in this resource group, so the two playbook automation rules could not be created. Everything else, the playbooks included, is in place. Grant Azure Security Insights the role Microsoft Sentinel Automation Contributor on the resource group and deploy again, or deploy again with deployPlaybookAutomationRules set to false."),
    ("A playbook stops with 'Missing required permissions for Microsoft Sentinel on the playbook resource'",
     "Microsoft Sentinel has no right to run playbooks in this resource group. Grant Azure Security Insights the role Microsoft Sentinel Automation Contributor there: Microsoft Sentinel › Settings › Playbook permissions › Configure permissions. Wait about ten minutes, then run it again."),
    ("The workbook's Received by the rules tiles are empty",
     "They read Azure Monitor metrics of the Data Collection Rules picked above them. Pick the Abstract rules, and check you can read metrics on them (Monitoring Reader)."),
]


# The pictures shown on a step itself, in order, and when. Every other picture of the step is under More detail.
_INST, _FORM, _HAND = {"method": ["menu-cli"]}, {"method": ["template-portal"]}, {"method": ["manual-portal"]}
FACE = {
    "menu-get": [("installer-start.webp", True)],
    "menu-settings": [("installer-settings.webp", True)],
    "menu-deploy": [("installer-what-if.webp", True)],
    "app": [("app-register.webp", {"not": {"method": ["menu-cli"]}}), ("app-secret-new.webp", {"not": {"method": ["menu-cli"]}}), ("installer-app.webp", _INST)],
    "template-deploy": [(f"form-{x}.webp", _FORM) for x in ("trust-authors", "basics", "app", "collection", "vendors-cef", "content", "playbooks", "installed")],
    "template-outputs": [("deploy-outputs.webp", _FORM)],
    "use-rules": [("analytics-rules.webp", True)],
    "use-workbooks": [("r5-wb-operations-data-arriving.webp", True)],
    "api-connector": [("api-connector-page.webp", True), ("api-connector-pane.webp", True)],
    "use-playbooks": [("playbook-comment.webp", True)],
    "abstract-settings": [("installer-abstract.webp", _INST)],
    "menu-diagnose": [("installer-diagnose.webp", True)],
    "menu-report": [("installer-report.webp", True)],
}
# A step whose title differs for one method.
TITLES = {
    "abstract-settings": {"template-portal": "Collect the six destination values", "menu-cli": "Print the destination values", "manual-portal": "Collect the six destination values"},
    "rule-family": {"manual-portal": "Family rules abstract-dcr-<family>"},
}
LIST_TAB = ("This tab lists every analytics rule, hunting query, workbook, playbook and automation rule the solution can install, with the tables it creates and the "
            "identities that stay after the deployment. What you turned off on another tab is not installed. Read it, then go on.")
# What a resource is for, where the ARM guide has no text of its own: by (part of the deployment, type), then by type.
RESOURCE_TEXT = {
    ("Top level", "Authorization/roleAssignments"): "Microsoft Sentinel Automation Contributor on the resource group for Azure Security Insights, so automation rules can start the playbooks.",
    ("abstract-sentinel-app", "KeyVault/vaults"): "Holds the client secret of the app the script registers.",
    ("abstract-sentinel-app", "Resources/deploymentScripts"): "Registers the Abstract app and stores its client secret.",
    ("abstract-sentinel-app", "Resources/deployments"): "Gives the script's identity its role on that vault.",
    ("abstract-sentinel-app", "Authorization/roleAssignments"): "Key Vault Secrets Officer on that vault, for the identity the script runs as.",
    ("abstract-sentinel-data-plane", "Authorization/roleAssignments"): "Monitoring Contributor for the identity that waits for Microsoft Sentinel's tables on a new workspace.",
    ("abstract-sentinel-data-plane", "ManagedIdentity/userAssignedIdentities"): "The identity that waits for Microsoft Sentinel's tables on a new workspace.",
    ("abstract-sentinel-data-plane", "Resources/deploymentScripts"): "Waits until Microsoft Sentinel's tables accept a rule, on a new workspace.",
    ("abstract-sentinel-data-plane", "Resources/deployments"): "Groups the wait for Microsoft Sentinel's tables.",
    ("abstract-sentinel-content", "Resources/deployments"): "Groups one playbook, the connector the playbooks use, or the API connector.",
    ("abstract-sentinel-content", "Web/customApis"): "The Abstract Security API connector the playbooks call.",
    ("abstract-sentinel-content", "OperationalInsights/workspaces/tables"): "A table the Abstract API connector fills once you connect it.",
    ("abstract-sentinel-content", "OperationalInsights/workspaces/providers/dataConnectorDefinitions"): "The page of the Abstract Security (API connector) data connector.",
    ("abstract-sentinel-playbook-automation", "OperationalInsights/workspaces/providers/automationRules"): "Starts the playbook on incidents from the Abstract rules. Installed off.",
    ("abstract-sentinel-content-hub", "ManagedIdentity/userAssignedIdentities"): "The identity that installs the Content hub solutions.",
    ("abstract-sentinel-content-hub", "Authorization/roleAssignments"): "Microsoft Sentinel Contributor on the resource group for that identity.",
    ("abstract-sentinel-content-hub", "Resources/deploymentScripts"): "Installs the Content hub solutions.",
    ("abstract-sentinel-destination", "ManagedIdentity/userAssignedIdentities"): "The identity that creates the Abstract destinations.",
    ("abstract-sentinel-destination", "Authorization/roleAssignments"): "Key Vault Secrets User for that identity, on one secret.",
    ("abstract-sentinel-destination", "Resources/deploymentScripts"): "Creates or updates the Abstract destinations through the Abstract API.",
    ("", "OperationalInsights/workspaces/providers/contentTemplates"): "One installable item of the package, as Content hub shows it.",
    ("", "OperationalInsights/workspaces/providers/contentPackages"): "Registers the package in the workspace.",
    ("", "OperationalInsights/workspaces/providers/metadata"): "Links the installed item to the package.",
    ("", "Resources/deployments"): "Groups resources that deploy together.",
}

# Update, change or remove: what to do and what each way keeps.
UPKEEP = [
    ("Update to a new version", [
        "Deploy to Azure form: open the button again, choose the same resource group and workspace, choose Use existing for the endpoint and the rule, and make the same choices on each tab. Then select Create.",
        "Infrastructure as code: download the new azuredeploy.json and deploy it with the same parameters file and the same deployment name.",
        "Installer: choose U, Update this tool, to get the new version. Then choose V, Installed versus the latest, and say yes to update the items that are behind.",
        "An update changes each Abstract item in place, under its fixed name. It keeps your data, the rule's ID, the playbooks' API key and settings, and everything that is not Abstract's. "
        "It replaces edits you made to an Abstract rule or workbook, and sets each Abstract rule on or off as your choices say."]),
    ("Change a choice", [
        "Deploy again with the new choice, or change it in the installer's Settings and deploy again.",
        "Turning something off later leaves what is already there in place. Remove it as below."]),
    ("Remove one item", [
        "Installer: choose Z, Remove items, and pick the items. Each one shows what goes, then asks. From a command: abstract-sentinel remove --items <item>.",
        "In the portal: delete the rule, workbook, playbook or Data Collection Rule where it is listed. Route its sources elsewhere in Abstract before you delete a Data Collection Rule.",
        "Microsoft Sentinel keeps the id of a deleted analytics rule for about an hour. To install the same rule again, wait, then deploy again."]),
    ("Uninstall", [
        "Installer, after a deployment with the installer: run abstract-sentinel uninstall. It previews, asks, and deletes the Abstract content: rules, hunting queries, workbooks, playbooks and connector pages.",
        "It keeps the workspace, the tables with their data, the endpoint and the Data Collection Rules. To delete the endpoint and the rules as well, run abstract-sentinel intake remove.",
        "To drop a table and every row in it, add --tables and type the table's name when asked. A vendor table can also hold rows from another connector.",
        "After a deployment with the form or a command: delete the resource group when it holds nothing else. Otherwise choose Z, Remove items, in the installer, or delete each item in the portal.",
        "In Microsoft Entra ID, delete the Abstract app. In Abstract, delete the destination. A deleted Key Vault keeps its name for 7 days."]),
]
