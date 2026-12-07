# API connector item: the DCR, tables and DCE now deploy

Measured on 2026-12-06 (UTC) in the scratch group `abs-r7-apiconn-1206` of the lab subscription. Azure only, with no Abstract key. Evidence files are numbered 603.

## Round 6's reading, checked

The piece (`_pieces/.../api-connector/azuredeploy.json`) has a nested deployment, `abstract-api-connector`. At its top level it held:
- a contentTemplate whose `properties.mainTemplate` contained the definition, metadata, `Abstract-Api-DCR` and the four tables;
- the definition again, its metadata, the connections contentTemplate, and the contentPackage.

So the DCR and the tables existed only as contentTemplate data, and nothing at the top level deployed them. No DCE appeared anywhere. Round 6's reading is correct. `test_api_connector_deploys_r7.py` failed 3 of 6 before the change (`evidence/603-api-connector-tests-before-fix.txt`).

## The DCE question, settled by deployment

Microsoft's CCF page says: "A DCE is a requirement for a DCR. Only one DCE is created per log analytics workspace DCR deployment. Every DCR deployed for a Microsoft Sentinel workspace uses the same DCE." It also says "A DCR must have a corresponding DCE in the same region." (learn.microsoft.com/azure/sentinel/create-codeless-connector). The page's own example names that DCE after the workspace, and does not say who creates it.

I tested this on a real workspace:
- I deployed the package with the DCR at the top level on a fresh Sentinel workspace. ARM refused it with `InvalidEndpoint`: the DCE `…/dataCollectionEndpoints/abs-r7-ac-ws` "does not exist in the region of the data collection rule" (`evidence/603-pull-deploy-no-dce.json`).
- Neither Sentinel onboarding nor anything else had created that DCE.

So the package now creates the workspace-named DCE: public, in the workspace region, and the DCR depends on it. I kept the DCE rather than switching to a Direct DCR because the poller's `dcrConfig.dataCollectionEndpoint` takes a DCE ingestion URL. The copies inside mainTemplate are unchanged.

## Item install, read back

Steps:
1. Created a new Sentinel workspace, `abs-r7-ac-ws2`.
2. Installed the api-connector piece twice: `r7ac-piece-1`, then `r7ac-piece-2`. Both Succeeded.

What exists after the installs (`evidence/603-readback.txt`):
- **DCE `abs-r7-ac-ws2`:** eastus, public network access Enabled, ingestion endpoint `https://abs-r7-ac-ws2-ss7r.eastus-1.ingest.monitor.azure.com`.
- **DCR `Abstract-Api-DCR`:** points at that DCE and that workspace, and has 5 dataflows: Custom-AbstractInsights_CL, Microsoft-ASimAlertEventLogs, Custom-AbstractRules_CL, Custom-AbstractVolume_CL, Custom-AbstractMttx_CL.
- **Tables (Analytics plan, all Succeeded):**

  | Table | Columns |
  |---|---|
  | AbstractInsights_CL | 24 |
  | AbstractRules_CL | 21 |
  | AbstractVolume_CL | 4 |
  | AbstractMttx_CL | 11 |

The second install over the top is clean. Every operation of the nested deployment came back Succeeded/OK: the DCE, the 4 tables, the DCR, both contentTemplates, the definition, the metadata and the package. Nothing failed or was left behind.

## Found while proving it (not fixed here)

`Abstract-Api-DCR` has one fixed name per resource group. When the piece was installed for a second workspace in the same group, the DCR was retargeted to that workspace. The first workspace's DCR is gone: `abs-r7-ac-ws` kept its DCE and tables, but no DCR points at it anymore. The same name is used in the Content hub copy. A per-workspace name would change what the Content hub install and the connector page expect, so this is reported, not changed.

## Not covered

The portal's Connect, which fills `dcrConfig` and creates the pollers, needs an Abstract API key and was not run. What it puts in `dcrConfig.dataCollectionEndpoint` is still unmeasured.
