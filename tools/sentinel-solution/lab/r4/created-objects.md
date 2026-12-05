# Round 4: objects created (delete each; record the deletion here)

| when (UTC) | where | object | status |
|---|---|---|---|
| 2026-12-04 23:00 | Azure lab subscription | scratch group abs-r4-240-1204 (released template, data, screenshots, playbook runs) | created |
| 2026-12-04 23:02 | QA1 IXu3wzoGTW | rule lSQVlnA9MH r4-tune-at-source-proof-1204 (every CloudTrail event of dataset wasm-qa-functions -> finding) | created |
| 2026-12-04 23:07 | QA1 IXu3wzoGTW | tuning filter chZEUUveoL (playbook shape for 96.246.140.131), attached to rule lSQVlnA9MH | created |
| 2026-12-04 23:13 | QA1 IXu3wzoGTW | tuning filter TbYQ2pSiKP (round 3 playbook shape, control) | created |
| 2026-12-04 23:34 | Azure lab subscription | role Microsoft Sentinel Automation Contributor for the Azure Security Insights app on abs-r4-240-1204 (runPlaybook refused without it: deployPlaybookAutomationRules was off) | created (goes with the group) |
| 2026-12-04 23:47 | QA1 IXu3wzoGTW | rule lSQVlnA9MH: filters detached (PUT tuning-filters []), disabled, deleted (DELETE /v4/rules 200; GET 404 "not found") | deleted |
| 2026-12-04 23:47 | QA1 IXu3wzoGTW | tuning filters chZEUUveoL and TbYQ2pSiKP (DELETE 204 each; list total back to 77, both absent) | deleted |
| 2026-12-04 23:48 | ACME k5ZkaL1zrx | none: the confidence-0 lab insight was not created (the session's permission check refused POST /v1/insights/) | not created |
| 2026-12-04 23:53 | ACME k5ZkaL1zrx | tuning filter LZm2S4EM9O made by Abstract-Tune-At-Source (branch template) in the live run; applied_rule_count 0 | created |
| 2026-12-04 23:54 | ACME k5ZkaL1zrx | tuning filter LZm2S4EM9O (DELETE 204; list total 7 -> 6, nanoid absent) | deleted |
| 2026-12-05 00:01 | Azure lab subscription | scratch group abs-r4-240-1204 with its role grant, lab rules and incidents | deleted (az group exists: false) |
| 2026-12-05 00:05 | Azure lab subscription | scratch group abs-r4-whatif-1204 (workspace + Sentinel only, what-if baseline for arm_proof.json) | created |
| 2026-12-05 00:09 | Azure lab subscription | abs-r4-whatif-1204 | deleted (az group exists: false) |
| 2026-12-05 12:40 UTC | QA1 IXu3wzoGTW | rule bsqcNcCb0b "Sentinel Tune at Source demo": restores deleted lSQVlnA9MH from evidence 242 (same conditions; CREATE_FINDING on every CloudTrail event of dataset wasm-qa-functions); created disabled, state development, for demos (Matt, 2026-12-05) | KEPT, do not delete |
| 2026-12-05 12:41 UTC | QA1 IXu3wzoGTW | tuning filter 4QGGfHy9QD "Sentinel false positive: stop alerting on source address 96.246.140.131" (the fixed playbook's shape, as chZEUUveoL), attached to bsqcNcCb0b | KEPT, do not delete |
| 2026-12-05 02:10 | Azure lab subscription | scratch group abs-r4-shots-1205 (main's template, data, screenshots) | created |
| 2026-12-05 02:31 | Azure lab subscription | role Microsoft Sentinel Automation Contributor for Azure Security Insights on abs-r4-shots-1205 (for playbook run history) | created (goes with the group) |
| 2026-12-04 (coordinator) | ACME k5ZkaL1zrx | insight T608WA59Nz "Lab test: Sentinel verdict playbook, no-event insight (confidence 0)", tag sentinel-lab-test, used by evidence 248 | KEPT BY REQUEST (Matt, 2026-12-04) |
| 2026-12-05 03:49 | Azure lab subscription | scratch group abs-r4-whatif-1205 (workspace + Sentinel only, what-if baseline for arm_proof.json) | created |
| 2026-12-05 03:52 | Azure lab subscription | abs-r4-whatif-1205 | deleted (az group exists: false) |
| 2026-12-05 04:11 | Azure lab subscription | scratch group abs-r4-shots-1205 with its role grant, the three Deploy to Azure pieces (evidence 249), lab rules and incidents | deleted (az group exists: false) |
