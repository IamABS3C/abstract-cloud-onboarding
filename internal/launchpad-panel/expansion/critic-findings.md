# Critic findings — scenario catalog + redesign spec

Reviewed: [`scenario-catalog.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/expansion/scenario-catalog.json) (43 scenarios, 295 params) ·
[`scenario-catalog-notes.md`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/expansion/scenario-catalog-notes.md) ·
[`redesign-spec.md`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/expansion/redesign-spec.md) ·
the six `research-*.md` ·
[`launchpad.py`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py) ·
[`data/architecture-advisor.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/data/architecture-advisor.json) ·
[`static/index.html`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html).

Both documents are strong in isolation. The catalog is the best-grounded artifact in the repo — controlled
vocabularies, `verify:` discipline, anti-patterns argued out rather than padded in. The redesign spec has a real
thesis (one wire object at four densities) and correctly diagnoses the diagram bug. **Neither one knows the other
exists**, and that is finding #1. Everything below is ranked by what it costs to discover late.

Evidence run today: `tofu fmt` against generated output; greps over the 306 KB catalog; AWS primary docs and
re:Post fetched live. Claims I could not settle carry `verify:`.

---

## F1 · The two specs share no contract — the redesign literally cannot render the catalog

**What.** `grep -i 'diagramspec\|scenario-catalog\|catalog' redesign-spec.md` → **0 hits**. §4.2 states the rule
outright: "**`derive()` reads `S.devops.opts` and nothing else.**" The catalog meanwhile ships a per-scenario
`diagramSpec{nodes,flows,boundaries}` for all 43 — 13 node types, 13 flow labels, 5 boundary types, graph-validated
so it "can be walked without defensive code."

Two independent diagram sources, no owner, no reconciliation. Worse, they are not merely different — they are
*differently expressive*:

| Redesign §4.1/§4.2 has, catalog can't express | Catalog has, redesign can't draw |
|---|---|
| break / ghost / blind-spot marks (severed ≠ silent ≠ absent) | node types `bus`, `stream`, `loggroup`, `function`, `external` |
| KMS gate glyphs straddling an edge | flow labels `replicates`, `exports`, `subscribes`, `delivers`, `transformed event` |
| `--hop` ordering (drives every trace, ENERGIZE, packet stagger) | `boundaries[].type: org` (no §4.1 rendering rule) |
| `Flow`/`Security`/`Failure` layer assignment | — |

So a catalog scenario rendered through `renderSVG()` arrives with **none of the semantics that make the diagram
argue instead of decorate** — which is the entire justification for building it.

**Why it matters.** §7 item 5 ("Build THE WIRE, ~1–2d, the product's face") is the largest line item in the
redesign and it is specified against `S.devops.opts`, an object with 7 scenarios' worth of fields. Build it that
way and the 43-scenario catalog has no consumer at all; the ~306 KB file becomes documentation.

**Fix.** Write the contract *first*, as one schema, before either build starts:
`derive(scenario, opts) → spec` where `scenario.diagramSpec` is the base and `opts` only overrides. Push down into
the catalog: `nodes[].layer`, `flows[].layer`, `flows[].mark: break|ghost|blindspot|gate|null`, `flows[].hop`,
and `nodes[].bindsTo` (the parameter key whose literal value becomes `text.sub`). Extend §4.1's vocabulary table
to the catalog's 13 node types or cut the ones you won't draw — do not leave five types with no rendering rule.

---

## F2 · 43 scenarios have no door in the new IA

**What.** The redesign's route map is 5 routes + Settings. Build step 1 is "Source", which today is the 7-item
`SCENARIOS` array at [`static/index.html:641`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html). The redesign **deletes Template Library** — the only browse
surface in the app — and adds no scenario browser, no `#/scenarios` route, no search, no category or difficulty
filter. `grep -i scenario redesign-spec.md` returns 4 hits, all incidental (one `s3-existing` example, two about
format toggles, one about `tplDownloadAll`).

Meanwhile the catalog carries `category` (8), `difficulty` (4), `personas`, `whenToUse` and `relatedScenarios` —
fields that exist *only* for browsing — with nothing to consume them.

**Why it matters.** 43 items across 8 categories is not a radio group. This is the difference between "the
Launchpad covers CloudTrail plus six things" and "the Launchpad covers your estate." It is also the cheapest
credibility the product can buy, and it currently has no line item, no effort estimate, and no owner.

**Fix.** Build step 1 becomes a scenario picker over `data/scenarios.json`: category rail, difficulty chips,
free-text search over `title + whenToUse`, `relatedScenarios` as "people who needed this also needed". Reuse the
Advisor tree's terminal state as the "I don't know which one I am" path — it already ends in a pattern, which
should now end in a *scenario*. ⌘K indexes all 43 (the redesign already promises "every route **and** every
action"; 43 scenarios is the highest-value thing that index could contain).

---

## F3 · Verified-wrong AWS fact, sitting in a `fix` field

**What.** `s3-crossaccount-triangle` → `failureModes[3].fix`: *"Note an S3 RCP on org-id does NOT block the read —
it is the AssumeRole RCP that bites."*

That is wrong. Resource control policies apply to **Amazon S3, AWS STS, AWS KMS, Amazon SQS and Secrets Manager**
([AWS: Introducing resource control policies](https://aws.amazon.com/blogs/aws/introducing-resource-control-policies-rcps-a-new-authorization-policy),
[aws-samples/data-perimeter-policy-examples](https://github.com/aws-samples/data-perimeter-policy-examples/blob/main/resource_control_policies/README.md)).
An `aws:PrincipalOrgID` RCP breaks the Abstract path at **three independent points, with three different
symptoms** — and the catalog names only one:

| RCP on | Symptom | Where it surfaces |
|---|---|---|
| STS | `AccessDenied` on `sts:AssumeRole` | loud, at `validate` — the only one the catalog has |
| S3 | messages consumed, `GetObject` 403, DLQ fills after maxReceiveCount | looks identical to a missing bucket policy |
| SQS | queue depth climbs, consumption flat at 0 | looks identical to a missing consumer leg |

**Why it matters.** A wrong statement in a `symptom→cause→fix` record is worse than a missing one: it actively
routes the troubleshooter to the one leg that is not broken, in exactly the estate type (regulated, multi-account,
data-perimeter) where RCPs are deployed and where this scenario is `difficulty: expert`.

**Fix.** Replace with: *"RCPs cover S3, STS, SQS and KMS. An `aws:PrincipalOrgID` RCP denies the Abstract
principal at whichever of those it is attached to — check all four before concluding it is a resource-policy gap.
An RCP denial and a missing bucket policy produce the same DLQ signature; separate them in CloudTrail on the
`policyType` / explicit-deny evidence, not on the symptom."* Then add the same three-way split to
`zero-events-triage` and to the Diagnose "Validate fails" and "Validated, zero events" doors.

---

## F4 · `s3:TestEvent` — documented, universal, fires on every single onboarding, and appears zero times

**What.** `grep -ci 'testevent' scenario-catalog.json` → **0**. From
[S3 event notification types](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-how-to-event-types-and-destinations.html),
verbatim: *"`s3:TestEvent` — When a notification is enabled, Amazon S3 publishes a test notification. This is to
ensure that the topic exists and that the bucket owner has permission to publish the specified topic. If enabling
the notification fails, you don't receive a test notification."*

**Why it matters — twice, in both directions.**

1. **It is the cheapest possible proof of `notification_attached`.** The product's stated thesis is that `validate`
   proves `sts:AssumeRole` and nothing else, and that "validated but zero events" is the signature failure. A
   TestEvent sitting on the queue is positive, timestamped, AWS-generated evidence that the notification was
   attached and that S3 can write to the queue — i.e. it collapses the two most expensive legs of the diagnosis
   into one `receive-message` call. The catalog spends dozens of `failureModes` on this problem and never mentions
   the message AWS sends you for free.
2. **It is a false positive on the diagnostic fork the whole Diagnose screen is built on.** The verified fork is
   `0 messages` = AWS-side vs `N messages, 0 events` = parse-side. A first-run queue containing exactly one
   TestEvent — which is not an `{"Records":[…]}` envelope — reads as `1 message, 0 events` and sends the operator
   straight at the parser. On a low-volume source that misdiagnosis can survive a whole afternoon.

**Fix.** `preflight-gate` gains a "receive-and-peek: did a TestEvent arrive?" step (and it should be the *first*
post-attach check, before waiting for real objects). `zero-events-triage` must subtract TestEvents before calling
parse-side. The Diagnose "Validated, zero events" door gets a TestEvent branch. `verify:` whether Abstract's
`aws_s3_sqs_source` deletes or DLQs a TestEvent — that determines whether it is a one-off or a recurring DLQ
alarm on every re-attach.

---

## F5 · AWS partitions: GovCloud and China are structurally impossible and nothing says so

**What.** 0 hits for `govcloud`, `aws-us-gov`, `china`, `cn-north` across the entire catalog. The 17 "partition"
hits are all Hive/Firehose *dynamic* partitioning.

Cross-partition IAM does not exist: each partition runs an independent IAM instance, trust policies cannot cross
partitions (a cross-partition trust policy fails at create), and credentials from one partition cannot address
another ([AWS fault isolation boundaries · Partitions](https://docs.aws.amazon.com/whitepapers/latest/aws-fault-isolation-boundaries/partitions.html),
[AWS Security Blog · Transfer data across AWS partitions with IAM Roles Anywhere](https://aws.amazon.com/blogs/security/transfer-data-across-aws-partitions-with-iam-roles-anywhere)).
So if the tenant's Abstract-managed account is in `aws` and the customer's logs are in `aws-us-gov`, the
`s3_sqs_role` model **cannot work at all** — not "needs extra config."

The code makes it worse by looking like it works: `arn:aws:` is hardcoded in the trust policy
([`launchpad.py:186`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py)),
in `_perms_json` (`:898`), in the CloudWatch Logs (`:721-725`) and Kinesis (`:779`) ARNs, and in `gen_tf`'s trust
document. Not one uses the `AWS::Partition` pseudo-parameter or `data.aws_partition`.

**Why it matters.** Federal, defence and state-government prospects are exactly the population that asks for a
two-lane onboarding contract with an External ID and a permissions boundary. Today they get a CloudFormation stack
that `CREATE_FAILED`s on the trust policy with no explanation, and a Launchpad that never told them.

**Fix.** Two parts. (a) One-line correctness: `${AWS::Partition}` in every CFN ARN, `data "aws_partition" "cur"`
in every TF ARN, and a `partition` field on the prep pack that the Security lane fills from the launch-url
response. (b) A new gate scenario `partition-boundary-govcloud-china` whose honest answer is **"no assume-role
path exists"**, with the forward path stated rather than a dead end: a customer-run relay inside the partition
(forwarder/OTEL push, or a Lambda that re-writes objects into a commercial-partition bucket the role *can* reach)
— `verify:` whether Abstract operates a GovCloud tenant at all before promising anything.

---

## F6 · Lifecycle / Glacier — the default state of every log-archive bucket — and `event_types` on 1 of 43

**What.** 0 hits for `glacier`, `storage class`, `InvalidObjectState`; `lifecycle` appears 4 times, none about
object retrieval. `GetObject` on an object in S3 Glacier Flexible Retrieval, Deep Archive, or an Intelligent-Tiering
archive tier **returns `InvalidObjectState`** and requires an asynchronous `RestoreObject` first
([S3 `InvalidObjectState`](https://docs.aws.amazon.com/botocore/latest/reference/services/s3/client/exceptions/InvalidObjectState.html)).
Every mature log archive transitions on a schedule; Control Tower's Log Archive bucket ships with a lifecycle
configuration. `control-tower-log-archive` is scenario #28 and says nothing about it.

Second half of the same gap: **`event_types` is a parameter in exactly one scenario of 43** (`alb-access-logs`).
The other 42 silently assume `s3:ObjectCreated:*`. But an *existing* notification — which is the premise of
`s3-existing-direct`, `notification-merge-retrofit` and every retrofit path — is very often configured `s3:*`, and
S3 will then deliver `s3:LifecycleTransition`, `s3:ObjectRemoved:*`, `s3:ObjectRestore:*`, `s3:ObjectTagging:*` and
`s3:ObjectAcl:Put` envelopes onto the same queue. Those parse as nothing.

**Why it matters.** Both failures land squarely on the "N messages, 0 events" fork and both look like a parser bug.
The lifecycle one is worse because it is *time-delayed*: the integration works perfectly for 90 days and then the
DLQ starts filling as the consumer falls behind the transition boundary, or the first replay of anything older
than the transition age fails wholesale.

**Fix.** Add `event_types` (enum, options from the AWS table, default `s3:ObjectCreated:*`) and
`lifecycle_transition_days` to every S3-family scenario. New failure mode on every S3 scenario: *"`InvalidObjectState`
on GetObject — the object transitioned to an archive class before it was read; consumption must outrun the
lifecycle rule, and backfills older than the transition age need `RestoreObject` first."* New triage branch under
"Events look wrong/partial": non-create event types on a shared notification. And `preflight-gate` should read
the bucket's lifecycle configuration — it is one `get-bucket-lifecycle-configuration` call and it predicts a
failure 90 days out.

---

## F7 · Terraform's whole-bucket authority — the `put-bucket-notification-configuration` trap's identical twin

**What.** 0 hits for `aws_s3_bucket_notification`; the word "terraform" appears **once** in 306 KB. The catalog
correctly excludes `tf` from `notification-merge-retrofit`'s `generates` — but never says why, so nobody
downstream can act on it.

`aws_s3_bucket_notification` is authoritative for the entire bucket's notification subresource. If another team
manages that bucket in Terraform, their next `apply` deletes the rule your read-merge-write helper just added.
This is the *same* atomic-replace failure the product already treats as a headline gotcha — except this version
has a scheduled trigger and a CI pipeline behind it.

**Why it matters.** The Launchpad's CLI generator is specifically praised in the README for read-merge-write. That
protection is void the moment the bucket is IaC-managed by someone else, which in a log-archive account is the
common case, not the edge case. `bestPractices.iac-owns-it` in the advisor states the principle; no scenario
operationalises it.

**Fix.** New scenario `iac-owned-notification-conflict` (category `operations`): detect ownership (tags,
`aws cloudformation describe-stack-resources`, drift check), then two branches — (1) hand the owning team an HCL
block / CFN snippet to paste into *their* stack so the merge is theirs, with the exact `queue` object and a
comment naming Abstract; or (2) move to EventBridge, which needs no per-bucket notification rule at all and is
therefore immune (this is a genuinely under-sold argument for the EventBridge pattern and belongs in the Advisor
tree's `q-ownership` node).

---

## F8 · "Splunk already polls this queue" — the most common real ask, absent

**What.** 0 hits for `splunk`, `datadog`; 2 for `third-party`. `migrate-shared-queue-split` covers two *Abstract*
configurations on one queue. Nothing covers the far more common inbound question: **"this bucket already feeds our
SIEM/observability tool through this SQS queue — can Abstract just read the same queue?"**

The answer is no, for the identical competing-consumers reason — but the blast radius is inverted and much worse:
Abstract will silently steal a fraction of the *other tool's* messages, so the customer's first experience of the
product is an outage in a system they already trust.

**Why it matters.** This is a top-5 question in any displacement or side-by-side evaluation, it has a clean answer
(second queue via SNS fan-out, or S3 → two QueueConfigurations under the 100/bucket ceiling), and getting it wrong
in the first week is the single fastest way to lose a POV.

**Fix.** New scenario `add-alongside-existing-consumer` (category `routing`, `difficulty: standard`,
`personas: [devops, security]`): detect the existing consumer (`get-queue-attributes` +
`ApproximateNumberOfMessagesNotVisible`, existing notification config), then fan out rather than share. Make it a
`relatedScenarios` entry on `sns-fanout`, `existing-sqs-source` and `migrate-shared-queue-split`, and add it as
an explicit branch in the Advisor `q-consumers` node.

---

## F9 · Parameters *and* manual steps are under-specified — a generator cannot be written from either

**What.** 295 parameters across 43 scenarios, and **exactly one field set**:
`{key, label, type, required, help, example}`. Programmatically:

- **15 `enum` params, 0 declare their options.** `dataformat`, `routing_mode`, `event_types`, `logging_version`,
  `separation_strategy`, `service`, `invoke_mode`, `path`, `cutover_mode` — each carries a single `example` string
  and nothing else. A form generator has to invent the option list, which is precisely how an invented value ships.
- **10 `list` params, 0 item schemas.** `sources` (the one that drives the whole multi-source generator) is
  described only by an example JSON blob.
- **4 `json` params, 0 schemas** — including `input_transformer` and `event_pattern`, the two places where a wrong
  shape produces the silent EventBridge failure the product exists to prevent.
- **5 `number` params, 0 min/max/units** (`buffer_seconds`, `buffer_size_mb`, `retention_hours`,
  `max_receive_count`). `retention_hours: 168` is at the Kinesis extended-retention boundary and nothing says so.
- **0 `default` values anywhere**, on any of 295.
- **0 conditional visibility.** `kms_key_arn` is meaningless unless CMK is chosen; `bucket_owner_account_id`
  unless cross-account. No `showIf`.
- **No parameter → generator binding.** `CFN_OUTPUT_MAP` exists for *outputs*; there is no input map. The catalog
  says `bucket`; `gen_cfn` wants `NewBucketName` or `S3BucketName` or `BucketName` depending on scenario
  ([`launchpad.py:894-896`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py)); `gen_tf` wants `bucket_name`. Three names, one concept, no mapping.

**The 43 `manualSteps` arrays have the same defect, and it bites hardest exactly where it matters.** They are
bare strings — no `owner`, no `artifact`, no `verify`, no `blocking`:

- **No owner.** `s3-crossaccount-triangle` shouts "ORDER MATTERS" in caps across six steps executed by **four
  different account owners** (A, B, C, key owner), and nothing machine-readable says who runs which. That scenario
  is the one whose entire failure surface is doing the steps in the wrong account or the wrong order — the field
  that would prevent it is the field that is missing.
- **No binding to the artifact.** A scenario that emits three separately-owned CloudFormation stacks cannot say
  which step applies which stack. `manualSteps[1]` "Apply the stack in the log account" — *which* stack?
- **No verify command.** "Attach the S3 notification with the read-merge-write helper, never a raw
  `put-bucket-notification-configuration`" names no invocation — while `MERGE_NOTIF_PY` already exists in
  [`launchpad.py`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py) and is exactly what the step means. Same for "prove it before handing
  off — assume the role and run `aws s3api get-object` on a real key": the right shape is a copyable command with
  the scenario's parameters substituted, which is also what the Diagnose screen's click-to-copy checks need.
- **No `blocking` flag**, so a checklist UI cannot gate step 4 on step 3 — in a scenario whose first word is
  "ORDER MATTERS."

**Fix.** Parameter schema gains `options[]` (required when `type:"enum"`), `default`, `itemSchema`/`jsonSchema`,
`min`/`max`/`unit`, `showIf: {key, equals}`, `pattern`, and
`emit: {cfn:"S3BucketName", tf:"bucket_name", cli:"BUCKET", ansible:"bucket"}`.
Step schema becomes `{text, owner:"devops"|"security"|"bucket-owner"|"queue-owner"|"role-owner"|"key-owner",
artifact:"<generated file id>", verify:"<copyable command template>", blocking:true|false}`. Until both exist, the
promotion to `data/scenarios.json` cannot happen: every generator stays hand-wired and the steps stay prose a
human has to interpret, which is the failure mode the two-lane baton pass was built to remove.

---

## F10 · `generates` claims code that does not exist, and its real status lives in prose

**What.** 43 scenarios × up to 5 formats = up to 215 generator paths declared. Reality:
7 scenarios generate today; `gen_tf` covers two shapes (multisource module + role-only HCL); `s3_export_role` is
in `TEMPLATE_FAMILIES` ([`launchpad.py:57`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py)) with
**no `gen_cfn` branch at all** — one grep hit in the whole file, the list itself.

The notes handle this honestly, but the mechanism is a **human-readable prefix inside the free-text `notes`
string** (`generator: EXISTS (…)` / `PARTIAL` / `NEW — …` / `GATED`). That is not a field. Promote this file to
`data/` as-is — which the notes explicitly anticipate — and the UI renders five enabled format buttons on all 43.

**Fix.** `generators: {cfn:"exists"|"partial"|"new"|"gated", tf:…, cli:…, ansible:…, gha:…}` as a first-class
object; derive `generates` from it or drop `generates` entirely. Add `blockedBy: "<the verify: that gates this>"`.
The UI then renders unavailable formats greyed with the reason on hover, which is both honest and a roadmap.

---

## F11 · Two scenarios ship generator targets they themselves say must not be generated

**What.**

- **`crr-centralization`** — `generates: [cfn, tf]`, while `notes` say *"do not generate until the probe is run"*
  and the notes file lists it as "Gated, present but not buildable." On the underlying fact: AWS primary docs are
  quiet, but AWS re:Post answers state that replicated objects **do** raise `s3:ObjectCreated:Put` in the
  destination bucket ([re:Post](https://repost.aws/questions/QUWy4DeorXSkOOm5otiBZPyg/does-s3-object-replication-trigger-objectcreated-event));
  note that the documented `s3:Replication:*` types are *replication-metrics* events (RTC progress / failure),
  **not** "a replica arrived", so do not wire those by mistake. Treat as likely-yes, settle with the 3-minute
  probe the catalog already prescribes. The defect here is spec consistency, not the research.
- **`s3-poll-no-notifications`** — `generates: [cfn, cli]`, `abstractIntegration: "none"`, and a manual step that
  says the connector's *deployment status is unverified*. It also introduces **`dataformat` example `csv`** on the
  same parameter key that is elsewhere the verified `json|nd|parquet|conj`. The help text justifies it ("a
  different set on this connector specifically"), but a generator keyed on `dataformat` cannot see that caveat.
  This is one refactor away from emitting `csv` into a managed source — the exact verified trap.

**Fix.** Both get `generators` all-`"gated"` + `blockedBy`. Rename the poll connector's parameter to
`poll_dataformat` so no shared code path can leak `csv`. If the `aws-s3-poll` connector is not deployable in a
customer tenant today, mark the scenario `status: "concept"` and keep it out of any picker.

---

## F12 · `gen_tf` emits Terraform that does not parse — verified, both code paths

**What.** Run today against [`launchpad.py`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py), OpenTofu v1.12.5:

```
$ tofu fmt -check -diff .
Error: Invalid single-argument block definition
  on role.tf line 3, in variable "external_id":
   3: variable "external_id" { type = string, sensitive = true }
Single-line block syntax can include only one argument definition.
```

Two offenders, both in [`gen_tf`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py):

```
variable "external_id" { type = string, sensitive = true }
output   "external_id" { value = var.external_id, sensitive = true }
```

Reproduced on **both** returned artifacts — `role.tf` (single-source) and `main.tf` (multisource). Every Terraform
file this app has ever produced fails at parse, before `init`.

**Why it shipped, which is the more serious half.** [`run_validators`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py) records
a **skipped tool as a pass**:

```python
add("terraform", True, "terraform/tofu not installed — skipped")
```

Same pattern for `yaml-parse` on `ImportError` (`ok=True`) and `aws validate-template` without credentials
(`ok=True`). So the README's "the full HTTP suite … all 5 generator formats … passes" and "9/9 generated CFN
templates parse clean" are greens produced partly by absent tooling. That is the mechanism that let broken HCL
ship, and it will do it again.

**Fix.** (a) newline-separate the two blocks. (b) Make skipped a third state — `{"ok": null, "skipped": true}` —
rendered grey, never green, and never counted in a pass tally. (c) `tofu` is installed on this machine and
`run_validators` already prefers `terraform` then `tofu`; add a CI step that generates one artifact per format and
fails the build on a non-green, so this class cannot recur.

---

## F13 · Design: the live hairline is decoration and it breaks the spec's own motion law

**What.** §2.3 device C: `animation:spin 6s linear infinite` — a conic-gradient border rotating forever on the
active pane / running job / primary CTA. §6 states the single loop rule: *"Nothing loops, with three exceptions"* —
packets on hover/focus, packets while real events arrive, the streaming-log caret. The hairline is not one of them.

**Why it matters.** It is the only element in the spec that is paint rather than state: a rotating border reports
nothing about the system. It also collides with the spec's own "one glow per view — if two things glow, neither is
important" guardrail, because §2.3 places it on the primary CTA, which is exactly where the reader's attention is
already directed by colour and position. §7 costs it 1h and justifies it as "the difference between austere and
dead" — that is a taste argument in a document that elsewhere insists motion must report state.

**Fix.** Cut it, or make it state-bearing: run it *only* while a job is genuinely in flight (the deploy stream, the
verify poll), which the running-job card already covers, and add it to §6's exception list with that condition
written down. Do not leave a spec whose §2 and §6 contradict each other.

---

## F14 · ENERGIZE's strip→hero morph is not what `startViewTransition()` does

**What.** §3 frame 0: *"strip → hero | `startViewTransition()`; `viewBox` and every `d` identical, only the
container box interpolates."* A same-document view transition captures the old and new states as **snapshot
images** and cross-fades/scales them between old and new geometry. It does not re-lay-out an SVG's paths mid-flight.
A 56 px strip snapshot scaled up to hero height is a blurred, stretched cross-fade — the visual opposite of "one
object at four densities," and it will be most obviously wrong on the one moment the spec calls the app's signature.

Related unbuildables in the same section:
- `.pkt { animation: pkt-run … }` driving `offset-distance` on SVG `<circle>` elements created in JS with
  `el.style.offsetPath = 'path("…")'`. `offset-path` on SVG geometry elements has been the historically uneven
  part of that feature; the spec asserts nothing about it and does not list it under `verify:`.
- `pathLength="100"` normalisation inside `<marker>`-terminated paths in Safari — the spec's own `verify:` list
  flags this, yet §4.1 calls the technique "the highest-leverage trick in the system" and §3 builds ENERGIZE on it.
  A `verify:` under a load-bearing foundation is a risk, not a footnote.
- `@property` "Baseline since 2024-07-09" and view transitions "since 2025-10-14" — two load-bearing dates with
  **no citation**, and all of §3 hangs on the second.

**Fix.** Build the morph as an animated `viewBox` + height transition on **one persistent `<svg>` that is never
re-parented** — same object, same paths, interpolated box, which is what the thesis actually claims. Reserve view
transitions for pane swaps (§6, where they are correct). Prototype packet motion in the two target browsers before
§7 item 8 starts; the fallback (a `<circle>` animated along the path with SMIL or rAF over `getPointAtLength`) is
cheap and has no support question. Cite the two Baseline dates or drop the claim.

---

## F15 · Assertions without grounding in the redesign spec

Ranked within the finding:

1. **Font byte counts stated to the byte with no artifact.** *"Barlow 400 (15,656 B) · Barlow 600 (15,832 B) ·
   Barlow Semi Condensed 600 (15,960 B) · JetBrains Mono 400 (21,212 B) = 68,660 B woff2 → 91,545 B base64."* No
   source URL, no subset definition, no file in the repo. §7 makes this the **#1 task, blocking every other visual
   item**, and the spec simultaneously admits it has not checked the JetBrains Mono OFL file in the version to be
   vendored. Fix: download, measure, commit the four files and `OFL.txt` under `panel/expansion/fonts/` with the
   real byte counts, before item 1 is scheduled.
2. **Light-theme tokens ship second while marked unverified.** §2.1 carries `verify: light values un-contrast-tested`
   and §7 schedules the token swap at #2 (~1h). That ships an untested contrast ramp into the app's second commit.
   Fix: run the contrast pass as part of item 2, not after it; `--ink-3` at `.45` and `--ink-3-sm` at `.55` on
   `--surface-2` are the two that will fail.
3. **`emit_drawio` re-creates the known blank-square failure.** §4.3 proposes copying style builders "verbatim"
   from `drawio_gen.py`, which the spec says lives outside the repo and must not be called at runtime, plus a
   hand-written ~15-entry `data/diagram-stencils.json`. The documented lesson is that an unresolvable stencil name
   renders a **blank square, not an error** — the only reason the original is safe is the 1,288-entry verified
   catalog and `verify_stencils.py`. A hand-copied 15-entry list has neither. Fix: generate the subset *from* the
   verified catalog with a build-time assertion, or do not ship `.drawio` (it is correctly last in §7 either way).
4. **"9/9 CFN templates parse clean" / "all 5 generator formats pass."** See F12 — partly green from skipped
   validators. Restate with the tool matrix that actually ran.

---

## F16 · Verified code defects (the catalog's three, plus a fourth) — collected so they get fixed together

| Defect | Location | Impact |
|---|---|---|
| `s3:GetObject` on `arn:aws:s3:::bucket/*` despite the README's per-prefix-scoped claim; only `_cfn_multisource` actually scopes | `_cfn_s3_new`, `_cfn_role_s3_existing`, `_perms_json("s3sqs")` (`:898`) | over-broad grant on a shared log archive — the thing a security reviewer will reject |
| `rds:DescribeDBInstances` on `Resource:"*"` | `_perms_json("cwmetrics")` | same |
| `ExternalId` parameter has no `AllowedPattern` while STS enforces 2–1224 of `[\w+=,.@:/-]` | `STD_PARAMS` | a bad External ID fails at AssumeRole, not at stack create — worst place to find out |
| **`arn:aws:` hardcoded instead of `${AWS::Partition}` / `data.aws_partition`** (new — see F5) | `:186`, `:721-725`, `:779`, `:898`, `gen_tf` trust doc | GovCloud/China stacks fail with no explanation |

---

## F17 · Weakly motivated / over-engineered (small, but state it)

- **`cloudwatch-metrics` exists to fill a slot.** The notes say so: *"exists in the catalog specifically so the
  sixth [role family] is not orphaned."* Metrics are not a log source, it is the one scenario carrying the
  `Resource:"*"` defect, and family-completeness is a catalog property, not a customer need. Keep it if a customer
  has asked; delete the justification either way.
- **No cost or volume scenario anywhere.** `cost` appears 12 times, all incidental (SQS request costs, LIST costs);
  there is no "what will this source cost me in ingest, and should I filter it before it leaves AWS" path. VPC flow
  logs and S3 server-access logs are the two highest-volume sources in the catalog and both onboard with no volume
  estimate. Given the DevOps-ease directive, a `sizing-and-prefilter` scenario (sample the bucket, extrapolate
  GB/day, show what a prefix or a flow-log filter removes) is higher value than several of the expert scenarios.
- **`elb-type-separation` emits a *plan*, not artifacts, but declares `cfn, tf, cli`.** The notes are explicit that
  it "emits a plan to reconfigure load balancers." Plans are a legitimate output type — give them one
  (`generators: {plan:"new"}`) rather than pretending they are IaC.

---

## Build order I would actually follow

The notes propose one order (`_cfn_crossaccount` first); the redesign proposes another (fonts first). Neither is
right, because **neither list contains the item both depend on**: the contract between a scenario record, a
diagram spec, and a generator's availability. Nothing that consumes the catalog can be built until that exists,
and both existing #1s are downstream of it.

| # | Work | Why here |
|---|---|---|
| **0** | **The contract.** `data/scenarios.json` schema: scenario record → `diagramSpec` (+`layer`/`mark`/`hop`/`bindsTo`) → `generators{}` status → parameter `emit` map. Write it as a JSON Schema with a validator script. | F1, F2, F9, F10 all resolve here. Every other item is cheaper after it and guesswork before it. ~1 day, unblocks everything. |
| **1** | **Catalog schema fixes**: `options[]` on all 15 enums, `default`, `itemSchema`/`jsonSchema`, min/max/unit, `showIf`, `emit`, `generators{}`, `blockedBy`. | Mechanical, no design dependency, and the file is unusable as input until done. |
| **2** | **Fact corrections + 6 new scenarios**: RCP text (F3), `s3:TestEvent` (F4), partitions (F5), lifecycle/Glacier + `event_types` (F6), IaC-owned notification (F7), existing third-party consumer (F8). | Pure authoring against research already done. F3/F4 change *existing* troubleshooting output, so they are net-negative-risk to ship immediately. |
| **3** | **Verified code defects** (F12, F16): HCL comma bug; skipped ≠ ok in `run_validators` + a CI generate-and-validate step; `${AWS::Partition}`; prefix-scoped `GetObject`; `rds:*` resource; `ExternalId` pattern. | ~2 hours total. One of them means the Terraform generator has never worked. Fix before anyone demos it. |
| **4** | **IA: the scenario browser** at Build step 1 + ⌘K over all 43 + the redesign's three deep-link prerequisites (§1.2, ~15 lines). | F2. Cheapest path from "7 scenarios" to "43", and the deep-link fixes gate Diagnose and every inline gotcha link. |
| **5** | **`derive()` + `renderSVG(spec,{density})` + the icon sprite**, consuming the catalog spec from item 0. Delete `DIAGRAMS`. | The redesign's biggest item, now with real input instead of `S.devops.opts`. |
| **6** | **`_cfn_crossaccount`**: role-C / bucket-policy-A / queue-policy-B + `BucketOwnerAccountId` threaded through `gen_cfn`/`gen_cli`/`gen_ansible`/`templates_tf`. | The catalog's own #1, and correctly so — no `AWS::S3::BucketPolicy` is emitted anywhere today, so every cross-account estate silently misconfigures. Unchanged in rank, just no longer first. |
| **7** | **Fonts (measured first) + token swap incl. a real light-theme contrast pass.** | Blocking for *visual* work only, not for correctness. Demoted from the redesign's #1 because shipping a beautiful app over a broken generator and a 7-scenario picker is the wrong trade. |
| **8** | Relay Rail · `#/security` → `#/prep` + `#/connect` split · `#/diagnose` shell (0 new content) · states pass. | The IA argument, now on a foundation that can carry it. Diagnose lands *after* F3/F4/F6 so it indexes corrected content. |
| **9** | **ENERGIZE**, after prototyping the strip→hero morph as a persistent-`<svg>` viewBox animation (F14) and confirming packet motion in the two target browsers. | Cheap once the wire exists; do not build it on `startViewTransition()` as written. |
| **10** | `emit_drawio` + `/api/export/drawio`, gated on a stencil subset **generated** from the verified catalog with a build-time assertion (F15.3). Browser-side PNG. | Strictly additive, correctly last, and the one item that can produce a silently wrong artifact if rushed. |

Cut from the plan entirely: the live hairline as specified (F13) — re-add only as a running-state indicator.
