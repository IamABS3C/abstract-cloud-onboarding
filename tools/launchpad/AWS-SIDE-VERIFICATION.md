# AWS-side verification — CloudTrail → S3 → (SNS) → SQS

Companion to [TROUBLESHOOTING.md](TROUBLESHOOTING.md). That file owns the **Abstract**
side and the **direct S3 → SQS** path, verified live against AWS account `710271909689`
on 2026-07-30. This file covers the **SNS fan-out hops those checks never touch**, plus
the trail itself.

**Provenance:** the SNS/CloudWatch commands below are `unverified:` — assembled from the
Launchpad's verified fact base and AWS API shapes, not executed against a real account in
the 2026-07-30 run. The S3-notification, queue-policy and KMS statements were observed.

---

## 0. Set the variables once

```bash
REGION=us-east-1
BUCKET=my-org-cloudtrail
PREFIX=AWSLogs/                       # org trails: AWSLogs/<ORG-ID>/<ACCT>/...
TOPIC_ARN=arn:aws:sns:us-east-1:111122223333:abstract-cloudtrail
QUEUE_URL=https://sqs.us-east-1.amazonaws.com/111122223333/abstract-cloudtrail
DLQ_URL=https://sqs.us-east-1.amazonaws.com/111122223333/abstract-cloudtrail-dlq
TRAIL=org-cloudtrail
```

---

## 1. Is the trail even delivering? (do this FIRST)

If the trail is broken, S3 never received the object and every check below is wasted.

```bash
aws cloudtrail get-trail-status --name "$TRAIL" --region "$REGION"
```

| Field | Want | If wrong |
|---|---|---|
| `IsLogging` | `true` | Trail is stopped — `start-logging` |
| `LatestDeliveryError` | **absent** | S3 write is failing (bucket policy / KMS on the trail's key). Nothing downstream can work |
| `LatestDeliveryTime` | within ~15 min | See the batching note below |
| `LatestNotificationError` | absent | The trail's own SNS notification (separate from bucket notifications) |

**Batching:** CloudTrail delivers roughly every **5 minutes**, sometimes up to ~15. A
quiet queue for 4 minutes is not a fault. Force a fast, deterministic test with a plain
object instead (§7).

---

## 2. Are objects landing, under the prefix you think?

```bash
aws s3 ls "s3://$BUCKET/$PREFIX" --recursive | tail -20
```

**Org-trail trap:** an organization trail inserts the org ID into the key path —
`AWSLogs/o-abc123def/111122223333/CloudTrail/us-east-1/...`. A prefix rule written for a
single-account trail (`AWSLogs/111122223333/`) matches **nothing**. Read a real key from
the output above and build the prefix from it, never from a template.

---

## 3. The fork that halves the problem — SNS publish vs. deliver

`unverified:` One CloudWatch read tells you which side of SNS is broken. Everything else
follows from it.

```bash
for M in NumberOfMessagesPublished NumberOfNotificationsDelivered \
         NumberOfNotificationsFailed NumberOfNotificationsFilteredOut; do
  echo "== $M"
  aws cloudwatch get-metric-statistics --region "$REGION" \
    --namespace AWS/SNS --metric-name "$M" \
    --dimensions Name=TopicName,Value="${TOPIC_ARN##*:}" \
    --start-time "$(date -u -v-3H +%Y-%m-%dT%H:%M:%SZ)" \
    --end-time "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    --period 300 --statistics Sum --output table
done
```

| Reading | Failure is | Go to |
|---|---|---|
| `Published` = 0 | **Upstream of SNS** — notification missing/wrong, or the topic-CMK grant | §4, §5, §8 |
| `Published` > 0, `Delivered` = 0 | **SNS → SQS** — subscription, queue policy, or queue-CMK grant | §6, §8 |
| `FilteredOut` > 0 | The **filter policy** is eating them | §6 |
| `Failed` > 0 | Delivery attempted and rejected — queue policy or KMS | §6, §8 |

On macOS `date -u -v-3H` is correct; on Linux use `date -u -d '3 hours ago'`.

---

## 4. Does the bucket notification exist — and point at the TOPIC?

```bash
aws s3api get-bucket-notification-configuration --bucket "$BUCKET"
```

- For an SNS fan-out you need a **`TopicConfigurations`** entry, not `QueueConfigurations`.
- `Events` must include `s3:ObjectCreated:*`.
- `Filter.Key.FilterRules` prefix/suffix must match a real key from §2.
- **Not retroactive.** A notification only fires for objects created *after* it exists.
  A bucket full of history plus a fresh notification looks completely dead with every
  permission correct. (TROUBLESHOOTING.md failure #1.)
- **`put-bucket-notification-configuration` replaces the whole document.** If another
  team wrote rules after you, yours may be gone. Always read-merge-write — the
  Launchpad's generated CLI script does.
- S3 rejects the entire document with `Configuration is ambiguously defined` if two rules
  overlap in **both** prefix and suffix. An empty suffix matches everything.

---

## 5. May S3 publish to the topic?

```bash
aws sns get-topic-attributes --topic-arn "$TOPIC_ARN" --region "$REGION" \
  --query 'Attributes.Policy' --output text | python3 -m json.tool
```

Need a statement allowing `sns:Publish` to `Service: s3.amazonaws.com`, conditioned on
**both**:

- `aws:SourceArn` = `arn:aws:s3:::BUCKET`
- `aws:SourceAccount` = the bucket owner's account ID

Both, because S3 bucket ARNs carry no account ID — `SourceArn` alone does not constrain
the account (confused-deputy).

Also check `Attributes.KmsMasterKeyId` here. If it is set, §8 applies to the **topic** key.

---

## 6. Subscription, raw delivery, filter policy

```bash
aws sns list-subscriptions-by-topic --topic-arn "$TOPIC_ARN" --region "$REGION"

SUB_ARN=<from above>
aws sns get-subscription-attributes --subscription-arn "$SUB_ARN" --region "$REGION"
```

| Attribute | Want | Symptom when wrong |
|---|---|---|
| `SubscriptionArn` | a real ARN, **not** `PendingConfirmation` | Zero delivery |
| `Protocol` / `Endpoint` | `sqs` / the queue **ARN** | Zero delivery |
| **`RawMessageDelivery`** | **`true`** | Presents as `N messages, 0 events` — not zero messages. The body arrives SNS-wrapped and the parser can't find the S3 envelope |
| `FilterPolicy` | absent, or verified | Matches nothing → indistinguishable from a dead producer |
| `FilterPolicyScope` | `MessageBody` for S3 keys | Key data is in the body, not attributes |

Filter-policy rules that bite: **5 leaf keys max**, **case-sensitive**, a **list of
matchers is OR** (so prefix + suffix as two matchers is not an AND — use one wildcard
matcher), and object keys are **URL-encoded** in the native S3 envelope (`AWSLogs/` is
fine, but spaces and `=` are not).

Queue policy — the principal is **SNS**, not S3:

```bash
aws sqs get-queue-attributes --queue-url "$QUEUE_URL" --region "$REGION" \
  --attribute-names Policy --output text | python3 -m json.tool
```

Need `sqs:SendMessage` for `Service: sns.amazonaws.com`, `ArnEquals` on
`aws:SourceArn` = the **topic** ARN. (A direct S3→SQS wiring wants
`s3.amazonaws.com` + the bucket ARN instead — mixing these up is common when a path is
converted from direct to fan-out.)

---

## 7. Are messages arriving — measured correctly

**Do not use queue depth, and do not receive from the queue.**

`ApproximateNumberOfMessages` is eventually consistent *and* a healthy Abstract collector
drains continuously, so 0 is the normal reading on a working queue (observed:
0 → 2 within seconds). And `aws sqs receive-message` **steals the message from the
collector** — the object then never gets ingested and you have manufactured the outage you
are debugging.

Measure the *rate* instead:

```bash
aws cloudwatch get-metric-statistics --region "$REGION" \
  --namespace AWS/SQS --metric-name NumberOfMessagesSent \
  --dimensions Name=QueueName,Value="${QUEUE_URL##*/}" \
  --start-time "$(date -u -v-3H +%Y-%m-%dT%H:%M:%SZ)" \
  --end-time "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --period 300 --statistics Sum --output table
```

`NumberOfMessagesSent` > 0 means AWS delivered — the problem is now Abstract-side (go to
TROUBLESHOOTING.md steps 1–5, read the execution log). `Sum = 0` over hours with objects
landing means the chain above is broken.

Check the DLQ too:

```bash
aws sqs get-queue-attributes --queue-url "$DLQ_URL" --region "$REGION" \
  --attribute-names ApproximateNumberOfMessages RedrivePolicy
```

An **empty DLQ is not good news** — the KMS failures in §8 fail *before* enqueue, so
nothing is ever there to fail. And each DLQ needs its own queue policy for the sending
principal or it silently drops.

**The deterministic test:** drop a *new* object and watch §7's metric.

```bash
echo '{"test":1}' > /tmp/t.json
aws s3 cp /tmp/t.json "s3://$BUCKET/${PREFIX}test.json"
```

A test object proves wiring; the `s3:TestEvent` does not (§9).

---

## 8. The two KMS producer grants — the signature silent failure

If a customer-managed key is in play, there are **two** grants, in **key policies** (an
IAM policy on the role does not substitute for a cross-account CMK):

| Key | Principal to grant | Actions |
|---|---|---|
| **Topic** CMK | `s3.amazonaws.com` | `kms:GenerateDataKey*`, `kms:Decrypt` |
| **Queue** CMK | `sns.amazonaws.com` | `kms:GenerateDataKey*`, `kms:Decrypt` |
| **Bucket** CMK | the **Abstract role ARN** | `kms:Decrypt` (for `GetObject`) |

Either producer grant missing → the message is never enqueued, the DLQ stays empty, no
alarm fires, and every policy you can read looks correct.

```bash
aws kms get-key-policy --key-id "$KEY_ID" --policy-name default \
  --region "$REGION" --output text | python3 -m json.tool
```

```json
{
  "Sid": "AllowSNSToUseKey",
  "Effect": "Allow",
  "Principal": {"Service": "sns.amazonaws.com"},
  "Action": ["kms:GenerateDataKey*", "kms:Decrypt"],
  "Resource": "*",
  "Condition": {"ArnLike": {"aws:SourceArn": "arn:aws:sns:REGION:ACCOUNT:TOPIC"}}
}
```

For an **org trail** the CMK often lives in the management account while the bucket lives
in log-archive — the key-policy edit happens where the **key** lives.

Every CMK path in the Launchpad emits this statement as a stack output named
`KmsKeyPolicyStatementRequired`.

---

## 9. Two readings that are not faults

- **`s3:TestEvent`** — S3 puts one on the queue when the notification is created. It has
  no `Records` array, so the collector logs an error. The first error in every new queue
  is this one, it is harmless, and it means a test event does **not** prove the wiring.
- **A DLQ at 0** — see §8.

---

## Ownership boundary

| Evidence | Owner |
|---|---|
| `NumberOfMessagesSent` = 0, objects landing | **AWS** — §4–§8 |
| `NumberOfMessagesSent` > 0, config shows `0 messages` | **Abstract** — collector/role/queue-URL mismatch, or two configs on one queue |
| `N messages, 0 events` | **Abstract-side parsing** — or `RawMessageDelivery=false` (§6) |
| `AccessDenied` in the execution log | Prefix scope on `s3:GetObject`, or bucket-CMK `kms:Decrypt` |

Abstract-side steps live in [TROUBLESHOOTING.md](TROUBLESHOOTING.md); the Launchpad's
**Troubleshoot** screen runs steps 1–5 automatically and labels each result `abstract` or
`aws`.
