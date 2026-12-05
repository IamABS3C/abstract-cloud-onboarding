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
