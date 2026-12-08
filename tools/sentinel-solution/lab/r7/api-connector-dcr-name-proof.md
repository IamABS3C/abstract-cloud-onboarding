# API connector rule named per workspace: lab proof

Measured on 2026-12-07 (UTC) in the scratch group `abs-r7-dcrname-1207` of the lab subscription. Azure only, with no Abstract key. The read-back is in `evidence/605-dcr-per-workspace-readback.txt`; the tests that ran before the change are in `evidence/605-dcr-name-tests-before-fix.txt`.

The rule's name is now `Abstract-Api-DCR-<workspace name>`. The workspace part is cut to its first 47 characters, because DCR names are at most 64 characters. The template expression is `[concat('Abstract-Api-DCR-', take(parameters('workspace'), 47))]`. The same name is used in the top-level copy and in the Content hub mainTemplate copy. The connector definition does not name the rule.

## Steps

Both workspaces have Microsoft Sentinel and sit in the same resource group:

1. The piece as it was at 952b9293 (fixed name) on `abs-r7-dn-ws1`.
2. The new piece on `abs-r7-dn-ws1`, over step 1.
3. The new piece on `abs-r7-dn-ws2`.
4. The new piece again on `abs-r7-dn-ws1`.
5. The new piece again on `abs-r7-dn-ws2`.

All five deployments Succeeded. Step 4's nested operations were all Succeeded/OK.

## What exists after step 5

| Rule | Endpoint | Workspace | Immutable ID | Dataflows |
|---|---|---|---|---|
| Abstract-Api-DCR (from step 1) | abs-r7-dn-ws1 | abs-r7-dn-ws1 | dcr-96b05334… | 5 |
| Abstract-Api-DCR-abs-r7-dn-ws1 | abs-r7-dn-ws1 | abs-r7-dn-ws1 | dcr-60e82405… | 5 |
| Abstract-Api-DCR-abs-r7-dn-ws2 | abs-r7-dn-ws2 | abs-r7-dn-ws2 | dcr-b748c048… | 5 |

- **Two workspaces in one group:** each keeps its own rule, pointing at its own endpoint and workspace. Installing on ws2 left the ws1 rule unchanged. Each rule kept the same immutable ID across the reinstall (step 5 against the snapshot before it).
- **Reinstall over an old-name rule:** the old `Abstract-Api-DCR` is left in place, untouched and still pointing at ws1, and the new rule is created beside it. Nothing deletes it silently. The item catalog (`items.json`, `earlierVersion`) tells the customer to connect again on the connector page, then delete `Abstract-Api-DCR` by hand. A connection made before the upgrade names the old rule's immutable ID in its `dcrConfig`.
- **The CLI's own list:** the api-connector item now matches the prefix `Abstract-Api-DCR`. That covers the new per-workspace rule and an old fixed-name one, and still excludes the workspace DCE, the four tables and the main rule (Pester, `Round6.Tests.ps1`).

## Not covered

The portal Connect, which writes `dcrConfig`, needs an Abstract key and was not run. The statement that an earlier connection names the old rule's immutable ID comes from the poller template (`dcrConfig.dataCollectionRuleImmutableId`). It was not measured on a live connection.
