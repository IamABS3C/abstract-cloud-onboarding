# Cloud Architect Review — Azure Logs → Azure Event Hubs → Abstract Security

status: COMPLETE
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


---

## 2. SCALE + FAILURE MODES

**The headline: this template ships zero alert rules.** There is no `Microsoft.Insights/metricAlerts` resource anywhere in `eventhub-source.bicep`, and `enableDiagnostics` defaults to `false`. Every failure mode below is *observable* in Azure Monitor and *unobserved* as deployed. For a pipeline whose entire job is to not lose security telemetry, that is the largest single omission in the pack — larger than any individual networking or SKU gap.

Metric names below are quoted from the machine-generated [supported metrics for Microsoft.EventHub/Namespaces](https://learn.microsoft.com/en-us/azure/azure-monitor/reference/supported-metrics/microsoft-eventhub-namespaces-metrics).

### 2.1 Throughput-unit saturation — fails LOUDLY on ingress, SILENTLY on egress

What Azure does:
> "If you exceed the capacity of the throughput units you purchased, **ingress is throttled** and Event Hubs throws a `EventHubsException` with a Reason value of `ServiceBusy`. **Egress doesn't produce throttling exceptions**, but it still can't go beyond the capacity of the throughput units you purchased." — [scalability](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-scalability)

That asymmetry is the whole story. Ingress throttling is a visible error with a metric behind it. **Egress saturation produces no error at all** — the consumer simply reads slower than the producers write, and the only symptom is a backlog that no metric directly measures (§2.3).

Where it breaks: at 1 TU (the template default) ingress caps at **1 MB/s *or* 1,000 events/s, whichever comes first**. Azure Monitor diagnostic records are typically well under 1 KB, so **the events/s limit almost always binds first for security telemetry** — the namespace starts throttling while the MB/s chart still looks half-idle. A single mid-size subscription's Activity Log plus Entra `SignInLogs` and `MicrosoftGraphActivityLogs` can exceed 1,000 events/s during business hours. Practically: **1 TU is a lab setting; the template should not default to it for a production security hub.**

| Alarm | Metric | Condition |
|---|---|---|
| **Ingress throttling (primary)** | `ThrottledRequests` | Aggregation **Total**, `> 0`, window **5 min**, frequency 1 min, **split by `EntityName`**. Severity 2. |
| Quota breach corroboration | `QuotaExceededErrors` | Total `> 0` over 5 min, split by `EntityName`. |
| Service-side rejection | `ServerErrors` | Total `> 0` over 5 min (ServerBusy surfaces here). |
| **Approaching the ceiling (leading indicator)** | `IncomingMessages` | Total `>` 0.8 × TU × 1,000 × 300 over a 5-min window (e.g. 240,000 at 1 TU). Fires *before* throttling starts. **These thresholds are TU-derived and go stale the instant Auto-Inflate ratchets — re-baseline them after any TU change, automatically if possible.** |
| Byte-rate ceiling | `IncomingBytes` | Total `>` 0.8 × TU × 1 MB × 300 over 5 min. |
| **TU cost ratchet** | *(no metric)* | Auto-Inflate never scales down. Alarm from the **`AutoScaleLogs`** category on the namespace diagnostic setting — records `"Scaled-up EventHub TUs (… PreviousValue: 1, UpdatedThroughputUnitValue: 2, AutoScaleReason: 'IncomingMessagesPerSecond reached 2170')"` ([monitoring reference](https://learn.microsoft.com/en-us/azure/event-hubs/monitor-event-hubs-reference)) — or an Activity Log alert on `Microsoft.EventHub/namespaces/write`. |

**Gotcha worth flagging to whoever builds the alerts:** `ThrottledRequests`, `QuotaExceededErrors`, `ServerErrors`, `UserErrors`, `ActiveConnections` and `Size` all carry **DS Export = No** — they cannot be routed to a Log Analytics workspace by a diagnostic setting. They exist only in Azure Monitor Metrics. So these must be **metric alerts**, not KQL log alerts, and they are not available for retrospective KQL hunting beyond the platform-metrics retention window. `IncomingBytes` / `IncomingMessages` / `OutgoingBytes` / `OutgoingMessages` *are* exportable, which is what makes §2.3's ratio alert possible.

`unverified:` what Azure Monitor's own delivery pipeline does when the destination hub throttles it. Microsoft documents buffered, non-real-time delivery with retry for diagnostic-setting pipelines generally, but I found no Learn statement specifically bounding retry duration or guaranteeing no loss for the **Event Hubs** destination under sustained throttling. Do not tell a customer "Azure will retry until it fits." Assume sustained throttling eventually drops records and size the namespace so it never happens.

### 2.2 Partitions vs consumer parallelism — fails silently, always

Partitions cap two different things simultaneously (§1). The failure is that **neither cap produces an error**:
- Hitting the ~1 MB/s-per-partition Standard ingress ceiling shows up as `ThrottledRequests` (loud).
- Hitting the *consumer-parallelism* ceiling — "the number of partitions equals the maximum number of parallel consumers per consumer group" — shows up as nothing at all. Abstract simply cannot add readers, and the backlog grows.

With the template's default of **4 partitions**, adding TUs does not help: TUs raise the namespace ceiling, partitions raise the per-hub ceiling and the reader count. A customer who reacts to throttling by buying TUs and sees no improvement has hit the partition wall, and on **Standard the partition count cannot be changed** — the remedy is a new hub and an estate-wide re-point.

| Alarm | Metric | Condition |
|---|---|---|
| Egress plateau (parallelism ceiling) | `OutgoingBytes` | Export `AllMetrics` to a workspace, then a **log alert**: `OutgoingBytes` Total < 0.9 × `IncomingBytes` Total, sustained over **60 min**, per `EntityName`. |
| Consumer count sanity | `ActiveConnections` | Maximum, tracked as a dashboard series (namespace-scoped, **no `EntityName` dimension** — producers keep it non-zero, so it is not a consumer-only signal). |

There is no metric that reports "partitions are the constraint." That determination is made by an operator comparing egress against the partition count × per-partition egress rate. **This is a design-time decision, not a runtime alarm — which is exactly why it must be right at deploy time.**

### 2.3 A slow or stopped consumer — the failure mode Azure gives you NO metric for

**Verified by exhaustive read of the supported-metrics list: Event Hubs publishes no consumer-lag, offset-lag, or backlog metric.** The only two metrics with "lag" in the name — `ReplicationLagCount` and `ReplicationLagDuration` — measure **geo-replication** lag between regions (Premium/Dedicated), not how far behind a consumer group is. Nothing in Azure Monitor knows or reports where Abstract's checkpoint sits.

`Size` ("Size of an EventHub in Bytes", Average, dimensioned by `EntityName`) is the metric people reach for, and it is the wrong one: it reports **retained** bytes, which at steady state plateau at ingest-rate × retention *regardless of whether anything is consuming*. It does not fall when a consumer catches up and does not rise specifically because a consumer stalled. Do not build the backlog alarm on it.

So the only reliable stopped-consumer signal is **egress collapsing while ingress continues**:

| Alarm | Metric | Condition |
|---|---|---|
| **Consumer fully stopped (primary, deploy this first)** | `OutgoingBytes` | Aggregation **Total**, operator **LessThan**, threshold **1**, window **15 min**, frequency 5 min, **split by `EntityName`**. Severity 1. |
| Corroborate producers are still alive | `IncomingMessages` | Total `> 0` over the same 15-min window (prevents paging on a genuinely idle hub, e.g. a weekend `defender` hub). |
| Consumer slow but alive | `OutgoingMessages` | Log alert: Total < 0.9 × `IncomingMessages` Total sustained **60 min**, per `EntityName`. |
| Epoch-takeover churn (two consumers fighting over `$Default`) | `ConnectionsClosed` | Total elevated vs baseline over 15 min; pair with `ActiveConnections` Maximum oscillating. |
| Consumer auth broken (expired SAS, revoked RBAC) | `UserErrors` | Total `> 0` over 5 min, split by `EntityName`. |

**And one requirement that is not Azure's to solve:** because Azure cannot tell you consumer lag, **Abstract must expose the age of its own last checkpoint per partition**, and that number — not any Azure metric — is the real SLI for this path. Ask for it explicitly during onboarding. `unverified:` whether the Abstract platform surfaces per-partition checkpoint age today.

### 2.4 Retention expiry — silent by construction, and there is no alarm for it

When retention elapses, Event Hubs deletes the events. There is **no metric, no log category, no error, and no dead-letter** for expired-but-unread events. The hub's health metrics stay perfectly green while the data is destroyed. This is the failure mode that turns §2.3's stalled consumer into permanent loss, and it is the one a customer will discover months later during an investigation.

Two independent clocks run out, and **whichever expires first wins**:
- **Time:** 1 day (Basic) / **7 days (Standard, template default)** / 90 days (Premium).
- **Bytes:** **84 GB per TU** on Standard, 1 TB per PU on Premium ([quotas](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-quotas)). At 1 TU, the whole namespace holds ~84 GB — a hub taking 1 MB/s (~86 GB/day) does not have 7 days of buffer, it has under one.

Because the loss event itself is unalarmed, the alarm must be a **leading indicator with a threshold well inside the window**:

| Alarm | Metric | Condition |
|---|---|---|
| **Recovery window burning (primary)** | `OutgoingBytes` | The §2.3 rule at **two severities**: `< 1` over 15 min = Sev 1 page; `< 1` sustained over **6 hours** = incident escalation. With 7-day retention, 6 hours consumes ~3.5% of the buffer — act there, not at day 6. |
| Byte cap approaching (early eviction) | `Size` | **Per-hub only.** `Size` supports Average/Minimum/Maximum — there is **no Total aggregation, and a dimension-split metric alert evaluates each `EntityName` independently rather than summing them.** So: Maximum per `EntityName` `>` 0.8 × (that hub's allotted share of 84 GB × TU). The namespace-wide retained-bytes total that actually governs eviction **cannot be expressed as a metric alert** — compute it in a workbook or a scheduled query over the exported metrics. This is the one legitimate use of `Size`; do not repurpose it as a backlog gauge (see above). |
| Capture health (if enabled — see §5) | `CaptureBacklog` | Total `> 0` sustained 30 min, split by `EntityName`. |

The real mitigation is not an alarm at all — it is **Event Hubs Capture**, which writes every event to Blob Storage in Avro independently of any consumer, "copies data directly from the internal Event Hubs storage, which bypasses throughput unit or processing unit egress quotas", and backfills automatically if the storage account is temporarily unavailable ([Capture](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-capture-overview)). It converts "unread data is destroyed at 7 days" into "unread data is in a blob you can replay." The template does not offer it (§5).

### 2.5 Regional outage — the namespace survives a zone automatically; a region is a manual, lossy event

**Zone failure: already handled, at no cost, with no template change.**
> "Event Hubs supports zone-redundant deployments in all service tiers. When you create an Event Hubs namespace in a supported region, **zone redundancy is automatically enabled at no extra cost**... Even if an entire availability zone becomes unavailable, Event Hubs continues to operate **without data loss** or interruption." — [Reliability in Azure Event Hubs](https://learn.microsoft.com/en-us/azure/reliability/reliability-event-hubs)

So the absent `zoneRedundant` property in the template is **not a defect for the namespace** — Azure does it for you. It *is* a defect for the checkpoint storage account, which is `Standard_LRS` and therefore single-datacenter (§1, §5).

**Region failure: on Standard, event data does not replicate. Full stop.**
> "The feature enables instantaneous continuity of operations with the same configuration, but **does not replicate the event data**." — [geo-disaster recovery](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-geo-dr)

Standard-tier geo-DR replicates *entities and settings only*: hubs, consumer groups, properties. On failover you get a correctly-shaped but **empty** namespace behind the alias, the pairing is torn down (one-way, no failback), **RBAC role assignments do not replicate** and must be recreated by hand, and — critically for this path — "you can't reuse the old offset value of your primary event hub on your secondary event hub. Restart your event receiver" from `FromStart`, `FromEnd`, or `FromEnqueuedTime`. Everything still buffered in the primary is inaccessible until that region returns, and unrecoverable if it does not. **Data-level regional resilience requires Premium or Dedicated geo-replication**, which the template's SKU handling cannot properly reach (§1).

| Alarm | Metric | Condition |
|---|---|---|
| Total path failure | `IncomingBytes` **and** `OutgoingBytes` | Both Total `< 1` over 15 min, per namespace. Distinguishes a region/namespace event from a consumer-only stall (§2.3, where ingress stays healthy). |
| Region health (the actual detector) | *(not a metric)* | **Azure Service Health alert** on Service Issues for `Microsoft.EventHub` in the hub's region + **Resource Health** alert on the namespace. Microsoft "doesn't automatically notify you when a region is down" and never fails over for you. |
| Geo-replication lag (Premium only) | `ReplicationLagDuration` | Maximum, `>` your configured maximum acceptable lag, split by `EntityName`. Exceeding it causes the **primary to throttle ingress** until replication catches up — a self-inflicted §2.1. |
| Checkpoint store availability | Azure Storage metrics on the checkpoint account | `unverified:` exact metric names not re-verified in this review — build against the [Storage supported-metrics reference](https://learn.microsoft.com/en-us/azure/azure-monitor/reference/supported-metrics/microsoft-storage-storageaccounts-metrics). The path is only as available as this account (§1). |

### 2.6 Summary: which failures are loud and which are silent

| Failure | Loud or silent? | What Azure gives you |
|---|---|---|
| Ingress TU saturation | **Loud** | `ThrottledRequests`, `QuotaExceededErrors`, ServiceBusy errors to producers |
| Egress TU saturation | **Silent** | No throttling exception is ever raised on egress |
| Partition/parallelism ceiling | **Silent** | Nothing. Design-time decision, permanent on Standard |
| Slow or stopped consumer | **Silent** | **No consumer-lag metric exists.** Only egress-collapse inference |
| Retention expiry | **Silent** | Nothing. No metric, no log, no dead-letter |
| Checkpoint loss | **Silent** | Nothing from Azure; behaviour depends on the consumer's default position |
| Zone outage | **Handled** | Automatic, no data loss, no configuration |
| Region outage | **Loud but manual** | Service Health only; failover is yours to initiate, and on Standard it is lossy |

Six of the eight rows are silent. **Every one of them is a path to losing security logs without anyone noticing** — which is why the missing alert rules matter more than any other gap in this pack.

---

## 3. TOPOLOGY

### Dedicated platform/hub subscription vs in-workload

**Put the hub in a dedicated platform or security subscription, owned by the SOC, not in a workload subscription.** Four reasons, in order of weight:

1. **The hub records the subscriptions it lives among.** If the namespace sits in a workload subscription, anyone with Owner or Contributor on that workload can delete the namespace, the hubs, the consumer group or the SAS rules — and thereby destroy the audit trail of their own actions. Separation of duties is not optional for a security-log destination; it is the point of one.
2. **Azure blocks the self-reference explicitly.** > "When you create or update diagnostic settings for a storage account or an Event Hubs namespace, you can't select that account or namespace a destination for the resource logs or metrics data. This limitation is by design. Sending resource logs or metrics from a resource to the same resource would generate an infinite loop." — [diagnostic settings](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings). If the hub lives in a workload subscription that is itself onboarded, the namespace's own diagnostics (§5) collide with this rule. A platform subscription keeps the monitor-the-monitor path clean.
3. **Cross-subscription is explicitly supported, so there is no technical cost to centralising.** > "The destination doesn't have to be in the same subscription as the resource that's sending logs if the user who configures the setting has appropriate Azure role-based access control (RBAC) access to both subscriptions. Use **Azure Lighthouse** to include destinations in another Microsoft Entra tenant." The Lighthouse note matters for MSPs and post-M&A multi-tenant estates — cross-**tenant** is possible but is a Lighthouse project, not a checkbox.
4. **The repo already assumes this topology.** `abstract-logstreams-policy.bicep` cannot grant *Azure Event Hubs Data Owner* to its own assignment identities and says so: *"The Event Hubs namespace usually lives OUTSIDE this management group's assignment scope."* It ships `Deploy-AbstractLogStreams.sh -a Grant` for exactly that. That is correct design, and it should be stated as a deliberate choice rather than a workaround.

Secondary benefit: TU/PU spend lands on a security cost centre rather than being smeared across workload budgets — which matters when the Auto-Inflate ratchet (§2.1) shows up on someone's bill.

**When in-workload is defensible:** a single-subscription customer, or a hard data-residency/sovereignty boundary that forbids the telemetry leaving a specific subscription's governance envelope. Both are small minorities.

### Diagnostic setting in region A targeting a hub in region B

**This is not one answer — it depends entirely on whether the *source* is a regional resource.**

| Source | Scope | Cross-region hub? | Why |
|---|---|---|---|
| Resource logs (Key Vault, NSG, AKS, SQL, Front Door…) | Resource, **regional** | **Rejected by the API** | > "Event hubs must be in the same region as the resource that you're monitoring **if the resource is regional**." ([diagnostic settings](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings)) The repo has the matching empirical failure: `BadRequest: Resources should be in the same region. Resource '…eastus' is in region 'eastus' and resource '…centralus'`. |
| Azure Activity Log | Subscription, **not regional** | **Allowed** | A subscription has no region. One hub serves the whole estate. |
| Microsoft Entra ID | Tenant, **not regional** | **Allowed** | One `microsoft.aadiam` setting, one hub, whole tenant. |
| Defender for Cloud continuous export | Subscription | **Allowed** | Separate mechanism, not a regional diagnostic setting. |
| Azure SQL auditing | Server, **regional** | **Rejected** | Same rule as resource logs; the repo correctly carries a per-region `authorizationRuleId` for it. |

So the question "what happens when region A targets region B" has a hard answer for the majority case: **the deployment fails at create time with a 400.** It fails loudly, which is the one mercy here — a policy assignment pointed at the wrong region's hub produces a wall of failed DINE deployments, not silent data loss. That is worth telling the customer, because a remediation task producing hundreds of failures is otherwise alarming.

For the permitted cross-region cases (Activity Log, Entra, Defender):
- **Cost:** `unverified:` I found no Learn statement on whether Azure Monitor's internal delivery to a cross-region Event Hub is billed as inter-region bandwidth to the customer. A community Microsoft Q&A answer asserts there is no network-level egress charge for reading from Event Hubs over public endpoints because that traffic is not attributed to a subscription — that is **not** Learn documentation and should not be repeated to a customer as fact. Treat cross-region delivery cost as an open question for the customer's FinOps owner to confirm against their own bill. The cost that is *certain* is the Event Hubs TU/PU charge itself, and it does not vary by source region.
- **Latency:** `unverified:` no Learn statement on a cross-region latency delta specifically. What *is* documented is that diagnostic-setting delivery is a buffered pipeline, not a real-time contract: **"After you create a diagnostic setting, data should start flowing to your selected destinations within 90 minutes"**, and "If you get no information within 24 hours" you are looking at a fault ([diagnostic settings](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings)). **Do not let a SOC build "source went silent" detection with a threshold tighter than that documented 90-minute establishment window**, and treat a low-volume source's quiet hour as normal rather than as an outage.
- **A separate back-off exists but applies only to metrics export, not logs.** The same page documents an inactivity back-off — 15 minutes after an hour idle, up to two hours after seven days idle, returning to ~3-minute latency once non-zero values resume — but it is explicitly scoped: it triggers when "a resource is inactive and exporting **zero-value metrics**", and "This behavior applies only to **exported metrics** and doesn't affect metrics-based alerts or autoscale." Do not cite it as an explanation for late *log* delivery.

### How many hubs, for how many sources

Two hard constraints set the shape:
- **10 event hubs per namespace on Basic and Standard** (100 per PU on Premium) — [quotas](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-quotas).
- **The region rule** — one namespace per region that holds regional resources.

Which gives the arithmetic:

> **namespaces = (regions containing regional resources you are onboarding) [+ 1 optional central namespace for the non-regional streams]**
> **hubs per namespace = number of source classes you separate, hard-capped at 10 on Standard**

Practically: pick the two or three regions that actually hold resources — the repo's advice, and correct. You do not need sixty namespaces.

**One hub per source type vs one shared hub — the honest trade-off:**

What separate hubs *do* buy you:
- **Independent partition counts.** `MicrosoftGraphActivityLogs` is described by the repo itself as "high volume"; `defender` is comparatively trickle. On a shared hub they must share one partition count that is either wasteful for one or fatal for the other — and on Standard **that number is permanent** (§1).
- **Independent retention.** `messageRetentionInDays` is a per-hub property. Identity telemetry can hold 7 days while a chatty low-value stream holds 1, conserving the shared 84 GB/TU byte budget (§2.4).
- **Per-hub SAS scoping** (`perHubSasRules`), so a compromised producer credential reaches one stream.
- **A clean 1:1 with the Abstract product model.** The template's own output says it: `eventHubName: '(one integration per hub)'`. One hub per source class means one Abstract integration per parser shape, per-source volume visibility, and no discriminator/sub-parser work to split streams back apart downstream.

What separate hubs **do not** buy you — and this is the misconception to correct up front:
- **They do not isolate throughput.** Throughput units are purchased *per namespace* and "all event hubs in that namespace share these throughput units." A `MicrosoftGraphActivityLogs` flood will throttle the Activity Log hub sitting next to it. **Hub separation is an organisational boundary, not a blast-radius boundary.** The only real noisy-neighbour isolation is a separate namespace (or Premium, where PUs give CPU/memory isolation between tenants but still not between hubs in one namespace).

What a shared hub buys you: it fits under the 10-hub cap, it is fewer Abstract integrations to configure and monitor, and it is fewer objects to keep in sync when hub names change. Its cost is a single partition count and retention for everything, and downstream parser complexity.

**Recommendation: separate by parser shape and volume class, not by product name.** A practical five — `activity`, `entra`, `resource`, `defender`, plus one catch-all — sits safely under the cap, gives each stream its own partition budget, and maps cleanly onto Abstract integrations. Escalate a single stream to its own **namespace** (not just its own hub) only when it is large enough to threaten the shared TU pool; Graph activity is the usual candidate.

**One concrete defect to fix here:** `eventhub-source.bicep` defaults `hubSources` to `['activity','entra','defender']`, while `abstract-logstreams-policy.bicep` defaults `activityLogEventHubName: 'abs-prod-activity'` **and** the resource-log path expects `abs-prod-resource`. Deploy both with defaults and every resource-log diagnostic setting the policy creates targets a hub that does not exist. The repo's own doc flags this in prose — it should be a template-level guard (add `resource` to the default `hubSources`, or fail the policy deployment when the hub name is not in the source stack's `eventHubNames` output), not a paragraph a reader may skip.

---

## 4. THE MULTI-SUBSCRIPTION QUESTION

### The three options, compared on the only axis that matters

| | Covers existing subs | **Covers FUTURE subs** | Drift detection | Self-healing | Effort |
|---|---|---|---|---|---|
| **Per-subscription diagnostic settings** (`activitylog.bicep`) | Only where you deploy | **No** | None | No | O(n) forever, one deployment per subscription, run again for every new one |
| **Azure Policy DINE at management-group scope** (`abstract-logstreams-policy.bicep`) | Only after a **remediation task** | **Yes** — by MG inheritance | Yes, compliance state | **No** — see below | One assignment + one grant + one remediation pass |
| **ALZ baselines** | n/a | n/a for this path | n/a | n/a | **Does not do Event Hub at all** |

### Which covers future subscriptions, and by what mechanism

**Only the management-group DINE assignment does, and the mechanism is worth being precise about.** A policy assignment at a management group is inherited by every child scope. The repo's custom definition evaluates subscriptions *as resources* — `"if": { "field": "type", "equals": "Microsoft.Resources/subscriptions" }` with `deploymentScope: Subscription` and `existenceScope: Subscription` — so a newly created or moved subscription is an evaluated object, and:

> "`deployIfNotExists` runs after a configurable delay when a Resource Provider handles a **create or update** subscription or resource request and returned a success status code." — [DINE effect](https://learn.microsoft.com/en-us/azure/governance/policy/concepts/effect-deploy-if-not-exists)

That create/update trigger is what makes a brand-new subscription self-onboard. Default `evaluationDelay` is `PT10M`.

**And the second half the repo correctly calls out: a new subscription lands in the Tenant Root Group by default, not in your management group.** If the assignment is on `mg-corp` and the new subscription is created into the root, it is never evaluated and never onboarded. Setting the tenant's *default management group for new subscriptions* to the assigned group is a mandatory step, not a nicety — and it is a **tenant-level Entra setting**, so a different person owns it than owns the policy assignment (§6).

**ALZ does not cover this path, and the corpus already established why.** Per `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/docs/EXTERNAL-LANDSCAPE.md`, verified against the policy JSON rather than READMEs: ALZ's `Deploy-Diagnostics-*` definitions are **Log Analytics only** *and* flagged deprecated (`metadata.deprecated: true`, `version: 1.2.0-deprecated`, sole destination parameter `logAnalytics`), and the policy sets are literally named `Deploy-Diagnostics-LogAnalytics.json`. **I found nothing contradicting this and am not contradicting it.** The correct use of ALZ here is the one that audit already recommends: **fork the 55 definitions for their per-resource-type log-category enumerations — the expensive part — and replace the destination logic with `eventHubAuthorizationRuleId` + `eventHubName`.** The custom definition in `abstract-logstreams-policy.bicep` is therefore not reinventing anything; it is filling a documented, verified absence, and that absence is a differentiation point worth stating to customers explicitly.

Two corroborations of the same absence, from independent evidence: the repo's `docs/azure-log-streams.md` verified against the live built-in catalogue on 2026-08-03 that only the **Log Analytics** Activity Log built-in exists (`2465583e-4e78-4c15-b6be-a36cbc7c8b0f`) and that three widely-cited "Activity Log → Event Hub" GUIDs (`e128cd6e-…`, `b2215d7b-…`, `42d90820-…`) return `PolicyDefinitionNotFound`. Do not build a customer plan on those GUIDs; third-party policy catalogues still list them.

### The remediation story for existing subscriptions

**DINE does nothing to what already exists.** The behaviour is explicit:

> "During an evaluation cycle, policy definitions with a DeployIfNotExists effect that match resources are **marked as non-compliant, but no action is taken on that resource**. Existing non-compliant resources can be remediated with a **remediation task**." — [DINE effect](https://learn.microsoft.com/en-us/azure/governance/policy/concepts/effect-deploy-if-not-exists)

Practical consequences to plan for:
- **One remediation task per policy *definition*, not per assignment.** The resource-log initiative (`85175a36-…`) contains a definition per resource type — dozens. A single "remediate" click does not cover the estate; the repo's `Deploy-AbstractLogStreams.sh -a Remediate` loops them, which is the right shape.
- **Remediation runs as the assignment's managed identity**, which needs `roleDefinitionIds` (the template grants Monitoring Contributor, Log Analytics Contributor, SQL Security Manager, Contributor as appropriate) **plus** *Azure Event Hubs Data Owner* on the namespace — which the template cannot grant because the namespace is out of scope. If the `-a Grant` step is skipped, remediation produces a large volume of authorisation failures, not silent no-ops.
- **The five-settings ceiling bites during remediation, not during design.** "Each resource can have up to five diagnostic settings." A customer already streaming to Sentinel, an archive storage account, a Log Analytics workspace and a legacy SIEM has **one slot left**, and remediation across the estate will fail on exactly the resources that are most heavily instrumented — i.e. the most security-relevant ones. Audit the existing setting count *before* the remediation pass, not after.
- **Sequence matters and the repo has it right:** hubs must exist before the policy runs (Azure Policy never creates hubs), grant before remediate, and start in `AuditIfNotExists` / `enforcementMode: DoNotEnforce` for a dry run. The `effect` and `enforcementMode` parameters exist for precisely this and should be used, not defaulted past.

### What happens when someone deletes a diagnostic setting

This is the question that separates a governance story from a wish, and the honest answer is uncomfortable:

1. **Data stops immediately and silently.** No error, no metric, no Event Hubs signal. In a 200-subscription estate, one subscription's Activity Log disappearing will not move any aggregate `IncomingBytes` alarm.
2. **The next compliance evaluation marks the resource non-compliant — and takes no action.** Per the quote above, the periodic evaluation cycle *reports*; it does not redeploy. `unverified:` the exact interval of the standard evaluation cycle was not re-verified here; see [evaluation triggers](https://learn.microsoft.com/en-us/azure/governance/policy/how-to/get-compliance-data#evaluation-triggers). Either way, **"the policy will just put it back" is false.**
3. **It *will* come back on the next create/update of the underlying resource** (DINE's actual trigger), or when a human runs a remediation task. Neither is a schedule you can rely on for a resource that is otherwise stable — a Key Vault that is never updated stays unmonitored indefinitely.
4. **Therefore the control set has to be three-layered, and the template ships none of it:**
   - **Preventive:** deleting a diagnostic setting requires `Microsoft.Insights/diagnosticSettings/delete` — held by Monitoring Contributor and by Contributor/Owner. Restrict it with a **deny assignment** or a custom role at the workload scopes. Note that Azure **resource locks do not protect a diagnostic setting on someone else's resource** — locking the hub's resource group does nothing here.
   - **Detective:** an **Activity Log alert** on `Microsoft.Insights/diagnosticSettings/delete` (and `/write`) scoped at the management group, routed to the SOC. This is the single highest-value alert in the whole pack and it is ~15 lines of Bicep. Pair it with the namespace's own **`OperationalLogs`** category, which records `Delete SharedAccessPolicy`, `Delete ConsumerGroup` and `Delete Event Hubs` with `Caller` and `Status` ([monitoring reference](https://learn.microsoft.com/en-us/azure/event-hubs/monitor-event-hubs-reference)) — the hub-side equivalent.
   - **Corrective:** a **scheduled remediation run** (the repo's `-a Remediate`, on a timer) is the only thing that actually restores drift. Treat it as a recurring job, not a one-time onboarding step.
   - **Compensating, and the one that generalises:** **per-source silence detection inside Abstract.** Azure cannot tell you that subscription 47 of 200 stopped reporting; Abstract can, because it sees the source dimension in the records. Any customer running this at scale needs that detection, and the §3 back-off caveat means the threshold must be generous (hours, not minutes) for low-volume sources.
5. **One resurrection hazard from the docs, worth a line in the runbook:** > "Delete any diagnostic settings for a resource if you delete or rename that resource, or if you migrate it across resource groups or subscriptions. If the diagnostic setting isn't removed and this resource is re-created, **any diagnostic settings for the deleted resource could be applied to the new one**." A recycled resource name can silently inherit an old setting pointed at a hub you have since decommissioned.

---

## 5. WHAT THIS TEMPLATE GETS RIGHT AND WHAT IS MISSING

### Gets right — and these are not trivial

| # | What | Why it matters for a security-log hub |
|---|---|---|
| 1 | **Split `Send`-only producer rule and `Listen`-only consumer rule**, neither being `RootManageSharedAccessKey` | A leaked producer credential cannot read the estate's audit trail back out. Most hand-built hubs paste `RootManageSharedAccessKey` into both ends. |
| 2 | **A dedicated `abstract` consumer group** rather than `$Default` | Prevents epoch-takeover war with an incumbent SIEM reader (§1). Not cosmetic — it is the difference between two SIEMs coexisting and both losing events. |
| 3 | **Hubs are pre-created**, never auto-created by Azure Monitor | This is what makes the least-privilege `Send`-only rule viable at all. |
| 4 | **No secrets in deployment outputs**, with an explicit comment explaining why ("deployment outputs are readable in deployment history by anyone with reader access") | Correct, and a genuinely common leak. |
| 5 | **`trustedServiceAccessEnabled` defaults to true** | Mandatory, not optional: "You must enable **Allow trusted Microsoft services** to bypass this firewall setting in event hubs so that the Azure Monitor diagnostic settings service is granted access." ([diagnostic settings](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings)) A hub firewalled without it goes dark. |
| 6 | **Checkpoint storage is separate from the diagnostics-archive account**, with `allowBlobPublicAccess: false`, `supportsHttpsTrafficOnly: true`, `minimumTlsVersion: TLS1_2`, container `publicAccess: None` | Correct hygiene; conflating these accounts is a common mess. |
| 7 | **Correct RBAC GUIDs, with the trap documented in a comment** — "`2b629674-…` is EVENT HUBS Data Sender; `69a216fc-…` … is actually *Service Bus* Data Sender - wrong service" | This exact mix-up ships in a lot of generated templates. |
| 8 | **`isAutoInflateEnabled: isStandard && autoInflate`** | Auto-Inflate "is currently supported only in the standard tier" ([auto-inflate](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-auto-inflate)). Correctly gated. |
| 9 | **`namePrefix` capped at 6 chars because MG policy-assignment names are limited to 24**, with the arithmetic shown | Real constraint, correctly derived, documented in-line. |
| 10 | **The custom Activity-Log-to-Event-Hub DINE definition exists at all** | Verified-by-absence: no Microsoft built-in, and ALZ's equivalents are Log-Analytics-only and deprecated (§4). |
| 11 | **`copy` block placed as a sibling of `logs`, with the failure it avoids documented** | "nesting it under `logs:` fails at deploy time with 'The template function copyIndex is not expected at this location' (verified against a live subscription 2026-08-03)." Hard-won and worth keeping. |
| 12 | **`safeMode` and `firewallDefaultAction` are surfaced as outputs** | The dangerous default is at least *visible* to whoever reads the deployment result. |

### Missing — ordered by how much it matters for a security-log hub

#### CRITICAL

**M1. No alert rules at all.** Zero `Microsoft.Insights/metricAlerts`, no Activity Log alert, no Service Health alert, no action group. Every failure mode in §2 — six of eight of them silent — is undetected as deployed. **Matters enormously.** For any other workload a missing alarm means a slow response; here it means telemetry is destroyed at the retention boundary while every dashboard stays green. Minimum viable set to add: `ThrottledRequests > 0`, `OutgoingBytes < 1` over 15 min split by `EntityName`, `UserErrors > 0`, an Activity Log alert on `Microsoft.Insights/diagnosticSettings/delete`, and a Service Health alert on `Microsoft.EventHub`.

**M2. `safeMode: true` is the default, and it does three things at once that a reader may not connect.** With Safe Mode on: `publicNetworkAccess` is forced `Enabled`, the firewall `defaultAction` stays `Allow`, **and `effectiveIpRules` is set to `[]` — the customer's IP allowlist is silently discarded** (`var effectiveIpRules = safeMode ? [] : cleanedIpRanges`). The out-of-the-box posture is an **internet-reachable security-log hub protected only by a SAS key**, and a customer who diligently fills in `allowedIpRanges` gets exactly zero protection with no warning at deploy time. **Matters enormously.** The Safe Mode *rationale* is sound — locking a SaaS consumer out during onboarding is a real and common failure — but the implementation should (a) emit a warning output when `allowedIpRanges` is non-empty and `safeMode` is true, and (b) carry a documented, dated hardening step rather than an aspirational sentence in a docstring. As shipped, "flip to false in a hardening phase" is a promise nobody owns.

**M3. No Event Hubs Capture.** The hub resource sets only `partitionCount` and `messageRetentionInDays`; there is no `captureDescription`. **Matters enormously** — Capture is the direct mitigation for §2.4's silent retention-expiry loss: it writes every event to Blob Storage in Avro, "copies data directly from the internal Event Hubs storage, which bypasses throughput unit or processing unit egress quotas", and "backfills the data" if the storage account is temporarily unavailable ([Capture](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-capture-overview)). It also composes with a path the repo already documents — the Abstract **Blob Storage** collection path — turning an unrecoverable gap into a replayable archive. It is billed per-hour by TU count on Standard and included on Premium. Two caveats to encode if it is added: the destination account must be in the same subscription as the event hub unless managed identity is used, premium storage accounts are unsupported, and enabling it on an existing hub "captures only the events that arrive *after* you turn it on."

**M4. `enableSas: false` silently breaks every Azure Monitor producer, and the template does not say so.** Setting `enableSas: false` sets `disableLocalAuth: true` *and* skips `diagnosticsSendRule`. But the Azure Monitor Event Hubs destination is defined entirely in terms of a shared access policy — "The shared access policy for an Event Hubs namespace defines the permissions that the streaming mechanism has" — and every one of the repo's own templates passes an `eventHubAuthorizationRuleId`. **No managed-identity option is documented for the Event Hubs diagnostic-settings destination.** So "pure Service Principal deployment" is achievable for the *consumer* side only; a customer whose security baseline mandates `disableLocalAuth` on all namespaces **cannot use this ingestion path at all**, and will discover it after the namespace is built. The parameter description ("only Entra ID / RBAC works") reads like a hardening option; it is actually a design-breaking switch. **Matters enormously** — this is exactly the kind of late discovery that kills an onboarding in week three.

#### HIGH

**M5. No resource locks anywhere.** A `CanNotDelete` lock on the namespace and on the checkpoint storage account is one resource each and the cheapest insurance in the pack. Deleting the namespace destroys the buffer *and* every diagnostic setting's target simultaneously; deleting the `abstract-checkpoints` container triggers the §1 checkpoint-loss failure. **Matters** — a security-log hub's blast radius on accidental deletion is estate-wide and unrecoverable. Note the limit honestly: locks protect the *hub side* only; they do nothing about a diagnostic setting deleted on a workload resource (§4).

**M6. `enableDiagnostics: false` by default — the monitor is not monitored.** The resource exists and is correctly shaped (`categoryGroup: allLogs` + `AllMetrics`), but it is off, and it requires a Log Analytics workspace or archive storage account the customer may not have decided on yet. **Matters** — and specifically because of what the categories contain: **`OperationalLogs`** records `Delete SharedAccessPolicy`, `Delete ConsumerGroup`, `Delete Event Hubs`, `Delete Namespace` with `Caller` and `Status` (the audit trail of someone tampering with the log pipeline), and **`AutoScaleLogs`** records the TU ratchet with its reason string (the §2.1 cost trap). Both are Standard-tier categories. `RuntimeAuditLogs` and `ApplicationMetricsLogs` — which would give per-connection authentication detail — are **Premium/Dedicated only** ([monitoring reference](https://learn.microsoft.com/en-us/azure/event-hubs/monitor-event-hubs-reference)), so on Standard you get the management plane but not the data plane.

**M7. Private endpoints exist but the SaaS reality is not stated.** `enablePrivateEndpoint` + `disablePublicNetwork` are offered, and `safeMode` neuters them, which is a sensible guardrail. What is missing is the plain statement: **Abstract is SaaS and reads from the public endpoint. A private-endpoint-only namespace cannot be read by Abstract at all** unless the customer terminates connectivity themselves. This is not a hardening trade-off, it is a binary compatibility question, and it belongs in a pre-deployment gate (§6, Q4) rather than being discovered when a network security team mandates private-only in month two. **Matters enormously as a question; the template's handling is defensible but under-documented.** Also worth encoding: a geo-DR pairing between a private-endpoint primary and a non-private secondary **fails**; both must have private endpoints, and Azure validates only existence, not that the secondary's endpoint works.

**M8. `minimumTlsVersion` offers `1.0` and `1.1` as allowed values.** Default is correctly `1.2`, but a security-log hub should not expose the option. Microsoft states all diagnostic-setting destination endpoints are configured for TLS 1.2. **Matters** — low likelihood, but it is a one-line fix and an easy finding in any customer security review of the template itself.

**M9. No SAS key rotation story.** SAS rules are created with no expiry and no rotation mechanism; the credential Abstract holds is effectively permanent. The template correctly refuses to emit keys in outputs, but "fetch it from the portal post-deploy" is a manual, unaudited handoff. **Matters** — prefer `enableRbac` for the **consumer** side (which does work: *Azure Event Hubs Data Receiver* + *Storage Blob Data Contributor* are exactly right) while keeping SAS for the producer side, which has no alternative (M4). Note the reciprocal onboarding permission: "To update the diagnostic setting to include streaming, you must have the **`ListKey`** permission on that Event Hubs authorization rule" — so whoever creates diagnostic settings in the workload subscriptions needs `ListKey` on a rule in the platform subscription. That cross-subscription grant is a frequent day-one blocker.

**M10. Checkpoint storage is `Standard_LRS` and has no soft delete.** The namespace is automatically zone-redundant (§2.5); the checkpoint account is not, making it the least-available component in the path. `Standard_ZRS` is an allowed value already and costs marginally more. Separately, no blob soft-delete / container soft-delete is configured, so an accidental container deletion is immediate and final. **Matters** — moderate probability, and the failure is a silent consumer stall rather than a visible error. (What is *not* needed: CMK/infrastructure encryption on this account. Checkpoint blobs contain hub names, consumer-group names and offsets, not log content. Say so explicitly so nobody gold-plates it.)

#### MEDIUM / LOW

**M11. Naming constraints are partial.** `namespaceName` is correctly `@minLength(6) @maxLength(50)`; `blobContainerName` is `3–63`. But `hubPrefix` and `environment` are unconstrained free strings concatenated into `toLower('${hubPrefix}-${environment}-${src}')` with no length or character validation, and `storageAccountName` has `@maxLength(24)` but **no `@minLength(3)` and no lowercase/alphanumeric enforcement** — a user-supplied `MyStorage_1` passes Bicep and fails at ARM. **Matters little** (loud failure at deploy), but it is a five-minute fix that removes a class of support tickets.

**M12. No guard on the 10-hub and 12-authorization-rule namespace ceilings** (§1). Loud failure, but at hub #11 — after the namespace is already built. A `@maxLength` on `hubSources` or an `assert` would move the failure to lint time.

**M13. Tags are applied to the namespace, storage account and private endpoints but the object is empty by default,** and there is no required-tag contract (owner, data classification, retention class, cost centre). For a resource that will carry a bill that grows silently (§2.1) and holds regulated telemetry, an enforced `owner` + `data-classification` tag pair is the minimum. **Matters little technically, moderately for governance.**

**M14. `Microsoft.Insights/diagnosticSettings@2021-05-01-preview` is a preview API version** in three production templates. It is what Microsoft's own samples use, so this is a note rather than a finding — but pin it consciously and re-check at each template revision.

**M15. Two documentation-only items to encode as template guards rather than prose:** (a) the `hubSources` / `abs-prod-resource` mismatch (§3); (b) Azure Monitor cannot write to a **compacted** event hub — "You can't use a compacted event hub because it requires the message to have a partition key, which Azure Monitor doesn't include." The template does not enable compaction, so this is currently safe; it becomes a footgun the moment someone adds a compaction parameter.

### The one divergence from Microsoft's documentation — present it, do not resolve it silently

The repo's `docs/azure-log-streams.md` states, from a live test on 2026-08-03, that a namespace rule with **`Send` alone** successfully creates a subscription diagnostic setting and delivers data, *provided the hub already exists*, and that the read-back returned the enabled categories. Microsoft's destination documentation states the opposite requirement: **"Streaming to event hubs requires `Manage`, `Send`, and `Listen` permissions."** ([diagnostic settings](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings))

Both statements are evidence; they are not reconcilable from the public record. The likely explanation — and the repo's own — is that the broader rights exist for the case where Azure Monitor **auto-creates** the hub, which these templates deliberately avoid. **Recommended handling:** keep the least-privilege `Send`-only rule (it is the better security posture and it is empirically working), but (a) cite both sources wherever this is documented for a customer, (b) label it as behaviour Microsoft has not committed to, and (c) re-test it whenever a new region, tenant or API version is introduced — an undocumented behaviour can be tightened without a breaking-change notice. Do not present `Send`-only as a documented Microsoft guarantee, and do not quietly widen the rule to `Manage` either, which would hand producers the ability to read and delete.

---

## 6. DECISION QUESTIONS — answer these BEFORE deploying

Eight questions where different answers produce materially different deployments. None are preferences; each one changes the resource graph, the cost, or whether the path works at all.

---

**Q1. Which Azure regions hold regional resources you intend to onboard — and are resource logs in scope at all, or only Activity Log / Entra / Defender?**

*Why it matters:* Azure Monitor rejects a diagnostic setting whose **regional** source and Event Hub are in different regions. Activity Log, Entra ID and Defender for Cloud are not regional and cross regions freely; resource logs, platform metrics and SQL auditing do not. This single answer sets namespace count, policy-assignment count, SAS-rule count, Abstract-integration count and the recurring TU bill.

*Who holds the answer:* **Cloud Platform / Landing Zone architect** (owns the subscription and region inventory), with the **SOC detection lead** deciding whether resource logs are in scope for detection content at all.

*Forks:*
- **Non-regional streams only** → **one** namespace, anywhere, one policy assignment, one Abstract integration per source class. Roughly a day of work.
- **Resource logs in N regions** → N namespaces, N policy assignments (`regions[]`), N `abstract-diagnostics-send` rules, N sets of Abstract integrations, and N TU bills. Cost and operational surface scale linearly with regions, not with data volume.
- **"We don't know which regions have resources"** → that is the first deliverable, not a detail. Run the inventory before choosing a SKU.

---

**Q2. What is your peak sustained ingest in *events per second* — not MB/s — across the streams being onboarded, and what is the 12-month growth curve?**

*Why it matters:* one throughput unit is "1 MB per second **or 1,000 events per second**, whichever comes first." Azure Monitor records are small, so **the event-count limit almost always binds first** and the namespace throttles while the byte-rate chart looks idle. This answer sets TU/PU count, tier, and — critically — **partition count, which cannot be changed on Standard after creation**.

*Who holds the answer:* **SOC / detection-engineering lead** (which sources, which categories) plus the **Azure platform owner** who can pull current volumes from existing Azure Monitor usage or the incumbent SIEM's ingest reports.

*Forks:*
- **< ~1,000 events/s sustained** → Standard, 2–4 TU, Auto-Inflate capped deliberately, 8–16 partitions per hub.
- **Bursty into 10,000+ events/s, or `MicrosoftGraphActivityLogs` in scope** → either Premium (for **dynamic partition scale-out**, the only escape from the immutable-partition trap) or a **separate namespace** for the noisy stream so it cannot starve the shared TU pool.
- **Unknown** → deploy Standard with **32 partitions** (they are free — "an event hub of the standard tier with 32 partitions or with one partition incur the exact same cost") and size TUs later. Partitions are the decision you cannot revisit; TUs are the one you can.

---

**Q3. What is the maximum tolerable Abstract-consumer outage before lost data is unacceptable — 6 hours, 24 hours, or 7+ days?**

*Why it matters:* retention **is** the recovery window and there is no alarm when it expires. Standard caps at 7 days *and* at 84 GB per TU, whichever runs out first. Premium reaches 90 days and 1 TB per PU. If the answer exceeds the achievable window, Capture stops being an enhancement and becomes mandatory.

*Who holds the answer:* **SOC / IR lead** (how far back must an investigation be able to replay) and, where a mandate exists, **Compliance / GRC** (regulated retention obligations for audit trails).

*Forks:*
- **Hours** → Standard with 7-day retention is comfortable, *provided* the §2 alarms exist and TUs are sized so the 84 GB/TU byte cap does not bite first.
- **Days to weeks** → **enable Event Hubs Capture** to Blob Storage (the buffer gains a durable shadow that survives any consumer failure) and/or move to Premium for 90-day retention.
- **"We must be able to replay months"** → Event Hubs is not the system of record. Capture to blob plus lifecycle-managed archive is the answer, and Abstract's Blob Storage collection path is the replay mechanism.

---

**Q4. Does your cloud security baseline mandate private endpoints / `publicNetworkAccess: Disabled` for PaaS data services?**

*Why it matters:* **this one can end the design.** Abstract is SaaS and reads the hub over its public endpoint. A private-endpoint-only namespace is unreadable by Abstract. Worse, if the customer's existing policy set already *denies* public network access on `Microsoft.EventHub`, the template's `safeMode: true` default will fail deployment outright — and this is typically discovered weeks in, by a team that was never in the kickoff.

*Who holds the answer:* **Network security architect / cloud security governance owner** — whoever owns the Azure Policy assignments that deny public endpoints. Explicitly **not** the SOC, and explicitly not the person who runs the deployment.

*Forks:*
- **Not mandated** → proceed with `safeMode: true` for onboarding, then a dated hardening step: `safeMode: false` plus `allowedIpRanges` populated with Abstract's published egress ranges, keeping `allowAzureServices: true` so producers still reach the hub.
- **Mandated, exception possible** → a scoped policy exemption for this one namespace, documented with a compensating control (IP allowlist + RBAC consumer auth + the M1 alarms).
- **Mandated, no exception** → **this collection path does not work.** Stop and evaluate a customer-hosted collector/forwarder inside the network boundary, or a different source path entirely. Discovering this at deployment time rather than at design time is the single most expensive failure in this workflow.

---

**Q5. SAS or Entra RBAC for the Abstract consumer — and does your baseline mandate `disableLocalAuth` on Event Hubs namespaces?**

*Why it matters:* the consumer side works either way (*Azure Event Hubs Data Receiver* + *Storage Blob Data Contributor* are exactly right). The **producer** side does not: the Azure Monitor Event Hubs destination is defined in terms of a shared access policy, and no managed-identity option is documented for it. **Mandating `disableLocalAuth` namespace-wide breaks every diagnostic setting**, silently converting the template's "pure Service Principal deployment" option into a non-working hub.

*Who holds the answer:* **IAM / identity governance owner** plus the **cloud security baseline owner**. Abstract must also supply its **service principal object ID** (the Enterprise Application object ID, not the app/client ID) if RBAC is chosen.

*Forks:*
- **`disableLocalAuth` mandated** → **no managed-identity path is documented for the Event Hubs diagnostic-settings destination**, so treat the path as blocked pending confirmation with Microsoft or an empirical test, and raise a namespace-scoped exception in week one rather than at deployment.
- **SAS permitted** → recommended split: **RBAC for the Abstract consumer** (no long-lived key to hand over) + **`Send`-only SAS for producers** (no alternative), with a named owner and a calendar date for key rotation. Also confirm early that whoever creates diagnostic settings in workload subscriptions has the **`ListKey`** permission on the authorization rule in the platform subscription — a routine day-one blocker.

---

**Q6. Where do newly created subscriptions land by default, and who can assign policy at management-group scope?**

*Why it matters:* "future subscriptions onboard themselves" is only true if new subscriptions land inside the management group carrying the assignment. By default they land in the **Tenant Root Group** and are never evaluated. Separately, the deployment creates MG-scope policy assignments *and* MG-scope role assignments, and then needs *Azure Event Hubs Data Owner* granted on a namespace that usually sits outside that scope.

*Who holds the answer:* **Entra tenant governance owner / Global Administrator** for the default-management-group setting (it is an Entra admin centre setting, not an ARM one), and separately whoever holds **Owner**, or *Resource Policy Contributor* + *User Access Administrator*, at the management group **and** on the platform subscription.

*Forks:*
- **One team holds all three rights** → a single scripted run: deploy → grant → remediate.
- **Split across teams (the normal case)** → a two- or three-party runbook with an explicit handoff, mirroring the AWS onboarding split. Budget calendar time, not effort.
- **Nobody will change the default management group** → say plainly that "future subscriptions" is *not* covered, and that per-subscription onboarding becomes a permanent recurring task with an owner. Do not sell automation you cannot deliver.

---

**Q7. How many of the five diagnostic-setting slots are already consumed, per resource and per subscription?**

*Why it matters:* "Each resource can have up to five diagnostic settings." Abstract's is **additive**, not a replacement — but the ceiling is real, and a remediation task across the estate will fail on exactly the most heavily instrumented resources, which are usually the most security-relevant ones.

*Who holds the answer:* the **incumbent SIEM owner / monitoring platform owner** — the team that already streams to Sentinel, a Log Analytics workspace, an archive storage account and possibly a legacy SIEM.

*Forks:*
- **≤ 3 slots used** → additive, proceed; run the policy in `AuditIfNotExists` first to confirm the compliance picture.
- **4–5 slots used** → a setting must be retired before onboarding. That is a negotiation with another team and belongs in the project plan with a named owner, not in the deployment script.
- **Unknown** → audit it before the remediation pass. Discovering it during remediation produces a wall of failures that reads like a broken template.

---

**Q8. Which subscription hosts the hub, who pays for it, and who is permitted to delete it?**

*Why it matters:* the hub is the audit trail of the subscriptions around it. In a workload subscription, any Owner can destroy the record of their own actions. The cost is also **variable and one-directional** — Auto-Inflate never scales down, so an unnoticed spike becomes a permanent monthly increase.

*Who holds the answer:* **FinOps / cloud cost owner** (which cost centre carries a security-telemetry bill that can ratchet), the **platform subscription owner**, and the **SOC** (which must retain read access and must not be lockout-able).

*Forks:*
- **Dedicated platform/security subscription** → the recommended shape: SOC-held RBAC, `CanNotDelete` locks on the namespace and checkpoint account, workload owners can send but not delete, cost isolated and attributable.
- **In-workload** → accept that workload owners can destroy their own audit trail; add compensating detection (Activity Log alert on namespace delete, `OperationalLogs` enabled) and document the accepted risk.
- **Cross-tenant (MSP, post-M&A)** → this is an **Azure Lighthouse** project, not a parameter. Scope it separately.

---

## CLOUD_ARCHITECT_LENS

Azure Event Hubs is the correct buffer for Azure-native security telemetry, but it is a buffer with a hard clock and no consumer-side instrumentation: Standard tops out at seven days of retention, and that window is simultaneously capped by 84 GB of event storage per throughput unit, so a namespace left at the common 1 TU default does not hold seven days of anything meaningful. Shape the deployment around the three decisions that are immutable at create time — the namespace's region (Azure Monitor rejects any diagnostic setting whose regional source and hub disagree, so regional resource logs force one namespace and one policy assignment per region, while Activity Log, Entra and Defender are scope-free and need only one), the partition count (unchangeable on Standard, and it caps per-hub throughput and consumer parallelism simultaneously, yet costs nothing, so never default it to 4), and the tier (only Premium reaches 90-day retention, data-level geo-replication and dynamic partition scale-out). Put the namespace in a dedicated platform subscription so workload owners cannot delete their own audit trail, give the SaaS consumer its own consumer group so it never fights an incumbent SIEM's epoch reader for partition ownership, and drive multi-subscription coverage from a custom management-group `DeployIfNotExists` — Microsoft ships no built-in for Activity Log to Event Hub, and Azure Landing Zones' `Deploy-Diagnostics-*` policies are Log-Analytics-only and deprecated, so the custom definition is filling a verified absence rather than reinventing a wheel. The least-obvious failure mode is a compound one that no Azure alarm covers: Event Hubs publishes **no consumer-lag metric of any kind**, so a stalled or merely slow reader is invisible; retention then expires with no metric, no log and no dead-letter; and if the checkpoint container is lost the processor resumes from its configured default position, which — if that default is "latest" — silently discards everything still buffered — three independent paths to permanent, unalarmed loss of security logs, all while every Event Hubs health dashboard stays green. The defences are entirely inferential and must be built deliberately: alarm on `OutgoingBytes` collapsing to zero while `IncomingBytes` stays healthy, enable Capture so the buffer has a durable shadow, put an Activity Log alert on `diagnosticSettings/delete` because policy marks drift non-compliant but never redeploys it, and require the consumer to publish its own checkpoint age — because Azure never will.
