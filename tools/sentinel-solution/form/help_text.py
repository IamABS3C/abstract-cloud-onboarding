"""The help text of the Abstract Security for Microsoft Sentinel portal form, kept apart from the form's code.

HELP holds one entry per control a customer fills in, keyed by control name. Each entry has four parts:
  does       what the option does;
  creates    what it creates or changes in the customer's Azure;
  recommend  the recommended choice and the reason for it;
  watch      what to watch out for: cost, permissions, data loss.
render(name) joins them into the tooltip the portal shows, as plain sentences with no field labels.

INFO holds the fixed text of the info boxes and text blocks, keyed by element name. Boxes whose text is an ARM
expression are built in build_forms.py, because their wording is woven into code.

The portal shows a tooltip in a small balloon: test_form_matrix.py refuses one over 470 characters, so each part is
one or two short sentences. Words this project does not use, and the reasons, are in tests/test_forms.py.
"""
from __future__ import annotations

PARTS = ("does", "creates", "recommend", "watch")

HELP: dict[str, dict[str, str]] = {
    # ------------------------------------------------------------------------------------------------ Basics
    "location": {
        "does": "Sets the region of a new workspace and of the Data Collection Endpoint and Rule.",
        "creates": "With an existing workspace, the endpoint and rule follow the workspace's region whatever you choose here.",
        "recommend": "Keep the resource group's region unless the data must live elsewhere, because moving it later means a "
                     "new workspace.",
        "watch": "Azure refuses an endpoint or rule in a different region from its workspace.",
    },
    "choice": {
        "does": "Chooses which parts of the solution this deployment sets up. The form then shows the tabs that choice needs.",
        "creates": "Azure resources builds the endpoint, rule and tables. Content installs Sentinel content where an "
                   "earlier run made them. Custom lets you tick parts.",
        "recommend": "We recommend Azure resources + content for a new install, because one deployment then sets up "
                     "everything together.",
        "watch": "A later run can make another choice. Parts an earlier run deployed stay in place.",
    },
    "partDataPlane": {
        "does": "Deploys the Azure resources Abstract sends to, and the Abstract app's role on the rule.",
        "creates": "It creates a Data Collection Endpoint and Rule, the AbstractEventLogs_CL table and, with Create new,"
                   " a workspace. They appear under Monitor > Data Collection Rules.",
        "recommend": "Keep it ticked for a new install, because the content has no data without these resources.",
        "watch": "Cleared, the workspace must already exist in this resource group.",
    },
    "partContent": {
        "does": "Installs the Microsoft Sentinel content for Abstract data: connector page, parser, rules, hunting "
                "queries, workbooks and playbooks.",
        "creates": "It installs the items you pick on the Content and Playbooks tabs.",
        "recommend": "Keep it ticked unless you want the Azure resources alone, so the new data comes with rules.",
        "watch": "Its analytics rules read AbstractEventLogs_CL. The endpoint, rule and tables must exist in the "
                 "workspace, from this deployment or an earlier one.",
    },
    "depth": {
        "does": "Recommended settings shows what a new install needs. Show every setting adds retention, table plans and "
                "the individual content switches.",
        "creates": "It creates nothing. A hidden setting always sends Abstract's default.",
        "recommend": "Keep Recommended settings unless you need to tune, so a value set by mistake is never deployed.",
        "watch": "A value you typed in an extra field is not deployed once you switch back. The template's README "
                 "describes every setting.",
    },
    "workspaceMode": {
        "does": "Chooses the Log Analytics workspace that receives Abstract's events. It must run Microsoft Sentinel.",
        "creates": "Create new makes one here with Sentinel on. Use existing adds Abstract's tables and content and "
                   "leaves retention, pricing tier and other tables alone.",
        "recommend": "We recommend Use existing if your SOC already works in Sentinel, so the analysts see Abstract data "
                     "next to the rest.",
        "watch": "A vendor table you select, such as OktaV2_CL, gets this template's columns even if it exists.",
    },
    "workspaceNameNew": {
        "does": "Names the new Log Analytics workspace.",
        "creates": "The deployment creates the workspace in this resource group with Microsoft Sentinel on. With the box"
                   " empty, it names it abstract-sentinel-<unique suffix>.",
        "recommend": "We recommend a name from your naming standard, because a workspace name cannot be changed later.",
        "watch": "Use 4 to 63 letters, digits and hyphens. The form refuses a name a workspace here already uses.",
    },
    "workspaceRetentionDays": {
        "does": "Sets how long the new workspace keeps data in its interactive (Analytics) tier.",
        "creates": "It changes the new workspace and never an existing one.",
        "recommend": "Keep the default, 90 days, unless policy needs more, because Microsoft Sentinel includes 90 days in "
                     "its price.",
        "watch": "Each day above 90 is billed per GB. You can change it later under Log Analytics workspace > Usage and "
                 "estimated costs > Data retention.",
    },
    "workspaceExisting": {
        "does": "Lists the workspaces in this resource group that run Microsoft Sentinel, read live.",
        "creates": "The endpoint and rule go in this workspace's region. Abstract's tables and content are added, and "
                   "nothing else changes.",
        "recommend": "We recommend the workspace your SOC uses, so the Abstract data sits next to your other sources.",
        "watch": "Selected vendor tables get the template's columns. Not listed? It is in another resource group, or "
                 "Sentinel is off: Microsoft Sentinel > Create > the workspace > Add.",
    },
    "tags": {
        "does": "Adds tags, as name and value, to the resources this deployment creates.",
        "creates": "The picker lists one type, Data collection rules. Tags entered there go on every resource the "
                   "deployment creates that supports tags: workspace, endpoint, rules, playbooks and connections.",
        "recommend": "We recommend the tags your policy requires, so that Azure Policy does not deny the deployment.",
        "watch": "An existing workspace keeps its own tags. Each resource shows them under Tags.",
    },
    # ------------------------------------------------------------------------------------------------ Abstract app
    "appMode": {
        "does": "Tells the form how to find the app registration Abstract signs in as.",
        "creates": "Pick or register searches your app registrations or registers one. Enter the Object ID takes an app "
                   "you cannot search, such as a multitenant Abstract app. The script option registers one for you.",
        "recommend": "We recommend Pick or register, because the form then reads the IDs for you.",
        "watch": "With Skip everything else deploys, but no data arrives until someone grants Monitoring Metrics "
                 "Publisher on the rule.",
    },
    "sp": {
        "does": "The selector picks or registers the app Abstract signs in as, and passes its Object ID to the "
                "deployment.",
        "creates": "The deployment grants that app Monitoring Metrics Publisher on the rule. It never reads or stores "
                   "this credential.",
        "recommend": "We recommend Change selection and picking the app by name, so the grant reaches the right identity.",
        "watch": "Create the client secret under App registrations > the app > Certificates & secrets, and enter it in "
                 "Abstract.",
    },
    "principalIdManual": {
        "does": "Takes the Object ID of the app's service principal, not its client ID. Use it when the picker cannot "
                "find the app, or Abstract gave you an Object ID.",
        "creates": "The deployment grants this Object ID Monitoring Metrics Publisher on the rule.",
        "recommend": "We recommend copying it from Entra ID > Enterprise applications > the app > Overview, so it is "
                     "exact. az ad sp show --id <client-id> --query id -o tsv prints it too.",
        "watch": "A wrong ID fails the deployment or grants the role to the wrong identity.",
    },
    "appIdentityId": {
        "does": "Takes the user-assigned managed identity the app-creation script runs as.",
        "creates": "It creates nothing. The script uses this identity to register the app in Microsoft Entra ID.",
        "recommend": "We recommend an identity kept for this job, so you can remove its permission after onboarding.",
        "watch": "It needs Microsoft Graph Application.ReadWrite.All with admin consent, or the script stops with "
                 "'cannot list app registrations'. Copy it from Managed Identities > Properties > Resource ID.",
    },
    "appDisplayName": {
        "does": "Names the app registration the script creates.",
        "creates": "The script creates an app registration and its service principal in Microsoft Entra ID.",
        "recommend": "Keep the default unless your naming standard says otherwise, because a rerun finds the app again "
                     "by this name.",
        "watch": "An app of this name that this script did not create stops the deployment rather than being reused.",
    },
    "appKeyVaultMode": {
        "does": "Chooses where the script writes the app's client secret.",
        "creates": "It uses a new vault (abskv-<hash> or the name below), an existing Azure RBAC vault in this resource "
                   "group, or no secret at all. The outputs carry the secret's URI and never its value.",
        "recommend": "We recommend a vault, so the secret is never copied by hand.",
        "watch": "Without a vault, create the secret in Entra and give it to Abstract yourself. The form then cannot "
                 "create the destinations.",
    },
    "appKeyVaultName": {
        "does": "Names the vault that holds the client secret.",
        "creates": "For a new vault, an empty box gives abskv-<hash>. For an existing vault, give its exact name in this "
                   "resource group.",
        "recommend": "Leave it empty for a new vault, so the name matches the one the app-by-script template uses.",
        "watch": "A new vault has purge protection, so its name stays reserved for 7 days after a delete.",
    },
    "createAbstractDestination": {
        "does": "Creates the Abstract Azure Sentinel Destination for the main rule and each family rule, through the "
                "Abstract API, with every value filled in.",
        "creates": "The destinations appear in Abstract under Pipelines > Integrations > Configured. No routes are created.",
        "recommend": "We recommend it when you have an Abstract API key and your vendor account ID, so the rule IDs are "
                     "never copied by hand.",
        "watch": "A destination with the same name is updated in place. A name used twice in Abstract stops the run.",
    },
    "destVendorAccountId": {
        "does": "Takes your Abstract tenant's vendor account ID.",
        "creates": "It changes nothing in Azure. The destinations are created in this tenant, and the playbooks use it "
                   "too.",
        "recommend": "We recommend copying it from your account settings in Abstract, so the calls reach the right tenant.",
        "watch": "The Abstract API refuses calls without it.",
    },
    "abstractClientId": {
        "does": "Takes the Application (client) ID Abstract signs in with.",
        "creates": "Every destination is created with this client ID.",
        "recommend": "We recommend copying it from Microsoft Entra ID > App registrations > the app > Overview, so it "
                     "belongs to the same app as the Object ID above.",
        "watch": "It is not the Object ID. The two look alike, so check which one you paste.",
    },
    "clientSecretMode": {
        "does": "Chooses how the destinations get the app's client secret.",
        "creates": "Type it here sends the secret as a secure parameter. It is in Key Vault lets the deployment's script "
                   "identity read a secret stored in a vault in this resource group.",
        "recommend": "We recommend It is in Key Vault when the secret is already stored, so it is never typed again.",
        "watch": "You make and copy the secret under Microsoft Entra ID > App registrations > the app > Certificates & "
                 "secrets.",
    },
    "abstractClientSecret": {
        "does": "Takes the client secret Abstract signs in with.",
        "creates": "The destinations are created with it. It reaches the template as a secure parameter and never "
                   "appears in the outputs or the deployment history.",
        "recommend": "We recommend a secret made for Abstract alone, so you can rotate it without touching other apps.",
        "watch": "Entra shows the value once, when you create it under App registrations > the app > Certificates & "
                 "secrets.",
    },
    "clientSecretUri": {
        "does": "Takes the identifier of the Key Vault secret that holds the client secret, without a version or "
                "?api-version.",
        "creates": "The deployment gives its script identity Key Vault Secrets User on this secret and nothing else.",
        "recommend": "We recommend copying the Secret Identifier from Key vaults > the vault > Objects > Secrets, so the "
                     "format is exact.",
        "watch": "The vault must be in this resource group and use Azure RBAC, because an access-policy vault ignores "
                 "the role.",
    },
    "destKeyMode": {
        "does": "Chooses the Key Vault that stores the Abstract API key. The destinations, and the playbooks if "
                "installed, read it from there.",
        "creates": "It creates a new vault, or a new secret in a vault you pick. The deployment grants the readers their"
                   " role on that secret.",
        "recommend": "We recommend In a new Key Vault for a new install, so the key sits in a vault made for it.",
        "watch": "The key travels as a secure parameter and is never shown. You find it under Key vaults > the vault > "
                 "Objects > Secrets.",
    },
    "destApiKey": {
        "does": "Takes the Abstract API key the destinations are created with.",
        "creates": "The deployment writes the key as a Key Vault secret.",
        "recommend": "We recommend a key used by this integration alone, so you can revoke it without breaking other "
                     "tools.",
        "watch": "Anyone who can read the secret can call the Abstract API as your tenant.",
    },
    "destKvNameNew": {
        "does": "Names the vault this deployment creates for the key.",
        "creates": "The deployment creates a Key Vault with Azure RBAC, soft delete and purge protection.",
        "recommend": "We recommend a name from your naming standard, because a vault name is unique across Azure and "
                     "fixed.",
        "watch": "A deleted vault keeps its name for 7 days. You see those under Key vaults > Manage deleted vaults.",
    },
    "destKvExisting": {
        "does": "Lists the Key Vaults in this resource group, read live, each marked with its permission model.",
        "creates": "The key is written as a new secret, or as a new version of one.",
        "recommend": "We recommend the vault your team keeps integration secrets in, so the key falls under your access reviews.",
        "watch": "Pick a vault that uses Azure RBAC. An access-policy vault ignores the role grant and the deployment "
                 "fails.",
    },
    "destKeySecretName": {
        "does": "Names the secret that holds the key.",
        "creates": "The deployment writes a secret of that name, or a new version of one that exists.",
        "recommend": "Keep the default, abstract-api-key, unless your naming standard says otherwise, so it matches the "
                     "playbooks' default.",
        "watch": "An existing secret of that name gets a new version. See it under Key vaults > the vault > Objects > "
                 "Secrets.",
    },
    "destBaseUrlChoice": {
        "does": "Chooses the Abstract API the deployment creates the destinations through. The playbooks call the same "
                "API.",
        "creates": "It changes nothing in Azure.",
        "recommend": "Keep the default, production, unless Abstract tells you your tenant is elsewhere, so the calls "
                     "reach your tenant.",
        "watch": "The wrong environment refuses the key. It is the address you sign in to Abstract with.",
    },
    "destBaseUrlOther": {
        "does": "Takes the HTTPS base URL of the Abstract API, as Abstract gave it to you.",
        "creates": "The destinations are created in that environment.",
        "recommend": "Leave the URL as Abstract gave it, without a path or trailing slash, so the calls resolve.",
        "watch": "Use it for another Abstract environment and nothing else.",
    },
    "abstractDestinationName": {
        "does": "Names the main rule's destination in Abstract. Each family rule's destination is this name plus "
                "-<family>.",
        "creates": "The destinations get these names under Pipelines > Integrations > Configured in Abstract.",
        "recommend": "Leave it empty for sentinel-<workspace name>, and keep the name on later runs, because a rerun "
                     "finds the destination by its name.",
        "watch": "A different name on a rerun creates new destinations beside the old ones.",
    },
    "abstractDestinationActive": {
        "does": "Sets whether a new destination starts switched on.",
        "creates": "New destinations start active or inactive to match.",
        "recommend": "Keep it ticked, so the data flows once you add a route. Clear it for a staged roll-out, or when the "
                     "instance is near its cap on active configurations.",
        "watch": "An existing destination keeps its state either way. In Abstract, the destination's Active switch "
                 "changes it.",
    },
    "abstractIntegrationId": {
        "does": "Sets the Azure Sentinel Destination version the destinations use.",
        "creates": "New destinations are created on this integration version.",
        "recommend": "Keep the pinned default, so a rerun is repeatable. Enter latest for the newest version.",
        "watch": "An update never changes an existing destination's version. Abstract lists the versions under "
                 "Pipelines > Integrations > Available.",
    },
    # ------------------------------------------------------------------------------------------------ Data collection
    "dceMode": {
        "does": "Chooses the HTTPS endpoint Abstract posts events to.",
        "creates": "Create new makes a Data Collection Endpoint. Use existing re-applies this template's settings to one "
                   "an earlier run made: public network access Enabled and these tags.",
        "recommend": "We recommend Create new for a new install, so the endpoint serves Abstract alone.",
        "watch": "Other rules that use an existing endpoint keep working. Endpoints are under Monitor > Settings > Data "
                 "Collection Endpoints.",
    },
    "dceNameNew": {
        "does": "Names the new Data Collection Endpoint.",
        "creates": "The endpoint's URL, which you enter in Abstract, is derived from this name.",
        "recommend": "Keep the default, abstract-dce, so a later run finds and updates the same endpoint.",
        "watch": "Use 3 to 44 letters, digits and hyphens. The form refuses a name already used in this resource group. "
                 "Endpoints are under Monitor > Settings > Data Collection Endpoints.",
    },
    "dceExisting": {
        "does": "Lists the Data Collection Endpoints in this resource group, read live.",
        "creates": "The deployment re-applies the endpoint's settings and keeps its URL.",
        "recommend": "We recommend the endpoint an earlier run made, so the URL Abstract posts to stays the same.",
        "watch": "It must be in the workspace's region. Endpoints are under Monitor > Settings > Data Collection "
                 "Endpoints.",
    },
    "dcrMode": {
        "does": "Chooses the rule that receives Abstract's stream and routes each event to its table.",
        "creates": "Create new makes a Data Collection Rule. Use existing REPLACES the streams, destinations and "
                   "dataflows of the rule, and keeps its immutable ID.",
        "recommend": "We recommend Create new for a new install and Use existing on a rerun, so the rule ID Abstract "
                     "uses stays the same.",
        "watch": "Use existing for a rule an earlier run of this solution made, and no other. Rules are under Monitor "
                 "> Data Collection Rules.",
    },
    "dcrNameNew": {
        "does": "Names the new Data Collection Rule.",
        "creates": "The rule's immutable ID is an output of the deployment. You enter it in Abstract as Data Collection Rule ID.",
        "recommend": "Keep the default, abstract-dcr, and the same name on reruns, so the rule keeps its ID.",
        "watch": "Use 3 to 64 characters. A new name later makes a second rule with a new ID. Rules are under Monitor > "
                 "Settings > Data Collection Rules.",
    },
    "dcrExisting": {
        "does": "Lists the Data Collection Rules in this resource group, read live. Each is marked as an Abstract rule (it "
                "declares Custom-AbstractEventLogs_CL) or not.",
        "creates": "The deployment replaces the rule's definition and keeps its immutable ID.",
        "recommend": "We recommend the Abstract rule an earlier run made, so that nothing else is overwritten.",
        "watch": "A rule marked NOT an Abstract rule loses all its streams, destinations and dataflows. Rules are under "
                 "Monitor > Settings > Data Collection Rules.",
    },
    "customTablePlan": {
        "does": "Sets the table plan of AbstractEventLogs_CL, which receives every Abstract event not routed elsewhere.",
        "creates": "Keep leaves an existing table alone and creates a new one on Analytics.",
        "recommend": "Keep the default, Keep, so a rerun never changes cost by accident. Analytics suits tables that "
                     "rules or workbooks read.",
        "watch": "Basic and Auxiliary stop this solution's analytics rules working on the table. Change it later under "
                 "Log Analytics workspace > Tables > AbstractEventLogs_CL.",
    },
    "customTableRetentionDays": {
        "does": "Sets how long AbstractEventLogs_CL keeps data, interactive and long-term together.",
        "creates": "Leave unchanged keeps the table's retention, or what an earlier run set. A new table takes the "
                   "workspace default.",
        "recommend": "Leave it unchanged unless policy says otherwise, so the earlier setting is kept.",
        "watch": "Shortening it deletes data older than the new value. Longer retention is billed per GB per month "
                 "after the included period.",
    },
    "excludeAsimFromAbstractTable": {
        "does": "Keeps an event that a vendor table or ASim table stores out of AbstractEventLogs_CL. It works with "
                "vendor tables, ASIM, or both. The portal form now asks this as the fallback table choice.",
        "creates": "It adds a filter to the rule's transformation, so each event is stored and billed once.",
        "recommend": "We recommend turning it on, because a second copy doubles the bill. Leave it off if your own "
                     "report needs that copy.",
        "watch": "Your queries that read AbstractEventLogs_CL alone stop seeing those events. This solution's rules and "
                 "parser read the other tables too.",
    },
    "fallbackTable": {
        "does": "Chooses which events also go to AbstractEventLogs_CL. When needed: those no other table takes. "
                "Always: every event. Off: none.",
        "creates": "It sets the filter on the rule's AbstractEventLogs_CL dataflow. The table is created either way.",
        "recommend": "We recommend When needed, so each event is stored and billed once. Choose Always when your own "
                     "queries read AbstractEventLogs_CL alone.",
        "watch": "Always bills mapped events twice. Off drops every event no other table takes.",
    },
    "enableDcrErrorLogs": {
        "does": "Writes the rule's transformation and ingestion errors to the DCRLogErrors table.",
        "creates": "It adds a diagnostic setting, under the rule > Monitoring > Diagnostic settings.",
        "recommend": "Keep it on, because Azure accepts events before it checks them, so this is how you see an event "
                     "the rule could not store.",
        "watch": "It adds a few rows per error, billed like any other Analytics data.",
    },
    # ------------------------------------------------------------------------------------------------ ASIM
    "enableAsim": {
        "does": "Adds one route per chosen schema that maps matching events into that schema's ASim table.",
        "creates": "It adds one dataflow per schema to the rule. The ASim tables are under Log Analytics workspace > Tables.",
        "recommend": "We recommend it if your SOC uses ASIM content or Microsoft solutions built on it, so the ASIM "
                     "rules see Abstract data.",
        "watch": "Expect new alerts from ASIM rules, and duplicates where a Microsoft connector already collects the "
                 "same vendor.",
    },
    "asimSchemas": {
        "does": "Chooses the schemas to write, one ASim table each.",
        "creates": "Each schema adds one dataflow, and Azure allows 20 per rule.",
        "recommend": "We recommend all eight unless a Microsoft connector already fills a schema, so that every event that "
                     "fits a schema reaches it.",
        "watch": "A schema that a Microsoft connector also fills gets its events twice. The tables are under Log "
                 "Analytics workspace > Tables.",
    },
    # ------------------------------------------------------------------------------------------------ Data lake
    "enableLake": {
        "does": "Adds one route that sends chosen event categories to a table on the Auxiliary (data lake) plan.",
        "creates": "It creates the lake table if missing, and adds one dataflow to the rule.",
        "recommend": "We recommend it for high-volume, low-alert data such as network flows, because Auxiliary is the "
                     "cheapest plan.",
        "watch": "Those events leave AbstractEventLogs_CL, so analytics rules no longer see them. The table is under "
                 "Log Analytics workspace > Tables.",
    },
    "lakeTableName": {
        "does": "Names the Auxiliary-plan table that receives the chosen categories.",
        "creates": "The deployment creates the table if it does not exist yet.",
        "recommend": "Keep the default, AbstractLake_CL, unless your naming standard needs another, so a rerun writes "
                     "to the same table.",
        "watch": "An existing table must already be on the Auxiliary plan, because a table cannot be moved to it. The "
                 "name must end in _CL.",
    },
    "lakeCategories": {
        "does": "Chooses the Abstract event categories (event.category) sent to the lake.",
        "creates": "They become the lake route's selection. Matching looks for the word, so network also takes network_traffic.",
        "recommend": "We recommend categories no analytics rule reads, so the detections keep their data. Check the lake "
                     "table under Log Analytics workspace > Tables.",
        "watch": "An event of a chosen category that an ASIM route also takes goes to the ASim table, not the lake.",
    },
    "lakeCategoriesOther": {
        "does": "Adds categories, separated by commas, for values not in the list.",
        "creates": "They are added to the lake route's selection.",
        "recommend": "Leave it empty unless your Abstract pipelines set their own event.category values, because the "
                     "list covers the common ones.",
        "watch": "A category nothing sets matches no events. Check the field event.category in your Abstract pipeline.",
    },
    "lakeRetentionDays": {
        "does": "Sets the total retention of the lake table.",
        "creates": "It changes the lake table, which you can edit later under Log Analytics workspace > Tables > the "
                   "table > Manage table.",
        "recommend": "We recommend the value your retention policy sets, because lake storage is billed per GB per "
                     "month.",
        "watch": "Shortening it later deletes data older than the new value.",
    },
    # ------------------------------------------------------------------------------------------------ Vendor tables
    "nativeVendors": {
        "does": "Chooses vendors whose own Sentinel table Abstract also fills, so the vendor's Microsoft solution reads "
                "Abstract data unchanged.",
        "creates": "Each table adds one dataflow, and CrowdStrike FDR adds nine.",
        "recommend": "We recommend a vendor when you use its solution and no Microsoft connector collects it, so the events "
                     "do not arrive twice.",
        "watch": "An event goes to one vendor table, the earliest in the order below the list. The vendor's solution is "
                 "in Microsoft Sentinel > Content hub.",
    },
    "installContentHubSolutions": {
        "does": "Installs from Content hub each selected vendor's Microsoft solution, and the solutions whose rules read "
                "its table (listed below).",
        "creates": "It adds connector pages, rule templates, hunting queries, workbooks and parsers, but no rule, table "
                   "or polling connector.",
        "recommend": "We recommend it unless they are installed already, so the content is ready.",
        "watch": "A script runs with Microsoft Sentinel Contributor here, which Azure Policy can block. Output "
                   "contentHubSkippedLanes names vendors with none.",
    },
    "laneFamilies": {
        "does": "Gives families of vendor tables a Data Collection Rule of their own on the same endpoint.",
        "creates": "It creates a rule per family, <main rule>-<family>, keeping what its vendor tables select.",
        "recommend": "We recommend a family when the main rule nears 20 dataflows, so it stays within the Azure limit. "
                     "Some vendors need theirs.",
        "watch": "Each family rule needs its own Abstract destination (output laneDataCollectionRules). Left empty, "
                 "every vendor stays on the main rule.",
    },
    "oktaDomain": {
        "does": "Takes your Okta org domain, written to the DomainName column of OktaV2_CL as Microsoft's own Okta "
                "connector does.",
        "creates": "The deployment writes that value into the column for every Okta event.",
        "recommend": "We recommend setting it when Okta is selected, so the column matches Microsoft's connector.",
        "watch": "Microsoft's Okta content does not filter on it, so empty works. Enter the address you sign in to Okta "
                 "with, without https://.",
    },
    "excludeNativeVendorsFromAsim": {
        "does": "Keeps an event a vendor table takes out of the ASim tables and the lake. With Store each event once on, "
                "it also stays out of AbstractEventLogs_CL.",
        "creates": "It adds a filter at the start of each ASIM dataflow on the rule.",
        "recommend": "Keep it on, because a second copy is stored and billed twice.",
        "watch": "Turned off, every search that unions the tables counts the event twice. Turned on, Microsoft's ASIM "
                 "content does not see vendor events.",
    },
    "matchLaneKey": {
        "does": "Sends a record whose ext.abstract_lane names a vendor-table route on this rule, such as okta, to that "
                "table whatever its conditions say.",
        "creates": "It makes the rule's transformations longer. A SET_FIELD function in Abstract sets the field.",
        "recommend": "We recommend it once your Abstract routes stamp the field, so the routing follows what "
                     "Abstract decided.",
        "watch": "The table's later checks still apply, and a stamped record it refuses is stored nowhere. Unstamped "
                 "records route as before.",
    },
    # ------------------------------------------------------------------------------------------------ Content
    "deployDataConnectors": {
        "does": "Installs the Abstract Security tile in Microsoft Sentinel > Data connectors.",
        "creates": "It adds a data connector page whose status reads AbstractEventLogs_CL and Abstract rows in the ASim tables.",
        "recommend": "Keep it on, so the analysts can see at a glance whether data is arriving.",
        "watch": "It has no effect on data and no ingestion cost.",
    },
    "deployParsers": {
        "does": "Installs ASim_AbstractEvent, a workspace function that presents Abstract events in ASIM shape.",
        "creates": "It adds a function under Log Analytics workspace > Logs > Functions.",
        "recommend": "Keep it on, because three hunting queries and the Operations and Detection & Response workbooks "
                     "read it.",
        "watch": "Without it, three of the four hunting queries and those two workbooks fail.",
    },
    "deployAnalyticsRules": {
        "does": "Installs six rules: Abstract Security - Finding (findings in ASimAlertEventLogs), - High or Critical "
                "event, - Repeated auth failures followed by success, and the health rules Data stopped arriving, New "
                "source seen and Ingestion errors.",
        "creates": "The rules stay off until you turn them on below. They read AbstractEventLogs_CL and the ASim tables "
                   "directly.",
        "recommend": "Keep it on, so the rules are ready under Microsoft Sentinel > Analytics.",
        "watch": "Nothing runs until you turn a rule on.",
    },
    "enabledAnalyticsRules": {
        "does": "Chooses the analytics rules that run. Each runs every hour and can create incidents.",
        "creates": "The chosen rules are switched on. A rule left out is installed but off.",
        "recommend": "We recommend Abstract finding if findings reach Sentinel (ASIM Alert on the Vendor tables tab), so "
                     "that each finding raises one incident.",
        "watch": "Choose High or critical when findings do not reach Sentinel. With both, one event raises two incidents.",
    },
    "deployHuntingQueries": {
        "does": "Installs four hunting queries: Rare or newly-seen product, High cumulative-risk identities, Daily volume "
                "and aggregation summary, and Sources stored only in the Abstract table.",
        "creates": "They appear under Microsoft Sentinel > Hunting > Queries.",
        "recommend": "Keep it on, because a query costs nothing until someone runs it.",
        "watch": "Three of them read the ASim_AbstractEvent parser, so they fail without it.",
    },
    "deployWorkbooks": {
        "does": "Installs four workbooks, linked to each other: Operations, Detection & Response, Cost & Value, and "
                "Discovery & Assessment. The What gets installed tab lists their tabs.",
        "creates": "They appear under Microsoft Sentinel > Workbooks > My workbooks.",
        "recommend": "Keep it on, because a workbook queries data when opened and costs nothing otherwise.",
        "watch": "Operations and Detection & Response read the ASim_AbstractEvent parser, so they need it.",
    },
    "deployAutomationRules": {
        "does": "Installs an automation rule that labels incidents raised by this solution's rules.",
        "creates": "It adds the rule Abstract Security - Label Abstract incidents, off until you turn it on below.",
        "recommend": "Keep it on, so the rule is ready under Microsoft Sentinel > Automation.",
        "watch": "It does nothing until you tick Turn the automation rules on.",
    },
    "enableAutomationRules": {
        "does": "Turns on the labelling rule and, when the Playbooks tab installs them, the rules that run Verdict and "
                "Tune at source.",
        "creates": "The rules then act on new incidents from this solution's rules.",
        "recommend": "We recommend it once you have read what each rule does, so that nothing acts on incidents by "
                     "surprise.",
        "watch": "Every deployment sets them from this box. Change it here, not in Microsoft Sentinel > Automation, or "
                 "the next run turns them off.",
    },
    "dpRule": {
        "does": "Lists the Abstract Data Collection Rules in this resource group, read live. Each declares "
                "Custom-AbstractEventLogs_CL.",
        "creates": "It changes nothing. The form reads the rule's dataflows and sends the matching ASIM, store-once and "
                   "vendor settings.",
        "recommend": "We recommend the rule the earlier deployment made, abstract-dcr unless renamed, so the parser reads "
                     "the same tables.",
        "watch": "Pick the last entry to answer the questions yourself. Rules are under Monitor > Settings > Data "
                 "Collection Rules.",
    },
    "ctEnableAsim": {
        "does": "Says whether the deployment that made the Azure resources wrote Microsoft's ASIM tables (ASIM tab).",
        "creates": "It changes nothing in Azure. The parser reads exactly the tables these answers name.",
        "recommend": "We recommend checking for ASim tables under Log Analytics workspace > Tables, so the answer can "
                     "describe what that deployment set.",
        "watch": "A wrong answer makes the parser miss, or count twice, the events in the ASim tables.",
    },
    "ctNativeVendors": {
        "does": "Lists the vendor tables that deployment fills (Vendor tables tab).",
        "creates": "It changes nothing in Azure. The parser reads exactly these tables.",
        "recommend": "We recommend checking the vendor tables under Log Analytics workspace > Tables, so the list can "
                     "describe what that deployment set.",
        "watch": "A vendor left out makes the parser miss its events. A vendor that is not there changes nothing.",
    },
    "ctExcludeAsim": {
        "does": "Says whether that deployment had Store each event once on (Data collection tab).",
        "creates": "It changes nothing in Azure. With it on, the parser reads the ASim tables and the main rule's vendor tables.",
        "recommend": "We recommend querying AbstractEventLogs_CL in Log Analytics workspace > Logs, so the answer can "
                     "describe what that deployment set.",
        "watch": "A wrong answer makes the parser miss those events or count them twice.",
    },
    "ctExcludeNative": {
        "does": "Says whether that deployment had Store each vendor event once on (Vendor tables tab).",
        "creates": "It changes nothing in Azure. With it on, the parser reads the vendor tables.",
        "recommend": "Keep it ticked unless that deployment turned it off, because on is the default. The answer must "
                     "describe what that deployment set.",
        "watch": "A wrong answer makes the parser miss vendor events or count them twice.",
    },
    "ctLaneFamilies": {
        "does": "Lists the families that deployment gave a family rule (Vendor tables tab).",
        "creates": "It changes nothing in Azure. A family rule keeps its vendors' events in their own tables, so the "
                   "parser reads them whatever the store-once settings.",
        "recommend": "We recommend checking Monitor > Data Collection Rules for rules named <main rule>-<family>, so the "
                     "list is exact.",
        "watch": "A family left out makes the parser miss its tables. A vendor that runs on its family rule and nowhere "
                 "else needs its family here.",
    },
    # ------------------------------------------------------------------------------------------------ Playbooks
    "deployPlaybooks": {
        "does": "Installs three Logic Apps that call the Abstract API from an incident: add context, ask for a verdict, "
                "and tune a noisy source at the pipeline.",
        "creates": "Each playbook gets a managed identity and a Microsoft Sentinel API connection.",
        "recommend": "Keep it on if you plan to use them, so the playbooks are ready under Microsoft Sentinel > "
                     "Automation > Active playbooks.",
        "watch": "They do nothing until run from an incident or an automation rule. Logic Apps bill per action.",
    },
    "baseUrlChoice": {
        "does": "Chooses which Abstract API the playbooks call.",
        "creates": "It sets a parameter on each playbook.",
        "recommend": "Keep the default, production, unless Abstract tells you your tenant is elsewhere, so the calls "
                     "reach your tenant.",
        "watch": "A wrong URL makes every playbook call fail. It is the address you sign in to Abstract with.",
    },
    "baseUrlOther": {
        "does": "Takes the HTTPS base URL of the Abstract API the playbooks call, as Abstract gave it to you.",
        "creates": "It sets a parameter on each playbook, under Logic app > Parameters.",
        "recommend": "Leave the URL as Abstract gave it, without a trailing slash, so the calls resolve.",
        "watch": "Every playbook call goes to this URL. Use it for another Abstract environment and nothing else.",
    },
    "abstractVendorAccountId": {
        "does": "Takes your Abstract tenant's vendor account ID. The playbooks send it as x-as-vendor-account-id.",
        "creates": "It sets a parameter on each playbook, under Logic app > Parameters.",
        "recommend": "We recommend filling it in on a new install, so the playbooks work from the start. On a rerun, an "
                     "empty box keeps the value the installed playbooks have.",
        "watch": "The Abstract API refuses calls without it, so the playbooks fail until it is set.",
    },
    "apiKeyMode": {
        "does": "Chooses where the playbooks' Abstract API key is kept.",
        "creates": "The two Key Vault options store the key here, and the deployment writes it onto each playbook's "
                   "Abstract connection. I already have a secret points at your own. Later stores nothing.",
        "recommend": "We recommend a Key Vault option if you have the key, so the playbooks work at once.",
        "watch": "With no key the playbooks comment that it is missing. After a key rotation, deploy again. On a "
                 "rerun, Later keeps the current secret.",
    },
    "apiKey": {
        "does": "Takes the Abstract API key the playbooks send to Abstract.",
        "creates": "The deployment writes it as a Key Vault secret. The key reaches the template as a secure parameter "
                   "and nowhere else.",
        "recommend": "We recommend the key Abstract issued for your tenant. Choose Later if it is not to hand, so the "
                     "deployment can go ahead.",
        "watch": "Anyone who can read the secret can call the Abstract API as your tenant. A rerun that stores the key "
                 "writes a new version.",
    },
    "kvNameNew": {
        "does": "Names the vault this deployment creates, with Azure RBAC, soft delete and purge protection.",
        "creates": "The deployment creates the vault in this resource group. The form checks the name with Azure and the"
                   " deleted vaults as you type.",
        "recommend": "We recommend a name from your naming standard, because a vault name is unique across Azure and "
                     "fixed.",
        "watch": "A deleted vault keeps its name for 7 days. A vault already here is refused, because recreating it "
                 "resets its network settings.",
    },
    "kvExisting": {
        "does": "Lists the Key Vaults in this resource group, read live, each marked with its permission model.",
        "creates": "The key is written as a new secret, or a new version. Nothing else in the vault changes.",
        "recommend": "We recommend the vault your team keeps integration secrets in, so the key sits with the others.",
        "watch": "An access-policy vault ignores the role grant. The vault must allow Azure Resource Manager for "
                 "template deployment.",
    },
    "apiKeySecretName": {
        "does": "Names the secret that holds the key.",
        "creates": "The deployment writes a secret of that name, or a new version of one already in the vault.",
        "recommend": "Keep the default, abstract-api-key, unless your naming standard says otherwise, so it matches the "
                     "destinations' default.",
        "watch": "A secret of that name already in the vault gets a new version, and the playbooks read it from then "
                   "on.",
    },
    "grantPlaybookRoles": {
        "does": "Gives each playbook Key Vault Secrets User on this secret and Microsoft Sentinel Responder on the "
                "workspace.",
        "creates": "It adds role assignments on the secret and the workspace.",
        "recommend": "Keep it on unless another process grants roles, so the playbooks work once installed.",
        "watch": "It needs Owner or User Access Administrator here. Cleared, the playbooks cannot update incidents "
                 "until Responder is granted. A role held from an outside assignment is skipped for all three "
                 "(RoleAssignmentExists).",
    },
    "kvMode": {
        "does": "Chooses how to find the secret you made yourself. The key itself never enters this deployment.",
        "creates": "It changes nothing in the vault. The playbooks get the secret's URI as a sign that a key is set.",
        "recommend": "We recommend Pick a secret, so the URI is copied exactly. Enter the URI suits a vault you cannot "
                     "list.",
        "watch": "The deployment cannot read a secret you made, so set the key on each abstractsecurity-<playbook> "
                 "connection yourself, or the playbooks get HTTP 401.",
    },
    "kvSelector": {
        "does": "Lists the vaults in your subscriptions that you can see.",
        "creates": "The deployment does not change the vault.",
        "recommend": "We recommend the vault that holds the Abstract API key, so the secret list below fills in.",
        "watch": "A vault whose secrets you cannot list shows none. Choose Enter the URI then.",
    },
    "kvSecret": {
        "does": "Lists the vault's secrets through Azure Resource Manager: names and URIs, never values.",
        "creates": "The playbooks get this secret's URI. The deployment cannot read a secret you made yourself, so set "
                   "the key on each playbook's Abstract connection too.",
        "recommend": "We recommend the secret that holds the Abstract API key, so the playbooks know a key is configured.",
        "watch": "The list is empty when you lack permission to list secrets.",
    },
    "kvUriManual": {
        "does": "Takes the secret's URI with the Key Vault API version.",
        "creates": "The playbooks get this URI, which tells them a key is set. They never read the secret: the key sits "
                   "on each playbook's Abstract connection.",
        "recommend": "We recommend copying the Secret Identifier from Key vault > Objects > Secrets > the secret, then "
                     "adding ?api-version=7.4, so the format is exact.",
        "watch": "Set the key on each abstractsecurity-<playbook> connection yourself, or the playbooks get HTTP 401.",
    },
    "lookbackHours": {
        "does": "Sets how far back the Enrich-incident playbook searches Abstract for events that share the incident's "
                "IP addresses, accounts or hosts.",
        "creates": "It sets a parameter on the playbook, under Logic app > Parameters. Keep what is installed leaves the "
                   "value there as it is, or sets 24 hours on a new install.",
        "recommend": "Keep what is installed, so a value tuned in the playbook survives a rerun. 24 hours suits most SOCs.",
        "watch": "A longer window finds more context and takes longer to run.",
    },
    "verdictConfidenceThreshold": {
        "does": "Sets the ASTRO confidence at or above which the Verdict playbook records the verdict on the incident "
                "and acts on it.",
        "creates": "It sets a parameter on Logic app Abstract-Verdict. Below it the playbook comments and changes "
                   "nothing. A confidence of 0 is never acted on.",
        "recommend": "Keep what is installed, so a tuned value survives a rerun. On a new install, 80 until you have "
                     "reviewed ASTRO's verdicts for a while, so that weak verdicts change nothing.",
        "watch": "A lower value acts on weaker verdicts.",
    },
    "verdictCloseBenign": {
        "does": "Lets the Verdict playbook close an incident whose verdict is benign or a false positive at or above the "
                "confidence above.",
        "creates": "It sets a parameter on Logic app Abstract-Verdict, which closes with the matching classification.",
        "recommend": "Keep what is installed, so a rerun changes nothing. Turn it on once you trust ASTRO's benign "
                     "verdicts at this confidence, so no real incident closes by mistake.",
        "watch": "On, incidents close with no analyst looking. Off, the playbook comments instead.",
    },
    "deployPlaybookAutomationRules": {
        "does": "Installs two automation rules: one runs Verdict on new incidents, one runs Tune at source on closed "
                "ones whose rule carries a source address.",
        "creates": "They deploy after the playbooks, so a problem with them never stops the playbooks or their keys.",
        "recommend": "Turn it on with the role grant below, so Verdict and Tune at source run on their own.",
        "watch": "Sentinel needs Microsoft Sentinel Automation Contributor here to run them. Without it, the form "
                 "skips these two rules and says so.",
    },
    "deployApiConnector": {
        "does": "Installs the Abstract Security (API connector) data connector page and its content templates.",
        "creates": "It creates the four tables AbstractInsights_CL, AbstractRules_CL, AbstractVolume_CL and AbstractMttx_CL. "
                   "No poller runs until you open the connector and select Connect with an Abstract API key; Connect makes its "
                   "own Data Collection Rule and endpoint for the poller.",
        "recommend": "Keep it on, so the connector is ready when you want Abstract insights and rule data in Sentinel.",
        "watch": "Once connected, Microsoft polls Abstract on a schedule and bills the four tables as Analytics data.",
    },
    "grantSentinelAutomationRole": {
        "does": "Lets Microsoft Sentinel run playbooks in this resource group from automation rules.",
        "creates": "It assigns Microsoft Sentinel Automation Contributor on this resource group to Azure Security "
                   "Insights. A rerun updates the same assignment.",
        "recommend": "Turn it on if you are Owner or User Access Administrator here, because without the role no "
                     "automation rule can start a playbook.",
        "watch": "Without the right to create role assignments, the deployment fails at this step.",
    },
    "sentinelSpManual": {
        "does": "Takes the object ID of Azure Security Insights, when the form cannot read it from Microsoft Graph.",
        "creates": "The role assignment is made to this object ID.",
        "recommend": "Copy it from Cloud Shell with az ad sp show --id 98785600-1bb7-4fb9-b9fa-19afe2c8a360 "
                     "--query id -o tsv, so the role goes to the right identity.",
        "watch": "The object ID differs in every tenant. A wrong one grants the role to another identity.",
    },
}

# Info boxes and text blocks whose text is fixed. Their icon (Info, Warning, Error) is set where the box is built.
INFO: dict[str, str] = {
    "intro": "Pick what to set up below, and the form shows the tabs and fields that choice needs. The full set is the "
             "Log Analytics workspace (new or yours), the Data Collection Endpoint and Rule Abstract sends to, and the "
             "AbstractEventLogs_CL table. Optional routes reach the Microsoft ASIM tables, a data-lake table and vendor "
             "tables. The Abstract content adds a connector page, parser, analytics rules, hunting queries, workbooks, "
             "playbooks and automation rules. You need Contributor and User Access Administrator (or Owner) on the "
             "resource group. Have the Abstract app registration ready if Abstract has already given you one.",
    "tagsInfo": "Enter tags under Data collection rules, the one type the tag picker lists. The deployment puts the same "
                "tags on every resource it creates that supports tags, rules and all the rest.",
    "appInfo": "Abstract sends data as a Microsoft Entra ID app registration through the Logs Ingestion API. The "
               "deployment gives that app's service principal one role, Monitoring Metrics Publisher, on the Data "
               "Collection Rule and nothing else: no role on the workspace, the subscription or any other resource. "
               "Afterwards, enter the app's Application (client) ID, a client secret and your tenant ID in the Abstract "
               "Azure Sentinel Destination.",
    "spNone": "No app is selected yet. Select Change selection to search your app registrations or register a new one. "
              "If you continue without one, the deployment skips the role grant and no data arrives.",
    "appScriptInfo": "The deployment registers the app, its service principal and a client secret with a deployment "
                     "script, the one the azure-destination-sentinel-app-by-script template runs. It grants the new "
                     "service principal Monitoring Metrics Publisher on every Data Collection Rule. Two things must be "
                     "ready. (1) A user-assigned managed identity that a Global Administrator has granted the Microsoft "
                     "Graph application permission Application.ReadWrite.All, with admin consent. It can add a "
                     "credential to any app in the tenant, so treat it as tier-0 and remove the permission after "
                     "onboarding. (2) Deployment scripts run in Azure Container Instances with a storage account Azure "
                     "creates in this resource group. An Azure Policy that denies those blocks the deployment. The "
                     "client secret goes into Key Vault and is never shown in the deployment.",
    "destInfo": "Tick the box below and the deployment also creates the Abstract destinations, filled in, through the "
                "Abstract API. That is one Azure Sentinel Destination for the Data Collection Rule, and one per family "
                "rule. It needs your Abstract vendor account ID, an Abstract API key (stored in Key Vault here), and the app's "
                "client ID and client secret.",
    "destKvPolicies": "This vault uses access policies, not Azure RBAC. The destinations' script identity is granted Key "
                      "Vault Secrets User on the key, which such a vault ignores. The script could not read the key and "
                      "the deployment would fail. Pick a vault that uses Azure RBAC, or choose In a new Key Vault.",
    "dcInfo": "Abstract sends every event to one Data Collection Rule (DCR) through one Data Collection Endpoint (DCE). "
              "The rule's transformation decides which table each event lands in. Both are created in the workspace's "
              "region. Their names are listed live from this resource group, so a clash shows here and not at "
              "deployment time.",
    "dceRegionBad": "This endpoint is not in the workspace's region. Azure refuses a Data Collection Rule whose endpoint "
                    "is in another region. Pick another endpoint or create a new one.",
    "dcrForeign": "This rule was not created by this solution. Deploying replaces ALL of its streams, destinations and "
                  "dataflows, and whatever it collects today stops. Choose Create new unless you mean to take it over.",
    "dcrRegionBad": "This rule is not in the workspace's region. A Data Collection Rule must be in its workspace's "
                    "region, so the deployment would fail. Pick another rule or create a new one.",
    "asimInfo": "ASIM (the Advanced Security Information Model) is Microsoft's common schema. Abstract events written "
                "into Microsoft's ASim tables reach the ASIM analytics rules, hunting queries and workbooks already in "
                "the workspace, with no change. Each schema adds one dataflow to the rule.",
    "asimNewWs": "New workspace with ASIM: Microsoft Sentinel creates the ASim tables about two minutes after it is "
                 "switched on. If the rule is created before then, Azure refuses it with InvalidOutputTable. Open the "
                 "failed deployment and select Redeploy with the same values. Nothing that already succeeded changes.",
    "lakeInfo": "The lake route sends events of the categories you choose to a table on the Auxiliary (data lake) plan "
                "instead of AbstractEventLogs_CL. Auxiliary is the cheapest plan. You can search it with KQL, but "
                "analytics rules and workbooks do not run on it. Events an ASIM route takes never go to the lake.",
    "vendorInfo": "For each entry you select, the rule also writes the matching Abstract events into a Microsoft table. "
                  "That is the vendor's own table (Okta and CrowdStrike with the transformation Microsoft publishes for "
                  "that connector), CommonSecurityLog, Syslog, AWSCloudTrail, or an ASIM table. Install the vendor's "
                  "solution from Content hub, and its parsers, analytics rules and workbooks read Abstract data. The "
                  "status of each vendor in the chosen workspace is read live below.",
    "vendorsNewWs": "A new workspace has no vendor tables or solutions yet. The deployment creates each selected "
                    "vendor's table. Install the vendor's solution from Content hub afterwards.",
    "contentInfo": "The deployment always registers the Abstract package and its content templates, so Content hub "
                   "lists them under Abstract Security for Microsoft Sentinel. Choose which items to install now, and "
                   "which analytics and automation rules to turn on. Choose them here, because every deployment sets "
                   "each rule on or off from this form, including one that adds a route later.",
    "dpInfo": "This deployment installs the content without the Azure resources (endpoint, rule, tables). The "
              "ASim_AbstractEvent parser it installs reads exactly the tables an earlier deployment stores events in. "
              "So it needs four settings of that deployment: Write mapped events into Microsoft's ASIM tables, Store "
              "each event once, Vendor tables and Store each vendor event once. Pick that deployment's Data Collection "
              "Rule and the form reads them from it. Nothing in those resources changes.",
    "dpUnreadable": "The rule's dataflows could not be read: no permission, or it has none. Answer the questions below "
                    "with what the earlier deployment set.",
    "pbUseDest": "The playbooks use the vendor account ID, the Abstract API key and the Abstract environment you gave "
                 "for the Abstract destinations on the Abstract app tab. This tab does not ask for them again.",
    "kvAccessPolicies": "This vault uses access policies, not Azure RBAC, so the Key Vault Secrets User grant has no "
                        "effect there. The playbooks do not need it to run: their key sits on their Abstract connections. "
                        "Pick a vault that uses Azure role-based access control to have the grant applied.",
    "kvRbac": "The deployment cannot read a secret you made, so it cannot put the key on the playbooks. After it, set "
              "the key on each abstractsecurity-<playbook> connection (Bearer and the key). It grants Microsoft Sentinel "
              "Responder on the workspace itself.",
    "kvRbacOff": "Grant the playbooks their roles is cleared. After the deployment, give each playbook's managed "
                 "identity Microsoft Sentinel Responder on the workspace yourself, or the playbooks cannot comment on "
                 "or update incidents.",
    "kvSecretConnectionKey": "With a secret you already have, the deployment cannot read the key. After it, set the key "
                             "on each of the three API connections abstractsecurity-Abstract-Enrich-Incident, "
                             "-Abstract-Verdict and -Abstract-Tune-At-Source (API connection > Edit API connection > "
                             "API key: Bearer and the key). Until then each playbook run fails with HTTP 401 and says so "
                             "on the incident. Choose a Key Vault option above to have the deployment set it.",
    "autoRoleOk": "A Microsoft Sentinel Automation Contributor assignment exists on this resource group. Check that "
                  "Azure Security Insights holds it (app ID 98785600-1bb7-4fb9-b9fa-19afe2c8a360).",
    "autoRoleMissing": "No Microsoft Sentinel Automation Contributor assignment was found on this resource group. "
                       "Sentinel needs it to run playbooks from automation rules. Tick the grant below, or grant it "
                       "yourself in Cloud Shell: az role assignment create --assignee 98785600-1bb7-4fb9-b9fa-19afe2c8a360 "
                       "--role \"Microsoft Sentinel Automation Contributor\" --scope <this resource group's ID>.",
    "autoRoleGrantScope": "The deployment assigns Microsoft Sentinel Automation Contributor to Azure Security Insights, "
                          "scoped to this resource group and nothing wider. Your account needs Owner or User Access "
                          "Administrator here. The form found the object ID in Microsoft Graph; if it could not, enter it "
                          "below.",
    "autoRoleSkipped": "Without the role, the two automation rules are skipped. The playbooks, their keys and their roles "
                       "still deploy, and nothing fails. Run the deployment again after the role is granted to add the "
                       "rules.",
    "contentsIntro": "Everything this solution can install, by name. What you turned off on the other tabs is not "
                     "installed. A rerun updates these items in place under fixed names, so it never makes a second copy. "
                     "Turning a part off later does not delete what an earlier run installed: the deployment adds and "
                     "updates, and never deletes. Remove items with the installer, abstract-sentinel remove.",
    "listRulesNote": "Every deployment sets each rule on or off from the Content tab, so make that change there, not in "
                     "Sentinel. A rule edited in Sentinel is reset on the next run; duplicate it to keep your own version.",
    "off": "Not used by what you chose on Basics, so nothing on this tab is deployed. Go to Review + create, or go back "
           "to Basics and change the choice.",
}

# The text after the form's description on Basics.
DESCRIPTION = ("Choose the resource group that holds your Sentinel workspace, or a new one. Each field's help says what "
               "it does, what it creates, what we recommend and why, and what to watch for.")


def render(name: str) -> str:
    """The tooltip of one control: its four parts as plain sentences, in order."""
    entry = HELP[name]
    return " ".join(entry[p].strip() for p in PARTS)


def info(name: str) -> str:
    """The text of one fixed info box or text block."""
    return INFO[name]
