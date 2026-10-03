# Review — correctness of every generated artifact

Scope: every scenario × every format produced by
[`launchpad.py`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py)
(`gen_cfn`, `gen_tf`, `gen_cli`, `gen_ansible`, `gen_gha`, `gen_crossaccount_policies`),
inspected as an AWS reviewer, not read.

## What was actually run

| Check | Tool | Result |
|---|---|---|
| Generate 8 scenarios × 5 formats + 3 routing modes + crossaccount policies | `python3 -c` against the module | 47 artifacts written to a scratch tree |
| CloudFormation lint | `cfn-lint 1.53.2` (pip-installed into a venv) | **11/11 templates clean** — no syntax/schema defects |
| CFN required-parameter extraction | `yaml.load` with CFN tag constructors | see F5 |
| Terraform parse/validate | `tofu 1.x` (`fmt`, `init -backend=false`, `validate`) | multisource `main.tf` + `templates_tf/` **validates in all 3 modes**; every generated `.tf` **fails `fmt -check`** (F11) |
| Ansible + GHA YAML parse | `yaml.safe_load` | **8/8 Ansible playbooks fail to parse**; 9/9 GHA workflows parse |
| Bash | `bash -n` on 8 scripts (passes — the defects are inside heredocs) and a **real execution** with a stub `aws` on `$PATH` | script dies twice (F1, F2) |
| Leak grep | `grep -rn` over the generated tree | `$BUCKET`, `${data.aws_partition…}`, `GenerateDataKey` |
| AWS facts | AWS docs via WebFetch/WebSearch | see "Facts verified / dropped" |

Reproduce: generation + greps are in
`/private/tmp/claude-501/-Users-mherbert--claude/962d034a-10c7-425c-8976-c1fd2f07781e/scratchpad/gen`.

---

## Facts verified before writing, and one claim dropped

* **SNS `wildcard` operator is real** — [String value matching](https://docs.aws.amazon.com/sns/latest/dg/string-value-matching.html)
  documents a `wildcard` operator. The generated `FilterPolicy` operator is valid.
* **SNS `MessageBody` policies do traverse S3's `Records` array with an object-shaped policy** —
  the AWS sample
  [`SNS-Payload-Based-Filtering-SAM.template`](https://github.com/aws-samples/aws-sns-samples/blob/master/templates/SNS-Payload-Based-Filtering-SAM.template)
  uses exactly `{"Records":{"s3":{"object":{"key":[{"prefix":"auto-"}]}}}}`.
  **The generated SNS filter policy shape is correct. Concern dropped.**
* **`rds:DescribeDBInstances` does not support resource-level permissions** — must be `Resource: "*"`
  ([How Amazon RDS works with IAM](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/security_iam_service-with-iam.html);
  `AmazonRDSPerformanceInsightsReadOnly` grants it with `"Resource": "*"`). → F9.
* **Dropped: CloudWatch Logs `log-group` ARN trailing `:*`.** I suspected
  `_cfn_cwlogs`/`_perms_json` needed `log-group:NAME:*` for `DescribeLogStreams`.
  [CloudWatch Logs resources and operations](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/iam-access-control-overview-cwl.html)
  documents the log-group ARN as `arn:aws:logs:{region}:{account}:log-group:{log_group_name}` with
  **no** trailing `:*`. I cannot demonstrate the failure, so it is not reported.

---

## Findings

### F1 (critical) — the CLI queue-policy step emits syntactically invalid Python; the bucket name never interpolates
`launchpad.py:1189`. The f-string is terminated early by the `'` in `"arn:'"$PARTITION"':s3:::{b}"`,
so everything after it is a plain (non-f) literal: `{b}` stays literal and the escaped `{{`/`}}`
survive as doubled braces.

Generated (`gen/s3-existing/cli__abstract-onboard.sh:42`):
```
policy={"Version":"2012-10-17","Statement":[{"Sid":"AllowS3",...,"Condition":{"ArnLike":{"aws:SourceArn":"arn:$PARTITION:s3:::{b}"}},"StringEquals":{{"aws:SourceAccount":"$ACCT"}}}}}}]}}
```
Executed:
```
SyntaxError: closing parenthesis '}' does not match opening parenthesis '['
```
`bash -n` passes because the error is inside a heredoc. Consequence: `--attributes` receives an empty
string, the SQS queue policy is never applied, S3 can never deliver — or `aws` errors and `set -e`
aborts the whole onboarding. Every S3 scenario (`s3-new`, `s3-existing`, `multisource`).

### F2 (critical) — the CLI notification step references `$BUCKET`, which is never assigned
`launchpad.py:1195-1196`. Attribute access binds tighter than `+`, so
`.replace("$BUCKET", b)` applies only to the trailing literal `"\" <<'PYEOF'"` — a no-op.

Generated line 48: `python3 - "$BUCKET" "$QUEUE_ARN" "AWSLogs/" ".json.gz" <<'PYEOF'`
Executed under the script's own `set -Eeuo pipefail`:
```
run.sh: line 48: BUCKET: unbound variable   (exit 1)
```
The read-merge-write notification step — the thing the README sells as the CLI generator's
reason to exist — never runs.

### F3 (critical) — every generated Ansible playbook is invalid YAML
`launchpad.py:1285-1302`, specifically the value branch at `:1293`, which emits string values raw.

`yaml.safe_load` on all 8 generated playbooks: **8 failures, 0 successes.** Two distinct causes:
* `region: {{ region }}` (line 17) — an unquoted `{{` starts a YAML flow mapping →
  `ConstructorError: found unhashable key`.
* `Resource: *` (cloudwatch-metrics, line 43) — an unquoted `*` is an alias →
  `ScannerError: while scanning an alias … expected alphabetic or numeric character, but found '\n'`.

Latent third: `Version: 2012-10-17` parses as a **date**, not the string IAM requires.
`ansible-playbook` refuses to load the file at all — the format is 100% non-functional, against a
README that advertises "**Ansible** — `amazon.aws` playbook for the role + queue".

### F4 (critical) — Terraform interpolation leaks into the CLI and Ansible IAM policies
`launchpad.py:1206-1210` (CLI) and `:1235-1237` (Ansible) call `_perms_json()` and substitute
`${data.aws_caller_identity…}` and `${data.aws_region…}` but **not**
`${data.aws_partition.cur.partition}` (`_perms_json:1081`).

Generated `perms.json` (`gen/s3-existing/cli__abstract-onboard.sh:79`):
```json
"Resource": "arn:${data.aws_partition.cur.partition}:s3:::acme-logs"
```
Written with a quoted heredoc (`<<'EOF'`), so nothing expands it, then handed to
`aws iam put-role-policy` → `MalformedPolicyDocument`. Present in **all 8** CLI scripts and **all 8**
Ansible playbooks. The existing gate misses it: `bin/verify.sh` §3 only greps `gen_cfn`/`gen_tf`
output for `arn:aws:`, so neither the CLI nor the Ansible surface is covered.

### F5 (high) — the GitHub Actions CFN deploy omits every scenario-specific required parameter
`launchpad.py:1401-1403` passes only `AbstractAWSAccountId` and `ExternalId`.
Required parameters (no `Default`) extracted from the generated templates:

| template | required |
|---|---|
| `abstract-s3-new-bucket.yaml` | ExternalId, AbstractAWSAccountId, **NewBucketName** |
| `abstract-s3-existing-role.yaml` | … **S3BucketName, SQSQueueArn, KMSKeyArn** |
| `abstract-multisource-*.yaml` | … **BucketName** |
| `abstract-cloudwatch-logs-role.yaml` | … **LogGroupName** |
| `abstract-kinesis-role.yaml` | … **KinesisStreamName, KMSKeyArn** |
| `abstract-sqs-role.yaml` | … **SQSQueueArn, KMSKeyArn** |
| `abstract-crossaccount-role.yaml` | … **S3BucketName, BucketOwnerAccountId, SQSQueueArn, KMSKeyArn** |

`aws cloudformation deploy` fails before it reaches CloudFormation, with
`Parameters: [<the scenario's own required params>] must have values` — e.g. `[S3BucketName,
SQSQueueArn, KMSKeyArn]` for `s3-existing`, `[BucketName]` for `multisource`.
Only `cloudwatch-metrics` can succeed.

### F6 (high) — the GitHub Actions workflow points at a multisource template filename that is never generated
`launchpad.py:1360` hardcodes `infra/abstract/abstract-multisource.yaml`; `_cfn_multisource:711`
returns `abstract-multisource-{mode}.yaml` (`-direct` / `-sns` / `-eventbridge`).
Deploy step: `Path does not exist`.

### F7 (high) — EventBridge routing silently drops the suffix filter, causing duplicate ingestion
`launchpad.py:552-553` computes `sfx_rule` and never uses it; `:584` writes
`"key": [{"prefix": "{pfx}"}]{"" if not sfx else ""}` — the conditional is empty in both branches.

`overlap_findings` (`:144-162`) *deliberately and correctly* allows two sources that share a prefix
when their suffixes differ (matching S3's real rule). Feed it that legal input:

```python
srcs = [{"name":"jpg","prefix":"images/","suffix":".jpg"},
        {"name":"png","prefix":"images/","suffix":".png"}]
overlap_findings(srcs) -> []                       # accepted, correctly
gen_cfn("multisource", {...,"routing_mode":"eventbridge"}) ->
  '"key": [{"prefix": "images/"}]'                  # Rulejpg
  '"key": [{"prefix": "images/"}]'                  # Rulepng   ← identical
```
Both rules match every object under `images/`. Every `.jpg` and every `.png` is delivered to **both**
queues → both Abstract configurations ingest (and bill for) the entire prefix twice.
`direct` mode emits the suffix rule correctly and `sns` mode emits
`wildcard: "images/*.jpg"` / `"images/*.png"` correctly — EventBridge is uniquely wrong. Reachable
from the shipped `eventbridge-input-transformer` scenario
(`static/index.html:1637` `SCN_ROUTING`).

### F8 (high) — the CMK selection is a no-op for the `s3-new` and `multisource` CloudFormation paths
`gen_cfn:239` computes `kms` then discards it on the `s3-new` (`:241-242`) and `multisource`
(`:245-246`) branches — `_cfn_s3_new(o, dlq)` and `_cfn_multisource(o, dlq)` never receive it.

```
scenario           kms in CFN?   KMSKeyArn param?
s3-new                    no                  no
multisource               no                  no
s3-existing              yes                 yes
kinesis / sqs / crossaccount   yes            yes
```
The wizard offers the CMK toggle for these scenarios (`static/index.html:837`
`kms:o.kms==="cmk", kms_key_arn_param:o.kms==="cmk"`). Pick CMK + multisource → the role ships with
no `kms:Decrypt` → `AccessDenied`/`KMS.AccessDeniedException` on GetObject after a green stack.
The Terraform multisource path **does** pass `kms_key_arn` into the module
(`gen_tf:998`) — so the two IaC formats for the same scenario are not equivalent.

### F9 (high) — `rds:DescribeDBInstances` is scoped to an ARN it cannot be scoped to
`_perms_json:1116-1118` emits
`"Resource": "arn:${…partition}:rds:{region}:{account}:db:*"`. The action does not support
resource-level permissions (verified above): the `DescribeDBInstances` request carries no resource
ARN, so a statement whose `Resource` is a specific ARN cannot match it and the call is denied —
the CloudWatch Metrics source loses RDS enrichment.
`_cfn_cwmetrics:897-898` uses `Resource: '*'` and is correct → a second **CFN/TF divergence for the
same scenario**, and the comment at `:1110-1111` asserting rds "CAN be scoped" is wrong.

### F10 (high) — the CLI generator ignores multisource entirely: one queue, empty prefix
`gen_cli` never reads `o["sources"]` (only `_perms_json` does). It builds a single queue from
`o["name"]` (`:1179`) and a single notification from `o["prefix"]`/`o["suffix"]` (`:1195`).
The wizard renders no `#d-prefix` input for the `multisource` scenario
(`static/index.html:706-724` — the prefix field exists only for `crossaccount` and `s3-existing`;
multisource collects per-row prefixes via `devSrc(i,'prefix',…)` at `:805`), so `o.prefix` is
undefined. Generated with a multisource payload:
```
aws sqs create-queue --queue-name abstract-source-notify …          # ONE queue for N sources
python3 - "$BUCKET" "$QUEUE_ARN" "" "" <<'PYEOF'                     # prefix "" = the whole bucket
```
`gen_cfn` refuses an empty prefix with a human error ("An empty prefix matches the whole bucket, so
it would collide with every other source", `:447-449`) — the CLI path bypasses that guard and would
wire one queue for the whole bucket. One queue for N sources is precisely the
one-configuration-per-queue violation the app exists to prevent. Also diverges from CFN/TF, which
create N queues named `${AWS::StackName}-<source>`, so the CFN `ManualStep` output
("Attach the QueueConfigurations… with the generated CLI script", `:700-705`) points at a script
that creates differently-named queues.

### F11 (high) — the generated GitHub Actions Terraform job fails on the Launchpad's own generated HCL
`gen_gha:1334` runs `terraform fmt -check -recursive`. `tofu fmt -check -diff` on every generated
`.tf`: **7/7 role.tf and 3/3 multisource main.tf fail.** Examples:
```diff
-  assume_role_policy = jsonencode({"Version": "2012-10-17", "Statement": [{"Effect": …
+  assume_role_policy = jsonencode({ "Version" : "2012-10-17", "Statement" : [{ "Effect" : …
-    vpcflow = { prefix = "vpcflow/", … }
+    vpcflow    = { prefix = "vpcflow/", … }
```
First PR after adopting the generated workflow red-lights before the plan job ever runs.
(`terraform validate` itself passes — `tofu validate` succeeds on all four single-source cases and
all three multisource modes with `templates_tf/` alongside.)

### F12 (medium) — the CLI handoff hardcodes `notification_attached: true`
`gen_cli:1222`. It is emitted `true` unconditionally — including for `s3-existing`/`multisource`
where the notification step (F2) aborted, and for `cloudwatch-logs`/`kinesis`/`sqs` where there is
no notification at all. `validate_handoff:2081-2083` gates its single most important warning on
this flag:
> "notification_attached is not true — validate will pass (role check only) but NO events will flow"

A hardcoded `true` suppresses the one check the platform provably cannot perform, producing the
"validated but zero events" state the README names as the motivating failure.

### F13 (medium) — the CLI handoff emits a `template_family` no consumer recognises
`gen_cli:1219` falls back to the raw scenario key for non-S3 scenarios (`"cloudwatch-logs"`,
`"kinesis"`, `"sqs"`, `"crossaccount"`), while `FAMILY_REQUIRED:2053-2059` is keyed on
`cloudwatch_logs_api_role` / `kinesis_role` / `sqs_role`. `validate_handoff:2068` falls back to
`s3_sqs_role`. Run:
```json
{"ok": false,
 "missing": ["aws.s3_bucket","aws.sqs_url","aws.sqs_queue_arn"],
 "family": "cloudwatch-logs"}
```
Three irrelevant "missing" fields for a CloudWatch Logs source, and the genuinely required
`log_group_name` (which the CLI also never emits) is never checked. The CLI also emits
`"s3_bucket":"acme-logs"` for a scenario with no bucket.

### F14 (medium) — `_cfn_s3_new`'s `Prefix` parameter claims to scope the read grant; it does not
`launchpad.py:265` — "Key prefix scoping the notification **+ read grant**". `:345`:
```yaml
- Effect: Allow
  Action: [ s3:GetObject ]
  Resource: !Sub 'arn:${AWS::Partition}:s3:::${NewBucketName}/*'
```
The grant is bucket-wide. A security reviewer approving the stack on the parameter description is
approving a broader read than they think. `_perms_json:1089` (Terraform, same scenario family)
scopes GetObject to `bucket/{prefix}*` — third CFN/TF divergence.

### F15 (medium) — SNS routing mode ships with no instruction to attach the S3→SNS notification
`_cfn_multisource:699-710` emits the `ManualStep` output for `direct` and `eventbridge` only.
`mode == "sns"` creates the topic, the topic policy, the subscriptions and the queues — and says
nothing about the S3 side. `grep -c ManualStep`: direct 1, eventbridge 1, **sns 0**. The stack
deploys green and no object ever reaches a queue.

### F16 (medium) — the cross-account queue-policy apply command produces a JSON *string literal*
`gen_crossaccount_policies:837-838`:
```
aws sqs set-queue-attributes --queue-url <URL> \
  --attributes Policy="$(cat queue-policy.json | python3 -c 'import sys,json;print(json.dumps(sys.stdin.read()))')"
```
`json.dumps()` of the file contents returns a quoted, escaped JSON *string*. Actual output:
```
"{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
...
```
SQS receives a Policy attribute whose value begins and ends with `"` and contains `\"` escapes →
`InvalidAttributeValue`. The embedded newlines and commas also break the CLI's `key=value`
shorthand parser. Nothing in the queue-owner's document works as written.

### F17 (low) — `new_bucket: true` for multisource promises a bucket the template never creates

`_cfn_multisource:458-459` changes the `BucketName` parameter description to
"The logs bucket (created here)" when `o["new_bucket"]` is set. No `AWS::S3::Bucket` resource is
ever emitted in that function — the branch only rewrites help text.

**Not reachable from the SPA today**: every writer of `new_bucket`
(`static/index.html:838`, `:1719`, `:1728`) sets it to `scenario === "s3-new"`, so it is never true
for `multisource`. It *is* reachable via `POST /api/templates/generate` with
`{"scenario":"multisource","options":{"new_bucket":true}}`, which the app exposes. Whoever reads the
parameter description then supplies a bucket name that does not exist; the stack creates queues and
a role against nothing.

### F18 (medium) — nothing generated emits the producer-side CMK key-policy statement
`grep -rn GenerateDataKey` over all 47 generated artifacts: **zero hits.** The README lists this as a
baked-in hard-won fact (lines 104-106): the producer service principal needs
`kms:GenerateDataKey*`+`Decrypt` in the **key policy**, and the failure is silent and invisible to
the DLQ. `templates_tf/variables.tf:245` documents it and `templates_tf/outputs.tf` emits
`required_kms_key_policy_statement` — so the Terraform module handles it and **no other format
does**. A DevOps user on the CFN/CLI/Ansible path with a CMK gets the loud half (role `kms:Decrypt`)
and none of the silent half.

### F19 (low) — `gen_crossaccount_policies` hardcodes the `aws` partition
`launchpad.py:797, 800, 810` emit `arn:aws:s3:::…`. Every other generator resolves the partition
(`${AWS::Partition}`, `data.aws_partition`). In GovCloud/China the bucket policy and the queue
policy both silently never match. `bin/verify.sh` §3's partition check only inspects `gen_cfn` and
`gen_tf`, so this file is outside the gate.

### F20 (low) — `_cfn_kinesis` grants the stream across every region
`launchpad.py:925`: `arn:${AWS::Partition}:kinesis:*:${AWS::AccountId}:stream/${KinesisStreamName}`.
Any same-named stream in any region is readable. `_perms_json:1124` (Terraform) pins
`${data.aws_region.cur.name}` — fourth CFN/TF divergence, and it contradicts the
`_perms_json` docstring's "no statement uses a wildcard where a real ARN exists".

---

## Clean

* All 11 generated CloudFormation templates pass `cfn-lint 1.53.2` with zero findings.
* `tofu validate` succeeds for all four single-source `role.tf` cases and all three multisource
  `main.tf` modes against `templates_tf/`; the module declares every variable the generated root
  passes (`routing_mode`, `manage_bucket_notification`, `kms_key_arn`, per-source
  `integration`/`dataformat`).
* SNS `FilterPolicy` shape and `wildcard` operator are both correct (see facts section).
* DLQ redrive targets are created in the same stack; `Threshold: 0` +
  `GreaterThanThreshold` + `TreatMissingData: notBreaching` is the right alarm shape; the
  EventBridge target DLQ gets its own `events.amazonaws.com` queue policy scoped by
  `aws:SourceArn` to the rule.
* Confused-deputy conditions (`aws:SourceArn` + `aws:SourceAccount`) are present on every S3→SQS and
  S3→SNS resource policy, and `_cfn_crossaccount` correctly parameterises
  `BucketOwnerAccountId` rather than defaulting to `AWS::AccountId`.
* All 9 GitHub Actions workflows are valid YAML with `permissions: id-token: write` and an
  `environment:`-gated apply.

## Gate gaps this review exposes

`bin/verify.sh` §3 asserts only that `gen_tf`/`gen_cli`/`gen_ansible`/`gen_gha` return non-empty
strings (`assert fn(scen,o)[1].strip()`). Nothing parses the Ansible YAML, nothing executes or
lints the bash beyond that, nothing extracts CFN parameters and compares them to the GHA overrides,
nothing runs `fmt -check` the way the generated workflow does, and the partition grep covers only
two of the six generators. F1–F4 and F11 are all inside that blind spot.
