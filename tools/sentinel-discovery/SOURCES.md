# Sources and verification status

Every endpoint, API version, table, column, role and workbook element the kit uses, with the page that documents it. Pages were fetched from learn.microsoft.com on 2026-10-25 unless a row says otherwise. Rows marked 2026-10-24 come from an earlier Sentinel pack and were not re-fetched.

Status words: **verified** (Learn says it), **preview** (Learn documents it as a preview API or feature), **inferred** (follows from Learn but is not stated), **could not verify** (Learn does not document it; the kit works around it).

## Azure Resource Manager reads (all GET)

| What | Path (under `https://management.azure.com`) | api-version | Status | Source (retrieved) |
|---|---|---|---|---|
| Workspace settings | `/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.OperationalInsights/workspaces/{ws}` | 2025-07-01 | verified. Learn's current page is 2026-03-01; 2025-07-01 is pinned as the older, widely deployed version | https://learn.microsoft.com/en-us/rest/api/loganalytics/workspaces/get?view=rest-loganalytics-2025-07-01 (2026-10-25) |
| Tables: plan, retention, tableSubType (Any / Classic / DataCollectionRuleBased) | `.../workspaces/{ws}/tables` | 2025-07-01 | verified; enum text quoted in `tables.csv` IngestionPath | https://learn.microsoft.com/en-us/rest/api/loganalytics/tables/list-by-workspace?view=rest-loganalytics-2025-07-01 (2026-10-25) |
| Linked services | `.../workspaces/{ws}/linkedServices` | 2025-07-01 | verified | https://learn.microsoft.com/en-us/rest/api/loganalytics/linked-services/list-by-workspace?view=rest-loganalytics-2025-07-01 (2026-10-25) |
| Subscriptions the identity can list | `/subscriptions` | 2022-12-01 | verified | https://learn.microsoft.com/en-us/rest/api/resources/subscriptions/list (2026-10-25) |
| Sentinel onboarding state | `.../workspaces/{ws}/providers/Microsoft.SecurityInsights/onboardingStates` | 2025-09-01 | verified | https://learn.microsoft.com/en-us/rest/api/securityinsights/sentinel-onboarding-states/list (2026-10-25) |
| Data connectors | `.../Microsoft.SecurityInsights/dataConnectors` | 2025-09-01 and 2025-07-01-preview | verified (GA) and **preview**. The GA enum lists 11 kinds; the preview enum adds GenericUI, APIPolling, MicrosoftThreatProtection, Dynamics365, OfficeATP, GCP, PurviewAudit and more. The kit calls both and unions by resource name; `ApiVersions` shows which call returned each row | https://learn.microsoft.com/en-us/rest/api/securityinsights/data-connectors/list (2026-10-25); same page `?view=rest-securityinsights-2025-07-01-preview` (2026-10-25) |
| Connector definitions (Codeless Connector Framework) | `.../Microsoft.SecurityInsights/dataConnectorDefinitions` | 2025-09-01 and 2025-07-01-preview | verified / **preview** | https://learn.microsoft.com/en-us/rest/api/securityinsights/data-connector-definitions/list (2026-10-25) |
| Installed Content Hub templates (filtered to contentKind DataConnector) | `.../Microsoft.SecurityInsights/contentTemplates` | 2025-09-01 | verified | https://learn.microsoft.com/en-us/rest/api/securityinsights/content-templates/list (2026-10-25) |
| Installed Content Hub packages | `.../Microsoft.SecurityInsights/contentPackages` | 2025-09-01 | verified | https://learn.microsoft.com/en-us/rest/api/securityinsights/content-packages/list (2026-10-25) |
| Content Hub catalog (latest version) | `.../Microsoft.SecurityInsights/contentProductPackages` | 2025-09-01 | verified ("properties.version: the latest version number of the package") | https://learn.microsoft.com/en-us/rest/api/securityinsights/product-packages/list (2026-10-25) |
| Analytics rules | `.../Microsoft.SecurityInsights/alertRules` | 2025-09-01 and 2025-07-01-preview | verified / **preview**. GA kinds: Scheduled, Fusion, MicrosoftSecurityIncidentCreation. NRT, MLBehaviorAnalytics and ThreatIntelligence appear only in the preview enum, so the kit calls both | https://learn.microsoft.com/en-us/rest/api/securityinsights/alert-rules/list (2026-10-25); `?view=rest-securityinsights-2025-07-01-preview` (2026-10-25) |
| Saved searches (functions, parsers, hunting queries) | `.../workspaces/{ws}/savedSearches` | 2025-07-01 | verified; `functionAlias` marks a function, `category` "Hunting Queries" a hunting query | https://learn.microsoft.com/en-us/rest/api/loganalytics/saved-searches/list-by-workspace?view=rest-loganalytics-2025-07-01 (2026-11-02) |
| Data export rules | `.../workspaces/{ws}/dataExports` | 2025-07-01 | verified | https://learn.microsoft.com/en-us/rest/api/loganalytics/data-exports/list-by-workspace?view=rest-loganalytics-2025-07-01 (2026-11-02) |
| Sentinel settings (Anomalies, EyesOn, EntityAnalytics, Ueba) | `.../Microsoft.SecurityInsights/settings` | 2025-07-01-preview | **preview in practice**: Learn lists it under 2025-09-01, but on 2026-11-02 the provider rejected 2025-09-01 for `settings` (NoRegisteredProviderFound; its supported list held only preview versions, newest 2025-10-01-preview), so the kit reads it with the preview pin. The Learn sample shows only EyesOn; Ueba `dataSources` and EntityAnalytics `entityProviders` come from the same page's schema | https://learn.microsoft.com/en-us/rest/api/securityinsights/product-settings/list?view=rest-securityinsights-2025-09-01 (2026-11-02) |
| Watchlists | `.../Microsoft.SecurityInsights/watchlists` | 2025-09-01 | verified. `createdBy`/`updatedBy` (names, e-mail) are deliberately not written | https://learn.microsoft.com/en-us/rest/api/securityinsights/watchlists/list?view=rest-securityinsights-2025-09-01 (2026-11-02) |
| Automation rules | `.../Microsoft.SecurityInsights/automationRules` | 2025-09-01 | verified | https://learn.microsoft.com/en-us/rest/api/securityinsights/automation-rules/list?view=rest-securityinsights-2025-09-01 (2026-11-02) |
| ASIM parser naming (`_Im_<Schema>` / `_ASim_<Schema>` built in; `im`/`ASim<Schema>` and `vim`/`ASim<Schema><Source>` deployed) | n/a | n/a | verified | https://learn.microsoft.com/en-us/azure/sentinel/normalization-parsers-overview (2026-11-02) |
| SOC optimization recommendations | `.../Microsoft.SecurityInsights/recommendations` | 2025-07-01-preview | **preview** (no GA version; newest 2025-10-01-preview). GET only; the API's PATCH and triggerEvaluation are never called. `additionalProperties.TableName` on Precision_DataValue observed live 2026-11-02 | https://learn.microsoft.com/en-us/azure/sentinel/soc-optimization/soc-optimization-api and https://learn.microsoft.com/en-us/rest/api/securityinsights/get-recommendations/list?view=rest-securityinsights-2025-07-01-preview (2026-11-02) |
| Summary rules | `.../workspaces/{ws}/summaryLogs` | 2025-07-01 | verified | https://learn.microsoft.com/en-us/rest/api/loganalytics/summary-logs/list-by-workspace?view=rest-loganalytics-2025-07-01 (2026-11-02) |
| Sentinel workbooks with content | `/subscriptions/{sub}/providers/Microsoft.Insights/workbooks?category=sentinel&canFetchContent=true` | 2023-06-01 | verified (without canFetchContent the list holds summaries only). `category=sentinel` is what Microsoft's own table-impact tool uses; it is not in the documented CategoryType enum, observed working live 2026-11-02 | https://learn.microsoft.com/en-us/rest/api/application-insights/workbooks/list-by-subscription?view=rest-application-insights-2023-06-01 (2026-11-02) |
| Benefits applied (Operation table, `Detail` "Benefit amount used: N GB", `OperationKey` "Benefit type used: X") | Log Analytics query | n/a | verified | https://learn.microsoft.com/en-us/azure/azure-monitor/fundamentals/cost-usage (2026-11-02) |
| Sentinel data lake onboarded: resource type `microsoft.sentinelplatformservices/sentinelplatformservices` | Resource Graph | n/a | verified that onboarding creates it; that Resource Graph indexes it is **inferred** (not on the supported-tables page). Absence is not proof the lake is off | https://learn.microsoft.com/en-us/azure/sentinel/datalake/sentinel-lake-onboarding (2026-11-02) |
| Paging | every list above returns `nextLink`; the kit follows it until empty and refuses any nextLink outside management.azure.com | n/a | verified (each list page documents `nextLink`) | pages above |

## Query endpoints (the only POSTs)

| What | Endpoint | Status | Source (retrieved) |
|---|---|---|---|
| Log Analytics query | `POST https://api.loganalytics.io/v1/workspaces/{workspace GUID}/query`, body `{query, timespan}`, token resource `https://api.loganalytics.io` | verified. Learn notes `api.loganalytics.azure.com` is the newer host and `.io` "will continue to be supported for the foreseeable future"; its own `az rest` sample uses `.io` | https://learn.microsoft.com/en-us/azure/azure-monitor/logs/api/request-format and https://learn.microsoft.com/en-us/azure/azure-monitor/logs/api/access-api (2026-10-25) |
| Response shape `tables[].columns[] / rows[]`; a 200 can carry an `error` for a partial result | | verified; the kit marks such areas `partial` | https://learn.microsoft.com/en-us/azure/azure-monitor/logs/api/response-format (2026-10-25) |
| `Prefer: wait=600` header (10-minute ceiling) | | verified (header and `az rest --headers` sample); 10 minutes is the documented maximum running time | https://learn.microsoft.com/en-us/azure/azure-monitor/logs/api/timeouts and https://learn.microsoft.com/en-us/azure/azure-monitor/fundamentals/service-limits (2026-10-25) |
| Query limits: 500,000 rows, ~100 MiB, 10 minutes, 200 requests per 30 s | | verified | https://learn.microsoft.com/en-us/azure/azure-monitor/fundamentals/service-limits (2026-10-25) |
| Azure Resource Graph query | `POST https://management.azure.com/providers/Microsoft.ResourceGraph/resources?api-version=2024-04-01`, options `$top` (max 1000), `$skipToken`, `resultFormat: objectArray` | verified | https://learn.microsoft.com/en-us/rest/api/azureresourcegraph/resourcegraph/resources/resources (2026-10-25) |
| ARG paging: `resultTruncated` and `$skipToken`; no skip token when a query uses limit/take or returns only dynamic columns | | verified; every kit query projects `id` | https://learn.microsoft.com/en-us/azure/governance/resource-graph/concepts/work-with-data (2026-10-25) |
| ARG `mv-expand` limits (3 per query, 128 rows default) | | verified; used only in `queries.kql` B1 | https://learn.microsoft.com/en-us/azure/governance/resource-graph/concepts/query-language (2026-10-25) |

## Resource Graph tables and types

| Item | Status | Source (retrieved) |
|---|---|---|
| `resources` with types `microsoft.insights/datacollectionrules`, `microsoft.insights/datacollectionendpoints`, `microsoft.operationalinsights/workspaces`, `microsoft.operationsmanagement/solutions` | verified | https://learn.microsoft.com/en-us/azure/governance/resource-graph/reference/supported-tables-resources (2026-10-25) |
| DCR associations in `insightsresources` (`microsoft.insights/datacollectionruleassociations`, `properties.dataCollectionRuleId`) | verified by Learn's sample "List VMs with data collection rule associations". **Could not verify the table spelling**: the sample says `insightsresources`, the supported-tables page says `insightresources`. The script tries the first and falls back to the second. Learn's sample filters to VMs; the kit keeps every resource type so Arc servers are included | https://learn.microsoft.com/en-us/azure/governance/resource-graph/samples/samples-by-category (2026-10-25) |
| DCR properties `dataFlows[].streams / outputStream / transformKql / destinations`, `destinations.logAnalytics[].workspaceResourceId`, `dataCollectionEndpointId`, `immutableId`, `dataSources` | verified | https://learn.microsoft.com/en-us/rest/api/monitor/data-collection-rules/list-by-subscription (2026-10-25) |
| `outputStream` is `Microsoft-[tableName]` or `Custom-[tableName]`; not used for known data sources sent to predefined tables | verified. Treating a missing outputStream on a `Microsoft-*` stream as "that stream's table" is **inferred** and labelled in `dcr_dataflows.csv` OutputTableRule | https://learn.microsoft.com/en-us/azure/azure-monitor/data-collection/data-collection-rule-structure (2026-10-25) |
| Workspace transformation DCR: kind `WorkspaceTransforms`, streams `Microsoft-Table-<table>` | verified (Learn sample) | https://learn.microsoft.com/en-us/azure/azure-monitor/data-collection/data-collection-rule-samples (2026-10-25) |
| DCE properties `logsIngestion.endpoint`, `configurationAccess.endpoint`, `networkAcls.publicNetworkAccess` | verified | https://learn.microsoft.com/en-us/rest/api/monitor/data-collection-endpoints/list-by-subscription (2026-10-25) |
| Sentinel pricing tier = `Microsoft.OperationsManagement/solutions` `SecurityInsights(<ws>)` `properties.sku.name` (`Unified` = simplified pricing) plus `capacityReservationLevel` | verified in Learn's ARM template. That Resource Graph returns `properties.sku` for this resource is **inferred**; if blank, read Sentinel > Settings > Pricing | https://learn.microsoft.com/en-us/azure/sentinel/enroll-simplified-pricing-tier (2026-10-25) |

## Log Analytics tables and columns

Table profile (`table_profile.csv`): each of the 18 tables in `$ProfileDims` and its two grouping columns were checked against the table's Learn reference page on 2026-11-02 (`_validation/fetch_table_columns.py` writes them into `_validation/fixtures/documented-columns.json`; `check_kql.py` fails if a column is not documented). `TimeGenerated`, `_BilledSize` and `_IsBillable` are standard columns on every table: https://learn.microsoft.com/en-us/azure/azure-monitor/logs/log-standard-columns (2026-11-02). The AzureDiagnostics reference page does not repeat them.


All columns the kit uses were checked by `_validation/check_kql.py` against the column lists on these pages (saved in `_validation/fixtures/documented-columns.json`).

| Table | Columns used | Source (retrieved) |
|---|---|---|
| Usage | DataType, Quantity (MB), IsBillable, StartTime, EndTime, Solution, TimeGenerated | https://learn.microsoft.com/en-us/azure/azure-monitor/reference/tables/usage (2026-10-25). The 30/31-day filter and `/ 1000` come from https://learn.microsoft.com/en-us/azure/azure-monitor/logs/analyze-usage (2026-10-24) |
| SentinelHealth | SentinelResourceType ("Data connector", "Analytics rule"), SentinelResourceName, SentinelResourceKind, SentinelResourceId, Status, Description, OperationName, Reason, TimeGenerated | https://learn.microsoft.com/en-us/azure/azure-monitor/reference/tables/sentinelhealth and https://learn.microsoft.com/en-us/azure/sentinel/health-table-reference (2026-10-25). Covers selected connectors only: https://learn.microsoft.com/en-us/azure/sentinel/monitor-data-connector-health (2026-10-25) |
| Heartbeat | Computer, Category, OSType, OSName, OSMajorVersion, OSMinorVersion, Version, ComputerEnvironment, ResourceId, ResourceType, ComputerIP, SourceSystem, Solutions | https://learn.microsoft.com/en-us/azure/azure-monitor/reference/tables/heartbeat (2026-10-25). `Category == "Azure Monitor Agent"` identifies AMA: verified at https://learn.microsoft.com/en-us/azure/azure-monitor/agents/azure-monitor-agent-manage (2026-10-25). This closes a gap the earlier pack left open. Reading `Direct Agent` as the legacy Log Analytics agent (MMA/OMS) is **inferred** |
| CommonSecurityLog | DeviceVendor, DeviceProduct, DeviceVersion, Computer, CollectorHostName, _BilledSize, _IsBillable, TimeGenerated | https://learn.microsoft.com/en-us/azure/azure-monitor/reference/tables/commonsecuritylog (2026-10-25) |
| Syslog | Computer, HostName, CollectorHostName, Facility, ProcessName, _BilledSize, _IsBillable, TimeGenerated | https://learn.microsoft.com/en-us/azure/azure-monitor/reference/tables/syslog (2026-10-25) |
| Rules-to-tables is not in any table: LAQueryLogs does not log scheduled alert queries | verified (2026-10-24) | https://learn.microsoft.com/en-us/azure/azure-monitor/logs/query-audit |
| Query cost: Analytics tables are not charged by data scanned; Basic and Auxiliary are | verified | https://learn.microsoft.com/en-us/azure/azure-monitor/logs/cost-logs (2026-10-25) |

## Roles

| Role | Why | Source (retrieved) |
|---|---|---|
| Microsoft Sentinel Reader | `Microsoft.SecurityInsights/*/read`, workspace query, linked services, solutions read | https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/security#microsoft-sentinel-reader (2026-10-25) |
| Log Analytics Reader | `*/read` plus query. Recommended alongside Sentinel Reader because Sentinel Reader grants `workspaces/*/read` (child resources); whether that covers the workspace GET itself is **inferred**, so the kit asks for both | https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/monitor#log-analytics-reader (2026-10-25) |
| Reader or Monitoring Reader on subscriptions with DCRs, DCEs and machines | both have `*/read`; Resource Graph returns only what the identity can read | https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/monitor#monitoring-reader (2026-10-25) |
| Assign at resource group; workspace-level assignment also needs the SecurityInsights solution resource | verified | https://learn.microsoft.com/en-us/azure/sentinel/roles (2026-10-25) |
| Workbook Contributor to save a workbook | verified | https://learn.microsoft.com/en-us/azure/sentinel/roles (2026-10-25) |

## Azure CLI

| Item | Status | Source (retrieved) |
|---|---|---|
| `az rest` is Core GA; `--body`, `--headers`, `--url-parameters` accept `@file`; `--resource`; `--output-file` | verified | https://learn.microsoft.com/en-us/cli/azure/reference-index?view=azure-cli-latest#az-rest (2026-10-25) |
| `az monitor log-analytics query` is an **Extension** command (log-analytics extension) | verified. Deliberately not used | https://learn.microsoft.com/en-us/cli/azure/monitor/log-analytics?view=azure-cli-latest (2026-10-25) |
| `az graph query` is in the resource-graph **extension** (auto-installs on first use) | verified. Deliberately not used | https://learn.microsoft.com/en-us/cli/azure/graph?view=azure-cli-latest (2026-10-25) |
| `az monitor log-analytics workspace table list` is Core GA | verified (used in `queries.kql` C2 only) | https://learn.microsoft.com/en-us/cli/azure/monitor/log-analytics/workspace/table?view=azure-cli-latest (2026-10-25) |
| Running az from PowerShell: quoting rules | verified; the kit sends every body, header set and (on Windows) query string as a file, so nothing passes through cmd.exe quoting | https://learn.microsoft.com/en-us/cli/azure/use-azure-cli-successfully-powershell (2026-10-25) |
| Whether `az rest` follows `nextLink` by itself | **could not verify**. The kit follows nextLink explicitly and de-duplicates by id, so the answer does not change the output | n/a |

## Workbook

| Item | Status | Source (retrieved) |
|---|---|---|
| Gallery template format `Notebook/1.0`, item types 1 (text), 3 (query), 9 (parameters), 11 (links) | verified | https://learn.microsoft.com/en-us/azure/azure-monitor/visualize/workbooks-samples and https://learn.microsoft.com/en-us/azure/azure-monitor/visualize/workbooks-automate (2026-10-25) |
| Logs query item: `queryType: 0`, `resourceType: microsoft.operationalinsights/workspaces` | verified (Learn workbook-template sample) | https://learn.microsoft.com/en-us/azure/azure-monitor/visualize/workbooks-samples (2026-10-25) |
| Resource Graph item: `queryType: 1`, `resourceType: microsoft.resourcegraph/resources`, `crossComponentResources: ["{Subscription}"]`; subscription parameter type 6 | verified | same page (2026-10-25) |
| Tabs: links item `style: "tabs"`, `linkTarget: "parameter"`, `subTarget`, `conditionalVisibility` on `selectedTab` | verified | https://learn.microsoft.com/en-us/azure/azure-monitor/visualize/workbooks-samples#sample-workbook-with-links and https://learn.microsoft.com/en-us/azure/azure-monitor/visualize/workbooks-create-workbook (2026-10-25) |
| `showExportToExcel: true` on each grid | verified (sample uses it); Export to Excel on grids confirmed in https://learn.microsoft.com/en-us/azure/defender-for-cloud/custom-dashboards-azure-workbooks (2026-10-25) |
| Schema check | `_validation/check_kql.py` validates the JSON against Microsoft's schema https://github.com/microsoft/Application-Insights-Workbooks/blob/master/schema/workbook.json (raw copy retrieved 2026-10-25) |
| Logs items carry no `crossComponentResources` | Learn shows that property on Resource Graph items only. The Logs tabs therefore run against the workbook's own resource: open it from Sentinel or the workspace. Inferred from Learn's Logs sample, which has no such property |
| Azure Resource Manager data source (`queryType: 12`, `ARMEndpoint/1.0`, `GET`) | verified for a single GET (workbooks-automate sample). **Could not verify** the serialized form of `GETARRAY` (paged results) or the JSONPath table path for merged pages (https://learn.microsoft.com/en-us/azure/azure-monitor/visualize/workbooks-data-sources and https://learn.microsoft.com/en-us/azure/azure-monitor/visualize/workbooks-jsonpath, 2026-10-25). So the **Content Hub tab and the full analytics-rule list are left out of the workbook** and kept in the script. The workbook's Analytic rules tab shows SentinelHealth rule runs only |

## Other inferences the kit makes

- `UpdateAvailable` compares the installed package `version` with the catalog `version` for the same contentId. Learn describes the catalog field as the latest version; the comparison itself is **inferred**. Non-numeric versions are reported as `unknown`.
- Rules-to-tables is a heuristic, not a KQL parse. Comments and string literals are removed, then every identifier that equals one of this workspace's table names is kept and tagged. `table-position` means it follows the start of the query, `;`, `(`, `=`, `.`, `union`, `join` or `lookup`; these go in `TablesReferenced`. Anything else is `text-only` (usually a column that shares a table's name, such as `Operation`) and goes in `TableNamesInTextOnly`. Rules that read through ASIM functions list the function name, not the tables behind it.
- A connector's "last data" is the latest Usage record for the tables named in its definition. Legacy connector instances do not name their tables, so they carry only their `dataTypes` state.
- On Windows only, the kit passes URL query strings to az as a JSON file. Locally, the real Azure CLI (2.87.0) built `?api-version=...&%24skipToken=YWJj%2BZGVm%3D%3D` from such a file (checked with `--debug` against `example.invalid`). That ARM accepts `%24skipToken` is **inferred**. Windows was not tested end to end; Cloud Shell (Linux) is the recommended run surface.

## Local validation (2026-10-25). Nothing was run in Azure.

- PowerShell syntax: `[System.Management.Automation.Language.Parser]::ParseFile` on pwsh 7.6.2: no errors.
- Offline run against a stub `az` (`_validation/bin/az`), with `AZURE_CONFIG_DIR` pointed at an empty folder so a real az would be signed out. Fixtures in `_validation/fixtures/learn/` are Learn's sample responses copied verbatim (`extract_learn_samples.py`); paging, preview-only rule kinds, a 403, a missing SentinelHealth table and a 200-with-error response are synthetic and labelled in the stub. Three scenarios, 204 checks, 0 failures (`_validation/test-results.txt`). This proves the kit's plumbing and output shape. It does not prove Azure returns the same shapes.
- Static checks (`_validation/check_kql.py`): workbook JSON validates against Microsoft's schema; the KQL in the script, `queries.kql` and the workbook are identical; every Log Analytics identifier is a documented column, a KQL keyword or a local alias; Resource Graph types are Learn-listed; the script has exactly three az invocations and no PUT/PATCH/DELETE. 124 checks, 0 failures. A negative control (injected unknown column, wrong resource type, queryType 12 item) failed as expected.
- Two Learn sample defects found while building fixtures: the Subscriptions sample's `nextLink` is the placeholder `http://nextlink` (the kit correctly refuses to follow it), and the 2025-07-01-preview alert rules sample misspells `Microsoft.OperationalIinsights` in its ids. That is why the GA+preview union keys on resource name, not full id.
