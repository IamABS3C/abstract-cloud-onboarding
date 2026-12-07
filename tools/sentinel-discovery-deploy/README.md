# Sentinel discovery

One Azure deployment that runs the read-only Sentinel inventory kit against one workspace from inside your own subscription, and writes the results to a storage account you own: a zip, one CSV per area, and a self-contained HTML report.

You do not need to install anything or run a script. Everything is embedded in the template, and nothing is downloaded from a repository at deploy time.

## What it deploys

All of these go in the resource group you deploy into, except the role assignments noted below.

| Resource | Purpose |
|---|---|
| User-assigned managed identity `abstract-sentinel-discovery-<id>` | The identity the discovery runs as |
| Storage account (`absdisc<id>`, or your name), container `sentinel-discovery` | Holds the output. Public blob access and shared-key access are off |
| Deployment script `sentinel-discovery-inventory-<id>` (Azure PowerShell) | Runs `Get-SentinelInventory.ps1`, unchanged, with `-SkipEntra` |
| Deployment script `sentinel-discovery-report-<id>` (Azure CLI) | Builds `report.html` from the inventory |
| Workbook `Sentinel inventory (<workspace>)` | The kit's workbook, attached to the workspace. Optional (`deployWorkbook`) |

Azure also creates a temporary storage account and container instance for each deployment script, and removes them when the script succeeds. If a script fails they stay, so you can debug it, until `scriptRetention` expires (1 day by default; Azure allows 1 to 26 hours). The output in your storage account is not affected.

Role assignments for the identity:

| Role | Scope |
|---|---|
| Reader, Microsoft Sentinel Reader, Log Analytics Reader | The workspace's resource group |
| Reader | The workspace's subscription (`assignSubscriptionReader`, on by default) |
| Storage Blob Data Contributor | The output container only |

The person deploying also gets Storage Blob Data Reader on the output container (`grantDeployerBlobRead`), because shared keys are off and the Owner role alone cannot read blobs.

The identity cannot hold Entra Global Reader, so the kit runs with `-SkipEntra`. Licence counts and the app-registration setting are not in the report; it says so. Benefits Microsoft actually applied come from the workspace and are included.

## Who can deploy it

Owner, or Contributor plus Role Based Access Control Administrator (or User Access Administrator), on the resource group you deploy into, on the workspace's resource group, and on its subscription if `assignSubscriptionReader` is on. The `Microsoft.ContainerInstance` resource provider must be registered in the subscription.

## Deploy in the Azure portal, on its own

1. In the portal, search for **Deploy a custom template** and open it.
2. Select **Build your own template in the editor**.
3. Select **Load file**, choose `azuredeploy.json` from this folder, then select **Save**.
4. Choose the subscription and a resource group for the discovery resources. A new, dedicated resource group makes clean-up simple.
5. Set **Workspace Name**. If the workspace is in another resource group, set **Workspace Resource Group** too, and **Workspace Subscription Id** if it is in another subscription.
6. Leave **Send To Abstract** set to `false` unless you have agreed otherwise. See [What leaves your tenant](#what-leaves-your-tenant).
7. Select **Review + create**, then **Create**.

Expect 5 to 15 minutes. Most of that is waiting for the role assignments to take effect and for the containers to start.

From a shell, in this folder:

```bash
az deployment group create -g <discovery-resource-group> -n sentinel-discovery \
  --template-file azuredeploy.json \
  --parameters workspaceName=<workspace> workspaceResourceGroup=<workspace-resource-group>
```

To run the discovery again later, redeploy. The default `forceUpdateTag` re-runs it every time, and each run writes to a new folder.

## Open the report

1. Open the storage account in the portal, then **Containers** > `sentinel-discovery` > `runs` > your workspace > the run's timestamp.
2. If the portal says you lack permission, switch **Authentication method** to **Microsoft Entra user account** at the top of the container.
3. Select `report.html` and **Download**, then open the file in a browser. It needs no network access.

From a shell, using the deployment's `runPrefix` output:

```bash
az storage blob download --auth-mode login --account-name <storage-account> -c sentinel-discovery \
  -n <runPrefix>/report.html -f report.html
```

Each run's folder holds:

| Blob | Contents |
|---|---|
| `report.html` | The report |
| `inventory.zip` | Everything below in one file. This is what the kit normally asks you to send |
| `csv/*.csv` | One file per area |
| `summary.json` | Totals, the status of each area, API versions |
| `read_errors.csv` | Everything that could not be read, why, and the role that would grant it |
| `prices.json` | Every list price used, with its request URL and retrieval time |
| `inventory.log`, `report.log` | What each script did |

The deployment fails rather than producing a partial inventory if the roles have not taken effect after `rbacWaitMinutes`.

## Use it as a module of the Abstract Security for Microsoft Sentinel solution

Add this to a Bicep file that sits next to the solution. It does not change the solution, and the solution does not depend on it:

```bicep
module discovery '../azure-sentinel-discovery/main.bicep' = {
  name: 'sentinel-discovery'
  params: {
    location: location
    workspaceName: workspaceName
    // sendToAbstract and abstractSasUrl stay off unless the customer has agreed
  }
}

output discoveryReport string = discovery.outputs.reportBlobUrl
```

With no resource group given, the workspace is taken to be in the resource group the module deploys to. Run it after the workspace exists. On a workspace created in the same deployment there is nothing to read yet: usage appears after its first complete day.

## What it reads

The kit's own [README](../../../tools/sentinel-discovery/README.md) lists every read. In short: workspace settings, tables and their volumes, plans and retention, data connectors, Content hub solutions, data collection rules, agents, CEF and Syslog senders, analytics rules, workspace functions and hunting queries with the tables they read, UEBA settings, SOC optimization recommendations, data export rules, watchlist definitions, automation rules, playbooks, workbooks, summary rules, benefits applied, data lake state, resource locks, Defender plans, private link scopes, policy assignments and key vault names.

Every request is a GET to Azure Resource Manager, or a read-only POST to Resource Graph or to the Log Analytics query API. The kit refuses anything else before the call is made, and the stand-in for `az` in the container refuses it again.

Queries against Basic or Auxiliary tables are charged per GB scanned. The kit never profiles those tables. It does read one day of `CommonSecurityLog` and `Syslog` if they are on one of those plans; keep `deviceDays` at 1.

## What it never touches

- Tables, data, retention, plans, the pricing tier or any setting of the workspace.
- Analytics rules, automation rules, hunting queries, incidents, watchlists, workbooks already there, data connectors, functions or parsers.
- Data collection rules, endpoints and agents.
- Anything in Microsoft Entra ID. It makes no Microsoft Graph call.
- Secrets. It lists key vault names and settings only, and never reads a secret. Connector credentials are not written out.

The template does write two things outside the resource group you deploy into, both of them bookkeeping on the target side: the role assignments above, and the deployment-history records of the two small modules that create them. `teardown.sh` removes both.

## What leaves your tenant

**By default, nothing.** The output stays in your storage account.

Two things reach out of the deployment script containers:

- The report asks the anonymous [Azure Retail Prices API](https://prices.azure.com/api/retail/prices) for list prices. The request carries only the name of the workspace's region.
- Only if you set `sendToAbstract` to `true` and give a SAS URL: `inventory.zip` and `report.html` are sent over HTTPS to that URL, and nothing else. The SAS URL is passed as a secure value and is not written to the logs.

Those two files hold the names and IDs of Azure resources, table volumes, computer names and IP addresses from Heartbeat, device vendor and product names, and the KQL text of your rules, functions and hunting queries. Set `skipRuleQueryText` and `skipContentQueryText` to leave the KQL text out. They hold no log records, no watchlist items, no names or e-mail addresses of the people who created content, and no credentials.

## Reading the cost section

The TCO section is an estimate: measured volumes from the Usage table, multiplied by list prices from the Azure Retail Prices API for the workspace's region, each shown with its request URL and retrieval date. It excludes enterprise discounts and Abstract's own subscription, and the reduction percentages are scenario inputs. If the prices API cannot be reached, the report uses a pinned eastus list and says so at the top of the price table.

## Remove it

```bash
./teardown.sh <discovery-resource-group>         # shows what would be removed
./teardown.sh <discovery-resource-group> --yes   # removes it
```

It removes the identity's role assignments on the workspace's resource group and subscription, their deployment-history records, and then the discovery resource group with every report in it.

Since round 6 `teardown.sh` hands over to the one tool, abstract-sentinel, which runs the same steps (`deploy.sh` stays the
template's own deploy script, as for every template, and the tool can do the same):
`abstract-sentinel discovery remove --resource-group <discovery-resource-group>` (add `--what-if` to preview),
`abstract-sentinel discovery deploy --resource-group <group> --piece discovery-azure --param workspaceName=<name>`, and
`abstract-sentinel discovery report` downloads the run's report.html, inventory.zip and log. The same installer opens straight
at Discovery: `curl -fsSL <base>/_cli/abstract-sentinel/install.sh | bash -s -- --start discovery`, or in PowerShell
`& ([scriptblock]::Create((irm <base>/_cli/abstract-sentinel/install.ps1))) -Start discovery`. `scripts/build-report.sh` and
`payload/run-inventory.ps1` stay: they are what the template runs inside Azure, and the inventory script they carry is the same
file the local `discovery inventory` runs (test_cli.py checks the bytes).

## Maintain it

`azuredeploy.json` and `payload/` are generated. After changing the kit, `main.bicep`, or anything in `scripts/` or `report/`, run `python3 build.py`. `python3 build.py --check` fails if they are stale or too large for Azure's limits (32,000 characters of inline script, 64 KB of environment variables per container).
