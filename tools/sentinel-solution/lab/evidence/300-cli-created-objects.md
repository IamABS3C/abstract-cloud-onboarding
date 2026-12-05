# abstract-sentinel lab: created-objects ledger (round 5, evidence 300-349)

Every object the two lab runs created, as each run's JSON record lists it (`created`), and every removal (`removed`).
Scratch resource groups only: abs-cli5-cli-12050546 (Azure CLI engine) and abs-cli5-az-12050555 (Az PowerShell engine), subscription 507fb9e4-adf6-4813-aee4-793198e23390.
abstract-sentinel-solution-lab was not touched. Abstract objects: ACME, vendor account k5ZkaL1zrx; the tool deletes them by the id its own create returned.
Final read-back of every object: 342-cli-cleanup-verified.txt. Role grants made by the lab operator (not the tool): 340.

## Created (75)

| engine | where | kind | name | id |
|---|---|---|---|---|
| cli | azure | resourceGroup | abs-cli5-cli-12050546 | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546 |
| cli | azure | workspace | abs-cli5-cli-ws | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws |
| cli | azure | sentinelOnboarding |  | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/onboardingStates/default |
| cli | azure | keyVault | abs5clif15f7c | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.KeyVault/vaults/abs5clif15f7c |
| cli | azure | entraApp | Abstract-Sentinel-App (client ID 91c5d452-9176-49bb-b5e4-223df70cddd2) | e2217bbe-f276-4104-a1af-e2d6dfa52b6f |
| cli | azure | servicePrincipal | Abstract-Sentinel-App | 5d5aba3d-e121-4ebd-ba17-f380f7c875ec |
| cli | azure | keyVaultSecret | client secret | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.KeyVault/vaults/abs5clif15f7c/secrets/abstract-sentinel-client-secret |
| cli | azure | managedIdentity | abstract-sentinel-identity | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.ManagedIdentity/userAssignedIdentities/abstract-sentinel-identity |
| cli | azure | deployment | abstract-sentinel-intake | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-sentinel-intake |
| cli | azure | deployment | abstract-piece-data-connector | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-data-connector |
| cli | azure | deployment | abstract-piece-parser | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-parser |
| cli | azure | deployment | abstract-piece-workbook | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-workbook |
| cli | azure | deployment | abstract-piece-rule-high-or-critical | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-rule-high-or-critical |
| cli | azure | deployment | abstract-piece-rule-repeated-auth-failures | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-rule-repeated-auth-failures |
| cli | azure | deployment | abstract-piece-rule-finding | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-rule-finding |
| cli | azure | deployment | abstract-piece-rule-data-stopped | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-rule-data-stopped |
| cli | azure | deployment | abstract-piece-rule-new-source | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-rule-new-source |
| cli | azure | deployment | abstract-piece-rule-ingestion-errors | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-rule-ingestion-errors |
| cli | azure | deployment | abstract-piece-hunt-rare-product | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-hunt-rare-product |
| cli | azure | deployment | abstract-piece-rule-finding | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-rule-finding |
| cli | azure | keyVaultSecret | Abstract API key | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.KeyVault/vaults/abs5clif15f7c/secrets/abstract-api-key |
| cli | abstract | abstractApiKey | abstract-sentinel-20261205060415-17cd34 | 33TGYUw0Xo |
| cli | azure | keyVaultSecret | Abstract API key (new) | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.KeyVault/vaults/abs5clif15f7c/secrets/abstract-api-key |
| cli | abstract | abstractDestination | abstract-sentinel-lab-cli-abs-cli5-cli-12050546 | delDM4bo4ZgFavKzcG9wN |
| cli | azure | deployment | abstract-piece-playbook-connector | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-playbook-connector |
| cli | azure | deployment | abstract-piece-playbook-enrich | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-playbook-enrich |
| cli | azure | alertRule | abstract-sentinel test 20261205060857 | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/alertRules/50a730c8-6a59-428b-9615-0b9b8b7b15c8 |
| cli | azure | alertRule | abstract-sentinel test 20261205061701 | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/alertRules/1618b483-ecf8-4f45-8b9e-f66ba159bea3 |
| cli | azure | deployment | abstract-piece-playbook-verdict | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-playbook-verdict |
| cli | azure | deployment | abstract-piece-playbook-tune | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-playbook-tune |
| cli | azure | automationRule | Abstract Security - Run ASTRO Verdict on Abstract incidents | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/automationRules/e4f5a6b7-8293-5daf-1f2a-3b4c5d6e7f80 |
| cli | azure | automationRule | Abstract Security - Tune at source on closed Abstract incidents | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/automationRules/f5a6b7c8-93a4-5eb0-2a3b-4c5d6e7f8091 |
| cli | azure | deployment | abstract-piece-inventory-workbook | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Resources/deployments/abstract-piece-inventory-workbook |
| az | azure | entraApp | abs-cli5-az-app (client ID 6ccbbc0c-062b-47ea-aaca-5255cfbd4ebc) | e99bda43-bfc2-4169-9982-d3538afc1f74 |
| az | azure | servicePrincipal | abs-cli5-az-app | 77e8e12b-3103-43ab-9c05-995b7b8ca071 |
| az | azure | resourceGroup | abs-cli5-az-12050555 | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555 |
| az | azure | workspace | abs-cli5-az-ws | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws |
| az | azure | sentinelOnboarding |  | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/onboardingStates/default |
| az | azure | keyVault | abs5az03906f | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.KeyVault/vaults/abs5az03906f |
| az | azure | managedIdentity | abstract-sentinel-identity | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.ManagedIdentity/userAssignedIdentities/abstract-sentinel-identity |
| az | azure | deployment | abstract-piece-data-connector | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-data-connector |
| az | azure | deployment | abstract-piece-parser | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-parser |
| az | azure | deployment | abstract-piece-workbook | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-workbook |
| az | azure | deployment | abstract-piece-rule-high-or-critical | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-rule-high-or-critical |
| az | azure | deployment | abstract-piece-rule-repeated-auth-failures | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-rule-repeated-auth-failures |
| az | azure | deployment | abstract-piece-rule-finding | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-rule-finding |
| az | azure | deployment | abstract-piece-rule-data-stopped | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-rule-data-stopped |
| az | azure | deployment | abstract-piece-rule-new-source | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-rule-new-source |
| az | azure | deployment | abstract-piece-rule-ingestion-errors | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-rule-ingestion-errors |
| az | azure | deployment | abstract-piece-hunt-rare-product | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-hunt-rare-product |
| az | azure | deployment | abstract-piece-rule-finding | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-rule-finding |
| az | azure | keyVaultSecret | Abstract API key | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.KeyVault/vaults/abs5az03906f/secrets/abstract-api-key |
| az | abstract | abstractApiKey | abstract-sentinel-20261205061905-367c17 | UcJUWYEa6k |
| az | azure | keyVaultSecret | Abstract API key (new) | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.KeyVault/vaults/abs5az03906f/secrets/abstract-api-key |
| az | azure | deployment | abstract-piece-playbook-connector | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-playbook-connector |
| az | azure | deployment | abstract-piece-playbook-enrich | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-playbook-enrich |
| az | azure | alertRule | abstract-sentinel test 20261205062252 | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/alertRules/172286f2-0a9e-4dbd-b137-49093c69366e |
| az | azure | deployment | abstract-sentinel-intake | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-sentinel-intake |
| az | azure | deployment | abstract-piece-parser | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-parser |
| az | azure | deployment | abstract-piece-workbook | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-workbook |
| az | azure | deployment | abstract-piece-rule-high-or-critical | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-rule-high-or-critical |
| az | azure | deployment | abstract-piece-rule-repeated-auth-failures | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-rule-repeated-auth-failures |
| az | azure | deployment | abstract-piece-rule-finding | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-rule-finding |
| az | azure | deployment | abstract-piece-rule-data-stopped | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-rule-data-stopped |
| az | azure | deployment | abstract-piece-rule-new-source | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-rule-new-source |
| az | azure | deployment | abstract-piece-rule-ingestion-errors | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-rule-ingestion-errors |
| az | azure | deployment | abstract-piece-hunt-rare-product | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-hunt-rare-product |
| az | azure | deployment | abstract-piece-rule-finding | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-rule-finding |
| az | abstract | abstractDestination | abstract-sentinel-lab-az-abs-cli5-az-12050555 | scZQzGqhyqypNobHcKuwc |
| az | azure | deployment | abstract-piece-playbook-verdict | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-playbook-verdict |
| az | azure | deployment | abstract-piece-playbook-tune | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-playbook-tune |
| az | azure | automationRule | Abstract Security - Run ASTRO Verdict on Abstract incidents | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/automationRules/e4f5a6b7-8293-5daf-1f2a-3b4c5d6e7f80 |
| az | azure | automationRule | Abstract Security - Tune at source on closed Abstract incidents | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/automationRules/f5a6b7c8-93a4-5eb0-2a3b-4c5d6e7f8091 |
| az | azure | alertRule | abstract-sentinel test 20261205063848 | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/alertRules/51e44af1-42eb-403c-9ef2-ba3e43b5798e |
| az | azure | deployment | abstract-piece-inventory-workbook | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Resources/deployments/abstract-piece-inventory-workbook |

## Removed (104)

| engine | where | kind | id |
|---|---|---|---|
| cli | azure | alertRule | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/alertRules/50a730c8-6a59-428b-9615-0b9b8b7b15c8 |
| cli | azure | alertRule | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/alertRules/1618b483-ecf8-4f45-8b9e-f66ba159bea3 |
| cli | abstract | abstractDestination | delDM4bo4ZgFavKzcG9wN |
| cli | abstract | abstractApiKey | 33TGYUw0Xo |
| cli | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/metadata/LogicAppsCustomConnector-02d74bbc-67a2-54b0-96af-3c883a31ceb2 |
| cli | azure | deployment | abstract-piece-playbook-connector |
| cli | azure | Microsoft.Insights/workbooks | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Insights/workbooks/272b7e01-673f-5457-b871-8436ba44503c |
| cli | azure | deployment | abstract-piece-inventory-workbook |
| cli | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/metadata/Parser-a747a581-030c-585b-b7fe-0d56a851727b |
| cli | azure | deployment | abstract-piece-parser |
| cli | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/metadata/Workbook-59e94ace-6acd-5732-a851-b59b4736b6f0 |
| cli | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/metadata/Workbook-8035733e-31c0-5561-b0b0-121fafff0c54 |
| cli | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/metadata/Workbook-92def374-f80c-5711-8a69-b6f73b6e486e |
| cli | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/metadata/Workbook-e6ac7df5-deb4-5021-bcfa-4407638d801c |
| cli | azure | Microsoft.Insights/workbooks | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Insights/workbooks/25d3f4c7-8852-52db-bf7f-fd2cbc220be1 |
| cli | azure | Microsoft.Insights/workbooks | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Insights/workbooks/6eae083d-9804-5b60-bcbe-f68d6d814198 |
| cli | azure | Microsoft.Insights/workbooks | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Insights/workbooks/7aaf9368-62fb-55c9-aae7-e3b0c84a8bcd |
| cli | azure | Microsoft.Insights/workbooks | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Insights/workbooks/bb2a18f1-e173-5983-a488-109349fd62ad |
| cli | azure | deployment | abstract-piece-workbook |
| cli | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/metadata/AnalyticsRule-8c0dfe7d-54e5-5356-8616-1709a3724040 |
| cli | azure | Microsoft.SecurityInsights/alertRules | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/alertRules/8c0dfe7d-54e5-5356-8616-1709a3724040 |
| cli | azure | deployment | abstract-piece-rule-ingestion-errors |
| cli | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/metadata/AnalyticsRule-6126efee-c110-5e32-9653-e66192fc6c77 |
| cli | azure | Microsoft.SecurityInsights/alertRules | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/alertRules/6126efee-c110-5e32-9653-e66192fc6c77 |
| cli | azure | deployment | abstract-piece-rule-new-source |
| cli | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/metadata/AnalyticsRule-a8979ebf-506b-5961-8d6a-14d6c6d04cbb |
| cli | azure | Microsoft.SecurityInsights/alertRules | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/alertRules/a8979ebf-506b-5961-8d6a-14d6c6d04cbb |
| cli | azure | deployment | abstract-piece-rule-data-stopped |
| cli | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/metadata/AnalyticsRule-39247486-937c-5d06-bb48-49211a154781 |
| cli | azure | Microsoft.SecurityInsights/alertRules | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/alertRules/39247486-937c-5d06-bb48-49211a154781 |
| cli | azure | deployment | abstract-piece-rule-finding |
| cli | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/metadata/AnalyticsRule-7918c399-841e-5466-ade1-8dc5ac08a6c5 |
| cli | azure | Microsoft.SecurityInsights/alertRules | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/alertRules/7918c399-841e-5466-ade1-8dc5ac08a6c5 |
| cli | azure | deployment | abstract-piece-rule-repeated-auth-failures |
| cli | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/metadata/AnalyticsRule-c0543ccb-b53d-5e56-917f-9210def2c413 |
| cli | azure | Microsoft.SecurityInsights/alertRules | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/alertRules/c0543ccb-b53d-5e56-917f-9210def2c413 |
| cli | azure | deployment | abstract-piece-rule-high-or-critical |
| cli | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/metadata/HuntingQuery-b0622120-583b-52dd-ad91-584ac3d09df4 |
| cli | azure | deployment | abstract-piece-hunt-rare-product |
| cli | azure | Microsoft.Authorization/roleAssignments | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Insights/dataCollectionRules/abstract-dcr/providers/Microsoft.Authorization/roleAssignments/448ef511-e800-568f-aaa9-7ef568092866 |
| cli | azure | Microsoft.Insights/dataCollectionRules | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Insights/dataCollectionRules/abstract-dcr |
| cli | azure | Microsoft.Insights/dataCollectionEndpoints | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.Insights/dataCollectionEndpoints/abstract-dce |
| cli | azure | deployment | abstract-sentinel-intake |
| cli | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/metadata/DataConnector-a05f654e-4beb-537f-bc76-a086be9a1df8 |
| cli | azure | Microsoft.SecurityInsights/dataConnectorDefinitions | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws/providers/Microsoft.SecurityInsights/dataConnectorDefinitions/AbstractSecurityConnector |
| cli | azure | deployment | abstract-piece-data-connector |
| cli | azure | managedIdentity | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.ManagedIdentity/userAssignedIdentities/abstract-sentinel-identity |
| cli | azure | entraApp | e2217bbe-f276-4104-a1af-e2d6dfa52b6f |
| cli | azure | keyVault | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.KeyVault/vaults/abs5clif15f7c |
| cli | azure | keyVaultPurge | abs5clif15f7c |
| cli | azure | workspace | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-cli-ws |
| cli | azure | resourceGroup | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-cli-12050546 |
| az | azure | alertRule | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/alertRules/172286f2-0a9e-4dbd-b137-49093c69366e |
| az | azure | alertRule | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/alertRules/51e44af1-42eb-403c-9ef2-ba3e43b5798e |
| az | abstract | abstractDestination | scZQzGqhyqypNobHcKuwc |
| az | abstract | abstractApiKey | UcJUWYEa6k |
| az | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/metadata/LogicAppsCustomConnector-02d74bbc-67a2-54b0-96af-3c883a31ceb2 |
| az | azure | deployment | abstract-piece-playbook-connector |
| az | azure | Microsoft.Insights/workbooks | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Insights/workbooks/36b40de2-ee2e-5840-b001-100c8e8e61b6 |
| az | azure | deployment | abstract-piece-inventory-workbook |
| az | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/metadata/Parser-a747a581-030c-585b-b7fe-0d56a851727b |
| az | azure | deployment | abstract-piece-parser |
| az | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/metadata/Workbook-59e94ace-6acd-5732-a851-b59b4736b6f0 |
| az | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/metadata/Workbook-8035733e-31c0-5561-b0b0-121fafff0c54 |
| az | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/metadata/Workbook-92def374-f80c-5711-8a69-b6f73b6e486e |
| az | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/metadata/Workbook-e6ac7df5-deb4-5021-bcfa-4407638d801c |
| az | azure | Microsoft.Insights/workbooks | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Insights/workbooks/3dd09b00-3ee3-555e-8659-17bf326b9c3a |
| az | azure | Microsoft.Insights/workbooks | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Insights/workbooks/869a516d-d8a1-5e9b-b42c-abf52d722d9c |
| az | azure | Microsoft.Insights/workbooks | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Insights/workbooks/cc6e20a1-cb22-5dfb-ace3-2d5fc99e1a06 |
| az | azure | Microsoft.Insights/workbooks | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Insights/workbooks/d5f2decf-d9fa-52bf-94a0-c4f8c9678b95 |
| az | azure | deployment | abstract-piece-workbook |
| az | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/metadata/AnalyticsRule-8c0dfe7d-54e5-5356-8616-1709a3724040 |
| az | azure | Microsoft.SecurityInsights/alertRules | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/alertRules/8c0dfe7d-54e5-5356-8616-1709a3724040 |
| az | azure | deployment | abstract-piece-rule-ingestion-errors |
| az | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/metadata/AnalyticsRule-6126efee-c110-5e32-9653-e66192fc6c77 |
| az | azure | Microsoft.SecurityInsights/alertRules | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/alertRules/6126efee-c110-5e32-9653-e66192fc6c77 |
| az | azure | deployment | abstract-piece-rule-new-source |
| az | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/metadata/AnalyticsRule-a8979ebf-506b-5961-8d6a-14d6c6d04cbb |
| az | azure | Microsoft.SecurityInsights/alertRules | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/alertRules/a8979ebf-506b-5961-8d6a-14d6c6d04cbb |
| az | azure | deployment | abstract-piece-rule-data-stopped |
| az | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/metadata/AnalyticsRule-39247486-937c-5d06-bb48-49211a154781 |
| az | azure | Microsoft.SecurityInsights/alertRules | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/alertRules/39247486-937c-5d06-bb48-49211a154781 |
| az | azure | deployment | abstract-piece-rule-finding |
| az | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/metadata/AnalyticsRule-7918c399-841e-5466-ade1-8dc5ac08a6c5 |
| az | azure | Microsoft.SecurityInsights/alertRules | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/alertRules/7918c399-841e-5466-ade1-8dc5ac08a6c5 |
| az | azure | deployment | abstract-piece-rule-repeated-auth-failures |
| az | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/metadata/AnalyticsRule-c0543ccb-b53d-5e56-917f-9210def2c413 |
| az | azure | Microsoft.SecurityInsights/alertRules | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/alertRules/c0543ccb-b53d-5e56-917f-9210def2c413 |
| az | azure | deployment | abstract-piece-rule-high-or-critical |
| az | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/metadata/HuntingQuery-b0622120-583b-52dd-ad91-584ac3d09df4 |
| az | azure | deployment | abstract-piece-hunt-rare-product |
| az | azure | Microsoft.Authorization/roleAssignments | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Insights/dataCollectionRules/abstract-dcr/providers/Microsoft.Authorization/roleAssignments/1cbce3af-21e6-5ba9-bb7e-d74bffb324b7 |
| az | azure | Microsoft.Insights/dataCollectionRules | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Insights/dataCollectionRules/abstract-dcr |
| az | azure | Microsoft.Insights/dataCollectionEndpoints | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.Insights/dataCollectionEndpoints/abstract-dce |
| az | azure | deployment | abstract-sentinel-intake |
| az | azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/metadata/DataConnector-a05f654e-4beb-537f-bc76-a086be9a1df8 |
| az | azure | Microsoft.SecurityInsights/dataConnectorDefinitions | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws/providers/Microsoft.SecurityInsights/dataConnectorDefinitions/AbstractSecurityConnector |
| az | azure | deployment | abstract-piece-data-connector |
| az | azure | managedIdentity | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.ManagedIdentity/userAssignedIdentities/abstract-sentinel-identity |
| az | azure | entraApp | e99bda43-bfc2-4169-9982-d3538afc1f74 |
| az | azure | keyVault | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.KeyVault/vaults/abs5az03906f |
| az | azure | keyVaultPurge | abs5az03906f |
| az | azure | workspace | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-az-ws |
| az | azure | resourceGroup | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-az-12050555 |

## Final round (345-349): the guide's scripted card through the retired menu name, Azure CLI engine, resource group abs-cli5-final-12050728

Created (4):

| where | kind | name | id |
|---|---|---|---|
| azure | resourceGroup | abs-cli5-final-12050728 | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-final-12050728 |
| azure | deployment | azure-destination-sentinel-solution | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-final-12050728/providers/Microsoft.Resources/deployments/azure-destination-sentinel-solution |
| azure | deployment | abstract-piece-playbook-connector | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-final-12050728/providers/Microsoft.Resources/deployments/abstract-piece-playbook-connector |
| azure | deployment | abstract-piece-playbook-enrich | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-final-12050728/providers/Microsoft.Resources/deployments/abstract-piece-playbook-enrich |

Removed (9):

| where | kind | id |
|---|---|---|
| azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-final-12050728/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-final-ws/providers/Microsoft.SecurityInsights/metadata/Playbook-1f0e6a41-2b7c-5c8d-9e10-a1b2c3d4e5f6 |
| azure | Microsoft.Logic/workflows | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-final-12050728/providers/Microsoft.Logic/workflows/Abstract-Enrich-Incident |
| azure | Microsoft.Web/connections | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-final-12050728/providers/Microsoft.Web/connections/abstractsecurity-Abstract-Enrich-Incident |
| azure | Microsoft.Web/connections | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-final-12050728/providers/Microsoft.Web/connections/azuresentinel-Abstract-Enrich-Incident |
| azure | deployment | abstract-piece-playbook-enrich |
| azure | Microsoft.SecurityInsights/metadata | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-final-12050728/providers/Microsoft.OperationalInsights/workspaces/abs-cli5-final-ws/providers/Microsoft.SecurityInsights/metadata/LogicAppsCustomConnector-02d74bbc-67a2-54b0-96af-3c883a31ceb2 |
| azure | Microsoft.Web/customApis | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-final-12050728/providers/Microsoft.Web/customApis/Abstract-Security-API |
| azure | deployment | abstract-piece-playbook-connector |
| azure | resourceGroup | /subscriptions/507fb9e4-adf6-4813-aee4-793198e23390/resourceGroups/abs-cli5-final-12050728 |
