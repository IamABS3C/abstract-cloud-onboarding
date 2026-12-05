# The ACME Sentinel test bed

Matt made this the standing test bed for Sentinel automation, playbook and destination-creation testing on 2026-12-05.
It is kept: nothing here is torn down, and re-running over what exists is expected. Do not run anything here at the
same time as another round without agreeing it with the coordinator first. Every object, and why it exists, is logged in
[created-objects.md](created-objects.md).

**The connector holds the ACME API key.** The four API poller connections below were connected with the ACME tenant's
key under a one-time exception Matt approved for round 6. Anyone who can read the workspace's data connectors can read
that key, so give access to this resource group accordingly.

## What is here

Azure lab subscription `507fb9e4-adf6-4813-aee4-793198e23390`, resource group `abs-r6-cli-acme-12051704` (eastus).

| Kind | Name |
|---|---|
| Workspace (Microsoft Sentinel on) | `abs-r6-cli-acme-ws` |
| Key Vault | `abs6cli6985d6`: `abstract-api-key` (the ACME key the playbooks use), `abstract-api-key-r6-keynew` (a 1-day key, evidence 546), the app's client secret |
| App registration | `abs-r6-cli-acme-app`, client id `4e61a4ed-9d9e-4473-a1c8-5071ddb9bac5` |
| Playbooks | `Abstract-Enrich-Incident`, `Abstract-Verdict`, `Abstract-Tune-At-Source`, the custom connector `Abstract-Security-API`, and their `abstractsecurity-*` and `azuresentinel-*` connections |
| Automation rules | the two from the CLI manifest: run Verdict on Abstract incidents, Tune at source on closed Abstract incidents |
| Intake | `abstract-dce` and the `abstract-dcr*` rules (main, every vendor, every family) |
| API pollers (hold the ACME key) | `AbstractApiInsightsR6`, `AbstractApiRulesR6`, `AbstractApiVolumeR6`, `AbstractApiMttxR6`, writing through `abstract-api-dce` and `Abstract-Api-DCR` to `AbstractInsights_CL`, `AbstractRules_CL`, `AbstractVolume_CL` and `AbstractMttx_CL` |

ACME tenant (`k5ZkaL1zrx`):

| Kind | Id | State |
|---|---|---|
| Sentinel destination | `TXUDaFWj4hkeOSfT8LEU2` | inactive |
| Sentinel destination | `FMHmoMEX35McnpV81bTwG` (`abstract-sentinel-r6-active-acme`) | active |
| Route | `BgZs2ypfpe`: source `hwrpS0N8U5kFfFpJg9chV` (an HTTP collector I created) to `FMHmoMEX35McnpV81bTwG` | enabled, but the collector refuses this Mac's address (evidence 544) |
| API key | `iwoxEcFP1-` | expires about 2026-12-06 20:50 UTC |

## Re-running the option matrix

From the repository root, with the lab account signed in to `az`, and the ACME key in the keychain account
`profile:acme:api_key` under the service `abstract-integrations-lab`:

```bash
# the run state (group, workspace, vault, settings path) is in tools/sentinel-solution/cli/lab/state-r6-cli-acme.env
bash tools/sentinel-solution/cli/lab/run_r6.sh cli acme <first evidence number> m-read    # every read and report command
bash tools/sentinel-solution/cli/lab/run_r6.sh cli acme <first evidence number> m-items   # install every item again
bash tools/sentinel-solution/cli/lab/run_r6.sh cli acme <first evidence number> m-flags   # the remaining flags and old --action forms
bash tools/sentinel-solution/cli/lab/run_r6.sh cli acme <first evidence number> tests     # the playbook tests on the ACME insights
bash tools/sentinel-solution/lab/r6/arm_matrix.sh <evidence number>                     # every ARM opt-in value, as a what-if
python3 tools/sentinel-solution/lab/r6/connect_api_poller.py count abs-r6-cli-acme-12051704 abs-r6-cli-acme-ws <out.json>
python3 tools/sentinel-solution/lab/r6/option_matrix.py --derive   # rebuild option-results.json from the evidence
python3 tools/sentinel-solution/lab/r6/option_matrix.py            # print the matrix and tested / total; exit 1 on drift
```

The `remove` phase of run_r6.sh deletes what the run made. It is not part of the matrix, and on this test bed it must
not be run without Matt's say-so.
