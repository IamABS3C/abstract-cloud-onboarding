# Abstract Security — AWS Templates

CloudFormation and Terraform to route AWS telemetry into Abstract Security: CloudTrail,
VPC Flow Logs, WAF, Security Lake, CloudWatch Logs and Kinesis — over S3+SQS, SNS,
EventBridge or Kinesis.

---

## The AWS fact that decides your architecture

**One SQS queue cannot serve multiple source types.** It fails on three separate walls, so
"just point everything at one queue" is not an option however appealing it looks.

What *does* work is collapsing **one source type across many accounts** using an AWS
Organizations trail. That is the pattern to reach for, and roughly eight queues cover the
whole of AWS.

## Templates

| Template | Source | Notes |
|---|---|---|
| `abstract-aws-s3sqs.yaml` | Any S3-delivered log | The workhorse — CloudTrail, VPC Flow, ALB, and most others |
| `abstract-aws-cloudwatch-logs.yaml` | CloudWatch Logs | Subscription filter → destination |
| `abstract-aws-kinesis.yaml` | Kinesis Data Streams | For sources that already stream |
| `abstract-aws-waf-security-lake.yaml` | WAF / Security Lake | Parquet-aware |
| `abstract-iam-role-s3-sqs.yaml` | — | Cross-account role only, when the buckets and queues already exist |
| `abstract-helper.yaml` | — | Shared helper resources |
| `abstract-aws-master.yaml` | Many at once | Nested stacks — **read the hosting note below** |

Worked examples for each source shape are in `templates/aws/examples/`.

## Four ways to deploy

**1. A single template, directly.**

```bash
aws cloudformation deploy \
  --template-file templates/aws/cloudformation/abstract-aws-s3sqs.yaml \
  --stack-name abstract-cloudtrail \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides AbstractAWSAccountId=<id> ExternalId=<id> ...
```

**2. Terraform**, if that is your house standard — `templates/aws/terraform/`, with worked
examples for `direct-existing-bucket`, `eventbridge` and `multi-source`, and guard tests in
`tests/guards.tftest.hcl`.

**3. StackSet, for many accounts at once** — `scripts/stackset.sh`. Bind it to an
Organizational Unit and **accounts created later are enrolled automatically**, because they
are born inside that scope.

**4. The master nested stack**, for several sources in one pass.

> **The master template needs its children on S3 first.** CloudFormation resolves a nested
> stack's `TemplateURL` from an S3 URL — a raw GitHub URL will not work. `TemplateBaseUrl`
> is therefore a required parameter with no default, and `scripts/publish.sh` exists to
> stage the child templates:
>
> ```bash
> scripts/publish.sh --bucket my-cfn-bucket --create-bucket --region us-east-1
> aws cloudformation deploy --template-file templates/aws/cloudformation/abstract-aws-master.yaml \
>   --parameter-overrides TemplateBaseUrl=https://my-cfn-bucket.s3.amazonaws.com/abstract ...
> ```
>
> Single templates have no such constraint — deploy those straight from a local file.

`scripts/discover.sh` inventories what already exists in the account before you deploy
anything, and `scripts/deploy.sh` drives the interactive path.

---

## Before you deploy: the External ID problem

The Abstract assume-role principal is **per tenant**, not one shared vendor account, and
`AbstractAWSAccountId` is a supplied parameter in every template — never a baked-in
constant. The Terraform module guards it with a `SET_ME` sentinel so a forgotten value
fails loudly rather than silently building a role that trusts nobody.

**The common stall:** the person with AWS deploy rights and the person with Abstract tenant
access are usually different people, and each pass through the Abstract UI regenerates the
External ID — so the two sides never agree. Mint the External ID once, hand it to whoever
builds the role, and use that same value on both sides.

## What to check when nothing arrives

- **`0 messages` on the queue** means the producer side is wrong — nothing is being
  delivered to S3, or the notification is not firing. That is an AWS-side problem.
- **`N messages, 0 events`** means delivery works but the objects are empty or
  unparseable. That is a content problem.

The distinction saves a lot of time, because the two have completely different fixes.

---

## Layout

```text
templates/aws/
  cloudformation/   7 stack templates
  terraform/        Module, examples and guard tests
  examples/         Worked per-source parameter sets
  scripts/          discover · deploy · publish · stackset
  docs/             Architecture, sources, deployment, security
```

## Provenance

Every artifact declares how well it is evidenced — `deployed`, `planned`, `validated`,
`schema-reviewed`, or `cited`. Treat anything below `deployed` as needing your own
verification in your own account.

Licensed under Apache 2.0.
