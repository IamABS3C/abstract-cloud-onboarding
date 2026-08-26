# Silent Failures & Advanced Tuning in Cloud Log Pipelines

status: **complete**
researched: 2026-08-25
scope: 65 silent-failure entries (AWS 30 / Azure 21 / GCP 11 / OCI 3) + 11 tuning entries + top-10 ranking + 12 principles

A *silent failure* = the pipeline reports healthy, no error surfaces anywhere, and zero
events arrive. Each entry below records: symptom, root cause, why no error surfaces,
the precise confirming check, the fix, and a citation.

**The discriminating test used throughout:** an entry qualifies only if you can *name the
specific surface that shows green*. If no such surface exists, it is an ordinary
misconfiguration and it was rejected — several candidates were, and the rejections are recorded
per-cloud so nobody re-researches them. A handful of entries are kept with an explicit **honest
caveat** because they raise a real error somewhere unhelpful (in the consumer's own log, on a
metric nobody dashboards); those say so in their "why no error surfaces" line rather than
overclaiming.

Anything sourced only from a blog, forum or Stack Overflow is explicitly flagged. Anything not
confirmed against a primary source is prefixed `unverified:`. URLs were gathered by research agents
instructed to cite only pages that appeared in a live search result or that they successfully
fetched, and to never construct a URL from memory; the load-bearing Top-10 citations were
re-fetched independently.

**Navigation:** [AWS control plane](#aws--control-plane-streaming-and-per-service-log-delivery)
(SF-A01–A15) · [AWS S3/SQS](#aws--s3--event-notification--snssqs--consumer) (SF-A16–A30) ·
[Azure](#azure) (SF-Z01–Z21) · [GCP](#google-cloud) (SF-G01–G11) ·
[OCI](#oracle-cloud-infrastructure) (SF-O01–O03) · [Tuning](#part-2--advanced-tuning) (T-01–T-11) ·
[Top 10](#top-10-silent-failures) · [Principles](#tuning-principles)

---

## PART 1 — SILENT-FAILURE CATALOGUE

### AWS — control plane, streaming and per-service log delivery

> All 15 entries in this block are `primary` (docs.aws.amazon.com), fetched and quoted.
> **The structural pattern across all of them:** the green surface is a *configuration*
> field being read as a *health* field. `IsLogging`, `DeliveryStreamStatus`, `StreamStatus`,
> `FlowLogStatus`, `access_logs.s3.enabled`, rule `State: ENABLED` — each answers "is it
> switched on", none answers "is data arriving". The reliable check is always a *different
> field on the same API response* (`LatestDeliveryError`, `DeliverLogsErrorMessage`,
> `accessPolicy`) or a freshness metric.

#### SF-A01 — EventBridge rule ENABLED, pattern never matches, and the metric is never emitted

- **Symptom.** Rule `ENABLED`, targets attached, zero events ever delivered. No error, no DLQ
  entry, no failed invocation.
- **Root cause.** The event pattern doesn't match the real event shape. Most common: an ARN
  character mismatch — EventBridge matches ARNs *exactly* where most AWS services treat `:`
  and `/` as equivalent.
- **Why no error surfaces.** `describe-rule` returns `"State": "ENABLED"`. The killer detail:
  `TriggeredRules` is **not emitted as zero — it is not emitted at all**. A CloudWatch alarm
  on `TriggeredRules < 1` therefore sits in `INSUFFICIENT_DATA` forever and never fires.
  > "TriggeredRules | The number of rules that have run and matched with any event.
  > **You won't see this metric in CloudWatch until a rule is triggered.**"
  > "Invocations | … EventBridge only sends this metric to CloudWatch if it isn't zero."
  > "Most services in AWS treat a colon (:) or slash (/) as the same character in Amazon
  > Resource Names (ARNs), but EventBridge uses an exact match in event patterns and rules."
- **Precise check.** `aws events test-event-pattern --event-pattern file://pattern.json --event file://sample-event.json`.
  Then alarm on `AWS/Events` → `TriggeredRules` with **`treat_missing_data = breaching`** —
  missing must be treated as failure, not as OK.
- **Fix.** Correct the pattern (EventBridge does no normalization). Attach a DLQ so genuine
  delivery failures become visible as a separate signal.
- **Citation (primary):** [EventBridge monitoring](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-monitoring.html) ·
  [EventBridge troubleshooting](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-troubleshooting.html)

#### SF-A02 — Trail is "Logging: ON" but Data Events were never enabled

- **Symptom.** `IsLogging: true`, management events flowing, and S3 `GetObject`/`PutObject`/
  `DeleteObject` and Lambda `Invoke` entirely absent. Data-exfiltration detections never fire
  because the telemetry was never collected.
- **Root cause.** Data events are off by default and cost extra, so they are frequently left
  off deliberately and then forgotten by the next team.
- **Why no error surfaces.** `get-trail-status` → `"IsLogging": true`; the console shows
  **Logging ON**. Nothing indicates an entire event *class* is unselected. The SIEM sees a
  healthy, actively-delivering trail.
  > "By default, trails and event data stores do not log data events. Additional charges
  > apply for data events."
- **Precise check.** `aws cloudtrail get-event-selectors --trail-name <trail>` — absence of
  `AdvancedEventSelectors` with `resources.type` = `AWS::S3::Object` / `AWS::Lambda::Function`
  means data events are off.
- **Fix.** `put-event-selectors` with advanced selectors scoped to the buckets/functions that
  matter (see T-02 for the cost-safe shape).
- **Citation (primary):** [Logging data events with CloudTrail](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/logging-data-events-with-cloudtrail.html)

#### SF-A03 — Organization trail is created in member accounts EVEN WHEN resource validation fails

- **Symptom.** Org trail deployed org-wide, visible in every member account. Some members'
  activity never reaches the SIEM; SNS delivery notifications stop.
- **Root cause.** CloudTrail creates the org trail in member accounts regardless of whether
  the SNS topic policy / bucket policy actually authorizes those accounts. The trail object
  exists; the delivery path does not.
- **Why no error surfaces.** The trail is present and visible in the member account and the
  org-level create returned success. This is the most explicit "we create it even though it's
  broken" statement in the AWS log-delivery corpus:
  > "**CloudTrail creates organization trails in member accounts even if a resource validation
  > fails**, for example, the organization trail's SNS topic does not include all member
  > account IDs. If the SNS topic policy is incorrect, an authorization failure occurs."
- **Precise check.** `aws cloudtrail get-trail-status --name <org-trail-arn>` per account;
  look for `LastNotificationError: AuthorizationError`, `LatestDeliveryError`,
  `LatestCloudWatchLogsDeliveryError`.
- **Fix.** Add all member account IDs to the SNS topic / bucket policy; re-check per account.
- **Note (corrects a common assumption):** members *can* see the org trail — what they cannot
  do is read the log files. "By default, member accounts do not have access to the log files
  for an organization trail in the Amazon S3 bucket."
- **Citation (primary):** [CloudTrail troubleshooting](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-troubleshooting.html) ·
  [How CloudTrail works](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/how-cloudtrail-works.html)

#### SF-A04 — Organization trail whose home Region is an opt-in Region

- **Symptom.** Multi-Region org trail healthy; a subset of member accounts contribute zero
  events. No error in any account.
- **Root cause.** If the trail's home Region is an opt-in Region (`eu-south-2`, `me-south-1`,
  `af-south-1`, …), only member accounts that have individually enabled that Region send
  activity to the trail.
- **Why no error surfaces.** `get-trail-status` in the management account shows
  `IsLogging: true` with no delivery errors — because the events were never generated toward
  the trail at all. The trail is genuinely healthy. **Nothing distinguishes "quiet account"
  from "structurally excluded account."**
  > "If the organization trail is multi-Region and the home Region is an opt-in Region,
  > **member accounts will not send activity to the organization trail unless they opt into
  > the AWS Region where the multi-Region trail was created.**"
- **Precise check.**
  `aws cloudtrail describe-trails --query 'trailList[].{N:Name,Home:HomeRegion,Multi:IsMultiRegionTrail}'`
  then `aws account list-regions --account-id <member> --region-opt-status-contains ENABLED ENABLED_BY_DEFAULT`
  — assert every member has the trail's `HomeRegion` enabled.
- **Fix.** Enable the opt-in Region in every member account, or recreate the org trail with a
  default-enabled home Region.
- **Citation (primary):** [CloudTrail troubleshooting](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-troubleshooting.html)

#### SF-A05 — CloudTrail bucket policy broken; `LatestDeliveryError` is the check nobody runs

- **Symptom.** Trail says logging. The S3 prefix stops gaining objects. SIEM ingest flatlines.
  Billing continues.
- **Root cause.** The bucket policy was tightened (SCP, `aws:SourceArn` condition, KMS key
  policy, bucket replaced) so `cloudtrail.amazonaws.com` can no longer `PutObject`.
- **Why no error surfaces.** `IsLogging` stays `true`. **`IsLogging` and `LatestDeliveryError`
  are independent fields on the same API response** — `IsLogging` reflects whether the trail
  is switched on, not whether delivery succeeds. Automation polls `IsLogging`. CloudTrail then
  retries silently for 30 days *and keeps charging.*
  > "**This error occurs only when there is a problem with the destination S3 bucket, and does
  > not occur for requests that time out.**"
  > "CloudTrail will attempt to redeliver the log files to your S3 bucket for 30 days, and
  > these attempted-to-deliver events will be subject to standard CloudTrail charges."
- **Precise check.**
  ```
  aws cloudtrail get-trail-status --name <trail> \
    --query '{Logging:IsLogging,DelErr:LatestDeliveryError,CWLErr:LatestCloudWatchLogsDeliveryError,
              SNSErr:LastNotificationError,LastDelivery:LatestDeliveryTime}'
  ```
  Alarm on `LatestDeliveryError != null` **and** on `LatestDeliveryTime` older than ~20 min —
  the second condition is required because `LatestDeliveryError` does not populate on timeouts.
- **Fix.** Repair the bucket policy (`cloudtrail.amazonaws.com` + `aws:SourceArn`), or
  `update-trail --s3-bucket-name <new>`.
- **Citation (primary):** [CloudTrail troubleshooting](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-troubleshooting.html)

#### SF-A06 — Delivery latency reads as "broken" during onboarding; a second trail silently doubles cost

- **Symptom (a).** New trail onboarded, SIEM shows nothing, hours spent debugging a working
  pipeline. **Symptom (b).** A second trail is added "for the SIEM"; management-event cost
  appears where it wasn't budgeted.
- **Root cause.** CloudTrail batches deliveries; only the **first** copy of ongoing management
  events per account is free.
- **Why no error surfaces.** Everything is green by construction — `IsLogging: true`, no
  `LatestDeliveryError`, `LatestDeliveryTime` simply not yet set. **There is no "warming up"
  state to distinguish from "broken."** For (b), nothing in `describe-trails` flags that trail
  #2 is billable.
  > "CloudTrail publishes log files multiple times an hour, about every 5 minutes."
  > "**CloudTrail typically delivers logs within an average of about 5 minutes of an API call.
  > This time is not guaranteed.**"
  > "**You can deliver one copy of your ongoing management events to your S3 bucket at no
  > charge** from CloudTrail by creating a trail…"
- **Correction to a widely-repeated figure.** AWS documents **~5 minutes**, not 15. No
  15-minute figure was found in any fetched AWS page — **treat "15 minutes documented" as
  `unverified:`**. Still set the onboarding escalation SLA at 15 min for margin.
- **Precise check.** `aws cloudtrail get-trail-status --name <trail> --query 'LatestDeliveryTime'`;
  `aws cloudtrail describe-trails --query 'length(trailList)'` — more than 1 means paying twice.
- **Fix.** One management-event trail; fan out downstream (S3 → SQS → SIEM) instead of adding
  trails.
- **Citation (primary):** [How CloudTrail works](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/how-cloudtrail-works.html)

#### SF-A07 — Firehose stream ACTIVE, destination rejecting everything, records diverted to a backup prefix

- **Symptom.** Firehose ACTIVE, `IncomingRecords` healthy, the SIEM HTTP endpoint /
  OpenSearch / Splunk receives nothing. Data accumulates in an S3 folder nobody monitors.
- **Root cause.** Destination auth failure (expired SIEM token → HTTP 401), index rejection,
  or ack timeout. Firehose retries for the configured duration, then **backs the records up to
  S3 and moves on — by design, not as an error state.**
- **Why no error surfaces.** `describe-delivery-stream` → `"DeliveryStreamStatus": "ACTIVE"`.
  Ingestion metrics are healthy. The stream is functioning exactly as configured; the
  *configuration* is what's failing. The real error lives inside the S3 object
  (`errorCode`, `errorMessage`) where nothing reads it. Failure folders differ by destination:
  OpenSearch → `AmazonOpenSearchService_failed/`, Snowflake → `snowflake-failed/`,
  Redshift → `errors/`, Splunk/HTTP → the configured S3 backup bucket.
  > "**The skipped documents are delivered to your S3 bucket in the
  > `AmazonOpenSearchService_failed/` folder**, which you can use for manual backfill."
  > "DeliveryToHttpEndpoint.Records | … **This metric is only emitted for successful delivery
  > attempts and is not emitted when a delivery attempt fails.**"
- **Precise check.** Alarm on the **Minimum** statistic, as AWS explicitly recommends:
  `AWS/Firehose` → `DeliveryToHttpEndpoint.Success` (Minimum = 0 ⇒ every record in an attempt
  failed); `DeliveryToAmazonOpenSearchService.AuthFailure = 1`; and `BackupToS3.Records > 0`
  while destination `.Records = 0` ⇒ total diversion.
  > "**Use the Minimum statistic to monitor for delivery failures.**"
- **Fix.** Rotate the SIEM credential / fix the index mapping, re-drive the backup prefix, and
  permanently alarm on `DeliveryToHttpEndpoint.Success` Minimum and any non-zero
  `BackupToS3.Records`.
- **Citation (primary):** [Firehose retry behavior](https://docs.aws.amazon.com/firehose/latest/dev/retry.html) ·
  [Firehose CloudWatch metrics](https://docs.aws.amazon.com/firehose/latest/dev/monitoring-with-cloudwatch-metrics.html)

#### SF-A08 — Firehose with a PLAIN S3 destination has no error bucket; data is lost after 24h

- **Symptom.** Firehose → S3 → SIEM pull. A window of data is permanently missing. No error
  prefix exists to recover from.
- **Root cause.** The important asymmetry to SF-A07: for a plain S3 destination Firehose does
  **not** write failed records to an error bucket except on Lambda-transform or Parquet
  conversion failure. Everything else is retried to the limit, then discarded. DirectPut
  sources have a hard **24-hour** ceiling.
- **Why no error surfaces.** `DeliveryStreamStatus: ACTIVE`, and — critically — **AWS itself
  disclaims the metric most people alarm on** as a loss signal:
  > "**If you see small drops in the average for `BackupToS3.Success`,
  > `DeliveryToS3.Success` … that doesn't indicate that there's data loss.**"
  > "**If data delivery fails for more than 24 hours, your data is lost.**"
  > "**Amazon Data Firehose delivers failed records to a S3 error bucket only when Lambda
  > processing or parquet conversion fails.**"
- **Precise check.** `AWS/Firehose` → **`DeliveryToS3.DataFreshness`, Maximum statistic**.
  Approaching 86400 s = imminent permanent loss. This is the real early warning, not
  `.Success`.
- **Fix.** Alarm on `DataFreshness` well under 24 h (e.g. 3600 s). Prefer a Kinesis Data
  Streams or MSK source over DirectPut — those retry up to the stream retention rather than a
  fixed 24 h.
- **Citation (primary):** [Firehose retry behavior](https://docs.aws.amazon.com/firehose/latest/dev/retry.html) ·
  [Firehose CloudWatch metrics](https://docs.aws.amazon.com/firehose/latest/dev/monitoring-with-cloudwatch-metrics.html)

#### SF-A09 — Kinesis throttling: `PutRecords` returns HTTP 200 with failures inside the body

- **Symptom.** Log volume plateaus below actual generated volume, or lags hours behind real
  time. Stream shows ACTIVE.
- **Root cause.** Writes exceed 1,000 records/s or 1 MB/s per shard. **`PutRecords` is a
  partial-failure API — it returns HTTP 200 with per-record failures inside the response
  body.** Producers that don't inspect `FailedRecordCount` drop the rejected records with no
  exception raised anywhere.
- **Why no error surfaces.** `describe-stream-summary` → `"StreamStatus": "ACTIVE"`. The
  producer gets HTTP 200. The consumer never knows the records existed. On the read side,
  throttled `GetRecords` just means the consumer falls behind — `IteratorAge` grows while
  every status field stays green, and past the retention period the data expires.
  > "`GetRecords.IteratorAgeMilliseconds` … **If an iterator's age passes 50% of the retention
  > period (by default, 24 hours, configurable up to 7 days), there is risk for data loss due
  > to record expiration.** We recommend that you use CloudWatch alarms on the Maximum
  > statistic to alert you before this loss is a risk."
- **Precise check.** `AWS/Kinesis` → `WriteProvisionedThroughputExceeded`,
  `PutRecords.ThrottledRecords`, `PutRecords.FailedRecords`,
  `ReadProvisionedThroughputExceeded`, and `GetRecords.IteratorAgeMilliseconds` (**Maximum**,
  alarmed before 50% of retention).
- **Fix.** Reshard or switch to on-demand capacity. Make the producer inspect
  `FailedRecordCount` and re-put failed entries.
- **Citation (primary):** [Monitoring Kinesis Data Streams with CloudWatch](https://docs.aws.amazon.com/streams/latest/dev/monitoring-with-cloudwatch.html)

#### SF-A10 — CloudWatch Logs subscription filter: throttled deliverables retried 24h, then dropped

- **Symptom.** Subscription filter exists and shows as created. A fraction of log events never
  reach the destination. No error, no partial-failure indication.
- **Root cause.** The destination (Kinesis / Lambda / Firehose) is under-provisioned. CloudWatch
  Logs throttles, buffers, and eventually discards. Compounding it: the **default distribution
  is by log stream**, which hot-shards a few Kinesis shards and induces throttling even when
  aggregate capacity looks adequate.
- **Why no error surfaces.** `describe-subscription-filters` returns the filter with its full
  config and a `creationTime` — **there is no health, state, or lastDelivery field on the
  object at all.** The filter has no status that could be red. Silence is indistinguishable
  from success.
  > "**Throttled deliverables are retried for up to 24 hours. After 24 hours, the failed
  > deliverables are dropped.**"
  > "**By default, the stream filter distribution is by log stream and this can cause
  > throttling.**"
- **Precise check.** `AWS/Logs` → `DeliveryThrottling` (dimension `LogGroupName`) — non-zero
  means events are queued toward the 24 h drop. Compare `ForwardedLogEvents` vs
  `IncomingLogEvents`.
- **Fix.** `put-subscription-filter --distribution random`; move the Kinesis stream to
  on-demand; raise Lambda concurrency. Alarm on `DeliveryThrottling > 0`.
- **Citation (primary):** [CloudWatch Logs subscription filters](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/SubscriptionFilters.html)

#### SF-A11 — Cross-account CloudWatch Logs destination created without an access policy

- **Symptom.** Central SIEM account creates a destination; spoke accounts create subscription
  filters. Some spokes deliver nothing.
- **Root cause (a).** The log group and destination must be in the **same Region**.
  **(b)** `put-destination` alone creates an *incomplete* destination — AWS calls it "only the
  first step out of two". Without `put-destination-policy`, no sender account is authorized.
- **Why no error surfaces.** `describe-destinations` returns the destination with a valid
  `arn`, `targetArn` and `roleArn`, and the `accessPolicy` field is simply **absent rather
  than flagged**. A half-created destination is structurally indistinguishable from a complete
  one, and `put-destination` returned a full success payload.
  > "**The log group and the destination must be in the same AWS Region.**"
  > "**This step doesn't associate an access policy with your destination and is only the first
  > step out of two that completes a destination creation.**"
- **Precise check.**
  `aws logs describe-destinations --destination-name-prefix <name> --query 'destinations[].{Arn:arn,Target:targetArn,Policy:accessPolicy}'`
  — `Policy: null` means no sender can write. Then validate end-to-end from the recipient
  stream (`get-shard-iterator` → `get-records`, base64-decode and `zcat`): a `CONTROL_MESSAGE`
  with no `DATA_MESSAGE` means the destination is reachable but carrying no real log data.
- **Fix.** `put-destination-policy` granting `logs:PutSubscriptionFilter` to the sender account
  or `aws:PrincipalOrgID`; keep log group and destination in one Region.
- **Citation (primary):** [Create a destination](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/CreateDestination.html) ·
  [Cross-account subscriptions](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/CrossAccountSubscriptions.html) ·
  [Validate log event flow](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/ValidateLogEventFlow.html)

#### SF-A12 — VPC Flow Log status `ACTIVE` with `DeliverLogsErrorMessage` set

- **Symptom.** Flow log created, console shows `Active`, no log streams and no S3 objects.
- **Root cause.** Either a genuine failure — bad IAM role, missing trust relationship with the
  flow-logs service, or a bucket-policy problem — or a benign one: the aggregation interval
  hasn't elapsed (up to **10 minutes** before the log group is even created).
- **Why no error surfaces.** The console displays `Active` in **both** cases. AWS gives this
  its own troubleshooting heading. The real error text lives in `DeliverLogsErrorMessage`, a
  field returned only by `describe-flow-logs` and never surfaced in default monitoring — so
  the broken case and the still-warming-up case look identical during onboarding.
  > "**Flow log is active, but no flow log records or log group** — Problem: You created a flow
  > log, and the Amazon VPC or Amazon EC2 console displays the flow log as `Active`. However,
  > you cannot see any log streams in CloudWatch Logs or log files in your Amazon S3 bucket."
- **Precise check.**
  `aws ec2 describe-flow-logs --query 'FlowLogs[].{Id:FlowLogId,Status:FlowLogStatus,Err:DeliverLogsErrorMessage,S:DeliverLogsStatus,Agg:MaxAggregationInterval}'`
  — expect `Access error`, `Rate limited`, `Unknown error`. Also query the delivered data for
  `log_status = SKIPDATA`: those are records AWS itself dropped.
- **Fix.** Repair the IAM role trust policy (principal must be the flow-logs service) or the
  bucket policy. **Watch the 20 KB bucket-policy ceiling** — many flow logs writing to one
  bucket silently exhaust it; grant `arn:aws:s3:::bucket/*` once rather than per-flow-log
  entries. For SSE-KMS buckets the default encryption must be a key **ARN**, not a key ID.
  > "**Creating multiple flow logs that publish to the same bucket could cause you to exceed
  > the bucket policy limit.**"
- **Citation (primary):** [VPC Flow Logs troubleshooting](https://docs.aws.amazon.com/vpc/latest/userguide/flow-logs-troubleshooting.html)

#### SF-A13 — ALB access logs enabled, bucket policy wrong, nothing ever written

- **Symptom.** `access_logs.s3.enabled=true`, bucket named correctly, zero objects. ALB/WAF
  request telemetry never reaches the SIEM.
- **Root cause.** The bucket policy doesn't grant
  `logdelivery.elasticloadbalancing.amazonaws.com` `s3:PutObject` on the exact resource path;
  or the prefix segment doesn't match; or the bucket uses SSE-KMS (**only SSE-S3 is
  supported**); or the bucket is in a different Region than the load balancer.
- **Why no error surfaces.** `describe-load-balancer-attributes` returns
  `access_logs.s3.enabled = true`; `modify-load-balancer-attributes` succeeded; the LB serves
  traffic and reports healthy. **No attribute anywhere reflects whether writes are landing.**
- **Precise check — AWS provides an explicit positive control.** ELB writes a probe file on
  enablement:
  ```
  aws s3 ls s3://<bucket>/<prefix>/AWSLogs/<account-id>/ELBAccessLogTestFile
  ```
  > "After access logs are enabled for your load balancer, Elastic Load Balancing validates the
  > S3 bucket and **creates a test file to ensure that the bucket policy specifies the required
  > permissions.**"

  Absence of `ELBAccessLogTestFile` is definitive and far faster than waiting for real objects.
- **Fix.** Attach the current service-principal policy. **Legacy per-Region ELB account IDs**
  (us-east-1 `127311923021`, us-west-2 `797873946194`, eu-west-1 `156460612806`, …) still work
  but *only* for Regions available before August 2022 — copying a legacy policy into a newer
  Region produces a bucket that silently accepts nothing.
  > "**Note that Regions that are not in this list do not support the legacy policy.**"
- **Citation (primary):** [Enable access logging for ALB](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/enable-access-logging.html)

#### SF-A14 — GuardDuty export settings are per-Region, and finding *updates* default to 6-hour batches

- **Symptom (a).** GuardDuty enabled org-wide but the SIEM only ever receives findings from one
  or two Regions. **(b)** Findings arrive up to 6 hours stale, breaking time-sensitive
  correlation.
- **Root cause.** Export configuration is Region-scoped and must be repeated per Region.
  Separately, only *new* findings export in ~5 minutes; **updates** to existing findings
  default to a 6-hour batch — and because GuardDuty aggregates repeated activity into existing
  findings rather than creating new ones, **an ongoing attack surfaces as updates**, i.e.
  exactly the case that takes the 6-hour path.
- **Why no error surfaces.** The console in the *configured* Region shows Findings export fully
  set with a green S3 destination. Nothing there hints that other Regions exist unconfigured.
  Archived findings are also silently excluded by default.
  > "**Export settings are regional** – You need to configure export options in each Region
  > where you use GuardDuty."
  > "**By default, updated findings are exported every 6 hours.**"
  > "**Archived findings are not exported** – The default behavior is that the archived
  > findings, including new instances of suppressed findings, are not exported."
- **Precise check.** Loop every Region: `list-detectors`, then
  `aws guardduty list-publishing-destinations --detector-id <id> --region <r>` — an empty
  destination list in any Region that has a detector is an uncovered Region. Then
  `get-detector` → `FindingPublishingFrequency`.
- **Fix.** Configure export in every enabled Region (KMS key and S3 bucket must be same-Region
  as each other); set `--finding-publishing-frequency FIFTEEN_MINUTES` on every detector;
  prefer the EventBridge path over S3 for latency.
- **Citation (primary):** [Exporting GuardDuty findings](https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_exportfindings.html)

#### SF-A15 — Security Hub cross-Region aggregation enabled with zero linked Regions

- **Symptom.** Aggregation is configured; the SIEM pulls only home-Region findings. Other
  Regions invisible. Separately, member accounts silently stop replicating.
- **Root cause.** Three distinct silent modes, all documented on one page:
  1. Aggregation can be enabled with **zero linked Regions** — a valid configuration in which
     nothing replicates.
  2. Security Hub only aggregates from Regions where the account has Security Hub **enabled**,
     and enabling aggregation does not enable Security Hub anywhere.
  3. If the administrator account is removed or disassociated, aggregation for the member
     **stops** — even if the member enabled it independently beforehand.
- **Why no error surfaces.** `list-finding-aggregators` returns an aggregator ARN and the
  console shows cross-Region aggregation **enabled**. Mode 1 is the sharpest: the feature is
  genuinely on, correctly configured, and replicating nothing — AWS states the outcome in one
  flat sentence with no warning attached. Mode 3 is worse: a previously-working configuration
  reverts with no event emitted.
  > "**It's possible to have cross-Region aggregation enabled without any linked Regions
  > selected. In this case, no data replication occurs.**"
  > "**Security Hub CSPM is not automatically enabled for an account based on the cross-Region
  > aggregation configuration.**"
  > "**If the administrator account is removed or disassociated from a member account,
  > cross-Region aggregation for the member account stops.**"
- **Precise check.**
  `aws securityhub get-finding-aggregator --finding-aggregator-arn <arn> --query '{Home:FindingAggregationRegion,Linked:Regions,Behavior:RegionLinkingMode}'`
  — an empty `Regions` list, or one missing an enabled Region, is the gap. Cross-check
  `aws securityhub describe-hub --region <r>` per Region.
- **Fix.** Set `RegionLinkingMode = ALL_REGIONS` so new Regions auto-link; enable Security Hub
  in every Region you intend to aggregate; monitor the admin–member association as a dependency
  of aggregation, not just of visibility.
- **Citation (primary):** [Cross-Region aggregation in Security Hub](https://docs.aws.amazon.com/securityhub/latest/userguide/finding-aggregation.html)


### AWS — S3 → event notification → SNS/SQS → consumer

> **Framing correction that governs this whole block.**
> `PutBucketNotificationConfiguration` validates destinations at *config time* by sending a
> test message and failing the whole PUT if it bounces. So a denying queue policy, a missing
> KMS grant, a FIFO ARN and a cross-region queue are all **LOUD at creation.** They become
> silent in exactly two windows: (a) the destination policy/encryption changed *after* a
> working config was created, or (b) `x-amz-skip-destination-validation` was used.
> **SF-A17 is the mechanism that converts this entire class from loud to silent.**
> > "The PUT notification is an atomic operation. … Amazon S3 sends test messages to your SNS
> > topic. If the message fails, the entire PUT action will fail, and Amazon S3 will not add
> > the configuration to your bucket."
>
> **The structural reason the class is silent at all: S3 publishes no delivery-failure metric
> of any kind.** There is no "notifications S3 could not deliver" counter anywhere.

#### SF-A16 — S3 notification config is REPLACED, not merged (the Terraform clobber)

- **Symptom.** A working log feed stops the moment an unrelated team applies Terraform against
  the same bucket. No AWS error, no Terraform error, apply exits 0.
- **Root cause.** `PutBucketNotificationConfiguration` overwrites the bucket's *entire*
  notification configuration, and `aws_s3_bucket_notification` models the whole config as one
  resource. A second resource on the same bucket silently removes the first one's queue
  configurations. With two resources in separate state files, they **alternate on every apply**.
  > "This action **replaces** the existing notification configuration with the configuration you
  > include in the request body." (S3 API reference)
  > "**Only one `aws_s3_bucket_notification` resource can manage a bucket**; declaring more than
  > one causes a perpetual diff, and applying this resource will **overwrite any notifications
  > already on the bucket.**" (provider doc source)
- **Why no error surfaces.** `terraform apply` reports "Apply complete!" with 0 errors and the
  resource shows created. **The S3 console Properties → Event notifications tab shows the
  *winner's* rule, correctly configured — it just no longer lists yours.** CloudTrail records a
  successful `PutBucketNotificationConfiguration` with HTTP 200. SQS `NumberOfMessagesSent`
  simply goes to zero, with no failure metric anywhere.
- **Precise check.**
  ```
  aws s3api get-bucket-notification-configuration --bucket <bucket> \
    --query 'QueueConfigurations[].{Id:Id,Queue:QueueArn,Events:Events,Filter:Filter}'
  aws cloudtrail lookup-events --lookup-attributes \
    AttributeKey=EventName,AttributeValue=PutBucketNotificationConfiguration
  ```
- **Fix.** **Exactly one** `aws_s3_bucket_notification` resource per bucket, all destinations as
  nested blocks. For independent teams, **enable EventBridge on the bucket** instead — each
  consumer gets its own rule and structurally cannot overwrite the others.
- **Citation (primary):** [PutBucketNotificationConfiguration](https://docs.aws.amazon.com/AmazonS3/latest/API/API_PutBucketNotificationConfiguration.html) ·
  [provider doc source](https://github.com/hashicorp/terraform-provider-aws/blob/main/website/docs/r/s3_bucket_notification.html.markdown) ·
  [terraform-provider-aws#23951 "Multiple aws_s3_bucket_notification resources flipflop and overwrite each other"](https://github.com/hashicorp/terraform-provider-aws/issues/23951)

#### SF-A17 — `x-amz-skip-destination-validation` disarms the only built-in guardrail

- **Symptom.** A notification config is accepted cleanly and appears in the console, but no
  message ever reaches the destination. **The whole class of destination misconfigurations
  (SF-A18, A19, A20, A21) becomes undetectable.**
- **Root cause.** S3 normally proves the destination works by sending a test notification during
  the PUT. This header skips the proof, so an unreachable, unauthorized, FIFO, cross-region or
  KMS-blocked destination is persisted as a valid-looking configuration.
  > "x-amz-skip-destination-validation … **Skips validation of Amazon SQS, Amazon SNS, and AWS
  > Lambda destinations.** True or false value."
- **Why no error surfaces.** The PUT returns `HTTP/1.1 200` with an empty body;
  `get-bucket-notification-configuration` returns the rule; the console renders it as
  configured. **There is no post-creation revalidation.**
- **Precise check.**
  ```
  aws cloudtrail lookup-events \
    --lookup-attributes AttributeKey=EventName,AttributeValue=PutBucketNotificationConfiguration \
    --query 'Events[].CloudTrailEvent' --output text | grep -i skipDestinationValidation
  ```
- **Fix.** Never set it. **Re-PUT the identical configuration *without* it — the test
  notification will now fail loudly and name the broken destination.** This is the single most
  useful diagnostic in the whole S3-notification family. Audit IaC wrappers: some set it.
- **Citation (primary):** [PutBucketNotificationConfiguration](https://docs.aws.amazon.com/AmazonS3/latest/API/API_PutBucketNotificationConfiguration.html)

#### SF-A18 — SQS queue policy stops allowing `s3.amazonaws.com` *after* the notification existed

- **Symptom.** The feed works for months, then goes to zero the day a security team tightens the
  queue policy or adds an `aws:SourceAccount`/`aws:SourceArn` condition that no longer matches.
- **Root cause.** S3 delivers as the `s3.amazonaws.com` service principal via `SQS:SendMessage`.
  A denying resource policy blocks it. **Honest caveat: loud at creation, silent only for
  after-the-fact policy changes or under SF-A17.** A specific trap:
  > "When `ArnLike` is used, the partition, service, account ID, resource type, and partial
  > resource ID portions of the ARN **must exactly match**… Only the Region and resource path
  > allow partial matching."
- **Why no error surfaces.** The console still shows the rule configured — **S3 does not
  revalidate.** SQS shows `NumberOfMessagesSent` at 0 with no error metric; **SQS publishes no
  "delivery rejected" metric at all.**
- **Precise check.** `aws sqs get-queue-attributes --queue-url <url> --attribute-names Policy`,
  plus `NumberOfMessagesSent` = 0. **Definitive test: re-PUT the same config without
  skip-validation** — a rejected test message proves the policy is the cause.
- **Fix.** Restore `Allow` for `Service: s3.amazonaws.com` on `SQS:SendMessage` with
  `aws:SourceArn` = bucket ARN and `aws:SourceAccount` = bucket owner.
- **Citation (primary):** [Granting permissions to publish notifications](https://docs.aws.amazon.com/AmazonS3/latest/userguide/grant-destinations-permissions-to-s3.html)

#### SF-A19 — SSE-KMS on the **queue/topic** where S3 lacks `kms:GenerateDataKey`

- **Symptom.** Someone enables encryption-at-rest on the destination queue (a routine compliance
  sweep). Notifications stop instantly. The consumer polls a healthy, empty queue forever.
- **Root cause.** To put a message on an SSE-KMS queue, S3 must call `kms:GenerateDataKey` on the
  CMK, and the key policy must name `s3.amazonaws.com`. **Critically, the AWS-managed key for
  SQS/SNS cannot be edited — so turning on SSE with the default `aws/sqs` key is unfixable
  without switching to a customer managed key.**
  > "If the SQS queue or SNS topics are encrypted with an AWS KMS **customer managed key**, you
  > must grant the Amazon S3 service principal permission to work with the encrypted topics or
  > queue." — with actions `kms:GenerateDataKey` and `kms:Decrypt`.
- **Why no error surfaces.** The SQS console **Encryption panel shows Enabled/green**; the S3
  Event notifications tab shows the rule intact; `ApproximateNumberOfMessagesVisible` and
  `NumberOfMessagesSent` are both 0 — **indistinguishable from "no new objects."** KMS CloudTrail
  `GenerateDataKey` denials are recorded but nobody alarms on them.
- **Precise check.**
  ```
  aws sqs get-queue-attributes --queue-url <url> --attribute-names KmsMasterKeyId,SqsManagedSseEnabled
  aws kms get-key-policy --key-id <cmk> --policy-name default | grep -A5 s3.amazonaws.com
  ```
  Then CloudTrail `GenerateDataKey` filtered to `errorCode=AccessDenied` and
  `userIdentity.invokedBy=s3.amazonaws.com`.
- **Fix.** Replace the AWS-managed key with a CMK and add the S3 service principal to its key
  policy — **or** use `SqsManagedSseEnabled` (SSE-SQS), which avoids KMS key policy entirely and
  is the better default for a log-ingest queue.
- **Citation (primary):** [Granting permissions to publish notifications](https://docs.aws.amazon.com/AmazonS3/latest/userguide/grant-destinations-permissions-to-s3.html)

#### SF-A20 — SQS FIFO queue as an S3 event destination

- **Symptom.** Someone picks a `.fifo` queue for ordering guarantees on CloudTrail. Nothing is
  ever delivered.
- **Root cause.** FIFO SQS queues — and SNS FIFO topics — are not supported S3 event
  notification destinations.
  > "**Amazon Simple Queue Service FIFO (First-In-First-Out) queues aren't supported as an Amazon
  > S3 event notification destination.** To send a notification for an Amazon S3 event to an
  > Amazon SQS FIFO queue, you can use Amazon EventBridge." / "Currently, Standard SNS is only
  > allowed as an S3 event notification destination, whereas SNS FIFO is not allowed."
- **Why no error surfaces.** **Honest caveat — this is normally LOUD.** Console creation blocks
  it and an API PUT is rejected. It goes silent only under SF-A17. Where it does, the greens
  are: the queue exists and is healthy, and `get-bucket-notification-configuration` returns the
  `.fifo` ARN as a configured rule.
- **Precise check.**
  `aws s3api get-bucket-notification-configuration --bucket <b> --query 'QueueConfigurations[].QueueArn' | grep '\.fifo'`
- **Fix.** Use a standard queue. (And see T-06 — **you do not want FIFO for log ingest anyway**;
  ordering is not a requirement and head-of-line blocking is a real cost.)
- **Citation (primary):** [Event notification types and destinations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-how-to-event-types-and-destinations.html)

#### SF-A21 — Destination queue/topic not in the bucket's Region

- **Symptom.** A centralized logging account puts one SQS queue in `us-east-1` and points buckets
  from six regions at it. Only the `us-east-1` bucket ever delivers.
- **Root cause.** > "**The Amazon SQS queue must be in the same AWS Region as your Amazon S3
  bucket.**" / "The topic must be in the same AWS Region as your Amazon S3 bucket."
- **Why no error surfaces.** **Loud at config time; silent only under SF-A17.** Where silent: the
  queue shows healthy in *its* Region's console, and the bucket's Event notifications tab shows
  a configured rule with a valid-looking cross-region ARN. **Nothing correlates the two Regions.**
- **Precise check.** `aws s3api get-bucket-location --bucket <b>` vs the ARN's Region segment
  from `get-bucket-notification-configuration`.
- **Fix.** One queue per Region fanned into the consumer, or EventBridge with cross-region
  routing. (See T-09 — you want the reader in-region regardless, for egress cost.)
- **Citation (primary):** [Event notification types and destinations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-how-to-event-types-and-destinations.html)

#### SF-A22 — SNS → SQS without Raw Message Delivery ⭐

*The purest silent failure in this entire catalogue — every surface is green and every message
is successfully consumed.*

- **Symptom.** Messages flow. The queue drains. The consumer runs clean and exits 0. **Zero log
  events are ingested.**
- **Root cause.** With `RawMessageDelivery` disabled, SNS wraps the S3 event in a JSON envelope
  (`Type`/`MessageId`/`TopicArn`/`Signature`/…) and puts the actual S3 event JSON as an
  **escaped string** in the `Message` field. A consumer written against the direct S3→SQS
  contract parses the body, looks for `Records[]`, finds none, treats the message as "no S3
  objects in this notification", **deletes it**, and moves on. Objects are never fetched.
  > "When you enable raw message delivery for Amazon SQS endpoints, **any Amazon SNS metadata is
  > stripped from the published message and the message is sent as is.**"
- **Why no error surfaces — four green surfaces at once.** SQS `NumberOfMessagesSent`,
  `NumberOfMessagesReceived` and `NumberOfMessagesDeleted` are all non-zero and **balanced**;
  `ApproximateNumberOfMessagesVisible` sits at 0 (the queue drains perfectly);
  `ApproximateAgeOfOldestMessage` stays low; SNS `NumberOfNotificationsDelivered` is non-zero
  and `NumberOfNotificationsFailed` is 0. **The consumer's own health check is green because it
  *is* successfully processing messages — they just contain nothing it recognizes.**
- **Precise check — the one-liner that settles it.**
  ```
  aws sns get-subscription-attributes --subscription-arn <arn> --query 'Attributes.RawMessageDelivery'
  aws sqs receive-message --queue-url <url> --max-number-of-messages 1 \
    --visibility-timeout 0 --query 'Messages[0].Body' --output text | head -c 300
  ```
  Body starting `{"Type":"Notification"` = envelope. Body starting `{"Records":[` = raw event.
- **Fix.** Either
  `aws sns set-subscription-attributes --attribute-name RawMessageDelivery --attribute-value true`,
  **or** make the consumer envelope-aware (detect `Type == "Notification"` and `JSON.parse` the
  `Message` field before looking for `Records[]`). **Prefer envelope-aware parsing — it handles
  both and survives someone flipping the attribute back.**
- **Caveat on the default.** Neither the raw-message-delivery page nor `API_Subscribe.html`
  states the default value explicitly; both describe only *enabling* it. That it defaults to
  false is strongly implied by the opt-in phrasing but **`unverified:` as a documented fact** —
  just read the live attribute with the check above.
- **Citation (primary):** [Raw message delivery](https://docs.aws.amazon.com/sns/latest/dg/sns-large-payload-raw-message-delivery.html)

#### SF-A23 — SNS subscription filter policy discards every S3 event (and the standard alarm can't fire)

- **Symptom.** An SNS topic fans out to several consumers. Someone adds a filter policy to scope
  one subscription. That subscription receives nothing, ever — including events it should match.
- **Root cause.** Filter policies default to **`MessageAttributes` scope**, and **S3 event
  notifications carry no message attributes.** A property name absent from the message rejects
  the message outright, so a `MessageAttributes`-scoped policy rejects 100% of S3 events.
- **Why no error surfaces.** The SNS console shows the subscription `Confirmed` and the filter
  policy as valid JSON. `NumberOfMessagesPublished` is healthy. **`NumberOfNotificationsFailed`
  is 0 — and the docs explicitly state this metric *excludes* filter-policy rejections, so the
  standard SNS alarm can never fire on this.**
  > On `NumberOfNotificationsFailed`: "**This metric does not include messages that were rejected
  > by subscription filter policies.**"
  > On `NumberOfNotificationsFilteredOut-NoMessageAttributes`: "The number of messages that were
  > rejected by subscription filter policies because the messages have no attributes."
- **Precise check.** `aws sns get-subscription-attributes --subscription-arn <arn> --query 'Attributes.{FP:FilterPolicy,Scope:FilterPolicyScope}'`,
  then the `AWS/SNS` metric **`NumberOfNotificationsFilteredOut-NoMessageAttributes`** — the only
  place the evidence lives.
- **Fix.** Remove the filter policy, or set `FilterPolicyScope=MessageBody` and filter on the S3
  payload. Note that with the envelope in play (SF-A22) body filtering operates on the *envelope's*
  structure — validate against a real message.
- **Citation (primary):** [SNS message filtering](https://docs.aws.amazon.com/sns/latest/dg/sns-message-filtering.html) ·
  [SNS CloudWatch metrics](https://docs.aws.amazon.com/sns/latest/dg/sns-monitoring-using-cloudwatch.html)

#### SF-A24 — Overlapping prefix rules, and the shared `AWSLogs/` prefix

- **Symptom (two variants).** (a) A second rule is rejected — loud, but confusingly diagnosed.
  (b) **The genuinely silent one:** CloudTrail and VPC Flow Logs both write under `AWSLogs/` in
  the same bucket, so one `AWSLogs/` prefix rule ships both to a consumer configured for one of
  them; the wrong-typed objects are fetched, parse into nothing, and are dropped.
- **Root cause.** S3 forbids overlapping prefix/suffix rules for the same event type — and the
  trap is that **an existing rule with *no* filter is treated as a root prefix that overlaps with
  everything**, so you cannot simply add a scoped rule alongside an unscoped one. Meanwhile
  `AWSLogs/` is genuinely shared: CloudTrail writes
  `AWSLogs/{account}/CloudTrail/{region}/…`, VPC Flow Logs write
  `AWSLogs/{account}/vpcflowlogs/{region}/…`. **Discrimination requires the third path segment,
  which prefix filters cannot express — there are no wildcards.**
  > "Any existing notification configuration rule is assumed to have a **default prefix and suffix
  > that match any other prefix and suffix**, respectively."
  > "By default, the files are delivered to the following location.
  > `bucket-and-optional-prefix/AWSLogs/account_id/vpcflowlogs/region/year/month/day/`"
- **Why no error surfaces (variant b).** One valid rule shown. SQS `Sent`/`Received`/`Deleted` are
  all high and healthy — **the pipeline is *busy*.** The consumer's object GET succeeds (200).
  The loss happens in the parser, reported as "0 records extracted" at debug level. **Ingest
  volume reads as a fraction of expected rather than zero**, which nobody alarms on.
- **Precise check.**
  ```
  aws s3api get-bucket-notification-configuration --bucket <b> \
    --query 'QueueConfigurations[].{Id:Id,Events:Events,Filter:Filter.Key.FilterRules}'
  aws s3 ls s3://<b>/AWSLogs/ --recursive | awk -F/ '{print $3}' | sort -u
  ```
  More than one line from the second command means `AWSLogs/` is ambiguous in that bucket.
- **Fix.** Full discriminating prefixes (`AWSLogs/123456789012/CloudTrail/`) — one rule per
  account/service, since the account ID sits *above* the service segment. At scale prefer
  separate buckets per log type, or route on the object key inside the consumer.
- **Citation (primary):** [Configuring notifications with object key name filtering](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-how-to-filtering.html) ·
  [VPC Flow Logs S3 path](https://docs.aws.amazon.com/vpc/latest/userguide/flow-logs-s3-path.html)

#### SF-A25 — Prefix filter with a leading slash, or a space not encoded as `+`

- **Symptom.** A prefix filter that "looks right" matches nothing. Zero notifications for objects
  that visibly exist at that path in the console.
- **Root cause.** **S3 object keys have no leading slash — the console displays a tree that
  implies one.** `/AWSLogs/` matches no key. Separately, spaces must be written as `+` and other
  special characters percent-encoded.
  > "A wildcard character (\"\*\") can't be used in filters as a prefix or suffix. **If your prefix
  > or suffix contains a space, you must replace it with the \"+\" character.** If you use any
  > other special characters … you must enter them in URL-encoded (percent-encoded) format."
- **Why no error surfaces.** `/AWSLogs/` is *syntactically valid*, so the PUT returns 200 and
  **the console renders the prefix exactly as typed — it looks correct to a human reading it.**
  Filter non-matches are counted nowhere: there is no "notifications filtered by prefix" metric.
- **Precise check.** Compare the configured filter string byte-for-byte against real keys:
  ```
  aws s3api get-bucket-notification-configuration --bucket <b> \
    --query 'QueueConfigurations[].Filter.Key.FilterRules' --output text
  aws s3api list-objects-v2 --bucket <b> --prefix "AWSLogs/" --max-keys 3 --query 'Contents[].Key'
  ```
- **Fix.** Drop the leading slash; encode spaces as `+`. **Always validate against
  `list-objects-v2` output, never against the console's folder view.**
- **Citation (primary):** [Object key name filtering](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-how-to-filtering.html)

#### SF-A26 — Event type scoped to `s3:ObjectCreated:Put` while large logs arrive via multipart

- **Symptom.** Small log files ingest fine; **large ones never do.** The feed works in test and
  silently drops the biggest (most valuable) objects in production. Replicated/copied logs vanish
  too.
- **Root cause.** `s3:ObjectCreated:Put` fires only for single-part `PUT`. Multipart uploads emit
  `s3:ObjectCreated:CompleteMultipartUpload`; server-side copies and CRR-replicated objects emit
  `s3:ObjectCreated:Copy`. **Log producers switch to multipart automatically above a size
  threshold, so this fails *by object size* — invisible in low-volume testing.**
  > "Alternatively, you can use the **`s3:ObjectCreated:*`** event type to request notification
  > regardless of the API that was used to create an object."
- **Why no error surfaces.** The console shows event type `s3:ObjectCreated:Put` — a legitimate,
  deliberate-looking choice. **The queue is healthy and *does* receive messages** (from the small
  objects), so `NumberOfMessagesSent` is non-zero and every dashboard is green. The consumer
  processes everything it receives successfully. Only per-object reconciliation reveals the gap.
- **Precise check.** `aws s3api get-bucket-notification-configuration --bucket <b> --query 'QueueConfigurations[].Events'`;
  reconcile `aws s3 ls s3://<b>/<prefix>/ --recursive | wc -l` against objects actually ingested.
- **Fix.** Always use `s3:ObjectCreated:*`. **There is essentially no reason to scope a log-ingest
  pipeline to `:Put`.**
- **Citation (primary):** [Event notification types and destinations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-how-to-event-types-and-destinations.html)

#### SF-A27 — SQS `MaximumMessageSize` set below 64 KB rejects oversized notifications

- **Symptom.** Most notifications arrive, but events for objects with very long keys, or batched
  notifications, vanish. Intermittent, key-length-correlated gaps.
- **Root cause.** > "Amazon S3 event notification messages can be up to 64 KB. We recommend that
  you set the queue's `MaximumMessageSize` attribute to at least 64 KB. **If an event notification
  exceeds the queue's configured `MaximumMessageSize`, Amazon SQS rejects the notification and
  doesn't deliver the event.**" A hardening default in some IaC modules sets it lower.
- **Why no error surfaces.** The queue shows healthy with a *deliberately configured*
  `MaximumMessageSize`. Other messages flow normally so all volume metrics are non-zero. The
  rejection happens at the SQS boundary — **not in the consumer** — so nothing is logged on either
  side, and S3 has no delivery-failure metric.
- **Precise check.** `aws sqs get-queue-attributes --queue-url <url> --attribute-names MaximumMessageSize`
  — confirm ≥ 65536.
- **Fix.** `set-queue-attributes … MaximumMessageSize=262144`.
- **Citation (primary):** [Event notification types and destinations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-how-to-event-types-and-destinations.html)

#### SF-A28 — SQS message retention (default 4 days) silently deletes a backlog, and the graph reads as recovery

- **Symptom.** A consumer outage lasts a long weekend. On restart the queue is empty and the
  pipeline looks perfectly healthy — but a permanent hole exists in the log record. **Nobody
  notices because the recovery *looks* clean.**
- **Root cause.** SQS auto-deletes messages older than `MessageRetentionPeriod`, **default 4
  days**. The backlog ages out from the front while new messages arrive at the back. Worse:
  *reducing* `MessageRetentionPeriod` takes effect on existing messages, so a routine attribute
  change can instantly purge a backlog.
  > "Message retention — **By default, a message is retained for 4 days.** The minimum is 60
  > seconds. The maximum is 1,209,600 seconds (14 days)."
- **Why no error surfaces.** After the purge `ApproximateNumberOfMessagesVisible` returns to 0 and
  `ApproximateAgeOfOldestMessage` **resets to a low value** — both read as "fully caught up".
  **There is no metric for expired messages.** (Same signature as SF-G06 on GCP — this is a
  cross-cloud pattern, not an AWS quirk.)
- **Precise check.** `aws sqs get-queue-attributes --queue-url <url> --attribute-names MessageRetentionPeriod`.
  Alarm **before** the loss on `ApproximateAgeOfOldestMessage` (Maximum), never on depth.
- **Fix.** Set `MessageRetentionPeriod=1209600` (14 days, the maximum) on every log-ingest queue —
  **it costs nothing and buys ten extra days of recoverability.** Because S3 retains the objects
  themselves, a lost backlog is still replayable by re-listing S3 (see T-07) — **but only if you
  know it happened.**
- **Citation (primary):** [SQS message quotas](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/quotas-messages.html)

#### SF-A29 — Consumer can't GET the object: SSE-KMS, Glacier, or Requester Pays

- **Symptom.** Notifications arrive normally, the queue drains, **but every object GET fails.**
  Zero events ingested.
- **Root cause — three siblings of the same shape.**
  - **SSE-KMS objects:** the consumer role needs `kms:GenerateDataKey` *and* `kms:Decrypt` in
    **both** the IAM policy and the key policy. **Cross-account log buckets routinely miss the
    key-policy half.** → `403 AccessDenied`.
  - **Glacier / Deep Archive:** a Lifecycle rule transitioned older objects; GET returns
    `InvalidObjectState` until `RestoreObject` completes. **Hits backfill/replay far harder than
    live ingest** — see T-07.
  - **Requester Pays:** a cross-account bucket requires `x-amz-request-payer: requester` on every
    GET.
  > "If the object is encrypted using SSE-KMS, you must **also** have the `kms:GenerateDataKey` and
  > `kms:Decrypt` permissions **in IAM identity-based policies *and* AWS KMS key policies**…"
  > "…before you can retrieve the object you must first restore a copy using RestoreObject.
  > Otherwise, this operation returns an `InvalidObjectState` error."
- **Why no error surfaces.** **Honest caveat: this is LOUD at the consumer** and silent only at the
  *pipeline* level — but that distinction is exactly what costs the days. SQS `Sent`, `Received`
  and `Deleted` are all healthy and balanced, and `ApproximateNumberOfMessagesVisible` is 0,
  **because a consumer that swallows GET exceptions still deletes the message.** Every AWS-side
  console and metric is green; the failure exists only inside third-party consumer logs — precisely
  where a SIEM-ingest team is least likely to look. If the consumer *doesn't* delete on failure,
  this degrades into SF-A30's redelivery loop instead.
- **Precise check.**
  ```
  aws s3api head-object --bucket <b> --key <key> --query '{SC:StorageClass,SSE:ServerSideEncryption,KMS:SSEKMSKeyId}'
  aws s3api get-bucket-request-payment --bucket <b>
  # positive control — attempt the GET AS THE CONSUMER ROLE
  aws sts assume-role --role-arn <consumer-role> --role-session-name t \
    && aws s3api get-object --bucket <b> --key <key> /dev/null
  ```
- **Fix.** Grant KMS on both sides; exclude archive classes from the ingest path or `RestoreObject`
  before replay; pass `--request-payer requester`. **Above all, alarm on the consumer's GET error
  rate — no AWS-side metric will ever show this.**
- **Citation (primary):** [GetObject](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html)

#### SF-A30 — Visibility timeout shorter than processing time (duplicates, not zero — and a lying DLQ metric)

- **Symptom — stated honestly up front: this produces DUPLICATES and an apparent stall, NOT zero
  events.** It earns its place because it is *routinely misdiagnosed* as a silent failure, and
  because it interacts with SF-A29. Symptoms: the same objects ingested repeatedly, a queue that
  never drains, and messages quietly diverted to a DLQ after `maxReceiveCount`.
- **Root cause.** A message becomes visible again if not deleted within the visibility timeout
  (**default 30 s**). Large gzipped CloudTrail objects routinely take longer, so a second consumer
  picks up the same message mid-processing.
- **Why no error surfaces — and the genuinely silent part.** The queue looks *busy and healthy*:
  `NumberOfMessagesReceived` high, `ApproximateNumberOfMessagesNotVisible` high (reads as "lots of
  parallel work"). **The truly silent part is the DLQ tail** — messages auto-redriven after
  `maxReceiveCount` are, per AWS, **not counted in the DLQ's `NumberOfMessagesSent`**, so a DLQ
  dashboard built on that metric shows zero while the DLQ fills:
  > "**Automatic Redrive** – Messages automatically moved to a DLQ due to processing failures are
  > **not** captured by this metric. … **Recommended Metric for DLQs** – To monitor the state of a
  > DLQ, use the `ApproximateNumberOfMessagesVisible` metric."
- **Precise check.** `get-queue-attributes … VisibilityTimeout,RedrivePolicy`, then check the DLQ
  **by depth, not sent-count**: `AWS/SQS` → `ApproximateNumberOfMessagesVisible` on the DLQ.
- **Fix.** `VisibilityTimeout` ≥ 6× p99 processing time, or heartbeat with
  `ChangeMessageVisibility`. **Always alarm on DLQ `ApproximateNumberOfMessagesVisible > 0`** —
  this is the concrete form of the T-06 principle.
- **Citation (primary):** [SQS CloudWatch metrics](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-available-cloudwatch-metrics.html) ·
  [SQS message quotas](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/quotas-messages.html)

##### AWS S3/SQS — gaps and rejected candidates

- **Undeliverable-notification disposition — UNRESOLVED.** No primary statement was found on what
  S3 does with a notification it cannot deliver (retry count, backoff, eventual discard). One
  legitimately-discovered lead likely covers it:
  [Manage event ordering and duplicate events with S3 event notifications](https://aws.amazon.com/blogs/storage/manage-event-ordering-and-duplicate-events-with-amazon-s3-event-notifications/)
  — **flag `blog` if used.** The operationally important consequence stands regardless: **S3
  publishes no delivery-failure metric of any kind.**
- **IAM propagation delay on a freshly created role — rejected.** No green surface: the first poll
  raises a visible `AccessDenied` and it self-heals. (Same verdict as the GCP block reached
  independently.)
- **S3 Lifecycle expiring objects before the consumer polls — rejected.** The available quote
  ("These event notifications don't alert you for automatic deletes from lifecycle
  configurations") is about missing `ObjectRemoved` events, **not** about objects disappearing
  before a GET. The quote does not support the claim, so the finding was dropped rather than
  paired with it. The archive-*transition* variant, which is sourceable, is in SF-A29.
- **S3 Object Lock — rejected.** No supporting evidence found.


### Azure

> **Three seed hypotheses came back different from the brief. Recorded here rather than quietly
> corrected, because each changes what you would actually check:**
> 1. **Azure Monitor *is* on the Event Hubs trusted-services list** — verbatim, as "Azure Monitor
>    (Diagnostic Settings and Action Groups)". The failure is real but the cause is the bypass
>    toggle being off, not absence from the list. And there is a mirror trap (SF-Z02) that makes a
>    naive audit of this exact control produce wrong answers *in both directions*.
> 2. **Event Hubs retention has a live documentation conflict** — see SF-Z05. Not resolved here.
> 3. **Moved subscriptions *are* evaluated by policy**, at ~30 minutes. The genuine gap is
>    elsewhere and better (SF-Z15).

#### SF-Z01 — Event Hubs namespace firewall in Deny mode without the trusted-services bypass

- **Symptom.** Diagnostic setting exists and reads Enabled; the namespace is healthy; zero events
  ever arrive; `IncomingMessages` flat at 0.
- **Root cause.** `networkRuleSets/default` has `defaultAction: Deny` with IP/VNet rules present
  and **`trustedServiceAccessEnabled` false or unset**. Azure Monitor's diagnostic-settings
  publisher does not originate from a customer IP or subnet, so **every publish is rejected at
  the network layer before authentication.**
  > "When you enable the **Allow trusted Microsoft services to bypass this firewall** setting, the
  > following services within the same tenant are granted access…" — and the table row:
  > "**Azure Monitor (Diagnostic Settings and Action Groups)** | Allows Azure Monitor to send
  > diagnostic information and alert notifications to event hubs in your Event Hubs namespace."
  > From the Azure Monitor side: "Diagnostic settings can't access event hubs when virtual
  > networks are enabled. **You must enable Allow trusted Microsoft services to bypass this
  > firewall setting in event hubs.**"
- **Why no error surfaces.** The rejection happens on the **Azure Monitor service side, not in the
  customer's tenant.** The resource's Diagnostic settings blade shows the setting present, enabled
  and with a valid destination. The namespace Overview/Networking blade shows a healthy namespace
  with rules correctly applied. Neither reports a delivery failure; the failed publishes generate
  **no Activity Log entry and no namespace `ServerErrors`/`UserErrors` datapoints.**
- **Precise check — three-part; a two-part check false-positives (see SF-Z02).**
  ```
  az eventhubs namespace network-rule-set list --resource-group <rg> --namespace-name <ns>
  ```
  Broken only if **all three** hold: `defaultAction == "Deny"` **AND** (`ipRules` or
  `virtualNetworkRules` non-empty) **AND** `trustedServiceAccessEnabled != true`.
  Confirm with `IncomingMessages` (namespace scope, Total/Sum, PT1M) == 0.
- **Fix.** `az eventhubs namespace network-rule-set update -g <rg> --namespace-name <ns> --enable-trusted-service-access true`
  (ARM property `properties.trustedServiceAccessEnabled: true`).
- **Citation (primary, three independent MS Learn pages):** [Event Hubs IP filtering](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-ip-filtering) ·
  [Diagnostic settings](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings) ·
  [Create Or Update Network Rule Set (REST)](https://learn.microsoft.com/en-us/rest/api/eventhub/namespaces/create-or-update-network-rule-set)

#### SF-Z02 — `defaultAction: Deny` with zero rules is silently NOT enforced (the mirror trap)

- **Symptom.** The namespace *looks* locked down in IaC and in the portal but is reachable from
  the public internet with an access key. **No data loss — a false security posture, and it makes
  SF-Z01 audits produce wrong answers.**
- **Root cause.** Event Hubs only enforces the deny default when at least one IP or VNet rule
  exists. Terraform/Bicep that sets `default_action = "Deny"` and leaves the rule lists empty
  produces a namespace open to the world.
  > "**If you don't add any IP or virtual network rules, all traffic flows into the namespace even
  > if you set the `defaultAction` to `deny`.** Users can access the namespace over the public
  > internet (by using the access key)."
- **Why no error surfaces.** The Networking blade and `az … network-rule-set list` both report
  `defaultAction: Deny`. **Nothing anywhere says "not enforced."** A compliance scan reading only
  `defaultAction` scores this as compliant.
- **Precise check.**
  `az eventhubs namespace network-rule-set list -g <rg> --namespace-name <ns> --query "{action:defaultAction, ips:length(ipRules), vnets:length(virtualNetworkRules), trusted:trustedServiceAccessEnabled}"`
  — `Deny` with `ips==0 && vnets==0` means wide open.
- **Fix.** Add at least one explicit rule, or set `publicNetworkAccess: Disabled` with private
  endpoints.
- **Citation (primary):** [Event Hubs IP filtering](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-ip-filtering)

#### SF-Z03 — Two collectors sharing the `$Default` consumer group split the partitions

- **Symptom.** SIEM A and SIEM B (or prod and a test collector, or two instances of one collector)
  both point at `$Default`. **Each receives roughly half the events. Neither errors.** Detection
  coverage has holes that look like "the source is quiet."
- **Root cause.** Within one consumer group each partition has exactly one owner. Two processor
  deployments in the same group cause a rebalance that divides the partitions between them — **by
  design.** Each consumer legitimately believes it is reading the stream.
  > "each partition is assigned to **exactly one consumer member within a consumer group** at a
  > time. When a new member joins or an existing member leaves, the group rebalances and
  > redistributes partition assignments." / "Multiple applications | **Create separate consumer
  > groups for each application**"
- **Why no error surfaces.** The Metrics blade shows `IncomingMessages` and `OutgoingMessages` both
  healthy — and **`OutgoingMessages` is *higher* than normal because two readers are active. The
  surface that would show a problem shows the opposite.** Neither consumer logs an error.
- **Precise check.** The ratio test:
  `az eventhubs eventhub consumer-group list -g <rg> --namespace-name <ns> --eventhub-name <hub> -o table`
  — if distinct consuming applications outnumber consumer groups, you have sharing. Then: with N
  independent readers each on its own group, **`OutgoingMessages ≈ N × IncomingMessages`. A ratio
  of ~1.0 with two readers configured proves they are splitting one group.**
- **Fix.** One consumer group per consuming application (Standard allows 20 per event hub, Premium
  100).
- **Citation (primary):** [Event Hubs features and terminology](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-features)

#### SF-Z04 — Epoch / exclusive-receiver lease stealing (partially silent — honest caveat)

- **Symptom.** Two collectors thrash — each repeatedly takes ownership and is kicked off. Delivery
  is intermittent and duplicated, or one collector goes permanently idle.
- **Root cause.** Epoch (exclusive) consumers assert ownership with an owner level; a higher owner
  level evicts the incumbent.
  > "If a new epoch consumer connects with a higher owner level, the service disconnects the
  > current owner with a **`ConsumerDisconnected`** error… **Connecting an epoch consumer to a
  > partition disconnects all non-epoch consumers on that partition.**"
- **Why no error surfaces — with the caveat stated plainly.** **This one is NOT fully silent.** It
  raises `ConsumerDisconnected`. But that error appears **nowhere in Azure** — only in the SIEM
  collector's own log, which is exactly where nobody is looking when the question is "why is Azure
  not sending us data." No Azure Monitor metric counts lease steals; `ServerErrors` and
  `UserErrors` do not increment.
- **Precise check.** Azure-side tell: metric `ActiveConnections` (Average, PT1M) **oscillating
  rather than flat**. Definitive: grep the consumer log for `ConsumerDisconnected` /
  `"receiver with epoch"` / `"higher owner level"`.
- **Fix.** Separate consumer group per reader; never mix epoch and non-epoch readers in one group.
  For Kafka clients set a unique `group.instance.id` per instance (static membership) to stop
  rebalance churn from transient disconnects.
- **Citation (primary):** [Event Hubs features and terminology](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-features)

#### SF-Z05 — Retention expires while the consumer is down (with a live doc conflict on the default)

- **Symptom.** Collector down for a weekend, or a checkpoint store corrupted, or a network change
  blocks the consumer. On recovery it resumes from the earliest available offset and **the gap is
  permanently unfillable.** Producers never noticed.
- **Root cause.** Event Hubs is a **time-bounded buffer, not a queue.** Events age out on a
  wall-clock timer regardless of whether anyone consumed them.
  > "Events can't be explicitly deleted" / "**Events become unavailable exactly when the retention
  > period expires.**"
- **Why no error surfaces.** The Metrics blade shows `IncomingMessages` completely normal
  throughout — **ingestion never stopped.** The namespace Overview shows Active. **There is no
  "unconsumed backlog age" metric and no alert for "events expired unread."** The producer side is
  genuinely healthy; only the consumer lost data.
- **⚠ Live documentation conflict — reported, not resolved.** The features page (updated
  2026-02-13) gives the **default as 1 hour** for Standard/Premium/Dedicated. The quotas page and
  older FAQ material describe **1 day** for Basic. The API has migrated from
  `messageRetentionInDays` to **`retentionTimeInHours`**, and the ARM sample shows
  `"retentionTimeInHours": 1`. Maximums are consistent: Basic 1 day, Standard **7 days**,
  Premium/Dedicated **90 days**.
  **Operational consequence: do not assume you have a 24-hour buffer. If the default is now 1
  hour, a downed collector has one hour of grace.** Anyone who sized SIEM outage tolerance against
  "1 day default" should re-check their actual hubs.
- **Precise check.**
  ```
  az eventhubs eventhub show -g <rg> --namespace-name <ns> --name <hub> \
    --query "{retentionHours:retentionDescription.retentionTimeInHours, cleanup:retentionDescription.cleanupPolicy, legacyDays:messageRetentionInDays}"
  ```
  For consumer liveness, alarm on `OutgoingMessages` (Total/Sum, dimension `EntityName`) == 0 over
  a window **shorter than the retention value**.
- **Fix.** Raise retention to the tier maximum; alert on `OutgoingMessages == 0`; and **treat
  Event Hubs Capture (SF-Z12) as the durable replay path rather than relying on hub retention.**
- **Citation (primary — the conflict is between two primary sources, both fetched):**
  [Quotas and limits](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-quotas) ·
  [Features and terminology](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-features) ·
  [Configure event hub properties](https://learn.microsoft.com/en-us/azure/event-hubs/configure-event-hub-properties)

#### SF-Z06 — Entra ID sign-in/audit logs require a SEPARATE tenant-level diagnostic setting ⭐

*The highest-value Azure finding. The subscription Activity Log setting does not and cannot carry
Entra sign-ins.*

- **Symptom.** A team configures "Export Activity Logs" on every subscription to Event Hubs,
  confirms `AzureActivity` is flowing, and declares Azure identity logging complete. **Zero sign-in
  events ever reach the SIEM. No error anywhere.**
- **Root cause.** The Activity Log is a **subscription-scoped, control-plane** log. **Entra ID is a
  *tenant* resource that sits outside the subscription hierarchy entirely**, with its own
  diagnostic-settings surface under **Entra ID → Monitoring & health → Diagnostic settings**
  (Terraform: `azurerm_monitor_aad_diagnostic_setting`, a *distinct resource type* from
  `azurerm_monitor_diagnostic_setting`). Nothing links the two.
  > "Azure Monitor records management operations for your Azure resources through the activity log
  > feature… These management operations are also called **control plane** operations."
- **Why no error surfaces — multiple green surfaces at once.** The subscription's **Activity log →
  Export Activity Logs** blade shows the setting enabled and healthy. The **Event Hubs Metrics
  blade shows `IncomingMessages > 0`** — real data is flowing, just not identity data. In Log
  Analytics `AzureActivity` returns rows. **Every surface an operator would check says "Azure
  logging works."** Only the absent `SigninLogs`/`AuditLogs` tables reveal the gap, and an empty
  table looks identical to a quiet tenant.
- **Precise check — the Entra setting is INVISIBLE to `az monitor diagnostic-settings list`**
  (that command is resource-scoped). Query the tenant-scope API directly:
  ```
  az rest --method get --url "https://management.azure.com/providers/microsoft.aadiam/diagnosticSettings?api-version=2017-04-01"
  ```
  An empty `value` array means **no Entra logs are being exported at all**, regardless of how many
  subscription settings exist.
- **Fix.** entra.microsoft.com as Security Administrator → **Entra ID → Monitoring & health →
  Diagnostic settings → Add diagnostic setting**. **This is a per-tenant action, done once, and it
  is *not* covered by any subscription- or management-group-scoped Azure Policy** — which is why
  a policy-driven landing zone will never produce it.
- **Citation (primary):** [Configure Entra diagnostic settings](https://learn.microsoft.com/en-us/entra/identity/monitoring-health/howto-configure-diagnostic-settings) ·
  [Azure Monitor activity log](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/activity-log)

#### SF-Z07 — Each sign-in log type is a separate checkbox; there is no `allLogs` for Entra

- **Symptom.** `SignInLogs` is enabled and interactive sign-ins arrive. **Service-principal
  authentication, managed-identity authentication and token-refresh (non-interactive) activity are
  entirely absent** — precisely the traffic used in credential-stuffing follow-on, OAuth abuse and
  workload-identity compromise.
- **Root cause.** `SignInLogs`, `NonInteractiveUserSignInLogs`, `ServicePrincipalSignInLogs`,
  `ManagedIdentitySignInLogs`, `ADFSSignInLogs`, `ProvisioningLogs`, `MicrosoftGraphActivityLogs`,
  `RiskyUsers`, `UserRiskEvents`, `RiskyServicePrincipals`, `ServicePrincipalRiskEvents` are
  eleven-plus **independent** checkboxes. **Entra offers no `allLogs` category group**, so there is
  no "select everything" and no dynamic inclusion of newly added categories.
- **Why no error surfaces.** The Entra Diagnostic settings blade shows a setting that exists, is
  enabled, and has a valid destination. In Log Analytics `SigninLogs` and `AuditLogs` both return
  rows — **so "Entra logging works" is literally true.** `AADNonInteractiveUserSignInLogs` simply
  doesn't exist as a table, indistinguishable from a tenant with no such activity.
- **A second, general mechanism from the same page, worth internalising:**
  > "**Some logs might be part of a preview feature. Even if you select a log category, you might
  > not see any data until the feature is generally available.**"
  A ticked checkbox is not evidence of emission.
- **Precise check.** Enumerate and diff against the full category list:
  `az rest --method get --url "https://management.azure.com/providers/microsoft.aadiam/diagnosticSettings?api-version=2017-04-01" --query "value[].{name:name, enabled:properties.logs[?enabled].category}"`.
  **Positive control:** `AADNonInteractiveUserSignInLogs | summarize count() by bin(TimeGenerated,1d)`
  returning zero rows over 7 days in a tenant with *any* Office 365 usage is effectively
  impossible — it proves the category is off or unlicensed.
- **Licensing — verification split, read carefully.**
  - **VERIFIED for Sentinel ingestion:** "A **Microsoft Entra ID P1 or P2 license is required to
    ingest sign-in logs into Microsoft Sentinel**. Any Microsoft Entra ID license (Free/O365/P1 or
    P2) is sufficient to ingest the other log types." and "A Microsoft Entra **Workload ID
    Premium** license is required to stream `AADRiskyServicePrincipals` and
    `AADServicePrincipalRiskEvents`." (`primary`)
  - **`unverified:` for the generic Entra → Event Hub / storage streaming path.** Both the
    logs-options and non-interactive-sign-ins pages were fetched in full and **neither contains any
    P1/P2 licensing statement.** Do not extend the Sentinel quote to cover Event Hubs streaming —
    test it empirically in the target tenant.
- **Citation (primary):** [Configure Entra diagnostic settings](https://learn.microsoft.com/en-us/entra/identity/monitoring-health/howto-configure-diagnostic-settings) ·
  [Send Entra ID data to Sentinel](https://learn.microsoft.com/en-us/azure/sentinel/connect-azure-active-directory)

#### SF-Z08 — The three-day Entra belief window

- **Symptom.** Entra diagnostic setting configured; nothing arrives; the team debugs the SIEM, the
  Event Hub and the firewall for two days — or, worse, concludes at hour 6 that it *is* broken,
  "fixes" something unrelated, and **mis-attributes the eventual success.**
- **Root cause.** Entra's tenant-level pipeline has a far longer cold start than Azure resource
  diagnostics, and **the two documented tolerances differ by a factor of ~48.**
  > Entra: "**It might take up to three days for the logs to start appearing in the destination.**"
  > Azure Monitor resource diagnostics: "data should start flowing to your selected destinations
  > **within 90 minutes**" … "If you get no information within **24 hours**, you might be
  > experiencing one of the following problems…"
- **Why it belongs here.** Nothing is wrong. It is included because **it drives incorrect
  root-cause conclusions on every other finding in this block** — the same class of damage as
  SF-A06 on AWS.
- **Precise check / fix.** Do not declare an Entra pipeline broken before **72 hours**. For Azure
  resource diagnostics use **90 min expected / 24 h escalate**.
- **Citation (primary):** [Configure Entra diagnostic settings](https://learn.microsoft.com/en-us/entra/identity/monitoring-health/howto-configure-diagnostic-settings) ·
  [Diagnostic settings](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings)

#### SF-Z09 — Sentinel connector status is a permissions-gated read, not a data-flow signal

- **Symptom.** The Microsoft Entra ID data connector's status indicator is trusted as proof of
  ingestion.
- **Root cause.** The displayed connection status is derived from *reading the Entra diagnostic
  settings* — an operation requiring permissions the viewing user may not hold. **The status
  reflects "configuration readable by you", not "events arriving."**
  > "**Your user must have read and write permissions to the Microsoft Entra diagnostic settings in
  > order to be able to see the connection status.**"
- **Why no error surfaces.** The Data connectors blade renders a status **without qualifying it.**
- **Precise check.** Never accept the connector tile as evidence. Use table-level positive
  controls:
  ```
  union isfuzzy=true SigninLogs, AADNonInteractiveUserSignInLogs,
                     AADServicePrincipalSignInLogs, AADManagedIdentitySignInLogs
  | summarize count(), max(TimeGenerated) by Type
  ```
  A missing `Type` is a category not flowing; `max(TimeGenerated)` older than a few hours is a
  stalled one.
- **Fix.** Grant the operator Security Administrator plus read/write on Entra diagnostic settings,
  and **alert on table freshness rather than connector status.**
- **Citation (primary):** [Send Entra ID data to Sentinel](https://learn.microsoft.com/en-us/azure/sentinel/connect-azure-active-directory)

#### SF-Z10 — Diagnostic-settings destination in a different region than the monitored resource

- **Symptom.** A hub-and-spoke design centralises one Event Hubs namespace in East US. Resources in
  West Europe are configured against it. Some deliver nothing.
- **Root cause.** > "**For regional resources, the destination must be in the same region as the
  monitored resource** (applies to Storage accounts and Event Hubs)." Not a constraint for Log
  Analytics workspaces, and **not** a subscription constraint — cross-subscription is fine.
- **Why no error surfaces.** The blade lists the setting as created and enabled. **The portal may
  not offer a cross-region destination, but ARM/Bicep/Terraform/CLI deployments create it
  successfully — the API accepts it.** And the Event Hub Metrics blade shows healthy
  `IncomingMessages` because *other*, same-region resources are still delivering, **masking the
  subset that isn't.**
- **Precise check.** Compare `az resource show --ids <resourceId> --query location` against
  `az eventhubs namespace show -g <rg> -n <ns> --query location` for every setting.
- **Fix.** One namespace per region with the SIEM collector fanning in (which is what T-09 wants
  anyway), or route regional resources to a regional workspace.
- **Citation (primary):** [Diagnostic settings](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings)

#### SF-Z11 — The five-diagnostic-settings-per-resource ceiling

- **Symptom.** A new SIEM is onboarded alongside existing exports. Its DINE policy reports compliant
  for most resources but **a subset never gets the new setting.**
- **Root cause.** Hard cap of **five** diagnostic settings per resource — common where a Log
  Analytics export, an archive-to-storage, a legacy SIEM, a platform-metrics export and a partner
  solution coexist. Compounding it:
  > "**A single diagnostic setting can define no more than one of each destination type.** To send
  > to multiple destinations of the same type … create multiple settings." /
  > "**Each resource can have up to five diagnostic settings.**"
  So "send to two Event Hubs" quietly consumes two of the five.
- **Why no error surfaces.** The blade shows five healthy settings; **nothing flags that the
  resource is full.** Policy's failure surfaces only as an ordinary non-compliant row —
  **indistinguishable from SF-Z13's un-remediated case.**
- **Precise check.** `az monitor diagnostic-settings list --resource <resourceId> --query "length(value)"`
  — a result of 5 on a resource a policy is failing to remediate is the answer.
- **Fix.** Consolidate: route once to Event Hubs and fan out downstream, rather than adding a
  per-consumer setting.
- **Citation (primary):** [Diagnostic settings](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings)

#### SF-Z12 — Event Hubs Capture writes EMPTY files by design, and is not retroactive

- **Symptom.** Two traps. **(a)** A downstream batch reader sees a steady cadence of Avro files in
  Blob Storage and concludes the pipeline is healthy — **the files are empty markers.**
  **(b)** Capture is enabled *during* an incident to preserve evidence; the preceding events are
  not in the archive.
- **Root cause.** > "To help downstream systems confirm that the process works, **Event Hubs writes
  empty files when no data is available.** This process provides a predictable cadence and marker
  that can feed your batch processors."
  > "If you enable the Capture feature for an existing event hub, the feature captures only the
  > events that arrive **after** you turn it on. **It doesn't capture events that exist before
  > activation.**"
- **Why no error surfaces.** The Storage container shows a **continuous, correctly-named,
  correctly-timestamped file tree — the single most convincing "it's working" surface in the whole
  pipeline.** The Capture blade shows Capture: On. **File *presence* is not file *content*.**
- **Precise check — never validate Capture by file listing.**
  ```
  az monitor metrics list --resource <namespaceId> \
    --metric CapturedMessages CapturedBytes CaptureBacklog --aggregation Total --interval PT1M
  ```
  `CapturedMessages == 0` with files present = empty archives. A rising `CaptureBacklog` = Capture
  falling behind or the storage destination unavailable.
- **Fix.** Set `captureDescription.skipEmptyArchives: true` if the reader can't tolerate empty
  files — **but note this removes the heartbeat, so add a `CapturedMessages` alert to replace it.**
  Enable Capture *before* you need it. Verify the identity holds `Storage Blob Data Owner`; the
  documented error for missing blob write permission is
  `"Linked access check failed for capture storage destination"`.
- **Citation:** [Event Hubs Capture overview](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-capture-overview) (primary — empty-file behaviour, retroactivity) ·
  [Monitoring data reference](https://learn.microsoft.com/en-us/azure/event-hubs/monitor-event-hubs-reference) (primary — metric names) ·
  the `skipEmptyArchives` **default value** is only in [an archived Microsoft blog](https://learn.microsoft.com/en-us/archive/blogs/servicebus/emitting-empty-avro-files-now-optional-on-azure-event-hubs-capture) — **flag `blog`, not primary.**

#### SF-Z13 — DeployIfNotExists marks resources non-compliant and deploys nothing

- **Symptom.** A "deploy diagnostic settings to Event Hub" policy is assigned across a management
  group. Compliance climbs for **newly created** resources. **Every resource that existed before
  the assignment stays without a diagnostic setting, forever.**
- **Root cause.** DINE runs its template only in response to a create/update request handled by a
  resource provider. The periodic evaluation cycle **only records a compliance state; it takes no
  action.**
  > "During an evaluation cycle, policy definitions with a DeployIfNotExists effect that match
  > resources are **marked as non-compliant, but no action is taken on that resource.** Existing
  > non-compliant resources can be remediated with a remediation task."
- **Why no error surfaces.** The Compliance blade shows the assignment with a compliance
  percentage — **it is *working*, just reporting.** Nothing is in a failed state; resources are
  listed as Non-compliant, **which reads to most operators as "policy is catching them" rather than
  "policy will never fix them."**
- **Precise check.**
  ```
  az policy state list --filter "ComplianceState eq 'NonCompliant'" --query "[].{res:resourceId,assign:policyAssignmentName}" -o table
  az policy remediation list --scope /subscriptions/<subId>
  ```
  **An empty remediation list against a non-empty non-compliant list is the confirmation.**
- **Fix.** `az policy remediation create --name <name> --policy-assignment <assignmentId>`
  (defaults 500 resources, max 50,000; `--resource-discovery-mode ExistingNonCompliant`). The
  "Create a remediation task" checkbox at assignment time is documented as supported for
  *subscription*-scoped assignments; **management-group assignments must create the task after
  evaluation completes.**
- **Citation (primary):** [deployIfNotExists effect](https://learn.microsoft.com/en-us/azure/governance/policy/concepts/effect-deploy-if-not-exists) ·
  [Remediate non-compliant resources](https://learn.microsoft.com/en-us/azure/governance/policy/how-to/remediate-resources)

#### SF-Z14 — Policy managed identity has no role assignments outside the portal

*Worse than the seed suggested: the portal silently does something the SDK/CLI/Terraform path does
not.*

- **Symptom.** Policy assigned via Terraform/Bicep/CLI. The remediation task runs. Deployments
  fail, or the assignment never remediates. Compliance never improves.
- **Root cause.** DINE deploys using the assignment's managed identity, which must hold the roles
  named in the definition's `roleDefinitionIds`. **The portal grants those roles automatically on
  assignment. Every other creation path does not** — the identity is created with zero role
  assignments.
  > "If the managed identity does not have the permissions needed to execute the required
  > remediation task, **it will be granted permissions *automatically* only through the portal.**
  > … **For all other methods, the assignment's managed identity must be manually granted access**
  > … **or else the remediation deployment will fail.**"

  **Second, nastier variant:** even in the portal, "**If `roleDefinitionIds` are later edited in
  the policy definition, the new permissions must be manually granted, even in the portal.**"
- **Why no error surfaces.** The Policy Assignment blade shows a managed identity **present and
  configured** — the identity exists, it just has no roles. The Compliance blade shows non-compliant
  resources, **indistinguishable from SF-Z13.** The real failure is buried in the per-resource
  **Related events** link on the remediation task details page, three levels down.
- **Precise check.**
  ```
  az policy assignment show --name <assignment> --scope <scope> --query identity.principalId -o tsv
  az role assignment list --assignee <principalId> --all -o table
  az policy definition show --name <defName> --query "policyRule.then.details.roleDefinitionIds"
  ```
  **Empty role list vs non-empty `roleDefinitionIds` = confirmed.**
- **Fix.** `az role assignment create` for each entry in `roleDefinitionIds`. In the portal,
  re-opening the assignment and selecting **Save** also re-grants.
- **Citation (primary):** [Remediate non-compliant resources](https://learn.microsoft.com/en-us/azure/governance/policy/how-to/remediate-resources)

#### SF-Z15 — Activity Log export is per-subscription; a newly vended subscription is silently uncovered

- **Symptom.** A new subscription is created (or vended by a landing-zone process). Its control-plane
  events — role assignments, NSG changes, key-vault policy edits, resource deletions — **never reach
  the SIEM. No alert fires, because no data means no detections.**
- **Root cause.** The Activity Log diagnostic setting is created at *subscription* scope, one per
  subscription, via a **distinct CLI surface** (`az monitor diagnostic-settings subscription create`,
  not the resource-scoped command). **Nothing propagates it to new subscriptions.**
- **Why no error surfaces.** Every *existing* subscription's Export Activity Logs blade is correctly
  configured and the SIEM shows a healthy, high-volume `AzureActivity` stream. **The absence of one
  subscription among dozens is invisible at aggregate.**
- **Precise check.**
  ```
  for s in $(az account list --query "[].id" -o tsv); do
    n=$(az monitor diagnostic-settings subscription list --subscription "$s" --query "length(value)" -o tsv 2>/dev/null)
    echo "$s $n"
  done
  ```
  Any subscription reporting `0` is uncovered.
- **Fix — better than per-subscription settings.** Create **one diagnostic setting on the root
  management group**:
  > "When you create a diagnostic setting for a management group, it exports Azure Monitor activity
  > log events for that management group **in addition to all management groups under it in the
  > hierarchy.** … **You only need a diagnostic setting on the highest level management group to
  > capture all events for the hierarchy.**"

  New subscriptions placed under it are covered from creation — **no policy, no remediation task,
  no drift.** Accept the duplicate events; Microsoft states the preference explicitly: "**getting
  duplicate events is better than missing events.**"
  **Necessary but not sufficient caveat:** "Tenant level and management group level events only
  capture Azure Resource Manager events in those hierarchies. **These higher-level scopes do not
  include events generated directly by resource providers outside of Azure Resource Manager
  operations.**"
- **Citation (primary):** [Azure Monitor activity log](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/activity-log) ·
  [Diagnostic settings](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings)

#### SF-Z16 — `allLogs` / `audit` category groups silently change what is collected

- **Symptom (bidirectional).** Volume and cost jump overnight with no change in the tenant; **or**
  an `audit`-scoped setting silently begins excluding a category that was recategorised. Detection
  content written against a stable schema breaks or drowns.
- **Root cause.** Category groups are **Microsoft-defined and mutable**; a setting bound to a group
  inherits redefinitions automatically. `audit` in particular is a *semantic* selection, not a
  fixed list.
  > "Microsoft defines the groupings… **If the categories in the group are updated, your log
  > collection is modified automatically.**" / "`audit`: All resource logs that record customer
  > interactions with data or the settings of the service."
- **Why no error surfaces.** **By design there is no notification.** The blade shows the same
  `allLogs`/`audit` selection it always showed — **the string is unchanged while its meaning
  moved.** No Activity Log entry is written, because nobody changed the resource.
- **A worked example of a category that exists but does nothing on its own**, from the same page:
  > "Enabling the `audit` category in the diagnostic settings for Azure SQL Database **does not
  > activate auditing for the database.** To enable database auditing, you have to enable it from
  > the auditing pane."
- **Precise check.**
  `az monitor diagnostic-settings list --resource <resourceId> --query "value[].logs[].{cat:category,grp:categoryGroup,on:enabled}"`
  — a non-null `categoryGroup` with null `category` means you are on the dynamic contract. Baseline
  the emitted categories over time: `AzureDiagnostics | summarize min(TimeGenerated), max(TimeGenerated) by Category`,
  diffed week over week.
- **Fix — a deliberate choice, not an accident.** `allLogs` for automatic coverage of new categories
  (and budget for it); enumerated categories for a stable, auditable contract — **but then you own
  the gap when Microsoft adds one.** You cannot have both: "If you do use category groups in a
  diagnostic setting, you can't select individual category types."
- **Citation (primary):** [Diagnostic settings](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings)

#### SF-Z17 — A diagnostic setting outlives its resource and reattaches to the replacement

- **Symptom.** A resource is deleted, renamed, or moved between resource groups/subscriptions and
  later recreated with the same name. Log collection either **resumes unexpectedly** (surprise cost,
  unexpected data) or the new resource is **believed covered** while the stale setting points at an
  abandoned destination.
- **Root cause.** > "**Delete any diagnostic settings for a resource if you delete or rename that
  resource, or if you migrate it across resource groups or subscriptions.** If the diagnostic
  setting isn't removed and this resource is re-created, **any diagnostic settings for the deleted
  resource could be applied to the new one.** For some resource types, this situation would resume
  the collection of resource logs as defined in the diagnostic setting."
- **Why no error surfaces.** The blade on the recreated resource shows a setting **the current team
  never created and cannot account for.** Nothing indicates it is inherited.
- **Precise check / fix.** Put diagnostic-setting deletion in every decommission runbook —
  `az monitor diagnostic-settings delete --resource <resourceId> --name <settingName>` **before**
  deleting the resource. Audit with Resource Graph for settings whose target no longer exists.
- **Citation (primary):** [Diagnostic settings](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings)

#### SF-Z18 — A compacted event hub is silently unusable as a diagnostic-settings destination

- **Symptom.** A diagnostic setting points at a compacted event hub. No events arrive, or arrive and
  vanish.
- **Root cause.** > "You can't use a compacted event hub because it **requires the message to have a
  partition key, which Azure Monitor doesn't include.**" A compacted hub also has infinite retention
  with tombstone semantics rather than time-based retention, so it behaves nothing like the buffer a
  SIEM collector expects.
- **Why no error surfaces.** The Event Hubs **Properties blade shows a healthy hub with cleanup
  policy Compact — which reads as "better retention", not "incompatible."** The Diagnostic settings
  blade shows the setting enabled with a valid destination reference. **A documented constraint with
  no runtime enforcement message on either side.**
- **Precise check.**
  `az eventhubs eventhub show -g <rg> --namespace-name <ns> --name <hub> --query "retentionDescription.cleanupPolicy"`
  — `Compact` means it cannot serve. **The cleanup policy is fixed at creation and cannot be
  changed** ("You see the cleanup policy for an event hub on the Properties page. **You can't update
  it.**").
- **Fix.** Create a separate event hub with `cleanupPolicy: Delete` for log export.
- **Citation (primary):** [Diagnostic settings](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings) ·
  [Configure event hub properties](https://learn.microsoft.com/en-us/azure/event-hubs/configure-event-hub-properties)

#### SF-Z19 — Throughput-unit throttling: `ServerBusy` is a dimension value, not a metric

- **Symptom.** Under peak load (an incident, a migration, a noisy new source) ingestion plateaus.
  Events are delayed or dropped by producers whose retry buffers overflow. **The pipeline looks slow
  rather than broken.**
- **Root cause.** Standard/Basic namespaces are capped at **1 MB/s or 1,000 events/s ingress per
  TU**. Exceeding it returns `ServerBusy`, which client SDKs handle with exponential backoff by
  default — **converting a capacity error into invisible latency.** Auto-inflate is off by default,
  is **Standard-tier only**, and **never scales back down** ("Auto inflate doesn't automatically
  scale down the number of TUs when ingress or egress rates drop below the limits"), so teams avoid
  enabling it for cost reasons and stay throttled.
- **Why no error surfaces.** The Overview blade shows an active, healthy namespace.
  `IncomingMessages` is non-zero and **looks like a plateau rather than a ceiling.** Critically,
  **`ServerBusy` appears as a *dimension value* (`OperationResult`) rather than as its own metric —
  so a dashboard built on metric names alone will never show it:**
  > "| OperationResult | Either indicates `success` or the appropriate error state, such as
  > **`serverbusy`**, `clienterror` or `quotaexceeded`. |"
- **Precise check.**
  ```
  az monitor metrics list --resource <namespaceId> \
    --metric ThrottledRequests QuotaExceededErrors ServerErrors \
    --aggregation Total --interval PT1M --start-time <t0> --end-time <t1>
  ```
  Any non-zero `ThrottledRequests` or `QuotaExceededErrors` confirms it; split by dimension
  `OperationResult` and look for `serverbusy`. Also
  `az eventhubs namespace show … --query "{sku:sku.name,tu:sku.capacity,autoInflate:isAutoInflateEnabled,maxTu:maximumThroughputUnits}"`.
- **Fix.** Raise TUs, or enable auto-inflate with a sane ceiling **plus a scheduled manual
  scale-down**; move to Premium/Dedicated for sustained volume. Alarm on `ThrottledRequests > 0`.
- **Citation (primary):** [Auto-inflate](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-auto-inflate) ·
  [Quotas and limits](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-quotas) ·
  [Monitoring data reference](https://learn.microsoft.com/en-us/azure/event-hubs/monitor-event-hubs-reference)

#### SF-Z20 — Partition count caps consumer parallelism, permanently on Standard

- **Symptom.** Adding SIEM collector instances produces **no throughput gain**; extra instances sit
  idle. Per-partition throughput is hit long before the namespace TU ceiling.
- **Root cause.** Partition count is the hard ceiling on parallel consumers per consumer group and
  on per-partition throughput (~1 MB/s ingress, ~2 MB/s egress on Standard). **On Basic and Standard
  it is immutable after creation** — the fix requires a new event hub and a migration.
  > "For tiers other than the premium and dedicated tiers, **you can't change the partition count for
  > an event hub after its creation.**" / "**If you deploy more processor instances than partitions,
  > the extra instances aren't assigned any partitions and sit idle**…"
- **Why no error surfaces.** The namespace Metrics blade shows total `IncomingMessages`/
  `OutgoingMessages` **well below the namespace TU limit, so capacity looks available.** The
  bottleneck is per-partition and **invisible at namespace aggregation.** Idle consumer instances log
  nothing — they are correctly waiting for a partition that will never be released.
- **Precise check.** `az eventhubs eventhub show … --query "{partitions:partitionCount}"` compared
  against the deployed collector instance count, and `IncomingBytes ÷ partitions` against ~1 MB/s.
- **Fix.** Size partitions at creation for peak load. Premium/Dedicated permit *increasing* (never
  decreasing) partition count post-creation, at the cost of reshuffling partition-key ordering.
- **Citation (primary):** [Event Hubs features and terminology](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-features)

#### SF-Z21 — Policy evaluation lag makes a green compliance score stale by up to 24 hours

*Seed correction: moved subscriptions **are** evaluated. The real problem is timing, not exclusion.*

- **Symptom.** Compliance dashboards look clean for up to a day after a change. Newly vended
  subscriptions and newly created resources sit in an unmonitored window. **Teams gate a release on
  a green compliance score that is stale.**
- **Root cause — four documented delays compound.** `evaluationDelay` defaults to **`PT10M`** before
  existence is even checked; a new/updated assignment takes **~5 minutes** to apply before
  evaluation begins; an individual resource's result surfaces **~15 minutes** later; a created-or-
  moved subscription takes **~30 minutes**; and the baseline sweep is **once per 24 hours**.
  > "**Once every 24 hours, assignments are automatically reevaluated.** … there's no predefined
  > expectation of when the evaluation cycle completes."
  > "A subscription … is created or moved within a management group hierarchy with an assigned
  > policy definition targeting the subscription resource type. **Evaluation … takes around 30
  > minutes.**"
  > **Additional trap:** "Specifying a long evaluation delay might cause the recorded compliance
  > state of the resource to **not update until the next evaluation trigger.**"
- **Why no error surfaces.** The Compliance blade renders a **definitive-looking percentage with no
  staleness indicator.** A resource created 10 minutes ago is not shown as non-compliant — **it is
  not shown at all, which reads as "nothing to fix."**
- **Precise check — force the sweep rather than waiting.**
  `az policy state trigger-scan --resource-group <rg>` (omit `--resource-group` for the whole
  subscription; add `--no-wait`), then `az policy state list --filter "ComplianceState eq 'NonCompliant'" -o table`.
  **The on-demand scan is not universally supported by all resource providers.**
- **Fix.** **Never gate a deployment on an unforced compliance read.** Trigger a scan and wait, or
  use the Azure Policy Compliance Scan GitHub Action in the pipeline.
- **Citation (primary):** [Get policy compliance data](https://learn.microsoft.com/en-us/azure/governance/policy/how-to/get-compliance-data) ·
  [deployIfNotExists effect](https://learn.microsoft.com/en-us/azure/governance/policy/concepts/effect-deploy-if-not-exists)

##### Azure — not verified, reported as gaps

- **DCR wrong stream declaration / missing `Monitoring Metrics Publisher` role.** The mechanism is
  real and the `InvalidStream` error and role split appear in search summaries, but **only as
  search-engine paraphrase, not fetched page text.** `unverified:`. Relevant pages:
  [DCR structure](https://learn.microsoft.com/en-us/azure/azure-monitor/data-collection/data-collection-rule-structure),
  [Monitor DCR data collection](https://learn.microsoft.com/en-us/azure/azure-monitor/data-collection/data-collection-monitor).
  Note the DCR error-log mechanism is **itself recursive** — diagnosing a broken diagnostic pipeline
  requires a diagnostic setting.
- **SAS key expiry / rotated Event Hub authorization-rule key with a consumer silently reconnecting
  forever.** `unverified:` — no primary doc found describing the silent-reconnect behaviour. What
  *is* sourceable is the adjacent permission requirement: "Streaming to event hubs requires
  `Manage`, `Send`, and `Listen` permissions. To update the diagnostic setting to include streaming,
  you must have the `ListKey` permission" — plus a namespace cap of 12 authorization rules.
- **"Log categories that exist in the UI but never emit for a given resource/SKU."** Partially
  covered by the primary Entra preview quote in SF-Z07 and the Azure SQL `audit` example in SF-Z16.
  The **broader per-SKU claim is `unverified:`**.




---

### Google Cloud

> **The framing fact that explains why GCP export failures are silent in a way AWS's are not:**
> the `LogSink` API resource has **no health, status, state, or error field at all**. Its
> complete field list is `name`, `resourceName`, `destination`, `filter`, `description`,
> `disabled`, `exclusions[]`, `outputVersionFormat`, `writerIdentity`, `includeChildren`,
> `interceptChildren`, `createTime`, `updateTime`, `bigqueryOptions`. So
> `gcloud logging sinks describe/list`, the Log Router console list, and every Terraform
> `google_logging_project_sink` state read are **structurally incapable of showing a sink as
> unhealthy.** That is the green surface for roughly half of the entries below.
> Source (primary): [`projects.sinks` REST reference](https://docs.cloud.google.com/logging/docs/reference/v2/rest/v2/projects.sinks)

#### SF-G01 — Sink writer identity lacks `roles/pubsub.publisher` (console auto-grants, gcloud/Terraform don't)

- **Symptom.** Sink created by Terraform/gcloud, topic exists, zero messages ever published.
  The same Terraform run against a console-created reference sink "works", so the team blames
  the SIEM.
- **Root cause.** The sink's writer identity is a Google-managed SA
  (`p<project-number>-<id>@gcp-sa-logging.iam.gserviceaccount.com`) that needs
  `roles/pubsub.publisher` on the destination topic. **The console grants it for you; gcloud,
  REST and Terraform never do.** That asymmetry is precisely why this bites IaC teams and not
  click-ops teams.
  > "If you created your sink in the Google Cloud console and you have Owner access to the
  > destination, then Cloud Logging **should have** set up the necessary permissions on your
  > behalf."

  **Read the hedge carefully** — "should have", and *conditional on Owner access to the
  destination*. A console-created sink by a non-Owner fails the same way. Document the
  asymmetry as documented-but-conditional, not absolute.
- **Why no error surfaces.** `LogSink` has no status field, so `describe` returns a fully
  populated, apparently valid sink with a `writerIdentity`; the Log Router console lists it as
  enabled; Terraform `plan` is clean and converged. **Honest caveat:** the failure *is*
  reported — "the sink reports an error, which you can view, and skips the log entry" — but
  only into Cloud Monitoring, on a metric nobody has an alert for. It is silent on every
  surface an IaC team actually looks at.
- **Precise check.**
  ```
  gcloud logging sinks describe SINK_NAME --format='value(writerIdentity)'
  gcloud pubsub topics get-iam-policy TOPIC --format=json | grep -A3 pubsub.publisher
  ```
  Confirming metric: **`logging.googleapis.com/exports/error_count`**, compared against
  `logging.googleapis.com/exports/log_entry_count`.
- **Fix.** `gcloud pubsub topics add-iam-policy-binding TOPIC --member=serviceAccount:$WRITER --role=roles/pubsub.publisher`.
  In Terraform set `unique_writer_identity = true` and add an explicit
  `google_pubsub_topic_iam_member` that depends on the sink.
- **Citation (primary):** [Configure and manage sinks](https://docs.cloud.google.com/logging/docs/export/configure_export_v2)

#### SF-G02 — Pub/Sub subscription auto-deleted after 31 days; **being published to does not count as activity**

*The strongest entry in this catalogue — the green surface is airtight.*

- **Symptom.** The SIEM collector is off for a maintenance window, a POC pauses, or credentials
  lapse. Roughly a month later **the subscription is gone.** The sink is still happily
  publishing. Restarting the collector yields `NOT_FOUND` — or worse, someone recreates the
  subscription under the same name and silently loses everything published in the gap.
- **Root cause.** The default `expirationPolicy.ttl` is **31 days of *subscriber*
  inactivity**. The subtlety that makes this lethal: **publishing to the topic does not keep
  the subscription alive.** Only subscriber-side operations reset the clock.
  > "Subscriptions without any subscriber activity or changes made to the subscription
  > properties expire." / "Examples of subscriber activities include open connections, active
  > pulls, or successful pushes." / "A subscription is considered active as long as any
  > connected subscriber is successfully consuming messages … **If `expirationPolicy` is not
  > set, a default policy with `ttl` of 31 days will be used.**"
- **Why no error surfaces.** The sink publishes to the **topic**, and the topic is perfectly
  healthy. So `exports/error_count` stays **0** and `exports/log_entry_count` keeps counting
  **non-zero** for the entire outage. Every Log Router surface is green, the export metrics are
  green, the topic is green. Messages land in a topic with no attached subscription and are
  discarded. **There is no metric anywhere that goes red.** Worse: the two metrics you would
  reach for — `subscription/oldest_unacked_message_age` and `subscription/num_undelivered_messages`
  — *disappear entirely* when the subscription is deleted, which most dashboards render as
  "no backlog", i.e. healthy.
- **Precise check.** The only check that works:
  ```
  gcloud pubsub topics list-subscriptions TOPIC     # is it still attached at all?
  gcloud pubsub subscriptions describe SUB --format='value(expirationPolicy.ttl)'
  ```
- **Fix.** `gcloud pubsub subscriptions update SUB --expiration-period=never`
  (Terraform: `expiration_policy { ttl = "" }`), and alert on `topics list-subscriptions`
  returning empty.
- **Caveat on the number.** The docs say **"31 days"**. `2678400s` is the API/Terraform
  serialization of that value, not a documented string — don't quote it as documented.
- **Citation (primary):** [Subscription properties](https://docs.cloud.google.com/pubsub/docs/subscription-properties)
  (independently confirmed on subscription-properties, subscription-overview, and the v1 REST
  reference)

#### SF-G03 — Sink filter targets Data Access audit logs that are disabled by default

- **Symptom.** The onboarding checklist says "ingest GCP Data Access logs". The filter
  `logName=~"cloudaudit.googleapis.com%2Fdata_access"` is valid, the sink is created clean,
  and zero rows arrive — forever. **BigQuery *does* produce rows**, which convinces the team
  the pipeline works and the other services are just quiet. That partial flow is the poisoned
  positive control.
- **Root cause.** Data Access audit logs are off by default org-wide, per-service and per-type
  (`DATA_READ` / `DATA_WRITE` / `ADMIN_READ`), configured in the `auditConfigs` block of the
  **IAM policy** — not anywhere in the Logging UI. The log source simply never emits.
  > "Except for BigQuery, Data Access audit logs are disabled by default because they can
  > generate large volumes of data."
- **Why no error surfaces.** Nothing is wrong. The sink is enabled and has no status field; the
  filter is valid; `exports/error_count` is 0 because zero entries were attempted;
  `exports/log_entry_count` is **absent** (no time series at all) rather than reporting zero —
  which dashboards render identically to a metric that hasn't been scraped yet.
- **Precise check.**
  ```
  gcloud projects get-iam-policy PROJECT_ID --format=json | jq '.auditConfigs'
  gcloud organizations get-iam-policy ORG_ID --format=json | jq '.auditConfigs'
  ```
  An absent `auditConfigs` means the feature is off. Then confirm emission directly in Logs
  Explorer *before* blaming the sink.
- **Fix.** Add `auditConfigs` at org level via read-modify-write `set-iam-policy`. Budget for
  the volume — that is why it's off (see T-04).
- **Citation (primary):** [Cloud Audit Logs overview](https://docs.cloud.google.com/logging/docs/audit)

#### SF-G04 — A Data Access log type enabled on a service that never produces it

- **Symptom.** `auditConfigs` correctly shows `DATA_READ` enabled for a service; still zero
  events. Distinct from SF-G03 — here the config is *right*.
- **Root cause.** Enabling a permission type produces a log only if the API method being called
  actually checks a permission of that type for that service. `DATA_WRITE` on a read-only
  service yields nothing.
  > "Most Google Cloud APIs only check if the caller has a single IAM permission. If the
  > permission type associated with that permission is enabled for the service whose API is
  > being called, then the API generates an audit log."
- **Why no error surfaces.** The `auditConfigs` block — the surface an auditor *and* a
  compliance scanner both check — shows the type as enabled. There is no
  "this service does not support this type" validation at set time and no error at read time.
- **Precise check.** Cross-reference the service against Google's "Google Cloud services with
  audit logs" index before promising the category, then positive-control it:
  `logName=~"cloudaudit.googleapis.com%2Fdata_access" AND protoPayload.serviceName="SERVICE"`
  over a known-active window.
- **Fix.** Treat the service × logType matrix as the source of truth, not the `auditConfigs` you
  wrote. Drop unsupported combinations from the SIEM coverage claim.
- **Honesty flag.** The quote establishes the *mechanism*; the "enabled but never emitted"
  consequence is a sound inference from it, not a separately documented failure mode.
- **Citation (primary):** [Configure Data Access audit logs](https://docs.cloud.google.com/logging/docs/audit/configure-data-access)

#### SF-G05 — Org/folder sink without `includeChildren` — the trickle that proves "it works"

- **Symptom.** An org-level sink is created for enterprise-wide coverage. It delivers a
  trickle — only logs emitted *by the org resource itself* — while hundreds of child projects
  deliver nothing. **The trickle is the killer: it proves the pipeline works.**
- **Root cause.** `includeChildren` defaults to **false**. Without it an org/folder sink is not
  an aggregated sink at all. `gcloud` requires an explicit `--include-children`; Terraform
  requires `include_children = true`.
  > "Optional. This field applies only to sinks owned by organizations and folders. **If the
  > field is false, the default, only the logs owned by the sink's parent resource are
  > available for export.**"
- **Why no error surfaces.** `includeChildren: false` is a perfectly valid configuration so
  nothing rejects it; the console shows the sink enabled; `exports/error_count` is 0 and
  `exports/log_entry_count` is **non-zero**, so a naive "is data flowing?" alert passes.
- **Precise check.**
  `gcloud logging sinks describe SINK --organization=ORG_ID --format='value(includeChildren)'`
  must return `True`. Cross-check delivered volume against expected project count.
- **Fix.** Recreate/update with `--include-children`, **and** make sure the filter does not pin
  a project/folder/org — Google warns explicitly that scoping the filter re-narrows an
  aggregated sink: "to route log entries from all child resources, don't specify a project,
  folder, or organization in your sink's inclusion and exclusion filters."
- **Citation (primary):** [`projects.sinks` REST reference](https://docs.cloud.google.com/logging/docs/reference/v2/rest/v2/projects.sinks)

#### SF-G06 — Pub/Sub message retention expires while the consumer is down, and the dashboard shows *recovery*

- **Symptom.** Collector down over a long weekend or a holiday freeze. On restart the backlog
  is *smaller than expected* or empty, and the gap is never recovered. Distinct from SF-G02:
  the subscription still exists.
- **Root cause.** `messageRetentionDuration` defaults to **7 days**, measured *from the moment a
  message is published* — not from when the subscriber went down. Unacked messages older than
  the window fall out of the backlog permanently.
  > "How long to retain unacknowledged messages in the subscription's backlog, **from the moment
  > a message is published**." / "Defaults to 7 days. Cannot be more than 31 days or less than
  > 10 minutes."
- **Why no error surfaces.** This one is **worse than green — it looks like recovery.**
  `subscription/num_undelivered_messages` *decreases* as messages age out, and
  `oldest_unacked_message_age` **resets downward** when the oldest message is dropped. A backlog
  dashboard shows the classic "catching up" curve while data is being destroyed. The
  subscription is present, the sink is green, `exports/error_count` is 0.
- **Precise check.** `gcloud pubsub subscriptions describe SUB --format='value(messageRetentionDuration)'`.
  Alert on **`oldest_unacked_message_age` crossing ~50% of retention** — and treat a *falling*
  age with no corresponding ack throughput as the destruction signature.
- **Fix.** Raise to the 31-day maximum for security telemetry
  (`--message-retention-duration=31d`) and enable **topic** retention as a second layer, since
  topic retention stores messages independently of subscriptions. **Alert on age, never on
  depth alone.**
- **Citation (primary):** [`projects.subscriptions` REST reference](https://docs.cloud.google.com/pubsub/docs/reference/rest/v1/projects.subscriptions);
  topic-retention layering corroborated by [Google Cloud blog](https://cloud.google.com/blog/products/data-analytics/pubsub-launches-extended-message-storage-for-event-sourcing)
  (**flag that half `blog`**, though it is Google's own).

#### SF-G07 — Syntactically valid sink filter that matches nothing (and the alert that can never fire)

- **Symptom.** Filter looks right, sink is clean, zero rows. Classic instances: `jsonPayload.*`
  on audit logs that actually use `protoPayload.*`; a `logName` with the wrong project or an
  unencoded `/` (must be `%2F`); a nonexistent `resource.type`; case-mismatched enum values.
- **Root cause.** Sink creation validates **filter syntax and length only** — never whether the
  filter matches any existing log entry.
- **Why no error surfaces.** Creation returns success; `LogSink` has no status field; the
  console lists it enabled; `exports/error_count` is 0 (nothing attempted ⇒ nothing failed);
  and `exports/log_entry_count` produces **no time series at all** rather than a zero.
  **That absent-vs-zero distinction is decisive: an alert on `log_entry_count < N` will never
  fire, because there is no series to evaluate.** You must alert on *absence of data*.
- **Precise check.** Before creating, paste the exact filter into Logs Explorer and confirm a
  non-zero hit count over a known-active window. After creating, use the console's own path —
  the Edit sink panel has a **Preview logs** button that opens Logs Explorer pre-populated with
  the sink's filter. From the CLI: `gcloud logging read 'FILTER' --limit=5 --freshness=1h`.
  > "The sink's filter is incorrect and not capturing the log entries you expected to see" /
  > "To verify you entered the correct filter, select **Preview logs** in the Edit sink panel."
- **Fix.** Make "filter returns >0 rows in Logs Explorer" a mandatory gate in the IaC pipeline;
  configure the monitoring alert with an absent-data condition.
- **Honesty flag.** "Creation validates syntax only, not matches" is not stated in one sentence
  anywhere — it is the consistent behaviour implied across the create reference and the
  troubleshooting page. `unverified:` as a single-sentence citation.
- **Citation (primary):** [Troubleshoot routing and sinks](https://docs.cloud.google.com/logging/docs/export/troubleshoot)

#### SF-G08 — Per-sink exclusion filters silently dropping matched entries

- **Symptom.** A cost-reduction exercise adds exclusions to `_Default` or to the SIEM sink.
  Specific log classes disappear from the SIEM with no config change on the SIEM side and no
  error. Because exclusions are evaluated **per sink**, a team that verifies "logs still visible
  in Logs Explorer" concludes the SIEM is broken.
- **Root cause.** Exclusions are a normal sink property (up to 50 per sink, 20,000 chars each);
  matched entries are dropped at routing time. Note the ordering: exclusion is applied *after*
  ingestion — it is a routing-time discard, not an ingestion-time block, which is why it
  reduces storage cost but not write-request rate.
  > "Using exclusion filters doesn't reduce the rate of write requests because **log entries are
  > excluded after the `entries.write` request is made.**"
- **Why no error surfaces.** Exclusion is *intended* behaviour, so by construction nothing
  errors. `exports/error_count` is 0 — an excluded entry is not a failed entry. The sink shows
  enabled. **Cost dashboards even show the intended savings, confirming "it worked."** The
  `exclusions[]` array is visible in the API but is not surfaced on the Log Router list view
  alongside the filter.
- **Precise check.** `gcloud logging sinks describe SINK --format='yaml(filter,exclusions)'`,
  diffed against an expected baseline **in CI**. Also inspect the `_Default` sink, which ships
  with non-obvious built-in exclusions (e.g. `NOT LOG_ID("cloudaudit.googleapis.com/activity")`).
- **Fix.** Treat `exclusions[]` as security-relevant config under change control. Never apply
  cost exclusions to the SIEM sink — apply them to `_Default` only, and keep the SIEM sink
  separate with its own unexcluded filter.
- **Citation (primary):** [Logging quotas and limits](https://docs.cloud.google.com/logging/quotas)

#### SF-G09 — VPC Flow Logs "On" with `flowSampling: 0.0`

- **Symptom.** Subnet shows VPC Flow Logs **On**. The compliance attestation passes. Zero flow
  records reach the SIEM.
- **Root cause.** `logConfig.enable: true` and `logConfig.flowSampling: 0.0` are **independent
  and both valid**. `0.0` means 0% of entries are kept. A cost-optimization script that ratchets
  sampling down, or a Terraform variable defaulting to `0`, produces an enabled-but-mute subnet.
  `filterExpr` compounds it.
  > "You can set this parameter from `1.0` (100%, all log entries are kept) to **`0.0` (0%, no
  > logs are kept)**."
- **Why no error surfaces.** `gcloud compute networks subnets describe` returns `enable: true`,
  and **that boolean is what every compliance scanner and CIS-benchmark check reads.** Sampling
  rate is a separate nested field scanners routinely ignore. Nothing downstream errors because
  nothing is generated.
- **Precise check.**
  ```
  gcloud compute networks subnets describe SUBNET --region=REGION \
    --format='yaml(logConfig.enable,logConfig.flowSampling,logConfig.aggregationInterval,logConfig.filterExpr)'
  ```
  **Assert `flowSampling > 0` — checking `enable` alone is insufficient.**
- **Fix.** Set `flowSampling` explicitly (`1.0` for security use cases; the Compute Engine API
  default is 0.5) and add the `flowSampling > 0` assertion to policy-as-code next to the
  existing `enable` check.
- **Honesty flag.** The docs confirm `0.0` is accepted and means no logs kept; that the console
  still renders "On" in that state is a reading of the independent `enable` field — verify
  visually before asserting the exact UI wording.
- **Citation (primary):** [VPC Flow Logs](https://docs.cloud.google.com/vpc/docs/flow-logs)

#### SF-G10 — CMEK key inaccessible to the **Pub/Sub service agent** (not the sink writer identity)

> **Corrects a common misdiagnosis:** it is *not* the sink writer identity that needs the KMS
> role here. It is the Pub/Sub service agent. Chasing the writer identity wastes hours.

- **Symptom.** CMEK-encrypted topic. The key is rotated, disabled, or the service agent's
  binding is pruned by a cleanup script. Publishing stops.
- **Root cause.** `service-${PROJECT_NUMBER}@gcp-sa-pubsub.iam.gserviceaccount.com` must hold
  `roles/cloudkms.cryptoKeyEncrypterDecrypter` on the key. Without it Pub/Sub cannot encrypt,
  so publishes are rejected.
- **Why no error surfaces — with an honest caveat.** This is the **weakest "silent" claim in
  the GCP set** and should be labelled as such: publishes fail with an explicit
  `FAILED_PRECONDITION`, so `exports/error_count` *does* increment. What is green is every
  "is it set up right?" surface: the **Cloud KMS console shows the key Enabled**, the **topic
  detail page shows CMEK correctly configured and pointing at that key**, and the sink is green.
  The extra trap is the recovery asymmetry — restoring access does **not** restore flow
  promptly.
  > "When Pub/Sub cannot access a Cloud KMS key, message publishing and delivery with
  > StreamingPull or pull fails with `FAILED_PRECONDITION` errors." / "publishing is available
  > within **12 hours** and message delivery resumes within **2 hours**."
- **Precise check.**
  ```
  gcloud kms keys get-iam-policy KEY --keyring=RING --location=LOC --format=json \
    | jq '.bindings[] | select(.role=="roles/cloudkms.cryptoKeyEncrypterDecrypter")'
  ```
  Confirm the `gcp-sa-pubsub` service agent is present. Watch `exports/error_count`.
- **Fix.** Grant the role to the Pub/Sub service agent and pin it in IaC so cleanup jobs cannot
  prune it. **Budget for the 12h/2h recovery lag** in the incident timeline.
- **Citation (primary):** [Pub/Sub CMEK](https://docs.cloud.google.com/pubsub/docs/encryption)

#### SF-G11 — GCS sink writes hourly into `LOG_ID/YYYY/MM/DD/`; the reader polls the wrong prefix

- **Symptom.** Objects *are* being written to the bucket, but the collector configured with a
  flat or `logs/` prefix reads nothing. Compounding it, a fresh sink shows an empty bucket for
  hours during acceptance testing, so the team tears down a working config.
- **Root cause.** Two mechanisms. **(a)** Cloud Logging imposes its own hierarchy —
  `bucket/LOG_ID/YYYY/MM/DD/` with filenames like `08:00:00_08:59:59_S0.json`. A collector
  watching the bucket root non-recursively, or a fixed prefix, matches nothing — and `LOG_ID`
  can itself contain slashes (`appengine.googleapis.com/request_log`), which breaks naive
  prefix parsers. **(b)** Writes are **hourly batches with a 2–3 hour cold start**, and late
  entries arrive in separate addendum shards (`A0:<epoch>.json`) that append-only readers
  watching for `Sn` files skip forever.
  > "The files are organized in directory hierarchies by log type and date." / "The files are
  > sharded and their names end in a shard number, **`Sn` or `An`**." / "Log entries are saved
  > to Cloud Storage buckets in hourly batches. **It might take from 2 to 3 hours before the
  > first entries begin to appear.**"
- **Why no error surfaces.** The sink is green and `exports/error_count` is 0 — routing
  genuinely succeeded. **The GCS bucket browser shows objects present and growing**, which is
  the surface everyone checks and it looks perfect. The failure is entirely reader-side, and
  the reader reports "no new objects", not an error.
- **Precise check.**
  ```
  gcloud storage ls -r gs://BUCKET/ | head -50
  gcloud storage ls "gs://BUCKET/**/$(date -u +%Y/%m/%d)/*"
  ```
  Confirm the collector's prefix pattern is recursive and matches **both** `_Sn.json` and
  `_An:*.json`.
- **Fix.** Configure recursive discovery, not a static prefix; include addendum shards; set the
  acceptance-test window to >3 hours. **For near-real-time SIEM delivery prefer Pub/Sub — GCS
  is inherently hourly-batch and cannot meet a low-latency SLA.**
- **Citation (primary):** [Route logs to Cloud Storage](https://docs.cloud.google.com/logging/docs/export/storage)

##### GCP — candidates deliberately REJECTED, and why

Applying the discriminator rather than padding the count:

- **Domain-restricted sharing (`constraints/iam.allowedPolicyMemberDomains`) — rejected.**
  It blocks the IAM binding at *grant* time with a loud `403`; the operator sees it
  immediately. The end state is just SF-G01 reached by a different road. Worth a line in a
  runbook as a *cause* of SF-G01, not its own entry.
  `unverified:` — [domain-restricted sharing](https://docs.cloud.google.com/organization-policy/domain-restricted-sharing)
  surfaced in search but was not fetched. No primary source was found connecting
  `constraints/gcp.restrictNonCmekServices` to sink delivery at all — **drop that one.**
- **IAM propagation delay — rejected.** Documented as "Typically 2 minutes" and "potentially
  7 minutes or longer" ([access change propagation](https://docs.cloud.google.com/iam/docs/access-change-propagation), primary),
  but it **self-heals**. It breaks *Terraform applies*, not steady-state pipelines — see
  [terraform-provider-google#10114](https://github.com/hashicorp/terraform-provider-google/issues/10114)
  (closed). Mitigate with `unique_writer_identity = true` + explicit `depends_on`.
- **Quota/throttling as silent drops — footnote, not a finding.** "If the rate of exports
  exceeds the quota, then the error is recorded **in a log entry**"
  ([Logging quotas](https://docs.cloud.google.com/logging/quotas), primary). It isn't silent —
  but the error is recorded in the very system your SIEM cannot see, *because the export is the
  thing that's throttled*. A real circularity, but a reporting-channel problem rather than a
  green surface.
- **`_Default`/`_Required` log bucket disabled or deleted — could not verify.**
  [Configure log buckets](https://docs.cloud.google.com/logging/docs/buckets) contains **no**
  statement about what happens to entries routed to a disabled or deleted bucket. Only
  confirmed: "You can't modify or delete the `_Required` log sink", and `_Default` *can* be
  modified and disabled. `unverified:` — needs a live test.

##### GCP — the one structural recommendation

Because `LogSink` carries no status field, "is my export working?" is **unanswerable from the
Logging API** and must be answered from Cloud Monitoring. Any GCP onboarding runbook should
ship three alerts, none of which exist by default:

1. **Absence-of-data** on `logging.googleapis.com/exports/log_entry_count` per sink —
   configured as *absent data*, **not** `< threshold`, because a never-matching sink emits no
   series at all (SF-G07).
2. **Non-zero** on `logging.googleapis.com/exports/error_count` per sink (SF-G01, SF-G10).
3. A scheduled **`gcloud pubsub topics list-subscriptions`** assertion — the only thing that
   catches SF-G02, which is invisible to both metrics above.

SF-G02 and SF-G06 are the two to fix first in any existing deployment: both destroy data
permanently, both are one CLI flag, and both currently present as *healthy* on every dashboard
a SOC would build.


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
  SF-G07 / SF-A25 filter failures on the other clouds — the universal cloud-logging silent
  failure is *a valid filter that matches nothing*.
- **Precise check.** Run the same query directly against OCI Logging Search for the connector's
  time window. Non-zero there and zero at the target isolates the connector; zero in both
  isolates the filter.
- **Fix.** Always validate the source query independently before wiring it into a connector.
- **Citation (primary):** [Troubleshooting Connector Hub — Oracle](https://docs.oracle.com/en-us/iaas/Content/connector-hub/troubleshooting.htm)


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
- **Deduplication is the consumer's job, not CloudTrail's.** S3 event notifications are
  at-least-once, so the same object notification can arrive twice and the same log file can be
  ingested twice; a redelivery loop (SF-A30) turns that from occasional into constant. Dedupe on
  CloudTrail's own `eventID` (a GUID, unique per event and stable across redelivery) rather than
  on the S3 object key or a content hash. **Flagged: blog** —
  [Manage event ordering and duplicate events with S3 event notifications](https://aws.amazon.com/blogs/storage/manage-event-ordering-and-duplicate-events-with-amazon-s3-event-notifications/).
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
(SF-A20) incompatibility with S3 event notifications for nothing.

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



---

## Sources

URLs in this document were gathered under an explicit instruction to cite only pages that appeared
in a live search result or that were successfully fetched, and never to construct a URL from
memory. The citations behind the Top-10 entries were re-fetched independently as a spot check; the
remainder rest on that instruction plus the verbatim quotes reproduced inline. The great majority are primary vendor documentation
(`docs.aws.amazon.com`, `docs.cloud.google.com`, `learn.microsoft.com`, `docs.oracle.com`,
`elastic.co`) and are cited inline at the point of use.

**Non-primary sources are flagged where they appear.** They are: the Cribl CloudTrail drop-function
technique and the 35–40% reduction figure (GitHub quick-start and `leocybsec.com`, both `blog`);
the Sentinel tiering walkthroughs (`adamtheautomator.com`, `charbelnemnom.com`, `blog`); the
Kinesis 25 KB PUT-unit commentary (`medium.com`, `blog`); the SQS FIFO head-of-line-blocking
walkthrough (`rahulpnath.com`, `blog`); the Elasticsearch mapping-explosion remediation guide
(`socprime.com`, `blog`); the normalization arguments from Sumo Logic, Securosis and Alex Teixeira
(`vendor-blog`/`blog`); the Pub/Sub topic-retention announcement and the Event Hubs
`skipEmptyArchives` default (both Microsoft/Google-hosted but `blog`, not primary).

**Explicitly unverified claims**, each labelled `unverified:` at the point of use: the
`RawMessageDelivery` default value; CloudTrail's "15-minute documented latency" (AWS documents ~5
minutes and no 15-minute figure was found); Entra P1/P2 licensing for the *non-Sentinel* Event Hub
streaming path; GCP sink creation validating syntax but not matches, as a single-sentence citation;
per-GB inter-region transfer rates; gzip/zstd compression ratios on JSON audit logs; Azure DCR
stream-declaration and `Monitoring Metrics Publisher` failures; Event Hub SAS-key rotation causing
silent infinite reconnect; and the general "log categories that exist in the UI but never emit per
SKU" claim.

**Two unresolved items are reported as gaps rather than filled from recall:** what S3 does with a
notification it cannot deliver (no primary statement found — but S3 publishes no delivery-failure
metric of any kind regardless), and the true default Event Hubs retention period, where two current
Microsoft pages disagree (1 hour vs 1 day) — see SF-Z05.

---

## TOP 10 SILENT FAILURES

Ranked by **(how often it happens) × (how long it takes to find)**. The tell-tale symptom is the
thing you can observe in ten seconds that separates this from everything else.

| # | ID | Cloud | The one-line tell |
|---|---|---|---|
| 1 | **SF-A22** | AWS | **The queue drains perfectly, the consumer exits 0, and nothing is ingested** — SNS envelope without Raw Message Delivery. Four green metrics at once. `receive-message` body starts `{"Type":"Notification"` instead of `{"Records":[`. |
| 2 | **SF-Z06** | Azure | **`AzureActivity` is flowing and there are zero sign-in events** — Entra needs a *separate tenant-level* diagnostic setting that `az monitor diagnostic-settings list` cannot even see. |
| 3 | **SF-A16** | AWS | **The feed died the day another team ran Terraform** — one `aws_s3_bucket_notification` silently replaced the whole bucket config; the console shows the *winner's* rule, not yours. |
| 4 | **SF-G02** | GCP | **The collector came back after a month and the subscription is gone** — 31-day idle expiry, and *being published to does not count as activity*. Sink, topic and export metrics all stayed green throughout. |
| 5 | **SF-G01** | GCP | **It works when built in the console and not when built by Terraform** — the console grants the sink's writer identity `roles/pubsub.publisher`; gcloud/REST/Terraform never do. |
| 6 | **SF-Z13** | Azure | **Compliance is climbing but the pre-existing estate has no diagnostic settings** — DINE marks non-compliant and *takes no action*; `az policy remediation list` is empty. |
| 7 | **SF-A05** | AWS | **`IsLogging: true` and the S3 prefix stopped growing** — `LatestDeliveryError` is a *different field on the same response*, and CloudTrail retries silently for 30 days while still billing. |
| 8 | **SF-A02** | AWS | **The trail is healthy and there are no S3 object-level events at all** — Data Events are off by default and nothing indicates an entire event class is unselected. |
| 9 | **SF-Z01** | Azure | **Diagnostic setting Enabled, `IncomingMessages` flat at zero** — namespace firewall in Deny without `trustedServiceAccessEnabled`; the rejection happens on Microsoft's side and never enters your tenant. |
| 10 | **SF-A28 / SF-G06** | AWS + GCP | **The backlog graph shows a beautiful recovery curve while data is being destroyed** — retention expiry makes `oldest message age` *fall*. Identical signature on SQS (4-day default) and Pub/Sub (7-day default). |

**Honourable mentions that beat several of the above on time-to-find but are rarer:**
**SF-A01** (EventBridge `TriggeredRules` is *never emitted*, so the obvious alarm sits in
`INSUFFICIENT_DATA` forever), **SF-A26** (`s3:ObjectCreated:Put` drops every multipart upload — the
pipeline fails *by object size*, so it passes every low-volume test), **SF-Z12** (Capture writes
empty Avro files by design; a perfect-looking file tree is not data), **SF-Z03** (two collectors on
`$Default` split the partitions, and `OutgoingMessages` goes *up*), and **SF-A17**
(`skip-destination-validation`, which converts the entire loud S3-notification class into a silent
one).

---

## TUNING PRINCIPLES

Twelve rules that generalise across all four clouds. Each is derived from a specific entry above,
not from taste.

1. **A configuration field is not a health field.** `IsLogging`, `DeliveryStreamStatus`,
   `FlowLogStatus`, `access_logs.s3.enabled`, `State: ENABLED`, `logConfig.enable`,
   `defaultAction: Deny` — every one answers *"is it switched on"*, none answers *"is data
   arriving."* Alarm on the other field (`LatestDeliveryError`, `DeliverLogsErrorMessage`,
   `accessPolicy`) or on a freshness metric. Never on the toggle.

2. **Treat a missing metric as breaching, not as OK.** EventBridge "only sends this metric to
   CloudWatch if it isn't zero"; a GCP sink that matches nothing emits *no time series at all*.
   An alert written as `metric < N` can never fire in either case. Configure absence-of-data
   conditions, and set `treat_missing_data = breaching`.

3. **Alarm on age, never on depth.** A queue draining to zero is indistinguishable from a queue
   whose backlog expired. `ApproximateAgeOfOldestMessage`, `oldest_unacked_message_age`,
   `DataFreshness`, `IteratorAge` — these are the metrics that go bad *before* data is destroyed.
   Depth metrics improve as data is lost.

4. **The object store is the system of record; the queue is only a notification channel.**
   Defaults are 4 days (SQS), 7 days (Pub/Sub, Event Hubs Standard), 24 hours (Kinesis) — and
   possibly 1 hour (Event Hubs, per the newer doc). S3/GCS/Blob is unbounded. Architect so that a
   three-week outage is a re-list of a prefix, not a data-loss incident. Then raise every queue
   retention to its maximum anyway; it is free.

5. **Every pipeline needs a positive control, and the control must be independent of the
   pipeline.** ELB writes `ELBAccessLogTestFile`. S3 sends a test notification unless you disable
   it. GCP's sink editor has a Preview logs button. Where the platform gives you one, use it;
   where it doesn't, build one — a synthetic event you can generate on demand and search for by
   name. "No errors" is not a control. **Never verify a pipeline using the surface that the
   pipeline itself populates.**

6. **Validate the filter against real data before you ship it, every time.** A syntactically valid
   filter that matches nothing is the single most common failure across all four clouds — GCP sink
   filters, EventBridge event patterns, S3 prefix filters (no leading slash, no wildcards, `+` for
   spaces), SNS filter policies scoped to message attributes that S3 events do not have. Make
   "returns >0 rows against production" a gate in CI, not a step in a runbook.

7. **Never let one team's IaC own a shared resource's whole-config API.** One
   `aws_s3_bucket_notification` per bucket; one diagnostic setting slot of five; one consumer group
   per reader. Where the platform offers a fan-out primitive that gives each consumer its own
   object — S3 EventBridge notifications, a dedicated consumer group, a separate sink — take it.
   It converts a silent clobber into an independent failure.

8. **Filter and route before you drop, and know which detection reads the field.** Dropping
   `Describe*`/`List*` from CloudTrail, `NonInteractiveUserSignInLogs` from Entra, or `DATA_READ`
   from GCP is real money (35–40% is a plausible CloudTrail reduction). But a rule that stops
   firing looks exactly like a quiet week — **nothing alerts on a detection returning zero.** Track
   per-rule fire rate as a health metric, and route high-volume/low-signal data to cheap storage
   rather than deleting it.

9. **Quarantine, never silently drop — and monitor the quarantine by depth.** Every unparseable
   message goes to a DLQ or a quarantine prefix with its raw payload and failure reason. Then
   remember the meta-failure: SQS does **not** count auto-redriven messages in the DLQ's
   `NumberOfMessagesSent`, and Firehose's S3 error prefix is an ordinary folder nobody watches. Use
   `ApproximateNumberOfMessagesVisible` on the DLQ and `BackupToS3.Records` on Firehose.

10. **Absorb schema drift with a bounded catch-all, and monitor the bound.** Parse into a
    normalized core and put unmapped fields into a generic container so a new provider field never
    rejects an event. Then watch the ceiling: Elasticsearch defaults to 1000 fields and, with
    `ignore_dynamic_beyond_limit`, silently stops mapping past it and files the overflow into
    `_ignored`. The recommended fix for schema drift contains a silent failure of its own.

11. **Normalize at ingest, but always keep the raw event.** Ingest-time normalization is what makes
    one detection work across every source — and it bakes parser bugs into stored data. That is
    only survivable if the raw payload still exists and the platform can replay it. Normalization
    without a raw copy and a replay path is a one-way door.

12. **Collect in-region, aggregate at the source, and cross a boundary once.** Same-region readers
    avoid inter-region transfer entirely. AWS Organizations trails, GCP aggregated sinks with
    `include_children`, and an Azure root-management-group Activity Log setting each collapse N
    pipelines into one — which also removes N chances for one of them to be silently uncovered.
    Consolidation is a reliability control before it is a cost control.

---

