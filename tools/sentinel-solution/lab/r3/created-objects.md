# Round 3: objects created outside scratch resource groups (delete each; record the deletion here)

| when (UTC) | where | object | status |
|---|---|---|---|
| 2026-12-04 03:43 | ACME k5ZkaL1zrx | insight kaDS9FdVm5 (playbook lab proof) | created |
| 2026-12-04 ~04:10 | ACME k5ZkaL1zrx | tuning filter f2unAmUqpO (made by Abstract-Tune-At-Source in the live proof; applied_rule_count 0) | created |
| 2026-12-04 ~04:12 | ACME k5ZkaL1zrx | tuning filter f2unAmUqpO | deleted (DELETE 204; list total 7 -> 6, nanoid absent) |
| 2026-12-04 ~04:12 | ACME k5ZkaL1zrx | insight kaDS9FdVm5 | deleted (DELETE 204; GET 404 "Insight not found") |
| 2026-12-04 04:10 | Entra (lab tenant) | app registration abs-r3-218-test-app (478eccee-61b7-46a5-be88-160487a04aab) and its service principal | created |
| 2026-12-04 04:23 | ACME k5ZkaL1zrx | 7 inactive Azure Sentinel destinations abs-r3-218-proof and -csl/-syslog/-windows/-cloud/-endpoint/-saas (evidence 218) | created |
| 2026-12-04 04:40 | Entra (lab tenant) | app registration abs-r3-manual-app and its service principal (by-hand guide lab run) | created |
| 2026-12-04 ~05:10 | ACME k5ZkaL1zrx | the 7 destinations of evidence 218 | deleted (DELETE /v1/configurations/{id} 200, GET /v2/configurations/{id} 404 each) |
| 2026-12-04 ~17:40 | Entra (lab tenant) | apps abs-r3-218-test-app and abs-r3-manual-app | deleted (az ad app show fails after) |
| 2026-12-04 ~17:40 | Azure lab subscription | scratch groups abs-r3-213-1204, abs-r3-214-1204, abs-r3-218-1204, abs-r3-manual-1204 (abs-r3-tblprobe-a/b and abs-r3-whatif deleted earlier) | deleted (az group list shows none, 2026-12-04) |
| 2026-12-04 ~18:00 | Azure lab subscription | abs-r3-whatif2-1204 (ARM guide what-if baseline) | deleted (az group list shows none, 2026-12-04) |
| 2026-12-04 ~19:00 | Azure lab subscription | abs-r3-whatif3-1204 (final what-if baseline) | deleted (az group list shows none, 2026-12-04) |
| 2026-12-04 ~20:30 | Azure lab subscription | abs-r3-whatif4-1204 (final what-if baseline) | deleted (az group list shows none, 2026-12-04) |
