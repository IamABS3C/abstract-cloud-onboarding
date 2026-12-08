# Round 5 (assessment side): objects created (delete each; record the deletion here)

| when (UTC) | where | object | status |
|---|---|---|---|
| 2026-12-05 | ACME k5ZkaL1zrx | none: the connector proof and the captures make read-only GETs only (evidence 350-353 and the pollers) | none created |
| 2026-12-05 05:10 | Azure lab subscription | scratch group abs-r5-ccf-1205 | created |
| 2026-12-05 05:31 | Azure lab subscription | role Monitoring Metrics Publisher for the signed-in user on Abstract-Api-DCR in abs-r5-ccf-1205 (positive controls) | created (goes with the group) |
| 2026-12-05 05:44 | Azure lab subscription | in abs-r5-ccf-1205: workspace abs-r5-ccf-1205-ws, Sentinel, the API connector package, DCE abstract-api-dce, DCR Abstract-Api-DCR, 4 custom tables, 4 pollers (AbstractApi*Lab), the four workbooks and the parser (pieces), the api-connector piece | created (go with the group) |
| 2026-12-05 06:01 | Azure lab subscription | scratch group abs-r5-ccf-1205 | deleted (az group exists: false) |
| 2026-12-05 06:05 | Azure lab subscription | scratch group abs-r5-paging-1205 (workspace, Sentinel, API connector package, DCE, DCR, 4 tables, one paging rules poller) | created |
| 2026-12-05 06:22 | Azure lab subscription | scratch group abs-r5-paging-1205 | deleted (az group exists: false) |
| 2026-12-05 07:45 | Azure lab subscription | scratch group abs-r5-pb-1205 (playbook piece proof, round 5 finish) | created |
| 2026-12-05 07:47 | Azure lab subscription | in abs-r5-pb-1205: workspace abs-r5-pb-ws with Sentinel, Key Vault abs5pb8b684a (RBAC, template deployment on), Key Vault Secrets Officer for the signed-in user on it | created (go with the group; the vault is then purged) |
| 2026-12-05 07:49 | Azure lab subscription | in abs-r5-pb-1205: the playbook-enrich piece alone (deployment abstract-piece-playbook-enrich: Logic App, two connections, the custom connector, two role assignments), Microsoft Sentinel Automation Contributor for Azure Security Insights on the group, a lab analytics rule and its incident | created (go with the group) |
| 2026-12-05 07:49 | Azure lab subscription | scratch group abs-r5-page-1205 | created |
| 2026-12-05 08:02 | Azure lab subscription | scratch group abs-r5-arm-1205-0802 with workspace abs-r5-arm-1205-0802-ws and Sentinel (the ARM guide's what-if re-record; read-only what-if, nothing deployed) | created |
| 2026-12-05 08:06 | Azure lab subscription | scratch group abs-r5-arm-1205-0802 | deleted (az group exists: false) |
| 2026-12-05 08:08 | Azure lab subscription | scratch group abs-pb-r5wb-0808 (the walkthrough's manual workspace and four-workbook blocks, run as printed) | created |
| 2026-12-05 08:12 | Azure lab subscription | scratch group abs-pb-r5wb-0808 | deleted (az group exists: false) |
| 2026-12-05 08:32 | Azure lab subscription | scratch group abs-pb-r5wb2-0905 (rerun of the manual workspace and four-workbook blocks after the Discovery & Assessment file was renamed workbook-assessment) | created |
| 2026-12-05 08:36 | Azure lab subscription | scratch group abs-pb-r5wb2-0905 | deleted (az group exists: false) |
| 2026-12-05 08:56 | Azure lab subscription | scratch group abs-r5-page-1205 | deleted (az group exists: false) |
| 2026-12-05 09:04 | Azure lab subscription | in abs-r5-pb-1205: the pieces workbook-operations, workbook-detection-response, workbook-cost-value, workbook-assessment, api-connector, hub-okta (deployment script, its identity and role) and discovery-azure (identity, storage account, deployment scripts, inventory workbook, roles; Reader on the subscription for its identity, which does not go with the group) | created (group objects go with the group; the subscription Reader is deleted by hand) |
| 2026-12-05 09:05 | Entra ID (lab tenant) | test app abs-r5-destproof-1205 (7bdd17d4-77a1-47f8-abb3-396f1226a4ab) and its service principal, client secret in vault abs5pb8b684a; in abs-r5-pb-1205: DCE abstract-dce and the vendor-asim-alert piece as rule abstract-dcr | created (app deleted by hand; the rest goes with the group) |
| 2026-12-05 09:05 | ACME k5ZkaL1zrx | Azure Sentinel Destination abs-r5-destination-piece-1205 (inactive), made by the abstract-destination piece | created |
| 2026-12-05 09:08 | Azure lab subscription | Monitoring Metrics Publisher for the test app on abstract-dcr in abs-r5-pb-1205 (the first destination attempt was refused by Abstract's check: 403 on the rule) | created (goes with the group) |
| 2026-12-05 09:12 | Azure lab subscription | in abs-r5-pb-1205: four screenshot copies of the four workbooks whose workspace is the read-only lab workspace by resource id (the lab group itself is not written) | created (go with the group) |
| 2026-12-05 09:16 | Azure lab subscription | in abs-r5-pb-1205: the API connector's DCE abstract-api-dce, DCR Abstract-Api-DCR, 4 tables and 4 pollers (AbstractApi*Lab, ACME read-only GETs), for the screenshots | created (go with the group) |
| 2026-12-05 09:18 | Azure lab subscription | in abs-r5-pb-1205: storage account absr5cli56c563 (static website: a staging copy of this branch's _cli and the templates the manifest lists, so Cloud Shell can run the installer before publish), Storage Blob Data Contributor for the signed-in user on it | created (go with the group) |
| 2026-12-05 09:22 | ACME k5ZkaL1zrx | destination abs-r5-destination-piece-1205 | deleted (GET by id 404, name search 0) |
| 2026-12-05 10:22 | Azure lab subscription | Reader on the subscription for the discovery-azure identity | deleted (assignments left for it at subscription scope: 0) |
| 2026-12-05 10:22 | Entra ID (lab tenant) | test app abs-r5-destproof-1205 and its service principal | deleted (az ad app show: not found=1) |
| 2026-12-05 10:24 | Azure lab subscription | scratch group abs-r5-pb-1205 (everything in it), then the deleted vault abs5pb8b684a purged | deleted (az group exists: false; deleted vaults of that name: 0) |
| 2026-12-05 10:35 | Azure lab subscription | scratch group abs-r5-banner-1205 with storage account absr5ban696364 (static website: staging copy of the installer for the banner screenshots), Storage Blob Data Contributor for the signed-in user on it | created |
| 2026-12-05 11:23 | Azure lab subscription | scratch group abs-r5-banner-1205 (staging storage account and its role assignment) | deleted (az group exists: false) |
| 2026-12-05 11:54 | Azure lab subscription | scratch group abs-r5-arm-1205-1154 with workspace abs-r5-arm-1205-1154-ws and Sentinel, for the ARM guide what-if re-record after the final template change | created |
| 2026-12-05 11:58 | Azure lab subscription | scratch group abs-r5-arm-1205-1154 | deleted (az group exists: false) |
| 2026-12-05 14:36 | Azure lab subscription | scratch group abs-r5-arm-1205-1436 with workspace abs-r5-arm-1205-1436-ws and Sentinel, for the ARM guide what-if re-record after the round 5 workbook fixes (read-only what-if, nothing deployed) | created |
| 2026-12-05 14:39 | Azure lab subscription | scratch group abs-r5-arm-1205-1436 | deleted (az group exists: false) |
| 2026-12-05 15:07 | Azure lab subscription | scratch group abs-r5-arm-1205-1507 with workspace abs-r5-arm-1205-1507-ws and Sentinel, for the ARM guide what-if re-record after the merge of main and the move of destination links to absec-destinations (read-only what-if, nothing deployed) | created |
| 2026-12-05 15:10 | Azure lab subscription | scratch group abs-r5-arm-1205-1507 | deleted (az group exists: false) |

## Source coverage (branch sentinel-source-coverage): objects created (delete each; record the deletion here)

The lab workspace abstract-sentinel-solution-lab is only read (evidence 450, 451); nothing is written there.

| when (UTC) | where | object | status |
|---|---|---|---|
| 2026-12-05 10:24 | Azure lab subscription | scratch group abs-r5-cov-1205 (source coverage) | created |
| 2026-12-05 10:25 | Azure lab subscription | in abs-r5-cov-1205: workspace abs-r5-cov-1205-ws and Sentinel on it | created (goes with the group) |
| 2026-12-05 10:25 | Azure lab subscription | in abs-r5-cov-1205: the Discovery & Assessment workbook piece (workbook + its metadata on abs-r5-cov-1205-ws) | created (goes with the group) |
| 2026-12-05 10:26 | Azure lab subscription | in abs-r5-cov-1205: workbook 'Source coverage lab view' (Workspace parameter defaults to the lab workspace; reads only) | created (goes with the group) |
| 2026-12-05 10:33 | Azure lab subscription | in abs-r5-cov-1205: the Discovery & Assessment workbook piece (workbook + its metadata on abs-r5-cov-1205-ws) | created (goes with the group) |
| 2026-12-05 10:33 | Azure lab subscription | in abs-r5-cov-1205: workbook 'Source coverage lab view' (Workspace parameter defaults to the lab workspace; reads only) | created (goes with the group) |
| 2026-12-05 10:41 | Azure lab subscription | in abs-r5-cov-1205: the Discovery & Assessment workbook piece (workbook + its metadata on abs-r5-cov-1205-ws) | created (goes with the group) |
| 2026-12-05 10:42 | Azure lab subscription | in abs-r5-cov-1205: workbook 'Source coverage lab view' (Workspace parameter defaults to the lab workspace; reads only) | created (goes with the group) |
| 2026-12-05 10:45 | Azure lab subscription | scratch group abs-r5-cov-1205 (source coverage) | deleted (az group exists: false) |
| 2026-12-05 11:08 | Azure lab subscription | scratch group abs-r5-cov2-1205 (source coverage) | created |
| 2026-12-05 11:09 | Azure lab subscription | in abs-r5-cov2-1205: workspace abs-r5-cov2-1205-ws and Sentinel on it | created (goes with the group) |
| 2026-12-05 11:10 | Azure lab subscription | in abs-r5-cov2-1205: the Discovery & Assessment workbook piece (workbook + its metadata on abs-r5-cov2-1205-ws) | created (goes with the group) |
| 2026-12-05 11:10 | Azure lab subscription | in abs-r5-cov2-1205: workbook 'Source coverage lab view' (Workspace parameter defaults to the lab workspace; reads only) | created (goes with the group) |
| 2026-12-05 11:15 | Azure lab subscription | scratch group abs-r5-cov2-1205 (source coverage) | deleted (az group exists: false) |
| 2026-12-05 12:02 | Azure lab subscription | scratch group abs-r5-cov3-1205 (source coverage) | created |
| 2026-12-05 12:03 | Azure lab subscription | in abs-r5-cov3-1205: workspace abs-r5-cov3-1205-ws and Sentinel on it | created (goes with the group) |
| 2026-12-05 12:03 | Azure lab subscription | in abs-r5-cov3-1205: classic table AbsCovProbe_CL in abs-r5-cov3-1205-ws, one record through the HTTP Data Collector API | created (goes with the group) |
| 2026-12-05 12:04 | Azure lab subscription | in abs-r5-cov3-1205: the Discovery & Assessment workbook piece (workbook + its metadata on abs-r5-cov3-1205-ws) | created (goes with the group) |
| 2026-12-05 12:04 | Azure lab subscription | in abs-r5-cov3-1205: workbook 'Source coverage lab view' (Workspace parameter defaults to the lab workspace; reads only) | created (goes with the group) |
| 2026-12-05 12:17 | Azure lab subscription | scratch group abs-r5-cov3-1205 (source coverage) | deleted (az group exists: false) |
