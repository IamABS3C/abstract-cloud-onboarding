# Cloud Architect Review — Azure Logs → Azure Event Hubs → Abstract Security

status: in progress
reviewer: principal cloud architect (read-only on reviewed repos)
date: 2026-08-25
path under review: Azure diagnostic/activity/Entra logs → Azure Event Hubs namespace → Abstract Security SaaS consumer

## Files reviewed

| File | Scope | Role in the path |
|---|---|---|
| `/Users/mherbert/Documents/GitHub/Abstract-MS-Azure /solutions/templates/source/eventhub-source.bicep` | resourceGroup | The hub estate: namespace, hubs, consumer group, checkpoint storage, SAS/RBAC, networking |
| `/Users/mherbert/Documents/GitHub/Abstract-MS-Azure /solutions/templates/subscription/activitylog.bicep` | subscription | Activity Log → hub, one deployment per subscription |
| `/Users/mherbert/Documents/GitHub/Abstract-MS-Azure /solutions/templates/tenant/entra-diagnostics.bicep` | tenant | Entra ID (`microsoft.aadiam`) → hub, once per tenant |
| `/Users/mherbert/Documents/GitHub/Abstract-MS-Azure /solutions/templates/policy/abstract-logstreams-policy.bicep` | managementGroup | Custom DINE (Activity Log) + built-in initiatives (resource logs, SQL audit, Defender) |
| `/Users/mherbert/Documents/GitHub/Abstract-MS-Azure /solutions/docs/azure-log-streams.md` | — | Coverage matrix, region rule, deployment order |

Context read but not reviewed: `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/docs/EXTERNAL-LANDSCAPE.md`. Its central finding — ALZ `Deploy-Diagnostics-*` policies are Log-Analytics-only and deprecated, and no public Event-Hub-at-scale module exists — is **not contradicted anywhere below**; everything here assumes the custom DINE policy is the only path and is correct to exist.

---

## 1. ARCHITECTURE SHAPE

### What the template actually builds

`eventhub-source.bicep` is a resource-group-scope stack that provisions, in one pass:

1. A `Microsoft.EventHub/namespaces@2024-01-01` — SKU `Standard` by default, `capacity` 1, Auto-Inflate on with a ceiling of 20 TU, `minimumTlsVersion` 1.2, `disableLocalAuth: !enableSas`.
2. N event hubs, auto-named `<hubPrefix>-<environment>-<source>` from `hubSources` (default `activity`, `entra`, `defender`), each 4 partitions / 7-day retention.
3. One consumer group named `abstract` per hub (skipped on Basic).
4. A checkpoint Storage Account (`Standard_LRS`, StorageV2, HTTPS-only, TLS1_2, no public blob access) plus a private container `abstract-checkpoints`.
5. Two **separate** SAS rules at namespace scope — `abstract-access` with `Listen` for the Abstract consumer, `abstract-diagnostics-send` with `Send` for Azure Monitor producers — and optionally per-hub rules.
6. Optional RBAC instead of SAS: *Azure Event Hubs Data Receiver* on the namespace + *Storage Blob Data Contributor* on the checkpoint account.
7. Optional private endpoints (namespace + blob), an IP allowlist, a trusted-services bypass, and a "Safe Mode" flag that neutralises all of it.
8. Optional namespace diagnostic settings (off by default).

The three companion templates are each at the only scope Azure permits for their source: subscription for Activity Log, tenant for Entra (`microsoft.aadiam/diagnosticSettings@2017-04-01`), management group for the policy pack.

### Is this the right shape for a security-log hub?

**Structurally, yes — and three decisions in it are better than what most customers build by hand:**

- **Split producer and consumer credentials.** `Send`-only for Azure Monitor, `Listen`-only for Abstract, and neither is `RootManageSharedAccessKey`. A single leaked producer key cannot be used to read the estate's audit trail back out. This is the correct security posture and most hand-built hubs get it wrong.
- **A dedicated `abstract` consumer group rather than `$Default`.** This is not cosmetic. Event Hubs' recommended consumer (`EventProcessorClient`) is an *epoch* consumer: "Only one epoch consumer can own a given partition in a consumer group at a time... If a new epoch consumer connects with a higher owner level, the service disconnects the current owner with a `ConsumerDisconnected` error." ([scalability](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-scalability)) If Abstract shared `$Default` with an incumbent Sentinel/Splunk/Cribl reader, the two would evict each other from partitions in a loop and **both** would lose data intermittently. Standard allows 20 consumer groups per hub; Basic allows exactly 1 ([quotas](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-quotas)) — which alone disqualifies Basic for any tenant that already has a SIEM.
- **Hubs are pre-created, never auto-created by Azure Monitor.** That is what lets the repo ship a `Send`-only producer rule (see §5) instead of `Manage`.

**But the SKU envelope is wrong in a way that silently caps the deployment.** See the next subsection.

### Namespace SKU ceilings (verified)

All from [Event Hubs quotas and limits](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-quotas):

| Limit | Basic | Standard | Premium |
|---|---|---|---|
| Consumer groups per event hub | 1 | 20 | 100 |
| **Event hubs per namespace** | **10** | **10** | 100 per PU |
| Partitions per event hub | 32 | 32 | 100 (200 per PU namespace-wide) |
| **Max retention** | **1 day** | **7 days** | **90 days** |
| Event storage for retention | 84 GB per TU | **84 GB per TU** | 1 TB per PU |
| Max scaling units | 40 TU | 40 TU | **16 PU** |
| Max publication size | 256 KB | 1 MB | 1 MB |
| Brokered connections / namespace | 100 | 5,000 | 10,000 per PU |
| IP firewall / Private Link / Geo-DR | No | Yes | Yes |
| Capture | N/A | priced separately | included |
| Geo-**replication** (data) | No | **No** | Yes |
| Authorization rules per namespace | **12 (all tiers)** | 12 | 12 |

**Defects this exposes in the template:**

1. **`capacity` is `@minValue(1) @maxValue(40)` while `sku` accepts `Premium`.** Premium's maximum is **16 PU**, and the legal set is **1, 2, 4, 6, 8, 10, 12, or 16** ([scalability](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-scalability)). The template lets you author `capacity: 24` on Premium, and its own header comment states the legal PU set as "1/2/4/8/16" — which is also wrong (it omits 6, 10, 12). Bicep's validator will pass; ARM will fail at deploy, or worse, accept a value you did not intend.
2. **`defaultRetentionDays` is `@maxValue(7)`.** Premium supports **90 days**. Retention *is* the recovery window for a security-log hub, and 90 days is the main reason a security team would pay for Premium. The template makes that unreachable without editing the file.
3. **`defaultPartitionCount` is `@maxValue(32)`.** Premium supports 100 per hub.
4. **No guard on hub count.** `hubSources` is a free-form array, but Basic and Standard allow only **10 event hubs per namespace**. A customer who lists activity, entra, defender, resource, m365, keyvault, network, aks, sql, storage, firewall gets a deployment failure at hub #11 with no warning from the template.
5. **12 authorization rules per namespace, all tiers.** The template already consumes three (`RootManageSharedAccessKey`, `abstract-access`, `abstract-diagnostics-send`). `unverified:` whether hub-scoped rules created by `perHubSasRules` count against the namespace ceiling or a separate per-entity one — Learn states the quota only as "per namespace". Treat 12 as the budget until proven otherwise; a per-source-per-tenant rule scheme will hit it.

Net: **the template is a Standard-tier template with a Premium option that does not work.** If Premium is on the table, `capacity`, `defaultPartitionCount` and `defaultRetentionDays` all need SKU-conditional bounds.

### Partition count — effectively immutable, and the template's default is thin

> "For tiers other than the premium and dedicated tiers, **you can't change the partition count for an event hub after its creation**. For an event hub in a premium or dedicated tier, you can increase the partition count after its creation, but you can't decrease them." — [scalability](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-scalability)

On Standard this is a one-way, one-time decision made at `az deployment` time by whoever filled in the parameter file. The only remedy afterwards is to create a *new* hub and re-point every diagnostic setting, every policy assignment parameter and the Abstract integration at it — an estate-wide change, not a resize.

Partitions do two things at once, and both matter here:
- **Per-partition throughput ceiling.** Learn's planning figures: Standard ≈ **1 MB/s ingress and 2 MB/s egress per partition**; Premium/Dedicated ≈ 1–2 MB/s ingress, 2–5 MB/s egress. The template's default of **4 partitions caps a hub at roughly 4 MB/s ingress (~345 GB/day) no matter how many TUs you buy.**
- **Consumer parallelism ceiling.** "In practice, **the number of partitions equals the maximum number of parallel consumers per consumer group**." Four partitions means Abstract can never run more than four parallel readers on that hub. If Abstract's consumer is single-threaded per partition and each partition drains at, say, 0.5 MB/s in practice, four partitions is your real ceiling — not the TU count.

For a security-log hub the asymmetry is important: **partitions are free** ("an event hub of the standard tier with 32 partitions or with one partition incur the exact same cost when the namespace is set to one TU capacity"), whereas being wrong is expensive and permanent. There is no cost argument for defaulting to 4. The only argument against many partitions is per-partition ordering, which security telemetry does not require. **Recommendation: default to 16–32 partitions on any hub that will carry Activity Log or resource logs for a real estate, and treat 4 as a lab default.**

### Throughput units vs Auto-Inflate vs Premium Processing Units

- **1 TU = ingress up to 1 MB/s *or* 1,000 events/s (whichever comes first); egress up to 2 MB/s *or* 4,096 events/s.** Purchased per namespace, **shared by every hub in it**: "All partitions and consumers within each event hub share the total ingress and egress capacity of these throughput units." ([scalability](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-scalability))
- **The events/s limit usually binds before the MB/s limit for security telemetry.** Azure Monitor diagnostic records are small — a sign-in or Activity Log record is commonly well under 1 KB. At 1,000 events/s/TU, a 1 TU namespace saturates on *event count* at roughly 1 MB/s only if records average 1 KB; below that it throttles while the byte-rate graph still looks idle. This is the single most common sizing miss on this path, and the template's header table (which is expressed purely in MB/s) reproduces it.
- **Egress must cover every reader.** If Abstract reads on `abstract` *and* an incumbent SIEM reads on `$Default`, both consume the same 2 MB/s per TU. Sizing done for ingress only will throttle the consumer side first.
- **Auto-Inflate is Standard-only and one-directional.** > "Auto inflate doesn't **automatically scale down** the number of TUs when ingress or egress rates drop below the limits." ([auto-inflate](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-auto-inflate)) The template ships `autoInflate: true, maxThroughputUnits: 20`. One backfill, one noisy deployment day, one Graph-activity spike ratchets the namespace to 20 TU **and it stays there and bills there until a human notices**. Nothing in the template alerts on it. This is a real, undisclosed cost trap — call it out in the customer conversation, and pair it with a metric alert or a scheduled check of the namespace's `sku.capacity`.
- **Premium PUs are not TUs.** 1, 2, 4, 6, 8, 10, 12, 16; no Auto-Inflate at all (scaling is a deliberate management-plane action); and Learn publishes no hard per-PU quota, only an example: "one PU and one event hub (100 partitions) can approximately offer core capacity of ~5-10 MB/s ingress and 10-20 MB/s egress." Premium buys you three things a security-log hub actually wants: **90-day retention, 1 TB storage per PU, and dynamic partition scale-out** (the escape hatch from the immutable-partition problem).

### Message retention as the recovery window — and the ceiling nobody plans for

Retention is the only thing standing between a broken Abstract consumer and permanent log loss. The template defaults to **7 days, which is the Standard maximum** — correct, and worth crediting.

But **retention is bounded by bytes as well as days**: Standard provides **84 GB of event storage per TU**. At 1 TU (the template default) the hub set holds ~84 GB total, regardless of the 7-day setting. A namespace ingesting a modest 1 MB/s (~86 GB/day) at 1 TU does not have a 7-day recovery window — it has under a day. The two numbers must be planned together:

> retained window (days) ≈ (84 GB × TU) ÷ (daily ingest GB)

To actually hold 7 days at 1 MB/s you need ~605 GB, i.e. **~8 TU of storage entitlement** — which you may or may not otherwise need for throughput. `unverified:` Learn states the 84 GB/TU quota but does not state the eviction semantics when the storage cap is reached before the time cap; plan as though the byte cap wins.

### The checkpoint storage account, and what breaks without it

The container holds two things written by the consumer: **ownership (lease) blobs**, which distribute partitions across consumer instances, and **checkpoint blobs**, which record the last processed offset per partition.

What breaks if it is unavailable, wiped, or misconfigured:
- **Ownership loss** → instances cannot agree on partition assignment. Either no instance claims a partition (silent stall) or several fight over it via epoch takeover (`ConsumerDisconnected` churn, duplicated and dropped reads).
- **Checkpoint loss** → on the next restart the processor has no offset and **falls back to whatever default starting position it was configured with**. This is the sharp edge. If the default is "earliest", the consumer re-reads the whole retained buffer — duplicates, a burst of egress, and possible re-alerting downstream. If the default is "latest", **every event currently sitting in the hub is skipped and never read again**, and because the hub itself is perfectly healthy nothing anywhere raises an alarm. `unverified:` which of the two Abstract's Event Hub consumer uses — this is not determinable from Azure documentation and **must be asked of Abstract engineering before a customer relies on the checkpoint store being "rebuildable."**

The template's inline comment — *"LRS is sufficient - checkpoints are rebuildable consumer state, not log data"* — is therefore only conditionally true, and it drives a defaulted `Standard_LRS`. Two consequences worth raising:
- **LRS is single-datacenter.** The Event Hubs namespace is zone-resilient in AZ regions ([quotas](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-quotas) lists Availability zone = Yes on every tier), but an LRS checkpoint account is not. A zonal storage failure can stall the consumer while the hub is entirely healthy — the checkpoint store becomes the *least* available component in a path built for resilience. **`Standard_ZRS` in any AZ region, for a few percent more.**
- **The container is also a deletion target.** There is no lock on it (see §5). Deleting `abstract-checkpoints` is a two-click operation with the same blast radius as the failure mode above.

One thing the template gets right and should be preserved: the checkpoint account is **separate from** the diagnostics-archive account (`storageAccountId`) and from any Capture destination. Conflating them is a common and messy mistake.

