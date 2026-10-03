# Scenario catalog — taxonomy, conventions, and what was deliberately excluded

Companion to [`scenario-catalog.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/expansion/scenario-catalog.json)
(43 scenarios). Distilled from the four expansion research docs:
[multi-account](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/expansion/research-multi-account-org.md),
[services matrix](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/expansion/research-services-matrix.md),
[routing/serverless](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/expansion/research-routing-serverless.md),
[IAM/KMS](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/expansion/research-iam-kms-security.md).

---

## 1. What a "scenario" is

A scenario is **one thing a customer asks for that produces one coherent artifact set**. Not a
feature, not a service, not a pattern. The test: if two situations produce the same IaC with only
a parameter changed, they are one scenario; if they produce different resources, different owners,
or a different failure surface, they are two.

That test is why, for example, `alb-access-logs` and `elb-type-separation` are separate (one emits
a role + queue, the other emits a *plan* to reconfigure load balancers), and why Firehose dynamic
partitioning is *not* separate from `firehose-aggregation` (identical resources, different judgement
— so it is a parameter with a gate in `help`).

## 2. Category taxonomy (8)

| Category | Count | What lands here |
|---|---|---|
| `aws-service` | 12 | Per-service onboarding — the source is a named AWS log producer and the work is prefix/format/permission truth for *that* service |
| `operations` | 7 | Lifecycle and diagnosis, not first-time onboarding: preflight, retrofit, triage, migration, offboard |
| `multi-account` | 7 | The account topology is the problem. Estate shapes B–H from the multi-account research |
| `not-in-s3` | 6 | The logs are not in S3 and the first decision is *how to get them there* (or whether to bypass S3 entirely) |
| `core-s3` | 5 | The generic S3+SQS contract itself, independent of which service wrote the object |
| `routing` | 3 | The hop between the bucket and the queue is the subject: SNS, EventBridge, an existing queue |
| `transform` | 2 | Something must change the bytes before Abstract can decode them |
| `destination` | 1 | Abstract writes outbound (`s3_export_role`) — the only family where the permission model inverts |

Ordering inside `scenarios[]` is **by how often a real customer needs it**, not by category.
`preflight-gate` is first because it runs 100% of the time and gates everything after it;
CloudTrail (single-account, then org-trail-to-archive), GuardDuty, VPC Flow, the direct S3 contract,
ALB, WAF and the cross-account triangle occupy the next tier. Exotic transforms, the destination
role and offboarding sit at the tail.

## 3. Controlled vocabularies — fixed, and reused verbatim

Hand-rolled per-scenario values do not render downstream, so every enumerated field draws from a
closed set. All 43 entries were validated against these programmatically.

- **`difficulty`**: `starter` | `standard` | `advanced` | `expert`
- **`personas`**: `devops` | `security` only. A scenario carries `["devops"]` when the Security lane
  has nothing to decide (pure IaC), `["devops","security"]` when both lanes act.
- **`roleFamily`**: the six verified families — `s3_sqs_role`, `sqs_role`, `kinesis_role`,
  `cloudwatch_logs_api_role`, `cloudwatch_metrics_api_role`, `s3_export_role` — plus `"none"` for
  scenarios that create no role (preflight, triage, offboard). All six families are covered;
  `cloudwatch-metrics` exists in the catalog specifically so the sixth is not orphaned.
- **`abstractIntegration`**: **only the 13 ids in `launchpad.py`'s `CATALOG`**, or `"none"`.
  This was the highest fabrication risk in the file and it is enforced. Security Hub, AWS Config,
  Network Firewall, Macie, Inspector, Security Lake, EKS, MSK, CloudFront v2, NLB and CLB all carry
  `default.aws_s3_sqs_source.1_2_0` with "custom parser required" stated in `notes` — because **no
  managed integration exists for any of them**.
- **`generates`**: `cfn` | `tf` | `cli` | `ansible` | `gha`.
- **`diagramSpec.nodes[].type`**: `producer`, `bucket`, `queue`, `dlq`, `topic`, `bus`, `stream`,
  `loggroup`, `function`, `role`, `key`, `abstract`, `external`.
- **`diagramSpec.flows[].label`**: `writes objects`, `event notification`, `fan-out`,
  `transformed event`, `assume role`, `reads object`, `polls`, `subscribes`, `delivers`,
  `replicates`, `exports`, `decrypt`, `redrive`.
- **`diagramSpec.boundaries[].type`**: `account`, `region`, `org`, `trust-boundary`, `vpc`.
  Abstract's own side is always `trust-boundary`, never `account` — it is not the customer's account
  and the diagram should never imply otherwise.

Every `flows[].from`/`to` and every `boundaries[].contains` entry resolves to a node id in the same
scenario; every `relatedScenarios` entry resolves to a real scenario id. Both are validated, so the
file can be walked as a graph without defensive code.

## 4. `generates` is a TARGET, not a claim — read `notes` for provenance

Today the app generates 7 scenarios: `s3-new`, `s3-existing`, `multisource`, `cloudwatch-logs`,
`cloudwatch-metrics`, `kinesis`, `sqs` — and `gen_tf` only covers multisource plus role-only HCL.
Emitting all five formats on 43 scenarios would claim code that does not exist.

So **every entry's `notes` opens with a generator provenance tag**, and that gap list is the real
payload of this catalog for the build phase:

- `generator: EXISTS (<function>)` — ships today.
- `generator: PARTIAL` — some pieces exist, named in the note.
- `generator: NEW — <what> required` — must be built.
- `generator: GATED` — must not be built until a named `verify:` is settled.

**Ranked build order implied by the tags** (highest impact first):

1. `_cfn_crossaccount` — three separately-owned artifacts (role-C / bucket-policy-A / queue-policy-B),
   plus a `BucketOwnerAccountId` parameter threaded through `gen_cfn`, `gen_cli`, `gen_ansible` and
   `templates_tf`. Today `aws:SourceAccount` is hardcoded to the deploying account
   (`launchpad.py:297/506/622`, `gen_cli:976-979`, `templates_tf/main.tf:163,282`) and **no
   `AWS::S3::BucketPolicy` is emitted anywhere in the codebase**, so every cross-account estate
   silently misconfigures.
2. `_cfn_cwlogs_firehose` + a CloudWatch-Logs decode gate — the failure is parser-unfixable and
   structurally identical to the verified no-csv trap.
3. The preflight gate (B1–B4) as a screen, not a table row.
4. `s3_export_role` — in `TEMPLATE_FAMILIES` but `gen_cfn` has no branch for it at all.
5. Org StackSet + a batch `handoff.json` carrying a `sources[]` array.
6. `_cfn_firehose_s3`, `_cfn_eventbridge_firehose`, `_cfn_transform_lambda`.
7. Offboarding and the shared-queue detector — both trivially cheap, both currently nonexistent.

Three verified code defects are recorded inline where they bite, so they cannot be lost:
`s3:GetObject` on `bucket/*` in `_cfn_s3_new` / `_cfn_role_s3_existing` / `_perms_json("s3sqs")`
despite the README's per-prefix-scoped claim (only `_cfn_multisource` actually scopes);
`rds:DescribeDBInstances` on `Resource:"*"` in `_perms_json("cwmetrics")`; and the `ExternalId`
parameter having no `AllowedPattern` while STS enforces 2–1224 chars of `[\w+=,.@:/-]*`.

## 5. Deliberately excluded — and why

**Anti-patterns are not scenarios.** A catalog of "what the Launchpad must be able to generate"
that contains unsupported paths is a bug, not thoroughness. These stay in
`data/architecture-advisor.json` as `antiPatterns[]` / `patterns[].verdict: avoid`, where the
advisor can *argue against them*, and are absent from `scenarios[]`:

| Excluded | Why it is not a scenario |
|---|---|
| **SQS FIFO / SNS FIFO** | Settled by AWS, not preference: S3 event notifications **cannot** target a FIFO queue or a FIFO topic at all. There is nothing to generate. |
| **S3 Object Lambda** | Transforms on *read* via an access point; Abstract receives bucket+key and GETs that bucket. Routing through an OLAP requires injecting synthetic envelopes — at which point transform-on-write (`lambda-format-transformer`) is strictly simpler. |
| **Lambda re-router / queue splitter** | Reimplements in code what S3, SNS and EventBridge do declaratively. The *only* legitimate Lambda in the path is format conversion, which is why `lambda-format-transformer` exists and this does not. |
| **Two Abstract configurations on one queue** | Competing consumers — each configuration silently gets a fraction of the data. It appears only as the *problem statement* of `migrate-shared-queue-split`. |
| **CloudTrail Lake** | An event-data-store query surface with no continuous S3 delivery. It is not an ingestion path; keep the trail. |
| **`cwlogs-subscription-lambda`** | Puts a function permanently in the hot path with no S3 copy and no queue. Only justified when it is doing the `lambda-format-transformer` job, in which case use that scenario. |

**Folded into a parent rather than given a slot** (distinct facts, non-distinct artifacts):
CloudTrail Insights / NetworkActivity / Aggregated / Digest (→ `cloudtrail-single-account` notes and
prefix `help`); Transit Gateway flow logs (→ `vpc-flow-logs-s3`); ALB connection logs (→
`alb-access-logs`); Firehose dynamic partitioning (→ `firehose-aggregation` parameter);
ECS FireLens, RDS/Aurora engine logs and Lambda logs (→ `eks-control-plane-logs` notes — same
CloudWatch-or-Firehose decision, same resources); Macie and Inspector findings exports (→
`security-hub-firehose`, which is the generic EventBridge-only-findings shape, and
`generic-s3-custom-parser` for the S3 export variant); IAM Access Analyzer (same).

**Gated, present but not buildable:** `crr-centralization` ships with its go/no-go stated as a
three-minute probe test rather than an assertion — AWS docs do not state whether a replica arriving
in the destination bucket fires `s3:ObjectCreated:*`, and the entire pattern lives or dies on it.
Its `generates` is populated but the note says **do not generate until the probe is run**.

**Not in scope at all:** anything that is not AWS log-source onboarding — forwarder/OTEL deployment,
parser authoring itself (scenarios point *at* parser work, they do not specify it), detection
content, and the Abstract-side tenant operations beyond validate/create/patch/delete.

## 6. Unverified claims are marked, never smoothed over

Every uncertain fact carries `verify:` in the field where it would be acted on, rather than being
quietly asserted. The material ones: NLB/CLB coverage by `default.aws_alb.1_0_2`; whether
`cloudwatch_logs_api_role` reaches cross-account log groups; whether the Kinesis integration
registers an enhanced-fan-out consumer; the exact Route 53 Resolver key layout; CloudFront v2 vs
legacy coverage by `default.aws_cloudfront.1_0_1`; EventBridge object-key encoding; current Firehose
pricing; the `aws-s3-poll` connector's deployment status; and the entire `s3_export_role` permission
set, which the README states is resolved at runtime only. That last one means **every permission in
the `s3-export-destination` scenario is directional guidance until the live template is fetched** —
it should render with a `verify:` banner in the UI, not as generated IaC.

## 7. Wiring it in

Write target is `panel/expansion/` **only**. This file is deliberately *not* placed in `data/`,
which the app auto-loads — dropping it there would change runtime behaviour before the generators
that back it exist. Promote it (or a derived `data/scenarios.json` plus the recommended
`data/service-matrix.json`) once the `generator: NEW` items above are built and the `generates`
arrays stop being aspirational.
