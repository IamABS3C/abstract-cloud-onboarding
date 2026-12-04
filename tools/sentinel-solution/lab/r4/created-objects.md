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
