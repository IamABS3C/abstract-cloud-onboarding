# Round 6: objects created (delete each; record the deletion here)

| when (UTC) | where | object | status |
|---|---|---|---|
| 2026-12-05 12:06 | Azure lab subscription | scratch group abs-r6-fb-1205 (workspace abs-r6-fb-ws, data stack abstract-sentinel-data, fallback table proof per mode) | created |
| 2026-12-05 12:20 | Azure lab subscription | storage account abs6fbb9e05c in abs-r6-fb-1205 (private container, the round 6 build for Cloud Shell, read by a 6-hour SAS) | created |
| 2026-12-05 12:2x-13:3x | Azure lab subscription | inside abs-r6-fb-1205: data stack abstract-sentinel-data, content stacks abstract-sentinel-content then abstract-sentinel-content-stack, Sentinel content (rules, workbooks, parser, connector page), one rule edit (Finding description), one explicit rule removal | created / changed in the group |
| 2026-12-05 14:36 | Azure lab subscription | abstract-sentinel uninstall: content stack deleted with its resources, data stack let go; tables AbstractEventLogs_CL and OktaV2_CL read back present (evidence 508) | deleted (content) |
| 2026-12-05 14:42 | Azure lab subscription | scratch group abs-r6-fb-1205 with the workspace, endpoint, rule, tables and storage account | deleted (az group exists: false) |
| 2026-12-05 | Cloud Shell (lab account) | ~/abs6, ~/r6.json and report folders in the ephemeral Cloud Shell sessions | ephemeral, gone with the session |
| 2026-12-05 | QA1, ACME | nothing: no Abstract API object was created in round 6 | none |
| 2026-12-05 14:54 | Azure lab subscription | scratch group abs-r6-final-1205 (final pass: Az PowerShell engine, data stack, automation grant) | created |
| 2026-12-05 15:02 | Azure lab subscription | abs-r6-final-1205 with its workspace, data stack and the Automation Contributor grant (granted, read back, removed by the tool before) | deleted (az group exists: false) |
| 2026-12-05 16:20 | Azure lab subscription | scratch group abs-r6-wif-1205 (read-only what-if for the ARM guide proof after the review fix to main.bicep) | created |
| 2026-12-05 16:21 | Azure lab subscription | scratch group abs-r6-wif-1205 (nothing was deployed in it) | deleted (az group exists: false) |
| 2026-12-05 16:58 | Azure lab subscription | scratch group abs-r6-ws-1205 with workspace abs-r6-disc-ws and Microsoft Sentinel (the workspace the Discovery run reads) | created through the tool |
| 2026-12-05 16:59 | Azure lab subscription | discovery deploy: group abs-r6-disc-1205 (identity, storage, deployment scripts) and the identity's role assignments on abs-r6-ws-1205 | created through the tool |
| 2026-12-05 17:04 | Azure lab subscription | run_r6.sh cli acme: scratch group abs-r6-cli-acme-* (workspace, Sentinel, Key Vault, app registration, intake, parser, rule) | created through the tool |
| 2026-12-05 17:17 | Azure lab subscription | discovery remove: identity role assignments, module records, group abs-r6-disc-1205; then workspace remove: group abs-r6-ws-1205 | deleted through the tool (az group exists: false for both) |
| 2026-12-05 17:19 | ACME (k5ZkaL1zrx) | Abstract destination TXUDaFWj4hkeOSfT8LEU2 'abstract-sentinel-r6-cli-abs-r6-cli-acme-12051704' (inactive), made by run_r6.sh cli acme | created |
| 2026-12-05 | note | The session scratchpad holding the round 6 clone was wiped after 17b0923d. Lost with it: the unpushed test fixes (redone in this commit), evidence 522 to 524 and the merge of main. The scratch groups abs-r6-cli-acme-12051704 and abs-r6-az-qa1-12051751, the ACME destination TXUDaFWj4hkeOSfT8LEU2 and the app registration abs-r6-cli-acme-app survive in Azure and ACME and are cleaned up below. The tuning filter I0KBNGvxMH that the lost Tune at Source run made on ACME was already deleted (DELETE 204; the list went back to the 6 filters there before). | recorded |
| 2026-12-05 19:34-19:42 | Azure lab subscription | run_r6.sh cli acme tests: Sentinel test incidents 13 to 17 in abs-r6-cli-acme-12051704 (incident 17 closed as a false positive for Tune at Source) | created in the group |
| 2026-12-05 19:42 | ACME (k5ZkaL1zrx) | tuning filter fbtvQX3zto 'Sentinel false positive: stop alerting on source address 203.0.113.10' (applied to 0 rules), made by the Abstract-Tune-At-Source test run | created |
| 2026-12-05 19:50 | ACME (k5ZkaL1zrx) | tuning filter fbtvQX3zto | deleted (DELETE 204; list back to the 6 filters there before) |
