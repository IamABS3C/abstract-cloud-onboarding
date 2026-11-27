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
| 11:51 | create | VNet aco-lab-1127-vnet (10.127.0.0/16) and VM aco-lab-1127-vm (B1s, public IP, NSG with no inbound rules) in rg-aco-lab-1127 | template 5 traffic |
| 11:53 | create | template 5: storage absflowwr75jyvrbegde, queue, Event Grid topic + subscription in rg-aco-lab-1127; flow log abstract-aco-lab-1127-vnet in NetworkWatcherRG | template 5 proof |
| 12:11 | create | Event Grid topic aco-lab-1127-devops-audit + subscription abstract-devops-to-hub -> abs-prod-devops, in rg-aco-lab-1127 | guide tab 10 snippet |
| 12:12 | create | action group aco-lab-1127-ag (no receivers) + 5 abstract-eh alert rules in rg-aco-lab-1127 | guide tab 00 snippet |
| 12:17 | create | subscription diagnostic setting abstract-activity-logs -> abs-prod-activity | guide tab 06 snippet |
| 12:18 | create | diagnostic setting abstract-storage on absflowwr75jyvrbegde/blobServices/default -> abs-prod-resource | guide tab 07 snippet |
| 12:25 | delete | subscription setting abstract-activity-logs; Entra setting abstract-entra-logstream; storage setting abstract-storage | clean-up |
| 12:27 | delete | remediation, acot-defender assignment and its Contributor role assignment at abs-policy-test, rg-abstract-defender-export with the export, MG deployment records | clean-up |
| 12:29 | delete | flow log abstract-aco-lab-1127-vnet (NetworkWatcherRG); subscription deployment records | clean-up |
| 12:34 | delete | resource group rg-aco-lab-1127 and everything in it (namespace, two storage accounts, VM, VNet, Event Grid topics, alerts, action group) | clean-up |
