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
