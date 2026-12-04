# Round 3: objects created outside scratch resource groups (delete each; record the deletion here)

| when (UTC) | where | object | status |
|---|---|---|---|
| 2026-12-04 03:43 | ACME k5ZkaL1zrx | insight kaDS9FdVm5 (playbook lab proof) | created |
| 2026-12-04 ~04:10 | ACME k5ZkaL1zrx | tuning filter f2unAmUqpO (made by Abstract-Tune-At-Source in the live proof; applied_rule_count 0) | created |
| 2026-12-04 ~04:12 | ACME k5ZkaL1zrx | tuning filter f2unAmUqpO | deleted (DELETE 204; list total 7 -> 6, nanoid absent) |
| 2026-12-04 ~04:12 | ACME k5ZkaL1zrx | insight kaDS9FdVm5 | deleted (DELETE 204; GET 404 "Insight not found") |
