# Abstract AWS Launchpad — Readiness Review

**Date:** 2026-07-30 · **Reviewers:** 4 independent lenses (first-run customer engineer, product/UI, principal AWS architect, QA lead on the test suite) · **Synthesis:** verified independently against the shipped tree before writing.

All line numbers below were re-read at synthesis time. Every claim marked *verified* was reproduced by running the shipped code, not by reading a reviewer's report.

---

## 1. Verdict

**Not ready to put in front of a customer — but the two things that block it are both small, well-localized fixes, not redesigns.** The onboarding narrative is genuinely strong: the two-values framing, the build-order panel that says out loud "this template alone does NOT make events flow", the CLI script's read-merge-write notification handling, and the tenant-mixing guards are all better than what a competent engineer would write unaided. The AWS factual content survived a principal-architect audit almost intact. What blocks shipping is that the product's central deliverable does not work end to end.

**Blocks shipping (2):**
1. **The deployment record exports with no AWS values, and the app's own importer then refuses it.** `devExport` (`static/index.html:1596`) scrapes `#d-kv`, a table nothing in the file ever populates, so the record's `aws` block has no `role_arn`, `sqs_url`, `region` or `sqs_queue_arn`. `secLoadRecord` (`:2041`) hard-returns on that. Both teams get told to go ask the other, forever. This is a closed loop with no path through the product — and the real values are already sitting in `S.devops.outputs`.
2. **The "Customer CMK" toggle is silently ignored by three of four generators.** Terraform, CLI and Ansible emit zero KMS statements. The role deploys, validate passes (AssumeRole works), the integration is created, and it ingests nothing forever because every `GetObject` 403s on KMS — with nothing on screen saying so.

**Fix soon (does not block a controlled pilot, must not reach GA):** the DLQ toggle is inert for the `s3-existing` scenario in all four generators; every YAML artifact including the Ansible playbook and the GitHub Actions workflow is badged "CloudFormation" with a CFN deploy command that omits two required parameters; the generated Ansible playbook aborts on undefined variables *after* creating the IAM role; `s3:ListBucket` carries no `s3:prefix` condition and the default empty prefix collapses `GetObject` to whole-bucket read; the External ID is non-secret in CloudFormation (no `NoEcho`, re-published as an Output) while Terraform marks it `sensitive`; the multisource direct-mode queue policy hardcodes `aws:SourceAccount` to the deploying account, breaking the normal cross-account log-archive shape.

**Documented limitation (acceptable if written down):** "S3 notifications are not retroactive" never appears anywhere in the AWS-side build/deploy flow — only on the Advisor's Gotchas tab; the two HTML reference documents are not linked from the app at all; section 4 advertises three paste formats and implements one.

**One customer-facing claim is simply false** and belongs in its own bucket because it will misdirect a real investigation — see section 4.

---

## 2. Does it make sense?

**Mostly yes as a document, no as a tool.** A competent stranger reads the screens and understands *why* they are doing each step — which is the hard part, and this kit gets it right. What defeats them is that several controls silently do nothing, and the failures are worded as if the other team is at fault.

The first-run reviewer, given only "onboard CloudTrail to Abstract," got this far cleanly and then hit a wall. The specific confusing text:

- **The handoff dead end.** After deploying and pasting stack outputs, the toast says `Outputs captured: role_arn, sqs_url, s3_bucket` — encouraging, and true, they *are* in state. But the exported record does not contain them, and the Abstract side answers: *"This deployment record is missing aws.region, aws.role_arn, aws.external_id, aws.s3_bucket, aws.sqs_url, aws.sqs_queue_arn — ask DevOps to re-export rather than patching by hand."* DevOps re-exports and produces a byte-identical file. The error blames a human for a code defect. **Verified:** reproduced the exact object `devExport` builds with `kv={}` and ran it through the real `validate_handoff` → `{"ok": false, "missing": ["aws.region","aws.role_arn","aws.external_id","aws.s3_bucket","aws.sqs_url","aws.sqs_queue_arn"]}`.

- **Fields that invite typing and swallow it.** `static/index.html:1278-1301` renders eight inputs — region, bucket, prefix, log group, stream, queue ARN, queue URL, bucket owner — with no `onchange` on any of them. The only code that ever read them, `devNext1()` at `:1313`, has zero call sites; it was orphaned by the wizard-to-single-form conversion. **Verified:** `devSet(` appears wired to exactly five controls (`:1138` `#d-acct`, `:1140` `#d-ext`, `:1188` dlq, `:1190` kms, `:1192` `#d-kms`) and to nothing in the Configure block.

- **A promise the code does not keep.** `:1755-1757` reads verbatim: *"A `deployment-record.json`, raw `describe-stacks` / `terraform output -json`, or just the values. Anything with a role ARN in it."* Paste a raw `describe-stacks` outputs array — exactly what the AWS screen tells you to copy — and you get *"This deployment record is missing `<not an object>`."* **Verified:** `validate_handoff([{"OutputKey":"RoleArn",…}])` → `{"ok": false, "missing": ["<not an object>"]}`, interpolated straight into the toast. The AWS side already has array-parsing logic; the Abstract side has none.

- **A run command that does not run.** `RUN_CMD` at `:1240` keys off file extension, and `launchpad.py:3419/3431/3433` all label CFN, Ansible and GitHub Actions as `lang="yaml"`. **Verified by reading all four.** So three unrelated files are captioned "CloudFormation" with `aws cloudformation deploy … --parameter-overrides ExternalId=… AbstractAWSAccountId=…` — which fails on the real template too, because `S3BucketName` and `SQSQueueArn` have no `Default`. The GHA generator passes all four parameters correctly, so the right command is known, just not shown.

**Do the documents answer their questions?** The field guide and the 12-step runbook are good — "Five failures that look like nothing is wrong" and the KMS-trap section are exactly what a stuck engineer needs. But **nothing in `static/index.html` links to either one**, so a customer running `launchpad.py` has no path to them. The retroactivity fact, which is the single most likely cause of "I did everything and nothing arrived," lives only in `data/architecture-advisor.json:683` on a tab the build flow never routes through. Step 5 says only *"The S3 → queue notification is attached (if not, events never flow)"* — which implies that if it *is* attached, everything flows, including the 90 days already in the bucket. It will not.

---

## 3. Blocking defects

### B1 — CRITICAL · The deployment record is exported empty; the app then refuses its own file
**Where:** `static/index.html:1221` (empty `<table id="d-kv">`), `:1596` (`devExport` reads it), `:1590` (`devParseOutputs` writes the real values to `S.devops.outputs` instead), `:2041` (`secLoadRecord` hard-returns on `!v.ok`), `launchpad.py:3225` (`validate_handoff`).
**Who it breaks:** every customer, on the single handoff the product exists to make work.
**What breaks:** `grep d-kv static/index.html` returns exactly two hits — the empty table and the read. No writer exists, so `kv` is always `{}` and the record's `aws` block is `{prefix, kms_key_arn, stack_name, notification_attached}`. Validate/Create stay permanently disabled because `S.security.record` is never assigned.
**Fix:** one line — `aws:{...(d.outputs||{}), prefix:…, kms_key_arn:…, stack_name:…, notification_attached:…}`. `devParseOutputs` already fills `S.devops.outputs` with exactly the right keys. **Must be applied together with B3, in that order** — see below.

### B2 — CRITICAL · "Customer CMK" is honored only by CloudFormation; the other three generators fail silently in production
**Where:** `kms:Decrypt` appears only in the CFN emitters (`launchpad.py:298, 531, 954, 1217, 1250`). UI toggle at `static/index.html:1190`.
**Who it breaks:** any Terraform, CLI or Ansible shop with an SSE-KMS log bucket — i.e. most enterprises.
**What breaks — verified by running the generators:** for `s3-existing` with `kms:true` and a key ARN set,

| generator | length | occurrences of "kms" | `kms:Decrypt` |
|---|---|---|---|
| `gen_cfn` | 3086 | 5 | 1 |
| `gen_tf` | 1976 | **0** | **0** |
| `gen_cli` | 10051 | **0** | **0** |
| `gen_ansible` | 2979 | **0** | **0** |

Not "different syntax" — the string `kms` does not appear. The failure is invisible: `terraform apply` succeeds, validate passes because AssumeRole works, the integration is created, and zero events arrive forever.
**Fix:** add the `kms:Decrypt`/`kms:DescribeKey` statement to `gen_tf`, `gen_cli`, `gen_ansible` from the same `options.kms` branch CFN uses. Until then hard-block the non-CFN tabs when `kms` is on — the route already validates centrally for multisource. Separately, one "KMS key ARN" field cannot express both sides of the trap the kit itself documents (the *role* needs Decrypt on the **bucket** key; `s3.amazonaws.com` needs `GenerateDataKey*` in the **queue** key policy) — ask which key it is.

### B3 — CRITICAL (coupled to B1) · Region has no writer, so fixing B1 alone turns a caught error into a silent wrong-region deployment
**Where:** `static/index.html:564` initializes `opts:{region:"us-east-1", …}`; `#d-region` (`:1278-1301`) has no handler; `:1590` stamps `region:S.devops.opts.region` into `outputs`; `:2097` `secParams()` sends `region:a.region`.
**Who it breaks:** every customer outside us-east-1.
**What breaks:** today region is *missing* from the record, so `validate_handoff` catches it. **After B1's one-line fix, region becomes present-but-hardcoded-`us-east-1`** — so validation passes, the integration is created against the wrong region, and it silently ingests nothing. That is strictly worse than today's failure. It already bites the CLI path independently: **verified** `gen_cli("s3-existing", region="eu-west-1")` emits `REGION="eu-west-1"` and differs from the us-east-1 output, so a customer who typed `eu-west-1` runs a script that creates the queue in a region the S3 notification cannot target.
**Fix:** wire the Configure block to state — `onchange="devSet('region',this.value)"` and the same for bucket/prefix/log group/stream/queue ARN/queue URL/bucket owner — **before or in the same change as B1**, then delete `devNext1`/`devNext2`.

### B4 — HIGH · "Dead-letter queue + alarm: Yes" produces no DLQ in any `s3-existing` artifact
**Where:** toggle at `static/index.html:1186-1188`; `gen_cfn`/`gen_tf`/`gen_cli`/`gen_ansible`.
**What breaks — verified by the same generator run:** `redrive`/`dead-letter`/`deadletter` count is **0 in all four artifacts** for `s3-existing` with `dlq:true`. (The panel reported this for two generators; the measured result is all four.) The toggle does work for `s3-new` CFN, which emits `DeadLetterQueueMain` + `DlqAlarmMain`. So the same on-screen choice means two different things depending on scenario, with no indication which. Poison messages age out at `MessageRetentionPeriod` with no DLQ to inspect and no alarm to page anyone.
**Fix:** emit `RedrivePolicy` + DLQ + an `ApproximateNumberOfMessagesVisible` alarm in the paths that create a queue, or grey the toggle out with the reason where nothing does. A toggle that changes nothing is worse than an absent toggle.

### B5 — HIGH · The generated Ansible playbook aborts on undefined variables, after creating the IAM role
**Where:** `gen_ansible` → `abstract-role.yml`: the policy task references `{{ queue_arn }}` (never defined, never registered — the queue task registers `abstract_queue`) and bare `{{ aws_partition }}` twice, while the trust policy correctly uses `{{ aws_partition | default('aws') }}`.
**What breaks:** task 1 creates the queue, task 2 creates the role, task 3 dies on `'aws_partition' is undefined`. The customer is left with a half-built role carrying no permission policy and no guidance on whether to re-run, import or delete. The `vars` block also ships literal `SET_ME` placeholders for the account and External ID the user already typed in step 1 — the CLI script bakes those in, the playbook does not.
**Fix:** `queue_arn: "{{ abstract_queue.queue_arn }}"`, apply the same `default('aws')` guard, interpolate the values already collected.

### B6 — HIGH · Every YAML artifact is mislabeled and given a command that fails
**Where:** `launchpad.py:3419, 3431, 3433` (all `lang="yaml"`); `static/index.html:1240` `RUN_CMD`, rendered per file at `:1251`.
**What breaks:** verified above. Ansible and GHA files captioned "CloudFormation"; `aws cloudformation deploy` on a playbook yields an unhelpable template-format error; on the real template the shown command omits `S3BucketName` and `SQSQueueArn`, neither of which has a `Default`, so the deploy fails with *"Parameters: [S3BucketName, SQSQueueArn] must have values"* — and the literal `…` sends the user hunting for values they typed into step 3 (and which B3 discarded).
**Fix:** key `RUN_CMD` off the generator, not the extension, and build the CFN command from the actual parameter list — the GHA generator already does exactly this.

---

## 4. Wrong or overstated claims

> **RESOLVED 2026-07-31.** C2, C3, C4 and C5 are all closed, each with a regression
> test that fails if it comes back (Journey 30), and the five test gaps T1-T5 are closed
> too, each mutation-proven (Journeys 31-32, plus an assertion FLOOR so a suite that
> silently stops running fails instead of printing a green tick).
>
> Two decisions are worth recording because they went against the fix text above.
> **C3** was decided in the not-secret direction: the External ID is an
> anti-confused-deputy nonce, deliberately visible in the app, templates, outputs and
> exports, so the fix was to make the PROSE consistent rather than to add `NoEcho`.
> Terraform still masks it in plan/apply logs, which is log hygiene rather than secrecy.
> **C4's fourth part** (the sibling-prefix leak, where `AWSLogs` also grants
> `AWSLogs-secret/`) is eliminated, but not by forcing a trailing slash as suggested -
> that would break legitimate filename-fragment prefixes. Instead a prefix must SAY which
> it is: `AWSLogs/` is a folder, `AWSLogs*` is a deliberate fragment, and an ambiguous
> `AWSLogs` is normalised to `AWSLogs/` and reported. The same rule is enforced three
> times over - at generate time (`normalize_prefix`), at deploy time (an `AllowedPattern`
> on every template's `Prefix` parameter), and in the shipped Terraform module (a
> variable validation that fails rather than normalises, because HCL is edited on
> purpose).
>
> The gate also gained **cfn-lint** as a required rung. It found a real defect on the day
> it was added that YAML parsing had passed: a `BucketOwnerAccountId` parameter emitted
> in multisource/eventbridge mode where nothing consumes it, reading as though
> cross-account were handled when it is not.
>
> Details below are kept as the record of what was wrong.


This section matters most: these are statements a customer will act on.

### C1 — "Double delivery is impossible" is false, and will send a duplicate-count investigation to the wrong team
`aws-field-guide.html:541`, verbatim: *"One object reaches exactly **one** queue. S3 refuses configurations that would make it ambiguous, so double delivery is impossible here."*

The overlap rule guarantees one object reaches one *destination*. It says nothing about delivery *count*. AWS's own documentation states S3 Event Notifications is designed to deliver **at least once**, and that "on rare occasions, Amazon S3's retry mechanism might cause duplicate S3 Event Notifications for the same object event." A customer on direct mode seeing an event count a few percent above the object count reads line 541, concludes duplication is structurally impossible, and hunts for a parser or Abstract-side bug. They also pay twice for data the guide told them could not arrive twice. **Verified:** `data/architecture-advisor.json` frames duplicate ingestion as an SNS/EventBridge-only risk; none of the 35 gotchas mentions at-least-once or S3 retry duplicates.
**Fix:** qualify 541 to exactly what the overlap rule guarantees, and add a gotcha stating ingestion must be treated as at-least-once in **every** routing mode. This also makes the "prefer duplicates over gaps" migration advice at `architecture-advisor.json:1072` self-consistent.

### C2 — The two shipped artifacts state opposite S3 notification quotas, and the wrong-looking one is labeled "verified"
**Verified by direct read:** `data/architecture-advisor.json` quotas contains `{"id":"s3-notifications-per-bucket", "value":"100", "adjustable":false, "confidence":"verified"}`, against the field guide's Quotas table: *"S3 notification rules — No count limit … observed."* Mutually exclusive. A customer planning 40 per-source queues off one org-trail bucket is told by the Advisor to re-architect and by the guide that no ceiling exists — and `confidence:"verified"` is the one they will trust.

The second-order problem is the real finding: **`confidence:"verified"` is itself an unsupported claim** if nobody checked the S3 quotas page. That label is load-bearing throughout `architecture-advisor.json`; one instance of it being wrong devalues all of them. I am reporting the contradiction, not adjudicating it — settling it is a Monday task. (Related, minor: the multisource generator emits N `QueueConfiguration` entries with no count check. With a 30-integration tenant cap the practical exposure is small — one clause in this fix, not its own ticket.)

### C3 — The kit contradicts itself on whether the External ID is a secret
**Verified:** `grep -c NoEcho launchpad.py` → **0**; all nine generated CFN scenarios contain an `ExternalIdOut` output; `gen_tf` emits `variable "external_id" { sensitive = true }`. So Security guards the value in the trust pack, and then CloudFormation publishes it to anyone holding `cloudformation:DescribeStacks` — a permission routinely inside `ReadOnlyAccess` — as both a parameter and an output, in console plaintext. The DevOps→Security handoff already carries the value, so the Output buys nothing.
**Fix:** `NoEcho: true` on the parameter, delete `ExternalIdOut`. One decision applied consistently across CFN and TF.

### C4 — IAM is narrower than most kits but three things fail a senior review
**Verified:** `grep -c "s3:prefix" launchpad.py` → **0**, across six `s3:ListBucket` statements (`launchpad.py:453, 515, 834, 936, 1106, 1447/1463`). So the Abstract role can enumerate every key in a bucket that may also hold unrelated sensitive exports — a full key inventory is itself disclosure. `GetObject` is scoped to `${Prefix}*` with `Prefix` defaulting to `''`, which resolves to `arn:aws:s3:::bucket/*`; and the `s3_export` template's parameter help actively invites `S3BucketName='*'`, i.e. GetObject on every bucket in the account. Third, `launchpad.py:1213` grants Kinesis `GetRecords` across **all regions** (`kinesis:*:${AWS::AccountId}:stream/${KinesisStreamName}`) while every other template pins `${AWS::Region}` — a data-residency problem for a customer with same-named streams per region, and strictly more than the region-scoped Abstract configuration can use.
**Fix:** `Condition: {StringLike: {"s3:prefix": ["${Prefix}*"]}}` on ListBucket; make `Prefix` required with a trailing-slash pattern (this also closes the sibling-prefix leak where `AWSLogs` grants `AWSLogs-secret/`); reject `*` for `S3BucketName`; pin the Kinesis region.

### C5 — The multisource template regresses the cross-account trap the kit elsewhere prevents
**Verified:** `launchpad.py:683-684` hardcodes `'aws:SourceAccount': !Ref 'AWS::AccountId'` in the direct branch, and `grep "BucketOwner" launchpad.py` hits only the s3-existing/crossaccount path (918, 968, 1000, 1023, 1875, 3173) — never the multisource generator, whose parameters are `ExternalId`, `AbstractAWSAccountId`, `BucketName`, `KMSKeyArn` with no bucket-owner input. In the normal enterprise shape (org bucket in a log-archive account, queues deployed from security tooling — which the multisource TF explicitly supports via `manage_bucket_notification = false`), the stack deploys clean and S3's `SendMessage` is denied because `aws:SourceAccount` is the queue account. Per the kit's own `direct-hop-has-no-dlq` gotcha there is no DLQ on that hop and no alarm: the queue sits at 0 and everything reports healthy.
**Fix:** add `BucketOwnerAccountId` defaulting to `!Ref AWS::AccountId` and use it for `aws:SourceAccount` in both the direct queue policy and the SNS topic policy. `gen_crossaccount_policies` (`launchpad.py:1000, 1023`) already does this correctly — copy it.

---

## 5. Test gaps — what can regress silently today

The suite is real: **665 passed · 0 failed** on a clean tree (verified), and its breadth held up under mutation — generators, the notification read-merge-write, and the DevOps routing gate all produced genuine failures when broken. But its two most load-bearing contracts are untested, and the gate reports missing tooling as success.

| # | Gap | Proof |
|---|---|---|
| **T1** | **The deployment-record contract is never round-tripped.** Journey 1 feeds `/api/handoff/validate` a record hand-typed at `bin/test_journeys.py:159-172`; journey 12 parses the CLI's record but never posts it to the validator. Rename `sqs_url` → `queue_url` in **only the two real producers** (`launchpad.py:1722` CLI heredoc, `:486/:1129` CFN Outputs) and every customer dead-ends on import — suite stays **665/0**. Renaming all 19 occurrences (which hits the validator too) *does* fail, proving the tests only notice when the test's own literal disagrees with the validator. |
| **T2** | **The API `parameters` payload has no executing test.** The product builds it in JS `secParams()` (`static/index.html:2094-2106`). Deleting `external_id` and `role_arn` from it keeps the suite at **665/0**. Journey 22 asserts against Python `family_params()` — which **verified** has no request-path caller (`launchpad.py:3071` definition, `:3336` bootstrap only) and returns only `{s3_bucket, sqs_url, sqs_queue_arn}`, omitting all five base fields its docstring claims. The tests assert against a data mirror while the shipped builder is covered by one grep for the *absence* of `template_name`. |
| **T3** | **Missing tooling reports as success.** `PYTHONPATH=/tmp/noyaml python3 bin/test_journeys.py` (yaml stubbed to raise ImportError) → **596 passed · 0 failed / All journeys pass, exit 0** — verified. The 69 vanished assertions are the deep ones: all CFN/Ansible/GHA structural parsing, build-order reconciliation, and every routing-semantics check (SNS `FilterPolicyScope`, EventBridge `InputTransformer`). `bin/verify.sh:11` — `skip(){ printf …; }` — sets no `FAIL`, so its terraform branch prints *"generated HCL NOT validated (this is how the comma bug shipped)"* and the gate still reports ALL CHECKS PASSED. Nothing asserts an assertion floor. |
| **T4** | **The diagnose chain is grep-tested, not executed.** Its only coverage is seven substring searches for tokens inside `_a_diagnose`'s own source string plus one 422 arg check. Replacing every `steps.append` with a no-op lambda keeps the suite at **665/0** — the headline "why is no data arriving" feature returns an empty step list and the gate is green. Substring greps would also match a commented-out implementation. |
| **T5** | **Two assertions that cannot fail.** `bin/test_journeys.py:1294` is `"SEC_STEPS" not in html or "onecol" in html` — `onecol` appears 4× in `static/index.html` (`:491, :494, :1127, :1683`, verified), so the disjunct is `or True`; injecting `const SEC_STEPS=[1,2,3]` — the exact regression the line guards — passes. `:198` asserts `L._multipart({"name":"Café — ✓"})[1].decode("utf-8") is not None`; `bytes.decode()` returns a `str` or raises, so it is unconditionally true, and its only reaction to a real defect is `UnicodeDecodeError` — which, because `main()` (`:1920-1941`) wraps no journey in try/except, aborts the run before the `N passed` line prints, leaving `verify.sh`'s `grep -A20 '^Failures:'` with nothing to show. Same weak-disjunction shape at `:324` and `:932`. |

---

## 6. Verified correct — do not re-litigate

**Product / flow**
- The CLI script's notification handling is better than the AWS docs: read-merge-write instead of replace, and an overlap validator implementing S3's real rule (conflict requires **both** prefix and suffix to overlap; empty suffix matches everything) that refuses to write rather than losing the document. Mutation-tested: forcing `cur = {}` produces real failures.
- The build-order panel names prerequisites and states the trap out loud: *"This template alone does NOT make events flow — with no queue and no notification the configuration validates green and ingests nothing."* The single most useful thing on the screen.
- `devScenariosFor()` filters layout options to the chosen integration's family — no guessing between six families.
- Trust-pack and tenant safety rails work in both directions: cross-tenant pack refused (`:1919-1921`), cross-tenant record refused (`:2044-2046`), both naming the two tenant IDs; non-UUID External ID rejected with "Don't invent one"; re-minting gated behind a confirm modal once a pack is exported; pasting Abstract's own role ARN caught with *"that's the trusting principal, not your role"*.
- Multi-source rows are wired correctly (`:1507` `devSrc` commits each field on change and re-checks overlap) — unlike the single-source fields, they survive a re-render. `devExport`'s pre-flight catches a source with an empty `sqs_url` and explains why that record would silently ingest nothing.
- XSS discipline is consistent (`jsArg()` on every data-derived value inside `on*` attributes); `api()` never rejects and every failure carries an actionable `detail`; the `CLIENT_FAIL_STATUS=599` sentinel correctly fails `r.status < 300` gates that `0` would have passed. Reload is handled honestly — *"your answers were kept; the API key was not."*
- `secParams()` does surface the undocumented mandatory family params (`sqs_role` batch_size/visibility_timeout/wait_time, `cloudwatch_metrics` namespace, `s3_export` both bucket fields) labeled "Required by <family>", and `template_name` is correctly never sent.
- The `#/runbooks` route is cleanly fenced by `RUNBOOKS_ENABLED=false` — no dead link.

**AWS facts (principal-architect audited)**
- SNS **does** support a `wildcard` operator; `FilterPolicyScope: MessageBody` is set explicitly by both generators (`launchpad.py:714`, `templates_tf/main.tf:315`) where the default really is `MessageAttributes` — the single most common silent failure, correctly handled. "A list of matchers is OR" is right for both SNS and EventBridge, and the single-wildcard conjunction workaround is implemented (`:687, :721`).
- The KMS model is right: producer service principal needs `kms:GenerateDataKey*` + `kms:Decrypt` in the **key policy** (IAM insufficient), correct producer per routing mode, `aws:SourceAccount` confused-deputy condition, the silent pre-queue `KMS.AccessDeniedException` that never reaches a DLQ, and the `alias/aws/sqs` trap. Generated queues default to `SqsManagedSseEnabled: true` — the correct baseline.
- Every SQS quota checks out (1209600s retention, 43200s visibility, 20s long-poll, maxReceiveCount 1–1000, 256 KB), and the generated queues use them. EventBridge 300 rules/bus and 5 targets/rule correct and honestly labeled "verify".
- SQS competing-consumer reasoning is correct and correctly framed as unfixable by filtering — the pack's strongest gotcha.
- S3 semantics beyond C1: one destination per notification, FIFO unsupported as a destination, EventBridge all-or-nothing per bucket, wholesale replace by `PutBucketNotificationConfiguration` with no conditional write, non-retroactive delivery. The same-Region rule is documented 39× in `data/scenarios.json`.
- The GHA workflow uses OIDC with no stored keys, gates deploy behind a `production` environment, and cfn-lints first. The Terraform module `gen_tf` references does ship, so `terraform init` resolves.

**Tests that are genuinely strong**
- Routing gate tested by execution, not greps: `devCaps`/`devScenariosFor` extracted and run in node against the real `data/integration-matrix.json` for all 27 integrations.
- 7 scenarios × CFN/CLI/Ansible/GHA are actually parsed (yaml.load with CFN tag constructors, `bash -n`, embedded heredocs compiled), plus `terraform fmt -check` and `validate` on 8 scenarios.
- Input guards behaviour-tested over HTTP (blank source, missing name, illegal queue name, real prefix overlap → 422 with a human sentence; legal overlap allowed). App self-defence tested with real requests (403s, three traversal encodings, non-HTTPS base refused, action whitelist, per-run token), and `copRedact` executed in node to prove account ID / role ARN / external ID are removed.

---

## 7. Do this first

Ordered. Items 1–3 are the ship gate; 1 and 2 are hours, not days.

1. **Fix the handoff loop — and wire the Configure fields in the same change, fields first.** Add `onchange="devSet('<field>',this.value)"` to all eight inputs in `devExtraFields` (`static/index.html:1278-1301`), then change `devExport` (`:1596`) to build `aws` from `S.devops.outputs` instead of scraping `#d-kv`. **Order matters:** shipping the `devExport` fix alone converts a caught "missing region" error into a silently wrong `us-east-1` deployment (B3). Delete `devNext1`/`devNext2` once their reads are moved.
2. **Make CMK real or make it impossible.** Add the `kms:Decrypt`/`kms:DescribeKey` statement to `gen_tf`, `gen_cli`, `gen_ansible`; until then hard-block those tabs when `kms` is on. Then split the single "KMS key ARN" field into bucket-key vs queue-key, which is the only way to express the trap the kit documents.
3. **Close T1 and T2 before either fix lands, so they cannot silently regress again.** In journey 12, POST the CLI-produced record to `/api/handoff/validate` and assert `ok`; add a journey that extracts each CFN template's `HandoffRecord` Outputs string, resolves the placeholders, and validates it. Delete the hand-typed record at `:159`. Extract `secParams()` with the node harness that already exists (`fixQuickCreate:823`, `inferFormat:876`, `devCaps:1072`, `copRedact:1635`) and assert its output key-for-key per family, then assert Python `family_params()` matches so the mirror cannot drift.
4. **Correct C1 today** — it is one sentence in `aws-field-guide.html:541` plus one new gotcha, and it is the claim most likely to burn a support cycle and a billing conversation.
5. **Settle the quota contradiction (C2) against the S3 quotas page / Service Quotas console**, make both artifacts agree with the same confidence label, and audit every other `confidence:"verified"` entry in `data/architecture-advisor.json` — one wrong "verified" devalues them all.
6. **Fix the three artifact-integrity bugs:** `RUN_CMD` keyed off generator with real parameter lists (B6), Ansible `queue_arn`/`aws_partition`/`SET_ME` (B5), DLQ emitted or greyed out per scenario (B4).
7. **Harden the gate:** assert a floor in `main()` (`assert PASS >= 660`), make pyyaml/node/terraform absence **fatal** rather than `skip()` in `bin/verify.sh:11`, wrap each journey in try/except so a traceback is one failure instead of a truncated run, split the `onecol` disjunct (`:1294`) into two assertions, and replace `:198` with a real byte assertion.
8. **IAM tightening (C4) and the External-ID secrecy decision (C3):** `s3:prefix` condition on all six ListBucket statements, required trailing-slash prefix, reject `S3BucketName='*'`, pin the Kinesis region, `NoEcho: true` + drop `ExternalIdOut`.
9. **`BucketOwnerAccountId` in the multisource template (C5)** — copy the shape from `gen_crossaccount_policies` (`launchpad.py:1000, 1023`), which already gets it right.
10. **Two copy/linking fixes that prevent tickets:** put *"Notifications only fire for objects created after they are attached — history already in the bucket will not be ingested; expect first events within one delivery interval"* next to the step-5 checkbox, and link the field guide and 12-step runbook from the app. Narrow the section-4 paste label (`:1755-1757`) to what is implemented, or reuse `devParseOutputs`' `OutputKey`→field map to accept the array it already advertises, and replace `<not an object>` with a sentence naming the shape received.

**Also worth a ticket, low:** the wizard-conversion leftovers still shipping in `static/index.html` — `DEV_STEPS:1107`, `stepper:1108`, `devGoto:1117`, `devNext1:1313`, `devNext2:1531`, `SEC_STEPS:1670`, `secGoto:1671`, the four no-op shims at `:2054/2064/2067/2070`, `secShowBundled:2057`, the `$(".wizfoot .btn.teal")` selector at `:2157` aiming at markup that does not exist, and `.pass` applied to `#s-valstage` which is rendered `display:none`. Each grep hit is its own definition. These are what hid B1 and B3; deleting them is cheap insurance. The `#s-ext` External ID field (`:1718`) is editable with no reader — a Security user resuming an onboarding from a ticket can paste the correct UUID, watch it be ignored, find Export permanently greyed with no explanation, and reach for **Mint**, which generates a new External ID and invalidates the already-deployed role: precisely the failure this tool exists to prevent. Add `onchange`, and put the reason next to the disabled button. Also `#d-notif` (`:1223`) is only read at export (`:1597`), so it survives the parse→tick→export order but is silently un-ticked by the tick→parse→export order, since `devParseOutputs` ends in a full `renderDevops` — order-dependent, medium.
