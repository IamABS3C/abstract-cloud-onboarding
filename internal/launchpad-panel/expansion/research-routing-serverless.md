# Routing, fan-out & serverless paths — Launchpad expansion research

Researcher: integrations/cloud-architecture panel. Date: 2026-07-28.
**Scope = everything beyond direct S3→SQS.** Deliberately *does not* restate what
[`data/architecture-advisor.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/data/architecture-advisor.json)
already covers (SNS fan-out, EventBridge rules + input transformer, DLQ two-layer split, replay,
KMS producer key policy, the filtering-semantics table). Everything below is **new or a correction**,
written to lift mechanically into that file: pattern blocks use its vocabulary
(`when`/`pros`/`cons`/`costNotes`/`failureModes`/`verdict`), quotas its `confidence` convention.
AWS-primary-doc verified unless tagged `verify:`. Abstract-side invariants assumed unchanged
(one config == one queue; `sqs_url` the only selector; parser never sees the key; `dataformat` =
`json|nd|parquet|conj`, no csv, single-valued).

---

## 1. Master decision table

Ordered by how often it is the right answer. "Over-engineering when" is the column that matters.

| # | Path | Right when | **Over-engineering when — do this instead** | Verdict |
|---|---|---|---|---|
| 1 | Direct S3→SQS (existing pack) | Objects already land in S3 | — (this is the floor) | best |
| 2 | **CW Logs → `cloudwatch_logs_api_role` (pull)** | Source is a CloudWatch log group | — check this *before* building any Firehose chain | best |
| 3 | SNS / EventBridge fan-out (existing pack) | 2+ consumers, or rich filters | One consumer + prefix-separable → direct | best/good |
| 4 | **CW Logs → subscription filter → Firehose → S3 → SQS** | Log group not readable by the pull role (cross-account, or volume too high to poll) | Pull path works → use #2. It is 5 resources vs 1 role | good |
| 5 | **Firehose aggregation (no dynamic partitioning)** | High-rate small events; per-object SQS cost dominates | < ~1 obj/s per source → direct S3→SQS is cheaper *and* lower latency | situational |
| 6 | **Firehose + dynamic partitioning** | One stream must feed **≥2 Abstract configurations**, split by a field inside the record | One source per stream → one static prefix. DP adds a 500-partition ceiling + `activePartitionExceeded` loss for nothing | situational |
| 7 | **Kinesis Data Streams native (`kinesis_role`)** | A KDS stream already exists and nobody wants S3 in the path | Stream exists only because *you* just built it → land in S3, keep replay + cold storage | situational |
| 8 | **Lambda format transformer (CSV→NDJSON)** | Producer emits a format `dataformat` cannot decode and cannot be changed | Producer can emit JSON/NDJSON → change the export. This is the *only* correct Lambda in the path | situational |
| 9 | EventBridge Pipes (existing pack) | Reshape between a **non-S3** stream and a queue | S3 is the source → the EB rule input transformer already does it | situational |
| 10 | **Cross-region replication for centralization** | Compliance forces a single-region archive and producers are multi-region | Abstract can run a config per region → deploy per region, skip CRR entirely | situational |
| 11 | Lambda re-router (existing pack) | Never | Route upstream declaratively | avoid |
| 12 | **SQS FIFO** | Never *for this* | Standard. **S3 cannot notify a FIFO queue at all** (§5) | avoid |
| 13 | **S3 Object Lambda** | Never *for this* | Transform on write, not on read (§4.8) | avoid |

---

## 2. CloudWatch Logs paths — the highest-value gap

CloudWatch Logs is the single most common "logs that are not in S3" shape, and the Launchpad
currently generates only the **pull** role. Two structurally different paths exist:

| | **Pull** — `cloudwatch_logs_api_role` | **Push** — subscription filter |
|---|---|---|
| Abstract side | Managed role family, `_cfn_cwlogs` generates it today | Terminates in S3 or SQS; Abstract sees only the end of the chain |
| AWS resources | 1 IAM role | subscription filter + CWL→destination role + Firehose stream + Firehose→S3 role + bucket notification + queue |
| Latency | Poll interval | Firehose buffer (60–900 s) |
| Cross-account | Role is in the log-group account | Supported via CWL destinations |
| Failure sink | Abstract execution logs | See §6 — three of the four hops have no DLQ |
| Cost | API calls | Firehose per-GB **billed per record rounded up to 5 KB** |

**Decision: try pull first** — 1 resource the Launchpad already emits vs 6 resources and 3 silent
failure modes. `verify:` the pull integration's cross-account and log-group-pattern support against
the live integration schema before promising it for an org estate.

### 2.1 Subscription-filter mechanics (verified)

- Destinations: **Kinesis Data Streams, Lambda, Amazon Data Firehose, OpenSearch Service** — *not*
  S3 or SQS directly. Something must land the data in S3.
- **Every record is base64-encoded and gzip-compressed** (gzip level 6 for the Firehose path).
- Decompressed payload is **not the log line** — it is this envelope:
  `{"owner","logGroup","logStream","subscriptionFilters","messageType","logEvents":[{"id","timestamp","message"}]}`.
  `messageType` may be `CONTROL_MESSAGE` (reachability probes) as well as `DATA_MESSAGE`.
- Throttled deliveries are retried for **24 hours, then dropped**. Mitigations AWS names:
  `distribution=random` on the filter (default is by log stream → hot shards), on-demand KDS capacity,
  and tightening the filter pattern. Watch the `DeliveryThrottling` metric.
- **Quota: 5 subscription filters per log group** (2 in il-central-1), **not adjustable**.

### 2.2 The decode trap — CW Logs → Firehose → S3 (**centrepiece**)

Left at defaults, the object landing in S3 is **concatenated gzip members**, each decompressing to a
**`logEvents[]` envelope JSON document**, with **no delimiter between documents**, and the real log
line buried in `logEvents[].message` as an **escaped string**. That is not `json` (multiple root
documents), not `nd` (no newlines), not `parquet`, not `conj`. **No Abstract parser can fix it — it
fails at the source decoder, exactly like the verified no-csv case.** Symptom is the pack's own
`zero-events-diagnosis` right-hand branch: *N messages consumed, 0 events*.

**The fix is Firehose configuration, not parser work:**

| Setting | Value | Why |
|---|---|---|
| Firehose compression | **OFF** | CWL already gzips at level 6; double-compressing is the classic own-goal |
| Decompression | **ON** | Unwraps the CWL gzip |
| **Message extraction** | **ON** | Strips `owner`/`logGroup`/`logStream` metadata and emits only `message` contents, **concatenated with a newline between them** → this is what makes `dataformat=nd` correct |
| `AppendDelimiterToRecordProcessor` | **ON** | Decompressed records carry no trailing newline; without it the last record of one batch fuses to the first of the next |
| `ErrorOutputPrefix` | outside the ingest prefix | See §6.2 |

**Necessary but NOT sufficient.** Message extraction emits the raw log line, newline-separated — so
`nd` only decodes if **the log line itself is JSON**. CloudTrail / WAF / Route 53 Resolver via CWL:
yes. Application, plaintext-syslog, or unstructured runtime logs: **no** — same decoder failure,
after all five settings are right. Confirm the line shape first; if it is not JSON, the path needs
the §4.4 transform regardless.

**Cost of message extraction:** `owner` (the AWS account ID), `logGroup`, and `logStream` are
*discarded*. In a multi-account estate that is the account attribution. Mitigation: dynamic
partitioning on those fields so the account lands in the S3 **key prefix** — but the Abstract parser
never sees the key, so that only helps queue-per-account routing, not in-band enrichment.
`verify:` whether the source log line itself carries the account (CloudTrail does; VPC flow logs
via CWL do not).

---

## 3. Firehose — aggregation and dynamic partitioning

| Fact | Value | Confidence |
|---|---|---|
| Buffer interval hints | 60–900 s | verified |
| Max record (pre-base64) | 1,000 KiB | verified |
| Retention if destination unavailable (DirectPut source) | 24 h | verified |
| **Pricing shape** | per record **rounded up to nearest 5 KB** — many tiny records cost far more than the same bytes in few records | verified |
| Dynamic partitioning: active partitions/stream | **500 default**, increasable to **2,500**; beyond that → error prefix | verified |
| DP: throughput per active partition | 1 GB/s | verified |
| DP: zero-buffering | **not available** | verified |
| DP: end-to-end delay | up to **1.5×** the configured buffer hint (multi-stage internal buffering) | verified |
| DP key extraction | inline JQ (`partitionKeyFromQuery`) or Lambda (`partitionKeyFromLambda`) | verified |
| Direct PUT per-stream quota | 500k rec/s, 2k req/s, 5 MiB/s (us-east-1/us-west-2/eu-west-1); 100k / 1k / 1 MiB/s elsewhere; auto-raised under throttling | verified |

**Where DP earns its keep:** it is the only managed way to turn *one* stream into *N*
prefix-separated sources — queue-per-source without a Lambda router. Prefix expression
`…/source=!{partitionKeyFromQuery:src}/`, then one native S3 QueueConfiguration per `source=` prefix.

**Where it is over-engineering:** a single-source stream — a 500-partition ceiling, a 1.5× latency
multiplier and a new silent-loss mode, in exchange for a folder name.

**Trap — high-cardinality keys.** Partitioning on `logStream`, `instanceId`, or a minute-resolution
timestamp blows past 500 active partitions; overflow records go to `ErrorOutputPrefix` with
`error-output-type = activePartitionExceeded` and **never reach the queue**. Partition only on the
field that selects the Abstract configuration.

---

## 4. New pattern blocks (advisor-JSON shape)

### 4.1 `cwlogs-firehose-s3` — verdict **good**
- **when**: A CloudWatch log group must reach Abstract and the pull role can't be used (cross-account without a destination role, or poll rate insufficient). Also the standard landing pattern for WAF and Route 53 Resolver query logs.
- **pros**: near-real-time; batches thousands of events into few objects, collapsing SQS request volume; lands in S3 so replay + cold storage are preserved; filter pattern drops noise before it is billed.
- **cons**: 6 AWS resources and 2 service roles; 60–900 s buffer latency; 5-KB-rounded per-record billing punishes chatty logs; **message extraction discards account/log-group attribution**; 5 subscription filters per log group.
- **failureModes**: default config produces an undecodable object (§2.2); Firehose compression left ON double-gzips; missing `AppendDelimiterToRecordProcessor` fuses records across batches; `CONTROL_MESSAGE` records reach the parser when extraction is off; throttling silently drops after 24 h; `ErrorOutputPrefix` defaults into the same bucket and can be picked up by a broad notification filter (§6.2).
- **costNotes**: Firehose ingest per GB with the 5-KB record rounding, plus S3 PUT, plus SQS. Cheaper than per-event notification above roughly a few hundred events/s; more expensive below it. `verify:` current pricing before quoting.

### 4.2 `kinesis-native` — verdict **situational**
- **when**: a KDS stream already exists (typically already fed by a subscription filter or an app) and adding S3 to the path is unwanted. Uses the verified `kinesis_role` family; `_cfn_kinesis` already generates the role.
- **pros**: no S3, no SQS, no notification configuration — the whole upstream routing problem disappears; sub-second; retention is the replay window (24 h default, up to **365 days**).
- **cons**: **no DLQ concept at all** — a poison record is skipped or the shard stalls; replay is time-window only, not per-message; per-shard read is shared (2 MB/s or 5 `GetRecords`/s) so Abstract competes with every other consumer unless it uses enhanced fan-out (`verify:` whether the Abstract integration registers an EFO consumer); no cold-storage copy; **CW-Logs-sourced records are still base64+gzip+`logEvents[]`** — the §2.2 decode problem does not go away, it just moves.
- **failureModes**: iterator age climbing is the *only* backpressure signal; a second consumer registered on the same shard halves available read throughput; retention lapse = permanent loss with no DLQ to inspect.
- **quotas**: see §8 — plus on-demand starts at 4 MB/s write / 8 MB/s read, scaling to 200 MB/s (10 GB/s in us-east-1/us-west-2/eu-west-1); record payload ≤ 10 MiB.

### 4.3 `firehose-dynamic-partitioning` — verdict **situational** (see §3) — right only when one stream must fan out to ≥2 Abstract configurations

### 4.4 `lambda-format-transformer` — verdict **situational** (the one legitimate Lambda)
- **when**: the producer emits a format `dataformat` cannot decode — canonically **gzipped CSV**
  (Cisco Umbrella DNS is the live example) — and the export format cannot be changed.
- **Why this is not the rejected `lambda-rerouter`**: the router reimplements routing that S3/SNS/EventBridge do declaratively. **No AWS service converts CSV to NDJSON.** There is no declarative alternative, so owning code is the correct call, not the lazy one.
- **shape**: notification on `raw/` → Lambda → write NDJSON to `normalized/` in the **same bucket** → a *second* notification scoped to `normalized/` feeds the Abstract queue. Abstract never sees `raw/`.
- **failureModes**:
  - **Self-trigger recursion** — AWS documents this explicitly: a function that writes to the bucket that triggers it invokes itself. Mitigation (AWS's own wording): *use two buckets, or scope the trigger to the incoming prefix only.* Scope both notifications.
  - Notification attached to `raw/` instead of `normalized/` → Abstract gets the CSV anyway.
  - `raw/` and `normalized/` overlapping on prefix **and** suffix → the whole bucket notification config is rejected (existing `overlap-semantics` gotcha).
  - Large object + memory-resident transform → timeout; stream the object.
  - Lambda failure has **no DLQ on the S3→Lambda hop** (async invoke: retry then on-failure destination). Prefer S3→SQS→Lambda ESM if you need redrive.
- **ESM facts if you use SQS→Lambda (verified)**: default batch 10, batching window ≤ 5 min; partial success requires `ReportBatchItemFailures` or the whole batch re-appears after the visibility timeout; provisioned mode 2–200 min / 2–2,000 max pollers, ~1 MB/s each. `verify:` whether an SQS ESM supports an on-failure destination — the documented sink is the batch returning to the queue and redriving to the queue's own DLQ.
- **costNotes**: invocation + duration per object; trivial for hourly exports, material for per-second objects (at which point aggregate with Firehose first, then transform once).

### 4.5 `cwlogs-subscription-lambda` — verdict **avoid unless transforming**
Lambda as a subscription-filter destination puts a function in the permanent hot path with no S3
copy and no queue. Use it only when it is doing the §4.4 job and writing to S3.

### 4.6 `crr-centralization` — verdict **situational**, **gated on one unverified fact**
- **when**: compliance requires a single-region archive and producers are multi-region. Abstract's
  bucket-and-queue-same-region requirement means the alternative is one deployment per region.
- **`verify:` (go/no-go, must be settled empirically before this pattern ships)** — does an object
  arriving in the **destination** bucket by replication fire `s3:ObjectCreated:*` there? The AWS
  event-type table lists `ObjectCreated:{Put,Post,Copy,CompleteMultipartUpload}` and a separate
  `s3:Replication:*` family that is **only for replication metrics/RTC monitoring, not for replica
  arrival**. Community answers (AWS re:Post) say `ObjectCreated:Put` fires; AWS docs do not state it.
  **3-minute test:** replicate one probe object, read the queue, record the exact `eventName`.
- **verified constraints**: replicas are **not re-replicated** (bucket A→B→C silently stops at B;
  Batch Replication is required); lifecycle actions and bucket subresources (including the
  notification configuration) are not replicated; SSE-KMS objects replicate but the destination-side
  role still needs `kms:Decrypt` on the destination key.
- **cons**: replication latency is not bounded without S3 RTC (15-min SLA, extra cost); doubles
  storage; a replication rule change is invisible to the ingest path until events stop.
- **Over-engineering check**: if Abstract can simply run one configuration per region, CRR is pure
  added cost and a second silent failure surface. Prefer per-region deployment.

### 4.7 `sqs-fifo` — verdict **avoid** (new, and stronger than "unnecessary")
See §5 — it is not a preference, it is unsupported.

### 4.8 `s3-object-lambda` — verdict **avoid** (deliberately not researched further)
Object Lambda transforms on **read**, via an Object Lambda Access Point. Abstract receives only
bucket + key and GETs that bucket name; routing through an access point requires someone to inject
synthetic envelopes naming the OLAP — at which point you already own code, and transform-on-write
(§4.4) is strictly simpler. No further evaluation warranted.

### 4.9 `eventbridge-pipes` — **correction to the existing block**
The existing entry says sources are "SQS, Kinesis, DynamoDB Streams, MSK, and Amazon MQ (verify
current list)". **Verified and now complete**: DynamoDB stream, Kinesis stream, Amazon MQ broker,
Amazon MSK stream, SQS queue, **Apache Kafka stream** (self-managed, Confluent, CloudKarafka,
Redpanda). **S3 is still not a source** — the block's core judgement stands; drop the `verify:` tag
and add Kafka.

---

## 5. SQS FIFO vs standard — settled by AWS, not by preference

| | Standard | FIFO |
|---|---|---|
| S3 event notification destination | **Yes** | **No — not supported** (AWS doc, explicit) |
| SNS as S3 notification destination | Standard SNS only | **SNS FIFO not allowed** |
| Only route S3 events into FIFO | — | via **EventBridge** rule → FIFO target |
| Throughput | "very high, nearly unlimited" API calls/s | request-rate-limited; high-throughput mode + batching to raise it |
| Ordering value here | none | none — each message is an independent pointer to an immutable object; ordering guarantees nothing about event-time ordering *inside* the objects |

**Verdict: standard, always.** The EventBridge→FIFO workaround buys ordering that is meaningless for
object pointers while putting a throughput ceiling in front of security telemetry. `verify:` whether
an Abstract configuration accepts a `.fifo` URL at all — the question should not arise.

**Correction to the existing pack:** S3 Event Notifications are **at-least-once and unordered**, and
AWS documents that its retry mechanism can produce duplicates. The pack's replay `caution` ("confirm
platform-side duplicate handling") applies to steady state too, not only to replays.

---

## 6. Failure sinks per hop — four mechanisms, three are not DLQs

The existing pack covers consumer-side redrive DLQs and delivery-side EB/SNS DLQs. Every new hop
above uses a *different* mechanism:

| Hop | Failure sink | Alarms on | Silent-loss risk |
|---|---|---|---|
| CW Logs → destination | **None.** Retry 24 h, then drop | `DeliveryThrottling` (CWL) | **High** — no artifact survives |
| Firehose → S3 | **`ErrorOutputPrefix` in the same bucket** (`processing-failed`, `format-conversion-failed`, `activePartitionExceeded`, …) | Firehose `DeliveryToS3.Success` < 1 | Medium — data survives, in the wrong shape and place |
| Firehose (destination down) | 24 h internal retention (DirectPut) | `DeliveryToS3.DataFreshness` | High past 24 h |
| KDS → consumer | **None.** Retention window only | `GetRecords.IteratorAgeMilliseconds` | High past retention |
| S3 → Lambda (async) | Retry ×2 then on-failure destination | Lambda `Errors`, `DeadLetterErrors` | Medium |
| SQS → Lambda (ESM) | Batch returns to the queue → queue redrive DLQ | `ApproximateAgeOfOldestMessage`, DLQ depth | Low (with `ReportBatchItemFailures`) |
| SQS → Abstract | Redrive DLQ (existing pack) | DLQ depth | Low |

### 6.1 Backpressure signal per path
`ApproximateAgeOfOldestMessage` (SQS) · `GetRecords.IteratorAgeMilliseconds` (KDS) ·
`DeliveryToS3.DataFreshness` + `ThrottledRecords` (Firehose) · `DeliveryThrottling` (CWL).
**Alarm on the oldest-item metric on every path** — the only signal that catches a stalled consumer
before the retention clock silently discards the backlog.

### 6.2 New gotcha — Firehose error output poisons the ingest queue
`ErrorOutputPrefix` **defaults into the same bucket**: with no `Prefix` expressions it evaluates to
`<prefix><error-output-type>/yyyy/MM/DDD/HH/`. If the Abstract notification filter is broad (empty
or shared prefix), those failed-record objects — a different shape, wrapped in Firehose error
metadata — are delivered to the ingest queue and fail to decode. **Rule:** put `ErrorOutputPrefix`
under a prefix no Abstract notification matches, or a separate bucket via `S3BackupConfiguration`.
Related constraints (verified): if `Prefix` contains expressions, `ErrorOutputPrefix` **must** be
set and **must** contain `!{firehose:error-output-type}`; `Prefix` may not contain it; DP namespaces
cannot be used in `ErrorOutputPrefix`; both cap at 512 evaluated characters.

---

## 7. Cost shape — ordinal, not dollars

All $ figures `verify:` against current pricing pages. What is stable is the **shape**:

| Path | Scales with | Cheapest at | Punished by |
|---|---|---|---|
| Direct S3→SQS | objects (SQS requests) | any volume, few large objects | many tiny objects |
| SNS fan-out | + publishes | 2+ consumers | high object rate × consumers |
| EventBridge | + per-64 KB event chunk | rich filtering / contested bucket | very high object rate |
| Firehose | **GB ingested, per record rounded up to 5 KB** | high-rate small events | chatty sub-5-KB records (a 200-byte record bills as 5 KB — a 25× multiplier) |
| Firehose + DP | + partition count | one stream → many configs | high-cardinality keys |
| KDS provisioned | shard-hours (+EFO) | steady predictable rate | idle streams, bursty peaks |
| KDS on-demand | GB in/out | bursty/unknown rate | sustained high volume |
| Lambda transformer | invocations × duration | few large objects | per-second small objects |
| CRR | replicated GB + requests (+RTC) | never, for ingest alone | everything |

**Largest avoidable cost here**: the Firehose 5-KB record rounding on an unfiltered CloudWatch
subscription. Filter in the subscription-filter pattern, before the bytes are billed.

---

## 8. Quota rows for `architecture-advisor.json` (`quotas[]` format)

| id | scope | limit | value | adjustable | confidence |
|---|---|---|---|---|---|
| `cwl-subscription-filters-per-log-group` | CloudWatch Logs | Subscription filters per log group | **5** (il-central-1: 2) | no | verified |
| `cwl-subscription-retry-window` | CloudWatch Logs | Throttled-delivery retry before drop | 24 h | no | verified |
| `firehose-buffer-interval` | Firehose | Buffer interval hint range | 60–900 s | no | verified |
| `firehose-dp-active-partitions` | Firehose | Active partitions per stream | 500 default → 2,500 on request | yes | verified |
| `firehose-record-size` | Firehose | Max record before base64 | 1,000 KiB | no | verified |
| `firehose-billing-rounding` | Firehose | Per-record billing rounding | nearest 5 KB | no | verified |
| `kds-shard-write` | Kinesis | Per-shard write | 1 MB/s **or** 1,000 rec/s | no | verified |
| `kds-shard-read` | Kinesis | Per-shard read | 2 MB/s **or** 5 `GetRecords`/s, ≤10 MB / 10,000 rec per call | no | verified |
| `kds-retention` | Kinesis | Retention range | 24 h – 8,760 h (365 d) | yes | verified |
| `kds-efo-consumers` | Kinesis | Registered EFO consumers per stream | 20 (50 with On-demand Advantage) | no | verified |
| `sqs-fifo-not-s3-destination` | S3/SQS | FIFO queue as S3 notification destination | **unsupported** (EventBridge required) | no | verified |
| `eventbridge-pipes-sources` | EventBridge | Pipes sources | DynamoDB, Kinesis, MQ, MSK, SQS, Apache Kafka — **no S3** | no | verified |

**Correction to an existing row:** `sqs-message-size` is listed as **256 KB / verified**. AWS raised
the SQS maximum payload to **1 MiB (1,048,576 bytes)** in August 2025, standard *and* FIFO.

---

## 9. New `gotchas[]` entries

| id | severity | body (condensed) |
|---|---|---|
| `cwl-firehose-decode-trap` | **critical** | CW Logs → Firehose → S3 at defaults produces concatenated gzip members, each a `logEvents[]` envelope with no delimiter and the log line escaped inside `message`. Decodes as none of `json/nd/parquet/conj`. Fix in Firehose (decompression + message extraction + append-delimiter, Firehose compression OFF), never in the parser. |
| `firehose-error-prefix-in-ingest-bucket` | **critical** | `ErrorOutputPrefix` defaults into the same bucket; a broad notification filter delivers failed-record objects into the Abstract queue where they cannot decode. Isolate the prefix or use `S3BackupConfiguration`. |
| `sqs-fifo-unsupported` | **critical** | S3 cannot notify a FIFO queue, and SNS FIFO is not a valid S3 destination. Standard is the only supported choice; FIFO ordering guarantees nothing about event ordering inside objects. |
| `dp-active-partition-overflow` | warn | >500 active partitions → records diverted to `ErrorOutputPrefix` (`activePartitionExceeded`) and never queued. Partition only on the field that selects the configuration. |
| `cwl-metadata-loss` | warn | Message extraction discards `owner`/`logGroup`/`logStream` — account attribution is lost unless the log line carries it. |
| `double-gzip` | warn | CWL already gzips at level 6; leaving Firehose compression on double-compresses. |
| `lambda-self-trigger-loop` | warn | A transformer writing to the bucket that triggers it re-invokes itself (AWS-documented). Two buckets, or scope both notifications to disjoint prefixes. |
| `kds-no-dlq` | warn | KDS has no dead-letter concept; retention is the only buffer and `IteratorAgeMilliseconds` the only signal. |
| `crr-no-chained-replication` | warn | Replicas are not re-replicated (A→B→C stops at B); Batch Replication required. Notification configs are not replicated either. |
| `s3-events-at-least-once` | info | S3 Event Notifications are at-least-once and unordered; AWS documents occasional duplicates from its retry mechanism. Duplicate handling is a steady-state concern, not only a replay concern. |

---

## 10. Generator coverage in `launchpad.py` — what exists vs what's missing

| Path | Generator today | Gap |
|---|---|---|
| direct / SNS / EventBridge multi-source | `_cfn_multisource` + `gen_tf("multisource")` + `gen_cli`/`gen_ansible`/`gen_gha` | none |
| `cloudwatch_logs_api_role` (**pull**) | `_cfn_cwlogs` | none — **promote it in the advisor as the CW Logs default** |
| `cloudwatch_metrics_api_role` | `_cfn_cwmetrics` | none |
| `kinesis_role` | `_cfn_kinesis` (role only) | no stream / EFO consumer / retention plumbing — acceptable, the stream pre-exists by definition |
| `sqs_role` | `_cfn_sqs` (role only) | none |
| `s3_export_role` (destination) | runtime-resolved | out of scope here |
| **CW Logs → Firehose → S3 chain** | **none** | subscription filter, CWL→Firehose role, Firehose stream (decompression + message extraction + delimiter + `ErrorOutputPrefix`), Firehose→S3 role, then hand off to `_cfn_multisource` for the queue |
| **Firehose dynamic partitioning** | none | `partitionKeyFromQuery` prefix expression + per-`source=` QueueConfigurations |
| **Lambda format transformer** | none | two-prefix notification wiring is the hard part, not the code |
| **CRR** | none | blocked on the §4.6 `verify:` |

**Highest-leverage generator to add**: `_cfn_cwlogs_firehose` — the only new chain with a critical,
silent, parser-unfixable failure mode; encoding the five correct Firehose settings in a template is
exactly the knowledge the Launchpad exists to carry.

---

## Sources

- [CloudWatch Logs — subscription filters (record format, destinations, 24 h retry, `distribution=random`)](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/SubscriptionFilters.html)
- [CloudWatch Logs quotas (5 subscription filters per log group)](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/cloudwatch_limits_cwl.html)
- [Firehose — send CloudWatch Logs to Firehose](https://docs.aws.amazon.com/firehose/latest/dev/writing-with-cloudwatch-logs.html) · [decompression](https://docs.aws.amazon.com/firehose/latest/dev/writing-with-cloudwatch-logs-decompression.html) · [message extraction](https://docs.aws.amazon.com/firehose/latest/dev/Message_extraction.html) · [AWS Big Data blog: deliver decompressed CloudWatch Logs](https://aws.amazon.com/blogs/big-data/deliver-decompressed-amazon-cloudwatch-logs-to-amazon-s3-and-splunk-using-amazon-data-firehose/) · [what's-new: message extraction, Feb 2024](https://aws.amazon.com/about-aws/whats-new/2024/02/amazon-data-firehose-message-extraction-cloudwatch-logs/)
- [Firehose quotas (buffer interval, record size, DirectPut limits, 5-KB billing rounding, 24 h retention)](https://docs.aws.amazon.com/firehose/latest/dev/limits.html)
- [Firehose dynamic partitioning](https://docs.aws.amazon.com/firehose/latest/dev/dynamic-partitioning.html) · [buffering & 500/2,500 active partitions](https://docs.aws.amazon.com/firehose/latest/dev/buffering.html) · [custom prefixes & `ErrorOutputPrefix`](https://docs.aws.amazon.com/firehose/latest/dev/s3-prefixes.html)
- [Kinesis Data Streams quotas and limits](https://docs.aws.amazon.com/streams/latest/dev/service-sizes-and-limits.html)
- [S3 — event notification types and destinations (FIFO unsupported, at-least-once/unordered, Lambda loop warning, same-region requirement)](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-how-to-event-types-and-destinations.html)
- [S3 — what is and isn't replicated (no chained replication, subresources not replicated)](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-what-is-isnot-replicated.html) · [re:Post — does replication trigger ObjectCreated (community, `verify:`)](https://repost.aws/questions/QUWy4DeorXSkOOm5otiBZPyg/does-s3-object-replication-trigger-objectcreated-event)
- [SQS message quotas (standard throughput, 1 MiB payload, retention, visibility)](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/quotas-messages.html) · [what's-new: SQS max payload 1 MiB, Aug 2025](https://aws.amazon.com/about-aws/whats-new/2025/08/amazon-sqs-max-payload-size-1mib) · [Lambda with SQS (batching, `ReportBatchItemFailures`, provisioned mode)](https://docs.aws.amazon.com/lambda/latest/dg/with-sqs.html)
- [EventBridge Pipes](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-pipes.html) · [Pipes sources (verified list)](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-pipes-event-source.html)
