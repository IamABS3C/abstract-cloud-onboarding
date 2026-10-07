# DevOps + FinOps Review — Azure Event Hubs onboarding path

status: complete (2026-08-25)

Path under review: Azure logs -> Azure Event Hubs -> Abstract Security (SaaS) reads from the hub.
Reviewer lenses: DevOps/Platform Engineering, FinOps.
Started: 2026-08-25

---

# PART A — DEVOPS / PLATFORM ENGINEERING

## A1. IaC fit: idempotency, re-runs, drift, `what-if`, partial failure

### What the artefact actually is

[`templates/source/eventhub-source.bicep`](/Users/mherbert/Documents/GitHub/Abstract-MS-Azure%20/solutions/templates/source/eventhub-source.bicep)
(583 lines) is a single resource-group-scope Bicep module that deploys: namespace →
networkRuleSets child → N event hubs (loop) → N consumer groups (loop) → SAS rules
(namespace `abstract-access` Listen, optional per-hub, optional `abstract-diagnostics-send`
Send-only) → checkpoint storage account + blobServices/default + container → optional RBAC
role assignments → optional private endpoints + DNS zone groups → optional namespace
diagnostic setting. It emits no secrets (deliberate and correct — deployment outputs are
readable by anyone with Reader on the RG).

[`scripts/Deploy-AbstractEventHub.ps1`](/Users/mherbert/Documents/GitHub/Abstract-MS-Azure%20/solutions/scripts/Deploy-AbstractEventHub.ps1)
is a guided wrapper (`Deploy | Credentials | Delete`) that builds a
`TemplateParameterObject` and calls `New-AzResourceGroupDeployment`. It does NOT set
`-Mode`, so it runs the ARM default: **Incremental**.

### Idempotency — what a re-run does

Structurally good. Every resource is declared with a deterministic name, role-assignment
names are `guid(scope, principalId, roleDefId)` (the correct idempotency idiom — a re-run
computes the same GUID and is a no-op instead of a duplicate), and the storage name falls
back to `uniqueString(resourceGroup().id, namespaceName)`, which is stable across re-runs
in the same RG. Six concrete re-run caveats:

1. **Deployment names are timestamped** (`abstract-eh-yyyyMMddHHmmss`). That is fine
   operationally but means every run is a new deployment record; you cannot diff "the same
   deployment" over time, and the 800-deployment-per-RG history limit is reachable in a
   busy CI loop. Prefer a stable name per environment if you want history to be readable.
2. **Incremental mode never removes anything.** Drop a source from `hubSources` and the hub
   stays, keeps receiving, and keeps costing. There is no reconciliation of removals — the
   template is additive-only in practice. `Complete` mode would fix that and is *far* too
   dangerous here (it would delete every unmanaged resource in the RG, including the
   checkpoint storage if `createStorageAccount=false`). Verdict: keep Incremental, and
   document that hub removal is a manual/portal action.
3. **`autoHubNaming` is a naming contract, not a parameter.** Changing `hubPrefix`,
   `environment`, or an entry in `hubSources` renames the hub → ARM creates a NEW hub and
   orphans the old one, and every Abstract integration pointed at the old name silently
   keeps consuming an increasingly stale hub. Treat these three parameters as immutable
   after first deploy.
4. **Loop index coupling.** `consumerGroups`, `hubAuth` and the hubs themselves are indexed
   loops over `effectiveHubs`. Inserting a source in the *middle* of `hubSources` is safe
   only because `parent: hubs[i]` is resolved by name, not ordinal state — but it does
   reshuffle the what-if output, which makes reviews noisy. Append, don't insert.
5. **`safeMode` silently discards `allowedIpRanges`.** With `safeMode=true` (the shipped
   default) `effectiveIpRules` is `[]` and `defaultAction` is `Allow`. A team that adds
   CIDRs and re-runs sees a successful deployment and *no* firewall change. That is a
   deliberate lock-out guardrail, but as written it is a silent no-op — it should emit a
   warning output. Add an output such as
   `ipAllowlistIgnored: safeMode && length(cleanedIpRanges) > 0`.
6. **`enableSas=false` flips `disableLocalAuth: true`.** Re-running with SAS off after
   producers were wired to a Send-only SAS rule will break every diagnostic setting that
   uses `eventHubAuthorizationRuleId`. This is a one-way door in practice.

### Drift

There is no drift detection in the shipped path. Nothing runs `what-if` on a schedule, and
the PowerShell wrapper's `-Preview` is an interactive human action. Drift sources ranked by
likelihood:

- **Auto-Inflate mutates `capacity` server-side.** The namespace's `sku.capacity` is a live,
  service-mutated field once `isAutoInflateEnabled` is true. Your template asserts
  `capacity: 1` (or 2 from the script). After a traffic spike inflates the namespace to,
  say, 7 TUs, the next `what-if` shows a **capacity change 7 → 1** and the next apply
  *deflates the namespace back down*, which is both a surprise cost swing and a throttling
  risk. This is the single most important drift trap on this path and it is not documented
  in the template. Mitigation: on a namespace with auto-inflate enabled, either (a) never
  re-apply `sku.capacity` from IaC (split the namespace into a separately-managed module),
  or (b) accept that IaC re-apply is your scale-down mechanism, and say so explicitly.
- **Portal-added consumer groups / hubs** are invisible to Incremental mode — they survive
  but are never reported.
- **Role assignments added by the policy path.** `Deploy-AbstractLogStreams.sh -a Grant`
  creates `Azure Event Hubs Data Owner` assignments on the namespace *outside* this
  template. A future Complete-mode apply, or a namespace re-create, drops them.
- **`networkRuleSets` is a separate child resource**, so a portal firewall edit is drift
  that Incremental WILL correct on next apply — good, but it means an emergency
  "let this IP in right now" portal change is silently reverted by the next pipeline run.

### `what-if` — how useful is it here, honestly

`az deployment group what-if` / `New-AzResourceGroupDeployment -WhatIf` is genuinely useful
for this template's *shape* (it will correctly show new hubs, new consumer groups, new SAS
rules) but has three known weak spots that bite exactly this template:

- **Conditional resources (`if (...)`) with unresolved conditions** report as `Ignore` or
  `NoChange` rather than a definite create/delete, so the private-endpoint, RBAC and
  diagnostics blocks give low-signal output.
- **Role assignments** frequently show as `Create` on every run even when the GUID already
  exists, because what-if cannot always read the existing assignment — noisy false positive.
- **Server-mutated properties** (the auto-inflate `capacity` above; `publicNetworkAccess`
  normalisation) produce persistent phantom diffs.

Net: what-if is a *review aid*, not a gate. Do not build a "what-if must be empty" CI check
against this template — it will never be empty. `Deploy-AbstractLogStreams.sh` already
codes this reality defensively at MG scope (`|| warn "what-if unavailable at this scope"`).

### Partial-failure behaviour

ARM deployments are **not transactional**. There is no rollback of already-created resources
on a mid-deployment failure (unless you explicitly pass `--rollback-on-error` to redeploy a
previous *successful* deployment, which this path does not). Concretely, the highest-risk
partial failures here, in dependency order:

| Failure | State you are left in | Recovery |
| --- | --- | --- |
| Namespace name collision (globally unique DNS) | Nothing created | Rename, re-run |
| Storage account name collision (also global) | Namespace + hubs + consumer groups + SAS rules created, **no checkpoint storage** — Abstract cannot check point, so the integration cannot run | Re-run with `storageAccountName` set; the namespace half is idempotent |
| RBAC `PrincipalNotFound` (fresh SPN, directory replication lag) | Everything except the role assignments | Re-run; `principalType: 'ServicePrincipal'` is already set, which is the documented mitigation and is correct |
| Private endpoint fails (subnet policy, no free IPs) | Namespace public + hubs live, no private path | Re-run after fixing subnet |
| `enableRbac=true` but caller lacks `Microsoft.Authorization/roleAssignments/write` | Everything except RBAC; caller needs User Access Administrator or Owner, not Contributor | Escalate rights; the README's requirements table says only "Contributor on the target resource group", which is **insufficient when `enableRbac=true`** — that is a documentation defect |

The wrapper script's failure handling is coarse: it throws if
`ProvisioningState -ne "Succeeded"`, but the two optional post-steps (Activity Log export,
Entra export) are wrapped in `try/catch` that only `Warn`s. A pipeline calling this script
therefore **exits 0 with the log pipeline half-built** if the Entra diagnostic setting fails
— which is the most likely step to fail, since it needs Entra P1/P2 + Security
Administrator, a different permission plane from the ARM deployment. For CI, that must
become a non-zero exit or an explicit `-ContinueOnExportFailure` opt-in.

### Safe to change in place vs. forces replacement

Verified against Microsoft Learn (Event Hubs scalability + quotas, `ms.date` 2026-02-05):

**The classic — partition count. Verified, and the answer is tier-dependent:**

> "For tiers other than the premium and dedicated tiers, you can't change the partition
> count for an event hub after its creation. For an event hub in a premium or dedicated
> tier, you can increase the partition count after its creation, but you can't decrease
> them."
> — https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-scalability

So on **Standard — the tier this template defaults to and the tier Abstract requires as a
minimum — `partitionCount` is immutable, full stop.** Changing `defaultPartitionCount` and
re-running does not silently recreate the hub; ARM returns an error on the update. You must
create a new hub, repoint producers and the Abstract integration, and drain the old one.
Since Abstract's own guidance is "at least 4", and partitions are **free** (billing is per
TU/PU/CU, not per partition — same source), the correct DevOps posture is to
**over-provision partitions at creation time**: 8 or 16 on any hub that might grow, not 4.
Even on Premium/Dedicated where increase is allowed, the docs warn the partition-key→
partition mapping changes, so ordering-sensitive consumers are disturbed.

| Parameter | In place? | Notes |
| --- | --- | --- |
| `capacity` (TUs) | **Yes, live** | Scale page / API; hourly billing. Step function. |
| `autoInflate` / `maxThroughputUnits` | Yes | Standard only; ignored on Basic/Premium as coded |
| `minimumTlsVersion` | Yes | Raising it can break legacy producers |
| `publicNetworkAccess`, `networkRuleSets` | Yes | Child resource, updated in place |
| `messageRetentionInDays` | Yes | Both directions; shortening it discards older events |
| `partitionCount` | **NO on Basic/Standard.** Increase-only on Premium/Dedicated | The replacement trap |
| Hub `name` | **Replacement** (new hub, old orphaned) — via `hubSources`/`hubPrefix`/`environment` | Silent orphan; see idempotency #3 |
| `consumerGroupName` | Replacement (new CG created, old orphaned + still holds offsets) | Cheap, but Abstract keeps reading the old one until repointed |
| `sku` Basic↔Standard | Upgrade Basic→Standard is supported; **downgrade is not** | Also: Basic has no custom consumer groups, so downgrading breaks Abstract |
| `sku` Standard↔Premium | **Not an in-place change** — Premium is a different namespace; requires migration | Budget a cutover, not a parameter edit |
| `namespaceName` | Replacement (globally unique DNS name) | Full rebuild + repoint |
| `storageAccountName` (auto-generated) | Stable per RG+namespace; **changes if you rename the namespace** | `uniqueString(resourceGroup().id, namespaceName)` — a namespace rename silently moves the checkpoint store, losing all consumer offsets |
| `blobContainerName` | Replacement of container; **loses every checkpoint** → Abstract re-reads from the configured start position | Treat as a data-affecting change |
| `enableSas` → false | Sets `disableLocalAuth` — breaks all SAS producers/consumers | One-way door in practice |
| RBAC `principalId` | Change creates a new assignment; **old one is not removed** (guid differs) | Stale grants accumulate — audit them |

### Parameter-validation defects found (script vs. template disagree)

These are real and will fail at deploy time, not at lint time:

- `Deploy-AbstractEventHub.ps1` declares `[ValidateRange(1,1024)] [int]$PartitionCount`, but
  `eventhub-source.bicep` declares `@maxValue(32)` on `defaultPartitionCount`. 1,024 is the
  **Dedicated**-tier limit; the script offers only `Standard|Premium`, whose limits are 32
  and 100 respectively. Any value 33–1024 passes the script and is rejected by ARM.
- `Deploy-AbstractEventHub.ps1` declares `[ValidateRange(1,90)] [int]$RetentionDays`, but the
  template declares `@maxValue(7)`. 90 days is the **Premium/Dedicated** retention ceiling;
  Standard is 7. Since the script explicitly supports `-Sku Premium`, a legitimate
  `-Sku Premium -RetentionDays 30` is rejected by the template. The template's
  `@maxValue(7)` should be conditional on SKU (or the cap raised to 90 with a documented
  Standard caveat).
- The template header comment says Premium capacity "must be 1/2/4/8/16 PUs". Microsoft
  Learn states **1, 2, 4, 6, 8, 10, 12, or 16**. Minor, but it is customer-facing guidance.
- `capacity` carries `@maxValue(40)` unconditionally; the Premium ceiling is **16 PUs**.
  A `-Sku Premium -Capacity 24` deploy fails at the service, not at validation.
- Namespace-level authorization rules are capped at **12 per namespace**. The template can
  create up to 3 at namespace scope (Root + `abstract-access` + `abstract-diagnostics-send`),
  which is fine — but `perHubSasRules=true` across 10 hubs (the Standard per-namespace hub
  ceiling) is well within limits. No defect, noted so nobody re-derives it.

Sources: https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-scalability ·
https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-quotas

---

## A2. Authoring-tool parity — the same deployment in az CLI, Az PowerShell, Terraform

The reference deployment: one Standard namespace, one hub (`abs-prod-entra`, 4 partitions,
7-day retention), one `abstract` consumer group, a Listen-only namespace SAS rule, a
Send-only rule for producers, a checkpoint storage account + private container, RBAC for the
Abstract SPN, and a subscription Activity Log diagnostic setting pointed at the hub.

### Azure CLI

```bash
RG=rg-abstract; LOC=eastus; NS=abs-prod-eh001; HUB=abs-prod-entra; SA=absckpt$RANDOM
SP_OBJECT_ID=<abstract-spn-object-id>

az group create -n $RG -l $LOC

az eventhubs namespace create -g $RG -n $NS -l $LOC \
  --sku Standard --capacity 1 --enable-auto-inflate true --maximum-throughput-units 20 \
  --minimum-tls-version 1.2

az eventhubs eventhub create -g $RG --namespace-name $NS -n $HUB \
  --partition-count 4 --cleanup-policy Delete --retention-time-in-hours 168

az eventhubs eventhub consumer-group create -g $RG --namespace-name $NS \
  --eventhub-name $HUB -n abstract

az eventhubs namespace authorization-rule create -g $RG --namespace-name $NS \
  -n abstract-access --rights Listen
az eventhubs namespace authorization-rule create -g $RG --namespace-name $NS \
  -n abstract-diagnostics-send --rights Send

az storage account create -g $RG -n $SA -l $LOC --sku Standard_LRS --kind StorageV2 \
  --min-tls-version TLS1_2 --https-only true --allow-blob-public-access false
az storage container create --account-name $SA -n abstract-checkpoints --auth-mode login

az role assignment create --assignee-object-id $SP_OBJECT_ID --assignee-principal-type ServicePrincipal \
  --role "Azure Event Hubs Data Receiver" \
  --scope $(az eventhubs namespace show -g $RG -n $NS --query id -o tsv)
az role assignment create --assignee-object-id $SP_OBJECT_ID --assignee-principal-type ServicePrincipal \
  --role "Storage Blob Data Contributor" \
  --scope $(az storage account show -g $RG -n $SA --query id -o tsv)

# Subscription Activity Log -> hub
RULE=$(az eventhubs namespace authorization-rule show -g $RG --namespace-name $NS \
  -n abstract-diagnostics-send --query id -o tsv)
az monitor diagnostic-settings subscription create -n abstract-activity-logs \
  --event-hub-auth-rule "$RULE" --event-hub "$HUB" \
  --logs '[{"category":"Administrative","enabled":true},{"category":"Security","enabled":true},
           {"category":"ServiceHealth","enabled":true},{"category":"Alert","enabled":true},
           {"category":"Policy","enabled":true},{"category":"ResourceHealth","enabled":true}]'
```

**Weaker than Bicep because:** there is no dependency graph, no what-if, and no
declarative desired state — the script *is* the state. Each command is individually
upsert-ish but the composition is not: a failure at step 6 leaves steps 1–5 applied with no
record of intent. Conditionals (`safeMode`, private endpoints, per-hub SAS) become shell
`if` blocks that nobody reviews. There is no portal "Deploy to Azure" surface and no
`createUiDefinition.json` wizard. It is the right tool for one-off remediation and for the
*policy* driver ([`Deploy-AbstractLogStreams.sh`](/Users/mherbert/Documents/GitHub/Abstract-MS-Azure%20/solutions/scripts/Deploy-AbstractLogStreams.sh)
correctly uses it, because policy assignment + role grant + remediation is genuinely
imperative and multi-plane), and the wrong tool for the estate itself.

### PowerShell (Az)

```powershell
$rg='rg-abstract'; $loc='eastus'; $ns='abs-prod-eh001'; $hub='abs-prod-entra'; $sa='absckpt001'
New-AzResourceGroup -Name $rg -Location $loc
New-AzEventHubNamespace -ResourceGroupName $rg -Name $ns -Location $loc `
  -SkuName Standard -SkuCapacity 1 -EnableAutoInflate -MaximumThroughputUnit 20 -MinimumTlsVersion '1.2'
New-AzEventHub -ResourceGroupName $rg -NamespaceName $ns -Name $hub -PartitionCount 4 -RetentionTimeInHour 168
New-AzEventHubConsumerGroup -ResourceGroupName $rg -NamespaceName $ns -EventHubName $hub -Name abstract
New-AzEventHubAuthorizationRule -ResourceGroupName $rg -NamespaceName $ns -Name abstract-access -Rights @('Listen')
New-AzEventHubAuthorizationRule -ResourceGroupName $rg -NamespaceName $ns -Name abstract-diagnostics-send -Rights @('Send')
New-AzStorageAccount -ResourceGroupName $rg -Name $sa -Location $loc -SkuName Standard_LRS -Kind StorageV2 `
  -MinimumTlsVersion TLS1_2 -EnableHttpsTrafficOnly $true -AllowBlobPublicAccess $false
New-AzRoleAssignment -ObjectId $spObjectId -RoleDefinitionName 'Azure Event Hubs Data Receiver' -Scope $nsId
```

**Weaker than Bicep because:** same "the script is the state" problem as the CLI, plus
cmdlet-parameter drift between Az module versions (a pinned `Az.EventHub` version becomes a
CI dependency). Its one genuine advantage over the CLI here is that it can call
`New-AzResourceGroupDeployment -WhatIf` — which is exactly how the shipped
[`Deploy-AbstractEventHub.ps1`](/Users/mherbert/Documents/GitHub/Abstract-MS-Azure%20/solutions/scripts/Deploy-AbstractEventHub.ps1)
uses it: **PowerShell as the driver, Bicep/ARM as the desired state.** That is the correct
division and the repo already gets it right. The place PowerShell drops to raw REST is the
tell for where first-class support is missing — the Entra tenant export is done with
`Invoke-AzRestMethod -Method PUT -Path "/providers/microsoft.aadiam/diagnosticSettings/…?api-version=2017-04-01-preview"`
(line ~570 of the script), not a cmdlet.

### Terraform (azurerm)

```hcl
resource "azurerm_eventhub_namespace" "abs" {
  name                     = "abs-prod-eh001"
  location                 = azurerm_resource_group.abs.location
  resource_group_name      = azurerm_resource_group.abs.name
  sku                      = "Standard"          # -> Premium FORCES a new resource
  capacity                 = 1                   # server-mutated by auto-inflate: see lifecycle below
  auto_inflate_enabled     = true
  maximum_throughput_units = 20
  minimum_tls_version      = "1.2"
  local_authentication_enabled  = true
  public_network_access_enabled = true

  network_rulesets {
    default_action                 = "Allow"
    trusted_service_access_enabled = true
    # ip_rule { ip_mask = "20.10.0.0/24" action = "Allow" }
  }

  lifecycle { ignore_changes = [capacity] }   # <-- MANDATORY with auto_inflate_enabled
}

resource "azurerm_eventhub" "entra" {
  name              = "abs-prod-entra"
  namespace_id      = azurerm_eventhub_namespace.abs.id   # namespace_id, NOT namespace_name
  partition_count   = 8        # over-provision: immutable on Standard
  message_retention = 7        # max 7 on Standard, 90 on Premium/Dedicated
  lifecycle { prevent_destroy = true }
}

resource "azurerm_eventhub_consumer_group" "abstract" {
  name                = "abstract"
  namespace_name      = azurerm_eventhub_namespace.abs.name
  eventhub_name       = azurerm_eventhub.entra.name
  resource_group_name = azurerm_resource_group.abs.name
}

resource "azurerm_eventhub_namespace_authorization_rule" "listen" {
  name                = "abstract-access"
  namespace_name      = azurerm_eventhub_namespace.abs.name
  resource_group_name = azurerm_resource_group.abs.name
  listen = true ; send = false ; manage = false
}

resource "azurerm_eventhub_namespace_authorization_rule" "diag_send" {
  name                = "abstract-diagnostics-send"
  namespace_name      = azurerm_eventhub_namespace.abs.name
  resource_group_name = azurerm_resource_group.abs.name
  listen = false ; send = true ; manage = false
}

resource "azurerm_storage_account" "ckpt" {
  name                            = "absckpt001"
  resource_group_name             = azurerm_resource_group.abs.name
  location                        = azurerm_resource_group.abs.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false
}

resource "azurerm_storage_container" "ckpt" {
  name                  = "abstract-checkpoints"
  storage_account_id    = azurerm_storage_account.ckpt.id
  container_access_type = "private"
}

resource "azurerm_role_assignment" "eh_receiver" {
  scope                = azurerm_eventhub_namespace.abs.id
  role_definition_name = "Azure Event Hubs Data Receiver"
  principal_id         = var.abstract_sp_object_id
  principal_type       = "ServicePrincipal"      # avoids PrincipalNotFound on fresh SPNs
}

resource "azurerm_role_assignment" "blob_contributor" {
  scope                = azurerm_storage_account.ckpt.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = var.abstract_sp_object_id
  principal_type       = "ServicePrincipal"
}

# Resource / subscription scope diagnostic settings
resource "azurerm_monitor_diagnostic_setting" "kv" {
  name                           = "abstract-export"
  target_resource_id             = azurerm_key_vault.example.id
  eventhub_name                  = azurerm_eventhub.entra.name
  eventhub_authorization_rule_id = azurerm_eventhub_namespace_authorization_rule.diag_send.id
  enabled_log { category = "AuditEvent" }
}
```

**Can Terraform create a TENANT-scope Entra diagnostic setting? Yes.** The resource is
`azurerm_monitor_aad_diagnostic_setting` and it is real, current, and documented:

```hcl
resource "azurerm_monitor_aad_diagnostic_setting" "abstract" {
  name                           = "abstract-entra-logs"
  eventhub_name                  = azurerm_eventhub.entra.name
  eventhub_authorization_rule_id = azurerm_eventhub_namespace_authorization_rule.diag_send.id
  enabled_log { category = "SignInLogs" }
  enabled_log { category = "AuditLogs" }
  enabled_log { category = "NonInteractiveUserSignInLogs" }
  enabled_log { category = "ServicePrincipalSignInLogs" }
}
```

Three caveats that matter operationally, all from the provider docs
(https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/monitor_aad_diagnostic_setting):

1. It is **tenant-scope, not subscription-scope**, and the identity running Terraform needs
   **Contributor at `/providers/Microsoft.aadiam`** — which itself can only be granted by
   someone holding User Access Administrator at root scope. In practice this is a separate
   pipeline with a separate identity from the resource-group pipeline. Do not assume your
   estate service principal can do it.
2. `name`, `eventhub_name`, `eventhub_authorization_rule_id` and `storage_account_id` are
   all **ForceNew** — repointing Entra logs at a different hub *destroys and recreates* the
   setting, which is a short gap in identity telemetry. Schedule it.
3. Import ID is `/providers/Microsoft.AADIAM/diagnosticSettings/<name>` — so an
   already-configured tenant can be adopted into state rather than fought with.

**Where Terraform is weaker than Bicep for this specific path:**

- **State.** Bicep has none; Terraform needs a remote backend with locking, and losing state
  on `azurerm_role_assignment` (whose ARM name is a provider-generated GUID, not the
  deterministic `guid(scope, principal, roleDef)` the Bicep uses) means the next apply tries
  to create a duplicate assignment and errors on conflict. The Bicep's determinism is
  genuinely better here.
- **Multi-scope in one artefact.** Bicep does RG + subscription + management-group + tenant
  scope with `targetScope` and module scoping. Terraform needs provider aliases plus
  distinct resource types (`azurerm_subscription_policy_assignment`,
  `azurerm_management_group_policy_assignment`, `azurerm_monitor_aad_diagnostic_setting`) and
  usually separate root modules with separate identities.
- **No portal delivery surface.** There is no Terraform equivalent of the
  `createUiDefinition.json` wizard + "Deploy to Azure" button this repo ships — which for a
  *customer-run* onboarding kit is the single most valuable delivery mode.
- **Provider lag.** New Event Hubs surfaces (geo-replication, dynamic partition scale-out)
  land in ARM API versions before they land in azurerm.
- Terraform is **stronger** at exactly one thing that matters here: `terraform plan`
  reconciles *removals*. Delete a hub from the config and plan says "destroy". Incremental
  ARM never will. If drift and de-provisioning matter more than the portal button, Terraform
  wins.

**Pulumi and CDKTF change none of this.** CDKTF is a code-generation front end over the
Terraform provider ecosystem — it emits `azurerm` resources and inherits every gap above
verbatim, plus a Node/Python toolchain. Pulumi's `azure` (classic) provider is bridged from
`azurerm` and likewise inherits them. Pulumi's `azure-native` provider is generated from the
ARM API specs rather than from `azurerm`, so its *coverage* tracks ARM the way Bicep's does
— but it does not remove a single Azure-side constraint: `partitionCount` is still immutable
on Standard, auto-inflate still mutates `capacity` under you, the Entra setting still needs
`Microsoft.aadiam` Contributor, and you still carry a state file. **Choosing Pulumi or CDKTF
is a language preference, not a capability decision.**

---

## A3. Delivery surfaces

| Surface | What it actually is | Fit for this path |
| --- | --- | --- |
| **"Deploy to Azure" portal button** | ARM JSON + `createUiDefinition.json` hosted in a **public** repo, rendered by portal.azure.com | **Best fit for customer-run onboarding.** The customer's own Owner/Contributor clicks it; Abstract never needs credentials in the customer tenant. Hard requirement: the repo must be public (the README states this as a known gap). Deploys at the scope the template declares — RG for the source template, subscription for activitylog, MG for policy. |
| **`az`/PowerShell in a pipeline** | Imperative driver calling the declarative template | What the shipped scripts do. Correct for the *policy* + *grant* + *remediate* sequence, which spans ARM and Entra planes. |
| **GitHub Actions + OIDC federated credentials** | Short-lived token exchange; **no stored secret** | The right answer for Abstract-run or partner-run IaC. Detail below. |
| **Azure DevOps** | ARM service connection, now with **Workload Identity Federation** | Same no-secret story as GH Actions; use the WIF connection type, not the legacy service-principal-with-secret. Multi-stage YAML gives you the approval gate that a `what-if`-then-apply flow needs. |
| **Terraform Cloud / HCP Terraform** | Remote state + plan/apply + policy (Sentinel/OPA) | Adds the removal reconciliation Bicep lacks and gives you dynamic provider credentials via OIDC to Azure. Cost: you must own state, and you lose the portal button. |
| **Octopus Deploy / Harness** | **Delivery orchestration** | See the plain statement below. |

**Say this plainly: Octopus Deploy and Harness are not IaC languages.** Neither has a
resource model for Azure. Both *orchestrate* a step that runs someone else's IaC — Octopus
ships "Deploy an Azure Resource Manager template" and "Apply a Terraform template" step
templates; Harness ships ARM/Bicep and Terraform (and Terragrunt) provisioner steps. What
they add is release management: environment promotion, manual approval gates, variable sets
scoped per environment/tenant, audit trail, and rollback-as-redeploy-previous-release. What
they do not add is any Azure capability. If someone proposes "we'll use Harness instead of
Terraform", that is a category error — you will still be writing Bicep or HCL, Harness will
just be the thing that runs it.

### GitHub Actions with OIDC — the actual trust config, no stored secrets

Verified against
https://learn.microsoft.com/en-us/entra/workload-id/workload-identity-federation-create-trust
(`ms.date` 2024-12-13, updated 2026-02-26).

**Step 1 — app registration + federated identity credential (one per trusted ref):**

```bash
APP_ID=$(az ad app create --display-name abstract-eventhub-iac --query appId -o tsv)
az ad sp create --id "$APP_ID"

cat > fic-prod.json <<'JSON'
{
  "name": "gh-abstract-eventhub-prod",
  "issuer": "https://token.actions.githubusercontent.com",
  "subject": "repo:AbstractSecurity/abstract-cloud-onboarding:environment:production",
  "description": "GitHub Actions deploying the Abstract Event Hub estate",
  "audiences": ["api://AzureADTokenExchange"]
}
JSON
az ad app federated-credential create --id "$APP_ID" --parameters fic-prod.json
```

Subject formats (exact — a mismatch fails the exchange **silently, with no error**, per the
Microsoft doc's own warning):

- environment-scoped job → `repo:<org>/<repo>:environment:<name>`  ← **use this**
- branch → `repo:<org>/<repo>:ref:refs/heads/main`
- tag → `repo:<org>/<repo>:ref:refs/tags/v2`
- pull request → `repo:<org>/<repo>:pull-request`

Wildcards are not supported. Max **20 federated identity credentials per application**, so
one app per environment beats one app with a credential per branch. Prefer the
`environment:` form and put the GitHub environment behind required reviewers — that is what
makes "no stored secret" also mean "no unreviewed deploy".

**Step 2 — grant Azure RBAC to the app's service principal** (`Contributor` on the target
RG, plus `User Access Administrator` **only if** the template sets `enableRbac=true`, since
role assignments need `Microsoft.Authorization/roleAssignments/write`).

**Step 3 — the workflow. `id-token: write` is the load-bearing line:**

```yaml
name: deploy-abstract-eventhub
on:
  push: { branches: [main] }
permissions:
  id-token: write      # REQUIRED - without it azure/login cannot request the OIDC token
  contents: read
jobs:
  deploy:
    runs-on: ubuntu-latest
    environment: production          # MUST match the FIC subject exactly
    steps:
      - uses: actions/checkout@v4
      - uses: azure/login@v2
        with:
          client-id:       ${{ vars.AZURE_CLIENT_ID }}       # vars, not secrets - it isn't one
          tenant-id:       ${{ vars.AZURE_TENANT_ID }}
          subscription-id: ${{ vars.AZURE_SUBSCRIPTION_ID }}
      - name: what-if
        run: |
          az deployment group what-if -g rg-abstract \
            --template-file solutions/templates/source/eventhub-source.bicep \
            --parameters @solutions/parameters/prod.json
      - name: deploy
        run: |
          az deployment group create -g rg-abstract --name abstract-eh-prod \
            --template-file solutions/templates/source/eventhub-source.bicep \
            --parameters @solutions/parameters/prod.json
```

Note there is no `AZURE_CREDENTIALS` secret, no client secret, and nothing to rotate — which
also closes the README's own stated gap ("No scheduled secret rotation") *for the IaC
identity*. It does **not** close it for the Abstract data-plane identity: if Abstract is
configured with a SAS connection string or an app client secret, that secret still has an
expiry and nothing rotates it. Federated credentials solve the deploy plane only. The
data-plane fix is `enableRbac=true` with the SPN — and even then the SPN's own client secret
is in play unless Abstract supports certificate or federated auth on its side (**unverified:
we have not confirmed which credential types the Abstract Azure Event Hub integration
accepts beyond connection string and client secret**).

**Azure DevOps equivalent:** create an ARM service connection of type *Workload Identity
federation (automatic)*; ADO registers the federated credential on the app for you with
issuer `https://vstoken.dev.azure.com/<org-id>` and a subject derived from
`sc://<org>/<project>/<connection-name>`. Same zero-secret property; the credential must be
re-verified roughly every 3 months if created manually rather than automatically.

---

## A4. Day-2 ops — upgrades, rollback, and detecting a silent stop

### Upgrades

There is no version concept in this estate; "upgrade" means re-running the Bicep with new
parameters. Sequence the risky ones deliberately:

| Change | Safe path |
| --- | --- |
| Add a log source | Append to `hubSources`, re-run. Additive, zero risk. Then create the producer diagnostic setting and the Abstract integration (one integration per hub). |
| Raise TU ceiling | Change `maxThroughputUnits`, re-run. Live, no restart. |
| Add partitions | **Not possible on Standard.** New hub + repoint + drain. Plan it as a migration, not an upgrade. |
| Standard → Premium | Not a parameter change. New namespace, dual-write window, repoint producers (every diagnostic setting) and Abstract, then decommission. Budget a maintenance window per region. |
| Harden the firewall | `safeMode=false` + `allowedIpRanges`. **Get Abstract's egress ranges first and confirm they are stable** — a SaaS consumer locked out by its own customer's allowlist looks exactly like a product outage. `allowAzureServices=true` must stay on or every Azure-Monitor producer stops writing. |
| Rotate a SAS key | Regenerate via portal/CLI, then update Abstract. Not in the template. **Nothing in this repo rotates it on a schedule** — the README says so itself. |

### Rollback

Honest answer: **partial, and only for configuration.**

- ARM supports `az deployment group create --rollback-on-error <previous-successful-deployment>`,
  which redeploys the last known-good template on failure. That is not in the shipped path
  and is worth adding to any pipeline wrapper. It restores *configuration*; it cannot
  restore deleted events, deleted checkpoints, or a deleted hub's retained data.
- Checking a previous parameter file back in and re-applying rolls back everything except
  the one-way doors listed in A1: hub renames (old hub orphaned, not restored to service),
  partition count, `disableLocalAuth`, container deletion (checkpoints gone → Abstract
  re-reads from its configured start position, producing either a gap or a replay storm —
  both of which are visible to the customer).
- **Recommendation: move the estate to a deployment stack.** `Microsoft.Resources/deploymentStacks`
  is a superset of a plain deployment and fixes the two structural gaps found in A1 at once:
  removals actually reconcile (`--action-on-unmanage deleteResources` instead of
  additive-only Incremental), and `--deny-settings-mode denyWriteAndDelete` puts an ARM
  deny-assignment on every managed resource so nobody portal-deletes the hub or the
  checkpoint container. Exclude the CI identity with `--deny-settings-excluded-principals`
  (max **5**, so use an Entra group). Requires az CLI ≥ 2.61 / Az PowerShell ≥ 12.0.0.
  Two caveats straight from the doc: deny settings apply to **control-plane operations only**
  ("The deny setting only applies to the control plane operations and not the data plane
  operations") and only to **explicitly** declared resources, and `--action-on-unmanage
  deleteAll` on a resource group deletes everything in it — start with `detachAll` and move
  to `deleteResources` once the managed-resource list is verified.
  Source: https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/deployment-stacks

### Detecting that the pipeline silently stopped — the hard part

**Event Hubs has no consumer-lag metric.** Confirmed by enumerating the full platform-metric
list for `Microsoft.EventHub/namespaces`: there is no "oldest unprocessed event age" and no
per-consumer-group offset metric. `ReplicationLagCount`/`ReplicationLagDuration` are about
**geo-replication**, not consumers — do not mistake them for lag. So detection has to be
built out of a producer signal, a consumer signal, and the relationship between them.

Three distinct silent failures, and they need three different alerts:

1. **Producers stopped** (diagnostic setting deleted, subscription moved out of the MG, SAS
   key expired) → `IncomingMessages` goes to zero while everything looks healthy.
2. **Consumer stopped** (Abstract credential expired, firewall change, checkpoint storage
   unreachable) → `IncomingMessages` stays healthy, `OutgoingBytes` goes to zero, and
   **events silently age out of the retention window** — 7 days on Standard, then they are
   gone forever. This is the expensive one.
3. **Throttling** (TU ceiling reached) → producers get `ServerBusy`, Azure Monitor drops the
   export, and you lose data with no error surfaced to the customer's SIEM.

Alert set, with exact metric names and conditions (namespace scope,
`Microsoft.EventHub/namespaces`, split by the `EntityName` dimension so a single rule covers
every hub):

| Metric | Aggregation | Condition | Window / freq | Detects | Severity |
| --- | --- | --- | --- | --- | --- |
| `OutgoingBytes` | Total (Sum) | `< 1` split by `EntityName` | 15 min / 5 min | **Abstract stopped consuming** — the flagship alert | Sev 1 |
| `ActiveConnections` | Maximum | `< 1` | 15 min / 5 min | Consumer disconnected entirely (corroborates the above; distinguishes "connected but idle" from "gone") | Sev 1 |
| `IncomingMessages` | Total (Sum) | `< 1` split by `EntityName` | 60 min / 15 min | Producer/diagnostic-setting stopped. Window must exceed the quietest legitimate period for that source | Sev 2 |
| `ThrottledRequests` | Total (Sum) | `> 0` | 5 min / 5 min | TU ceiling hit → data loss at the producer | Sev 2 |
| `QuotaExceededErrors` | Total (Sum) | `> 0` | 5 min / 5 min | Connection/entity quota breach | Sev 2 |
| `UserErrors` | Total (Sum) | `> 10` | 15 min / 5 min | **Expired or revoked SAS key / bad RBAC** — the classic "it worked for 90 days then stopped" | Sev 2 |
| `ServerErrors` | Total (Sum) | `> 0` sustained 15 min | 15 min / 5 min | Azure-side fault; open a support case | Sev 3 |
| `Size` | Average, per `EntityName` | `>` 70% of `84 GB × TUs` | 1 h / 1 h | Retention store filling — a consumer that has been down long enough to matter | Sev 2 |
| `CaptureBacklog` | Total (Sum) | `> 0` sustained 30 min | 30 min / 15 min | Capture is failing (only if Capture is on — see B7) | Sev 3 |
| `IncomingBytes` | Total (Sum) | `>` 2× the 7-day baseline | 1 h / 1 h | **Cost event**, not a health event — a chatty category was switched on somewhere in the estate | Sev 3 |
| `NamespaceCpuUsage` / `NamespaceMemoryUsage` | Maximum | `> 70%` | 15 min / 5 min | **Premium only.** PU exhaustion | Sev 2 |

Do not alert on `EHABL`, `EHINBYTES`, `EHOUTMSGS`, `FAILREQ`, `SUCCREQ`, `SVRBSY` or any
other all-caps metric — Microsoft marks them **Deprecated** in the reference.

**The trap in the "< 1" alerts.** Sum-aggregated Event Hubs metrics are sparse: when there is
no traffic, Azure Monitor generally emits no datapoint rather than a zero, and a
static-threshold metric alert with nothing to evaluate can sit in "no data" instead of
firing — exactly the failure mode the alert exists to catch. Microsoft's own troubleshooting
guide acknowledges the sparse-metric evaluation problem
(https://learn.microsoft.com/en-us/azure/azure-monitor/alerts/alerts-troubleshoot-metric).
**unverified: we did not empirically confirm the emit-zero-vs-emit-nothing behaviour for
`OutgoingBytes` on an idle Event Hubs namespace — test it before trusting a "< 1" metric
alert as your only detection.** The robust construction, which does not depend on that
behaviour, is a Log Analytics **log search alert** whose KQL always returns exactly one row:

```kusto
// Requires namespace diagnostic settings -> Log Analytics (enableDiagnostics=true in the template)
let window = 15m;
AzureMetrics
| where TimeGenerated > ago(window)
| where ResourceProvider == "MICROSOFT.EVENTHUB" and MetricName == "OutgoingBytes"
| summarize OutBytes = sum(Total)
| extend OutBytes = coalesce(OutBytes, 0.0)     // always one row, even with zero input rows
| where OutBytes < 1
```

Alert when result count > 0. Because `summarize` with no `by` clause always produces a row,
absence of data is indistinguishable from zero — which is precisely what you want here.

Two more day-2 signals worth wiring, both free of extra cost beyond the workspace ingest:

- **`AutoScaleLogs`** resource-log category ("Captures autoinflate operations done on an
  Event Hubs namespace"). This is the only place you will see a TU inflation event as it
  happens. It is the bridge between the DevOps and FinOps lenses — see B7.
- **`OperationalLogs`** ("Capture all management operations that are performed on the Azure
  Event Hubs namespace"). Deleting an auth rule, changing the firewall, or deleting a hub
  shows up here. Note the explicit exclusion: "Data operations aren't captured."
  `RuntimeAuditLogs` (which does cover data-plane send/receive) is **Premium/Dedicated only**.

Source: https://learn.microsoft.com/en-us/azure/event-hubs/monitor-event-hubs-reference

**The end-to-end check nobody builds.** All of the above is Azure-side. None of it proves
Abstract *parsed* what it received. The complete health statement is a join:
`IncomingBytes` on the hub (Azure) ↔ events-per-source in the Abstract tenant (platform API
/ MCP) ↔ parse-error rate. A gap between the first two with no alert on either is how a
customer discovers a two-week hole in their identity telemetry at audit time. Recommend a
scheduled reconciliation, not just an Azure alert rule.

---

## A5. Guardrails — policy-as-code, and what Azure genuinely cannot enforce

### What policy-as-code can actually do here

**1. Require the diagnostic setting → `deployIfNotExists`.** There is no Microsoft built-in
for Activity Log → Event Hub (the repo verified this against the live catalogue: only the
Log Analytics variant `2465583e-…` exists), and per
[`EXTERNAL-LANDSCAPE.md`](/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/docs/EXTERNAL-LANDSCAPE.md)
Azure Landing Zones' 55 `Deploy-Diagnostics-*` definitions are **Log Analytics only and
flagged deprecated**. So the custom DINE initiative in
[`templates/policy/abstract-logstreams-policy.bicep`](/Users/mherbert/Documents/GitHub/Abstract-MS-Azure%20/solutions/templates/policy/abstract-logstreams-policy.bicep)
is not reinventing a wheel — the wheel does not exist. Fork ALZ's definitions for their
per-resource-type **log-category lists** (the expensive part) and swap the destination.

Three enforcement realities that the shipped
[`Deploy-AbstractLogStreams.sh`](/Users/mherbert/Documents/GitHub/Abstract-MS-Azure%20/solutions/scripts/Deploy-AbstractLogStreams.sh)
already encodes correctly and that any replacement must keep:
   - the assignment's managed identity needs `Azure Event Hubs Data Owner` **on the namespace**,
     which usually sits outside the MG assignment scope — a separate `Grant` step, not a
     template output;
   - DINE fires on create/update only, so **existing resources need a remediation task**
     (`--resource-discovery-mode ReEvaluateCompliance`) or the hub stays quiet while
     compliance looks green;
   - `az policy state trigger-scan` has **no management-group scope** — it scans the current
     subscription only. The script's inline comment is right; don't "fix" it.

**2. Deny deleting a diagnostic setting → `denyAction`.** This is now genuinely possible and
is the correct answer:

```json
{
  "if": {
    "allOf": [
      { "field": "type", "equals": "Microsoft.Insights/diagnosticSettings" },
      { "field": "name", "like": "abstract-*" }
    ]
  },
  "then": {
    "effect": "denyAction",
    "details": {
      "actionNames": ["delete"],
      "cascadeBehaviors": { "resourceGroup": "deny" }
    }
  }
}
```

A direct `DELETE` returns **403 Forbidden**. `delete` is the only supported action name.

**3. Enforce TLS.** The alias `Microsoft.EventHub/namespaces/minimumTlsVersion` exists and
Microsoft documents both `audit` and `deny` variants:

```json
{ "if": { "allOf": [
    { "field": "type", "equals": "Microsoft.EventHub/namespaces" },
    { "not": { "field": "Microsoft.EventHub/namespaces/minimumTlsVersion", "equals": "1.2" } } ] },
  "then": { "effect": "deny" } }
```
Source: https://learn.microsoft.com/en-us/azure/event-hubs/transport-layer-security-audit-minimum-version

**4. Other properties worth a `deny` or `audit`:** `publicNetworkAccess`,
`disableLocalAuth`, and the `networkRuleSets` default action. **But note the conflict:**
denying `disableLocalAuth == false` (i.e. forcing Entra-only auth) would break every Azure
Monitor producer on this path, because diagnostic settings target the hub through
`eventHubAuthorizationRuleId` — a **SAS rule**. The template's own structure says as much:
`createDiagnosticsSendRule` is gated on `enableSas`. Do not assign an "Event Hubs namespaces
should have local authentication disabled" policy to a namespace that receives Azure Monitor
exports without testing it first. *(unverified: whether any Azure Monitor diagnostic-setting
destination path to Event Hubs supports managed identity instead of a SAS rule — worth
checking before hardening.)*

**5. Non-policy guardrails that are stronger than policy here:** the deployment-stack
`denyWriteAndDelete` deny-assignment from A4, and a plain `CanNotDelete` resource lock on the
namespace and the checkpoint storage account. A lock is blunt but it is the one thing that
survives a determined Owner clicking Delete in the portal.

### What Azure genuinely cannot enforce

1. **Cascade deletion of the diagnostic setting.** Straight from the `denyAction` doc, using
   this exact resource type as its example: *"Policy doesn't block removal of child and
   extension resources when a delete action targets the parent resources. For example,
   `Microsoft.Insights/diagnosticSettings` is an extension resource of
   `Microsoft.Storage/storageaccounts`. If a `denyAction` policy targets
   `Microsoft.Insights/diagnosticSettings`, a delete call to the diagnostic setting (child)
   fails, but a delete to the storage account (parent) implicitly deletes the diagnostic
   setting (extension)."* **Deleting and recreating a monitored resource silently drops its
   log export**, and no policy stops it. DINE will restore it on the next evaluation — which
   is the gap, not the fix.
   Source: https://learn.microsoft.com/en-us/azure/governance/policy/concepts/effect-deny-action
2. **Subscription deletion.** *"Policy doesn't block removal of resources that happens during
   a subscription deletion."*
3. **Locks and assignments are exempt from `denyAction`** — `Microsoft.Authorization/locks`,
   `policyAssignments`, `denyAssignments`, `deploymentStacks` and `Microsoft.Resources/subscriptions`
   are all exempt to prevent lockout. So you cannot policy-protect your own protection.
4. **You cannot make a diagnostic setting a precondition of resource creation.** `deny`
   evaluates the resource in the request; the diagnostic setting is a separate extension
   resource that does not exist yet. `auditIfNotExists`/`deployIfNotExists` are inherently
   *after the fact* — there is always a window between resource creation and log export.
5. **Entra ID tenant logs have no policy plane at all.** Azure Policy does not scope to
   `microsoft.aadiam`. The tenant diagnostic setting that carries sign-ins and audit — the
   highest-value security telemetry in the whole estate — is a one-time act with **no
   governance backstop, no compliance report, and no drift detection.** Whoever deletes it
   will not be stopped and nothing will report it. Compensate with the `OperationalLogs`/
   Entra audit trail and the `OutgoingBytes < 1` alert on the entra hub.
6. **New subscriptions.** A management-group assignment covers subscriptions added later, but
   a brand-new subscription lands in the **Tenant Root Group** by default. Setting the
   tenant's default management group for new subscriptions is a **tenant setting, not a
   policy** — no policy can enforce it. (README constraint #3; correct as written.)
7. **The region rule.** Azure Monitor rejects a diagnostic setting whose hub is in a
   different region from the monitored resource (`BadRequest: Resources should be in the same
   region`). Policy can audit that a namespace exists per region; it cannot make one appear.
8. **Data plane.** Deployment-stack deny settings and resource locks are **control-plane
   only**. Nothing at the Azure governance layer stops a leaked Listen SAS key being used
   from anywhere the firewall allows, and with `safeMode=true` the firewall allows everywhere.
9. **That anyone is consuming.** There is no governance construct for "a consumer is reading
   this hub". That is monitoring's job, and per A4 it has to be built from `OutgoingBytes`
   because no lag metric exists.

---

# PART B — FINOPS

**Pricing-source disclosure.** `https://azure.microsoft.com/en-us/pricing/details/event-hubs/`,
`https://azure.microsoft.com/en-us/pricing/details/storage/blobs/` and
`https://azure.microsoft.com/en-us/pricing/details/bandwidth/` were all fetched on
**2026-08-25**. All three render their numeric rates client-side; the fetched content
returned `$-` placeholders for every Event Hubs and Blob Storage rate. **Therefore no dollar
figures appear below.** Every cost is a formula with a named unit-price variable — substitute
from the Azure Pricing Calculator or your EA/MCA price sheet for the target region. Two
things the fetches *did* return and that are structurally load-bearing: the bandwidth page
states a **"First 100 GB/Month"** free internet-egress allowance, and the Event Hubs page
carries a **Geo-Replication** line priced per GB by zone (0.09 / 0.12 / 0.23 per GB for
zones 1/2/3) — leave geo-replication off unless someone has explicitly asked for it.

## B6. Cost model

### Named drivers

| Symbol | Meaning | Unit |
| --- | --- | --- |
| `X` | log volume reaching the hub | GB/day |
| `E` | ingress **events** (Event Hubs messages, not log records — see the batching note) | events/month |
| `TU` | throughput units actually billed (Standard/Basic) | TU |
| `PU` | processing units (Premium) | PU |
| `R` | message retention | days |
| `H` | billed hours in the month (730 nominal) | hours |
| `V_tu` | price per TU-hour | $/TU/hour |
| `V_pu` | price per PU-hour | $/PU/hour |
| `V_evt` | price per million ingress events | $/M events |
| `V_cap` | Capture price, **per month per TU** (Standard) | $/TU/month |
| `V_ret` | extended-retention price | $/GB/month |
| `V_gb` | blob capacity | $/GB/month |
| `V_w10k`, `V_r10k`, `V_o10k` | blob **Write** / **Read** / **All other** operations | $/10,000 ops |
| `V_egr` | internet egress above the free 100 GB/month | $/GB |
| `V_plog` | Azure Monitor **Platform Logs** export charge, where it applies | $/GB |
| `V_law` | Log Analytics ingestion, if namespace diagnostics go to a workspace | $/GB |
| `V_pe_h`, `V_pe_gb` | Private Endpoint hourly + data-processed | $/endpoint/hour, $/GB |

### The formula

```
C_month =  TU_or_PU_cost
         + ingress_event_cost
         + capture_cost
         + retention_overage
         + checkpoint_storage_cost
         + egress_cost
         + platform_log_export_cost
         + optional_private_link_cost
         + optional_log_analytics_cost
```

```
TU_or_PU_cost   = Σ over each billed hour h of  TU(h) × V_tu        [STANDARD]
                = PU × H × V_pu                                     [PREMIUM]
ingress_event_cost = (E / 1,000,000) × V_evt                        [Basic/Standard only]
capture_cost       = TU × V_cap          if capture enabled          [Standard only]
                   = 0                                               [Premium/Dedicated: included]
retention_overage  = max(0, (X × R) − 84 × TU) × V_ret               [see the caveat below]
checkpoint_storage = (G_ckpt × V_gb)
                   + (Ops_write/10,000 × V_w10k)
                   + (Ops_other/10,000 × V_o10k)
                   + (Ops_read /10,000 × V_r10k)
egress_cost        = max(0, (X × 30 × O) − 100) × V_egr              [O = protocol overhead factor ≈1.0–1.2]
```

### Line by line

**SKU and what each includes** (verified against
https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-quotas):

| | Basic | Standard | Premium | Dedicated |
| --- | --- | --- | --- | --- |
| Billed unit | TU-hour | TU-hour | PU-hour | CU-hour |
| Ingress events | **Pay per million** | **Pay per million** | Included | Included |
| Capture | N/A | **Priced separately** ($/month/TU) | Included | Included |
| Max retention | 1 day | **7 days** | 90 days | 90 days |
| Event storage included | 84 GB per TU | **84 GB per TU** | 1 TB per PU | 10 TB per CU |
| Consumer groups per hub | **1 ($Default only)** | 20 | 100 | 1,000 |
| Custom consumer group | **No — breaks Abstract** | Yes | Yes | Yes |
| IP firewall / Private Link | No | Yes | Yes | Yes |

**Basic is not a cost option for this path.** It cannot hold the `abstract` consumer group,
so the price difference is irrelevant. The template allows it "for lab scenarios" only, and
that is the correct framing.

**TUs vs Auto-Inflate vs PUs.**
- `TU` is a **STEP function**: one TU = 1 MB/s **or** 1,000 events/s ingress, and 2 MB/s or
  4,096 events/s egress; exceeding it throttles rather than costing more. You buy whole TUs
  by the hour with a **one-hour minimum**, up to 40 per namespace.
- **Auto-Inflate makes `TU(h)` a ratchet, not a curve.** It raises TUs on demand and
  *"doesn't automatically scale down the number of TUs when ingress or egress rates drop
  below the limits"* (https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-auto-inflate).
  The `maximumThroughputUnits` ceiling costs nothing by itself — *"The upper limit for
  inflation doesn't immediately affect pricing, which depends on the number of TUs used per
  hour"* — but once inflated you pay the higher step **every hour until a human intervenes**.
  See B7. The shipped template defaults to `autoInflate=true, maxThroughputUnits=20`, i.e. it
  ships with a ceiling **20×** the starting capacity.
- `PU` is a coarser step (1, 2, 4, 6, 8, 10, 12, 16 — the template's header comment saying
  "1/2/4/8/16" is wrong) with no per-event and no capture charge. Premium becomes cheaper
  than Standard at the point where `PU × V_pu` beats `TU × V_tu + E/1e6 × V_evt + TU × V_cap
  + retention_overage`. Compute that crossover before assuming Standard is cheaper — for a
  1 TB/day estate it is not obvious.

**Ingress events per million — LINEAR, and the unit is subtle.** You are billed per million
**Event Hubs messages**, not per log record. Azure Monitor diagnostic settings emit a
`{"records":[...]}` envelope containing many log records per message, so `E` is materially
lower than "number of log lines". *(unverified: the exact records-per-message batching factor
Azure Monitor uses — measure it as `IncomingBytes / IncomingMessages` on a live hub and use
the observed value; do not model 1 record = 1 event, which will overstate this line
substantially.)*

**Capture — STEP, and per MONTH.** *"The Event Hubs Premium tier includes the Capture
feature. For the Standard tier, Azure charges for Capture monthly based on the number of
throughput units for the namespace"*
(https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-capture-overview). Note the
metering follows TUs, so **auto-inflate multiplies your Capture bill too** — an inflated
namespace pays more for a feature this path does not need. Capture also does not consume
egress quota ("Capture doesn't consume egress quota because Azure bills it separately").

**Retention — a STEP disguised as a linear line.** Standard includes **84 GB of event
storage per TU**. Retained bytes are `X × R`. At `X = 1 TB/day, R = 7`, that is ~7,168 GB
retained against `84 × TU` GB included — a 13-TU namespace includes only ~1,092 GB.
*(unverified: whether the excess bills at the pricing page's "Extended Retention $-/GB/month"
line or is simply not retained — the quotas page states the allowance and the pricing page
states an extended-retention meter, but we did not find a doc that explicitly joins them.
**Verify this on a real invoice before quoting a 7-day-retention design at TB/day scale** —
it is the single largest unquantified line in this model.)*

**Checkpoint storage — capacity is noise, transactions dominate.** A checkpoint blob is a
few hundred bytes; one per partition per consumer group. `G_ckpt` for a whole estate is
measured in **kilobytes**, so `G_ckpt × V_gb` rounds to zero. What you actually pay for is
operations: the Event Processor pattern writes a checkpoint blob and renews a partition
lease continuously. Order of magnitude:

```
Ops_month ≈ P × C × (86,400 / t_interval) × 30 × k
   P = partitions, C = consumer groups reading, t_interval = checkpoint/lease period (s),
   k = ops per cycle (lease renew + checkpoint write ≈ 2)
```

At `P=8, C=1, t=10 s, k=2`: ≈ 4.1 M ops/month **per hub**. Across 3 hubs, ~12 M ops/month.
Because leases are blob writes/leases rather than reads, the **"Write operations (per
10,000)"** and **"All other Operations (per 10,000)"** classes dominate — and those are the
expensive classes relative to reads. Two practical consequences: (a) **do not put the
checkpoint account on a premium/ZRS/GRS SKU** — the template's `Standard_LRS` default is
correct and its comment ("checkpoints are rebuildable consumer state, not log data") is the
right justification; (b) a low checkpoint interval multiplies this line directly, so if
Abstract exposes a checkpoint interval, longer is cheaper (at the cost of more replay after
a crash). Dimensions confirmed at
https://azure.microsoft.com/en-us/pricing/details/storage/blobs/.

**Egress to Abstract — LINEAR, unbounded, and probably the biggest line.** Abstract is SaaS.
Every byte the consumer reads leaves the Azure region. Billed under
https://azure.microsoft.com/en-us/pricing/details/bandwidth/ with the **first 100 GB/month
free** and then banded (next 10 TB, next 40 TB, next 100 TB, next 350 TB) by source
continent. At `X = 1 TB/day` that is ~30 TB/month of billable egress — a line that can exceed
the entire Event Hubs bill. **Action: confirm which cloud and region Abstract's collector
runs in.** *(unverified for this document, and it materially changes the number: if Abstract
consumes from within the same Azure region the transfer is intra-region rather than internet
egress; if it consumes from another cloud or continent, you pay the full banded rate. Ask,
do not assume.)*

**Platform Logs export — the line most people assert is free and is not.** The Azure Monitor
resource-log reference states: *"In addition, there might be costs to export some categories
of resource logs to those locations… For more information on export pricing, see the
**Platform Logs** section on the Azure Monitor pricing page."*
(https://learn.microsoft.com/en-us/azure/azure-monitor/essentials/resource-logs-categories).
So `V_plog` is a real per-GB meter on *some* categories, charged by Azure Monitor **before**
Event Hubs charges anything. Check the specific categories you enable against that page.

**Private Link is not free.** `enablePrivateEndpoint` + `createStoragePrivateEndpoint` = two
endpoints, each billed **per hour** plus **per GB processed** — and the per-GB charge applies
to the traffic that flows through them. A "PrivateOnly" or "Hybrid" security profile is a
cost decision as well as a security one.

**What genuinely is free:** partitions (explicitly — *"It doesn't matter how many partitions
are in an event hub when it comes to pricing"*), consumer groups, authorization rules, the
diagnostic-setting **resource** itself, Azure Policy definitions/assignments/evaluations and
remediation tasks, RBAC role assignments, deployment stacks, resource locks, and platform
**metrics** in Azure Monitor Metrics (you pay only if you route them somewhere). Alert rules
are not free — metric alert rules and log search alert rules are billed per rule (and log
search alerts by frequency), so the A4 alert set is a small but non-zero recurring line.

**Step vs linear, at a glance:**

| Line | Shape |
| --- | --- |
| TUs / PUs / CUs | **STEP** (whole units, hourly, 1-hour minimum) — and a **ratchet** with auto-inflate |
| Capture (Standard) | **STEP** (per month per TU) |
| Retention allowance (84 GB/TU) | **STEP** boundary, then linear overage |
| Ingress events | Linear |
| Blob capacity | Linear (negligible here) |
| Blob transactions | Linear, but driven by a *configuration* (checkpoint interval), not by volume |
| Egress | Linear with a 100 GB free floor, banded downward at scale |
| Platform Logs export | Linear per GB, category-dependent |
| Private Endpoint | Fixed hourly per endpoint + linear per GB |
| Diagnostic settings, policy, partitions, consumer groups | **Zero** |

---

## B7. The surprise line — what teams fail to budget for

Ranked by how often it actually bites, with the mechanism, not just the name.

**1. Auto-Inflate ratchets up and never comes back down.** *This is the surprise line.*
Microsoft states it plainly: *"Auto inflate doesn't automatically scale down the number of TUs
when ingress or egress rates drop below the limits."* One Friday-night burst — a noisy
subscription onboarded, a Defender export switched on, a backfill — inflates the namespace to
its ceiling, and it stays there. The shipped template defaults to `capacity=1` with
`maxThroughputUnits=20`, so the worst case is a **20× step increase that persists silently
and forever**, and it silently multiplies the Capture meter too (Capture is billed per TU).
Nothing in the repo alerts on it. Three fixes, in order of effort: (a) set
`maxThroughputUnits` to a defensible ceiling (2–3× steady state), not the shipped 20;
(b) alert on the `AutoScaleLogs` resource-log category, which *"captures autoinflate
operations done on an Event Hubs namespace"*, so an inflation event is a ticket rather than
an invoice; (c) a monthly scheduled deflate — but see the A1 drift trap: if IaC re-applies
`sku.capacity` it *is* your deflate mechanism, and if it does not (`ignore_changes`/split
module) then nothing deflates and you must do it by hand. Pick one deliberately; the failure
mode is picking neither.

**2. Egress to a SaaS consumer.** Modelled at zero by almost everyone, because "Event Hubs
pricing" pages talk about TUs and events, not bandwidth. At TB/day scale it can be the
largest single line in the design. See B6.

**3. Retained but undelivered messages.** If the consumer stops (an expired SAS key, a
firewall change), events keep arriving and keep being retained for `R` days. You pay for the
storage *and* you lose the data at day `R+1`. Standard's ceiling is **7 days**, and there is
no extension — the fix is Premium (90 days), which is a namespace migration, not a setting.
This is the line where a cost surprise and a security incident are the same event.

**4. Capture enabled "just in case".** Standard bills Capture **per TU per month** whether or
not it writes anything useful, and it writes **empty files** by design: *"Event Hubs writes
empty files when no data is available. This process provides a predictable cadence and marker
that can feed your batch processors."* Empty files are still blob **Write** transactions on
every partition on every interval. For this path Abstract is the consumer of record — Capture
is a second, redundant copy of the same data plus a second storage bill. **Leave it off**
unless a specific retention or replay requirement names it. (Note: the reviewed Bicep does
not expose Capture at all, which is the right default; it can only be turned on out-of-band,
so audit for it rather than guard against it.)

**5. Premium bought when Standard would do — and Standard kept when Premium would be cheaper.**
Both errors are common. Premium is genuinely required for: >7-day retention, partition
increase after creation, customer-managed keys, RuntimeAuditLogs, and resource isolation. It
is *not* required for private endpoints, IP firewall, consumer groups or geo-DR — all of which
Standard has. Conversely, at high volume Standard's per-million-events plus Capture plus
retention overage can exceed the flat PU price. Do the crossover arithmetic; do not pick by
reputation.

**6. Over-provisioned TUs from day one.** `capacity` is a *floor* when auto-inflate is on.
Provisioning 8 TUs "to be safe" on a 2 TU workload costs 4× forever, with no throttling
benefit — auto-inflate would have covered the peak. The shipped PowerShell script defaults
`-Capacity 2` while the Bicep defaults `capacity 1`; that inconsistency is small in absolute
terms but it is a 2× difference on the largest recurring line, and nobody reading the repo
would notice which one they got.

**7. One namespace per region multiplies every fixed cost.** The region rule (Azure Monitor
rejects a cross-region diagnostic setting) means an estate in 6 regions needs 6 namespaces —
each with its own minimum TU floor, its own Capture meter if enabled, and its own checkpoint
storage account. The per-region *minimum* is the hidden multiplier: 6 regions × 1 TU floor is
6 TUs of spend even at near-zero volume in five of them. Consolidate regional resources
before consolidating hubs.

**8. Cross-region and cross-cloud transfer inside your own estate.** If someone "solves" the
region rule by routing regional logs to a central namespace via a Function or Stream
Analytics job, they have added a compute bill plus inter-region bandwidth to avoid a second
1-TU namespace. Almost always the wrong trade.

**9. Platform Logs export charges** (B6) — a per-GB Azure Monitor meter that lands *before*
Event Hubs. Budgeted at zero by default because the diagnostic setting resource is free.

**10. Log Analytics as a side effect.** Setting `enableDiagnostics=true` with a workspace ID
adds Log Analytics ingestion for the namespace's own logs and `AllMetrics`. Small, but it is
a second per-GB meter switched on by what looks like a monitoring toggle.

---

## B8. Sizing — the arithmetic

### Method

```
1. Average ingress          MBps_avg  = X_GB_day × 1024 / 86,400
2. Apply a peak factor      MBps_peak = MBps_avg × P          (P = peak/average; use 3 for
                                                               business-hours identity logs,
                                                               2 for steady infra logs, and
                                                               MEASURE it before committing)
3. TUs from bytes           TU_bytes  = ceil(MBps_peak / 1)          [1 TU = 1 MB/s ingress]
4. TUs from event count     TU_events = ceil(events_per_sec_peak / 1000)
                              where events_per_sec = (X_GB_day × 1024 × 1024 / S_KB) / 86,400 / B
                              S_KB = avg log-record size, B = records batched per Event Hubs message
5. TUs from egress          TU_egress = ceil(MBps_peak × N_consumers / 2)   [1 TU = 2 MB/s egress]
6. TU_required = max(TU_bytes, TU_events, TU_egress)                  — cap 40, else split namespaces
7. Partitions   = max(4, ceil(MBps_peak / 1), TU_required)            — Standard: ~1 MB/s ingress
                                                                        per partition; partitions
                                                                        are FREE and IMMUTABLE,
                                                                        so round UP hard
8. Retention R  = the longest consumer outage you intend to survive, ≤ 7 on Standard
9. Retained     = X_GB_day × R      vs      84 × TU  included
```

Two judgement calls that dominate the result: **`P` and `B`**. Both are measurable in an hour
on a live hub (`IncomingBytes` peak vs mean; `IncomingBytes / IncomingMessages`). Model with
placeholders, then replace them — do not ship a sizing built on assumed values.

### Worked example — 100 GB/day

```
MBps_avg   = 100 × 1024 / 86,400            = 1.19 MB/s
MBps_peak  = 1.19 × 3                       = 3.56 MB/s
TU_bytes   = ceil(3.56 / 1)                 = 4 TU
TU_events  : at S_KB = 2, B = 10  ->  events/s_peak ≈ (100×1024×1024/2)/86,400/10 × 3 ≈ 182/s
             ceil(182 / 1000)               = 1 TU        (bytes bind, not events)
TU_egress  : 1 consumer -> ceil(3.56/2)     = 2 TU
TU_required= max(4, 1, 2)                   = 4 TU
Partitions = max(4, ceil(3.56), 4)          = 4 minimum -> PROVISION 8 (free, immutable)
Retention  = 7 days -> retained = 700 GB    vs 84 × 4 = 336 GB included -> 364 GB over
Egress     = 100 × 30 = 3,000 GB -> billable 2,900 GB after the free 100 GB
Checkpoint : 8 partitions × 1 CG × 8,640 cycles/day × 30 × 2 ≈ 4.1 M ops/month
```

```
C_month(100 GB/day)
  =  4 × 730 × V_tu                                  [2,920 TU-hours, assuming NO inflation]
  +  (E/1e6) × V_evt                                 [E ≈ 47 M messages/month at B=10, S=2KB]
  +  0                                               [capture OFF]
  +  364 × V_ret                                     [retention overage — VERIFY per B6]
  +  ~0 × V_gb  +  (4.1e6/10,000) × V_w10k           [≈ 410 write-op units]
  +  2,900 × V_egr
  +  (GB of chargeable platform-log categories) × V_plog
```

### Worked example — 1 TB/day

```
MBps_avg   = 1,024 × 1024 / 86,400          = 12.14 MB/s
MBps_peak  = 12.14 × 3                      = 36.4 MB/s
TU_bytes   = ceil(36.4)                     = 37 TU      <-- against a 40 TU HARD CEILING
TU_egress  = ceil(36.4 / 2)                 = 19 TU
TU_required= 37 TU
Partitions = max(4, 37, 37)                 = 37  >  32   <-- EXCEEDS the Standard limit
```

**1 TB/day at a peak factor of 3 does not fit Standard.** Two independent walls are hit at
once: 37 TU against the 40 TU namespace ceiling (7% headroom — one bad day and you throttle),
and 37 partitions against the **32-partition-per-hub Standard limit**, which is
**unchangeable after creation**. So at this scale the design decision is forced, and it is
architectural, not financial:

- **Option A — split by hub/source across 2+ Standard namespaces.** Keeps Standard pricing,
  keeps the portal-button onboarding, doubles the operational surface (two firewalls, two
  checkpoint accounts, two sets of alerts) and requires splitting the diagnostic settings
  deliberately. Retained data at 7 days is ~7.2 TB against `84 × 37 = 3,108` GB included, so
  the retention overage line is large either way.
- **Option B — Premium.** 100 partitions per hub (200 per PU at namespace level), 90-day
  retention, **partition increase allowed after creation**, ingress events and Capture
  included, 1 TB event storage per PU. Sizing by the doc's guidance of ~5–10 MB/s ingress per
  PU: `ceil(36.4 / 7.5) ≈ 5 PU` → round to the next allowed step, **6 PU**. Also check the
  partition ceiling: 6 PU × 200 = 1,200 partitions available, ample.
- Cost comparison to actually run:
  `C_std = 37 × 730 × V_tu + (E/1e6) × V_evt + retention_overage`
  vs `C_prm = 6 × 730 × V_pu` (+ egress and checkpoint, identical in both).
  Premium wins whenever `6 × V_pu < 37 × V_tu + per-event + overage`, which at TB/day scale
  it very plausibly does — **and it also removes the partition-immutability trap that Option A
  bakes in permanently.** Run the arithmetic with real rates; do not default to Standard
  because it is the template's default.

```
C_month(1 TB/day, Premium option)
  =  6 × 730 × V_pu                                  [4,380 PU-hours]
  +  0                                               [ingress events INCLUDED on Premium]
  +  0                                               [capture INCLUDED, still leave it off]
  +  0                                               [7-day retention: 7.2 TB vs 6 TB/PU included
                                                      -> ~1.2 TB over at 6 PU; 8 PU clears it]
  +  ~0 × V_gb + (Ops/10,000) × V_w10k               [more partitions -> more checkpoint ops]
  +  (30 × 1,024 − 100) × V_egr                      [≈ 30,620 GB billable egress]
  +  platform-log export + optional private endpoints
```

Note the second-order effect in that last block: Premium's larger partition counts increase
the checkpoint-transaction line, and 90-day retention on Premium would multiply retained
storage by ~13×. **Do not enable long retention on Premium just because you can** — retention
is a replay window for a broken consumer, not an archive. Archive belongs in blob storage or
in Abstract's own cold storage, not in the hub.

---

## B9. Cost reduction without losing security signal

The cheapest byte is the one never emitted. Reductions are ordered by ratio of saving to
signal lost — the first three are close to free wins.

**1. `categoryGroup: "audit"` instead of `"allLogs"` in the estate-wide policy.** The
diagnostic-setting schema takes either explicit `category` entries or a `categoryGroup`; the
reviewed template uses `categoryGroup: 'allLogs'` for the namespace's own diagnostics, and any
forked ALZ `Deploy-Diagnostics-*` definition will do the same for every resource type unless
you change it. `allLogs` pulls performance, request and operational chatter alongside the
security-relevant records. Selecting the `audit` group (or an explicit category list per
resource type, enumerated on the per-provider pages linked from
https://learn.microsoft.com/en-us/azure/azure-monitor/essentials/resource-logs-categories)
is the single largest estate-wide lever and it removes almost nothing a detection engineer
would use. *(Verify audit-group membership per resource type — it is defined per provider,
not globally.)*

**2. Trim the Activity Log categories the shipped script enables by default.**
[`Deploy-AbstractEventHub.ps1`](/Users/mherbert/Documents/GitHub/Abstract-MS-Azure%20/solutions/scripts/Deploy-AbstractEventHub.ps1)
sends `Administrative, Security, ServiceHealth, Alert, Recommendation, Policy, Autoscale,
ResourceHealth`. Of these:

| Category | Keep? | Why |
| --- | --- | --- |
| `Administrative` | **Always** | Every control-plane write. The core of cloud detection. |
| `Security` | **Always** | Defender/security-service events. |
| `Policy` | **Yes** | Policy effects incl. deny — compliance and tamper signal. |
| `ServiceHealth` | Optional, small | Useful for outage correlation; low volume. |
| `ResourceHealth` | **Drop** | Health transitions for every resource. High volume, no attacker signal. |
| `Alert` | **Drop** | Your own alert firings, echoed back into the SIEM. |
| `Autoscale` | **Drop** | Pure operations noise. |
| `Recommendation` | **Drop** | Azure Advisor output. Zero security value. |

Dropping the bottom four costs nothing in detection coverage and removes the majority of
Activity Log volume in a large estate. **This is a defect in the shipped default**, not just
a tuning suggestion.

**3. Do not stream `AllMetrics` to the hub.** Metrics are not detections. The template's
namespace diagnostic block includes `metrics: [{ category: 'AllMetrics' }]`, which is fine and
tiny for one namespace going to Log Analytics — but if that pattern is copied into an
estate-wide DINE policy it becomes a large, permanent bill for data no rule will ever query.
Keep metrics in Azure Monitor Metrics (free to retain, queryable, and the source of the A4
alerts) and out of the log pipeline.

**4. Entra ID — the category-by-category call.** These are the highest-value logs in the
estate and also where the volume monster lives.

| Category | Volume | Security value | Verdict |
| --- | --- | --- | --- |
| `AuditLogs` | Low | **Highest** — directory changes, role grants, app consent | Always |
| `SignInLogs` (interactive) | Moderate | **Highest** | Always |
| `RiskyUsers`, `UserRiskEvents` | Very low | High (ID Protection) | Always |
| `ServicePrincipalSignInLogs` | Moderate | **High** — workload-identity abuse is a top path | Always |
| `ProvisioningLogs` | Low | Moderate | Usually yes |
| **`NonInteractiveUserSignInLogs`** | **Highest by a wide margin** | Moderate | **The decision** |
| `ManagedIdentitySignInLogs` | High | Low — machine-to-machine, overwhelmingly benign | First cut |
| `MicrosoftGraphActivityLogs` | Very high | High (recon/enumeration detection) | Deliberate, budgeted decision |

**`NonInteractiveUserSignInLogs` is the volume monster, and Microsoft's own documentation is
the evidence.** Non-interactive sign-ins are *"done on behalf of a user… Microsoft Entra ID
recognizes when the user's token needs to be refreshed and does so behind the scenes"* — i.e.
one event per token refresh per client per resource. The portal aggregates them precisely
because of the volume: *"To make it easier to digest the data, non-interactive sign-in events
are grouped. Clients often create many non-interactive sign-ins on behalf of the same user in
a short time period… For example, a client might get an access token once per hour on behalf
of a user."* Aggregation is on Application + User + IP + Status + Resource ID.
(https://learn.microsoft.com/en-us/entra/identity/monitoring-health/concept-noninteractive-sign-ins)

Multiply it out: an interactive user signs in a handful of times a day; the same user's
Outlook, Teams, OneDrive, browser tabs and mobile clients each refresh tokens against multiple
resources roughly hourly. **Order 10–100× the interactive volume is the realistic expectation**
for a Microsoft-365-heavy tenant. *(unverified: the multiplier is tenant-specific — measure it
in your own tenant with a one-week `SigninLogs` vs `AADNonInteractiveUserSignInLogs` count
before you decide. Also unverified: whether the Event Hub export emits the **aggregated** rows
or the individual events — the grouping documented above is described as a report-view
behaviour, so assume per-event on the wire until measured.)*

**Do not simply drop it.** It carries real detections — token replay, anomalous refresh
locations, OAuth/FOCI abuse, and (since 11 April 2025) FIDO2 refresh-token issuance. The
correct move is to keep collecting it and reduce it **downstream in Abstract's pipeline**
(aggregate, sample the benign majority, keep failures and anomalies at full fidelity) rather
than to blind yourself at the source — because once it is not emitted it is unrecoverable,
whereas pipeline reduction is reversible. If the budget forces a source-side cut, cut
`ManagedIdentitySignInLogs` first; it is high volume and genuinely low signal.

**5. Route by value, not uniformly.** Not every category needs the same destination. Splitting
high-volume/low-value categories to blob (cheap, queryable on demand) while high-value
categories go to the hub is a legitimate architecture — but note that it doubles the
diagnostic-setting count and the governance surface, and Abstract only sees what reaches the
hub. Decide once, per category, and document the decision where the detection engineer will
find it.

**6. Resource logs — the specific monsters worth naming.** `kube-audit` on AKS
(use **`kube-audit-admin`** instead: same mutating operations, drops the read-only get/list
flood, routinely an order-of-magnitude reduction), `StorageRead` on a busy storage account
(can dwarf the entire rest of the estate), `AppServiceHTTPLogs`, Azure Firewall network rule
logs, and NSG flow logs. Each of these is worth an explicit keep/drop decision with the
detection owner rather than an `allLogs` default.

**7. Non-log savings worth taking while you are here.** Turn `autoInflate`'s ceiling down from
the shipped 20; leave Capture off; keep the checkpoint account on `Standard_LRS`; skip private
endpoints unless a control requires them; and confirm the consumer's region so the egress line
is a known quantity rather than a discovery on the first invoice.

---

## Sources

- https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-scalability
- https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-quotas
- https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-auto-inflate
- https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-capture-overview
- https://learn.microsoft.com/en-us/azure/event-hubs/monitor-event-hubs-reference
- https://learn.microsoft.com/en-us/azure/event-hubs/transport-layer-security-audit-minimum-version
- https://learn.microsoft.com/en-us/azure/azure-monitor/alerts/alerts-troubleshoot-metric
- https://learn.microsoft.com/en-us/azure/azure-monitor/essentials/resource-logs-categories
- https://learn.microsoft.com/en-us/azure/governance/policy/concepts/effect-deny-action
- https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/deployment-stacks
- https://learn.microsoft.com/en-us/entra/workload-id/workload-identity-federation-create-trust
- https://learn.microsoft.com/en-us/entra/identity/monitoring-health/concept-sign-ins
- https://learn.microsoft.com/en-us/entra/identity/monitoring-health/concept-noninteractive-sign-ins
- https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/monitor_aad_diagnostic_setting
- https://github.com/hashicorp/terraform-provider-azurerm (provider docs for `eventhub`, `eventhub_namespace`)
- https://azure.microsoft.com/en-us/pricing/details/event-hubs/ (fetched 2026-08-25 — rates render client-side, placeholders only)
- https://azure.microsoft.com/en-us/pricing/details/storage/blobs/ (fetched 2026-08-25 — placeholders only)
- https://azure.microsoft.com/en-us/pricing/details/bandwidth/ (fetched 2026-08-25 — free 100 GB/month allowance confirmed; rates placeholders)

Repo artefacts reviewed (read-only):
[`eventhub-source.bicep`](/Users/mherbert/Documents/GitHub/Abstract-MS-Azure%20/solutions/templates/source/eventhub-source.bicep) ·
[`Deploy-AbstractEventHub.ps1`](/Users/mherbert/Documents/GitHub/Abstract-MS-Azure%20/solutions/scripts/Deploy-AbstractEventHub.ps1) ·
[`Deploy-AbstractLogStreams.sh`](/Users/mherbert/Documents/GitHub/Abstract-MS-Azure%20/solutions/scripts/Deploy-AbstractLogStreams.sh) ·
[`solutions/README.md`](/Users/mherbert/Documents/GitHub/Abstract-MS-Azure%20/solutions/README.md) ·
[`EXTERNAL-LANDSCAPE.md`](/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/docs/EXTERNAL-LANDSCAPE.md)

---

## DEVOPS_LENS

The Azure Event Hub path is well served by Bicep at resource-group scope but the artefact is
additive-only: ARM Incremental mode never reconciles removals, so a hub dropped from
`hubSources` keeps running and keeps billing, and `hubPrefix`/`environment`/`hubSources`/
`namespaceName` are effectively immutable because changing any of them renames a hub and
silently orphans it along with every Abstract integration pointed at it. **Partition count is
the classic replacement trap and the answer is tier-dependent: on Basic and Standard it cannot
be changed after creation at all, and only Premium and Dedicated allow an increase (never a
decrease)** — so over-provision partitions at creation, because they are free and billing
follows TUs/PUs, not partitions. The subtler drift trap is Auto-Inflate, which mutates
`sku.capacity` server-side, meaning every `what-if` shows a phantom capacity diff and every
re-apply either deflates the namespace or must explicitly ignore the field; combined with
conditional-resource and role-assignment noise, `what-if` is a review aid here and must never
be a "must be empty" CI gate. Terraform reaches parity including the **tenant-scope
`azurerm_monitor_aad_diagnostic_setting`** (real, but requiring Contributor at
`/providers/Microsoft.aadiam` and ForceNew on every destination field), and it adds removal
reconciliation that Bicep lacks while losing the portal "Deploy to Azure" button that makes
customer-run onboarding work; Pulumi and CDKTF wrap the same providers and remove no Azure-side
constraint. Day 2 is dominated by one gap: **Event Hubs has no consumer-lag metric**, so a
silently-stopped Abstract consumer is detectable only as `OutgoingBytes`/`ActiveConnections`
falling to zero while `IncomingMessages` stays healthy — best expressed as a log-search alert
whose KQL always returns a row, since sparse Sum metrics may emit nothing rather than zero;
pair it with `ThrottledRequests > 0`, `UserErrors` (expired SAS), and `AutoScaleLogs`.
Guardrails: `denyAction` genuinely blocks deleting a diagnostic setting, and deployment stacks
with `denyWriteAndDelete` plus `--action-on-unmanage deleteResources` fix both the deletion and
the reconciliation gaps at once — but Azure cannot block the **cascade** delete when the parent
resource goes, cannot make a diagnostic setting a precondition of resource creation, and has
**no policy plane at all for the Entra tenant diagnostic setting**, which is simultaneously the
highest-value telemetry on this path and the only part with no governance backstop.

## FINOPS_LENS

Cost here is `TU-hours × V_tu + ingress-events + Capture + retention overage + checkpoint
transactions + egress + platform-log export`, and the shape matters more than the rates:
throughput units are a **step** function (whole units, hourly, 1-hour minimum, 40 max, 1 TU =
1 MB/s or 1,000 events/s ingress), Capture on Standard is a **step** billed per month per TU,
the 84 GB-per-TU retention allowance is a **step** boundary, and only ingress events, blob
transactions and egress are linear. **The surprise line is Auto-Inflate: it scales throughput
units up and — in Microsoft's own words — "doesn't automatically scale down the number of TUs
when ingress or egress rates drop below the limits", so a single traffic spike ratchets the
namespace to a higher step permanently, and because Capture is metered per TU it silently
inflates that bill too; the reviewed template ships `capacity=1` with `maxThroughputUnits=20`,
a 20× ceiling with no alert and no deflate job anywhere in the repo.** The close seconds are
egress to Abstract (a SaaS consumer outside the region means ~30 TB/month of billable internet
transfer at 1 TB/day, above the 100 GB free floor — confirm the collector's cloud and region
before quoting anything), retained-but-undelivered messages when a consumer stalls, Capture
left on "just in case" while it writes empty files as billable blob writes, and the Azure
Monitor **Platform Logs** per-GB export charge that everyone models at zero because the
diagnostic-setting resource itself is free. Sizing: `TU = max(peak MB/s, peak events/s ÷ 1000,
peak egress ÷ 2)` after a measured peak factor — 100 GB/day lands at ~4 TU with 8 partitions
provisioned, while **1 TB/day at a 3× peak needs ~37 TU and 37 partitions and therefore does
not fit Standard at all** (40 TU ceiling, 32-partition hard limit, immutable), forcing either
multiple namespaces or ~6 PU of Premium where ingress events and Capture are included. The
cheapest safe reductions are `categoryGroup: "audit"` instead of `allLogs` estate-wide,
dropping `ResourceHealth`/`Alert`/`Autoscale`/`Recommendation` from the Activity Log defaults
the shipped script enables, keeping metrics out of the log pipeline, and treating
**`NonInteractiveUserSignInLogs`** — the verified volume monster, since Microsoft aggregates it
in the portal precisely because "clients often create many non-interactive sign-ins on behalf
of the same user in a short time period" — as a downstream pipeline-reduction problem rather
than a source-side blind spot, cutting `ManagedIdentitySignInLogs` first if the budget forces
a real deletion.
