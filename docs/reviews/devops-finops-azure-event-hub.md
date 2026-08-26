# DevOps + FinOps Review — Azure Event Hubs onboarding path

status: in progress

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
