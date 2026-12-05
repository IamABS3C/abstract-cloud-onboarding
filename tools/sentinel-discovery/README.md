# Sentinel inventory kit

This kit lists what is in your Microsoft Sentinel workspace, so Abstract can build your source list from it. It only reads. Nothing in Azure is created, changed or deleted.

## What it reads

- Workspace settings: Log Analytics pricing tier and commitment level, the Sentinel pricing tier, daily cap, retention, dedicated cluster, linked services, and the other workspaces you can see.
- Every table: billable and free GB over the last 30 days, plan (Analytics, Basic, Auxiliary), retention, and whether it is a classic table or a DCR-based one.
- Data connectors: the connected connectors, the newer codeless connector definitions, and the connector templates installed from Content Hub. Each one gets a last-data time from the Usage table and, where available, its health from SentinelHealth.
- Content Hub solutions: name, installed version, latest version and whether an update is available.
- Data collection rules: every dataflow (input stream, output table, transformation, destination, endpoint), every data source, every endpoint, and which machines (VMs, Arc servers) are associated with which rule.
- Agents: each computer's last heartbeat, agent type (Azure Monitor Agent or the legacy agent), and OS.
- CEF and Syslog senders for one full day: vendor, product, sending device, collector host and facility.
- Analytics rules: name, kind, enabled, severity, schedule, and the tables and ASIM functions each rule query names.
- Workspace functions and saved searches: custom and ASIM parsers (with their ASIM schema), hunting queries and saved queries, and the tables, functions and watchlists each one names. Together with the rules this shows which detections read a table directly or through a parser.
- Sentinel settings: whether UEBA, entity analytics, anomalies and Eyes On are on, and which tables UEBA reads.
- Data export rules: tables the workspace already copies to an Event Hub or storage account.
- Watchlists (definitions only, never their items) and automation rules (with the playbooks they run).
- Playbooks (Logic Apps triggered by Sentinel) in the subscriptions it searches.
- Workbooks saved for this workspace in its subscription, and the tables and functions their queries name (the query text itself is not written out). Summary rules and the tables they read.
- Benefits already applied to your bill (Microsoft 365 E5 data grant, Defender for Servers), from the Operation table. The Usage table does not show these, so billable volume alone overstates cost.
- Microsoft's own SOC optimization recommendations, including the tables Microsoft found unused in the last 30 days.
- Whether the Sentinel data lake is onboarded (the resource onboarding creates).
- What decides how the Abstract templates are set up (kit 1.2):
  - Licence counts from Microsoft Entra ID (for example Microsoft 365 E5 and E7), to estimate the Microsoft Sentinel data grant. Counts only: no user names.
  - Whether ordinary users may register applications, which decides who creates the Abstract app registration.
  - What the person running the kit is allowed to do on the workspace resource group (deploy, assign roles). It changes nothing.
  - Resource locks on the subscription and the workspace resource group.
  - Microsoft Defender for Cloud plans switched on, per subscription (Defender for Servers Plan 2 brings its own data allowance).
  - Azure Monitor Private Link Scopes and their ingestion mode, which decide whether Abstract can reach the endpoint from the internet.
  - Azure Policy assignments that apply to the workspace resource group, with the ones that could block a deployment flagged.
  - Key vaults that could hold the Abstract app secret (names and settings only; no secrets are read).
- What earlier versions missed (kit 1.3). Each of these files has a `State` column. When a read finds nothing, the file still holds one row that says which kind of nothing it is: `none` (read, and there is nothing), `not enabled` (the feature is off, for example a table that does not exist) or `not readable` (a permission or API error, also listed in `read_errors.csv`). An empty result is never written as an empty file.
  - Microsoft Sentinel auditing: the audited changes of the last 7 days by operation, resource type and status, and whether auditing is on at all (the diagnostic setting on Microsoft Sentinel). Microsoft audits analytics rules only.
  - Data collection rule errors: the DCRLogErrors rows of the last 7 days by rule, input stream and operation (the error messages are not written), and for every rule the kit lists whether its error logs go to this workspace, somewhere else or nowhere.
  - The dedicated cluster: the one the workspace is linked to, and every cluster visible, with its commitment tier (GB per day), billing type, whether a customer-managed key is set, availability zones and the workspaces linked to it.
  - Workspace transformation rules (the DCR of kind WorkspaceTransforms that points at this workspace, one row per table it transforms) and split tables, the tables whose name ends in `_SPLT` that a Microsoft Sentinel split rule writes to the data lake.
  - Microsoft Sentinel scoping: the tables whose schema has the `SentinelScope_CF` column that scoping tags rows with. The table list the kit already reads carries each table's columns, so this costs no extra call on a normal workspace.
  - Azure Lighthouse: for each subscription searched (first 50), the tenant that manages it and the roles it holds, or none. Principal names are not written.
  - Workspace manager: whether this workspace is a workspace manager parent, and its member workspaces. Microsoft points workspaces onboarded to the Defender portal to Microsoft Defender multitenant management instead; the file says so.
  - Standard (single-tenant) Logic Apps, beside the Consumption playbooks. Every Standard app is listed, because their workflows and triggers are not read.
- What fills the largest tables: for up to 15 of the biggest Analytics-plan tables, the volume behind two columns each over one day (for example SecurityEvent by event ID, AzureDiagnostics by resource provider and category). Basic, Auxiliary and data lake tables are never read this way, because those queries are charged.

## Who can run it

The account needs these built-in roles. Reader roles only.

- Microsoft Sentinel Reader, on the resource group that holds the Sentinel workspace.
- Log Analytics Reader, on the same resource group.
- Reader (or Monitoring Reader), on each subscription that holds data collection rules, Sentinel workbooks, data collection endpoints, or the servers that send logs.

- Global Reader in Microsoft Entra ID, only for the licence counts and the app-registration setting. Without it those two reads are recorded as not read and everything else still runs; `-SkipEntra` leaves them out entirely.

Assign them at resource group or subscription level. Microsoft recommends the resource group for the Sentinel roles. If a role is missing, the script keeps going and tells you which role would fill the gap.

Connector and rule health come from the SentinelHealth table. It exists only if "Auditing and health monitoring" is on in Sentinel settings. If it is off, those two files are empty and the script says so. That is not an error.

## How to run it

Azure Cloud Shell is the easiest place. It already has PowerShell 7 and the Azure CLI.

1. Open Cloud Shell in the Azure portal and pick PowerShell.
2. Upload `Get-SentinelInventory.ps1` (Manage files > Upload).
3. Run:

   ```powershell
   ./Get-SentinelInventory.ps1 -SubscriptionId <subscription id> -ResourceGroup <resource group> -WorkspaceName <workspace name>
   ```

4. Download the zip it names at the end (Manage files > Download).

You can also run it on a Linux or macOS machine with PowerShell 7 and the Azure CLI, after `az login`. A Windows machine should work but was not tested.

Options:

- `-Days 30` sets the look-back window for volume, health, agents and rules (1 to 90).
- `-DeviceDays 1` sets the window for the CEF and Syslog breakdowns. Leave it at 1.
- `-GraphSubscriptionId <id>,<id>` limits the rule and endpoint search to those subscriptions. By default it searches every subscription you can see.
- `-SkipRuleQueryText` leaves the KQL text of your analytics rules out of the output. The rule-to-table mapping is still produced.
- `-SkipContentQueryText` leaves the KQL text of your functions, hunting queries and saved queries out of the output. The content-to-table mapping is still produced.
- `-SkipEntra` skips the two Microsoft Entra reads (licence counts, the app-registration setting).
- `-ProfileTopTables 15` sets how many of the largest Analytics-plan tables are broken down (0 turns it off). `-ProfileDays 1` sets that window.

It needs no PowerShell modules and no Azure CLI extensions. Every read goes through `az rest`. Besides Azure Resource Manager, Resource Graph and Log Analytics, it reads exactly two Microsoft Graph endpoints (`subscribedSkus` and `policies/authorizationPolicy`), both read-only. The script also runs `az account show` and `az version`, only to check that you are signed in and to record the CLI version.

## Time and cost

Expect a few minutes. Kit 1.3 adds one read per data collection rule (up to 500), per subscription searched (up to 50) and per delegated role, so a tenant with many rules takes longer; the lab run made 84 Azure calls. The longest parts are the table breakdowns and the CEF and Syslog breakdown, because it reads one full day of those tables. On a busy workspace that can take several minutes.

Queries against Analytics-plan tables are not charged by data scanned. Queries against Basic or Auxiliary tables are. If CommonSecurityLog or Syslog is on the Basic or Auxiliary plan, the one-day breakdown is charged for the data it reads. Keep `-DeviceDays` at 1.

## What to send back

Send the zip. Abstract turns it into a discovery report: one workbook with the workspace at a glance, every table with its daily volume and a suggested route, the devices sending CEF and Syslog, connectors and their health, agents, collection rules and detections. You then set a decision for each table in that workbook.

The zip holds:

- One CSV per area, with fixed column names: `workspace.csv`, `workspaces_visible.csv`, `subscriptions_in_scope.csv`, `linked_services.csv`, `tables.csv`, `usage_daily.csv`, `data_connectors.csv`, `data_connector_definitions.csv`, `data_connector_templates.csv`, `connector_health.csv`, `content_hub_solutions.csv`, `dcr_dataflows.csv`, `dcr_datasources.csv`, `dces.csv`, `dcr_associations.csv`, `agents.csv`, `cef_senders.csv`, `syslog_senders.csv`, `analytic_rules.csv`, `rule_table_map.csv`, `analytic_rule_health.csv`, `workspace_functions.csv`, `content_table_map.csv`, `sentinel_settings.csv`, `data_exports.csv`, `watchlists.csv`, `automation_rules.csv`, `table_profile.csv`, `benefits_used.csv`, `soc_recommendations.csv`, `summary_rules.csv`, `workbooks.csv`, `playbooks.csv`, `licenses.csv`, `tenant_settings.csv`, `caller_permissions.csv`, `locks.csv`, `defender_plans.csv`, `private_link_scopes.csv`, `policy_assignments.csv`, `key_vaults.csv`, and from kit 1.3 `sentinel_audit.csv`, `dcr_log_errors.csv`, `dcr_error_logging.csv`, `dedicated_clusters.csv`, `workspace_transforms.csv`, `split_tables.csv`, `sentinel_scope_tables.csv`, `lighthouse.csv`, `workspace_manager.csv`, `logic_apps_standard.csv`.
- `read_errors.csv`: everything that could not be read, why, and the role that would grant it.
- `summary.json`: totals, the status of each area, and the API versions used.

The files contain names and IDs of Azure resources, computer names and IP addresses from Heartbeat, device vendor and product names, your analytics rule queries, and your function, hunting and saved query text. `table_profile.csv` holds the values of the two grouping columns for each profiled table (for example event IDs, application names, resource provider names); it holds counts and sizes, never whole records. `lighthouse.csv` holds the tenant ID and name of any organization that manages one of your subscriptions through Azure Lighthouse, and the roles it holds, never the names of its people. They contain no log records, and no watchlist items or names and e-mail addresses of the people who created content. Connector credentials and authentication settings are never written out.

## If you prefer not to run a script

- `queries.kql` has the same queries to paste into Sentinel > Logs one at a time, plus Resource Graph queries and the `az rest` reads. Export each result to CSV.
- `Sentinel-Inventory-Workbook.json` is a workbook. In Sentinel, open Workbooks > Add workbook > Edit > Advanced editor, choose Gallery Template, paste the file, and select Apply. Each grid has Export to Excel. Saving the workbook needs the Workbook Contributor role.

The workbook covers volumes and list cost per table, benefits applied, connectors and health, collection rules, agents, CEF and Syslog senders, rule health, Sentinel workbooks, playbooks and the data lake marker. Only the script collects the Content Hub list, the full analytics rule list, workspace functions and ASIM parsers, hunting queries, UEBA settings, Microsoft's SOC optimization list, the table breakdowns, and which detection reads which table, and everything listed under kit 1.3 above.

## Assessment catalog (for the installer)

`assessment-catalog.json` lists every query behind the four Abstract workbooks' new tiles (Operations, Detection & Response,
Cost & Value, Discovery & Assessment). It is generated by `tools/sentinel-solution/content/workbooks/suite.py` from the same
definitions as the workbooks, so the installer and the workbooks cannot drift: never edit it by hand, run `python3 suite.py`.

Shape:

```json
{
  "version": 1,
  "generated_by": "tools/sentinel-solution/content/workbooks/suite.py",
  "placeholders": {"{Workspace}": "...", "{TimeRange}": "...", "...": "..."},
  "defaults": {"PricePerGB": "4.3", "ReductionPct": "30", "KeepPct": "20", "TimeRange": "7d"},
  "workbooks": {"operations": {"title": "...", "file": "abstract-operations.json", "content_id": "<guid>"}, "...": {}},
  "entries": [
    {
      "id": "c-dup-pairs",               // the workbook step name; unique
      "workbook": "cost", "tab": "dup",  // where the tile is shown
      "title": "Overlapping pairs, last day (Measured)",
      "engine": "la",                    // la = Log Analytics KQL, arg = Resource Graph KQL, arm = ARM GET, merge = join of two entries
      "query": "...",                    // la/arg: KQL text; arm: {"path": "{Workspace}/...", "urlParams": [...], "transformers": [jsonpath]};
                                         // merge: {"merges": [{"leftTable": "<entry id>", "rightTable": "<entry id>", ...}], "projectRename": [...]}
      "visualization": "table",
      "next_step": "what to do with a finding",
      "empty_means": "what an empty result means (the tile's no-data message)",
      "control": "KQL whose count proves an empty result is real (or null)",
      "expect_empty": "why empty is a valid result here (or null)",
      "role": "role the read needs",
      "cost": "whether the read is charged"
    }
  ]
}
```

Placeholders an installer fills before running a query: `{Workspace}` (workspace resource id), `{Subscription}`
(`/subscriptions/<id>`), `{TimeRange}` (for example `> ago(7d)`), `{TimeRange:start}` and `{TimeRange:end}` (datetimes, for
example `ago(7d)` and `now()`), `{PricePerGB}`, `{ReductionPct}` and `{KeepPct}` (numbers as strings; defaults above).
Log Analytics entries run with `az monitor log-analytics query -w <customerId> --timespan P<days>D`; Resource Graph entries
with `az graph query --subscriptions <id>`; ARM entries with `az rest --method get` and the entry's JSONPath (`$.value`, or
`$.value[?(@.<field>)]` to keep rows that have the field). A merge entry needs its two data entries run first.

Two runners use it and show how:
- `tools/sentinel-solution/content/workbooks/suite_gate.py`: runs every entry against a workspace and fails on any error or
  on an empty result whose control does not prove it (lab evidence 356 and 357).
- `compare.py` (this folder): the assessment output. It runs the catalog, reads the analytics rules, hunting queries and
  automation rules from Azure Resource Manager, and writes `assessment.json` (for the installer) and `assessment.html`
  (to show): the comparison of Abstract and Sentinel in four roles, the four scenarios and the phased plan, routing options per
  source family with the enabled rules that read each one, portability counts, the SOC scorecard and duplicate data. Every
  number carries `label`: Measured or Modelled. Abstract capability text comes only from
  `tools/sentinel-solution/content/workbooks/facts/assessment-facts.json`, where each statement has its source line.

```bash
python3 compare.py --workspace-resource /subscriptions/<sub>/resourceGroups/<rg>/providers/Microsoft.OperationalInsights/workspaces/<name> \
    --days 7 --out-dir ./assessment [--price-per-gb 4.3 --reduction-pct 30 --keep-pct 20]
```

## Source coverage

The Discovery & Assessment workbook's **Source coverage** tab, the `source_coverage` section of `assessment.json` and the
Source coverage cards in `assessment.html` show every source that reaches the workspace through generic ingestion: CEF
(`CommonSecurityLog`), `Syslog`, forwarded Windows events (`WindowsEvent`) and custom tables (`_CL`, Abstract's own tables
left out). For each source: GB a day (`_BilledSize`), the share unparsed, which of user, host, IP, action and outcome are
empty, the users and hosts it touches, whether they match the identity and asset data in the workspace (IdentityInfo,
SigninLogs, AADSignInEventsBeta, Heartbeat, DeviceInfo, watchlists), and two collection gaps: hosts in the asset and sign-in
data that send no logs, and sources sending only part of their events (read from the parsed action; a source whose action is
not parsed is reported as "event types unknown", never as "allow only"). Every number is Measured.

- `source_coverage.py` holds the KQL (suite.py builds the tiles from it, so the installer runs the same queries through the
  catalog) and the report-side join: the analytics rules and hunting queries that read each source, parsers in the workspace,
  whether the Content hub solution is installed and what it ships (from `contentProductPackages`).
- `source-coverage.json` is the recognition table: vendor and product strings measured in a real workspace, the Content hub
  solution and parser for each, and the Abstract integration from `INTEGRATION-INDEX.md`. A card says "Abstract has an
  integration for this source" only when that name is in the committed snapshot of the index and is not a generic collector;
  every other source says "Abstract builds this integration on request." Refresh the snapshot with
  `python3 source_coverage.py --refresh-index <path>/INTEGRATION-INDEX.md`, then run suite.py.
- The value score ranks sources: 35 for volume, 35 for the unparsed share, 30 for users and hosts touched. Rule coverage is
  listed beside it in the report and is not in the score, because Log Analytics cannot read rule queries and the workbook and
  the report must rank the same way.
