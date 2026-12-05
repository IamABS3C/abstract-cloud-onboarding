# Sentinel solution kit: vendor and Microsoft practice research

Internal research for the "Abstract Security for Microsoft Sentinel" kit. Not for publication. Do not commit.

- **Retrieved:** every source below was fetched on **2026-12-05**.
- **Revision dates:** most Sentinel pages on learn.microsoft.com show `updated_at: 2026-12-05T08:32`. That is a site build stamp, not a revision date. Where a page carries a real `ms.date`, it is quoted. Otherwise the finding says "no revision date shown".
- **Evidence labels:**
  - **Documented**: the vendor or Microsoft says so.
  - **Observed**: seen in a published artifact or a community report. The finding names who and when.
  - **Inferred**: reasoned from adjacent facts. Not safe to deploy on alone.
  - **UNSOURCED**: searched and not found. The finding names where I looked.
- **Finding IDs** (M, V, P, U, D) are cited in the ranked list at the end.

---

## 1. How Microsoft says a Sentinel solution is built and shipped

**M1. Partners package with the V3 tool. Hybrid Sentinel and Defender XDR content needs V3.1.** Documented.
- The V3 tool emits `mainTemplate.json` plus `createUIDefinition.json`, and the versioned `.zip` of the two goes to Partner Center.
- ARM-TTK runs during packaging. Its only expected failure is "IDs Should Be Derived From ResourceIDs".
- V3.1 is "the entry point for solutions with XDR content". It adds independent `Deploy*` boolean switches:
  - `DeployCustomDetection` and `DeployDefenderWorkbook` default to `false`.
  - All other switches default to `true`.
- V3.1 requires a solution version of at least 3.2.2 and below 4.0.0.
- Version bumps are explicit (`patch`/`minor`/`major`). The guard "never promotes versions automatically".
- Turning every switch off is "not an uninstall operation".
- Sources:
  - https://learn.microsoft.com/en-us/azure/sentinel/isv/package-siem-solutions-overview (no revision date shown) (retrieved 2026-12-05)
  - https://github.com/Azure/Azure-Sentinel/blob/master/Tools/Create-Azure-Sentinel-Solution/V3/README-V3_1.md (no revision date in the README; the last V3 tool commit is 2026-11-10) (retrieved 2026-12-05)
- **What this means for us:** Microsoft's own packaging now has a per-content-kind switch model and a Defender custom-detection content kind. Our per-item switches line up with it. The custom-detection variant is the piece we are missing (see V2).

**M2. Microsoft's pre-submission checklist is the de facto quality bar.** Documented.
- The package version must be identical in four places: `SolutionMetadata.json`, `Data/Solution_*.json`, `ReleaseNotes.md`, and the zip filename.
- A `ReleaseNotes.md` entry is required for every version.
- The basics description must give component counts "in this order: Data Connectors, Parsers, Workbooks, Analytic Rules, Hunting Queries, Watchlists, Custom Azure Logic Apps Connector, Playbooks".
- Text must say "Microsoft Sentinel", never "Azure Sentinel".
- Every `aka.ms` link must resolve.
- Validate `createUiDefinition` in the Create UI Definition Sandbox.
- Rule names must be 50 characters or fewer, and descriptions 255 characters or fewer.
- Source: https://learn.microsoft.com/en-us/azure/sentinel/isv/package-siem-solutions-overview (retrieved 2026-12-05)
- For workbooks, the same checklist says: "if this is an update to an existing workbook, the version is incremented". The version lives in `WorkbooksMetadata.json`.
- **What this means for us:**
  - We have no `ReleaseNotes.md`. Running `find -iname 'releasenotes*'` over `templates/azure/azure-destination-sentinel-solution` and `tools/sentinel-solution` returned 0 files.
  - Adopt the checklist as a test, whether or not we ever publish to the Marketplace.

**M3. A Content Hub "Update" comes from comparing the catalog version with the installed version.** Documented for the fields. Inferred for our case.
- The Product Package API returns:
  - `installedVersion`: "null or absent means not installed".
  - `version`: "the latest version number of the package".
  - `contentProductId`: "generated based on the contentId, contentKind and the contentVersion".
- The Content hub page says "If a solution that you deployed has updates since you last deployed it, the list view shows **Update**", and that standalone content updates automatically.
- **Inferred:** a `contentPackages` record that we deploy ourselves, with no Marketplace catalog entry, has nothing to compare against. It will probably never show "Update available".
- Sources:
  - https://learn.microsoft.com/en-us/rest/api/securityinsights/product-package/get (API 2025-09-01) (retrieved 2026-12-05)
  - https://learn.microsoft.com/en-us/azure/sentinel/sentinel-solutions-deploy (no revision date shown) (retrieved 2026-12-05)
- **What this means for us:** our installer has to own the "you are on X, Y is out" message, for example by reading our `contentPackages.version`. Customers cannot rely on the Content hub badge until we are in the Marketplace catalog. The lab test that would settle this is in Gaps.

**M4. Active rules are copies. Template updates never flow into them automatically.** Documented.
- "the active rule is no longer connected to the template"
- Rules created from a template remember it and show an "Update" badge.
- "Updating this rule will overwrite your existing rule with the latest version of the template ... customizations ... might be overwritten."
- Version numbers use major.minor.build. A major bump means "something essential ... was changed".
- This feature is in PREVIEW.
- Source: https://learn.microsoft.com/en-us/azure/sentinel/manage-analytics-rule-templates (no revision date shown) (retrieved 2026-12-05)
- **What this means for us:**
  - Our 6 analytics rules should ship as `AlertRuleTemplates` with `version` set, plus `alertRuleTemplateName`/`templateVersion` on any enabled instance. That way customers get the badge and a side-by-side diff instead of a silent overwrite.
  - Bump major only when detection logic changes.

**M5. Repositories (Sentinel as code) never delete removed content.**
- Documented:
  - "Deleting content from your repository doesn't delete it from your Microsoft Sentinel workspace."
  - Smart deployments push only changed files.
  - Removing the connection leaves the deployed content in place.
  - Bicep needs a connection created after November 1, 2024.
  - Owner on the resource group is required.
  - Custom detection rules need M365 E5 and a workspace onboarded to Defender.
- Source: https://learn.microsoft.com/en-us/azure/sentinel/ci-cd (no revision date shown) (retrieved 2026-12-05)
- **What this means for us:** customers who manage Sentinel through Repositories will treat our content as "not theirs". We should publish our content in the Repositories file layout so they can vendor it, and document that removal is manual on their side too.

**M6. CCF is mandatory for new partner connectors, and CCF Push exists for vendors that push data.** Documented.
- "Partners are required to use the Codeless Connector Framework (CCF), instead of Azure Functions, for all new data connectors."
- CCF Push (preview) deploys an Entra app, a DCR, a DCE, a custom table and role assignments from a `DeployPushConnectorButton`. It then shows the tenant ID, client ID, secret, DCE URI, DCR immutable ID and stream name through `CopyableLabel`s.
- The data connector is `kind: "Push"`.
- Use `IsConnectedQuery` for production connectors.
- Caveat: "CCF Push connector deployment currently requires the Microsoft Sentinel experience in the Azure portal. Managed deployment from the Microsoft Defender portal might fail."
- Sources:
  - https://learn.microsoft.com/en-us/azure/sentinel/isv/sentinel-siem-solution-quality-guidance (retrieved 2026-12-05)
  - https://learn.microsoft.com/en-us/azure/sentinel/isv/create-push-codeless-connector (retrieved 2026-12-05)
  - (no revision dates shown)
- **What this means for us:**
  - CCF Push is Microsoft's native framing of exactly what Abstract does: a vendor pushing through the Logs Ingestion API.
  - A Push connector page would make Abstract look first-party in the Data connectors gallery.
  - But it is preview, and it needs the Azure portal, which retires 2027-03-31 (M9).
  - Keep our own DCE/DCR deployment as the primary path. Prototype a Push connector page as an optional alternative.

**M7. The pull CCF (`RestApiPoller`) supports nested polling.** Documented.
- `kind` must be `Customizable`, and connectivity uses `hasDataConnectors`.
- One DCR per data connector.
- `RestApiPoller` supports "nested API polling, currently in public preview".
- Microsoft confirmed a limit of 5 chained calls in GitHub issue #12819 (2025-09-24).
- Sources:
  - https://learn.microsoft.com/en-us/azure/sentinel/isv/create-codeless-connector (no revision date shown) (retrieved 2026-12-05)
  - https://github.com/Azure/Azure-Sentinel/issues/12819 (retrieved 2026-12-05)
- **What this means for us:** if our CCF poller of Abstract's API needs list-then-detail calls, nested polling is the sanctioned route.

**M8. ASIM parsers must be record-local. Ingest-time normalization into ASim tables needs no parser.** Documented.
- Parsers must not use:
  - `join`
  - watchlists
  - `externaldata`
  - `mv-expand`/`mv-apply`
  - `summarize`/`distinct`/`arg_max`
  - `union` of tabular branches
- Parsers must not filter by time.
- Ship both a filtering parser and a parameter-less parser per schema.
- Test with `ASimSchemaTester` and `ASimDataTester`.
- "If your CCF connector writes to one of these native ASIM tables, no additional parser is needed."
- Sources:
  - https://learn.microsoft.com/en-us/azure/sentinel/isv/normalization-develop-parsers (retrieved 2026-12-05)
  - https://learn.microsoft.com/en-us/azure/sentinel/isv/sentinel-siem-solution-quality-guidance (retrieved 2026-12-05)
  - (no revision dates shown)
- **What this means for us:**
  - Our ASim-table routing is the Microsoft-preferred path.
  - Our `ASim_AbstractEvent` KQL parser needs the parameterized (`vim`) twin and a clean `ASimSchemaTester` run before we claim ASIM support.

**M9. The Azure portal retires for Sentinel on 2027-03-31, and the Defender portal changes rule and automation semantics.** Documented.
- Things that are not visible or not supported in the Defender portal:
  - Alert-only rules (incident creation off) "aren't visible".
  - `SecurityIncident` "no longer includes a **Description** field".
  - Incidents created via API or by a playbook "aren't synchronized to the Defender portal".
  - Running a playbook manually on an alert or entity "isn't currently supported".
- Things the Defender correlation engine now controls:
  - Alert grouping and incident merging.
  - Incident names may change. Microsoft advises avoiding incident titles in automation conditions.
- Workspace Manager isn't available in Defender. Microsoft recommends Repositories instead.
- Custom detections are now "the best way to create new rules".
- Sources:
  - https://learn.microsoft.com/en-us/azure/sentinel/move-to-defender (ms.date 2026-09-10) (retrieved 2026-12-05)
  - https://learn.microsoft.com/en-us/azure/sentinel/manage-analytics-rule-templates (retrieved 2026-12-05)
- **What this means for us:** audit our 6 rules, 3 playbooks and automation rules against this list. In particular:
  - rules must create incidents;
  - playbooks must not read the incident Description;
  - automation conditions must use rule name, not title;
  - nothing may depend on API-created incidents.

**M10. The Sentinel data lake mirrors the analytics tier. Data-lake-only data cannot drive SIEM detections directly.** Documented.
- The lake tier keeps data "for up to 12 years".
- "Data in the analytics tier is mirrored to the lake tier, preserving a single copy".
- The lake works with "all existing Sentinel data connectors".
- Customer-managed keys don't cover lake data: "All data ingested into the data lake ... is encrypted using Microsoft-managed keys."
- Sources:
  - https://learn.microsoft.com/en-us/azure/sentinel/datalake/sentinel-lake-overview (no revision date shown) (retrieved 2026-12-05)
  - https://learn.microsoft.com/en-us/azure/sentinel/move-to-defender (retrieved 2026-12-05)
- **What this means for us:** our optional Auxiliary "Lake" route is aligned. The form should say plainly that lake-tier rows are not seen by analytics rules, and that CMK does not cover them.

**M11. Solution deletion removes templates and keeps everything created from them.** Documented.
- "Deleting a solution doesn't delete active, cloned, saved, or custom items."
- Source: https://learn.microsoft.com/en-us/azure/sentinel/sentinel-solutions-delete (no revision date shown) (retrieved 2026-12-05)
- **What this means for us:** our uninstall path must delete active rules, saved workbooks, playbooks, DCRs and tables explicitly, or say that it leaves them.

**M12. Partners must ship at least one analytics rule with MITRE mappings, and must write self-help guides.** Documented.
- "Partners must create at least one analytics rule".
- Rules need MITRE and entity mappings.
- ISVs "should create self-help guides ... health KQL queries, error codes, and instructions for collecting logs".
- Microsoft Support covers platform and installation. The ISV owns rules, parsers and workbooks.
- Sources:
  - https://learn.microsoft.com/en-us/azure/sentinel/isv/sentinel-siem-solution-quality-guidance (retrieved 2026-12-05)
  - https://learn.microsoft.com/en-us/azure/sentinel/isv/troubleshoot-sentinel-solutions (retrieved 2026-12-05)
- **What this means for us:** a troubleshooting page with health KQL (DCRLogErrors, SentinelHealth) is a stated Microsoft expectation, not a nice-to-have.

**M13. Analytics-rule template authoring rules.** Documented.
- `kind` is `Scheduled` or `NRT`. NRT omits the frequency, period and trigger fields.
- `queryPeriod` can be at most `14d`.
- Names:
  - sentence case;
  - recommended under 50 characters, hard maximum 100;
  - avoid "Suspicious"/"Suspect".
- Descriptions:
  - start with "Identifies" or "This query searches for";
  - 255 characters or fewer;
  - ASCII only: "Em dashes, smart quotes ... fail validation".
- MITRE ATT&CK v16, at most 5 tactics and 10 techniques.
- At most 10 entity mappings with 3 identifiers each.
- At most 20 custom details.
- Source: https://learn.microsoft.com/en-us/azure/sentinel/isv/sentinel-analytic-rules-creation (no revision date shown) (retrieved 2026-12-05)
- **What this means for us:** add a lint for these rules to `test_content_contracts.py`. The ASCII-only rule is easy to break by accident.

**M14. Microsoft's own Content Hub install REST API is incomplete. The working path is deploying the package's `packagedContent`.** Observed.
- Tech Community thread "Update content package Metadata":
  - 2025-03-13: the install API installs the package but not its nested content.
  - 2025-03-20: a Terraform user reports the same problem for playbooks and connectors.
  - 2025-11-06: the poster reports the All-In-One V2 approach (deploy via `Microsoft.Resources/deployments`) works "including metadata linkage".
- A 2024-10-24 Microsoft blog also says Bicep solution deployment "doesn't work correctly. This is due to the underlying REST API".
- Sources:
  - https://techcommunity.microsoft.com/discussions/microsoftsentinel/update-content-package-metadata/4392815 (retrieved 2026-12-05)
  - https://techcommunity.microsoft.com/blog/microsoftsentinelblog/deploy-microsoft-sentinel-using-bicep/4270970 (retrieved 2026-12-05)
- **What this means for us:** our Content Hub install script reads `contentProductPackages` → `packagedContent` → `Microsoft.Resources/deployments`. That is the same path the community found working, which corroborates our design.

---

## 2. How other vendors ship Sentinel integrations

Method: I downloaded `Package/createUiDefinition.json`, `mainTemplate.json` and `ReleaseNotes.md` from the Azure-Sentinel repo `master` on 2026-12-05 for 15 solutions:

1Password, AbnormalSecurity, Armis, Corelight, Cribl, CrowdStrike Falcon Endpoint Protection, CyeraDSPM, Island, Netskopev2, Okta Single Sign-On, SentinelOne, VaronisSaaS, Vectra XDR, Wiz, Zscaler Internet Access.

All of them were Observed by parsing the files. Base URL: `https://github.com/Azure/Azure-Sentinel/tree/master/Solutions/<name>/Package`.

**V1. Every packaged solution uses the same form skeleton: basics description, then one step per content type, each listing its items.** Observed.
- The basics `description` follows a fixed pattern:
  - logo;
  - "Review the solution Release Notes" link;
  - "known issues" link (`aka.ms/sentinelsolutionsknownissues`);
  - product description;
  - an "Underlying Microsoft Technologies used" list with preview and cost caveats;
  - bold counts per content kind.
- Each step (Data Connectors, Workbooks, Analytics, Hunting Queries, Playbooks) has:
  - an intro `TextBlock` ("This solution installs the following analytic rule templates. After installing the solution, create and enable analytic rules in Manage solution view.");
  - a "Learn more" link;
  - one `Section` per item, labelled with the item name and holding a one-sentence description.
- Okta's Analytics step, for example, lists all 9 rules by name with their descriptions.
- None of the 15 uses `Microsoft.Common.InfoBox`. Item lists are `TextBlock`s inside `Section`s.
- All 15 ship a `ReleaseNotes.md`.
- **What this means for us:** customers already know this form shape. Listing every rule, hunting query, workbook and playbook by name, with its one-line description, on its own step is table stakes. It is also the cheapest trust win in the form.

**V2. Four of the 15 solutions add a "Content selection" step with per-kind checkboxes, all carrying tooltips.** Observed.
- The four:
  - Okta (3.2.3), CrowdStrike (3.4.4) and SentinelOne (3.2.3): support tier `Microsoft`.
  - Varonis SaaS (3.3.0): support tier `Partner`.
- All four open with a "Content selection" step.
- Checkbox labels are `DeployAnalyticsRule`, `DeployPlaybook`, `DeployWorkbook`, `DeployDefenderWorkbook`, `DeployDataConnector`, `DeployCustomDetection`, `DeployHuntingQuery` and `DeployParser`.
- Every checkbox has a tooltip. Example: "Independent of DeployAnalyticsRule: both kinds can be selected together. Existing analytic-rule instances are not disabled or removed."
- Okta's package contains 9 `AnalyticsRule` and 9 `CustomDetection` content templates, which are the same detections in both forms. Custom detections ship disabled.
- Commit history:
  - 2026-10-15: "Publish Defender XDR detections and workbooks for MDC, MDE, Entra ID Protection, Okta SSO, and Cisco Cloud Security".
  - 2026-10-25: "Fix NRT streaming detections and DeployParser packaging across 4 solutions".
- Source: `gh api repos/Azure/Azure-Sentinel/commits?path=Solutions/Okta Single Sign-On/Package/createUiDefinition.json` (retrieved 2026-12-05)
- **What this means for us:**
  - Ship a Defender custom-detection twin of each of our 6 rules behind a default-off `DeployCustomDetection`.
  - Our tooltips should state the coexistence behaviour in the same plain way.
  - Weakness to avoid: Microsoft's labels are raw parameter names (`DeployAnalyticsRule`). Ours should be human labels.

**V3. Vendors name content resources deterministically. `newGuid()` appears only for one-time connector secrets.** Observed.
- Every workbook resource is named from a fixed content-id variable, for example `"workbookContentId1": "OktaSingleSignOnWorkbook"`, so a redeploy updates in place.
- `newGuid()` appears only as the default of a `guidValue` securestring parameter inside CCF connector templates. It is escaped (`[[newGuid()]`) and evaluated at connect time.
- The one role assignment in the 15 packages is in Vectra XDR: `guid(subscription().subscriptionId, resourceGroup().id, parameters('PlaybookName'), 'sentinel-responder')`.
- `contentProductId` includes the version, for example `uniqueString(solutionId-CustomDetection-<contentId>-<version>)` in Okta.
- **What this means for us:** this matches the pattern Microsoft documents in P1 and P5. Our three `newGuid` hits (in `azuredeploy.json`, `content/content.json` and `content/template-spec/templateSpec.installer.json`) should each be confirmed as a connect-time or secret default, not a resource name.

**V4. Data-pipeline vendors make the customer build the DCE, DCR, table and app by hand. None ships a portal form.** Observed.
- **Cribl** (https://github.com/criblio/Cribl-Microsoft):
  - 100 ARM templates covering 50 native tables, in "Direct" (no DCE) and DCE variants.
  - "Start with Direct unless you specifically need private endpoints or DCE routing."
  - Its PowerShell automation and Electron GUI are now "Superseded" by a Cribl.Cloud "SOC Optimization Toolkit" (gap analysis, field mapping, DCR drift preview, "update DCRs in place").
- **Datadog Observability Pipelines** (https://docs.datadoghq.com/observability_pipelines/destinations/microsoft_sentinel/):
  - Manual steps: create the DCE, write a DCR JSON file, run `az monitor data-collection rule create`, register an app, grant Monitoring Metrics Publisher.
  - Warns that fields missing from `streamDeclarations`/`transformKql` are dropped.
- **Palo Alto Strata Logging Service** (https://docs.paloaltonetworks.com/strata-logging-service/administration/forward-logs/forward-logs-to-an-https-server/forward-logs-to-microsoft-sentinel):
  - Portal and CLI steps, "No ARM template is provided".
  - Warns that "An HTTP 204 response from the DCE confirms receipt ... does not guarantee" ingestion on schema mismatch.
- **What this means for us:**
  - A one-form deploy of DCE, DCR, tables, content and role assignment is a real differentiator against pipeline peers.
  - Cribl's move from installer to in-product app with drift preview is the competitive bar for our Discovery kit.

**V5. Microsoft's own "deploy everything" tool installs solutions from a list and enables rules by severity.** Documented.
- Sentinel All-in-One v2:
  - portal button with a createUiDefinition;
  - installs Content Hub solutions from predefined lists ("1st party, Essentials and Training");
  - enables Scheduled and NRT rules "filter by severity";
  - deploys health diagnostics.
- PowerShell exists only in v1. The README says nothing about re-running.
- Source: https://github.com/Azure/Azure-Sentinel/tree/master/Tools/Sentinel-All-In-One (retrieved 2026-12-05)
- **What this means for us:** "enable rules at or above severity X" is an established option customers recognise. Re-run safety is a gap even in Microsoft's tool, which is an opening for us to document ours.

**V6. Terraform and IaC coverage for Content Hub is thin.**
- Observed:
  - The Tech Community thread (M14) reports that playbooks and connectors deployed with Terraform did not appear as templates.
  - In Microsoft Q&A, a user asked whether `azapi` can install Content Hub content. A Microsoft moderator (2024-11-22) only pointed to the Bicep blog post. The user then got stuck on `contentProductId`. No answer is accepted.
- Inferred: `azurerm` has `azurerm_sentinel_alert_rule_scheduled` and a metadata resource. I found no `azurerm` resource for installing a Content Hub solution.
- Sources:
  - https://learn.microsoft.com/en-us/answers/questions/2121292/how-to-install-sentinel-content-hub-via-iac-(e-g-) (retrieved 2026-12-05)
  - https://techcommunity.microsoft.com/discussions/microsoftsentinel/update-content-package-metadata/4392815 (retrieved 2026-12-05)
- **What this means for us:** our `terraform/` folder should use `azapi` for `contentPackages`/`contentTemplates`, and should say plainly which items it can and cannot deploy.

**V7. Assessment tools in the market.**
- **Microsoft SOC optimization** (Documented):
  - free, recalculated every 24 h;
  - "Data value" (unused tables), "Threat-based coverage" (High/Medium/Low against recommended rules), "AI MITRE ATT&CK" tagging, and "Lower Defender data costs" recommendations;
  - Defender and Azure portals.
  - Source: https://learn.microsoft.com/en-us/azure/sentinel/soc-optimization/soc-optimization-access (no revision date shown) (retrieved 2026-12-05)
- **Cribl SOC Optimization Toolkit** (Observed, README): gap analysis and field mapping against Sentinel.
- **What this means for us:**
  - SOC optimization already gives customers free table-usage and MITRE-coverage views. Pitching those parts of our Discovery kit as unique would be wrong.
  - Lead with what SOC optimization does not do:
    - source coverage for Syslog/CEF/custom sources that lack a vendor connector;
    - duplicate ingestion across tables;
    - MTTD/MTTR;
    - a cost model of what moves to Abstract.

**V8. Vendors split support, and customers get bounced between them.** Observed.
- GitHub #13095 (2025-11-06): the 1Password CCF connector's DCR set `log_source` wrongly, so built-in rules "will never match". Microsoft closed the issue and redirected the reporter to the vendor ("we are not authorized to make modification into it").
- Source: https://github.com/Azure/Azure-Sentinel/issues/13095 (retrieved 2026-12-05)
- **What this means for us:** see D3. One accountable owner for the DCR, the table and the rules is a selling point.

**V9. Installer UX: no vendor ships an interactive PowerShell installer for Sentinel.** Inferred (absence).
- Of the vendors above, Cribl retired its PowerShell automation and GUI (V4). Microsoft's All-in-One keeps PowerShell only in v1 (V5). Everyone else uses the Content Hub form or the CLI.
- **What this means for us:** our PowerShell 7 menu installer has no direct peer. Its value rests on the things the portal cannot do: what-if, plan and diff, re-run safety, and clean removal (P12).

---

## 3. Re-deploy and upgrade pitfalls, with the fix for each

**P1. Role assignments need deterministic `guid()` names.** Documented.
- "If no `roleNameGuid` is provided, by default a new GUID is generated on each deployment and subsequent deployments will fail with a `Conflict: RoleAssignmentExists` error."
- For a new service principal, set `principalType: 'ServicePrincipal'` to survive replication delay.
- Source: https://learn.microsoft.com/en-us/azure/role-based-access-control/role-assignments-template (ms.date 2025-03-30) (retrieved 2026-12-05)
- **Fix:** `guid(scope, principalId, roleDefinitionId)`, plus `principalType`. Never `newGuid()`.

**P2. Analytics rule `kind` changes (Scheduled ↔ NRT).** UNSOURCED.
- Searched:
  - Learn `alertRules` template references;
  - Tech Community;
  - the Azure-Sentinel issues ("kind change", "Cannot change the kind");
  - the `azurerm` provider issues.
- What I found, seen in search results only and not fetched:
  - The REST body is kind-discriminated: `ScheduledAlertRule` vs `NrtAlertRule` (https://learn.microsoft.com/en-us/azure/templates/microsoft.securityinsights/alertrules).
  - A PUT can also fail with "Etag does not match" (https://techcommunity.microsoft.com/discussions/microsoftsentinel/how-to-update-an-alert-using-put-method/1322149).
- **Inferred fix:** treat a kind change as delete-and-recreate under a new rule name, for example a kind suffix. Lab-test before relying on it.

**P3. Automation rule order conflicts.** Documented.
- "for rules created in other ways (command line, API, etc.), the order number must be assigned manually."
- "There is no validation mechanism that prevents multiple rules from having the same order number."
- Rules with the same order run in random order.
- In Defender, updates within 5 to 10 minutes are batched, and only the latest is sent.
- Source: https://learn.microsoft.com/en-us/azure/sentinel/automate-incident-handling-with-automation-rules (no revision date shown) (retrieved 2026-12-05)
- **Fix:**
  - Use a deterministic `automationRuleId` (`guid()`).
  - Read the existing maximum order and place our rules after it, or expose order as a parameter.
  - Never assume we are alone.

**P4. Workbook IDs.**
- **Documented.** Microsoft's sample template sets `"workbookId": { "defaultValue": "[newGuid()]" }`. With that default, every deploy creates a new workbook.
  - Source: https://learn.microsoft.com/en-us/azure/azure-monitor/visualize/workbooks-automate (ms.date 2026-04-02) (retrieved 2026-12-05)
- **Observed.** Content Hub packages name workbooks from a fixed content ID (see V3).
- **Observed, 2021.** A separate report: workbooks deployed through CI/CD showed twice in "My Workbooks", both entries sharing one ID. A community member relayed that Microsoft called this "a known Azure wide issue". It is a platform display bug, not a naming bug.
  - Source: https://techcommunity.microsoft.com/discussions/microsoftsentinel/duplicate-workbooks/2676406 (retrieved 2026-12-05)
- **Fix:** derive the workbook name from `guid(workspaceId, 'abstract', '<workbook key>')`, and never default it to `newGuid()`.

**P5. Table schema and DCR stream changes.** Documented.
- "Azure Monitor doesn't update data collection rules automatically when you make table schema changes."
- `az monitor log-analytics workspace table update --columns` "replaces the custom column set ... Any column you omit is deleted".
- "You can't reuse a column name with a data type that differs from the column's original data type."
- Limits:
  - 500 columns per table;
  - 500 custom tables (soft-deleted ones count for 15 days);
  - per DCR: 20 data flows, 20 streams, 15,360 characters per transformation;
  - Logs Ingestion API: 1 MB per call, 64 KB per field value (truncated beyond), 12,000 requests per minute per DCR, 2 GB per minute per DCR.
- Sources:
  - https://learn.microsoft.com/en-us/azure/azure-monitor/logs/create-custom-table (ms.date 2026-08-27) (retrieved 2026-12-05)
  - https://learn.microsoft.com/en-us/azure/azure-monitor/logs/custom-logs-migrate (ms.date 2026-11-03) (retrieved 2026-12-05)
  - https://learn.microsoft.com/en-us/azure/azure-monitor/fundamentals/service-limits (ms.date 2025-12-17) (retrieved 2026-12-05)
- **Fix:**
  - Treat columns as append-only.
  - Never change a column's type. Add a new name.
  - Deploy the table before the DCR in the same deployment.
  - Add a CI check that counts our family DCRs' flows, streams and transformation lengths against 20/20/15,360.

**P6. Schemaless overflow capture is the documented answer to "new source keys".** Documented (preview).
- "Enable schemaless ingestion (preview) to collect undeclared properties in a `dynamic` column. Once enabled, new bag keys don't require a DCR or table update."
- Configuration: `dynamicSchema: true`, an `overflowColumn`, and a named transform referenced via `dataFlows[].transform`.
- Source: https://learn.microsoft.com/en-us/azure/azure-monitor/logs/custom-logs-migrate (retrieved 2026-12-05)
- **Fix:** `AbstractEventLogs_CL` has one column per top-level ACS key. Today a new ACS key means a table and DCR redeploy. An overflow column would keep new keys instead of silently dropping them. Preview, so put it behind a switch.

**P7. Logic App API connections need re-auth after redeploy.** Observed (community only).
- Q&A 642514 (2021-11-26): a custom-connector connection shows `"Unauthenticated"` after ARM deploy and works after a manual Authorize. The suggested fix (2023-08-09, 2025-03-28) is a `Microsoft.Web/connections/accessPolicies` resource for the Logic App identity.
- Microsoft documents managed identity for the Sentinel connector itself, with Sentinel Responder or Reader on the workspace.
- Sources:
  - https://learn.microsoft.com/en-us/answers/questions/642514/api-connection-is-failing-after-logic-app-deployme (retrieved 2026-12-05)
  - https://learn.microsoft.com/en-us/azure/sentinel/automation/authenticate-playbooks-to-sentinel (no revision date shown) (retrieved 2026-12-05)
- **Fix:**
  - Use managed identity for the Sentinel connection.
  - For the custom API connector, keep the key in `parameterValues` sourced from Key Vault on every deploy, so a redeploy rewrites it instead of blanking it.
  - Verify in the lab that a second deploy leaves the connection "Connected".

**P8. Key Vault soft-delete and recreate.** Documented.
- "You can't reuse the name of a key vault that was soft-deleted, until the retention period expires" (7 to 90 days, default 90).
- Recovering a vault does not restore its RBAC role assignments: "They must be recreated."
- Source: https://learn.microsoft.com/en-us/azure/key-vault/general/soft-delete-overview (ms.date 2026-04-10) (retrieved 2026-12-05)
- **Fix:**
  - The installer checks `az keyvault list-deleted` before deploy, and offers recover or a new name.
  - Role assignments on the vault are always redeployed.

**P9. `deploymentScripts` reruns.** Documented.
- "If none of the `deploymentScripts` resource properties ... are changed, the script doesn't execute when you redeploy."
- `forceUpdateTag` forces a rerun. `utcNow()`/`newGuid()` work only as parameter defaults.
- "Write the deployment scripts that are idempotent."
- Source: https://learn.microsoft.com/en-us/azure/azure-resource-manager/templates/deployment-script-template (ms.date 2026-08-18) (retrieved 2026-12-05)
- **Fix:** `abstract-destination.bicep:44` sets `param forceUpdateTag string = utcNow()`, so its script runs on every deploy. Verify that the script is idempotent (it checks before it creates). This is a check, not a known defect.

**P10. Sentinel `onboardingStates`.** Observed. The "already onboarded" conflict is UNSOURCED.
- Q&A 536737: deploying `onboardingStates` to a new subscription failed with `InternalServerError` until the `Microsoft.SecurityInsights` provider was registered.
  - A Microsoft employee (2022-03-22) explained that `Microsoft.SecurityInsights` "is a nested RP under the Microsoft.OperationalInsights" and has no auto-register. He said creating Sentinel on a new subscription without registering it "would not work in any option".
- I searched for an "already onboarded" redeploy error and found none.
- Sources:
  - https://learn.microsoft.com/en-us/answers/questions/536737/unsuccessful-sentinel-deployment-with-onboardingst (retrieved 2026-12-05)
  - https://techcommunity.microsoft.com/t5/azure-sentinel/what-s-new-azure-sentinel-new-onboarding-offboarding-api/ba-p/2640471 (seen in search results only, not fetched) (retrieved 2026-12-05)
- **Fix:** put `resourceProviders: ["Microsoft.SecurityInsights","Microsoft.OperationalInsights","Microsoft.Insights"]` in `config.basics.subscription` of createUiDefinition (documented in U2), and have the installer register them.

**P11. `contentTemplates` versions.** Documented and Observed.
- `contentProductId` is version-derived (M3, V3). V3.1 uses the content version, not the solution version, for content product IDs.
- **Fix:**
  - Bump each item's `version` only when the item changes.
  - Keep `contentId` stable forever.
  - Expect a new `contentProductId` per version, and clean up superseded `contentTemplates` if the API leaves them behind (Gaps).

**P12. Removing deselected items: incremental vs complete mode vs deployment stacks.** Documented.
- Incremental mode leaves unlisted resources alone. It also resets omitted properties: "Properties that aren't included in the template are reset to the default values."
- Complete mode "will be gradually deprecated", is unsupported in the portal and at subscription scope, and deletes conditional resources when `condition` is false.
- Microsoft: "Use deployment stacks to perform resource deletions."
- Stacks:
  - `actionOnUnmanage` takes `detachAll`, `deleteResources` or `deleteAll`.
  - Deny settings `denyDelete`/`denyWriteAndDelete` allow up to 5 excluded principals.
  - Need CLI 2.61+ or Az 12.0+.
  - "Azure portal: This feature isn't implemented" for create and update.
- Known limits:
  - Stacks "can't delete Key Vault secrets"; detach them.
  - Implicitly created resources aren't managed.
  - The Microsoft Graph provider isn't supported.
  - Deleting the resource group bypasses deny assignments.
- Sources:
  - https://learn.microsoft.com/en-us/azure/azure-resource-manager/templates/deployment-modes (ms.date 2026-06-26) (retrieved 2026-12-05)
  - https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/deployment-stacks (ms.date 2026-11-24) (retrieved 2026-12-05)
  - https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/deployment-stacks-known-issues (ms.date 2026-11-24) (retrieved 2026-12-05)
- **Fix:** never let one stack own both data and content.
  - **Data-plane stack** (workspace, tables, DCE): `--action-on-unmanage detachAll`. Alternatively, reference the workspace and tables as `existing` so that no stack manages them.
  - **Content stack** (rules, workbooks, playbooks, automation rules, DCR flows): `deleteResources`. A deselected item is then removed on the next run.
  - **Uninstall** is `az stack group delete` on the content stack only. Removing tables is a separate, typed confirmation.
  - **Key Vault secrets:** detach them.
  - **Deny settings:** keep them at `none` by default (Inferred caution). After Defender onboarding, Microsoft assigns Sentinel Contributor to its own apps (M9), and a stack allows at most 5 excluded principals.
  - **Why the split matters:** with a single `deleteResources` stack, deselecting a lane could delete a table that holds customer data. The worst case is a shared vendor table such as `OktaV2_CL`. The kit creates it if missing, and Microsoft's own Okta connector writes to the same table.
  - **Scope limit:** stacks cannot serve the portal form or the 53 Deploy to Azure buttons. Those stay incremental and additive, and the docs must say so.
  - **Inferred, needs a lab test:** whether stacks track the workspace extension resources (`Microsoft.SecurityInsights/*`, `contentTemplates`).

**P13. Data connectors with `dcrConfig` rejected for app-only callers.** Observed.
- GitHub #15338 (2026-10-16): every CCF connector create failed with "App-only requests without a delegated user identity are not supported".
- Microsoft said a fix was deployed 2026-11-04. The reporter confirmed on 2026-11-12 that a deploy worked as Contributor via Lighthouse.
- Source: https://github.com/Azure/Azure-Sentinel/issues/15338 (retrieved 2026-12-05)
- **Fix:** test the CCF poller connect step under a service principal (CI) and under a user. The "app-only not supported" clause may still hold after the fix (Gaps).

**P14. Custom API connector (`Microsoft.Web/customApis`) updates.** UNSOURCED.
- I searched Learn, Q&A and the Azure-Sentinel issues. The closest results are Q&A threads about swagger errors after ARM deploys, with no resolution.
- **Inferred:** keep the `customApis` name stable and redeploy the connection after the API. Lab-test that existing connections survive a swagger change.

---

## 4. createUiDefinition and UX text

**U1. ARM-TTK has explicit createUiDefinition tests that double as a UX contract.** Documented.
- "Tooltips Should Be Present"
- "Textboxes Are Well Formed" (regex plus message)
- "Validations Must Have Message"
- "CreateUIDefinition Must Not Have Blanks"
- "Password Textboxes Must Be Used For Password Parameters" (secureString)
- "PasswordBoxes Must Have Min Length"
- "Outputs Must Be Present In Template Parameters"
- "Allowed Values Should Actually Be Allowed"
- "Location Should Be In Outputs"
- "Controls In Outputs Must Exist"
- Source: https://learn.microsoft.com/en-us/azure/azure-resource-manager/templates/createuidefinition-test-cases (no revision date shown) (retrieved 2026-12-05)
- **What this means for us:** run ARM-TTK's createUiDefinition suite on the universal form and every per-item form in CI. It mechanically enforces "every input has a tooltip, every validation has a message".

**U2. createUiDefinition basics can pre-check permissions and providers.** Documented.
- `config.basics.subscription.constraints.validations` accepts `permission` checks, for example `"Microsoft.Compute/virtualmachines/write"`, each with a message.
- `resourceProviders` errors early when a provider isn't registered.
- `isWizard: true` forces step-by-step validation.
- `description` supports markdown and links.
- Microsoft points to Form view (`uiFormDefinition`) as "a newer JSON authoring model" for template-spec portal forms.
- Sources:
  - https://learn.microsoft.com/en-us/azure/azure-resource-manager/managed-applications/create-uidefinition-overview (retrieved 2026-12-05)
  - https://learn.microsoft.com/en-us/azure/azure-resource-manager/managed-applications/create-uidefinition-elements (retrieved 2026-12-05)
- **What this means for us:**
  - Fail fast in the form when the user lacks `Microsoft.Authorization/roleAssignments/write` or the Sentinel RP isn't registered, instead of failing 10 minutes into the deploy.
  - Tooltips accept markdown links, so link each one to the exact doc anchor.

**U3. InfoBox is for important text or warnings, at four levels.** Documented.
- "The box contains important text or warnings that help users understand the values they're providing."
- `icon` is None, Info, Warning or Error. `uri` is optional.
- Source: https://learn.microsoft.com/en-us/azure/azure-resource-manager/managed-applications/microsoft-common-infobox (retrieved 2026-12-05)
- **What this means for us:** use Warning only for cost or irreversible effects, for example opt-in `SecurityEvent` billing or the store-once exclusion. Use Info for "what happens next". Don't wrap neutral descriptions in boxes. Vendors list content with TextBlock/Section, not InfoBox (V1).

**U4. Microsoft UX text guidance (closest proxy; not Azure-portal-specific).** Documented (Windows apps, ms.date 2020-09-24).
- "Lead with what's important."
- Use active voice.
- "Use periods to end full sentences in tooltips, error messages, and dialogs. Don't end text for buttons, radio buttons, labels, or checkboxes with a period."
- Use sentence-case capitalization.
- Error messages say what went wrong, what happens next, and a realistic fix, without blaming the user.
- Define abbreviations the first time they appear.
- Source: https://learn.microsoft.com/en-us/windows/apps/design/style/writing-style (retrieved 2026-12-05)
- **What this means for us:**
  - Labels and checkboxes: no period.
  - Tooltips: full sentences.
  - Validation messages: problem, then fix.
  - Spell out DCE, DCR and ASIM once per step.

**U5. Azure-portal-specific UX writing guidance.** UNSOURCED.
- Searched: learn.microsoft.com, the Azure portaldocs repository (found only a personal fork), and Fluent 2 info-button usage (the page returned 404).
- U1 and U4 are the best available proxies.

**U6. Deploy to Azure button behaviour.** Documented.
- The portal shows template parameters with camelCase names "turned into a space-separated string".
- The button can't deploy remote Bicep.
- The Learn page doesn't document attaching a custom UI. That is UNSOURCED on this page.
- Source: https://learn.microsoft.com/en-us/azure/azure-resource-manager/templates/deploy-to-azure-button (ms.date 2026-06-26) (retrieved 2026-12-05)
- **What this means for us:** any of the 53 per-item buttons that ship without a form show raw parameter names and their `metadata.description`. Every parameter needs a human description, and where possible a custom form.

---

## 5. Differentiators: documented customer pain a pipeline, detection and co-managed service can address

**D1. The HTTP Data Collector API end of support forces a connector, table and content migration across the ecosystem.** Documented. The sources conflict.
- Learn (ms.date 2026-11-03): "Support ended ... September 14, 2026, although ingestion continues to function". TLS 1.2 or later is required since 2026-03-01.
- Tech Community (2026-03-17): affected sources are "no longer eligible for incident support" and "may experience ingestion issues". It also says to migrate rules, hunting queries, workbooks, playbooks and parsers that depend on the old tables.
- Migration may change table names and schemas.
- Sources:
  - https://learn.microsoft.com/en-us/azure/azure-monitor/logs/custom-logs-migrate (retrieved 2026-12-05)
  - https://techcommunity.microsoft.com/t5/microsoft-security-community/action-required-transition-from-http-data-collector-api-in/ba-p/4499777 (retrieved 2026-12-05)
- **What this means for us:** every customer still on Azure Functions or classic `_CL` tables has a migration project now. Abstract lands vendor data in Microsoft's native or CCF tables through DCRs (our `nativeVendors` lanes) and owns that migration as a service.

**D2. Logs Ingestion API failures are silent.** Documented and Observed.
- The Logs Ingestion API won't auto-create columns, and undeclared fields are dropped (Learn, P5/P6).
- A 204 doesn't guarantee ingestion on schema mismatch (Palo Alto, V4).
- Datadog warns that unmapped fields are dropped (V4).
- **What this means for us:** our `DCRLogErrors` routing plus schema-aware sending is a concrete, provable answer. Pitch "we see the drop before you miss the detection".

**D3. DCR changes in vendor connectors break built-in rules, and support bounces between Microsoft and the vendor.** Observed.
- #13095: a 1Password DCR made rules "never match", and Microsoft redirected the reporter to the vendor.
- #15614 (open, 2026-11-10): after migrating to the Logs Ingestion API, an Exchange collector instance gets HTTP 400 because "the stream `Custom-ESIIISIoCs` does not exist" in the connector DCR.
- Sources:
  - https://github.com/Azure/Azure-Sentinel/issues/13095 (retrieved 2026-12-05)
  - https://github.com/Azure/Azure-Sentinel/issues/15614 (retrieved 2026-12-05)
- **What this means for us:** co-managed means one owner for the DCR, the table and the rule. That is the differentiator.

**D4. Content Hub updates are manual and per item. Active rules never update themselves.** Documented and Observed.
- Rules are copies (M4).
- A 2023 Q&A answer (posted as "Anonymous"; the page doesn't say whether the author is Microsoft staff) says "there isn't a way to bulk update" active rules.
- Microsoft's centralization page says the template update API "is also on the roadmap ... not ready yet".
- The REST install API is incomplete (M14).
- Sources:
  - https://learn.microsoft.com/en-us/azure/sentinel/sentinel-content-centralize (retrieved 2026-12-05)
  - https://learn.microsoft.com/en-us/answers/questions/1350517/automation-bulk-update-active-rules-in-microsoft-s (retrieved 2026-12-05)
- **What this means for us:** "your Abstract rules stay current, and you see a diff before we change them" is an offer Content Hub cannot make today.

**D5. Duplicate ingestion and cost.** Observed (community, not Microsoft staff).
- **Duplicate billing.** An MCT reply (Surya_Narayana, 2025-07-28) says that collecting the same Windows security events through a Defender for Cloud DCR and the Sentinel connector means "you will be billed twice", and that it "causes duplication and increases cost". The post cites no source for the Microsoft recommendation it mentions.
  - Source: https://techcommunity.microsoft.com/discussions/microsoftdefendercloud/defender-for-cloud-dcr/4437197 (retrieved 2026-12-05)
- **Dropping logs before ingestion.** A community reply (MHenshaw, 2024-01-15) says the way to drop unwanted logs from a custom table is a DCR transformation: "go to the log workspace > tables > $YOURAWSTABLE > 3 little dots and create transformation".
  - Source: https://techcommunity.microsoft.com/discussions/microsoftsentinel/can-i-create-dcr-on-a-custom-data-table/4026262 (retrieved 2026-12-05)
- SOC optimization's "Data value" cards confirm that Microsoft itself treats unused tables as a cost problem (V7, Documented).
- **What this means for us:** two parts of our kit map directly onto this pain:
  - the "store each event once" option;
  - the Discovery kit's duplicate finding.

**D6. The Defender portal transition breaks automation and incident flows silently.**
- Documented (M9):
  - Description disappears from SecurityIncident.
  - Alert-only rules are invisible.
  - API-created incidents aren't synced.
  - Updates are batched over 5 to 10 minutes.
- **What this means for us:** a co-managed readiness check for the 2027-03-31 cutover, run against the customer's automation rules and playbooks, is a timely service offer.

**D7. CCF and connector platform regressions hit everyone at once.** Observed.
- #15338: all CCF connectors with `dcrConfig` failed for about three weeks (2026-10-16 to the fix on 2026-11-04).
- **What this means for us (Inferred):** a pipeline that writes to a DCR it controls is not exposed to CCF connector-creation outages. Say this carefully, because our own CCF poller is exposed.

**D8. Reddit r/AzureSentinel pain points.** UNSOURCED.
- The research tool's fetcher refuses reddit.com (HTTP 400 "domains are not accessible").
- Tech Community and GitHub issues were used instead.

---

## Ranked: the 15 most valuable changes for the kit

Ranked by customer impact × evidence strength. Items that rest only on UNSOURCED evidence are excluded.

1. **Ship a deployment-stack install path in the PowerShell installer, split into two stacks.**
   - Data plane (workspace, tables, DCE) uses `detachAll`, or is referenced as `existing`.
   - Content (rules, workbooks, playbooks, automation rules, DCR flows) uses `deleteResources`, so deselected items are removed.
   - Uninstall deletes the content stack only. Dropping tables needs a separate, typed confirmation, because a shared table such as `OktaV2_CL` can hold the customer's own connector data.
   - Key Vault secrets are detached. Deny settings default to `none`.
   - Document that the portal form and the per-item buttons stay additive.
   - Evidence: P12, M11. Documented, with the data-loss guard Inferred.
2. **Add a Defender custom-detection twin for each of the 6 rules, behind a default-off switch.** Also audit the rules and playbooks against the Defender-portal changes:
   - rules must create incidents;
   - no incident Description;
   - automation conditions use rule name, not title.
   - Evidence: M1, V2, M9. Documented and Observed.
3. **Show the installed vs. latest version in our own installer and form.** Content Hub will probably never badge a self-deployed package. Read our `contentPackages.version` and the item `version`s, and print the diff.
   - Evidence: M3, M4. Documented, with an Inferred gap.
4. **Version content the way Microsoft does.**
   - Rules ship as `AlertRuleTemplates` with semver.
   - Instances carry `alertRuleTemplateName` and `templateVersion`, so customers get the "Update" badge and a compare view.
   - `contentId` never changes. Bump only changed items.
   - Evidence: M4, P11, V3. Documented.
5. **Add `ReleaseNotes.md` and a version-consistency test.** One version string across metadata, data, release notes and the package. The test fails CI on drift.
   - Evidence: M2, V1. Documented.
6. **Run ARM-TTK's createUiDefinition suite and the M13 rule lint in CI.** Covers tooltips present, validations with messages, secure password boxes, outputs matching parameters, ASCII-only descriptions, and the name and description lengths.
   - Evidence: U1, M13. Documented.
7. **Make the form list every item by name with its one-line description**, one step per content type, as all 15 vendor packages do. Put Microsoft's count line in the basics description, in Microsoft's order.
   - Evidence: V1, M2. Observed and Documented.
8. **Pre-flight checks in the form and the installer.**
   - `resourceProviders` (SecurityInsights, OperationalInsights, Insights).
   - A `permission` validation for `Microsoft.Authorization/roleAssignments/write`.
   - A soft-deleted Key Vault name check with a recover-or-rename prompt.
   - Evidence: U2, P8, P10. Documented.
9. **Make every redeploy-sensitive name deterministic, and prove it with a second-deploy lab test.**
   - Role assignments: `guid(scope, principal, role)` plus `principalType`.
   - Workbooks and automation rules: `guid()`-derived names.
   - Confirm our three `newGuid` uses are secret or connect-time defaults only.
   - Evidence: P1, P4, P3, V3. Documented.
10. **Automation rules: deterministic IDs and an explicit order placed after the customer's existing rules.** No silent ties.
    - Evidence: P3. Documented.
11. **Treat table columns as append-only, and gate DCR size in CI.**
    - Never change a column's type.
    - Deploy the table before the DCR.
    - Count flows, streams and transform characters per family DCR against 20/20/15,360.
    - Evidence: P5. Documented.
12. **Offer schemaless overflow capture as an option on `AbstractEventLogs_CL`**, so new ACS keys are kept instead of dropped between releases.
    - Evidence: P6. Documented (preview).
13. **Ship a self-help troubleshooting page**, as Microsoft expects of ISVs:
    - health KQL on `DCRLogErrors`/`SentinelHealth`;
    - the "204 is not ingestion" explanation;
    - what to collect for support.
    - Evidence: M12, D2. Documented.
14. **Reposition the Discovery kit against SOC optimization.**
    - Lead with source coverage for Syslog/CEF/custom sources without a connector, duplicate ingestion, MTTD/MTTR, and the HTTP Data Collector migration inventory (classic tables via `tableSubType == Classic`).
    - Don't lead with table usage or MITRE, which SOC optimization gives free.
    - Evidence: V7, D1 (Documented); D5 (Observed).
15. **Prototype a CCF Push connector page as an optional alternative to our own DCE/DCR deploy**, so Abstract appears first-party in Data connectors. Hold it until it leaves preview and works from the Defender portal.
    - Evidence: M6, M9. Documented.

---

## Gaps

- **"Update available" for a self-deployed `contentPackages`** (M3): Inferred only. Settle it in the lab: deploy our package at 1.0.0, deploy 1.0.1, and read `contentProductPackages` `installedVersion`/`version` plus the Content hub list.
- **Analytics rule `kind` change on redeploy** (P2): UNSOURCED. Searched the Learn template reference, Tech Community, the Azure-Sentinel issues and the `azurerm` issues. Settle it with a lab PUT of NRT over Scheduled under the same name.
- **`customApis` update behaviour** (P14): UNSOURCED. Searched Learn and Q&A. Settle it with a lab redeploy changing the swagger, then check the connection status.
- **`onboardingStates` "already onboarded" conflict** (P10): UNSOURCED. Only the provider-registration failure is sourced.
- **Logic App re-auth fix** (P7): community-observed only, with no Microsoft doc for Consumption custom-API connections.
- **Whether deployment stacks track `Microsoft.SecurityInsights` extension resources and `contentTemplates`** (P12): not stated in the stack docs. Lab test with `az stack group show`.
- **Superseded `contentTemplates` after a version bump** (P11): whether old-version template records remain is not documented.
- **#15338 "app-only requests ... not supported"** (P13): the issue is closed after a fix, but it isn't documented whether service-principal-only connector creation now works.
- **Azure-portal-specific UX writing guidance** (U5): UNSOURCED. The portaldocs fork and the Fluent 2 page (404) were tried.
- **Deploy to Azure button with a custom UI** (U6): not on the Learn button page.
- **Reddit r/AzureSentinel** (D8): the fetcher blocks reddit.com.
- **A vendor PowerShell installer peer** (V9): none found. The absence is Inferred, not proven.
- **azd templates and Bicep modules (Azure Verified Modules) for Sentinel:** none found among the vendors reviewed.
  - The only AVM hit was a "Security Insights - Setting" module. It was seen in a search snippet for https://learn.microsoft.com/en-us/azure/templates/microsoft.securityinsights/settings and not fetched.
  - No azd template for Sentinel content turned up.

What would settle most of these: one QA lab workspace run of "deploy 1.0.0 → redeploy 1.0.0 → deploy 1.0.1 with one item deselected under a stack", capturing `contentProductPackages`, rule `templateVersion`, connection status and `az stack group show`.
