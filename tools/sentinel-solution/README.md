# Abstract Security for Microsoft Sentinel: build and lab notes

The template itself is `templates/azure/azure-destination-sentinel-solution/`, and its customer README, parameter table and deploy button are generated from its `template.yml`. This folder holds what is not published: the content builder, the static checks, the lab scripts and the evidence. Parameter descriptions live in `template.yml` and in `main.bicep`; the table further down is historical.

One Azure Resource Manager deployment sets up everything needed to receive Abstract data in Microsoft Sentinel. That covers the ingestion stack, the routes into Microsoft's tables, and the Abstract content. Deploy it into the resource group that holds, or will hold, the Sentinel workspace.

## What it deploys

**Data plane.** It reuses the Azure Sentinel Destination template as a module rather than a copy.
- Log Analytics workspace with Microsoft Sentinel. It creates a new one, or uses one already in the resource group.
- Data Collection Endpoint (DCE).
- `AbstractEventLogs_CL`: one column per top-level key of the Abstract Common Schema (ACS) event, with `TimeGenerated` set from the event.
- Data Collection Rule (DCR). Its one input stream, `Custom-AbstractEventLogs_CL`, is the stream Abstract sends to.
- Monitoring Metrics Publisher for the Abstract app, scoped to the DCR only. Nothing wider.
- DCR error logging to `DCRLogErrors`.
- Optional routes on the same DCR:
  - ASIM: each event also goes to Microsoft's ASim table for its schema (Authentication, NetworkSession, Dns, AuditEvent, FileEvent, ProcessEvent, RegistryEvent, WebSession).
  - Store each event once (`excludeAsimFromAbstractTable`): keeps the events an ASim table or a main-rule vendor table stores out of `AbstractEventLogs_CL`, with or without ASIM (vendor tables also need `excludeNativeVendorsFromAsim`, on by default).
  - Lake: chosen event categories go to an Auxiliary-plan table.

**Vendor tables (`nativeVendors`).** For each vendor you list, the DCR unpacks the vendor's raw record from `event.original`. It then runs the transformation Microsoft publishes for that vendor's Sentinel connector and writes the result to the vendor's own table. Install the vendor's Content hub solution and its parsers, analytics rules and workbooks run unchanged on Abstract-delivered data.
- `okta`: writes to `OktaV2_CL`, the table of Microsoft's *Okta Single Sign-On* solution. The table is created if missing. The transformation is Microsoft's, unchanged, under MIT licence; see `NOTICE.md`. The lane takes an Okta event only when its `event.original` is an Okta System Log record (a `uuid` and an `eventType`): Abstract's Okta user-object and Okta Access Gateway records also carry vendor okta, and before 2026-11-27 they filled OktaV2_CL with empty rows (lab evidence 94 onward).

**Lanes that run only on their family's own rule (`laneFamilies`).** Each is proven on the Data Collection Rule side only, by posting captured records straight to the family rule in the lab (evidence 99 onward); Abstract-side routing, one Sentinel destination per rule, is not built yet.
- `windows-securityevent` (family `windows`, opt-in): Windows Security channel events into `SecurityEvent`, from every provider that writes that channel (so 1102, audit log cleared, from Microsoft-Windows-Eventlog too, with its UserData subject), from the Event XML in `event.original` (also inside an OpenTelemetry record's body) with `parse_xml` for System and one `extract()` per EventData name. `EventOriginId` carries the Abstract event id. Opt-in because the rows are billed as Analytics data and feed the Windows Security Events rules (new incidents), and the Defender for Servers Plan 2 500 MB daily allowance is documented for the Azure Monitor Agent only. An OpenTelemetry record with a structured body (no Event XML) is not taken.
- `crowdstrike-fdr` (family `endpoint`): CrowdStrike Falcon Data Replicator events into the eight ASim tables with Microsoft's own CSFDRv2 transformations, unchanged, each behind a prefix that selects the event names Microsoft's Replicator routes to that table; every other FDR event goes to `AbstractEventLogs_CL` (`crowdstrike-fdr-other`), so each lands once.
- `aws-vpcflow` (family `cloud`): default version 2 VPC Flow Logs lines into `AWSVPCFlow` with Microsoft's transformation, split by position. Transit Gateway flow logs use another field order and are left out.
- `zscaler-nss-web` (family `csl`): Zscaler NSS web logs into `CommonSecurityLog` as `Zscaler` / `NSSWeblog`, mapped from Abstract's parsed fields.
- `syslog-appliances` (family `syslog`): ISC BIND, Sophos XG Firewall and Veeam Backup & Replication lines into `Syslog`, selected by vendor and product. Cisco ISE, Cisco Meraki, WatchGuard and Veeam ONE are not in it: no parsed capture exists to prove them.
- `cisco-umbrella` (family `saas`): Umbrella web, DNS and cloud firewall CSV lines into `CiscoUmbrellaWebTraffic_CL`, `CiscoUmbrellaDNS_CL` and `CiscoUmbrellaCloudFirewall_CL` with Microsoft's transformations, the quoted fields taken in order; each log type is told apart by the shape of its line. Fields are read as RFC 4180 writes them: a doubled quote inside a field is one quote and does not split the field (transformations have no `parse_csv`, so a regex does it).
- `crowdstrike-hosts` stays available but is no longer a default: no rule or workbook of Microsoft's CrowdStrike solution reads `CrowdStrikeHostsV2_CL`, only its parser does.

**Content package.** The package record (`contentPackages`) and one `contentTemplate` per item, so Content hub lists the content under *Abstract Security for Microsoft Sentinel*. Each item below is also installed and linked to the package by metadata. Every item has its own switch.

| Item | Installed as |
|---|---|
| Data connector tile *Abstract Security* | Status is a query on `AbstractEventLogs_CL` plus Abstract rows in the ASim tables |
| Parser `ASim_AbstractEvent` | Workspace function, used by the hunting queries and workbooks |
| Analytics rule *Abstract Security - High or Critical event* | Disabled. Reads `AbstractEventLogs_CL` and the ASim tables directly |
| Analytics rule *Abstract Security - Repeated auth failures followed by success* | Disabled. Reads `AbstractEventLogs_CL` and `ASimAuthenticationEventLogs` directly |
| Analytics rule *Abstract Security - Finding* | Disabled. Reads Abstract findings in `ASimAlertEventLogs` (asim-alert lane), one alert per finding |
| Health rule *Abstract Security - Data stopped arriving* | Disabled. One alert per source and table that sent at least 20 events in two days and has been quiet 3 to 4 hours, so each silence alerts once. Proven on the lab's real silences: `lab/evidence/75-health-rules.json` |
| Health rule *Abstract Security - New source seen* | Disabled, Informational. One alert per source whose first event in 14 days arrived in the last hour |
| Health rule *Abstract Security - Ingestion errors* | Disabled. Reads `DCRLogErrors` for the Abstract stream; one alert per rule, stream and operation with errors in the last hour |
| Hunting queries *Rare or newly-seen product*, *High cumulative-risk identities*, *Daily volume and aggregation summary*, *Sources stored only in the Abstract table* | Saved searches |
| Workbook *Abstract Security for Microsoft Sentinel* (tabbed) | Shared workbook |
| Playbooks *Abstract-Enrich-Incident*, *Abstract-Verdict*, *Abstract-Tune-At-Source* | Logic Apps with a Sentinel API connection |
| Automation rule *Abstract Security - Label Abstract incidents* | Disabled |
| Automation rules *Run ASTRO Verdict* and *Tune at source* | Disabled, and off unless `deployPlaybookAutomationRules` is true |

The analytics rules call no workspace function: not `ASim_AbstractEvent`, `_Im_*` or the `im*` parsers. Defender custom detections cannot call workspace functions, so this removes that blocker; running them as Defender custom detections has not been tested. Each rule reads both the Abstract table and the ASim tables, because with one copy on, ASIM-mapped events are only in the ASim tables. Abstract rows in the ASim tables carry `AdditionalFields.AbstractEventId`.

Every rule projects `SentinelScope_CF` (with `column_ifexists`), so with Sentinel scoping (row-level access control in the Defender portal) an alert keeps its rows' scope and scoped analysts can see it. Microsoft: https://learn.microsoft.com/defender-xdr/scoping. The health rules share one table list, `content/rules/_abstract-rows.kql`, which the build puts in front of each of them.

Not included:
- The Competitive & TCO workbook. It is no longer in the content pack either; the only copy is `tools/sentinel-solution/private/` (gitignored, never published).
- The Insights & Detections API connector. Its Logic App is not part of this solution.
- The Security Copilot plugin and agent. They are YAML, which ARM cannot deploy.

## Deploy in the Azure portal

1. Open **Deploy a custom template** in the Azure portal.
2. Choose **Build your own template in the editor**, then **Load file**, and load `azuredeploy.json`. Select **Save**.
3. Choose the subscription and the resource group of the Sentinel workspace, fill in the parameters below, and select **Review + create**.

The guided form (`createUiDefinition.json`) needs both files reachable over HTTPS: the portal opens it from `https://portal.azure.com/#create/Microsoft.Template/uri/<encoded azuredeploy.json URL>/createUIDefinitionUri/<encoded createUiDefinition URL>`, with the two files hosted wherever your organisation keeps deployment files (for example a storage account). You can also paste `createUiDefinition.json` into the portal's **Create UI Definition sandbox** to preview the form. Its steps are:

1. **Basics**: the workspace.
2. **Abstract app**: the service principal, picked or created.
3. **Data collection**: the endpoint, rule and table options, and Store each event once.
4. **ASIM**: the schemas.
5. **Data lake**.
6. **Vendor tables**.
7. **Content**: the switches.
8. **Playbooks**.

`form/build_forms.py` generates the form, and the Template Spec fallback in `content/template-spec/`. See `form/README.md`.

From a shell, in this folder:

```bash
./deploy.sh RESOURCE_GROUP --parameters @my.parameters.json          # preview (what-if), changes nothing
./deploy.sh RESOURCE_GROUP --yes --parameters @my.parameters.json    # deploy
```

When it finishes, enter three of the outputs in the Abstract **Azure Sentinel Destination**, along with the app's Client ID, Client Secret and Tenant ID:
- `dataCollectionRuleImmutableId` goes in **Data Collection Rule ID**.
- `dataCollectionEndpointUrl` goes in **Data Collection Endpoint**.
- `logStreamName` goes in **Log Stream Name**.

### New workspace with ASIM on: the first deployment can stop on InvalidOutputTable

Microsoft Sentinel creates the ASim tables about two minutes after it is switched on. If the Data Collection Rule is created before they exist, Azure refuses it with `InvalidOutputTable`. Deploy again with the same inputs. In the portal, open the failed deployment and select **Redeploy**. `deploy.sh` does this by itself: it waits 3 minutes and runs once more. A redeploy changes nothing that already succeeded, and the DCR keeps its immutable ID.

This is a documented rerun, not a wait built into the template. A wait would need a deployment script, which brings a storage account, a container instance and an identity into the customer's resource group. On the lab run of 2026-11-08 the trap did not occur: the DCR was created about 25 seconds after Sentinel onboarding and succeeded first time. On 2026-11-02, with template 1 alone, it did occur.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| `location` | string | resource group's region | Region for a new workspace and for the DCE and DCR |
| `createWorkspace` | bool | `true` | `false` uses an existing workspace in this resource group that already runs Sentinel |
| `workspaceName` | string | `''` | New workspace: empty generates `abstract-sentinel-<hash>`. Existing workspace: its exact name |
| `workspaceRetentionDays` | int | `90` | Retention of a new workspace. An existing workspace is never modified |
| `existingWorkspaceLocation` | string | `''` | Region of an existing workspace, when it differs from `location` |
| `tags` | object | `{}` | Tags on every created resource that supports them |
| `principalId` | string | `''` | **Object ID** of the Abstract app's service principal: Entra ID > Enterprise applications > the app > Object ID, or `az ad sp show --id <client-id> --query id -o tsv`. Not the Application (client) ID. It gets Monitoring Metrics Publisher on the DCR only. Empty skips the grant |
| `dataCollectionEndpointName` | string | `abstract-dce` | DCE name |
| `dataCollectionRuleName` | string | `abstract-dcr` | DCR name |
| `customTablePlan` | string | `Keep` | Plan of `AbstractEventLogs_CL`: `Keep`, `Analytics`, `Basic` or `Auxiliary`. `Keep` never changes an existing table's plan |
| `customTableRetentionDays` | int | `0` | Retention of `AbstractEventLogs_CL`. `0` leaves it unchanged |
| `enableDcrErrorLogs` | bool | `true` | Send DCR ingestion errors to `DCRLogErrors` |
| `enableAsim` | bool | `false` | Also write mapped events into Microsoft's ASim tables |
| `asimSchemas` | array | `['*']` | ASIM schemas to write: `['*']` for all eight, or names such as `['Authentication','NetworkSession']` |
| `excludeAsimFromAbstractTable` | bool | `false` | Store each event once: an event an ASIM route or a main-rule vendor lane stores is not also stored in `AbstractEventLogs_CL`, with or without ASIM |
| `lakeTableName` | string | `''` | Auxiliary-plan lake table, for example `AbstractLake_CL`. Empty turns the lake route off |
| `lakeCategories` | array | `[]` | Event categories sent to the lake table instead, for example `['network']`. ASIM routes take precedence |
| `lakeRetentionDays` | int | `365` | Total retention of the lake table |
| `nativeVendors` | array | `[]` | Lanes into vendor and Microsoft tables. On the main rule or their family's: `okta`, `crowdstrike-hosts` (not a default), `csl-cef`, `csl-acs`, `syslog`, `aws-cloudtrail`, `asim-alert`, `asim-dhcp`, `asim-user-management`. Only with their family in `laneFamilies`: `windows-securityevent` (opt-in), `crowdstrike-fdr`, `aws-vpcflow`, `zscaler-nss-web`, `syslog-appliances`, `cisco-umbrella` |
| `laneFamilies` | array | `[]` | Lane families that get their own Data Collection Rule on the same endpoint: `csl`, `syslog`, `windows`, `cloud`, `endpoint`, `saas`. Empty keeps every lane on the main rule, as before |
| `oktaDomain` | string | `''` | Okta org domain written to `OktaV2_CL.DomainName` (was always empty before) |
| `deployDataConnectors` | bool | `true` | Install the data connector tile |
| `deployParsers` | bool | `true` | Install `ASim_AbstractEvent` |
| `deployAnalyticsRules` | bool | `true` | Install the six analytics rules (disabled): three on events, three on pipeline health |
| `deployHuntingQueries` | bool | `true` | Install the four hunting queries |
| `deployWorkbooks` | bool | `true` | Install the tabbed workbook Abstract Security for Microsoft Sentinel |
| `deployAutomationRules` | bool | `true` | Install the incident-labelling automation rule (disabled) |
| `deployPlaybooks` | bool | `true` | Install the three playbooks |
| `deployPlaybookAutomationRules` | bool | `false` | Install the two automation rules that run playbooks (disabled). See permissions |
| `abstractBaseUrl` | string | `https://api.abstractsecurity.app` | Abstract API base URL for the playbooks |
| `abstractVendorAccountId` | string | `''` | Abstract vendor account id for the playbooks |
| `keyVaultSecretUri` | string | `''` | Key Vault secret URI of the Abstract API key. The playbooks read it at run time; the key is never stored in the deployment |
| `lookbackHours` | int | `24` | Lookback of the Enrich-incident playbook |

### Lane precedence: each event in one table

Two lanes can select the same event: Infoblox DHCP lines match both `syslog` and `asim-dhcp` (measured: 39 events in both Syslog and ASimDhcpEventLogs on 2026-11-08), Okta and CloudTrail user changes match `okta` or `aws-cloudtrail` and `asim-user-management`, and an Abstract finding about an Okta record matches `okta` and `asim-alert`. `content/lane-precedence.json` sets one order, and `main.bicep` gives each enabled lane its own selection minus every earlier enabled lane's selection:

1. `asim-alert`: Abstract findings, so every finding reaches ASimAlertEventLogs and the finding rule.
2. The vendor tables: `okta`, `crowdstrike-hosts`, `aws-cloudtrail`, `csl-cef`, `csl-acs`, `syslog`. Microsoft's solution for the vendor reads them, and Microsoft's ASIM parsers read most of them.
3. The ASIM event tables: `asim-dhcp`, `asim-user-management`. They take what no vendor lane took.

What moves: Infoblox DHCP lines stay in Syslog only, so `_Im_DhcpEvent`, which reads ASimDhcpEventLogs only, no longer counts them; `asim-dhcp` still takes DHCP events from vendors with no lane of their own. CloudTrail IAM user changes stay in AWSCloudTrail and Okta user lifecycle events in OktaV2_CL. A disabled lane excludes nothing, so turning one off hands its events to the next lane that selects them. The union of the lanes is unchanged, so the catch-all transform, which carries that union once as `_lane`, does not grow; only each lane's own transform does (longest with every lane on: csl-cef, 11,539 of 15,360 characters).

### Two Azure limits per rule, and lane families

Azure allows at most 20 dataflows per Data Collection Rule and 15,360 characters per transformation (Azure Monitor service limits). The transformation length binds first: every lane's selection is spliced into the catch-all, the lake, the eight ASIM routes and every later lane, so it grows with the square of the lane count. The main rule uses:
- 1 for the catch-all;
- 1 per ASIM schema, up to 8;
- 1 for the lake;
- 1 per lane in `nativeVendors` that runs on the main rule.

Each lane has a family (`main`, `csl`, `syslog`, `windows`, `cloud`, `endpoint`, `saas`). A family listed in `laneFamilies` gets its own rule, `<dataCollectionRuleName>-<family>`, on the same endpoint and stream, with Monitoring Metrics Publisher for the Abstract app and its own DCRLogErrors setting; its lanes leave the main rule. The main rule always keeps the catch-all, the ASIM routes, the lake, `asim-alert`, `asim-dhcp` and `asim-user-management`. With `laneFamilies` empty the main rule is byte for byte what it was before families existed (`lanes/tests/test_families.py` compares the compiled template's main rule with the J0 template's for six parameter sets, and with the rule the lab stored). A family rule has no catch-all: it keeps what its lanes select and drops the rest, and the main rule does not exclude a family's vendors. A family rule is named `<dataCollectionRuleName>-<family>` and tagged `abstract-lane-family` and `abstract-main-rule`; Azure replaces a rule that already has that name, so `deploy.sh` (before the preview and before the deployment, exit 3) and the portal form (Vendor tables tab) stop when a rule of that name exists without both tags, and update in place a family rule this deployment made. `az deployment` or Terraform run directly have no such check. One table per event across rules therefore depends on Abstract sending each source to one rule only, through one Sentinel destination per rule (`laneDataCollectionRules` gives the values). Within one rule, lane precedence still applies.

`lanes/scripts/gen_lanes.py` prints each rule's worst case (every lane of the family on; for the main rule also every ASIM schema, store-once and the lake) and exits 1, writing nothing, when one breaks either limit. The template counts again before it changes anything and stops with `The Data Collection Rule would have N dataflows; Azure allows 20` or `A lane family rule would have more than 20 dataflows`. The output `dataFlowCount` reports the main rule's number, and `laneDataCollectionRules` each family rule's.

## Permissions

- The deployer needs **Contributor** and **User Access Administrator** (or **Owner**) on the resource group. User Access Administrator or Owner is needed only for the DCR role grant when `principalId` is set.
- The Abstract app needs **Monitoring Metrics Publisher** on the DCR. The deployment grants it.
- Each playbook's managed identity needs **Key Vault Secrets User** on the API-key secret and **Microsoft Sentinel Responder** on the workspace. With grantPlaybookRoles on (the default), the deployment grants Microsoft Sentinel Responder in every keyVaultMode and Key Vault Secrets User when it stores the key (keyVaultMode Create or Existing); with keyVaultMode None and your own keyVaultSecretUri, grant Secrets User on that secret yourself. With keyVaultMode None and keyVaultSecretUri empty, the playbooks run without the Abstract API: each run only adds an incident comment saying the key is not configured and how to set it.
- With `deployPlaybookAutomationRules` on: before the deployment, grant **Microsoft Sentinel Automation Contributor** on this resource group to *Azure Security Insights* (`98785600-1bb7-4fb9-b9fa-19afe2c8a360`, the same in every tenant). Then wait about 10 minutes, or the deployment fails with "Missing required permissions for Microsoft Sentinel on the playbook resource".

## Never touches

- Your own analytics rules, automation rules, workbooks, playbooks and parsers. It only adds its own.
- The settings of an existing workspace.
- Tables other than `AbstractEventLogs_CL`, the lake table and the vendor tables it creates.

## Files

In `templates/azure/azure-destination-sentinel-solution/` (published):

| File | What it is |
|---|---|
| `template.yml` | The contract: parameters, permissions, what it creates and never touches. README.md, parameters.example.json and azuredeploy.json are generated from it and `main.bicep`; never edit those |
| `main.bicep` | Source. Calls the Azure Sentinel Destination template (`../azure-destination-sentinel/main.bicep`) and `content/content.json` as modules |
| `createUiDefinition.json` | The portal form |
| `content/content.json` | The content package, generated by `build_content.py` here |
| `content/native-vendors.json` | The vendor lanes. Okta is the route proven on 2026-09-28 from Microsoft's connector at a pinned commit. `selectKql` is what each lane takes |
| `content/parsers/ASim_AbstractEvent.kql`, `content/rules/` | The parser and the rule queries that `build_content.py` reads |
| `NOTICE.md` | Microsoft MIT attribution for the reused Okta transformation and table schema |
| `deploy.sh` | What-if or deploy, with one automatic rerun on `InvalidOutputTable` |

Here (not published):

| File | What it is |
|---|---|
| `build_content.py` | Builds `content/content.json`. `python3 tools/sentinel-solution/build_content.py [--check]` from the repo root |
| `test_solution.py` | Static checks: no repository links in the two deployable files, dataflow budget, unique content ids, no workspace functions in rule queries, form outputs, lane selection, generated files current. The repo pytest runs it through `tools/templates/tests/test_sentinel_solution.py` |
| `lab/` | The lab proof: parameters, the test-event sender, the Okta sample, queries, `teardown.sh` and evidence |

## Lab notes

`tools/sentinel-solution/lab/send_test_events.py` posts one tagged batch to the DCR through the Logs Ingestion API. The batch is shaped like the Abstract destination's upload. The Okta event's `event.original` is the Okta System Log sample shipped with Abstract's Okta connector (an Okta developer org record). The only change is `published`, set to the send time. `prove_lanes.py` sends whole captured corpora the same way: every raw time a lane reads (CloudTrail `eventTime`, Okta `published`, CrowdStrike FDR `timestamp`, the Windows `SystemTime`, VPC Flow start and end, the Umbrella time field; listed in `lab/retime.py`) is moved to the send time and nothing else in the record changes; `lanes/tests/test_lanes.py` fails if a lane reads a raw time `retime.py` does not move.

`AbstractLake_CL` is on the Auxiliary plan. The `/query` API and `az monitor log-analytics query` return 0 rows for it even when it holds data. Read it through the workspace `/search` API.

Lane families in the lab (2026-11-27): `lab-families.parameters.json` deploys every family rule; `prove_lanes.py send --sets <set>` through `run_send.py --dcr abstract-dcr-<family>` posts captured records straight to one family rule, and `prove_lanes.py count` matches each row to the record it came from (`KEYED`: SecurityEvent by `EventOriginId`, the FDR ASim rows by `EventOriginalUid`, AWSVPCFlow, the Umbrella tables and the Zscaler rows by values of the record). `verify_j2.py` then runs Microsoft's own parsers and rules unchanged over those rows, ASimDataTester, a row-quality query per lane and DCRLogErrors per rule. `cleanup_families.sh` removes the family rules and the tables only they created, and puts the main rule back. Evidence 94 to 97 (J0), 98 (J1 what-if), 99 onward (J2; summary in `108-j2-proof.txt`).

## One Deploy to Azure template per piece (`pieces/`)

`pieces/build_pieces.py` cuts one small template, with its own `createUiDefinition.json`, for every item of the solution
into `templates/azure/_pieces/azure-destination-sentinel-solution/<id>/` (and the inventory workbook into
`_pieces/azure-destination-sentinel-discovery/`), each with a `catalog.json`. They sit beside the template folders, not in
them, because arm-ttk tests every JSON file under a template's folder. A vendor's or a family's Data Collection Rule is the compiled family rule
module of `azuredeploy.json` with the dataflows `azuredeploy.json` itself computes (`tools/templates/armeval.py`); rules,
hunting queries, the parser, the workbook, the connector page, the playbooks and the API connector are their resources in
`content/content.json` (an item whose query calls `ASim_AbstractEvent` brings the parser); Content hub sets and the Abstract
destination are the compiled modules. `test_pieces.py` checks each button's template exists, parses, is committed and on the
publish allowlist, that a rule piece deploys what the universal template would, and runs arm-ttk on every piece.
`lab/validate_pieces.py` runs `az deployment group validate` on all of them in a scratch group.

A playbook piece also carries what the universal template gives a playbook (the compiled `playbook-grants.bicep` and
`playbook-connections.bicep` modules): Microsoft Sentinel Responder on the workspace for its managed identity and, with
`keyVaultSecretUri` naming a vault in this resource group (template deployment access on), Key Vault Secrets User on that
secret and the API key set on its Abstract connection through a Key Vault reference. Without them a test run failed at its
first Abstract call and could not write its failure comment (evidence 307, 329); with them, deployed alone, Enrich-Incident
and Verdict ran Succeeded on a lab incident (evidence 400 to 402).

### PREVIEW: Defender XDR custom detections (`defender-detections`, round 10)

Not proven live. `defender_detections.py` makes four of the six analytics rules into Defender custom detections, from the rules'
own resources in `content/content.json`, and says in `NOT_EXPRESSIBLE` why the other two have none. `build_pieces.py` writes it as
one piece and lists it under the catalog's `preview`, not `pieces`, so no guide, group name, default or full choice offers it.
The solution's own template, form, Terraform and content do not read it (`test_defender_detections_r10.py`). The detections are
tenant objects, so the installer's status, update and remove reach them through Microsoft Graph (`cli/src/57-defender.ps1`).
The customer text is `lab/r7/defender-detections-guide-text.md`; what has to pass before it ships is
`lab/r7/defender-detections-live-test.md`.

## abstract-sentinel, the installer (`cli/`)

One PowerShell 7 tool for everything above, from a menu or one command. It replaced the four menu scripts
(`abstract-sentinel-menu.sh` / `.ps1`, `abstract-discovery-menu.sh` / `.ps1`); those file names still exist and hand every old
option over to it.

- Start: `irm <base>/_cli/abstract-sentinel/install.ps1 | iex`, or `curl -fsSL <base>/_cli/abstract-sentinel/install.sh | bash`
  (the Bash start installs PowerShell 7 for the user first when it is missing). `<base>` is the public templates address of the release tag, built
  from `tools/templates/homes.json` (the destinations repository).
- Commands: `abstract-sentinel help`. Every menu choice has a command, for example
  `abstract-sentinel deploy --items rules,workbook --settings ./x.json --yes`, `--what-if`, `--non-interactive`, `--no-color`,
  `--no-update-check`. Engines: Azure CLI (default) or Az PowerShell (`--engine az`); both deploy the same template files.
- Sections: 1 setup checks, 2 settings (JSON, no secrets; ARM parameters export and import), 3 identity, 4 workspace,
  5 data intake, 6 content, 7 playbooks (with a test run on a test incident), 8 Abstract (API key to Key Vault, the
  destination through the Abstract API), 9 Discovery (inventory, assessment queries, export), D diagnose, R reports, U update.
- Every run writes a log, a JSON record and an HTML summary; no secret reaches any of them.
- `cli/build_cli.py` writes `templates/azure/_cli/abstract-sentinel/`: the module (joined from `cli/src/*.ps1`), the two starts,
  the Discovery script and assessment queries, and `manifest.json`, which lists every file and every template with its sha256.
  New piece templates appear in the menu from the manifest, with no new tool version. Run it after any template change;
  `--check` fails when a written file is stale.
- Tests: `test_cli.py` (pytest), `cli/tests/AbstractSentinel.Tests.ps1`, `cli/tests/Round6.Tests.ps1` and `cli/tests/Round10.Tests.ps1` (Pester 5.7.1);
  PSScriptAnalyzer 1.25.0 and shellcheck at 0 findings. Lab runs: `cli/lab/run_lab.sh`, evidence 300 to 349; round 6, 500 to 549.

### The fallback table (`fallbackTable`, round 6)

`AbstractEventLogs_CL` is the fallback table. One choice, the same in the universal template, the portal form, every vendor and
family piece, the installer's menu, its `--fallback-table` flag and the settings file (`intake.fallbackTable`):

| Value | The fallback table gets | Billed |
|---|---|---|
| `whenNeeded` (new default) | the events no vendor table, family table, ASim table or lake takes | each event once |
| `always` | every event, as well as its own table | a mapped event twice |
| `off` | nothing; an event no other table takes is dropped | each stored event once, unmapped data never |

- In the rules: `whenNeeded` is store-once on the main rule, with the main-rule vendor tables kept out whatever
  `excludeNativeVendorsFromAsim` says; a family rule gets one more dataflow for the events none of its vendor tables takes.
  `always` keeps the main rule's full copy and gives a family rule a full copy too. `off` leaves the fallback dataflow out of
  every rule, including `crowdstrike-fdr-other`.
- The table is created in every mode, `off` too: the connector page, the rules and the parser name it, and Sentinel refuses a
  rule whose query names a missing table. In `off` it stays empty.
- `off` with nothing else on the main rule (no ASIM schema, no main-rule vendor table, no lake) is refused by the template
  with words, and by the form and the installer before that.
- Backward compatible on purpose: the template's default is empty, which keeps what `excludeAsimFromAbstractTable` says
  (on: `whenNeeded`, off: `always`). A redeploy with an old parameters file or an old settings file changes nothing: silently
  emptying the fallback table would break any query of the customer's that reads it alone. The form and the installer send
  `whenNeeded` for a new setup. `test_fallback_table.py` proves it: 192 old parameter sets give byte-identical dataflows.
- Before a deploy the installer shows where each event goes, warns plainly for `off` and names the selected vendors' events it
  drops, and measures the volume effect from the last 7 days of `AbstractEventLogs_CL` when the workspace has rows.

### Navigation, pick lists and debugging (round 6)

- Every screen shows the status bar (account, subscription, workspace) and the breadcrumb, and takes the same keys:
  `B` Back, `M` Main menu, `S` Settings, `W` save the settings, `?` Help, `Q` Quit, `/text` filter. With PwshSpectreConsole the
  choices are a searchable selection with the same entries at the bottom.
- Every Azure value has a pick list of what exists, with Create new: tenant, subscription, region (only the regions the
  resource type allows; a Data Collection Endpoint or Rule takes the workspace's), resource group, workspace, Sentinel,
  Data Collection Endpoint and Rule, Key Vault, app registration, service principal, managed identity, Logic App, API
  connection, Event Hubs namespace. Lists come from Azure Resource Graph through its REST API. Each item has View, Use this,
  Update or modify, and Delete, which first lists what depends on it and asks for the name to be typed back.
- `abstract-sentinel browse KIND` is the same from the command line.
- `--verbose`, `--debug` (every Azure call with its correlation id, on stderr and in the log), `--transcript` (a redacted
  transcript beside the log), `abstract-sentinel bundle` (a zip for support), and the HTML report has a deployment timeline
  and the correlation ids. A deployment's live status (resources done, the one running now) is shown while it runs.
- The banner is drawn at build time from the official logo SVGs (`cli/brand/`, copied unchanged) by `cli/banner.py`, in the
  logo's exact colours: 16 columns under 90, 36 with the details beside it, the full lockup from 110 (`--banner` overrides).
  No colour (`NO_COLOR`, `--no-color`, `TERM=dumb`): the same art without escape codes; without 24-bit colour, 256 colours.

### Deployment stacks (round 6)

The full template installs as two Azure deployment stacks unless `--incremental` (settings `install.mode`):
`abstract-sentinel-data` (Data collection: workspace tables, endpoint and rules) and `abstract-sentinel-content-stack` (Content:
rules, workbooks, playbooks, automation rules). Both use `detachAll`: a re-run never undoes what the customer changed. A part
turned off in the settings stays in Azure, with its edits and tuning, is no longer tracked, and every re-run lists it as
"kept; use Remove to delete them".

- Removal is explicit: the menu's Remove items, or `abstract-sentinel remove --items rule-finding,workbook-...`. It shows
  exactly what will be deleted, warns that edits to those items are lost, asks, then deletes each resource directly (an item
  installed through the content stack is found among the stack's resources by the names in its own template).
- `abstract-sentinel uninstall` deletes the content stack's resources after the same preview and confirmation, and lets the
  data stack go; `--tables` then offers to drop each table by typing its name, because a vendor table such as `OktaV2_CL` may
  also be written by Microsoft's own connector.
- The Data Collection Rules sit in the data stack, because the template creates them with the tables; a deselected vendor's
  dataflow goes when the rule is redeployed, and its table stays. The per-item pieces and the portal form stay additive.

### What an install verifies (round 6)

- **Pinned to a release.** The starts install, and the update installs, the files of one release tag of the destinations
  repository named in `tools/templates/homes.json` (`abstract-sentinel-v<VERSION>`), never its branch. The start script itself is read from the address you pipe, so pin that
  address to the tag too when you can.
- **The manifest against a checksum published apart from it.** Each release carries one asset, `manifest.json.sha256`, written
  by `cli/build_cli.py` into `cli/release/` and published by `cli/release_cli.py` (it refuses unless the tag already serves the
  same manifest). The starts and the update download it from the GitHub release, not from the files, and refuse a manifest that
  does not match, or a release that publishes no checksum (`ABSTRACT_SENTINEL_ALLOW_UNVERIFIED=1` overrides, and says so).
- **Each file against the manifest** (sha256), as before.
- **Not verified:** it is not a code signature. Anyone who can publish releases in the repository can publish a matching
  manifest and checksum. A folder base, or another address (`ABSTRACT_SENTINEL_BASE`), has no published checksum: the start says
  that the manifest was not checked, and only the per-file check applies. The update check reads the newest release tag through
  the GitHub API, unauthenticated.

### PowerShell modules (installed when a feature needs them, pinned)

| Module | Version | For |
|---|---|---|
| Az.Accounts, Az.Resources | 5.5.5, 10.2.3 | the Az PowerShell engine (`--engine az`): sign-in, what-if, deployments, deployment stacks |
| PwshSpectreConsole | 2.6.3 | the rich menu: searchable pick lists, tables, trees, panels, spinners (PowerShell 7.4 and later) |
| Microsoft.Graph.Authentication, Microsoft.Graph.Security | 2.41.2 | `diagnose --defender`: Defender XDR incidents and alerts that name Abstract |
| Microsoft.PowerShell.SecretManagement, SecretStore | 1.1.2, 1.0.6 | reading the Abstract API key from a local secret vault |
| az extension log-analytics | 1.0.0b3 | Diagnose and assessment queries with the Azure CLI engine |

Each version was the newest stable release at least 14 days old on 2026-12-05 (Microsoft.Graph 2.42.0, out 2026-12-02, was
too new). Everything else (Resource Graph, Sentinel, Log Analytics, Monitor, Key Vault, Logic Apps, Event Hubs) is called over
REST with the engine's own token, one code path for both engines, so Az.ResourceGraph, Az.OperationalInsights,
Az.SecurityInsights, Az.Monitor, Az.KeyVault, Az.LogicApp, Az.EventHub and Microsoft.Graph.Applications are not added;
`test_cli.py` fails when a pinned module has no caller.
