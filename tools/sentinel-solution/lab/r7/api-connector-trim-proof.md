# API connector: no top-level rule or endpoint (round 9)

This is the follow-up from `api-connector-connect-followup.md`. The portal's Connect makes its own rule and endpoint, and no poller used ours. So the api-connector deployment no longer makes `Abstract-Api-DCR-<workspace>` or the endpoint named after the workspace.

What stays:

- **The four tables** stay at the top level: AbstractInsights_CL, AbstractRules_CL, AbstractVolume_CL and AbstractMttx_CL. Workbooks and rules query them before anyone connects.
- **The contentTemplate copies** stay unchanged, including the stored rule name `Abstract-Api-DCR` that Connect reads.

The test is `tools/sentinel-solution/test_api_connector_trim_r9.py`. It failed on origin/main ad120b1f in 3 of its 6 cases (evidence 610) and passes on this change.

## Fresh install

The proof deployed the full solution template, sha256 `4002ad28d4cdb3dfbe52a6ba80f8a424e6f50cf65e1e9136c1d7e3734aa011b0`, into the new group `abs-r9-trim-12080041` in eastus on 2026-12-08. It used these settings:

- a new workspace
- the API connector on
- Content hub on
- no Abstract key
- `keyVaultMode` None
- `createAbstractDestination` false

The script was `cli/lab/r9_trim.sh fresh`, and the output is in evidence 611.

Results:

- The pre-deploy what-if showed Create 103, against Create 105 for the published template.
- The deployment Succeeded in 8 min 20 s.
- The read-back found **106 of 106** resources: every what-if Create plus the three playbook grants.
- Rules in the group: `abstract-dcr`, `abstract-dcr-csl` and `abstract-dcr-cloud`.
- Endpoints in the group: `abstract-dce`.
- A GET of `dataCollectionRules/Abstract-Api-DCR-abs-r9-trim-ws-12080041` and of `dataCollectionEndpoints/abs-r9-trim-ws-12080041` returned Not Found.
- All four API tables exist.

## Upgrade over the published template

The published template came from absec-destinations main, sha256 `c94c5d8f…`, which is the PR 111 template. Its api-connector deployment has the top-level rule and endpoint. It was installed in the new group `abs-r9-upg-12080041` with the same settings, and then this change's template was deployed over it. The output is in evidence 612.

Results:

- The first deployment Succeeded. The rule `Abstract-Api-DCR-abs-r9-upg-ws-12080041` and the endpoint `abs-r9-upg-ws-12080041` both returned 200.
- The second what-if showed Modify 86, NoChange 17 and Ignore 3. The old rule and endpoint were listed as **Ignore**, not Delete.
- The second deployment Succeeded in 1 min 22 s.
- Both old resources still return 200 afterwards. An existing customer keeps them. Nothing uses them, they are harmless, and the `deployApiConnector` text says so.

## Not measured here

Connect was not run on a fresh workspace without the top-level rule and endpoint, because no Abstract key was used. That Connect works without them is inferred from the round 8 Connect read-back, where all four pollers used only the portal's own `Microsoft-Sentinel-Abstract-Api-DCR-*` rule and `ASI-*` endpoint.

All three scratch groups were deleted and read back as gone, along with the two throwaway apps (`created-objects.md`). That includes the what-if group `abs-r9-whatif-12080041`.
