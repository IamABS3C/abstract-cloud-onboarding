# Lab ledger: azure-onboarding-templates branch, 2026-11-27

Lab subscription AliensFault (507fb9e4-adf6-4813-aee4-793198e23390), tenant 35939e4f-8ad1-41ce-a965-5e49941737bb.
One line per create and per delete, in order. Nothing here touches rg-abstract-eh-eastus, abstract-labs,
absfault-*, the subscription setting Ab-Act, or the Entra settings AbEntra and AFiles.

| Time (UTC) | Action | Object | For |
|---|---|---|---|
| 11:05 | create | resource group rg-aco-lab-1127 (eastus) | template 1 deployment target; later templates |
| 11:06 | create | apps ACO Lab 1127 - Microsoft 365 (adf3934e-4c70-44e7-bc83-90fcd0382dfc) and ACO Lab 1127 - Microsoft Graph (d80eb5db-96a6-4724-93f1-e93cb482eeec), their service principals and 21 consents | template 1 proof |
| 11:09 | delete | both ACO Lab 1127 apps, permanently (deletedItems) with their service principals and consents | template 1 proof done |
| 11:20 | create | hub rule abstract-mdc-send (Send only) on abs-prod-mdc | template 2 Send-only test |
| 11:21 | create | Event Hubs namespace aco-lab-1127-eh (Standard, 7 hubs) + checkpoint storage, in rg-aco-lab-1127 | templates 2-4, guide snippets |
| 11:23 | create | MG deployment azure-source-all-logs-management-group-policy: assignment acot-defender (DoNotEnforce) + Contributor role assignment at abs-policy-test | template 2 proof |
| 11:23 | create | remediation acot-defender-remediate (subscription) | template 2 proof |
| 11:32 | create | Entra diagnostic setting abstract-entra-logstream -> abs-prod-entra (template default body) | template 3 proof |
| 11:39 | create (by Policy remediation) | resource group rg-abstract-defender-export and security automation in it | template 2 proof |
