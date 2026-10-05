# Part 1C — AWS Port Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every AWS template is a `templates/aws/<id>/` folder with a `template.yml`, every check green, in one PR: the generic S3 source split into one template per log source, the six other existing templates ported, the eight Launchpad-justified templates added, and the AWS half of the old catalog/export layer retired.

**Architecture:** The 1,297-line `s3-log-source.yaml` stays the single authored source, moved to `templates/aws/_snippets/s3-log-source.yaml`. A new deterministic **specializer** (`tools/templates/cfn_specialize.py`) constant-folds it for one `SourceType` value — `Ref SourceType`, `${SourceType}` inside `Fn::Sub`, `Fn::FindInMap [SourceConfig, …]`, and every `Condition`/`Fn::If`/`Rule` that then becomes constant — and prunes what becomes unreachable. Each per-source `template.yaml` is a GENERATED file (`template.yml: assemble: {from: …, set: {SourceType: X}}`), so the eight cannot drift and `generate --check` proves them current. Because logical ids and physical names are preserved (`${NamePrefix}-${SourceType}-…` folds to the same string), an existing stack updated to its per-source template replaces nothing. The other templates move with `git mv` (authored). New templates are authored, grounded in the Launchpad's generators and AWS documentation, `live_test: static` until 1E canaries them.

**Tech Stack:** Python 3.12 (`tools/templates`), cfn-lint 1.57.1, cfn-guard 3.2.1, ShellCheck, Terraform 1.15.8 + tflint, pytest; the pinned dev container; GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-10-02-consolidation-and-template-standard-design.md` (§1 layout incl. `aws/_snippets`, §2 AWS table + "New AWS templates", §3 contract, §4 AWS checks incl. "snippet assembly reproducible", §6 step 4).

**Depends on:** Part 1B merged (PR #23). Inventory: `.superpowers/sdd/2026-10-05-part1c-aws-port/inventory-aws.md` (copied in Task 0).

## Global Constraints

- One folder per template, recognised only by `template.yml`; id `aws-<role>-<what>[-<scope>]` equals the folder name; titles sentence case, ≤6 words, no "Abstract".
- AWS formats: `cloudformation`, `launch-stack`, `script`, `terraform` (Terraform only where it exists today or is requested).
- Generated files are never hand-edited: per-source `template.yaml` (assembled), `parameters.example.json`, `README.md`, the mirror.
- Never published: `*.tfvars` (except `.example`), `*.tfstate*`, `.terraform/`, `backend.tf`, keys, `.env`, `internal/`, dotfiles, anything off the allowlist. No customer name or real account id in anything that publishes (placeholders `111122223333`; the SE account `710271909689` never appears in a template).
- Physical resource names and logical ids of existing templates do not change (a rename replaces the resource). The assembled per-source templates must keep every logical id and physical-name expression of the source.
- No AWS deployment in this plan (canaries are 1E). Every new template is `live_test: static` and says in its README that it has not been deployed by Abstract yet.
- The live app stays on `fbe01ae`; `RELEASE_PAUSED` stays.
- Branch `part1c/aws-port` from `main` after 1B merges; one PR; merge only when every check is green. Commits imperative one sentence, **no co-author trailer**. Git/az/aws/pytest run with the Bash sandbox off.
- Tests: `REQUIRE_TOOLS=1 python -m pytest -q` with the scratchpad venv, cfn-guard and `ARM_TTK_PSD1` on PATH (as in 1B).

## Review Focus

- A `SourceType`-dependent expression the specializer misses (a `Ref` nested in `Fn::Join`, a `Condition` referenced from a `Rule`, `Fn::FindInMap` with a `Ref` key) → `test_cfn_specialize.py::test_no_sourcetype_reference_survives` fails naming the path.
- A per-source template whose logical ids or name expressions differ from the source's for that source → `test_specialize_preserves_identity` fails (an existing stack update would replace resources).
- A hand-edit to an assembled `template.yaml` → `generate --check` reports it stale.
- A guard rule that passes an `Fn::If`-wrapped inline policy granting `Action: "*"` → `test_guard_unwraps_fn_if` fails.
- A parameter declared differently in `template.yml` and `template.yaml` (CFN `String` 'true'/'false' declared `bool`) → `validate` fails.

---

## Rulings made while writing this plan (each with its reason; the executor records them in the ledger)

1. **Specialize, do not copy.** Eight hand-split copies of a 1,297-line template would diverge on the first fix. One authored source + a tested specializer keeps "fix once, everywhere" and satisfies spec §4 "snippet assembly reproducible".
2. **Terraform is not a format of the per-source CFN templates.** The Terraform module (`templates/aws/terraform`) configures queues/role/notifications for an EXISTING bucket for many sources at once; the CFN templates create the bucket and the producer for one source. Their parameters can never agree (`params.check` would fail every dual-format template), and presenting them as two formats of one thing would mislead. It becomes its own template, `aws-source-existing-bucket-queues` (formats `[terraform]`, files in `terraform/`, its three example roots in `terraform/examples/`). Spec §2 says "becomes the terraform/ subfolder of the S3 source templates"; this deviation is recorded in the PR.
3. **The helper stack** (`s3-log-sources-helper.yaml`, a Lambda custom resource that resolves and validates resources) becomes `aws-foundation-log-delivery-helper` (authored, `[cloudformation, script]`), with ABSEC-AWS-CF's "inline Lambda compiles" check ported as a test.
4. **StackSets** (`aws-source-s3-sqs-organization-stackset`) is `[script]` only: `deploy.sh` wraps `stackset.sh` around a chosen sibling per-source template; it has no `template.yaml` of its own.
5. **Security Lake** stays one template (`aws-source-security-lake`), `SourceName` a parameter.
6. **cfn-lint warnings are fixed, not skipped, where the fix does not change behaviour** (add `MinValue/MaxValue` matching the property's documented range to `MaxSessionDurationSeconds`; pattern-constrain ARN parameters; remove the two unreachable `Fn::If` branches W1028 names, after proving they are unreachable). Only a warning whose fix would change a deployed resource gets a `lint_skip` with the reason.
7. **Guard rule fixed, never weakened:** `no_admin_wildcards_role_inline` must evaluate both branches of an `Fn::If` and ignore `AWS::NoValue`; today it fails 5 of 7 templates on a false `RequiredPropertyError`.
8. **Launch Stack** needs an S3 https URL (GitHub raw is refused). The `launch-stack` format is declared where the app offers it today (the five non-nested templates); the button itself is built by the app (part 2) from a presigned URL. `scripts/publish.sh` (operator tool, private bucket) moves to `tools/aws-template-publisher/`.

---

## File structure

| Path | Responsibility |
|---|---|
| `tools/templates/cfn_specialize.py` | constant-fold + prune a CFN template for fixed parameter values; deterministic YAML out (keeps CFN short-form tags) |
| `tools/templates/model.py` / schema | `assemble: {from, set}` (aws only); `cloudformation` satisfied by an assembled `template.yaml`; `scope` gains nothing (AWS uses `account`, `organization`) |
| `tools/templates/generate.py` | writes assembled `template.yaml`; banner comment "Generated from _snippets/… — edit the source" |
| `tools/templates/scaffold.py` | `--cfn <template.yaml>` reader (Parameters/Outputs via `params._CfnLoader`; NoEcho→securestring; Number→int; CommaDelimitedList→array; AllowedValues→allowed; string 'true'/'false' stays string); AWS scope map |
| `tools/templates/guard/abstract.guard` | `Fn::If`-aware inline-policy rule + positive controls |
| `tools/templates/publish.py` | allow `terraform/tests/*.tftest.hcl` and `terraform/examples/**/*.tf`; `check_mirror` refuses any GitHub-raw `TemplateURL` |
| `templates/aws/_snippets/s3-log-source.yaml` | the authored generic S3 source |
| `templates/aws/<23 ids>/` | the templates (tables in Tasks 3–6) |
| `tools/aws-template-publisher/publish.sh` | private S3 upload for nested stacks / Launch Stack |
| `docs/public/aws/*.md` | ARCHITECTURE, DEPLOYMENT, SECURITY, SOURCES (split per source where it is per-source) |
| `internal/corpus/aws/` | the one corpus node, moved |
| `app/catalog/entries.yml`, `export/*`, `gate.yml`, `dist/cloud-onboarding.html` | AWS retired from the old layer (Task 7) |

---

### Task 0: Ledger, inventory, branch

- [ ] Create branch `part1c/aws-port` from `main`. Copy the AWS inventory (produced 2026-10-05) into the plan workspace as `inventory-aws.md`.
- [ ] Baseline: `cfn-lint templates/aws/cloudformation/*.yaml` (expect exit 4, 49 warnings, 0 errors) and the guard on all 7 (expect 5 FAIL `no_admin_wildcards_role_inline`) — record outputs in the ledger. These are the "before" numbers.

### Task 1: Guard rule and cfn-lint cleanliness

**Files:** `tools/templates/guard/abstract.guard`, `tools/templates/tests/test_guard.py` (+ fixtures), `templates/aws/cloudformation/*.yaml` (warning fixes only)

- [ ] Positive controls first: fixtures with an inline policy `!If [Cond, {PolicyName, PolicyDocument: {Statement: [{Action: "*", …}]}}, !Ref AWS::NoValue]` → FAIL; the same with a scoped action → PASS; `!Ref AWS::NoValue` alone → PASS; a plain policy with `Action: ["s3:GetObject","*"]` → FAIL. Run against the current rule: the PASS cases fail (RequiredPropertyError) — that is the red.
- [ ] Rewrite the rule (cfn-guard 3 `when` blocks over `Fn::If[1]` and `Fn::If[2]`, skipping `Ref: AWS::NoValue`). Green on fixtures; then the guard on all 7 real templates → PASS.
- [ ] cfn-lint: fix each of the 49 warnings per Ruling 6, one commit per warning class (W1030 MaxSessionDuration, W1030 KMS ARN, W1031, W1028). After: `cfn-lint` exit 0 on all 7. A fix that would change a deployed resource → `lint_skip: [{check: cfn-lint, reason}]` instead, recorded.

### Task 2: The specializer

**Files:** `tools/templates/cfn_specialize.py`, `tools/templates/tests/test_cfn_specialize.py`, fixtures

Interface: `specialize(doc: dict, fixed: dict[str, str]) -> dict` and `dump(doc) -> str` (YAML with short-form tags `!Ref !Sub !If !Equals !Not !And !Or !FindInMap !GetAtt !Join !Select !Split !Condition`, stable key order = source order).

Folding rules (each with a unit test):
1. `Ref P` where P fixed → the literal; `Fn::Sub` strings: `${P}` → literal (leave `${!P}` escapes and other `${X}` intact); `Fn::Sub [str, map]` likewise.
2. `Fn::FindInMap [M, <literal>, K]` → the mapping value; a mapping no longer referenced is dropped.
3. `Fn::Equals` of two literals → bool; `Fn::Not/And/Or` of bools → bool; a `Condition` that folds to a constant is removed and every reference (`Condition:` on a resource/output, `Fn::If [C, a, b]`, `!Condition C` inside another condition) is replaced by the constant / the chosen branch.
4. A resource or output whose condition is false is removed; a resource whose condition is true loses its `Condition:` key.
5. A parameter that is no longer referenced anywhere (Ref, Sub, Rules, Metadata `ParameterGroups`/`ParameterLabels`) is removed, and its Metadata interface entries with it; `Rules` whose `RuleCondition` folds false are removed, true → the assertions stay unconditional.
6. Iterate to a fixed point. `DependsOn` naming a removed resource → removed from the list.
7. Never touches anything not depending on a fixed parameter (byte-stable for the rest).

Tests that pin the contract on the REAL source (`main:templates/aws/cloudformation/s3-log-source.yaml`) for all 8 `SourceType` values:
- `test_no_sourcetype_reference_survives` (walk the output: no `Ref SourceType`, no `${SourceType}`).
- `test_specialize_preserves_identity`: every logical id in the output exists in the source with an identical body after substituting the literal; every source resource whose condition is not constant-false for that value is present.
- `test_specialized_validates`: `cfn-lint` exit 0 and the guard passes on each of the 8 outputs.
- `test_parameter_counts`: CloudTrail keeps the 10 `Ct*` + common; VPC Flow the 5 `VpcFlow*`; WAF `WafWebAclArn`; Route53 `Route53VpcIds`; the four others only the common set (counts from the inventory: 45 / 40 / 36 / 36 / 35×4 — assert exact numbers after computing them from the real file, and record them).
- Determinism: specializing twice yields byte-identical text.

### Task 3: Contract + generate support for assembled templates

**Files:** schema, `model.py`, `generate.py`, `params.py`, `scaffold.py`, `publish.py`, tests

- [ ] Schema: optional `assemble: {from: <path under templates/aws/_snippets>, set: {<Param>: <string>}}`, aws only. Model: with `assemble`, `cloudformation` is satisfied without an authored `template.yaml`; `assemble.from` must exist; every key in `set` must be a parameter of the source; a template with `assemble` must not contain an authored `template.yaml` that differs from the assembled one (generate owns it).
- [ ] `generate.expected_files`: `template.yaml` = banner + `dump(specialize(load(from), set))`. `generate --check` reports a hand edit.
- [ ] `params.check` uses the assembled document for parameters/outputs.
- [ ] `scaffold --cfn` per the File structure row; tests.
- [ ] `publish`: `terraform/tests/*.tftest.hcl` and `terraform/examples/**/*.tf` allowed; `check_mirror` flags any `TemplateURL`/`templateURL` pointing at `raw.githubusercontent.com` (CloudFormation refuses non-S3 URLs).
- [ ] Freeze the baseline: copy all 7 CFN files and the Terraform tree to `internal/migration/aws-baseline/` in one commit before any move.

### Task 4: The eight per-source S3 templates

`git mv templates/aws/cloudformation/s3-log-source.yaml templates/aws/_snippets/s3-log-source.yaml` first (one commit). Then, per row: scaffold from the specialized document, curate `template.yml` (titles from the catalog's per-source notes in `templates/aws/docs/SOURCES.md`; `never_touches` real; `find_it` on `AbstractPrincipalArn`, `ExternalId`, and the producer's resource ids; `abstract.integration` from `tools/launchpad/data/integration-truth.json` — the integration id string with `default.` and the version stripped, e.g. `cloudtrail`, `aws_s3_sqs_source`; verify it exists in that file, never invent), `deploy.sh` (aws cloudformation deploy with `--parameter-overrides file://parameters.example.json` semantics; preview with `create-change-set --change-set-type CREATE` + `describe-change-set`, `--yes` to execute; must contain `parameters.example.json`), generate, validate, lint, commit.

| New id | SourceType | Title | depends_on | Diagram (from `assets/diagrams/`) |
|---|---|---|---|---|
| aws-source-cloudtrail-s3-sqs | CloudTrail | CloudTrail logs | — | aws.s3-sqs.cloudformation (shared; per-source diagrams are 1E) |
| aws-source-vpc-flow-logs-s3-sqs | VPCFlowLogs | VPC Flow Logs | — | same |
| aws-source-waf-logs-s3-sqs | WAF | WAF logs | — | same |
| aws-source-load-balancer-logs-s3-sqs | LoadBalancer | Load balancer access logs | — | same |
| aws-source-cloudfront-logs-s3-sqs | CloudFront | CloudFront logs | — | same |
| aws-source-route53-resolver-logs-s3-sqs | Route53Resolver | Route 53 Resolver query logs | — | same |
| aws-source-s3-access-logs-s3-sqs | S3AccessLogs | S3 server access logs | — | same |
| aws-source-generic-s3-sqs | GenericS3 | Any logs in an S3 bucket | — | same |

`examples/cloudtrail.json`, `vpc-flow-logs.json`, `waf.json` → each template's `examples/default.parameters.json` converted to the generator's `[{ParameterKey, ParameterValue}]` shape — and teach `params.check` to read the CFN shape for aws templates (today it validates `examples/` as the Azure `{"parameters": …}` doc). The per-source README must state what the template creates and that WAF buckets must be named `aws-waf-logs-*` (keep the auto-name behaviour).

### Task 5: Port the six other existing templates

| New id | From (`templates/aws/…`) | Formats | Notes |
|---|---|---|---|
| aws-source-multiple-sources-one-bucket | cloudformation/s3-log-sources-multi.yaml | cloudformation, script | Its 8 nested `TemplateURL`s become `${TemplateBaseUrl}/<per-source-id>.yaml`, the `SourceType` nested parameter removed from each child; cloudwatch/kinesis/security-lake children point at those templates' files. `deploy.sh` runs the publisher first (`tools/aws-template-publisher/publish.sh`), then the deploy. README: nested stacks need the templates in a private S3 bucket. |
| aws-foundation-log-delivery-helper | cloudformation/s3-log-sources-helper.yaml | cloudformation, script | Ruling 3. Test: extract the inline `ZipFile` Python and `py_compile` it. |
| aws-source-cloudwatch-logs-api | cloudformation/cloudwatch-logs-source.yaml | cloudformation, launch-stack, script | examples/cloudwatch-logs.json → examples/default.parameters.json |
| aws-source-kinesis-stream | cloudformation/kinesis-source.yaml | cloudformation, launch-stack, script | examples/kinesis.json likewise |
| aws-source-security-lake | cloudformation/security-lake-source.yaml | cloudformation, launch-stack, script | `SourceName` stays a parameter |
| aws-access-read-role-existing-bucket-and-queue | cloudformation/read-role.yaml | cloudformation, launch-stack, script | |
| aws-source-s3-sqs-organization-stackset | scripts/stackset.sh → scripts/stackset.sh | script | Ruling 4; `deploy.sh <per-source-id> --ou … --regions …` |
| aws-source-existing-bucket-queues | terraform/ → terraform/ | terraform | Ruling 2; `deploy.sh` runs init/plan/apply in `terraform/` with `terraform.tfvars` (must name `parameters.example.json` per `params.check` — extend the check: for aws terraform-only templates, `deploy.sh` must read `terraform.tfvars`) |

`launch-stack` on the five where the app offers Launch Stack today (`app/catalog/deploy.py:33` excludes multi and stacksets). Every port commit is `git mv` + curated `template.yml` + generated files; CFN content unchanged except the multi template's child URLs (prove with a YAML-level diff showing only those keys).

### Task 6: The eight new templates (authored, static until 1E)

Ground each in: the Launchpad generator named below (read its code — it renders complete CFN for two of them), AWS documentation (cite URLs in the template's `Metadata.Sources` comment block), and `integration-truth.json` for the Abstract integration id. Every one: cfn-lint 0, guard PASS, least privilege (no `*` actions; resource-scoped where the service allows), KMS where the service requires it, `never_touches` true, README states "Not yet deployed by Abstract; canary pending".

| New id | Launchpad scenario / generator | What it builds | Abstract side |
|---|---|---|---|
| aws-source-guardduty-findings-s3-sqs | guardduty-s3-export | KMS key (GuardDuty export requires CMK) + bucket + `AWS::GuardDuty::PublishingDestination` on an existing detector + S3→SQS + read role (reuse the specializer output for GenericS3 as a nested-free base, or author against it) | `default.guardduty.*` integration |
| aws-source-network-firewall-logs-s3-sqs | network-firewall-logs | bucket + three prefixes (ALERT, FLOW, TLS) + `AWS::NetworkFirewall::LoggingConfiguration` for an existing firewall + one queue per type + role | integration per inventory; three Abstract configurations |
| aws-source-eks-control-plane-logs | eks-control-plane-logs (planned — no generator) | CloudWatch Logs subscription filter on the EKS log group → Firehose → S3 → SQS + role; enabling the cluster's control-plane logging is a documented prerequisite, not done by the template | generic S3 source |
| aws-source-security-hub-findings-firehose | security-hub-firehose (planned) | EventBridge rule (Security Hub findings) → Firehose → S3 → SQS + role | generic S3 source |
| aws-source-config-history-s3-sqs | aws-config-generic | bucket + bucket policy for AWS Config + S3→SQS + role; `AWS::Config::DeliveryChannel` only when the customer opts in (parameter), since an account has one delivery channel | generic S3 source with `json_key` per the Launchpad |
| aws-access-cloudwatch-metrics-role | cloudwatch-metrics (`_cfn_cwmetrics`, launchpad.py:2074) | read-only metrics role | per Launchpad |
| aws-destination-s3-export-role | s3-export-destination (`_cfn_s3_export`, launchpad.py:1973) | write role scoped to one bucket/prefix for Abstract's S3 destination | per Launchpad |
| aws-monitoring-sqs-dead-letter-alarms | dlq-retrofit-and-alarms (`_cfn_infra_s3` dlq option) | CloudWatch alarms on a list of DLQs' `ApproximateNumberOfMessagesVisible` + SNS topic + optional email | — |

Each is a separate commit. A scenario whose Launchpad data contradicts AWS documentation → AWS documentation wins; record the contradiction in the ledger.

### Task 7: Docs, retire the old AWS layer, CI green, PR

- [ ] `templates/aws/docs/*.md` → `docs/public/aws/` (git mv; fix the stale `templates/s3-log-source.yaml` paths and links); `SOURCES.md`'s per-source sections become each per-source template's `when_to_use`/prerequisites where they are per-source.
- [ ] `corpus/aws/*` → `internal/corpus/aws/`; `scripts/{discover.sh}` → `tools/aws-template-publisher/` or the generic template's `scripts/`; `scripts/deploy.sh` (guided, all sources) → retired with its replacement named (each template's deploy.sh) — or kept as `tools/aws-guided-deploy/deploy.sh` if it does something the per-template scripts do not; decide by reading it.
- [ ] Old layer: delete the 8 AWS entries from `app/catalog/entries.yml` (`CLOUD_COUNTS` aws 8 → 0, or remove the key), `export/build-public.sh --cloud aws` → message and exit 0 like azure, `gen_public_readmes.py` drop aws, `gate.yml` drop the cfn-lint step (templates.yml owns AWS now) and `aws` from the export loop, `LEGACY_DIRS` remove every `("aws", …)`, `app/infra/scripts/e2e.ts` expectations (Launch Stack entries) adjusted so the frozen app's tests still pass, regenerate `dist/cloud-onboarding.html` if the gate diffs it.
- [ ] `docs/TEMPLATES.md`: AWS specifics (assembled templates and `_snippets`, the specializer, Launch Stack needs S3, cfn-guard rule).
- [ ] Gates: `validate` → 13 azure + 23 aws valid; `generate --check` 0 stale; `lint` clean; `publish` builds, every link resolves; pytest green; push; PR "Part 1C: AWS port"; `gh pr checks --watch`; merge only when every check passes.

## Self-review notes

- Spec §2 AWS table: 8 per-source + multi + stackset + cloudwatch + kinesis + security-lake + read-role + terraform (as its own template, Ruling 2) + helper (Ruling 3, not in the table) = 16, plus 8 new = 24 template folders (23 + stackset counted once; recount at Task 7 and state the number).
- Spec §4 AWS checks: cfn-lint ✓, cfn-guard ✓, snippet assembly reproducible ✓ (`generate --check`), `aws cloudformation validate-template` needs credentials → deferred to 1E canaries and named there.
- Launchpad scenarios not becoming templates (cross-account triangle, notification merge, SNS fan-out, EventBridge, CMK paths, multi-region, Control Tower) are part-2 use-case pages; Task 7 writes a table in `docs/public/aws/SCENARIOS.md` mapping all 43 scenarios to templates.
