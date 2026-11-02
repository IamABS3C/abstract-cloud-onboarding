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

## Who can run it

The account needs these built-in roles. Reader roles only.

- Microsoft Sentinel Reader, on the resource group that holds the Sentinel workspace.
- Log Analytics Reader, on the same resource group.
- Reader (or Monitoring Reader), on each subscription that holds data collection rules, data collection endpoints, or the servers that send logs.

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

It needs no PowerShell modules and no Azure CLI extensions. Every read goes through `az rest`. The script also runs `az account show` and `az version`, only to check that you are signed in and to record the CLI version.

## Time and cost

Expect a few minutes. The longest part is the CEF and Syslog breakdown, because it reads one full day of those tables. On a busy workspace that can take several minutes.

Queries against Analytics-plan tables are not charged by data scanned. Queries against Basic or Auxiliary tables are. If CommonSecurityLog or Syslog is on the Basic or Auxiliary plan, the one-day breakdown is charged for the data it reads. Keep `-DeviceDays` at 1.

## What to send back

Send the zip. Abstract turns it into a discovery report: one workbook with the workspace at a glance, every table with its daily volume and a suggested route, the devices sending CEF and Syslog, connectors and their health, agents, collection rules and detections. You then set a decision for each table in that workbook.

The zip holds:

- One CSV per area, with fixed column names: `workspace.csv`, `workspaces_visible.csv`, `subscriptions_in_scope.csv`, `linked_services.csv`, `tables.csv`, `usage_daily.csv`, `data_connectors.csv`, `data_connector_definitions.csv`, `data_connector_templates.csv`, `connector_health.csv`, `content_hub_solutions.csv`, `dcr_dataflows.csv`, `dcr_datasources.csv`, `dces.csv`, `dcr_associations.csv`, `agents.csv`, `cef_senders.csv`, `syslog_senders.csv`, `analytic_rules.csv`, `rule_table_map.csv`, `analytic_rule_health.csv`.
- `read_errors.csv`: everything that could not be read, why, and the role that would grant it.
- `summary.json`: totals, the status of each area, and the API versions used.

The files contain names and IDs of Azure resources, computer names and IP addresses from Heartbeat, device vendor and product names, and your analytics rule queries. They contain no log records. Connector credentials and authentication settings are never written out.

## If you prefer not to run a script

- `queries.kql` has the same queries to paste into Sentinel > Logs one at a time, plus Resource Graph queries and the `az rest` reads. Export each result to CSV.
- `Sentinel-Inventory-Workbook.json` is a workbook. In Sentinel, open Workbooks > Add workbook > Edit > Advanced editor, choose Gallery Template, paste the file, and select Apply. Each grid has Export to Excel. Saving the workbook needs the Workbook Contributor role.

The workbook does not include the Content Hub list or the full analytics rule list. Only the script collects those two.
