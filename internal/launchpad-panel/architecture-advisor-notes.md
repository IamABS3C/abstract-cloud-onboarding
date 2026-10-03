# Architecture Advisor — architect's memo

Companion to `architecture-advisor.json` (the machine-readable content pack the
Launchpad embeds). Grounded in the validated routing module at
`report-output/s3-sqs-multisource-routing/` (Terraform `routing_mode =
direct|sns|eventbridge`, 8/8 guard tests passing) and the live integration
schemas for `default.aws_s3_sqs_source.1_2_0` / `default.cloudtrail.1_0_6`.

## What was refined vs. the prior module

1. **From module to catalog.** The Terraform module encodes three routing modes
   and rejects the rest in comments. The content pack promotes everything to a
   uniform, verdict-tagged pattern list (10 patterns) so the Launchpad can render
   the rejected options (`shared-queue-multi-config`, `lambda-rerouter`) as
   first-class "avoid" cards with the same failure-mode structure — the *why
   not* is now data, not prose.
2. **Four patterns the module never covered:** EventBridge Pipes (mention-level,
   with the non-obvious trap that a Pipe on a queue is a competing consumer),
   Firehose aggregation (the cost answer for high-rate small events),
   centralized org log-archive (org CloudTrail = ONE source/ONE queue because
   the parser never sees the key — the constraint that hurts everywhere else is
   an advantage here), and bucket-per-source elevated from a README table row.
3. **DLQ design split into its two real layers.** The module builds
   consumer-side redrive DLQs; the pack adds the delivery-side layer
   (EventBridge rule DLQs / SNS subscription DLQs with sender-principal
   policies) and names the direct-mode blind spot explicitly: the S3→SQS hop
   has no DLQ at all, so probe objects are the only verification.
4. **Replay strategies are new** — SQS redrive, synthetic native-envelope
   `SendMessage` (works precisely because Abstract needs only bucket+key),
   in-place self-copy, and EventBridge archive/replay, each with its
   constraint. The module had no replay story.
5. **Backpressure additions:** the module tunes visibility timeout and
   retention but only alarms on DLQs; the pack adds an
   `ApproximateAgeOfOldestMessage` alarm on live queues so a paused consumer is
   caught before 14-day retention silently discards the backlog. Worth
   backporting to the module.
6. **Migration between patterns is now explicit** (three bestPractices
   entries), including the staged direct→EventBridge cutover that exploits the
   flag and QueueConfigurations coexisting, and the "duplicates beat gaps"
   stance for security telemetry.
7. **Filtering semantics normalized into comparison rows** (5 layers, including
   the unusable SNS MessageAttributes scope and the "Abstract config filters on
   nothing" row — putting the platform contract in the same table as AWS makes
   the argument self-evident).
8. **KMS section adds the managed-key trap** (`alias/aws/sqs` can never work
   for service deliveries — uneditable key policy) and the cross-account
   org-trail CMK case, both beyond the module's producer-grant output.

## Open questions

- **EventBridge object-key encoding** remains undocumented; the pack ships the
  3-minute empirical test rather than an answer. Worth running once on a
  scratch bucket and recording the result as a lesson.
- **Do input-transformer failures route to the rule DLQ?** Marked "verify" in
  the pack; determines whether the DLQ is a real safety net for the
  optional-fields trap.
- **Has any `default.cloudtrail` release after 1.0.6 added EventBridge/SNS
  shapes?** Re-check the changelog via `/v2/integrations/versions` each
  release; the transformer-default-on advice stands regardless.
- **Quota freshness:** EventBridge rules-per-bus (300 default?) and
  targets-per-rule (5?), and SNS filter-policy complexity caps are marked
  "verify" — confirm against current AWS quota pages before the Launchpad renders
  them as hard numbers.
- **Platform duplicate handling on mass replay** — the pack says "do not assume
  dedupe"; confirm actual behavior with product before recommending large
  redrives.
- **Multi-region archive buckets:** same-region bucket/queue is an Abstract
  documented requirement; per-region deployment guidance needs a product
  confirm for replicated buckets.

## Five recommendations to put in front of a DevOps team first

1. **Queue-per-source, always.** One bucket, one queue, one role, one Abstract
   configuration. Never point two configurations at one queue — the split is
   silent, arbitrary, and unstable. Every routing pattern is just a way to
   produce the N queues.
2. **Default to direct S3→SQS; switch to EventBridge when the source list
   grows or the bucket is contested — and keep the input transformer ON** so
   the queue payload stays the native S3 envelope every integration parses.
3. **Treat the bucket notification configuration as shared state.** Every
   change is GET→merge→PUT (no conditional write exists), and never enable
   EventBridge with a bare `{"EventBridgeConfiguration":{}}` payload — it
   deletes every other notification on the bucket.
4. **If a CMK is anywhere in the path, fix the key policy first and
   probe-test.** The producer service principal needs
   `kms:GenerateDataKey*`+`kms:Decrypt` in the KEY policy; failure is silent,
   pre-queue, and invisible to every DLQ alarm. Never use `alias/aws/sqs`.
5. **Alarm on both failure directions:** DLQ-not-empty on every DLQ (with real
   alarm actions, not an empty list) and age-of-oldest-message on every live
   queue — then validate the role with `POST /v2/configurations/validate`
   (a real `sts:AssumeRole`) before creating any configuration.
