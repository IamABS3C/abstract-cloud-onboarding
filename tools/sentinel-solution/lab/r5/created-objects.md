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
