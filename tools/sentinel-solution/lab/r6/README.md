# Round 6 lab objects

The ACME Sentinel test bed is retired. On 2026-12-05 Matt approved deleting everything round 6 created on ACME and in
Azure, and moving the remaining testing to QA1. Every create and every delete, with its read-back, is logged in
[created-objects.md](created-objects.md).

## Deleted (each confirmed by a live read first, one call each, read back after)

ACME tenant (`k5ZkaL1zrx`):

| Kind | Id | Read-back |
|---|---|---|
| Route | `BgZs2ypfpe` (Synthetic Scenario Ingest (lab) to `abstract-sentinel-r6-active-acme`) | gone from the pipeline list |
| Sentinel destination | `FMHmoMEX35McnpV81bTwG` (`abstract-sentinel-r6-active-acme`) | 404 Configuration not found |
| Sentinel destination | `TXUDaFWj4hkeOSfT8LEU2` | 404 Configuration not found |
| Tuning filter | `3CKjfXIJeJ` | gone from the filter list |
| API key | `iwoxEcFP1-` | gone from the key list |

Azure lab subscription `507fb9e4-adf6-4813-aee4-793198e23390`: see created-objects.md for the groups, the app
registration, the purged Key Vault and the not-found reads of the four API poller connections.

## Kept

- ACME source `hwrpS0N8U5kFfFpJg9chV` 'Synthetic Scenario Ingest (lab)' (it predates round 6), the ASE verdict task
  records, insight `T608WA59Nz`, and every rule.
- For the QA1 testing: resource group `abs-r6-az-qa1-12051751` with its app registration `abs-r6-az-qa1-app` and Key
  Vault `abs6azf3511c`, and QA1 destination `plIXFzxKoenV2GpUJ539J`.

## Re-running the option matrix

The matrix result is derived from the evidence files, which stay in the repository, so it no longer needs the test bed:

```bash
python3 tools/sentinel-solution/lab/r6/option_matrix.py --derive   # rebuild option-results.json from the evidence
python3 tools/sentinel-solution/lab/r6/option_matrix.py            # print the matrix and tested / total; exit 1 on drift
```

Re-running the live phases of `tools/sentinel-solution/cli/lab/run_r6.sh` or `arm_matrix.sh` needs a new scratch group,
and on QA1 it waits for the plan the coordinator asked for.
