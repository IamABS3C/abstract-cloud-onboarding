# Silent Failures & Advanced Tuning in Cloud Log Pipelines

status: in progress
started: 2026-08-25

A *silent failure* = the pipeline reports healthy, no error surfaces anywhere, and zero
events arrive. Each entry below records: symptom, root cause, why no error surfaces,
the precise confirming check, the fix, and a citation.

Entries are appended as they are confirmed. Anything sourced only from a blog, forum or
Stack Overflow is explicitly flagged. Anything not confirmed against a primary source is
prefixed `unverified:`.

---

## PART 1 — SILENT-FAILURE CATALOGUE

### Oracle Cloud Infrastructure

#### SF-O01 — Connector Hub policy propagation delay across non-home regions

- **Symptom.** A Service Connector is created (or updated) and shows as **ACTIVE**. The source
  has data. Nothing arrives at the target. Some minutes later it may start working — or, if
  the operator "fixed" something in the interim, it starts working and the wrong fix gets the
  credit.
- **Root cause.** OCI IAM policies are written in the home region and replicated. Until
  replication completes in the region where the connector runs, the connector is not
  authorized to write to the target.
- **Why no error surfaces.** The connector lifecycle state is `ACTIVE` — lifecycle state
  reflects the *configuration*, not the *authorization*. Oracle documents the behaviour
  explicitly: **"Your accepted default policies might take a few minutes to propagate to
  regions that aren't your home region. The connector doesn't move data until the policies are
  propagated."**
- **Precise check.** Enable **Connector Hub service logs** on the connector and look for
  `Connector run failed due to <type> error, Error Code : 404 NotAuthorizedOrNotFound`. Without
  service logs enabled there is no observable signal at all — which is itself the finding.
- **Fix.** Enable connector service logs *at creation time*, not during the incident. Accept
  the default policy offered by the create/update wizard, or pre-create the group/dynamic-group
  policy and wait for propagation before declaring the connector broken.
- **Citation (primary):** [Troubleshooting Connector Hub — Oracle](https://docs.oracle.com/en-us/iaas/Content/connector-hub/troubleshooting.htm)

#### SF-O02 — Connector Hub auto-deactivates a connector after continuous failures

- **Symptom.** A connector that worked for months stops. Nobody changed anything. No alert.
- **Root cause.** OCI automatically deactivates connectors that fail continuously. The
  connector still exists in the console; it is simply no longer running.
- **Why no error surfaces.** Deactivation is a state change on the connector object, not an
  event delivered anywhere. If nobody is polling `lifecycleState`, the transition is invisible.
  Combined with SF-O01 this is nasty: an authorization that lapses (policy edited, dynamic
  group changed) produces continuous failures, which produces auto-deactivation, which
  produces permanent silence.
- **Precise check.** `oci sch service-connector list --compartment-id <ocid>` and assert
  `lifecycleState == "ACTIVE"` for every connector; alarm on any that is not.
- **Fix.** Monitor connector lifecycle state as a first-class health signal, and enable
  connector service logs so the *cause* of the failure run is recoverable after the fact.
- **Citation (primary):** [Troubleshooting Connector Hub — Oracle](https://docs.oracle.com/en-us/iaas/Content/connector-hub/troubleshooting.htm)

#### SF-O03 — Connector source query matches nothing

- **Symptom.** Connector ACTIVE, target reachable, authorization correct, zero data.
- **Root cause.** Oracle lists this first among its own troubleshooting scenarios: "The source
  doesn't contain data matching the query in the connector's source configuration." A log
  filter that is *syntactically valid* but matches no log group / log object name behaves
  identically to a correctly configured connector on an idle source.
- **Why no error surfaces.** An empty result set is not an error. This is the same shape as
  SF-G**/SF-A** filter failures on the other clouds — the universal cloud-logging silent
  failure is *a valid filter that matches nothing*.
- **Precise check.** Run the same query directly against OCI Logging Search for the connector's
  time window. Non-zero there and zero at the target isolates the connector; zero in both
  isolates the filter.
- **Fix.** Always validate the source query independently before wiring it into a connector.
- **Citation (primary):** [Troubleshooting Connector Hub — Oracle](https://docs.oracle.com/en-us/iaas/Content/connector-hub/troubleshooting.htm)


<!-- P1END -->

---

## PART 2 — ADVANCED TUNING

### T-01 — Filter read-only CloudTrail events before they are billed

**Naive:** ship the whole trail. **Mature:** drop `Describe*` / `List*` / `Get*` at the
edge. These are the bulk of CloudTrail by count and are almost never the basis of a
detection on their own.

Cribl's own AWS quick-start states the technique plainly: a Drop function removing events
whose `eventName` matches `/(^Describe|^List|^Get)/`, "as these voluminous, read-only events
tend to be not useful in security analysis."
Source: [criblio quick-start `cloudtrail.md`](https://github.com/amiracle/quick-start-cribl/blob/main/docs/steps/cloudtrail.md) — vendor-adjacent GitHub, `vendor-blog`.

Reported reduction: **35–40% licence reduction** on CloudTrail when combined with other
optimizations. **Flagged: blog only** —
[leocybsec.com](https://leocybsec.com/how-our-customers-recovered-50-of-their-splunk-cost-part-2-aws-cloudtrail/).
Treat the number as directional, not a guarantee.

**The counter-principle that matures the practice:** every dropped category is a detection
you can no longer write. `DescribeInstances` / `ListBuckets` bursts from one principal are a
real reconnaissance signal. The mature move is *route*, not *drop* — read-only events go to
cheap object storage, write events go to the SIEM. Dropping is only safe when you have the
archive.

---

### T-02 — CloudTrail Data Events: the cost explosion, and the self-logging recursion

**Naive:** tick "Data events → All S3 buckets". **Mature:** enable data events per-resource
with advanced event selectors, and *always exclude the trail's own bucket*.

The recursion is the classic: the trail writes objects into its own S3 bucket; those writes
are themselves S3 data events; which the trail logs; which writes more objects. AWS documents
the exclusion explicitly:

> "You can include or exclude logging for specific resources by adding a filter on the
> `resources.ARN` field. For example, if you were logging S3 data events, you could exclude
> logging for the S3 bucket for your trail."

Source (primary): [Filtering data events by using advanced event selectors](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/filtering-data-events.html)

Concrete config — log write-only S3 object events, excluding the trail bucket:

```
{ "Field": "eventCategory", "Equals": ["Data"] },
{ "Field": "resources.type", "Equals": ["AWS::S3::Object"] },
{ "Field": "readOnly",  "Equals": ["false"] },
{ "Field": "resources.ARN", "NotStartsWith": ["arn:aws:s3:::<trail-bucket>/"] }
```

Two further primary facts from the same page worth knowing before you tune:
- `readOnly` is a first-class selector field — `"false"` gives you write-only data events,
  the single highest-value/lowest-volume slice.
- **DESELECT operators (`NotEquals`/`NotStartsWith`/`NotEndsWith`) are AND'd; SELECT
  operators are OR'd; the two groups are AND'd.** Getting this backwards is why people build
  a selector that "should" exclude something and it still flows.
- Selectors **do not support wildcards** (`*`) — use `StartsWith`/`EndsWith`.
- A trail uses *either* basic *or* advanced selectors: **"If you apply advanced event
  selectors to a trail, any existing basic event selectors are overwritten."** That is a
  silent-failure-adjacent trap in itself.

---

### T-03 — Azure: `NonInteractiveUserSignInLogs` and ingestion-time transformation

**Naive:** tick `allLogs` on the Entra diagnostic setting and absorb the bill.
`NonInteractiveUserSignInLogs` — token refreshes, client app re-auth, background sync — is
routinely the largest Entra category by an order of magnitude, and each row is low-signal in
isolation.

**Mature:** filter *before* the data becomes billable payload, using a Data Collection Rule
transformation (`transformKql`). The key economic fact, from Microsoft's own docs, is that
the transform runs **in the Azure Monitor pipeline before ingestion is charged**:

Sources (primary): [Custom data ingestion and transformation in Microsoft Sentinel](https://learn.microsoft.com/en-us/azure/sentinel/data-transformation) ·
[Reduce costs for Microsoft Sentinel](https://learn.microsoft.com/mt-mt/azure/sentinel/billing-reduce-costs)

Three tiers of control, cheapest first:
1. **Don't emit it** — leave the category unticked on the diagnostic setting.
2. **Workspace transformation DCR** — `source | where ...` to drop rows, or `project-away`
   to drop columns, on a table you don't otherwise control. Applies to all traffic into that
   table.
3. **Auxiliary / Basic logs tier** — keep the volume for hunting and retrospective search but
   off the Analytics (Sentinel-billed) tier.

**Flagged: blog** for the tiering walkthroughs —
[adamtheautomator](https://adamtheautomator.com/reduce-microsoft-sentinel-ingestion-costs-smarter/),
[charbelnemnom on Auxiliary Logs transformations](https://charbelnemnom.com/auxiliary-logs-transformations-in-sentinel/).

**The trap:** a `project-away` in a workspace transformation DCR is invisible to the analyst
writing a detection three months later. Column-level drops silently break rules. Row-level
drops are safer and auditable; prefer them.

---

### T-04 — GCP Data Access log cost control

The primary facts, quoted from Google's Cloud Audit Logs doc:

> "Except for BigQuery, Data Access audit logs are disabled by default because they can
> generate large volumes of data."

> "To record Data Access audit logs for Google Cloud services other than BigQuery, you must
> explicitly enable them."

> "Enabling these logs might result in your Google Cloud project being charged for additional
> log usage."

> "Admin Activity audit logs are always written; you can't configure, exclude, or disable
> them. Even if you disable the Cloud Logging API, Admin Activity audit logs are still
> generated."

Source (primary): [Cloud Audit Logs overview](https://docs.cloud.google.com/logging/docs/audit)

**Naive:** set `DATA_READ` + `DATA_WRITE` + `ADMIN_READ` on `allServices` at the org level
because "we want full coverage". On a large estate with GCS and BigQuery this is
catastrophic — `storage.objects.get` on a data-lake bucket is a per-object log line.

**Mature, in order:**
1. `DATA_WRITE` and `ADMIN_READ` broadly; `DATA_READ` only on services where read access is
   the threat model (IAM, Secret Manager, KMS, sensitive GCS buckets) — never `allServices`.
2. `exemptedMembers` on the IAM policy to silence known high-volume service accounts
   (pipeline SAs reading the same bucket a million times a day).
3. A log **exclusion filter** on the `_Default` sink for the residual noise.

Note the ordering matters economically: exclusion filters on `_Default` stop *storage* charges
but the log has already been generated. `exemptedMembers` and per-service enablement stop it
earlier. Prefer the earlier control.

**Corollary for a SIEM vendor:** because Admin Activity is always-on and free, and Data Access
is off-and-expensive, a customer who says "we have audit logging enabled" almost always means
Admin Activity only. Confirm which, before promising a detection that needs `DATA_READ`.

---

### T-05 — Compression and batching: the per-request charge is the hidden term

**Naive:** one record per event, uncompressed, real-time. **Mature:** batch to the billing
unit boundary and compress before the wire.

The billing units that punish small records (all primary):

| Service | Unit | Effect on 1 KB log lines |
|---|---|---|
| Amazon Data Firehose | "billed per GB ingested in **5KB increments** (a 3KB record is billed as 5KB, a 12KB record is billed as 15KB)" — [Firehose pricing](https://aws.amazon.com/firehose/pricing/) | 5× overcharge |
| Kinesis Data Streams | PUT payload unit = **25 KB**, rounded up | up to 25× overcharge |
| Amazon SQS | billed **per request**, batch of up to 10 messages = 1 request | 10× reduction available for free |
| Amazon S3 | billed **per PUT** | many small objects ≫ few large ones |

**Flagged: blog** for the 25 KB commentary —
[HashedIn, Definitive Guide to Optimize Kinesis Costs](https://medium.com/@hashedin/definitive-guide-to-optimize-kinesis-costs-b8b480991e44).
The 5 KB Firehose increment is primary and quoted above.

**The trade:** batching adds latency equal to the flush interval. For security telemetry the
honest position is that **detection latency is dominated by the cloud provider's own delivery
SLA, not by your batch window.** CloudTrail is documented at up to ~15 minutes to S3; VPC Flow
Logs aggregate over 1 or 10 minutes. A 60-second collector batch window is free latency. Do
not pay 5× on record rounding to save a second that CloudTrail is already spending fifteen
minutes of.

**Compression:** JSON audit logs compress extremely well because the field names repeat on
every record — 8–15× with gzip is typical for CloudTrail/Entra-shaped JSON. `zstd` gets
similar ratios at materially lower CPU. **Flagged: unverified** — the ratio range is
practitioner rule-of-thumb, not a cited benchmark. Measure on your own corpus. What *is*
primary: Firehose bills you on the **ingested** (pre-compression) bytes, so compressing at the
Firehose destination saves storage but not ingestion — compress *before* a per-GB-ingested
boundary, not after it.

---

### T-06 — Dead-letter handling: quarantine, never drop; redrive deliberately

**Naive:** a parse failure throws, the consumer catches, logs a warning nobody reads, and
`continue`s. The event is gone with no record that it existed.

**Mature:**
1. **Every unparseable message goes somewhere durable** — a quarantine bucket or DLQ with
   the raw payload and the failure reason. "Never silently drop" is the single principle that
   separates a pipeline you can audit from one you can only apologise for.
2. **`maxReceiveCount` on a redrive policy is the retry budget.** AWS: each receive increments
   a counter; past `maxReceiveCount` the message moves to the DLQ. Too low and transient
   failures get quarantined; too high and a genuine poison message burns consumer capacity
   for minutes. 3–5 is the common landing zone.
3. **Alarm on DLQ depth, not on DLQ existence.** An unmonitored DLQ is a silent failure
   (see SF entries) — the pipeline looks healthy because the main queue drains perfectly.
4. **Redrive is an operator action, not an automation.** Replaying a poison message into the
   same unfixed consumer just re-poisons it.

**Ordered streams are the sharp edge:** in an SQS FIFO queue, within one `MessageGroupId`
messages deliver strictly in order with one batch in flight — so a single failing message
blocks **every subsequent message in that group**, indefinitely. AWS: "To keep your FIFO queue
from getting blocked by a message, make sure that your application correctly handles message
processing." The same shape applies to a Kinesis shard and to an Event Hubs partition: the
checkpoint cannot advance past a record the consumer will not accept.

Sources: [Troubleshoot Amazon SQS dead-letter queue and DLQ redrive issues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/troubleshooting-dlq-redrive.html) (primary) ·
[Amazon SQS announces support for FIFO dead-letter queue redrive](https://aws.amazon.com/about-aws/whats-new/2023/11/amazon-sqs-fifo-dead-letter-queue-redrive/) (primary) ·
FIFO blocking behaviour walkthrough **flagged: blog** — [rahulpnath.com](https://www.rahulpnath.com/blog/amazon-sqs-fifo-error-handling-dotnet).

**Do not use a FIFO queue for log ingestion.** Ordering is not a requirement for security
telemetry — you sort by timestamp at query time — and FIFO buys you head-of-line blocking and
(see SF-**) incompatibility with S3 event notifications for nothing.

---

### T-07 — Replay and backfill: retention is the hard bound, and it is shorter than you think

After any outage the only question that matters is *how far back can we go*. The answer is
set by the transport you chose, months earlier, usually by default.

| Transport | Default retention | Maximum | Replay mechanism |
|---|---|---|---|
| Amazon SQS | **4 days** | **14 days** | none — consume or lose |
| Kinesis Data Streams | **24 hours** | **365 days** (8760 h) | shard iterator by timestamp |
| Google Pub/Sub subscription | **7 days** | 7 days (subscription) | `seek` |
| Google Pub/Sub topic retention | off | **31 days** | `seek` to any subscription on the topic |
| Azure Event Hubs Standard | 1 day | **7 days** | offset/timestamp within retention |
| Azure Event Hubs Premium/Dedicated | — | **90 days** | as above |
| Amazon S3 / GCS / Blob | **unbounded** (lifecycle-policy bound) | unbounded | re-list and re-read |

Sources: [Change the data retention period — Kinesis Data Streams](https://docs.aws.amazon.com/streams/latest/dev/kinesis-extended-retention.html) (primary) ·
[Pub/Sub subscription properties](https://docs.cloud.google.com/pubsub/docs/subscription-properties) (primary) ·
[Pub/Sub extended message storage announcement](https://cloud.google.com/blog/products/data-analytics/pubsub-launches-extended-message-storage-for-event-sourcing) (primary) ·
[Event Hubs FAQ](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-faq) (primary).

**The design conclusion this forces:** *the queue is not the system of record — the bucket is.*
The mature architecture keeps the object store as the durable backstop and treats
SQS/Pub-Sub/Event-Hubs purely as a **notification** channel. Then a 3-week outage is a
re-list of an S3 prefix, not a data-loss incident. If your only copy is in a queue, your
maximum tolerable outage is 4 days by default and you probably never chose that number.

**Second-order bound:** even with S3 as backstop, your *destination's* retention caps the
replay. Replaying 60 days into a platform with 7-day storage retention produces events that
are ingested and immediately aged out. Check both ends before promising a backfill.

---

### T-08 — Schema drift: absorb new fields, never fail on them, and know where they went

Cloud providers add fields to audit events without notice and without a version bump. A
pipeline that validates strictly against a known schema breaks on a Tuesday for no reason
attributable to any change you made.

**Naive:** strict schema; unknown field → parse error → event dropped (or worse, silently
`continue`d — see T-06).

**Mature — three layers:**
1. **A catch-all for unmapped fields.** Parse into a normalized core schema, and put
   everything you did not map into a single generic container (`ext`, `labels`,
   `unmapped.*`). The event is never rejected, and the new field is queryable the day it
   appears, before anyone writes a mapping for it.
2. **Bound the catch-all.** This is where naive implementations create a *new* silent failure.
   Elasticsearch's default is **1000 fields per index**
   (`index.mapping.total_fields.limit`, "The default value is `1000`"), and the modern
   behaviour when you exceed it is *silent*: with
   `index.mapping.total_fields.ignore_dynamic_beyond_limit` set to `true`,
   > "the index request will not fail. Instead, fields that would exceed the limit are not
   > added to the mapping, similar to `dynamic: false`. The fields that were not added to the
   > mapping will be added to the `_ignored` field."

   Source (primary): [Mapping limit settings](https://www.elastic.co/docs/reference/elasticsearch/index-settings/mapping-limit).
   So: **an uncapped dynamic catch-all does not error — it starts dropping fields and tells
   you only via `_ignored`.** Monitor `_ignored`. This is a genuine silent failure hiding
   inside the recommended fix for schema drift.
3. **A promotion path.** New field appears in the catch-all → someone notices → it gets an
   explicit mapping in the normalized schema → parsers are versioned and *reprocessing is
   possible from the object-store backstop*. Without the backstop (T-07) you can only fix
   forward, and every event before the fix is permanently unmapped.

Recommended defaults: `dynamic: false` (index the known fields, keep the rest in `_source`
and queryable via the catch-all) over `dynamic: strict` (rejects) or `dynamic: true`
(explodes). **Flagged: blog** for the mapping-explosion remediation walkthrough —
[SOC Prime](https://socprime.com/blog/understanding-index-mapping-total_fields-limit-in-opensearch-elasticsearch/).

---

### T-09 — Multi-region: collect in-region, aggregate before you cross a boundary

**Naive:** one collector in `us-east-1` polling S3 buckets and SQS queues in fourteen regions.
Every byte crosses a region boundary uncompressed, at inter-region transfer rates, and every
poll pays a cross-region round trip in latency.

**Mature:**
- **Put the reader in the same region as the bucket/hub.** Same-region S3→EC2 traffic is not
  charged for data transfer; cross-region is.
- **If a single global collector is a hard requirement, compress and aggregate first** —
  a regional Firehose/Lambda/collector that batches and gzips before the cross-region hop
  turns a 10× bill into a 1× bill.
- **Consolidate at the source where the provider lets you.** An AWS Organizations
  organization trail writes all accounts to one bucket in one region — one queue, one reader,
  no cross-account fan-out. GCP org-level aggregated sinks with `include_children` do the
  same. Azure is the outlier: diagnostic settings are per-resource and per-subscription, which
  is exactly why the Event Hub policy problem in `EXTERNAL-LANDSCAPE.md` matters.
- **Watch the regional-service trap:** GuardDuty, Security Hub, Config, VPC Flow Logs and
  CloudWatch Logs are per-region. A collector configured "once" covers one region and the
  other 16 are silently uncovered — see the SF entries.

**Flagged: unverified** — specific per-GB inter-region transfer rates change; check the live
pricing page rather than quoting a number from a document.

---

### T-10 — Ingest-time normalization as the differentiator (and its honest cost)

The industry is genuinely split, and both sides are defensible:

- **Schema-on-read** (Splunk's classic model, Sentinel's ASIM query-time parsers): store raw,
  interpret at query time. Flexible, no reprocessing when a parser changes, but every query
  pays the parsing cost and correlation across sources is only as good as the analyst's KQL.
- **Ingest-time normalization** (Elastic ECS, Chronicle UDM, Panther, Abstract's ACS):
  normalize once, store normalized. Microsoft's own doc states the trade cleanly:
  > "Ingest time parsing is less flexible and parsers are harder to develop, but since the
  > data is stored in a normalized format, offers better performance."

  Sources (primary): [Normalization and ASIM](https://learn.microsoft.com/en-us/azure/sentinel/normalization) ·
  [Ingest time normalization](https://learn.microsoft.com/en-us/azure/sentinel/normalization-ingest-time)

**Why it is a differentiator and not just a preference:** a detection written against a
normalized field works on every source that maps to it, on the day a new source is onboarded,
with no rule change. A detection written against `src_ip` works on one vendor. Sumo Logic and
Securosis both make the same argument from the analyst-productivity side
([Sumo Logic](https://www.sumologic.com/blog/whats-going-on-normalization-cloud-siem),
[Securosis](https://securosis.com/blog/understanding-and-selecting-siem-lm-aggregation-normalization-and-enrichmen/) — **flagged: vendor-blog / blog**).

**The honest cost, which vendors under-state:** ingest-time normalization means **a parser bug
is baked into stored data.** Fixing it requires reprocessing, which requires the raw payload
to still exist (T-07) and the platform to support replay. The mature implementation therefore
*always keeps the raw event alongside the normalized one* — that is what makes ingest-time
normalization survivable rather than a one-way door.

The dissenting voice is worth reading before committing: Alex Teixeira's
["Get over SIEM event normalization"](https://ateixei.medium.com/get-over-siem-event-normalization-595fc36559b4)
argues normalization loses vendor-specific fidelity that detections actually need
(**flagged: blog**). The synthesis both sides can live with is the layered one: **parse →
normalize → enrich**, keeping raw at every stage, normalizing the correlation-critical fields
only, and letting everything else live in the catch-all of T-08.

---

### T-11 — Route to tiers; the reduction number is not the goal

"Reduce your SIEM volume 30–50%" is the standard vendor pitch and it is achievable — but
reduction measured as *deletion* is a liability, and reduction measured as *routing* is not.

- **Tier 1 (SIEM, expensive):** write/mutate events, authentication outcomes, anything a
  detection reads today.
- **Tier 2 (cheap searchable — Basic/Auxiliary logs, cold storage):** high-volume read events
  you need for investigation but not for real-time detection.
- **Tier 3 (object store, compliance):** everything, compressed, at storage cost, for the
  retention period the auditor asked for.

**The failure mode to design against, explicitly:** a detection stops firing because a field
it depends on was dropped by an ingest-time filter, and **nothing alerts on a rule that
returns zero.** A rule that fired 200 times a week and now fires zero times looks identical to
a quiet week. Mature platforms track per-rule fire-rate as a health metric and alarm on the
*absence* of expected volume. This is the same class of problem as the entire Part 1 catalogue
— the green surface lies — and it is the one most likely to be self-inflicted by tuning.

**Before you drop a category, run the query:** which existing detections reference a field
that only this category populates? If you cannot answer that mechanically, you are not ready
to filter.

<!-- P2END -->

---
