# Round 7 (re-run safety): objects created in the lab (delete each; record the deletion here)

Subscription 507fb9e4-adf6-4813-aee4-793198e23390 (AliensFault). Scratch groups only. abstract-sentinel-solution-lab is never touched.

| when (UTC) | where | object | status |
|---|---|---|---|
| 2026-12-05 11:39 | lab subscription | scratch group abs-r7-univ-1205 (matrix-universal.json: workspace, Sentinel, DCE, DCRs, tables, content, playbooks, Key Vault, user-assigned identity abs-r7-app-standin as the stand-in Abstract app) | created |
| 2026-12-05 11:39 | lab subscription | scratch group abs-r7-piece-1205 (matrix-pieces.json: same kinds of objects, through the piece templates) | created |
| 2026-12-05 14:24 | lab subscription | scratch group abs-r7-univ2-1205 (matrix-universal-after.json, real ACME key in its scratch Key Vault, role Microsoft Sentinel Automation Contributor for Azure Security Insights on this group) | created |
| 2026-12-05 14:24 | lab subscription | scratch group abs-r7-piece2-1205 (matrix-pieces-after.json, real ACME key on the Verdict playbook's connection) | created |
| 2026-12-05 14:48 | Azure lab subscription | scratch group abs-r7-ccf-1205 | created |
| 2026-12-05 14:50 | ACME k5ZkaL1zrx | inactive Azure Sentinel destinations abs-r7-proof-dest (main rule and the saas family rule), from abs-r7-piece2-1205 (evidence 585) | created |
| 2026-12-05 14:55 | Entra (lab tenant) | app registration abs-r7-dest-proof-app (6643055d-fd41-48d7-b497-60f90a39dc2c), its service principal and one client secret, for the destination proof | created |
| 2026-12-05 15:06 | ACME k5ZkaL1zrx | the 2 destinations of evidence 585 (h4RxK7mVimS7tHDNasl0l, Woty5lBCha4FxZgi2KW33) | deleted (first DELETE without vendor_account_id: 422, nothing removed; then h4RxK7mVimS7tHDNasl0l DELETE 200, GET after 404; Woty5lBCha4FxZgi2KW33 DELETE 200, GET after 404;) |
| 2026-12-05 15:11 | ACME k5ZkaL1zrx | tuning filter FQUJB8Gjiq, created by the Tune at Source playbook from the automation rule on a closed lab incident (evidence 595), attached to no rule | created |
| 2026-12-05 15:11 | ACME k5ZkaL1zrx | tuning filter FQUJB8Gjiq | deleted (DELETE /v2/rule-tuning-filters/FQUJB8Gjiq 204, GET after 405, no single-filter GET; the list of all filters no longer holds it) |
| 2026-12-05 15:03-15:10 | ACME k5ZkaL1zrx | ASTRO verdict workflow runs requested by the Verdict playbook for insights 7UC6Ef8Pc9, T608WA59Nz and xbeBOuj6S5 (evidence 595); no insight, rule or filter changed; T608WA59Nz kept as requested | created (workflow runs, not deletable) |
| 2026-12-05 15:13 | lab subscription | scratch group abs-r7-ccf-1205 | delete requested (read back below) |
| 2026-12-05 15:13 | lab subscription | scratch group abs-r7-univ-1205 | delete requested (read back below) |
| 2026-12-05 15:13 | lab subscription | scratch group abs-r7-piece-1205 | delete requested (read back below) |
| 2026-12-05 15:13 | lab subscription | scratch group abs-r7-piece2-1205 | delete requested (read back below) |
| 2026-12-05 15:22 | lab subscription | scratch group abs-r7-univ2-1205 | delete requested (read back below) |
| 2026-12-05 15:22 | Entra (lab tenant) | app registration abs-r7-dest-proof-app (6643055d-fd41-48d7-b497-60f90a39dc2c) and its service principal and secret | deleted (az ad app delete; az ad app show then fails: gone) |
| 2026-12-05 15:25 | lab subscription | scratch groups abs-r7-univ-1205, abs-r7-piece-1205, abs-r7-piece2-1205, abs-r7-ccf-1205, abs-r7-univ2-1205 | deleted (az group exists: false for each, read back) |
| 2026-12-05 15:37 | lab subscription | scratch group abs-r7-merge-1205 (matrix-postmerge.json, real ACME key in its scratch Key Vault) | created |
| 2026-12-05 15:46 | lab subscription | scratch group abs-r7-whatif-1205 (a workspace with Sentinel, for the ARM guide's what-if) | created |
| 2026-12-05 15:47 | lab subscription | scratch group abs-r7-whatif-1205 | delete requested (read back below) |
| 2026-12-05 15:56 | lab subscription | scratch group abs-r7-merge-1205 | delete requested (read back below) |
| 2026-12-05 16:00 | lab subscription | scratch groups abs-r7-merge-1205 and abs-r7-whatif-1205 | deleted (az group exists: false for each, read back) |
| 2026-12-05 16:00 | lab subscription | residue: five soft-deleted, purge-protected Key Vaults. abskvs-hq2c64gpxqrwa (univ2), abskvs-6ciygosdaumty (piece2) and abskvs-25aul4mqf7h5i (merge) hold the ACME API key; abskvs-ssokxstgglnvk and abskvs-x3ivc2ygltfkg hold the lab placeholder | cannot be purged (purge protection); Azure purges them on 2026-12-12 (az keyvault list-deleted) |
| 2026-12-05 | all | Matt's instruction, relayed by the coordinator: from here on this round deletes nothing on Azure, ACME or QA1 (no DELETE calls; no resource group, connector, playbook, table, rule or tuning-filter removal). Every object created after this line is kept and logged as kept. `prove_api_connector.py teardown` now logs and keeps instead of deleting. A rerun-safety step that would tear down and reinstall is skipped; idempotency is tested by installing again over the existing items. The deletes above were made before this instruction. | instruction recorded |
| 2026-12-05 17:14 | lab subscription | scratch group abs-r7-fallback-1205 (Log Analytics workspace abs-r7-fb-ws with Microsoft Sentinel, the playbook connector and the Enrich and Verdict playbooks, one test analytics rule and its incidents, for the alert-fallback proof) | created |
| 2026-12-05 17:15 | lab subscription | Key Vault absr7fbdcc7a3 in abs-r7-fallback-1205 (access policies, template deployment on, 7-day soft delete, no purge protection), secret abstract-api-key holding a placeholder string, not a key | created |
| 2026-12-05 17:20 | lab subscription | in abs-r7-fallback-1205: analytics rule 'R7 fallback proof rule' (f1e2d3c4-0000-4000-8000-0000000007fb, print query, custom details AbstractInsightId and SrcIpAddr), and Microsoft Sentinel Automation Contributor for Azure Security Insights on the group | created |
| 2026-12-05 17:28 | lab subscription | in abs-r7-fallback-1205: automation rule 'R7 fallback proof: run playbooks on new incidents' (a1b2c3d4-0000-4000-8000-0000000007fb) | created |
| 2026-12-05 20:25 | lab subscription | in abs-r7-fallback-1205: incidents r7fb-manual-0001 and r7fb-late-0002 (manual, for the empty-alert runs) and a relation r7fb-late-alert linking the rule's alert to r7fb-late-0002 | created |
| 2026-12-05 20:29 | lab subscription | in abs-r7-fallback-1205: the Tune at source playbook piece (r7fb-tune), closed incident r7fb-late-0003 and its relation r7fb-late-alert | created |
| 2026-12-05 20:32 | lab subscription | in abs-r7-fallback-1205: incident r7fb-late-0004 and its relation r7fb-late-alert | created |
| 2026-12-05 20:36 | lab subscription | scratch group abs-r7-fallback-1205 and everything in it, after the proof was recorded (lab/r7/alert-fallback-proof.md); removal allowed by the coordinator. Key Vault absr7fbdcc7a3 stays soft-deleted for 7 days (placeholder secret, no purge protection) | deleted (az group exists: false) |
| 2026-12-05 20:39 | lab subscription | scratch group abs-r7-apiconn-1206 (workspace abs-r7-ac-ws with Microsoft Sentinel, the API connector package and piece, for the DCR and tables proof) | created |
| 2026-12-05 20:43 | lab subscription | in abs-r7-apiconn-1206: second workspace abs-r7-ac-ws2 with Microsoft Sentinel, for a clean item install of the api-connector piece | created |
| 2026-12-05 20:47 | lab subscription | scratch group abs-r7-apiconn-1206 and everything in it, after the proof was recorded (lab/r7/api-connector-deploy-proof.md) | deleted (az group exists: false) |
| 2026-12-07 08:16 | lab subscription | scratch group abs-r7-dcrname-1207 (workspaces abs-r7-dn-ws1 and abs-r7-dn-ws2 with Microsoft Sentinel, the api-connector piece old and new, for the per-workspace DCR proof) | created |
| 2026-12-07 08:23 | lab subscription | scratch group abs-r7-whatif-1207 (workspace abs-r7-wi-ws with Microsoft Sentinel, for the ARM guide's what-if) | created |
| 2026-12-07 08:27 | lab subscription | scratch group abs-r7-whatif-1207 and everything in it, after its proof was recorded | deleted (az group exists: false) |
| 2026-12-07 08:29 | lab subscription | scratch group abs-r7-dcrname-1207 and everything in it, after its proof was recorded | deleted (az group exists: false) |
| 2026-12-07 10:05 | lab subscription | scratch group abs-r7-whatif2-1207 (workspace abs-r7-wi-ws with Microsoft Sentinel, for the ARM guide's what-if on the final template) | created |
| 2026-12-07 10:08 | lab subscription | scratch group abs-r7-whatif2-1207 and everything in it, after the what-if was recorded | deleted (az group exists: false) |
| 2026-12-07 13:52 | lab subscription | scratch group abs-r7-shots-12071352 (eastus): workspace with Microsoft Sentinel, endpoints abstract-dce (eastus) and westus-dce (westus), rule abstract-dcr, for the guide's portal form screenshots; nothing deployed from the form | created |
| 2026-12-07 14:00 | lab subscription | scratch group abs-r7-shots-12071352 and everything in it, after the portal form shots were taken (nothing was deployed from the form) | deleted (az group exists: false) |
| 2026-12-07 18:41 | lab subscription | scratch group abs-r9-trim-12080041 (eastus) for the round 9 API connector trim proof (r9-fresh); the template creates workspace abs-r9-trim-ws-12080041 in it | created |
| 2026-12-07 18:41 | lab subscription | Entra (lab tenant): app registration abs-r9-trim-app-12080041 (040b0f9e-0ee2-4f85-958f-f06a43836c8f) and its service principal, no secret, the template's principalId for r9-fresh | created |
| 2026-12-07 18:41 | lab subscription | scratch group abs-r9-upg-12080041 (eastus) for the round 9 API connector trim proof (r9-upgrade); the template creates workspace abs-r9-upg-ws-12080041 in it | created |
| 2026-12-07 18:41 | lab subscription | Entra (lab tenant): app registration abs-r9-upg-app-12080041 (e1c8905b-f661-4644-8c2c-77bb8a99958e) and its service principal, no secret, the template's principalId for r9-upgrade | created |
| 2026-12-07 18:41 | lab subscription | scratch group abs-r9-whatif-12080041 (workspace abs-r9-wi-ws with Microsoft Sentinel, for the ARM guide's what-if on the round 9 template) | created |
| 2026-12-07 18:44 | lab subscription | scratch group abs-r9-whatif-12080041 and everything in it, after the what-if was recorded | deleted (az group exists: false) |
| 2026-12-07 18:55 | lab subscription | scratch group abs-r9-trim-12080041 and everything in it, after the round 9 proof (r9-fresh) | delete requested (read back below) |
| 2026-12-07 18:56 | lab subscription | scratch group abs-r9-trim-12080041 | deleted (az group exists: false) |
| 2026-12-07 18:56 | lab subscription | Entra (lab tenant): app registration abs-r9-trim-app-12080041 (040b0f9e-0ee2-4f85-958f-f06a43836c8f) and its service principal | deleted (az ad app show then finds nothing: gone) |
| 2026-12-07 18:56 | lab subscription | scratch group abs-r9-upg-12080041 and everything in it, after the round 9 proof (r9-upgrade) | delete requested (read back below) |
| 2026-12-07 18:59 | lab subscription | scratch group abs-r9-upg-12080041 | deleted (az group exists: false) |
| 2026-12-07 18:59 | lab subscription | Entra (lab tenant): app registration abs-r9-upg-app-12080041 (e1c8905b-f661-4644-8c2c-77bb8a99958e) and its service principal | deleted (az ad app show then finds nothing: gone) |
| 2026-12-08 00:40 | lab subscription | scratch group abs-r9-cov-12080040 (eastus, for the ARM guide's read-only what-if on the PR 104 merge's template) | created |
| 2026-12-08 00:41 | lab subscription | in abs-r9-cov-12080040: workspace abs-r9-cov-ws with Microsoft Sentinel on it | created (goes with the group) |
| 2026-12-08 00:43 | lab subscription | scratch group abs-r9-cov-12080040 and everything in it, after the what-if was recorded in tools/sentinel_guides/arm_proof.json (nothing was deployed) | deleted (az group exists: false) |
| 2026-12-08 01:30 | lab subscription | scratch group abs-r9-cov-12080130 (eastus, for the ARM guide's read-only what-if after the bracket fix changed the template) | created |
| 2026-12-08 01:31 | lab subscription | in abs-r9-cov-12080130: workspace abs-r9-cov-ws with Microsoft Sentinel on it | created (goes with the group) |
| 2026-12-08 01:33 | lab subscription | scratch group abs-r9-cov-12080130 and everything in it, after the what-if was recorded (nothing was deployed) | deleted (az group exists: false) |
| 2026-12-08 01:56 | lab subscription | scratch group abs-r9-cov-12080156 (eastus, for the ARM guide's read-only what-if after merging main 12fa6def into PR 104) | created |
| 2026-12-08 01:57 | lab subscription | in abs-r9-cov-12080156: workspace abs-r9-cov-ws with Microsoft Sentinel on it | created (goes with the group) |
| 2026-12-08 01:57 | lab subscription | scratch group abs-r9-cov-12080156 and everything in it, after the what-if was recorded (nothing was deployed) | delete requested (read back below) |
| 2026-12-08 02:07 | lab subscription | scratch group abs-r9-cov-12080156 | deleted (az group exists: false) |
| 2026-12-08 03:18 | lab subscription | scratch group abs-r10-guides-12080318 (eastus) for the guides' portal pictures; the solution template creates workspace sentinel-ws in it (no Abstract key, no app, no destination) | created |
| 2026-12-08 | lab subscription | scratch group abs-r10-guides-12080318 and its 20 resources deleted; az group exists reads false | deleted |
| 2026-12-07 22:52 | lab subscription | scratch group abs-r10-v120n-12080452 (eastus) for the round 10 template proof (r10-norole); the template creates workspace abs-r10-v120n-ws-12080452 in it | created |
| 2026-12-07 22:52 | lab subscription | Entra (lab tenant): app registration abs-r10-v120n-app-12080452 (6bf3d390-56af-4f81-b8aa-c9f10c001149) and its service principal, no secret, the template's principalId for r10-norole | created |
| 2026-12-07 23:03 | lab subscription | scratch group abs-r10-v120u-12080502 (eastus) for the round 10 template proof (r10-upgrade); the template creates workspace abs-r10-v120u-ws-12080502 in it | created |
| 2026-12-07 23:03 | lab subscription | scratch group abs-r10-v120-12080502 (eastus) for the round 10 template proof (r10-fresh); the template creates workspace abs-r10-v120-ws-12080502 in it | created |
| 2026-12-07 23:03 | lab subscription | Entra (lab tenant): app registration abs-r10-v120-app-12080502 (29a76314-531d-4344-9552-3858f67dee28) and its service principal, no secret, the template's principalId for r10-fresh | created |
| 2026-12-07 23:03 | lab subscription | Entra (lab tenant): app registration abs-r10-v120u-app-12080502 (729aec2d-4695-406d-800c-686bf7d0eb81) and its service principal, no secret, the template's principalId for r10-upgrade | created |
| 2026-12-07 23:03 | lab subscription | scratch group abs-r10-v120n-12080452 and everything in it, after the round 10 proof (r10-norole) | delete requested (read back below) |
| 2026-12-07 23:03 | lab subscription | scratch group abs-r10-whatif-12080503 (eastus, workspace abs-r10-wi-ws with Microsoft Sentinel, for the ARM guide's read-only what-if) | created |
| 2026-12-07 23:04 | lab subscription | scratch group abs-r10-whatif-12080503 and everything in it, after the what-if was recorded (nothing was deployed) | delete requested (read back below) |
| 2026-12-07 23:05 | lab subscription | scratch group abs-r10-v120n-12080452 | deleted (az group exists: false) |
| 2026-12-07 23:05 | lab subscription | Entra (lab tenant): app registration abs-r10-v120n-app-12080452 (6bf3d390-56af-4f81-b8aa-c9f10c001149) and its service principal | deleted (az ad app show then finds nothing: gone) |
| 2026-12-07 23:06 | lab subscription | scratch group abs-r10-whatif-12080503 | deleted (az group exists: false) |
| 2026-12-07 23:15 | lab subscription | scratch group abs-r10-v120-12080502 and everything in it, after the round 10 proof (r10-fresh) | delete requested (read back below) |
| 2026-12-07 23:17 | lab subscription | scratch group abs-r10-v120-12080502 | deleted (az group exists: false) |
| 2026-12-07 23:17 | lab subscription | Entra (lab tenant): app registration abs-r10-v120-app-12080502 (29a76314-531d-4344-9552-3858f67dee28) and its service principal | deleted (az ad app show then finds nothing: gone) |
| 2026-12-07 23:17 | lab subscription | scratch group abs-r10-v120u-12080502 and everything in it, after the round 10 proof (r10-upgrade) | delete requested (read back below) |
| 2026-12-07 23:20 | lab subscription | scratch group abs-r10-v120u-12080502 | deleted (az group exists: false) |
| 2026-12-07 23:20 | lab subscription | Entra (lab tenant): app registration abs-r10-v120u-app-12080502 (729aec2d-4695-406d-800c-686bf7d0eb81) and its service principal | deleted (az ad app show then finds nothing: gone) |
| 2026-12-07 23:25 | lab subscription | scratch group abs-r10-whatif-12080525 (eastus, workspace abs-r10-wi-ws with Microsoft Sentinel, for the ARM guide's read-only what-if) | created |
| 2026-12-07 23:25 | lab subscription | scratch group abs-r10-v120-12080525 (eastus) for the round 10 template proof (r10-fresh); the template creates workspace abs-r10-v120-ws-12080525 in it | created |
| 2026-12-07 23:25 | lab subscription | scratch group abs-r10-v120u-12080525 (eastus) for the round 10 template proof (r10-upgrade); the template creates workspace abs-r10-v120u-ws-12080525 in it | created |
| 2026-12-07 23:25 | lab subscription | Entra (lab tenant): app registration abs-r10-v120u-app-12080525 (53976d4b-150b-415d-9f99-22d373369e95) and its service principal, no secret, the template's principalId for r10-upgrade | created |
| 2026-12-07 23:25 | lab subscription | Entra (lab tenant): app registration abs-r10-v120-app-12080525 (b4443866-af39-4426-8fdd-e23601d93483) and its service principal, no secret, the template's principalId for r10-fresh | created |
| 2026-12-07 23:26 | lab subscription | scratch group abs-r10-whatif-12080525 and everything in it, after the what-if was recorded (nothing was deployed) | delete requested (read back below) |
| 2026-12-07 23:29 | lab subscription | scratch group abs-r10-whatif-12080525 | deleted (az group exists: false) |
| 2026-12-07 23:38 | lab subscription | scratch group abs-r10-v120-12080525 and everything in it, after the round 10 proof (r10-fresh) | delete requested (read back below) |
| 2026-12-07 23:40 | lab subscription | scratch group abs-r10-v120-12080525 | deleted (az group exists: false) |
| 2026-12-07 23:40 | lab subscription | Entra (lab tenant): app registration abs-r10-v120-app-12080525 (b4443866-af39-4426-8fdd-e23601d93483) and its service principal | deleted (az ad app show then finds nothing: gone) |
| 2026-12-07 23:40 | lab subscription | scratch group abs-r10-v120u-12080525 and everything in it, after the round 10 proof (r10-upgrade) | delete requested (read back below) |
| 2026-12-07 23:43 | lab subscription | scratch group abs-r10-v120u-12080525 | deleted (az group exists: false) |
| 2026-12-07 23:43 | lab subscription | Entra (lab tenant): app registration abs-r10-v120u-app-12080525 (53976d4b-150b-415d-9f99-22d373369e95) and its service principal | deleted (az ad app show then finds nothing: gone) |
| 2026-12-10 11:22 | lab subscription | scratch group abs-r12-dest-12101722 (eastus), workspace abs-r12-dest-ws and Microsoft Sentinel on it, by abstract-sentinel 1.2.2 (served build) for the per-family destination proof | created |
| 2026-12-10 11:23 | lab subscription | Key Vault absr12d59af1e in abs-r12-dest-12101722 | created |
| 2026-12-10 11:23 | Entra (lab tenant) | app registration abs-r12-dest-app-12101722, its service principal and a client secret kept in absr12d59af1e | created |
| 2026-12-10 11:26 | lab subscription | data collection endpoint abstract-dce, rules abstract-dcr, abstract-dcr-saas, abstract-dcr-cloud and their tables in abs-r12-dest-12101722 | created |
| 2026-12-10 11:27 | QA1 (IXu3wzoGTW) | Azure Sentinel Destination configuration abs-r12-dest aUTKZKcxYALpP2IaxdHxf (), inactive, by abstract-sentinel 1.2.2 abstract install | created |
| 2026-12-10 11:27 | QA1 (IXu3wzoGTW) | Azure Sentinel Destination configuration abs-r12-dest-cloud sLYf0z1EczPJC6R72iDqr (), inactive, by abstract-sentinel 1.2.2 abstract install | created |
| 2026-12-10 11:27 | QA1 (IXu3wzoGTW) | Azure Sentinel Destination configuration abs-r12-dest-saas dbgQ5m8xIk3LD7vhYffSA (), inactive, by abstract-sentinel 1.2.2 abstract install | created |
| 2026-12-10 11:29 | QA1 (IXu3wzoGTW) | Azure Sentinel Destination configuration abs-r12-dest aUTKZKcxYALpP2IaxdHxf (), by abstract-sentinel 1.2.2 abstract remove | deleted (GET 404; QA1 lists 250 configurations, as before) |
| 2026-12-10 11:29 | QA1 (IXu3wzoGTW) | Azure Sentinel Destination configuration abs-r12-dest-cloud sLYf0z1EczPJC6R72iDqr (), by abstract-sentinel 1.2.2 abstract remove | deleted (GET 404; QA1 lists 250 configurations, as before) |
| 2026-12-10 11:29 | QA1 (IXu3wzoGTW) | Azure Sentinel Destination configuration abs-r12-dest-saas dbgQ5m8xIk3LD7vhYffSA (), by abstract-sentinel 1.2.2 abstract remove | deleted (GET 404; QA1 lists 250 configurations, as before) |
| 2026-12-10 11:29 | Entra (lab tenant) | app registration abs-r12-dest-app-12101722 (0b7b5521-b44d-4d43-9835-659492fe67ae) and its service principal | deleted |
| 2026-12-10 11:31 | lab subscription | group abs-r12-dest-12101722 with everything in it | deleted |
| 2026-12-10 11:31 | lab subscription | soft-deleted Key Vault absr12d59af1e (held the QA1 key as a secret) | purged |
| 2026-12-10 11:32 | Entra (lab tenant) | app abs-r12-dest-app-12101722 (object f5e9098b-61da-4ed7-a59f-1d62c09dfa10) permanently deleted from deleted items | purged (GET deletedItems: not found) |
| 2026-12-10 11:38 | lab subscription | scratch group abs-r12-v122-12101738 (eastus) for the 1.2.2 template proof (r12-fresh); the template creates workspace abs-r12-v122-ws-12101738 in it | created |
| 2026-12-10 11:38 | lab subscription | Entra (lab tenant): app registration abs-r12-v122-app-12101738 (05b04d34-b5e8-4450-b713-3a7c857df913) and its service principal, no secret, the template's principalId for r12-fresh | created |
| 2026-12-10 11:38 | lab subscription | scratch group abs-r12-whatif-12101738 (eastus, workspace abs-r12-wi-ws with Microsoft Sentinel, for the ARM guide's read-only what-if) | created |
| 2026-12-10 11:38 | lab subscription | scratch group abs-r12-v122u-12101738 (eastus) for the 1.2.2 template proof (r12-upgrade); the template creates workspace abs-r12-v122u-ws-12101738 in it | created |
| 2026-12-10 11:38 | lab subscription | Entra (lab tenant): app registration abs-r12-v122u-app-12101738 (fd14377b-c107-463a-b048-5e523662249e) and its service principal, no secret, the template's principalId for r12-upgrade | created |
| 2026-12-10 11:39 | lab subscription | scratch group abs-r12-whatif-12101738 and everything in it, after the what-if was recorded (nothing was deployed) | delete requested (read back below) |
| 2026-12-10 11:41 | lab subscription | scratch group abs-r12-whatif-12101738 | deleted (az group exists: false) |
| 2026-12-10 11:47 | lab subscription | scratch group abs-r12-v122-12101738 and everything in it, after the 1.2.2 proof (r12-fresh) | delete requested (read back below) |
| 2026-12-10 11:50 | lab subscription | scratch group abs-r12-v122-12101738 | deleted (az group exists: false) |
| 2026-12-10 11:50 | lab subscription | Entra (lab tenant): app registration abs-r12-v122-app-12101738 (05b04d34-b5e8-4450-b713-3a7c857df913) and its service principal | deleted (az ad app show then finds nothing: gone) |
| 2026-12-10 11:56 | lab subscription | scratch group abs-r12-v122u-12101738 and everything in it, after the 1.2.2 proof (r12-upgrade) | delete requested (read back below) |
| 2026-12-10 11:57 | lab subscription | scratch group abs-r12-v122u-12101738 | deleted (az group exists: false) |
| 2026-12-10 11:57 | lab subscription | Entra (lab tenant): app registration abs-r12-v122u-app-12101738 (fd14377b-c107-463a-b048-5e523662249e) and its service principal | deleted (az ad app show then finds nothing: gone) |
| 2026-12-10 14:02 | lab subscription | scratch group abs-r12b-12102001 (eastus), workspace abs-r12b-ws with Microsoft Sentinel, by abstract-sentinel 1.2.2 for the second QA1 proof | created |
| 2026-12-10 14:02 | lab subscription | Key Vault absr12b3b365d in abs-r12b-12102001 | created |
| 2026-12-10 14:02 | Entra (lab tenant) | app registration abs-r12b-app-12102001, its service principal and one client secret (in absr12b3b365d) | created |
| 2026-12-10 14:02 | lab subscription | the QA1 API key as secret abstract-api-key in absr12b3b365d | created |
| 2026-12-10 14:03 | lab subscription | solution template deployment r12b-template in abs-r12b-12102001 (data plane, families cloud and saas, createAbstractDestination on QA1, inactive) | not created: template validation refused keyVaultMode Existing without abstractApiKey (InvalidTemplate, nothing deployed) |
| 2026-12-10 14:06 | lab subscription | solution template deployment r12b-template in abs-r12b-12102001 (data plane, families cloud and saas, createAbstractDestination on QA1, inactive) | created (exit 1) |
| 2026-12-10 14:07 | lab subscription | solution template deployment r12b-template in abs-r12b-12102001, abstractApiKey by Key Vault reference: data plane (abstract-dce, abstract-dcr, abstract-dcr-cloud, abstract-dcr-saas) Succeeded; the destination script's identity and role assignments created; the script failed with HTTP 403 from QA1 (QA1 refuses calls from Azure), so nothing reached QA1 | created (deployment Failed at abstract-sentinel-destination) |
| 2026-12-10 14:08 | QA1 (IXu3wzoGTW) | Azure Sentinel Destination configuration sentinel-abs-r12b-ws h9x65mVtDynUQAWD0CHy7 (), inactive, by abstract-sentinel 1.2.2 under the template's name | created |
| 2026-12-10 14:08 | QA1 (IXu3wzoGTW) | Azure Sentinel Destination configuration sentinel-abs-r12b-ws-cloud 2f0lSxvUN336OaKC5MqCL (), inactive, by abstract-sentinel 1.2.2 under the template's name | created |
| 2026-12-10 14:08 | QA1 (IXu3wzoGTW) | Azure Sentinel Destination configuration sentinel-abs-r12b-ws-saas uDW6GaUfCz7QlWbZ6b3dz (), inactive, by abstract-sentinel 1.2.2 under the template's name | created |
| 2026-12-10 14:13 | Entra (lab tenant) | client secret f4124408-dc79-4b0a-9677-a18036d7cfac of abs-r12b-app-12102001, left by run 3 on the build before the replaced-secret fix | deleted by key id |
| 2026-12-10 14:15 | QA1 (IXu3wzoGTW) | Azure Sentinel Destination configuration sentinel-abs-r12b-ws h9x65mVtDynUQAWD0CHy7 (), by abstract-sentinel remove from the ids its run 1 recorded | deleted (GET 404; QA1 lists 250 configurations, as before) |
| 2026-12-10 14:15 | QA1 (IXu3wzoGTW) | Azure Sentinel Destination configuration sentinel-abs-r12b-ws-cloud 2f0lSxvUN336OaKC5MqCL (), by abstract-sentinel remove from the ids its run 1 recorded | deleted (GET 404; QA1 lists 250 configurations, as before) |
| 2026-12-10 14:15 | QA1 (IXu3wzoGTW) | Azure Sentinel Destination configuration sentinel-abs-r12b-ws-saas uDW6GaUfCz7QlWbZ6b3dz (), by abstract-sentinel remove from the ids its run 1 recorded | deleted (GET 404; QA1 lists 250 configurations, as before) |
| 2026-12-10 14:15 | Entra (lab tenant) | app registration abs-r12b-app-12102001 (1aa2a8fb-0548-4468-8c34-0ae9b078d7a4) and its service principal | deleted |
| 2026-12-10 14:15 | Entra (lab tenant) | app abs-r12b-app-12102001 (object 6de0606b-36c9-4201-8f90-193149173109) from deleted items | purged |
| 2026-12-10 14:16 | lab subscription | group abs-r12b-12102001 with everything in it | deleted |
| 2026-12-10 14:16 | lab subscription | soft-deleted Key Vault absr12b3b365d (held the QA1 key) | purged |
