# API connector: what the portal's Connect uses, and a follow-up

Read back on 2026-12-07 from `abs-r8-connect-12072154`, after the first successful portal Connect.

- Connect made four active pollers: insights every 15 minutes, and rules, volume and mean times every 60. All four call `https://api.abstractsecurity.app`.
- All four write through a rule and an endpoint the portal made itself: `Microsoft-Sentinel-Abstract-Api-DCR-<first 12 characters of the workspace's customer id>` and `ASI-<customer id>`.
- No poller uses the rule or the endpoint our template deploys.

The portal builds its rule from the one stored in the contentTemplate. It adds 32 characters to that name, and Azure allows 64 in all. Round 7 had put the workspace name in the stored rule, so the portal's rule came to 75 characters and Connect failed. The stored name is `Abstract-Api-DCR` again, and `tools/sentinel-solution/test_ccf_connect.py` holds the limit.

## Proof: rows after the portal Connect

The test used the api-connector piece in this change, deployed over `abs-r8-connect-12072154` with no key in the deployment. The coordinator checked that the deployed template hash (12303079715717907689) is that of this change's piece, and took the counts below. The Abstract tenant was ACME. Rows at 2026-12-07 22:38Z:

| Table | Rows |
|---|---|
| AbstractInsights_CL | 470 |
| AbstractRules_CL | 1000 |
| AbstractVolume_CL | 72 |
| AbstractMttx_CL | 1 |

- ACME's rules API reports a `total_count` of 1000 and an empty second page, so the rule list is as complete as the API gives.
- The portal created the rule `Microsoft-Sentinel-Abstract-Api-DCR-f2a90b87-468` (48 characters) and the endpoint `ASI-f2a90b87-468e-4358-8db7-e0acef0a9665`. `f2a90b87-468` is the first 12 characters of the workspace's customer id.
- The resource group was deleted after the test.

**Confirmed:** the base URL box was left blank for this Connect (Matt, 2026-12-07), and all four pollers call `https://api.abstractsecurity.app`, so the blank default works in the portal.

## Follow-up

Done in round 9: `api-connector-trim-proof.md`.

Stop deploying the two resources Connect does not use:

- the rule `Abstract-Api-DCR-<workspace>`
- the endpoint named after the workspace

Before removing them:

- Check that no poller in an existing install names either one. A connection made outside the portal could.
- Keep the four tables until a Connect on a workspace without them shows that the portal makes them.
- Update `api_connector.deployable()`, `build_items.py`, the CLI's api-connector item, the `deployApiConnector` text and `test_api_connector_deploys_r7.py` together.
- A redeploy does not delete what an earlier install made, so the release notes must say both can be deleted once nothing uses them.

## Corrections to the round 7 proofs

- `api-connector-dcr-name-proof.md` says a customer with the old rule should connect again and then delete it. That is wrong: the portal's connection never used our rule, so nobody has to reconnect or delete anything.
- `api-connector-deploy-proof.md` left open what Connect puts in the pollers' `dcrConfig`. It is the portal's own rule and endpoint, above.
