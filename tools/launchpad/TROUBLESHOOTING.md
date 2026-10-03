# No data is arriving — what to check, in order

**Verified end to end 2026-07-30**: AWS account `710271909689` → ACME Demo. One bucket,
five prefixes, five queues, five integrations, one IAM role, one External ID. Real
CloudTrail (54 events), real VPC Flow Logs (104 events) and real S3 access logs
(1 event) all ingested and parsed. Every number and every failure below was observed,
not inferred.

**Start here:** `Abstract side → Troubleshoot → pick the configuration`. It runs steps
1–5 for you and labels each result `abstract` or `aws` so you know which side to work
on. Steps 6–10 need AWS access; the commands are given.

---

## The chain

An object has to survive nine steps. Check them in this order — each one rules out
everything below it.

| # | Step | Owner | How to check |
|---|---|---|---|
| 1 | Configuration is `active` | Abstract | Troubleshoot, or `config_get` |
| 2 | Collector has ever run | Abstract | execution logs exist |
| 3 | What the last run said | Abstract | **read the execution log** — the branch point |
| 4 | Only ONE config on the queue | Abstract | Troubleshoot (scans the tenant) |
| 5 | Abstract can assume the role | Abstract | Validate button |
| 6 | Objects are landing in the bucket | AWS | `aws s3 ls s3://BUCKET/PREFIX/ --recursive` |
| 7 | Notification exists and matches | AWS | `aws s3api get-bucket-notification-configuration --bucket BUCKET` |
| 8 | Producer may write to the queue | AWS | `aws sqs get-queue-attributes --queue-url URL --attribute-names Policy` |
| 9 | Messages arrive / DLQ is empty | AWS | `ApproximateNumberOfMessages` on both queues |

---

## Step 3 is the branch point — read the collector log

The execution log's last line names the outcome, and it decides who owns the problem:

```
Stopped integration X - 2 messages, 1 events were consumed from SQS.
```

| What it says | Meaning | Go to |
|---|---|---|
| `N messages, M events` with M > 0 | **Working.** | — |
| `0 messages, 0 events` | Queue is empty. Nothing is being published. | Steps 6–9 (AWS) |
| `N messages, 0 events` | Objects arrive and do not decode. | `dataformat` / `json_key` (ours) |
| `AccessDenied` | Role assumed, then blocked reading. | Prefix scope, or KMS `kms:Decrypt` |
| `SQS message does not contain valid S3 notification` | The `s3:TestEvent`. **Harmless.** | Ignore exactly one per queue |
| No log at all | Collector never ran. | Step 1, then support |

---

## The five failures that look like nothing is wrong

Each of these was hit for real during the verification run.

### 1. S3 notifications are not retroactive
A notification only fires for objects created **after** it exists. Observed: the bucket
already held real CloudTrail objects, the notification was attached afterwards, and the
queue stayed at **0** forever.

> A brand-new onboarding on a bucket with history looks completely dead, with every
> permission correct.

**Prove it:** `aws s3 cp small.json s3://BUCKET/PREFIX/test.json` — a *new* object. The
backlog needs a separate backfill; it will never replay.

### 2. Two configurations on one queue
SQS delivers each message to exactly **one** reader. Two configurations on a queue split
the stream at random. Every config reports healthy and all of them are missing data.
There is no error anywhere.

**Prove it:** Troubleshoot step 4 scans the tenant for other consumers of that `sqs_url`.
**Fix:** one queue per source. Share the bucket, not the queue.

### 3. The KMS producer grant
If the queue or bucket uses a customer CMK, the **producer** (`s3.amazonaws.com`,
`sns.amazonaws.com` or `events.amazonaws.com`) needs `kms:GenerateDataKey*` in the
**key policy** — not an IAM policy. Without it S3 cannot encrypt the notification, the
message never reaches the queue, **and the DLQ stays empty** because nothing was ever
enqueued to fail.

**Prove it:** `aws kms get-key-policy --key-id KEY --policy-name default` and look for the
service principal. Every CMK path in this app emits the exact statement as a stack output
named `KmsKeyPolicyStatementRequired`.

### 4. `PutBucketNotificationConfiguration` replaces everything
It is not additive. A raw put wipes every existing rule, including the EventBridge flag.
Always read-merge-write — the generated CLI script does.

**And:** S3 rejects the *whole* document with `Configuration is ambiguously defined` if any
two rules overlap in **both** prefix and suffix. An empty suffix matches everything, so
`AWSLogs/` with no suffix collides with `AWSLogs/ + .json.gz`. Observed live. The merge
script now names the conflicting rule instead of letting S3 reject the batch.

### 5. The `s3:TestEvent`
S3 puts one on the queue when the notification is configured. It has no `Records` array,
so the collector logs an error. **The first error in every new queue is this, and it is
harmless** — and it means a test event does *not* prove the wiring works.

---

## Quotas that end a design late

| Limit | Value | Consequence |
|---|---|---|
| **Abstract integrations per tenant** | **30** user-created | Queue-per-source multiplies configs. `HTTP 400 "User has reached limit of 30 for integrations."` arrives at create time — after all the AWS work. Count sources first. |
| CloudTrail trails per region | 5 | A trail-per-team plan dies at six. Use one org trail + prefixes. |
| SNS filter policy | 5 leaf keys, case-sensitive | A filter that matches nothing is indistinguishable from a dead producer. |
| S3 notification rules | overlap must not collide | See failure 4. |

---

## Two things that are *not* problems

- **`ApproximateNumberOfMessages` reading 0 while objects exist.** It is eventually
  consistent, and an active collector drains continuously. Observed: a queue read 0, then
  2, within seconds. Check the configuration's **event count**, not the queue depth.
- **`statistics.event_collected` is lifetime, not per-day.** A large number does not mean
  data arrived today. Compare execution-log timestamps for that.

---

## What one External ID covers

Verified: **one External ID served all eleven stacks** — S3+SQS, SNS fan-out,
EventBridge, S3-export, SQS-only, Kinesis, CloudWatch Logs, CloudWatch Metrics and
cross-account — and all five integrations.

The platform docs recommend a new UUID per role. Both work. The trade-off is blast
radius: one ID is one secret to rotate and one thing to lose; per-role IDs limit what a
leak exposes. Pick deliberately — but **never regenerate an ID after the role is
deployed**, because the trust policy will no longer match and every AssumeRole fails.
