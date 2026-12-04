# Round 3: objects created outside scratch resource groups (delete each; record the deletion here)

| when (UTC) | where | object | status |
|---|---|---|---|
| 2026-12-04 03:43 | ACME k5ZkaL1zrx | insight kaDS9FdVm5 (playbook lab proof) | created |
| 2026-12-04 ~04:10 | ACME k5ZkaL1zrx | tuning filter f2unAmUqpO (made by Abstract-Tune-At-Source in the live proof; applied_rule_count 0) | created |
| 2026-12-04 ~04:12 | ACME k5ZkaL1zrx | tuning filter f2unAmUqpO | deleted (DELETE 204; list total 7 -> 6, nanoid absent) |
| 2026-12-04 ~04:12 | ACME k5ZkaL1zrx | insight kaDS9FdVm5 | deleted (DELETE 204; GET 404 "Insight not found") |
| 2026-12-04 04:10 | Entra (lab tenant) | app registration abs-r3-218-test-app (478eccee-61b7-46a5-be88-160487a04aab) and its service principal | created |
