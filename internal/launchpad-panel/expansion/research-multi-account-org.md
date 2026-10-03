# Multi-account, AWS Organizations, cross-account — Launchpad expansion research

**Scope.** What the Launchpad must generate when the bucket, the queue, the role, and the
human with deploy rights are in *different* AWS accounts. Delta-only: everything already in
[`data/architecture-advisor.json`](file:///Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/data/architecture-advisor.json) is referenced by
gotcha/pattern id, never re-derived (`central-log-archive`, `kms-producer-key-policy`,
`notification-replace`, `overlap-semantics`, `list-bucket-prefix-condition`,
`zero-events-diagnosis`, `direct-hop-has-no-dlq`). The competitor StackSet survey in
[`panel/research.md`](file:///Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/research.md) §1.2/§1.3/§1.6 is not repeated.

**The reduction.** Abstract has exactly one org-relevant fact: *one configuration == one SQS
queue, `sqs_url` is the only selector.* So every estate shape collapses to two questions —
**how many queues does this shape produce**, and **which account does each leg live in**.
Account topology is an AWS-side problem that changes the *policy legs*, not the Abstract
object count. Answer those two and the generator set falls out.

---

## 1. Estate shapes → queue count → what the Launchpad must emit

| # | Shape | Where logs land | Abstract **configs** | Role account | Launchpad coverage today |
|---|---|---|---|---|---|
| A | Single account | own bucket | 1 per source | same | ✅ `gen_cfn` `s3-new` / `s3-existing` / `multisource` |
| B | Org CloudTrail → log-archive account | `AWSLogs/<o-orgid>/<acct>/CloudTrail/<region>/…` | **1 total** — never 1/member | archive | ✅ (advisor `central-log-archive`) |
| C | Per-account trails, N accounts | N buckets, N accounts | **N** | N roles | ❌ StackSet + N-config batch |
| D | Control Tower / Landing Zone | `aws-controltower-logs-<acct>-<region>` | 1 | archive | ⚠ notification ownership (§6) |
| E | Bucket in A, queue in B, role in C | split | 1 | C | ❌ **three-account triangle** (§3) |
| F | Delegated administrator (CloudTrail/GuardDuty/SecurityHub) | delegated-admin acct | 1 | that acct | ✅ once you know *which* account |
| G | Security Hub / AWS Config org aggregation → S3 | export bucket | 1 per export | export acct | ✅ generic `aws_s3_sqs_source` + custom parser (no managed integration exists) |
| H | Multi-region archive replicas | 1 bucket/region | **1 per region** | per region | ❌ region fan-out (queue must be same region as bucket — §3 leg 8) |

**Config-count formula:** `configs = Σ (bucket × source-type × region)`. Member-account count
never appears. Shape B is the single highest-leverage message to a customer: *one org trail
= one queue = one configuration, because CloudTrail carries `recipientAccountId` in-band and
the parser never sees the object key* (advisor `parser-never-sees-key`).

Org-trail prefix layout is fixed: `AWSLogs/o-orgid/accountid/…`, "a folder named with the
organization ID, and subfolders named with the account IDs for each account"
([CloudTrail org trails](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/creating-trail-organization.html)).
A prefix of `AWSLogs/o-` cleanly separates org-trail objects from same-bucket per-account
trails (`AWSLogs/<acct>/`) — useful when both exist in one archive bucket.

---

## 2. Who runs what, where

| Actor / account | Must hold | Creates | Cannot do |
|---|---|---|---|
| **Management account** | `organizations:*`, StackSets trusted access | org trail, SCPs/RCPs, self-managed StackSet to itself | receive a *service-managed* StackSet stack (§7) |
| **Delegated administrator** (CloudTrail) | `AWSCloudTrail_FullAccess` or equiv | create/manage org trails | remove accounts from the org |
| **Delegated administrator** (StackSets) | registered via Organizations | deploy to **any** account in the org | be scoped — "The management account can't limit delegated administrator permissions to deploy to specific OUs or StackSet operations" ([docs](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stacksets-orgs-associate-stackset-with-org.html)) |
| **Log-archive account owner** | `s3:PutBucketNotification`, `s3:PutBucketPolicy` | bucket policy leg, notification (merge-safe) | usually is *not* the security team |
| **Queue account owner** | `sqs:*` on the queue | queue + queue policy (both legs) | |
| **Role account owner** | `iam:CreateRole` (+ boundary if SCP-required) | trust policy + identity policy | |
| **KMS key owner** | `kms:PutKeyPolicy` | key-policy grants (§3 legs 6–7) | be substituted by an IAM policy — cross-account KMS **requires** the key policy |
| **Security / Abstract lane** | Abstract API key only | External ID, validate, create | anything in AWS |

In the worst realistic case that is **five** different humans. The Launchpad's prep-pack →
handoff contract already solves two-lane; multi-account needs an **N-lane artifact split** (§9).

---

## 3. The three-account triangle — every leg, verbatim

Bucket in **A**, queue in **B**, Abstract role in **C**, Abstract's per-tenant account **X**.

| # | Leg | Lives in | Statement (essentials) | Missing → symptom |
|---|---|---|---|---|
| 1 | Role trust policy | C | `Principal:{AWS:"arn:aws:iam::<X>:root"}`, `sts:AssumeRole`, `Condition StringEquals sts:ExternalId` | `validate` fails **loudly** — AccessDenied at AssumeRole |
| 2 | Role identity policy | C | `s3:GetObject` on `arn:aws:s3:::<A-bucket>/<prefix>*`; `s3:ListBucket` on bucket; `sqs:ReceiveMessage/DeleteMessage/ChangeMessageVisibility/GetQueueAttributes` on B's queue ARN; `kms:Decrypt` on both keys | AccessDenied on that one call only |
| 3 | **Bucket policy** | **A** | `Principal:{AWS:"arn:aws:iam::<C>:role/<RoleName>"}`, `s3:GetObject` + `s3:ListBucket` | **`validate` PASSES**, queue fills, GetObject 403 → §8 |
| 4 | Queue policy — producer leg | B | `Principal:{Service:"s3.amazonaws.com"}`, `sqs:SendMessage`, `ArnLike aws:SourceArn = arn:aws:s3:::<A-bucket>`, `StringEquals aws:SourceAccount = `**A** (bucket owner, *not* B) | S3 drops silently — no DLQ on that hop |
| 5 | Queue policy — consumer leg | B | `Principal:{AWS:"arn:aws:iam::<C>:role/<RoleName>"}`, the four `sqs:` actions | 0 messages consumed, queue depth climbs |
| 6 | Object CMK key policy | key owner (often mgmt acct for org trails) | role in C: `kms:Decrypt`, `kms:DescribeKey` | AccessDenied **only on encrypted objects** — partial failure |
| 7 | Queue CMK key policy | key owner | `s3.amazonaws.com`: `kms:GenerateDataKey` + `kms:Decrypt`; role in C: `kms:Decrypt` | silent drop *before* the queue (advisor `kms-producer-key-policy`) |
| 8 | Region | — | "The Amazon SQS queue must be in the same AWS Region as your Amazon S3 bucket" ([S3 destinations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-how-to-event-types-and-destinations.html)) | `PutBucketNotification` rejected; cross-region needs SNS in the bucket's region |

**The asymmetry that breaks people.** Same-account, leg 2 alone is sufficient. Cross-account,
legs 2 **and** 3 are both mandatory: *"In cross account access, a principal needs an `Allow` in
the identity policy **and** the resource-based policy"*
([IAM cross-account](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies-cross-account-resource-access.html)).

**The bug this exposes in the current generators.**
- [`launchpad.py:297`](file:///Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py), `:506`, `:622` emit `'aws:SourceAccount': !Ref 'AWS::AccountId'`
  — correct only when the stack is deployed *in the bucket owner's account*. AWS's own example
  uses the placeholder `bucket-owner-123456789012`
  ([grant destinations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/grant-destinations-permissions-to-s3.html)).
  Same defect in `gen_cli` (`launchpad.py:976-979`, `ACCT=$(aws sts get-caller-identity …)`) and in
  `templates_tf/main.tf:163,282` / `outputs.tf:119` (`data.aws_caller_identity.current.account_id`).
  Fix: a `BucketOwnerAccountId` parameter defaulting to `AWS::AccountId`.
- `_cfn_role_s3_existing` ([`launchpad.py:371`](file:///Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py)) emits leg 2 and **no bucket-policy
  artifact at all**. There is no `AWS::S3::BucketPolicy` resource anywhere in the codebase.
- No `PermissionsBoundary`, no `RoleName`, no `Path` on any generated role (§5, §6).

**Ordering constraint (hard).** Leg 3 names the role ARN; IAM transforms a role ARN in a
resource-based policy to the role's **unique principal ID** on save, and *"if you delete the
role, then you break the relationship… the new role has a new principal ID that does not match"*
([Principal element](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_principal.html)).
So: **create the role in C first, then apply the bucket policy in A**, and re-save the bucket
policy after any role recreate. Also, *"You cannot use a wildcard to match part of a principal
name or ARN"* — so a bucket policy cannot say `role/abstract/*` in `Principal`.

**Legs 6 and 7 in full — the two that fail silently.** Both are *key policies*, in the account
that owns the key. Cross-account KMS **cannot** be granted by an IAM policy in C alone.

Leg 6 — object CMK (org-trail CMK usually lives in the **management** account, not the archive account):

```json
{ "Sid":"AbstractRoleDecryptLogObjects","Effect":"Allow",
  "Principal":{"AWS":"arn:aws:iam::<C>:role/abstract/AbstractIntegrationRole"},
  "Action":["kms:Decrypt","kms:DescribeKey"],"Resource":"*" }
```
Add `"kms:ViaService":"s3.<region>.amazonaws.com"` as a `StringEquals` condition to keep the grant
scoped to S3 reads. Org-scale variant: `Principal:"*"` + `ArnLike aws:PrincipalArn
arn:aws:iam::*:role/abstract/*` + `StringEquals aws:PrincipalOrgID` (same caveat as above).

Leg 7 — queue CMK, **two statements**, and the producer half is the silent one:

```json
[
 { "Sid":"S3ProducerGenerateDataKey","Effect":"Allow",
   "Principal":{"Service":"s3.amazonaws.com"},
   "Action":["kms:GenerateDataKey","kms:Decrypt"],"Resource":"*",
   "Condition":{"StringEquals":{"aws:SourceAccount":"<A>"},
                "ArnLike":{"aws:SourceArn":"arn:aws:s3:::<A-bucket>"}} },
 { "Sid":"AbstractRoleDecryptQueueMessages","Effect":"Allow",
   "Principal":{"AWS":"arn:aws:iam::<C>:role/abstract/AbstractIntegrationRole"},
   "Action":["kms:Decrypt"],"Resource":"*" }
]
```
The producer statement is AWS's own verbatim shape from
[grant destinations → AWS KMS key policy](https://docs.aws.amazon.com/AmazonS3/latest/userguide/grant-destinations-permissions-to-s3.html)
(`kms:GenerateDataKey` + `kms:Decrypt` for `s3.amazonaws.com`); the `SourceAccount`/`SourceArn`
conditions are the confused-deputy hardening AWS documents for the queue policy and are equally
correct here. Substitute the **regionalized** principal (`s3.<region>.amazonaws.com`) if the
bucket is in an opt-in region and the queue is not (§6). If SNS is in the chain, the same two
statements are needed for `sns.amazonaws.com` on the topic's key.

**Org-scale workaround (recommended for shape C).** Use `Principal:"*"` plus conditions:

```json
{ "Sid":"AbstractOrgRoles","Effect":"Allow","Principal":"*",
  "Action":["s3:GetObject","s3:ListBucket"],
  "Resource":["arn:aws:s3:::BUCKET","arn:aws:s3:::BUCKET/AWSLogs/*"],
  "Condition":{ "ArnLike":{"aws:PrincipalArn":"arn:aws:iam::*:role/abstract/*"},
                "StringEquals":{"aws:PrincipalOrgID":"o-EXAMPLE"} } }
```

Survives role recreate ("AWS does not convert condition key ARNs to IDs… permissions persist
if you delete the role and then create a new role with the same name") and needs no edit per
account. **Caveat, quote:** *"Identity-based policy types, such as permissions boundaries or
session policies, do not limit permissions granted using the `aws:PrincipalArn` condition key
with a wildcard (\*) in the `Principal` element, unless the identity-based policies contain an
explicit deny."* → pair it with `aws:PrincipalOrgID` and the `/abstract/` path, never ship the
`ArnLike` alone.

---

## 4. Object ownership — the trap nobody checks

If bucket A receives objects **written by a different account** and Object Ownership is
`Object writer` (or `Bucket owner preferred` without the `bucket-owner-full-control` ACL),
*"The AWS account that uploads an object owns the object"* — and A's bucket policy then does not
grant read on those objects ([Object Ownership](https://docs.aws.amazon.com/AmazonS3/latest/userguide/about-object-ownership.html)).
Leg 3 is present and correct, and GetObject still 403s. Discriminator: **some** objects readable,
others not, split by writing account.

| Situation | Ownership setting | Safe? |
|---|---|---|
| Bucket created after Apr 2023 defaults | `Bucket owner enforced` (ACLs disabled) — "the bucket owner owns all the objects" | ✅ |
| CloudTrail / ELB / VPC-Flow service delivery | writes with `bucket-owner-full-control` | ✅ |
| Third-party exporter, partner account, legacy pipeline | often `Object writer` | ❌ check `get-bucket-ownership-controls` |

**Launchpad action:** the DevOps prep-pack should record `s3api get-bucket-ownership-controls`
output as a preflight field and warn on `ObjectWriter`.

---

## 5. Naming, path, and External ID conventions that survive an org

| Convention | Value | Why |
|---|---|---|
| Role name | fixed, e.g. `AbstractIntegrationRole` | quotable in cross-account bucket/key policies; CFN's generated physical name is unpredictable and different in every account — the generators set **no `RoleName` today** |
| Role path | `/abstract/` | enables `ArnLike aws:PrincipalArn arn:aws:iam::*:role/abstract/*` (§3) and SCP scoping by path |
| Permissions boundary | `PermissionsBoundaryArn` **parameter**, unset by default | orgs frequently `Deny iam:CreateRole` unless `iam:PermissionsBoundary` is set — without the param the stack fails at CreateRole |
| External ID | **one per configuration**, not one per org | the confused-deputy control is per trust relationship; a shared ID across 40 accounts makes it a shared secret |
| Tags | `abstract:tenant`, `abstract:integration_id`, `abstract:config_id` | the only way to reconcile 40 stacks against N Abstract configurations later |
| Queue name | `abstract-<source>-<region>` | shape H produces same-name queues in different regions |

---

## 6. SCP / RCP interactions — the org-only failure class

Precision matters, because SCPs and RCPs fail on *different legs*:

| Guardrail | Applies to | Effect on Abstract | Fix |
|---|---|---|---|
| **RCP** denying `sts:AssumeRole` unless `aws:PrincipalOrgID` matches | the **role** (a resource in a member account); `sts` is RCP-supported | **BREAKS leg 1.** Abstract's account X is outside the org. Presents as AccessDenied identical to a wrong External ID | exception on `aws:PrincipalAccount = <X>` or the role ARN |
| **SCP** denying `sts:AssumeRole` by org id | principals *in* member accounts | **No effect** — the caller (X) is not in the org, SCPs don't reach it | — |
| **RCP** on S3 requiring `aws:PrincipalOrgID` | objects in A | **No effect on Abstract** — the assumed session's principal is a role *in a member account*, so its `PrincipalOrgID` is the customer's org | none needed; say so, it defuses a common objection |
| **SCP/RCP data perimeter** on network (`aws:SourceVpc`, `aws:SourceVpce`, `aws:SourceIp`) | assumed-role session's `s3:GetObject`, `sqs:*`, `kms:Decrypt` | **BREAKS legs 2/5/6** — Abstract calls from the internet, not from a customer VPCE | `Condition ... ArnNotLike aws:PrincipalArn arn:aws:iam::*:role/abstract/*` exception |
| **SCP** `aws:RequestedRegion` allowlist | same | breaks if the archive region isn't allowlisted | allowlist the bucket region |
| **SCP** requiring `iam:PermissionsBoundary` on `iam:CreateRole` | the deploying human/pipeline in C | **stack fails at CreateRole** — generators pass no boundary | add the `PermissionsBoundaryArn` parameter |
| **SCP** denying `s3:PutBucketNotification` / `s3:PutBucketPolicy` on governed log buckets | archive-account operators | notification and bucket-policy legs cannot be applied at all | ticket to the platform team; emit the JSON, don't try to apply it |
| RCP coverage limits | — | RCPs *"don't affect resources in the management account"* and don't apply to service-linked roles ([RCPs](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_rcps.html)) | if the archive bucket sits in the mgmt account, RCP-based diagnoses are a dead end |

RCP-supported services relevant here: `s3`, `sqs`, `sts`, `kms` — all four triangle legs are
RCP-reachable. **Diagnostic discriminator for an SCP/RCP deny:** CloudTrail in the *target*
account shows the explicit deny with the policy type in `errorMessage`; a wrong External ID
shows a plain `AccessDenied` with no policy attribution.

**Control Tower (shape D).** CT creates `aws-controltower-logs-<acct>-<region>` in the Log
Archive account. `verify:` whether a manually added `NotificationConfiguration` or bucket-policy
statement on that bucket survives a landing-zone update / drift remediation — search evidence
says CT treats these as managed infrastructure and may revert them, but no AWS doc sentence
confirms it. Two safe designs regardless: **(a)** enable the EventBridge flag (one boolean, not
a wholesale `PUT`, and cheap to re-assert), or **(b)** S3 replication from the CT bucket to a
bucket the security team owns, and hang the notification off *that*. Prefer (b) when the
platform team refuses any change to the CT bucket. Related advisor gotchas:
`notification-replace`, `eventbridge-flag-wipes`.

**Opt-in regions.** If the bucket is in an opt-in region and the SNS topic is elsewhere, the
producer principal is **regionalized**: `s3.ap-east-1.amazonaws.com`, not `s3.amazonaws.com` —
*"Resource policies or service principal-based allow-lists for cross-Region requests from an
opt-in Region to another Region will only be successful if you specify the regionalized service
principal name"* ([Principal element](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_principal.html)).
Silent drop, no error. Applies to shape H and any org with ME/HK/EU-Spain accounts.

---

## 7. StackSets vs per-account stacks vs Terraform `for_each`

**Counter-intuitive headline: for shapes B, D, E, F the role exists exactly ONCE.** The org-wide
StackSet path every competitor sells (research.md §1.2/§1.3) is unnecessary there — a single
stack in the archive account plus two policy statements handed to two other owners. Selling
StackSets into a centralized-archive customer imports management-account-admin prerequisites for
nothing. StackSets earn their keep only in shape C.

| Path | Use when | Hard limits |
|---|---|---|
| **Single stack** (today's generators) | B, D, E, F, G — the majority | none; add the triangle params (§3) |
| **Service-managed StackSet** | C, H — N accounts/regions | *"CloudFormation doesn't deploy stacks to the management account, even if that account is part of your organization or belongs to an OU"*; no nested stacks, macros, or transforms; delegated admins get unrestricted org-wide deploy ([considerations](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stacksets-orgs-associate-stackset-with-org.html)) |
| **Self-managed StackSet** | need the management account included, or accounts outside the org | you create `AWSCloudFormationStackSetAdministrationRole` + `…ExecutionRole` yourself |
| **Terraform `for_each` across accounts** | TF already owns the estate | **provider aliases cannot be generated from a data source** — dynamic per-account providers require codegen, per-account workspaces, Terragrunt, or Stacks; `for_each` alone will not do it |
| **Per-account manual stacks** | ≤3 accounts, or heavy per-account variance | drift; no auto-enroll for new accounts |

For shape C the binding constraint is **not** N roles — StackSets solve that in one operation.
It is **N Abstract configurations**: N External IDs, N `validate` calls, N `create` calls, N
`sqs_url`s. That is a Launchpad batch problem, and nobody in the competitive set has it either.

---

## 8. Failure modes keyed by the missing leg

Ranked by how often the symptom is misdiagnosed.

| Missing leg | `validate` | Queue depth | Symptom in Abstract | Discriminator |
|---|---|---|---|---|
| **3 — bucket policy in A** | ✅ **PASSES** | rises, then **DLQ fills** | *N messages consumed, 0 events* | **The cleanest separator you already deploy:** a GetObject 403 is a poison-object path — the message is received, fails, returns, and after `maxReceiveCount: 5` lands on the redrive DLQ, firing `dlq-not-empty`. Legs 4 and 7 leave **both** queue and DLQ flat at 0. **Also: advisor `zero-events-diagnosis` attributes "N consumed, 0 events" to a content/format problem — cross-account GetObject 403 is a THIRD case it does not cover.** Confirm with `aws s3api get-object` from the assumed role |
| 4 — queue policy `aws:SourceAccount` wrong (set to B, not A) | ✅ passes | **flat 0** | *0 messages consumed* | probe object produces nothing; no DLQ on this hop (`direct-hop-has-no-dlq`); CloudTrail in A shows no delivery |
| 1 — trust/External ID, **or an RCP deny** | ❌ AccessDenied | — | validate error | plain AccessDenied = External ID/account; explicit-deny-with-policy-type in the target account's CloudTrail = RCP |
| 6 — object CMK key policy | ✅ passes | rises | *partial* events — unencrypted objects parse, encrypted ones vanish | fails only on SSE-KMS keys; org-trail CMK usually lives in the **management** account |
| 7 — queue CMK producer grant | ✅ passes | flat 0 | *0 messages* | indistinguishable from leg 4 without CloudTrail `kms:GenerateDataKey` denials |
| 5 — queue policy consumer leg | ✅ passes | rises | *0 messages consumed*, depth climbing | queue depth > 0 while consumption = 0 separates it from leg 4 |
| Object ownership (§4) | ✅ passes | rises | events from *some* accounts only | group missing events by `recipientAccountId` |
| 8 — queue in a different region | — | — | `PutBucketNotification` rejected at deploy | loud, AWS-side |
| Opt-in-region principal | ✅ passes | flat 0 | *0 messages* | bucket region is an opt-in region and SNS is in the chain |

**Rule to publish:** `validate` proves leg 1 only. Legs 3–8 are all *post-validate* failures,
which is exactly why "validated but zero events" is normal and why the handoff needs a
`notification_attached` + `probe_object_read` proof, not just a green validate.

---

## 9. What the Launchpad should generate (recommendations, ranked)

1. **`s3-crossaccount` scenario emitting three separately-owned artifacts** — because three
   different humans apply them: `role-<C>.yaml` (legs 1–2 + boundary param), `bucket-policy-<A>.json`
   (leg 3, merge-safe statement + `aws s3api put-bucket-policy` read-merge-write helper, mirroring
   `MERGE_NOTIF_PY`), `queue-policy-<B>.json` (legs 4–5). Plus `key-policy-<owner>.json` when a CMK
   is in play. Each with a one-line "who runs this, in which account, in what order" header.
2. **Fix `aws:SourceAccount`** across `gen_cfn`, `gen_cli`, `gen_ansible`, and `templates_tf`:
   new `BucketOwnerAccountId` / `bucket_owner_account_id` input defaulting to the local account.
3. **Add `RoleName`, `Path: /abstract/`, and an optional `PermissionsBoundaryArn`** to every
   role-creating template.
4. **Preflight in the prep pack:** `get-bucket-ownership-controls`, bucket region vs queue region,
   bucket owner account id, CMK owner account, and "is this bucket Control-Tower-managed".
5. **`org-stackset` generator** for shape C: service-managed StackSet + `AutoDeployment` +
   an explicit "management account is excluded — deploy it separately" banner.
6. **Batch handoff schema** — `handoff.json` gains an optional `sources[]` array so one file
   carries N accounts' outputs and the Security lane loops validate→create.
7. **Advisor content-pack additions** (no code change needed): patterns `three-account-triangle`,
   `per-account-trails-stackset`; gotchas `cross-account-getobject-403`, `object-writer-ownership`,
   `rcp-blocks-assumerole`, `data-perimeter-blocks-vendor`, `principal-arn-unique-id`,
   `optin-region-service-principal`, `stackset-skips-management-account`; and **amend
   `zero-events-diagnosis` with the third case**.

---

## 10. Open items — `verify:` before customer use

- `verify:` Control Tower reverting a manually added bucket notification / bucket-policy statement
  on `aws-controltower-logs-*` during landing-zone update or drift remediation. No AWS doc sentence found.
- `verify:` whether Abstract's `s3_sqs_role` template families accept a bucket in a different
  account than the queue at *validate* time (validate proves AssumeRole only — it likely cannot
  detect a missing leg 3). Test on dev1/acme.
- `verify:` EventBridge in the triangle — which account owns the rule when bucket and queue are
  split (default bus is in the bucket's account; a cross-account target needs a target role).
  The input transformer must still emit the native S3 envelope (advisor `eventbridge-shape-per-integration`).
- `verify:` Security Hub / AWS Config org aggregation export shapes (Firehose vs EventBridge vs
  native S3) and which produce a `dataformat` Abstract accepts (`json|nd|parquet|conj`, no csv).
- `verify:` whether `default.cloudtrail.1_0_6` populates an account field from `recipientAccountId`
  for org trails — the "one config covers 40 accounts" claim depends on it being queryable.

## Sources

- [S3 — granting permissions to publish event notifications](https://docs.aws.amazon.com/AmazonS3/latest/userguide/grant-destinations-permissions-to-s3.html) (fetched 2026-07-28)
- [S3 — event notification types and destinations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-how-to-event-types-and-destinations.html)
- [S3 — controlling ownership of objects / disabling ACLs](https://docs.aws.amazon.com/AmazonS3/latest/userguide/about-object-ownership.html)
- [IAM — cross-account resource access](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies-cross-account-resource-access.html)
- [IAM — JSON policy elements: Principal](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_principal.html)
- [Organizations — resource control policies (RCPs)](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_rcps.html) · [RCP examples](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_rcps_examples.html) · [aws-samples/resource-control-policy-examples](https://github.com/aws-samples/resource-control-policy-examples)
- [CloudTrail — creating a trail for an organization](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/creating-trail-organization.html) · [prepare](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/creating-an-organizational-trail-prepare.html)
- [CloudFormation — StackSets concepts](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stacksets-concepts.html) · [service-managed permissions](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stacksets-orgs-associate-stackset-with-org.html)
- [Control Tower — about logging](https://docs.aws.amazon.com/controltower/latest/userguide/about-logging.html) · [configuration update management](https://docs.aws.amazon.com/controltower/latest/userguide/configuration-updates.html) (Control Tower revert behavior **unverified**)
- Local code read 2026-07-28: [`launchpad.py`](file:///Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py) lines 297/506/622/371-417/976-979, [`templates_tf/main.tf`](file:///Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/templates_tf/main.tf) 163/282, [`templates_tf/outputs.tf`](file:///Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/templates_tf/outputs.tf) 119
