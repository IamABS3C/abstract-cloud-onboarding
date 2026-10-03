# Per-service AWS onboarding matrix — every source Abstract can ingest

Expansion research for **Abstract AWS Launchpad**. Extends (does not repeat) `data/architecture-advisor.json`
(routing patterns, DLQ/KMS/overlap gotchas) and `data/api-contract.json` (14-entry integration catalog,
6 template families). This file answers what those two don't: **for source X, what does AWS actually
write, where, in what shape — and which Abstract integration owns it.**

Panel: integrations + cloud architecture. 2026-07-28. AWS facts cited to primary docs (§8).
`[verify]` = not confirmed against a primary source in this pass — do not ship as fact.

---

## 1. The two rules that decide every row

**Rule 1 — decode shape, then field shape. They are separate gates.**
The generic `default.aws_s3_sqs_source` takes `dataformat = json | nd | parquet | conj`
(live-verified; no `csv`). Resolved from first-party code, not inference:

| value | what it does |
|---|---|
| `json` | whole object is JSON; `json_key` dot-path selects the records array |
| `nd` | **splits on `\n` and emits each physical line raw**; the ECS parser does the field split |
| `parquet` | Apache Parquet |
| `conj` | **Concatenated JSON** — back-to-back JSON documents in one object |

So **delimited text is NOT blocked** from the generic source: ALB/CLB/S3-access/VPC-flow-text go through
`dataformat = nd` with a quote-aware split (csv/kv/grok processor) in the parser. The hard stop is narrower
and real: **a record that spans physical lines** — `nd` shreds rows and mis-aligns columns whenever a
quoted field contains an embedded newline. That is the live Cisco Umbrella failure that forced a dedicated
RFC-4180 CSV branch in `abstract-customer-os/integrations/cisco-umbrella/main.py` (module docstring, and
`_consume_csv_format`: *"This mirrors the proven `nd` path (raw line → event.original → parser splits)"*).
Evidence also in `integrations/aws-s3-poll/manifest.json`: *"the SQS source only decodes json/nd/parquet/conj
and dies on CSV."*

**Practical order of preference:** managed integration (ships the field layout and the identity model) →
generic + `nd` + parser split → upstream re-emit as JSON/Parquet. Gzip is auto-detected and decompressed
for every format.

**Rule 2 — the re-emit lever is CloudWatch vended-logs delivery v2.**
`PutDeliverySource` → `PutDeliveryDestination` (`outputFormat`: JSON | Plain | w3c | Raw | **Parquet**) →
`CreateDelivery` re-emits a historically-text source as JSON or Parquet into S3, with field selection,
partitioning variables (`{DistributionId}/{yyyy}/{MM}/{dd}/{HH}/{accountid}`) and Hive-compatible paths.
**Verified for CloudFront only.** ALB's console offers CWL-family delivery incl. S3 (output formats
`[verify]`); S3 server access logs can deliver to CWL → S3 as JSON or Parquet. Whether **CLB** and **NLB**
are supported delivery sources at all is **unverified** — check the CloudWatch Logs supported-delivery-source
list before promising it. **Consequence:** v2 output must never land in a prefix a managed
(text-expecting) integration polls. One queue, one shape — always.

---

## 2. Prefix truth table — why `AWSLogs/` is never a filter

Nearly every AWS-vended log shares the root `AWSLogs/<account-id>/`. The discriminating token is the
**service segment**, and S3/SNS/EventBridge prefix matching is a **raw string prefix, not a path-segment
match** — so the trailing slash is load-bearing.

| Source | Segment after `AWSLogs/<acct>/` | Safe prefix filter |
|---|---|---|
| CloudTrail (mgmt + data) | `CloudTrail/<region>/YYYY/MM/DD/` | `AWSLogs/<acct>/CloudTrail/` ← **slash required** |
| CloudTrail Insights | `CloudTrail-Insight/…` | `AWSLogs/<acct>/CloudTrail-Insight/` |
| CloudTrail network activity | `CloudTrail-NetworkActivity/…` | separate queue |
| CloudTrail data-event aggregates | `CloudTrail-Aggregated/…` | separate queue |
| CloudTrail digest | `CloudTrail-Digest/…` `[verify]` | **exclude** — hash chain, not events |
| Org trail (all of the above) | `AWSLogs/<O-ID>/<acct>/CloudTrail/…` | depth shifts by one — org filters differ |
| VPC / TGW Flow Logs | `vpcflowlogs/<region>/YYYY/MM/DD[/HH]/` | `AWSLogs/<acct>/vpcflowlogs/` |
| VPC Flow (Hive) | `AWSLogs/aws-account-id=<acct>/aws-service=vpcflowlogs/…` | **different root** — Hive breaks the filter |
| ALB / NLB / CLB | `elasticloadbalancing/<region>/YYYY/MM/DD/` | **all three collide — §4.4** |
| WAF | `WAFLogs/<region>/<web-acl-name>/YYYY/MM/dd/HH/mm/` | per-web-ACL scoping is free |
| Network Firewall | `network-firewall/<alert\|flow\|tls>/<region>/<fw-name>/…` | log-type scoping is free |
| AWS Config | `Config/<region>/…/{ConfigHistory,ConfigSnapshot}/` | type is **after** the date — §4.7 |
| CloudFront v2 (no prefix) | `CloudFront/` | `AWSLogs/<acct>/CloudFront/` |
| GuardDuty | `GuardDuty/<region>/…` (prefix semantics ambiguous) | enumerate before filtering — §4.3 |
| S3 server access | **no `AWSLogs/`** — `<prefix><YYYY>-<MM>-…` | §4.2 |

`AWSLogs/123456789012/CloudTrail` **without** the trailing slash also matches `CloudTrail-Insight`,
`CloudTrail-Digest`, `CloudTrail-NetworkActivity` and `CloudTrail-Aggregated`. Four shapes, one queue,
one parser — silent mis-parse.

---

## 3. The matrix

### 3.1 Native-to-S3, managed Abstract integration exists

| Source | How it reaches S3 | Object shape | Abstract integration | 2nd integration for full coverage? |
|---|---|---|---|---|
| **CloudTrail** mgmt/data | Trail → S3, ~5 min | `.json.gz`, `{"Records":[…]}` | `default.cloudtrail.1_0_6` | — (org trail = 1 config; account ID is in-band) |
| **CloudTrail Insights** | same trail, own prefix | `.json.gz`, `insightDetails` records | `default.cloudtrail` `[verify parser handles it]` | **yes — own queue + config** (different record shape) |
| **CloudTrail network activity** (VPC-endpoint API calls, GA 2025-02) | same trail, own prefix | `.json.gz` | `[verify]`; else generic + parser | **yes — own queue** |
| **VPC Flow Logs** (text) | Flow log → S3, 5-min batches | `.log.gz`, space-delimited, **gzip always** | `default.vpc_flow.1_1_0` | — |
| **VPC Flow Logs** (Parquet) | same, `Parquet` format | `.parquet.gz` | `default.vpc_flow` `[verify]` or generic + `parquet` | — |
| **Transit Gateway Flow Logs** | TGW flow log → S3 | `.log.gz`; TGW field set ≠ VPC field set | `default.vpc_flow` `[verify field coverage]` | likely **yes** (own queue + parser) |
| **GuardDuty** findings | Export to S3; new ≈5 min, updates 15 m / 1 h / **6 h default** | `<prefix>/UUID.jsonl.gz`, NDJSON, **KMS-encrypted (mandatory)** | `default.guardduty.1_0_3` | EventBridge if you need archived/suppressed — §4.3 |
| **WAF** (WAFv2) | Web ACL → S3, 5-min | `.log.gz`, one JSON object per line | `default.aws_waf.1_0_3` | — (one queue covers all web ACLs, or scope per ACL) |
| **Route 53 Resolver query logs** (+ **DNS Firewall** verdicts) | Resolver query-log config → S3 | gz JSON `[verify path/extension]` | `default.awsroute53.1_0_2` | — DNS Firewall rides the same records `[verify fields]` |
| **CloudFront** legacy standard logs | Distribution → S3 | `.gz`, W3C tab-delimited | `default.aws_cloudfront.1_0_1` `[verify variant]` | Real-time logs → Kinesis (§3.3) for sub-second |
| **ALB** access logs | ELB node → S3, 5-min | `.log.gz`, space-delimited, quoted, **field list grows over time** | `default.aws_alb.1_0_2` | ALB **connection logs** = own shape `[verify]` |
| **S3 server access logs** | `PutBucketLogging` → S3, "within a few hours", best-effort | **plain text, NOT compressed**, space-delimited | `default.aws_s3_access.1_0_1` | **yes** — CloudTrail S3 **data events** for identity + guaranteed delivery |

### 3.2 No managed integration → generic source + custom parser

`dataformat` per Rule 1. Text rows are viable via `nd`, at the embedded-newline risk noted.

| Source | How it reaches S3 | Object shape | `dataformat` / `json_key` | Notes |
|---|---|---|---|---|
| **AWS Config** | Delivery channel → `…/Config/*` | `.json.gz` | `json` / `configurationItems` | Snapshots duplicate the whole inventory — §4.7 |
| **Network Firewall** (alert/flow/tls) | Firewall logging → S3, 5-min, ≤75 MB/file | `.log.gz`, JSON lines | `nd` | 3 log types, 3 prefixes ⇒ **3 queues, 3 configs** |
| **CloudFront standard logging v2** | vended-logs delivery → S3 | JSON / Parquet / w3c / Plain / Raw | `nd` or `parquet` | Never co-locate with legacy logs |
| **Security Lake** (OCSF) | Subscriber with data access: S3 + **SQS polling** (or HTTPS endpoint) | **Apache Parquet, OCSF** | `parquet` | Covers Security Hub + EKS audit — §5 |
| **Macie** discovery results | Export to S3, CMK required `[verify]` | gz JSON lines `[verify]` | `nd` | Findings themselves are EventBridge-first |
| **Inspector** findings export | On-demand/scheduled, CMK required `[verify]` | JSON **or CSV** `[verify]` | `nd` — **choose JSON** | CSV export risks the embedded-newline shred |
| **NLB** access logs | TLS listeners only `[verify]` | `.log.gz`, `net.` in filename | `nd` + parser split | Same prefix as ALB — §4.4. `[verify aws_alb coverage first]` |
| **Classic Load Balancer** | ELB → S3, 5 or 60-min | **`.log`, NOT gzipped**, 14 fields | `nd` + parser split | Layout ≠ ALB. `[verify aws_alb coverage]`; v2 re-emit unproven for CLB |

### 3.3 Not S3-native — how to get them there (or not)

| Source | Native destination(s) | Path to Abstract | Verdict |
|---|---|---|---|
| **Security Hub** | EventBridge only | (a) **Security Lake** → Parquet OCSF; (b) EventBridge → Firehose → S3 NDJSON; (c) EventBridge → Kinesis → `default.aws_kinesis` | (a) if Security Lake exists, else (b) |
| **CloudTrail Lake** | Event data store (query surface) | none — no continuous S3 delivery | **Keep the trail.** Lake is not an ingestion path |
| **CloudWatch Logs** (any group) | Log group | (a) `default.cloudwatch_logs.1_0_2` API pull (`cloudwatch_logs_api_role`); (b) subscription filter → Firehose → S3 | (a) low/medium volume; (b) at scale — §4.8 |
| **EKS** control plane (api/audit/authenticator) | CloudWatch Logs only | Security Lake (native EKS Audit source) **or** subscription filter → Firehose → S3 | Security Lake if enabled |
| **ECS** tasks | `awslogs`→CWL, or **FireLens** | FireLens (Fluent Bit) → S3 NDJSON directly, or → Firehose | FireLens beats the CWL round-trip |
| **RDS / Aurora** engine logs | Instance-local; opt-in publish to CWL | CWL pull, or subscription → Firehose → S3 | `default.cloudwatch_metrics` also reads `rds:DescribeDBInstances` |
| **Lambda** | CWL (JSON via advanced logging controls); direct-to-S3/Firehose `[verify GA]` | CWL pull or Firehose → S3 | Add CloudTrail **data events** for `Invoke` |
| **IAM Access Analyzer** | EventBridge only `[verify no S3 export]` | EventBridge → Firehose → S3 | Findings are stateful — dedupe on `id` |
| **Kinesis Data Streams** | — | `default.aws_kinesis.1_0_1` (`kinesis_role`) | Shares the 2 MB/s/shard read quota with your other consumers |
| **MSK** | — | No managed integration `[verify]`. MSK → Firehose → S3, or MSK Connect S3 sink. Broker logs → S3 `AWSLogs/<acct>/KafkaBrokerLogs/…` `[verify]` | Generic source + parser |
| **Existing SQS queue** (incl. SNS→SQS fan-in) | — | `default.aws_sqs_source.0_0_2` (`sqs_role`) | Payload consumed as-is, no S3 fetch |
| **Bucket with no notifications possible** | — | `aws-s3-poll` in `abstract-customer-os/integrations/` — lists bucket + **prefix**, last-modified checkpoint, no SQS; `csv\|nd\|json\|lines` | Customer-local, **not** `default.*`; deployment status unverified. The only path that takes a **prefix** |

---

## 4. Per-source gotchas that actually break onboardings

**4.1 CloudTrail.** Duplicate events occur (same `eventID`) — dedupe, don't alarm. A misconfigured trail
retries for 30 days and bills you. Digest files are a hash chain, not events. [src 1]

**4.2 S3 server access logs.** (a) The destination bucket **must be SSE-S3** — with SSE-KMS default
encryption S3 may deliver objects encrypted with a key you can't read, which contradicts a "CMK everything"
log-bucket policy. (b) The non-date key format is `[DestinationPrefix][YYYY]-[MM]-…` with **no separator**:
prefix `logs` yields `logs2013-11-01-21-32-16-E568…`, so a filter of `logs/` matches nothing. Prefer
date-based: `[DestinationPrefix][SourceAccountId]/[SourceRegion]/[SourceBucket]/[YYYY]/[MM]/[DD]/…`.
(c) Never log a bucket into itself — Abstract's own `GetObject` calls get logged, generating objects and
notifications. (d) Delivery is explicitly best-effort: late, duplicated, or dropped. Same account + same
region only. [src 2, 3]

**4.3 GuardDuty.** A **KMS key is mandatory** — GuardDuty encrypts with your key and the documented bucket
policy *denies* unencrypted puts. Two-sided: `guardduty.amazonaws.com` needs `kms:GenerateDataKey` in the
**key policy** (silent, pre-S3 failure); the Abstract role needs `kms:Decrypt` (loud). Archived and
suppressed findings are **never exported**. Updates default to **6 hours** — set 15 minutes or your S3 view
lags the console by six hours. The doc's wording on the optional prefix vs GuardDuty's own
`AWSLogs/<acct>/GuardDuty/<region>` folder is ambiguous — **enumerate the bucket after first delivery,
then write the filter.** [src 4]

**4.4 The `elasticloadbalancing/` collision.** ALB (`app.`), NLB (`net.`), CLB (bare LB name) and ALB
connection logs all write `AWSLogs/<acct>/elasticloadbalancing/<region>/YYYY/MM/DD/` — same prefix,
different formats, CLB not even gzipped. Native S3 filters have **no wildcards** and the discriminator is
in the *filename*, not the path. You cannot split them with a prefix filter. Fix: a distinct
bucket/prefix per LB type (each LB's log config takes its own bucket+prefix — the right answer), or
SNS/EventBridge wildcard filters (`{"wildcard":"…_net.*"}`). [src 5, 6]

**4.5 ELB delivery uses multipart uploads.** ELB delivers via `PutObject`, **`CreateMultipartUpload`** and
`POST Object`, and AWS says to include all object-creation events. The Launchpad's generators already emit
`s3:ObjectCreated:*` — keep it. On the EventBridge path, **do not filter `detail.reason`**: a rule matching
only `PutObject` silently drops every multipart-delivered ALB log. [src 5]

**4.6 VPC Flow custom formats.** A custom field list changes the layout with no in-band schema; managed
`default.vpc_flow` expects a known layout — confirm the field list before onboarding. Hive-compatible
prefixes move the root to `AWSLogs/aws-account-id=<acct>/aws-service=vpcflowlogs/…`, breaking every
`AWSLogs/<acct>/…` filter. Hourly partitions add a `/<hour>/` level. `[verify]` whether the text object
carries a header row. [src 7]

**4.7 AWS Config.** `ConfigHistory` (changes) and `ConfigSnapshot` (full inventory, every item, every
delivery) sit *after* the date: `…/Config/<region>/YYYY/M/D/ConfigHistory/…`. A prefix filter cannot
isolate history from snapshots without enumerating dates — use an SNS/EventBridge wildcard
(`*/ConfigHistory/*`) or accept the duplication. Month/day not zero-padded `[verify]`.
`json_key = configurationItems`. [src 8]

**4.8 CloudWatch Logs → Firehose.** CloudWatch sends **gzip-compressed** records batching multiple log
events into one Firehose record as `{"messageType":"DATA_MESSAGE","logEvents":[…]}`. Without Firehose's
**decompression + message-extraction** feature, S3 receives gzipped envelopes and Abstract ingests
wrappers, not events. Enable both, or set `json_key=logEvents` and accept the batching. [src 9]

**4.9 WAF.** The bucket name **must** start with `aws-waf-logs-`. The path bottoms out at minute
granularity (`…/YYYY/MM/dd/HH/mm/`) — large object counts, a real per-event EventBridge cost input. A CMK
needs `delivery.logs.amazonaws.com` granted `kms:GenerateDataKey*` in the key policy. Region segment for
CloudFront-scoped (global) web ACLs `[verify]`. [src 10]

**4.10 Network Firewall.** An S3 prefix beginning with `/` produces `//AWSLogs/…` — every prefix filter
then misses, and the console's Athena dashboard breaks. [src 11]

**4.11 Route 53.** Public hosted-zone query logging goes to **CloudWatch Logs only** — a different feature
from Resolver query logging; don't promise S3 for it. For org-wide collection create the resolver
query-log config centrally and share it with **AWS RAM**. [src 12]

---

## 5. Security Lake as a coverage collapse

A Security Lake **data-access subscriber** is notified of new objects by **polling an SQS queue** and reads
the objects from S3 with a subscriber role + external ID — structurally identical to Abstract's S3+SQS
contract. Objects are **OCSF in Apache Parquet** ⇒ `dataformat = parquet`. Native sources: CloudTrail
(mgmt + S3/Lambda data events), **EKS audit logs**, Route 53 resolver query logs, **Security Hub CSPM
findings**, VPC Flow Logs, WAFv2 — i.e. both sources with no managed Abstract integration plus four that
have one, through a single role, queue and parser.

Trade-off: you inherit OCSF while Abstract normalizes to **ACS**, so this needs an OCSF→ACS parser and it
forfeits the identity-model work already in `default.cloudtrail.1_0_6`. **Recommendation:** Security Lake
subscriber for Security Hub + EKS only; keep native trails on the managed integrations. [src 13, 14]

---

## 6. Recommendations (ranked)

1. **Ship `data/service-matrix.json` and drive the source rows from it.** One entry per source: exact
   prefix (trailing slash enforced), suffix, `s3:ObjectCreated:*`, integration id, compression, and a
   decode block — `{genericSource: {dataformat, json_key, parserMustSplit, embeddedNewlineRisk}}` rather
   than a blunt "blocked" flag. The Launchpad already auto-loads `data/*.json` with no code change; DevOps
   stops hand-typing prefixes and the two real errors (prefix without trailing slash; two ELB types in one
   bucket+prefix) become validator failures.
2. **Add a per-source "expected object" probe** to the Security lane: after create, assert the first
   object's key matches the matrix prefix and its magic bytes match the declared compression. Catches
   CLB-not-gzipped, Hive-prefix drift and wrong-format v2 deliveries before "validated but zero events".
3. **Resolve `default.aws_alb` coverage for NLB/CLB/connection logs** (`GET /v2/integrations/versions/?prefixes=default.aws_alb`
   + changelog) before writing any ELB guidance into the app. It decides three matrix rows.
4. **Add a vended-logs-v2 generator** (`put-delivery-source` / `put-delivery-destination` /
   `create-delivery`) for field-selected JSON/Parquet re-emission — proven for CloudFront; confirm the
   supported delivery-source list before offering it for ALB, NLB or CLB.
5. **Add a Security Lake subscriber mode** scoped to Security Hub + EKS audit (§5).
6. **Extend the copilot system prompt** with Rule 1's decode table and the trailing-slash rule — they
   change the recommended architecture more often than anything currently in the prompt.

---

## 7. Explicitly unverified

CloudTrail digest path • whether `default.cloudtrail` parses Insights / network-activity records •
`default.vpc_flow` parquet + TGW field coverage • Route 53 Resolver deep S3 path
(`vpcdnsquerylogs/<vpc-id>`) and extension • DNS Firewall field coverage • which CloudFront variant
`default.aws_cloudfront` targets • `default.aws_alb` coverage of NLB / CLB / connection logs • NLB
TLS-listener-only claim • Macie/Inspector export CMK requirement and formats • Lambda direct-to-S3 GA •
IAM Access Analyzer S3 export • MSK broker-log S3 path • Config non-zero-padded month/day • VPC Flow text
header row • WAF region segment for CloudFront-scoped web ACLs • whether CLB/NLB/ALB are supported
CloudWatch delivery sources and their output formats • deployment status of `aws-s3-poll`.

**Resolve integration-side items with** `GET /v2/integrations/versions/?prefixes=default.<name>` and the
changelog, not by inference — the `default.vpc_flow` 1.0.1 SNS/EventBridge precedent shows shape support is
per-integration and visible only in the changelog.

---

## 8. Sources

1. [CloudTrail — getting and viewing log files](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-find-log-files.html)
2. [S3 — logging requests with server access logging](https://docs.aws.amazon.com/AmazonS3/latest/userguide/ServerLogs.html)
3. [S3 — enabling server access logging (key formats)](https://docs.aws.amazon.com/AmazonS3/latest/userguide/enable-server-access-logging.html)
4. [GuardDuty — exporting findings to S3](https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_exportfindings.html)
5. [ALB access logs](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-access-logs.html)
6. [Classic Load Balancer access logs](https://docs.aws.amazon.com/elasticloadbalancing/latest/classic/access-log-collection.html)
7. [VPC Flow Logs — flow log files](https://docs.aws.amazon.com/vpc/latest/userguide/flow-logs-s3-path.html) · [publish to S3](https://docs.aws.amazon.com/vpc/latest/userguide/flow-logs-s3.html)
8. [AWS Config — delivery-channel bucket policy](https://docs.aws.amazon.com/config/latest/developerguide/s3-bucket-policy.html)
9. [Firehose — send CloudWatch Logs to Firehose](https://docs.aws.amazon.com/firehose/latest/dev/writing-with-cloudwatch-logs.html)
10. [AWS WAF — logging to S3](https://docs.aws.amazon.com/waf/latest/developerguide/logging-s3.html)
11. [Network Firewall — logging to S3](https://docs.aws.amazon.com/network-firewall/latest/developerguide/logging-s3.html)
12. [Route 53 — resources you can send Resolver query logs to](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/resolver-query-logs-choosing-target-resource.html)
13. [Security Lake — managing data access for subscribers](https://docs.aws.amazon.com/security-lake/latest/userguide/subscriber-data-access.html)
14. [Security Lake — collecting data from AWS services](https://docs.aws.amazon.com/security-lake/latest/userguide/internal-sources.html)
15. [CloudFront — configure standard logging (v2)](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/standard-logging.html)

Abstract-side decode evidence (first-party code, not docs):
`/Users/mherbert/Documents/GitHub/abstract-customer-os/integrations/cisco-umbrella/main.py` (module
docstring; `_consume_csv_format`; `_consume_concatenated_json_format`),
`/Users/mherbert/Documents/GitHub/abstract-customer-os/integrations/cisco-umbrella/manifest.json`
(`conj` = "Concatenated JSON"),
`/Users/mherbert/Documents/GitHub/abstract-customer-os/integrations/aws-s3-poll/manifest.json`.
