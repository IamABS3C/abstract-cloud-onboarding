# IAM, KMS & Security-Review Depth — Abstract AWS Launchpad expansion

Researcher: cloud-security panel. Date: 2026-07-28. Every AWS claim below is cited to primary AWS docs.
Abstract-side claims not verified in this pass are prefixed **`verify:`**.

**Already covered elsewhere — do not restate.** [`data/architecture-advisor.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/data/architecture-advisor.json)
`§kms` owns: producer-needs-key-policy rule, `producerByPattern`, silent-failure mode, generic
`keyPolicyStatementTemplate`, consumer decrypt, the `alias/aws/sqs` queue trap, probe verification.
`§gotchas` owns `confused-deputy`, `list-bucket-prefix-condition`, `dlq-sender-policy`,
`notification-replace`, `overlap-semantics`. This document adds only what is **not** there, plus the
customer-facing security-review artifacts (blast radius, reviewer Q&A) the Launchpad currently cannot emit.

## 1. GO / NO-GO preflight — four unrecoverable blockers

Run these **before** generating any IaC. None is fixable by a policy change; each requires the customer to
change an AWS resource. Burying them in a permissions table is why onboardings stall at "validated but zero events."

| # | Condition | Detect with | Why it is fatal | Only fix |
|---|---|---|---|---|
| B1 | Log objects encrypted **SSE-KMS with an AWS *managed* key** (`alias/aws/s3`) | `aws s3api get-bucket-encryption` → `KMSMasterKeyID` ends `alias/aws/s3` or resolves to a `KeyManager: AWS` key | "You cannot share resources encrypted under an AWS managed key with other accounts… You cannot manage anything about the lifecycle or permissions of these keys." [KMS concepts] | Re-key the bucket to **SSE-S3** or a **customer-managed CMK**, then re-write/copy objects (existing objects keep their old key) |
| B2 | Queue encrypted **SSE-KMS with `alias/aws/sqs`** | `aws sqs get-queue-attributes --attribute-names KmsMasterKeyId` | "you cannot modify the key policy of an AWS managed KMS key for Amazon SQS" → S3/SNS/EventBridge can never be granted `GenerateDataKey` [SQS key mgmt] | Switch queue to **SSE-SQS** (`SqsManagedSseEnabled: true`, no key-policy work) or a CMK |
| B3 | Bucket Object Ownership = **ObjectWriter** and objects were written by *other* accounts (legacy central log archive) | `aws s3api get-bucket-ownership-controls`; spot-check `get-object-acl` owner | "Objects owned by other accounts use ACLs for permissions, so you can't use policies to grant permissions to these objects." [Object Ownership] — a bucket policy grant to the Abstract role simply does not apply | Set **BucketOwnerEnforced** (only affects objects written *after*), or have writers send `bucket-owner-full-control`, or re-copy history |
| B4 | Objects use **SSE-C** (customer-provided keys) | `head-object` returns `x-amz-server-side-encryption-customer-algorithm` | The reader must supply the key material on every GET | Not supported. **verify:** no `sse_c_key` field exists on any `s3_sqs_role` integration — confirm against `data/api-contract.json` before telling a customer "never" |

> **Launchpad action:** these four belong as a *preflight gate* screen in the DevOps lane and as new
> `gotchas[]` entries with `"severity": "blocker"`, not as rows in an encryption table.

## 2. Blast-radius statement (ship this verbatim with every role we ask for)

Copy-paste artifact for the customer's security reviewer. Fill the `<>` and attach to the change ticket.

> **What this role is.** `arn:aws:iam::<CUSTOMER_ACCT>:role/AbstractIntegrationRole` — an IAM role in *your*
> account. It holds no keys and no console access. It can only be assumed by AWS account
> `<ABSTRACT_TENANT_ACCT>` (Abstract's per-tenant ingestion account) **and only** when the caller presents
> external ID `<EXTERNAL_ID>`, a value you minted and that only you and Abstract hold.
>
> **What it can read.** `s3:GetObject` on `s3://<BUCKET>/<PREFIX>*` only. `sqs:ReceiveMessage` /
> `DeleteMessage` on queue `<QUEUE_ARN>` only. `kms:Decrypt` on `<KEY_ARN>` only. Nothing else in the account
> is in scope — not other buckets, not other prefixes, not other queues, not EC2/RDS/IAM.
>
> **What it cannot do.** No write, delete, or overwrite anywhere (`s3_export_role` excepted — §4). No IAM,
> no organizations, no key management, no listing of any other resource. It cannot assume other roles.
>
> **What "trust account `<ABSTRACT_TENANT_ACCT>`" actually means.** Naming an account in a trust policy
> "delegates authority to the account. When you allow access to a different account, an administrator in
> that account must then grant access to an identity (IAM user or role) in that account" [Principal element].
> So the practical trust boundary is: *any principal Abstract's administrators choose to grant, holding your
> external ID.* Tighten it by naming Abstract's specific role ARN instead of `:root` if Abstract publishes
> one (**verify:** the launch-url template ships `:root`; ask Abstract for a stable role ARN).
>
> **Deleting all of it.** `aws cloudformation delete-stack --stack-name <STACK>` (or `terraform destroy`).
> Instant, unilateral, needs nothing from Abstract. To pause without deleting: rotate the external ID in the
> trust policy — the next AssumeRole fails within seconds.
>
> **What Abstract sees in your logs.** Every assumption is an `sts:AssumeRole` CloudTrail event in your
> account carrying the role session name and external ID; every object read is an S3 data event (if data
> events are on). You can alarm on both.

## 3. Trust policy + external ID — the hardened form

```json
{ "Version": "2012-10-17", "Statement": [
  { "Sid": "AbstractAssumeWithExternalId", "Effect": "Allow",
    "Principal": { "AWS": "arn:aws:iam::<ABSTRACT_TENANT_ACCT>:root" },
    "Action": "sts:AssumeRole",
    "Condition": { "StringEquals": { "sts:ExternalId": "<EXTERNAL_ID>" } } },
  { "Sid": "DenyAssumeWithoutExternalId", "Effect": "Deny",
    "Principal": { "AWS": "*" }, "Action": "sts:AssumeRole",
    "Condition": { "Null": { "sts:ExternalId": "true" } } } ]
}
```

| Point | Detail | Source / status |
|---|---|---|
| External ID must be vendor-controlled | "The `ExternalId` value must be unique among Example Corp's customers and **controlled by Example Corp, not its customers**." The Launchpad inverts this (Security mints it) to solve the two-lane split — defensible, but say so in the reviewer pack: uniqueness+unpredictability is then ours to guarantee (UUIDv4 = 122 bits, fine). | [IAM confused deputy] |
| Format constraints | Length **2–1224**, pattern `[\w+=,.@:\/-]*`. A UUIDv4 (36 chars, hyphens) is valid. | [STS AssumeRole] |
| `:root` ≠ root user | "Using the account ARN in the `Principal` element does not limit permissions to only the root user of the account." It delegates to the whole account. | [Principal element] |
| Naming a role ARN is stricter — but brittle | A role-ARN principal "transforms to the role's unique principal ID when you save the policy… if you delete and recreate a role referenced in a trust policy's `Principal` element, you must edit the role in the policy." Abstract rotating its ingestion role silently breaks every customer trust policy. Prefer `:root` + external ID, or `aws:PrincipalArn` in a `Condition` (ARN-based, survives recreate). | [Principal element] |
| Cap the session | Set role `MaxSessionDuration: 3600`. `DurationSeconds` range is 900–43200, default 3600. | [STS AssumeRole] |
| Second-factor conditions you *cannot* rely on | `sts:RoleSessionName` / `sts:SourceIdentity` conditions only work if Abstract sends a stable value. **verify:** what session name the platform's AssumeRole uses — if it is stable and tenant-derived, a `StringLike sts:RoleSessionName` condition is a free extra lock. | verify: |
| The explicit `Deny` statement | Belt-and-braces against a future edit that drops the condition. **verify:** not empirically tested against STS in this pass — validate in a scratch account before shipping it as a default. | verify: |

**Launchpad delta:** `STD_PARAMS` in [`launchpad.py`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py) declares `ExternalId` with no
constraint while `AbstractAWSAccountId` has `AllowedPattern`. Add
`AllowedPattern: '^[\w+=,.@:\/-]{2,1224}$'` + `MinLength: 2` so a truncated paste fails at stack-create
instead of at first AssumeRole. The SPA already enforces UUIDv4 (`static/index.html`, `#d-ext` guard).

## 4. Least-privilege per role family — with real ARNs and the conditions that matter

| Family | Actions that are actually needed | Resource scope to insist on | Sharp edges |
|---|---|---|---|
| `s3_sqs_role` | `s3:ListBucket`; `s3:GetObject`; `sqs:ReceiveMessage`, `DeleteMessage`, `ChangeMessageVisibility`, `GetQueueAttributes`; `kms:Decrypt` (if CMK) | `arn:aws:s3:::B` (bucket), `arn:aws:s3:::B/<PREFIX>*` (objects — **prefix-scoped**), the one queue ARN, the key ARN(s) | **Versioned buckets:** listing needs `s3:ListBucketVersions`, not `ListBucket` [S3 condition keys]; reads of a specific version need `s3:GetObjectVersion`. **verify:** whether Abstract's poller ever lists (if it only consumes notification keys, drop `ListBucket` entirely and the ask shrinks to `GetObject`+SQS) |
| `sqs_role` | same SQS four; `kms:Decrypt` | one queue ARN | If Abstract also drains a DLQ, "the consumer must also have the `kms:Decrypt` permission for any KMS key that is used to encrypt the messages in the **source** queue" [SQS key mgmt] — one key ARN is not always enough |
| `kinesis_role` | `kinesis:DescribeStream`, `GetRecords`, `GetShardIterator`, `ListShards`; `kms:Decrypt` | `arn:aws:kinesis:<r>:<acct>:stream/<NAME>` | Current generator uses `stream/<NAME>` on account-id interpolation — good. Add `kinesis:SubscribeToShard` only if enhanced fan-out is used (**verify:**) |
| `cloudwatch_logs_api_role` | `logs:DescribeLogStreams`, `GetLogEvents` on the group + `:log-stream:*`; `logs:DescribeLogGroups` | group ARN and `log-group:*` for discovery | `DescribeLogGroups` cannot be resource-scoped narrowly if the platform enumerates; scope to a name prefix (`log-group:/aws/<app>*`) when the customer objects |
| `cloudwatch_metrics_api_role` | `cloudwatch:GetMetricStatistics`, `ListMetrics` | **`*` — unavoidable**, CloudWatch metrics are not ARN-addressable | `_perms_json("cwmetrics")` also grants **`rds:DescribeDBInstances` on `*`**. A reviewer *will* ask why a log platform enumerates RDS. Either move it behind a checkbox ("RDS metric dimension enrichment") with a one-line justification, or drop it |
| `s3_export_role` (destination) | **write** path — `s3:PutObject` (+ likely `AbortMultipartUpload`, `ListBucket`) | destination bucket/prefix only | **Different blast radius: this role can create objects in your account and incurs storage cost.** It should never be granted on the same bucket as a source role. **verify:** exact action set — resolved at runtime only, not pinned in `CATALOG` |

**Hardened `s3_sqs_role` policy (CMK + versioned bucket + prefix scope):**

```json
{ "Version": "2012-10-17", "Statement": [
 { "Sid":"ListOnlyThisBucket","Effect":"Allow",
   "Action":["s3:ListBucket","s3:ListBucketVersions"],
   "Resource":"arn:aws:s3:::LOGBUCKET" },
 { "Sid":"ReadOnlyOurPrefix","Effect":"Allow",
   "Action":["s3:GetObject","s3:GetObjectVersion"],
   "Resource":"arn:aws:s3:::LOGBUCKET/AWSLogs/*" },
 { "Sid":"ConsumeOurQueueOnly","Effect":"Allow",
   "Action":["sqs:ReceiveMessage","sqs:DeleteMessage","sqs:ChangeMessageVisibility","sqs:GetQueueAttributes"],
   "Resource":"arn:aws:sqs:REGION:ACCT:abstract-cloudtrail" },
 { "Sid":"DecryptObjectsAndMessages","Effect":"Allow","Action":["kms:Decrypt"],
   "Resource":["arn:aws:kms:REGION:ACCT:key/OBJECT-KEY","arn:aws:kms:REGION:ACCT:key/QUEUE-KEY"],
   "Condition":{"StringEquals":{"kms:ViaService":["s3.REGION.amazonaws.com","sqs.REGION.amazonaws.com"]}} } ]
}
```
**verify:** the `kms:ViaService` values were not empirically tested for the SQS decrypt hop — test in a
scratch account before making them a default, since a wrong value fails *closed*.

**Do not condition `ListBucket` on `s3:prefix`.** `s3:prefix` limits "the response of the `ListObjectsV2`
API operation to key names with a specific prefix" — it constrains the *request parameter*, so any list call
that passes no prefix (including a connectivity probe) is denied while `GetObject` keeps working. Prefix-scope
`GetObject` (the real confidentiality boundary) and leave `ListBucket` unconditioned. Already in advisor JSON
`§gotchas.list-bucket-prefix-condition`; repeated here because §4's own template is the thing that must obey it.

**Launchpad delta (verified inconsistency):** `_cfn_multisource` prefix-scopes `s3:GetObject` per source
(`arn:aws:s3:::${BucketName}/<prefix>*`) — correct. But `_cfn_s3_new` takes a `Prefix` parameter, applies it
to the *notification filter*, and still grants `s3:GetObject` on `${NewBucketName}/*`; `_cfn_role_s3_existing`
and `_perms_json("s3sqs")` have no prefix concept at all. Three of four paths over-grant relative to the
README's "per-prefix-scoped role" claim. Thread `Prefix` through all of them.

## 5. Encryption combinations — what works, what it costs you in policy

| Combination | Cross-account read works? | What you must add | Failure signature |
|---|---|---|---|
| **SSE-S3** (`AES256`) | Yes | Nothing — no KMS in the path | n/a. **Recommend as the default for new log buckets** |
| SSE-KMS, **AWS managed** `aws/s3` | **No — blocker B1** | Impossible | `AccessDenied` on GetObject, no way to grant |
| SSE-KMS, **CMK in the bucket's account** | Yes | Key policy statement naming the Abstract role (or its account) **and** `kms:Decrypt` in the role policy — "Neither the key policy nor the IAM policy alone is sufficient—you must change both." [KMS cross-account] | Loud `AccessDeniedException` from KMS on GetObject |
| SSE-KMS, **CMK in a different account** (org CloudTrail: trail key in mgmt acct, bucket in log-archive) | Yes | Key policy in the *key-owning* account + role IAM policy. For CloudTrail add `"Condition":{"Null":{"kms:EncryptionContext:aws:cloudtrail:arn":"false"}}` [CloudTrail key policy] | Same; the trap is editing the wrong account's key |
| **S3 Bucket Keys** enabled (on top of SSE-KMS) | Yes | Nothing extra to grant — **but** "S3 Bucket Keys use the **bucket ARN** as encryption context… policies [using] your object ARN as the encryption context… won't work" [S3 Bucket Keys] | Any `kms:EncryptionContext:aws:s3:arn` condition pinned to object ARNs breaks the moment bucket keys are turned on. Also: KMS CloudTrail now logs the bucket ARN, and cached bucket keys mean "subsequent requests… do not result in AWS KMS API requests **or validate access against the AWS KMS key policy**" — so a key-policy *revocation* does not take effect immediately |
| **DSSE-KMS** | Yes | Same `kms:Decrypt` as SSE-KMS | "S3 Bucket Keys aren't supported for… DSSE-KMS" [S3 Bucket Keys] — expect ~2× KMS request cost and no bucket-key relief |
| **SSE-C** | **No — blocker B4** | Reader must supply key material per request | n/a |
| **SQS SSE-SQS** (`SqsManagedSseEnabled`) | Yes | Nothing. **Default for every generated queue** | n/a |
| SQS SSE-KMS + `alias/aws/sqs` | **No — blocker B2** | Impossible | Queue stays empty, silently |
| SQS SSE-KMS + CMK | Yes | Producer service principal in the **key policy** (`GenerateDataKey`+`Decrypt`) *and* consumer `kms:Decrypt` in the role policy *and* — for a DLQ consumer — decrypt on the **source** queue's key | Producer side fails *before* the queue → invisible to DLQ alarms |

Nuance worth quoting to a reviewer: SQS "distinguishes between callers based on their AWS credentials…
the same IAM role with different scoping policies will be treated as distinct requesters" — so KMS request
volume (and cost) scales with distinct principals, not messages [SQS key mgmt].

## 6. KMS key policies — the three keys in an ingestion path

The advisor JSON's generic template (`Resource:"*"` + `aws:SourceAccount`) is correct but loose. The SQS
docs show the tighter form and enumerate which services support `aws:SourceArn` on an SSE-SQS path:
**SNS, S3, CloudWatch Events, Lambda, CodeBuild, Connect Customer Profiles, Auto Scaling, Chime** [SQS key mgmt].

```jsonc
// QUEUE key — producer grant (tighter than the advisor-JSON template: ArnEquals, not just SourceAccount)
{ "Sid":"AllowS3ToUseKeyForThisQueue","Effect":"Allow",
  "Principal":{"Service":"s3.amazonaws.com"},
  "Action":["kms:GenerateDataKey","kms:Decrypt"],"Resource":"*",
  "Condition":{"ArnEquals":{"aws:SourceArn":"arn:aws:s3:::LOGBUCKET"}} }

// QUEUE + OBJECT key — consumer grant to the customer-side role Abstract assumes
{ "Sid":"AllowAbstractRoleToDecrypt","Effect":"Allow",
  "Principal":{"AWS":"arn:aws:iam::CUSTOMER_ACCT:role/AbstractIntegrationRole"},
  "Action":["kms:Decrypt","kms:DescribeKey"],"Resource":"*" }

// OBJECT key owned by ANOTHER account (log-archive pattern): grant the reader's ACCOUNT, then that
// account's IAM policy delegates. Both halves are mandatory.
{ "Sid":"AllowLogReaderAccount","Effect":"Allow",
  "Principal":{"AWS":"arn:aws:iam::READER_ACCT:root"},
  "Action":["kms:Decrypt","kms:DescribeKey"],"Resource":"*" }

// ORG-WIDE grant — one statement covers every member account AND the Abstract-assumed session,
// because the session principal is arn:aws:sts::CUSTOMER_ACCT:assumed-role/AbstractIntegrationRole/…
{ "Sid":"AllowOrgToDecrypt","Effect":"Allow","Principal":{"AWS":"*"},
  "Action":["kms:Decrypt","kms:DescribeKey"],"Resource":"*",
  "Condition":{"StringEquals":{"aws:PrincipalOrgID":"o-EXAMPLE"}} }

// TOPIC key (sns-fanout pattern) — S3 publishing into a CMK-encrypted topic…
{ "Sid":"AllowS3ToUseTopicKey","Effect":"Allow",
  "Principal":{"Service":"s3.amazonaws.com"},
  "Action":["kms:GenerateDataKey","kms:Decrypt"],"Resource":"*",
  "Condition":{"ArnLike":{"aws:SourceArn":"arn:aws:s3:::LOGBUCKET"}} }
// …and SNS delivering into a CMK-encrypted queue (a second, separate key policy)
{ "Sid":"AllowSnsToUseQueueKey","Effect":"Allow",
  "Principal":{"Service":"sns.amazonaws.com"},
  "Action":["kms:GenerateDataKey","kms:Decrypt"],"Resource":"*",
  "Condition":{"ArnEquals":{"aws:SourceArn":"arn:aws:sns:REGION:ACCT:abstract-fanout"}} }
```

Notes a reviewer will test you on:
- **`aws:PrincipalOrgID` does cover the Abstract session.** The resulting principal is
  `arn:aws:sts::<CUSTOMER_ACCT>:assumed-role/AbstractIntegrationRole/<session>` — it belongs to the
  *customer's* account, so it inherits the customer's org and an org-scoped grant matches. Abstract's account
  never appears as the request principal after AssumeRole, only in the trust policy. Ship the explicit
  role-ARN statement anyway — it survives the customer leaving/reorganizing the org.
- `aws:PrincipalOrgID` / `ResourceOrgID` / `SourceOrgID` are flagged **sensitive**: "Wildcards in this key do
  not have valid use cases and pose a security risk." Never emit `o-*`.
- Cross-account key permissions are effective only for cryptographic operations, `CreateGrant`, `DescribeKey`,
  `GetKeyRotationStatus`, `GetPublicKey`, `ListGrants`, `RetireGrant`, `RevokeGrant` — anything else granted
  cross-account is dead policy text [KMS cross-account].
- **CloudTrail-specific:** encrypt grant = `kms:GenerateDataKey*` + `StringLike
  kms:EncryptionContext:aws:cloudtrail:arn` + `aws:SourceArn = trail ARN`; decrypt grant = `Null
  kms:EncryptionContext:aws:cloudtrail:arn = false`. "If encryption is enabled on a trail, and the KMS key is
  disabled, or the key policy is not correctly configured for CloudTrail, CloudTrail cannot deliver logs."

## 7. S3 bucket policies for cross-account reads

Needed when the **bucket** and the **role Abstract assumes** are in different accounts (log-archive account
holds the data; the role lives in the security/tooling account). Both halves are required — a bucket policy
alone is not enough, and neither is an IAM policy alone.

```json
{ "Sid":"AbstractReaderRoleReadsLogs","Effect":"Allow",
  "Principal":{"AWS":"arn:aws:iam::ROLE_ACCT:root"},
  "Action":["s3:GetObject","s3:GetObjectVersion","s3:ListBucket","s3:ListBucketVersions"],
  "Resource":["arn:aws:s3:::LOGBUCKET","arn:aws:s3:::LOGBUCKET/AWSLogs/*"],
  "Condition":{"ArnEquals":{"aws:PrincipalArn":"arn:aws:iam::ROLE_ACCT:role/AbstractIntegrationRole"}} }
```

`aws:PrincipalArn` is used deliberately instead of naming the role in `Principal`: "Because AWS does not
convert condition key ARNs to IDs, permissions granted to the role ARN persist if you delete the role and
then create a new role with the same name" [Principal element] — a stack replace won't silently break it.

**Object Ownership** (blocker B3 in detail): BucketOwnerEnforced is the default for all new buckets — "the
bucket owner automatically owns and has full control over every object." On a legacy **ObjectWriter** bucket,
member-account writes stay owned by the writer and "you can't use policies to grant permissions to these
objects"; switching fixes objects written *after* only, so history must be re-copied. Check on every
central-log-archive onboarding before writing any policy.

Also worth adding to generated buckets: a `Deny` on `aws:SecureTransport=false` scoped with
`"aws:PrincipalIsAWSService":"false"` — on service-to-service calls "certain network-specific authorization
context is redacted, including `s3:TlsVersion`, `aws:SecureTransport`, `aws:SourceIp`", so an unqualified
deny blocks CloudTrail/ELB writing into the very bucket you are onboarding [S3 condition keys].

## 8. Confused-deputy conditions — one row per service principal we generate

Every service-principal grant the Launchpad emits must carry both keys. `aws:SourceArn` is required in
addition to `aws:SourceAccount` for S3 because bucket ARNs carry no account ID.

| Hop | Policy location | Principal | Required condition |
|---|---|---|---|
| S3 → SQS | queue policy | `s3.amazonaws.com` | `ArnLike aws:SourceArn = arn:aws:s3:::BUCKET` + `StringEquals aws:SourceAccount = <bucket-owner>` |
| S3 → SNS | topic policy | `s3.amazonaws.com` | same |
| SNS → SQS | queue policy | `sns.amazonaws.com` | `ArnEquals aws:SourceArn = <topic ARN>` |
| EventBridge → SQS | queue policy | `events.amazonaws.com` | `ArnEquals aws:SourceArn = <rule ARN>` |
| EB rule → DLQ | DLQ policy | `events.amazonaws.com` | `ArnEquals aws:SourceArn = <rule ARN>` |
| SNS sub → DLQ | DLQ policy | `sns.amazonaws.com` | `ArnEquals aws:SourceArn = <topic ARN>` |
| any producer → CMK | **key** policy | same principal as the hop | `ArnEquals aws:SourceArn` (preferred) else `StringEquals aws:SourceAccount` |
| CloudTrail → bucket | bucket policy | `cloudtrail.amazonaws.com` | `StringEquals aws:SourceAccount` (+ `aws:SourceArn` = trail ARN) |
| CloudTrail → CMK | key policy | `cloudtrail.amazonaws.com` | `aws:SourceArn` = trail ARN + `StringLike kms:EncryptionContext:aws:cloudtrail:arn` |

**New gotcha — opt-in Regions regionalize the service principal.** "When an AWS service in an opt-in Region
makes a cross-region request to another Region, the service principal name format is identified as the
regionalized version… `s3.ap-east-1.amazonaws.com`… Resource policies or service principal-based allow-lists
for cross-Region requests from an opt-in Region to another Region will only be successful if you specify the
regionalized service principal name" [Principal element]. A bucket in `ap-east-1` / `me-south-1` /
`af-south-1` etc. publishing to a queue in another Region **fails silently** against the
`Service: s3.amazonaws.com` that every generator currently emits. (For IAM *role trust* policies AWS
recommends the non-regionalized name — so this applies to queue/topic/key policies only.)

**Launchpad delta:** `_cfn_s3_new`, `_cfn_multisource` (`NotificationQueuePolicy`, `FanoutTopicPolicy`) all
hard-code `s3.amazonaws.com`. Add an opt-in-Region check and emit the regionalized principal, or at minimum
a template comment + a warning in the DevOps lane when the chosen region is opt-in.

## 9. Data perimeter — which flavours actually bite (and which do not)

Get this right or you send the customer's cloud-security team on the wrong hunt. The Abstract-assumed session
is `arn:aws:sts::<CUSTOMER_ACCT>:assumed-role/AbstractIntegrationRole/<session>` — **an identity in the
customer's own account**. That single fact decides every row below.

| Perimeter control | Blocks us? | Where it fails | Fix owner / snippet |
|---|---|---|---|
| **Identity perimeter** — RCP/SCP asserting `aws:PrincipalOrgID == o-customer` | **No.** The session principal belongs to the customer's account, so it is inside the org | — | Nothing to do. Do not open a ticket for this |
| **Network perimeter** — bucket/queue policy or RCP denying unless `aws:SourceIp` ∈ corp CIDRs or `aws:SourceVpce` ∈ known endpoints | **Yes — the common one.** Abstract calls from the internet, never from the customer's VPC | AssumeRole **succeeds**; `GetObject`/`ReceiveMessage` returns `AccessDenied` with no matching deny in the bucket/queue policy itself | Cloud-security team; add a principal exception (below). Request at kickoff |
| **Trust perimeter** — SCP denying `sts:AssumeRole` where the *calling* principal is outside the org (`aws:PrincipalOrgID` on the AssumeRole call itself) | **Yes** | Fails at **AssumeRole** — the platform's `validate` step errors loudly, before any data path | Cloud-security team; allowlist the Abstract tenant account for this one role ARN |
| **Resource perimeter** — `aws:ResourceOrgID` denies on *outbound* calls by customer principals | **No.** The bucket/queue/key are all in the customer's org | — | Nothing to do |

Diagnosis rule: **AssumeRole fails → trust perimeter. AssumeRole succeeds but reads fail with no visible
deny → network perimeter.** Both look identical in the Launchpad's error surface today.

Exception snippet for the network-perimeter case (exempt the one role from the source-network assertion):

```json
"Condition": {
  "NotIpAddressIfExists": { "aws:SourceIp": "203.0.113.0/24" },
  "StringNotEqualsIfExists": { "aws:SourceVpce": "vpce-0123456789abcdef0" },
  "ArnNotEqualsIfExists": { "aws:PrincipalArn": "arn:aws:iam::CUSTOMER_ACCT:role/AbstractIntegrationRole" },
  "Bool": { "aws:PrincipalIsAWSService": "false" }
}
```

`aws:PrincipalIsAWSService: false` is mandatory here for the same reason as §7: on service-to-service calls
"certain network-specific authorization context is redacted, including… `aws:SourceIp`, and `aws:VpcSourceIp`"
— without it the deny also blocks CloudTrail/ELB writing into the bucket. The AWS-published RCP pattern for
the inbound direction uses `Null aws:SourceAccount` + `Bool aws:PrincipalIsAWSService` — copy that shape
rather than inventing one [IAM confused deputy §RCP].

## 10. What the customer's security reviewer will ask — and the answer

| Q | Answer |
|---|---|
| "Why do you need a role instead of an access key?" | Roles issue short-lived STS credentials (≤12h, we set 1h), are revocable unilaterally by you, and every use is a CloudTrail event in *your* account. There is no long-lived secret to leak or rotate. |
| "What stops another Abstract customer from using our role ARN?" | The external ID condition. Without `<EXTERNAL_ID>` the AssumeRole fails — this is AWS's documented cross-account confused-deputy control. |
| "You generated the external ID, not us — isn't that backwards?" | AWS's model has the vendor mint it. We mint it in your onboarding session (UUIDv4, 122 bits) so the AWS team and the platform team can work in parallel without it being regenerated mid-flight. It is never reused across tenants and never logged. |
| "Show me exactly what it can read." | §2 blast radius + the generated policy — named bucket ARN, named prefix, named queue ARN, named key ARN. No `*` resources except CloudWatch metrics (not ARN-addressable). |
| "Why does it need `s3:ListBucket` on the whole bucket?" | Only if the poller lists. **verify:** if it consumes notification keys exclusively we drop it. If it stays: `s3:prefix` conditions on `ListBucket` break connectivity probes, so we scope `GetObject` instead — that is the confidentiality boundary. |
| "Can it delete our logs?" | No. No `s3:Delete*`, no `s3:Put*`. It deletes **SQS messages** (the notification envelopes it has processed) — that is the queue pointer, not the object. The only write-capable family is the export destination role, which is a separate, opt-in role on a separate bucket. |
| "Can it read our other buckets / other prefixes?" | No — resource ARNs are literal. Add an org SCP denying the role anything outside the named ARNs if you want defense in depth; it will not affect ingestion. |
| "What happens if we rotate the KMS key?" | Existing messages/objects stay encrypted under the old key — keep it enabled and keep `kms:Decrypt` on it until the backlog drains, or ingestion gaps. With S3 Bucket Keys, cached bucket keys mean a key-policy revocation is not immediate. |
| "Can we revoke access instantly?" | Yes — delete the stack, or change one character of the external ID in the trust policy. No dependency on Abstract. |
| "Does this violate our data perimeter?" | An *identity* perimeter (`aws:PrincipalOrgID`) — no: the assumed session is an identity in your account. A *network* perimeter (`aws:SourceIp`/`aws:SourceVpce`) — yes, we call from the internet; §9 has the exception. A *trust* SCP on `sts:AssumeRole` — yes, at AssumeRole time. |
| "Will IAM Access Analyzer flag this?" | Yes — it is by design external access. Access Analyzer exists to surface exactly this ("To learn whether principals in accounts outside of your zone of trust… have access to assume your roles" [Principal element]). Archive it with a rule keyed to the role name + Abstract account ID, and keep the finding as the audit record. |
| "What logging do we get of Abstract's activity?" | `sts:AssumeRole` events (role session name, external ID, source IP) in CloudTrail management events; object reads in CloudTrail **data events** for that bucket (off by default — turn on, scoped to the log bucket prefix); KMS `Decrypt` calls in CloudTrail for a CMK (an AWS *managed* key's use is still logged; an AWS *owned* key's is not). |

## 11. Concrete Launchpad deltas (ranked)

| # | Change | Where |
|---|---|---|
| 1 | **Preflight blocker gate** — detect B1–B4 before generating IaC; add four `severity:"blocker"` gotchas | new UI step + `data/architecture-advisor.json` |
| 2 | **Emit the §2 blast-radius statement and §10 Q&A** as a downloadable "security review pack" per generated artifact (the one thing no competitor ships) | new generator `gen_review_pack(scenario, o)` alongside `gen_cfn`/`gen_tf` |
| 3 | Thread `Prefix` into the role policy in `_cfn_s3_new`, `_cfn_role_s3_existing`, `_perms_json("s3sqs")` — today only `_cfn_multisource` prefix-scopes `GetObject` | `launchpad.py` |
| 4 | Opt-in-Region regionalized service principal in queue/topic policies | `_cfn_s3_new`, `_cfn_multisource` |
| 5 | Versioned-bucket toggle → `s3:ListBucketVersions` + `s3:GetObjectVersion` | `_perms_json`, all S3 CFN paths |
| 6 | `AllowedPattern`/`MinLength` on the `ExternalId` CFN parameter; `MaxSessionDuration: 3600` on every role | `STD_PARAMS`, `TRUST_YAML` |
| 7 | DLQ-source-key `kms:Decrypt` when a DLQ is CMK-encrypted | `_dlq_resources` + role policy |
| 8 | Justify or gate `rds:DescribeDBInstances` in the metrics role | `_perms_json("cwmetrics")` |
| 9 | Upgrade advisor JSON `keyPolicyStatementTemplate` to the `ArnEquals aws:SourceArn` form + list the services that support it | `data/architecture-advisor.json §kms` |
| 10 | Bucket-key warning: any `kms:EncryptionContext` condition pinned to object ARNs breaks when bucket keys are enabled | new gotcha |
| 11 | Split the perimeter diagnosis in the troubleshooter: AssumeRole fails → trust SCP; AssumeRole OK + reads `AccessDenied` with no visible deny → network perimeter (§9) | `TROUBLE` matchers in `launchpad.py` (~line 1481) |

## Sources (all fetched 2026-07-28)

- [The confused deputy problem — IAM User Guide](https://docs.aws.amazon.com/IAM/latest/UserGuide/confused-deputy.html)
- [AWS JSON policy elements: Principal](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_principal.html)
- [STS AssumeRole API reference](https://docs.aws.amazon.com/STS/latest/APIReference/API_AssumeRole.html)
- [AWS global condition context keys](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_condition-keys.html)
- [AWS KMS keys — concepts (customer/AWS managed/AWS owned)](https://docs.aws.amazon.com/kms/latest/developerguide/concepts.html)
- [Allowing users in other accounts to use a KMS key](https://docs.aws.amazon.com/kms/latest/developerguide/key-policy-modifying-external-accounts.html)
- [Amazon SQS key management](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-key-management.html)
- [Reducing the cost of SSE-KMS with S3 Bucket Keys](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucket-key.html)
- [Bucket policy examples using condition keys (s3:prefix, TLS, ListBucketVersions)](https://docs.aws.amazon.com/AmazonS3/latest/userguide/amazon-s3-policy-keys.html)
- [Controlling ownership of objects and disabling ACLs](https://docs.aws.amazon.com/AmazonS3/latest/userguide/about-object-ownership.html)
- [Configure AWS KMS key policies for CloudTrail](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/create-kms-key-policy-for-cloudtrail.html)
- Internal, unchanged: [`data/architecture-advisor.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/data/architecture-advisor.json), [`launchpad.py`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py), [`panel/research.md`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/research.md)
