# Abstract AWS Launchpad — Consolidated Review

**Target**: `/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad`
**Reviewed against**: frozen snapshot of `launchpad.py`, **2751 lines**,
`sha256 5a1c6f2117297b85a07ba3518ebbc8786f069bbbb6490cabd5281860a39153c7`, taken 2026-07-28 18:02
(kept at `/private/tmp/claude-501/-Users-mherbert--claude/962d034a-10c7-425c-8976-c1fd2f07781e/scratchpad/snap/launchpad.py`)

> **Read this first — the target moved throughout the review, and is probably still moving.**
> `launchpad.py` grew 2688 → 2751 lines while this was being written, and at 18:00:47 it was
> transiently **unparseable** (`SyntaxError` at line 236); `bin/verify.sh` failed at that moment for
> that reason, not because of any finding below. **Eleven** reviewer findings were fixed mid-flight —
> see [§2.5](#25-already-remediated--do-not-double-apply), which exists specifically so nobody applies
> a second fix on top of a good one. Every defect in §2 was **re-demonstrated by running code against
> the frozen snapshot**, and every line number was re-pinned to it. Line numbers will drift again.

**Provenance.** Five reviewers filed 70 raw findings (`review-api-client.md` 13,
`review-frontend.md` 18, `review-generated-iac.md` 20, `review-security.md` 10,
`review-portability.md` 9). An adversarial pass confirmed 32 and refuted 38. **I received full
verifier detail for only 10 confirmed and 4 refuted** — the input was truncated. Rather than guess
the remaining verdicts, I re-verified the generator lane myself. §2 contains only defects I executed;
the Appendix lists raw findings whose verdict I could not establish, explicitly marked unadjudicated. Nothing
was promoted on reviewer authority alone. One reviewer claim (D7) I initially recorded as a false
positive from my own test data and then re-tested properly — it is real; the correction is noted
in-line as a caution about echoed inputs.

---

## 1. Verdict

**Shippable to a customer only if scoped to CloudFormation + Terraform. Not shippable with the CLI,
Ansible or GitHub Actions generators included — all three emit artifacts that cannot execute.** That
is one verdict, not two: the CFN and Terraform paths are verified clean (cfn-lint zero findings across
11 templates, `tofu validate` passes, confused-deputy conditions correct, DLQ/alarm shape correct),
they are the recommended paths, and they are the **only** in-app deploy path — so scoping down is a
release decision, not a compromise.

The blocker is not subtle. Three independent blockers sit in one generated CLI file — a Python heredoc
that is a `SyntaxError`, a `$BUCKET` shell variable referenced but never assigned, and a JSON `true`
inside a Python dict literal. I ran the generated `abstract-onboard.sh` against a stub `aws`: it
emitted a `SyntaxError`, silently applied an **empty** SQS queue policy, then died at line 48 with
`BUCKET: unbound variable`, exit 1. This is a path README.md:68 advertises by name ("**CLI** — bash
whose S3-notification step **read-merge-writes**") and it has demonstrably never been run. The GitHub
Actions workflow fails on 6 of 7 scenarios before CloudFormation is even reached.

**The single biggest risk is the shape of the quality gate, not any one bug** — and I ran the gate
myself rather than inferring this. `bin/verify.sh` prints, on the same tree where the CLI is provably
non-executable:

```
3 · Generators + guards
  ✓ tf/cli/ansible/gha generate for every scenario
  ✓ partition-aware ARNs: no hardcoded arn:aws:
7 · End-to-end journeys
  ✓ 217 passed · 0 failed
```

*(Honest caveat on that run: `bin/verify.sh` as a whole currently exits non-zero — "FAILURES ABOVE —
do not ship" — but I could **not** pin which section fails. Section `3b · Generated Terraform actually
parses` is network-bound (`terraform init` fetching providers) and hung on my re-run, and the tree was
under concurrent edit throughout. The claim below is deliberately **per-check, not overall**: the
individual checks that would have caught D1–D8 all report ✓, which is what matters. Do not read this
as "the suite passes".)*

Both of those green checks are false comfort. The first is `bin/verify.sh:111-113`
(`assert fn(scen,o)[1].strip()`) — the *truthiness of generated text*, which a `SyntaxError` satisfies.
The second (`verify.sh:116-120`) greps for the literal `arn:aws:` across only `gen_cfn` and `gen_tf` —
the two generators that are already clean — while the actual leak is
`${data.aws_partition.cur.partition}`, which that grep cannot match, in the four generators it does not
cover. And `bin/test_journeys.py:409-413` runs `bash -n`, which structurally **cannot see inside a
heredoc** (confirmed: `bash -n` returns 0 on the script that dies at line 48). Every defect in
§2.1–2.3 lives in that blind spot. A gate that green-lights a non-executable artifact will
green-light the next one, and
the customer-facing failure mode of this product class is a role that **validates green while zero
events flow** — exactly what an unattached S3 notification produces. CloudFormation and Terraform (the
defaults, the only in-app deploy path, and the only paths that pass `cfn-lint`/`tofu validate`) are
clean. Ship those; withdraw or fix the rest.

---

## 2. Confirmed defects

Ranked by severity, grouped by theme. Every item was reproduced by running code against the frozen
snapshot.

### 2.1 Theme: the CLI generator produces non-executable scripts (HIGH)

End-to-end reproduction, verbatim, for all of §2.1:

```
$ python3 -c "import launchpad as L; open('onboard.sh','w').write(L.gen_cli('s3-existing', {...})[1])"
$ PATH=./stub:$PATH bash onboard.sh
  File "<stdin>", line 2
    policy={"Version":...,"aws:SourceArn":"arn:aws:s3:::{b}"}},"StringEquals":{{"aws:SourceAccount":"111122223333"}}}}}}]}}
SyntaxError: closing parenthesis '}' does not match opening parenthesis '['
STUB set-queue-attributes ARGS=[... --attributes ]      <-- empty policy applied
onboard.sh: line 48: BUCKET: unbound variable
=== SCRIPT EXIT=1 ===
```

Note two things in that trace: the bucket name is the literal `{b}`, and the queue policy was applied
**empty** rather than not at all.

#### D1 · HIGH — queue-policy heredoc is invalid Python; the bucket name never interpolates
**`launchpad.py:1348`**

The f-string is split around `'"$PARTITION"'`, so the **third** implicit-concatenation fragment
carries no `f` prefix. Two consequences: `{b}` is emitted literally (the policy scopes
`aws:SourceArn` to `arn:aws:s3:::{b}`, a bucket that cannot exist), and `{{`/`}}` are never
unescaped, leaving unbalanced braces.

*Failure*: step 3 emits a `SyntaxError` to stderr and no stdout, so
`aws sqs set-queue-attributes --attributes "$(...)"` receives an **empty** value — the queue policy
allowing `s3.amazonaws.com` is never applied, and **S3 can never deliver a notification to the
queue**. The real aws CLI returns `ParamValidationError` and `set -Eeuo pipefail` aborts. Affects
`s3-new`, `s3-existing`, `multisource`.

*Fix — a 6-character deletion, not a rewrite.* The heredoc delimiter at this step is **unquoted**
(`<<PYEOF`), so the shell already expands `$PARTITION`; the quote-breakout was never necessary.
Change `arn:'"$PARTITION"':s3:::{b}` → `arn:$PARTITION:s3:::{b}`, keeping it as one f-string.
Verified: it compiles and emits correctly nested JSON. The author's brace count was always right —
only the `f` prefix was lost.

#### D2 · HIGH — `$BUCKET` is referenced but never assigned
**`launchpad.py:1355`**

```python
"python3 - \"$BUCKET\" \"$QUEUE_ARN\" \"" + o.get("prefix","") + "\" \"" + o.get("suffix","") + "\" <<'PYEOF'"
    .replace("$BUCKET", b),
```

Attribute access binds tighter than `+`, so `.replace` applies **only** to the trailing literal
`"\" <<'PYEOF'"`, which contains no `$BUCKET`. The substitution is a no-op, and no `BUCKET=` is ever
emitted (`REGION`/`ABSTRACT_ACCT`/`EXTERNAL_ID` are).

*Failure*: under `set -u`, `line 48: BUCKET: unbound variable`, exit 1 — the **read-merge-write S3
notification step never runs**. That step is the CLI generator's advertised reason to exist. Same
three S3 scenarios. `bash -n` returns 0, so the gate misses it entirely.

*Fix*: emit `BUCKET="{b}"` in the preamble beside `REGION`, reference `"$BUCKET"`. A named variable
beats parenthesising the `.replace`, since the bucket is used in more than one step.

#### D3 · HIGH — JSON `true` inside a Python dict literal → `NameError`
**`launchpad.py:1381`**

`'"notification_attached":true},"created_at":"manual-cli"}, indent=2))'` is emitted into a
`python3 - <<PYEOF` heredoc. Python has no `true`.

*Failure*: `NameError: name 'true' is not defined` — **the handoff JSON is never printed**, so the
DevOps operator has nothing to paste into the Security lane, which is the entire two-persona contract
this app exists to deliver. This is the one defect that hits **all 7 scenarios**, including the four
(`kinesis`, `cloudwatch-logs`, `cloudwatch-metrics`, `sqs`) that skip the S3 block and would
otherwise reach step 6 cleanly.

*Fix*: `true` → `True`, or build the dict in Python and `json.dumps` it.

#### D3b · MEDIUM — the CLI hardcodes `notification_attached: true`, defeating the one guard that catches "validated green, zero events"
**`launchpad.py:1381`** (same line, separate defect — fixing D3 does **not** fix this)

`validate_handoff` (`launchpad.py:2411-2412`) raises the warning *"notification_attached is not
true — validate will pass (role check only) but NO events will flow until the S3→SQS notification is
wired."* Per the verified domain facts, `validate` performs a real cross-account `sts:AssumeRole` but
**does not prove the S3 notification exists** — so this warning is the product's only automated
defence against its own signature failure mode.

Because `gen_cli` emits the field as a **hardcoded literal**, it is `true` even when step 4 never ran —
which, per D1 and D2, is *always*, since the script aborts before reaching it. **The guard therefore
can never fire for a CLI-produced handoff, and it is guaranteed to be lying in exactly the case it
exists to catch.** The Security lane sees a green validate, creates the configuration, and no events
ever arrive. This is the most product-relevant defect in this document: D1/D2 fail loudly, but D3b
converts that loud failure into a silent one.

*Fix*: derive the value from whether the merge step actually succeeded — e.g. have the step-4 Python
write a sentinel (`NOTIF_OK=1`) and emit `"notification_attached": ${NOTIF_OK:-false}`. Never emit a
literal for a field a downstream guard trusts. The same audit applies to the CFN path, which also
emits `"notification_attached":true` as a literal in its `HandoffJson` output (`:408`) — there it is
sound, because the template genuinely creates the notification, but it deserves a comment saying so.

### 2.2 Theme: partition and account-id placeholders leak into IAM policy documents (MEDIUM)

#### D4 · MEDIUM — `${data.aws_partition.cur.partition}` leaks from Terraform into CLI + Ansible
**`launchpad.py:1240` (source: `_perms_json` sets `P`), `:1368-1369` (`gen_cli`), `:1395` (`gen_ansible`)**

`_perms_json` builds ARNs with the Terraform interpolation `${data.aws_partition.cur.partition}`.
`gen_cli` and `gen_ansible` each `.replace()` only the **account-id** and **region** tokens — neither
touches the partition.

*Failure*: `aws iam put-role-policy --policy-document file://perms.json` is handed
`"Resource": "arn:${data.aws_partition.cur.partition}:s3:::acme-logs"`. Either IAM rejects it
(`MalformedPolicyDocument` → `set -e` aborts, leaving a role with a trust policy and **no permission
policy**) or stores it literally, in which case no resource ARN ever matches and every
`GetObject`/`ReceiveMessage` is denied. Both are broken onboarding. Measured: leaks in **6 of 7** CLI
scenarios and **6 of 7** Ansible scenarios. `gen_cfn`, `gen_tf`, `gen_gha` are clean.

*Fix*: `perms.json` is written with a **quoted** heredoc (`<<'EOF'`), so a `$PARTITION` shell
variable would land literally — do **not** substitute one. Use the file's own existing convention:
replace with `PARTITION_PLACEHOLDER`, then add a **new**
`sed -i.bak "s/PARTITION_PLACEHOLDER/$PARTITION/" perms.json` **after** the perms heredoc (not an
extension of the trust.json `sed` — perms.json does not exist yet at that point). `PARTITION` is
already in scope.

#### D5 · MEDIUM — literal `<ACCOUNT_ID>` ships inside the CLI permission policy
**`launchpad.py:1368`**

For `cloudwatch-logs`, `cloudwatch-metrics` and `kinesis`, every resource ARN contains the literal
placeholder `<ACCOUNT_ID>`. `ACCT=$(aws sts get-caller-identity …)` is emitted only inside the S3
branch, so these three families never resolve it and `put-role-policy` receives an invalid document.

*Reachability makes this the one to fix first in this theme*: these three scenarios **skip** the
D1/D2 block, so they are the first to actually reach step 5 — this is the first partition/account
failure a real operator hits.

*Fix*: hoist `ACCT=` out of the S3 branch and `sed` it into `perms.json` for all families.

#### D6 · MEDIUM — Ansible playbooks silently default to the commercial partition
**`launchpad.py:1398`** — `arn:{{ aws_partition | default('aws') }}:iam::{{ abstract_aws_account_id }}:root`

`aws_partition` is not in the playbook `vars:` block, so it **always** takes the default. On GovCloud
or China this builds an `arn:aws:` trust principal that does not exist — the **silent** GovCloud/China
failure `bin/verify.sh`'s partition gate exists to prevent, reintroduced through a generator that gate
does not cover. `aws_account_id` (`:1395`, used by the cwlogs/cwmetrics/kinesis policies) is likewise
absent from `vars:`, which raises `AnsibleUndefinedVariable` before IAM is ever called.

*Fix*: register `amazon.aws.aws_caller_info` and derive both from the caller ARN; or make
`aws_partition` a required var with no default so it fails loudly rather than silently.

#### D7 · LOW — `gen_crossaccount_policies` hardcodes `arn:aws:`, and says it doesn't
**`launchpad.py:877`**

The emitted `bucket-policy.json` contains `"Resource": "arn:aws:s3:::acme-logs"` and
`".../*"`; `queue-policy.json` contains `"aws:SourceArn": "arn:aws:s3:::acme-logs"`. Meanwhile the
companion `crossaccount-READ-ME-FIRST.txt` states *"Partition: `arn:aws:` — resolved from the role
ARN/region, not assumed"*, which is false for the two files it ships beside. Breaks GovCloud/China
cross-account. `verify.sh:116-120` does grep for `arn:aws:` but only over `gen_cfn`/`gen_tf`.

> **Methodology caution for whoever re-tests this**: my first automated pass scored this generator as
> a false positive because it `json.dumps`-ed the whole return value, which **echoed the
> `arn:aws:sqs:…` I had passed in as test input**. Assert against each emitted file's content with
> arn-free inputs, or you will get the wrong answer in both directions.

### 2.3 Theme: the generated GitHub Actions workflow cannot deploy (MEDIUM)

#### D8 · MEDIUM — the CFN deploy step omits every scenario-specific required parameter
**`launchpad.py:1586-1588`**

Measured by extracting each template's `Parameters` with no `Default` and diffing against the
workflow's `--parameter-overrides` (which passes exactly two, always):

| scenario | CFN requires | workflow passes | **missing** |
|---|---|---|---|
| s3-existing | ExternalId, AbstractAWSAccountId, S3BucketName, SQSQueueArn | ExternalId, AbstractAWSAccountId | `S3BucketName`, `SQSQueueArn` |
| s3-new | + NewBucketName | ″ | `NewBucketName` |
| multisource | + BucketName | ″ | `BucketName` |
| cloudwatch-logs | + LogGroupName | ″ | `LogGroupName` |
| kinesis | + KinesisStreamName | ″ | `KinesisStreamName` |
| sqs | + SQSQueueArn | ″ | `SQSQueueArn` |
| cloudwatch-metrics | ExternalId, AbstractAWSAccountId | ″ | — **clean** |

*Failure*: on `workflow_dispatch` the aws CLI rejects the deploy before CloudFormation is reached —
`Parameters: [S3BucketName, SQSQueueArn] must have values`. **6 of 7 scenarios.** Contradicts
README.md:73 ("environment-gated apply, outputs uploaded as a handoff artifact").

*Fix*: emit the scenario's required parameters as **literals from `o`**, the way the Terraform branch
already does — reuse the mapping that already exists at `static/index.html:1059-1067` so the two deploy
paths cannot drift again. Keep only `ExternalId` in `secrets` and `AbstractAWSAccountId` in `vars`.
**Do not route these through `vars.*` repo variables**: an unset `vars.X` expands to the empty string,
and `S3BucketName`/`SQSQueueArn` are declared with no `AllowedPattern`/`MinLength`, so CloudFormation
would accept `SQSQueueArn=` and happily create a role scoped to an empty ARN — same failure class,
now silent. Raise a human `ValueError` on a missing required value instead.

### 2.4 Theme: residual server robustness (LOW)

Both items in this theme were **downgraded** during the review because fixes landed that removed the
severe failure mode; what remains is genuine but bounded.

#### D9 · LOW — a non-JSON 2xx from the Abstract API is misreported to the user as a malformed payload
**`launchpad.py:2093`** — `return r.status, (json.loads(raw) if raw else {})`

The `raw_ok` branch immediately above (`:2089-2092`) does this correctly with
`except json.JSONDecodeError: return r.status, {"_raw": raw}`; the non-`raw_ok` path guards only the
*empty* body. A corporate proxy or captive portal returning an HTML interstitial with a 2xx still
raises.

*Why LOW now, and what the failure actually is*: the sibling defect in `ai_ask` **and** the missing
blanket handler have both been fixed (§2.5), so this no longer drops the connection. But it does
**not** reach the blanket handler either. `abs_api` is called via `fn(...)` inside a `try` at
`:2530` whose `except ValueError` (`:2531-2534`) returns
`422 {"detail": …, "kind": "input"}` — and **`json.JSONDecodeError` subclasses `ValueError`**
(verified: `issubclass(json.JSONDecodeError, ValueError) → True`; `json.loads("<html>…")` is caught by
a bare `except ValueError` as `JSONDecodeError`). That inner handler wins.

So a captive portal or corporate proxy returning an HTML interstitial is reported to the user as a
**malformed-payload error** — the 422 branch's own comment reads *"A malformed payload is the
caller's mistake, not a server fault"*. The user is told their input is wrong when the actual cause is
a network appliance. Misleading diagnosis, not a hang or a crash — hence LOW, but the diagnostic
message is actively wrong, which matters for a tool whose support story is "export the journal".

*Fix*: mirror the `raw_ok` branch four lines above (`except json.JSONDecodeError: return r.status, {"_raw": raw}`).
One line, and it must go in `abs_api` — catching it at the route would still not distinguish the two
causes.

#### D10 · LOW — `/api/ai/ask` accepts an unvalidated `base`
**`launchpad.py:2637`** — `ai_ask(..., p.get("base"))`, with no scheme or host check; `ai_ask` then
does `base = base_override or p["base"]`.

Reproduced: `base=http://127.0.0.1:9922/steal` delivered `X-Api-Key: sk-ant-SUPERSECRET` to my sink
over plaintext; `base=file:///etc/passwd` is really opened by urllib.

*Why LOW, not the originally-reported HIGH*: the "exfiltration" is circular — both `key` and
`context` come from the **request body**, so the caller forwards its own secrets to its own server.
The gate requires the per-run session token, and a local process holding it can already reach any host
directly. Not remotely reachable (measured: no `Access-Control-*` header on any response,
`OPTIONS` → 501, `Host: evil.com` → 403). Neither UI call site sends `base`. It is dead parameter
surface. **But the sibling endpoint enforces the opposite standard** — `:2524` rejects a non-https
`base` for `/api/abstract/request` — so the inconsistency is a real gap and a 15-minute fix.

*Fix*: for `local: False` providers drop caller `base` entirely and use the provider's own; for
`local: True` accept an override only when the scheme is http/https **and** the hostname is in
`{127.0.0.1, ::1, localhost}` — keep that path, since LM Studio / llama.cpp on a non-default port is a
legitimate customer case.

### 2.5 Already remediated — do not double-apply

Verified fixed at the frozen snapshot. **Listed so nobody stacks a second fix on a good one** — two of
these (JOBS, redact) have proposed fixes in circulation that would now cause regressions.

| Was | Now | Evidence |
|---|---|---|
| `esc()` wrong escape inside `onclick` JS string → chained to Abstract-API-key theft | **Fixed** — `const jsArg = s => esc(JSON.stringify(String(s ?? "")))` at `index.html:396`, applied at all data-bearing handler sites | 5 hostile payloads round-trip byte-identical in real Chrome; zero `'${`/`"${` nestings remain |
| `JOBS` dict unbounded | **Fixed** — `JOBS_MAX = 50` (`:2301`), eviction at `:2587-2589` **filtered by `status != "running"`** | 2000-deploy repro: 2000 entries/2.4 MB → 101/123 KB. The running-job filter is essential: evicting a live job would `KeyError` inside `run_deploy_job`'s own `except` and hang the UI poller. The soft cap is **correct** — 101 is not a failed fix |
| `redact()` missed 8 of 10 key formats | **Fixed, comprehensively** — `SECRET_RE` (`:2007-2029`) now covers ~20 formats (Anthropic, `sk-proj-`, `gsk_`, `csk-`, `sk-or-v1-`, `AIza`, `r8_`, `hf_`, Slack, GitHub, `AKIA`/`ASIA`, JWT, `Bearer`, `key: value`, `aws_secret_access_key`, presigned-URL signatures); `record_error` (`:2036`) redacts **both** `message` and `detail` | read + regex review. Bare 32-char keys remain uncoverable by regex — that's inherent, not a gap |
| Non-JSON provider response → dropped connection, copilot hangs forever | **Fixed** — `ai_ask` (`:1930-1942`) reads `raw` first, then `try/except ValueError` with a human message naming captive portals/proxies, plus `record_error` | read; matches the recommended shape |
| Missing required fields → `KeyError` → dropped connection | **Fixed** — explicit `missing = [...]` → 400 at `:2580-2583`, **plus** a blanket `except Exception` in `do_POST` (`:2508-2515`) that journals and returns a 500 | read |
| Every generated Ansible playbook is invalid YAML | **Fixed** — all 7 scenarios `yaml.safe_load` clean | ran `yaml.safe_load` per scenario |
| `run_validators` crashes when `bash` is absent (every Windows box) | **Fixed** — returns `{"ok": True, "output": "bash not found on this machine — skipped…"}` | ran with `PATH=/nonexistent` |
| Artifacts written in locale encoding (Windows mojibake) | **Fixed** — `encoding="utf-8", newline="\n"` at `:1649` and `:2315` | grep; artifacts still contain `—`/`→` but are now written UTF-8 |
| Multi-word source names lose their queues (`cap()` vs `.title()`) | **Fixed** — `validated_sources` (`:467`) raises a human `ValueError` on an invalid SQS queue name | `'cloud trail'` → explicit ValueError with remediation hint |
| GHA multisource template path hardcoded to a filename never generated | **Fixed** — `:1545` now derives from `gen_cfn(scenario, o)[0]`, with a comment recording the bug | path check clean for all 7 scenarios |
| `_multipart` field-name injection | **Fixed//N-A** — field names are hardcoded literals; the code now carries an explicit comment about names reaching a header | read |

**Two notes on the `jsArg` fix.** (a) **The gate gap is closed too** — `bin/verify.sh:52-60` now scans
handler attributes for a `${...}` sitting inside a **single-quoted JS string literal** and fails unless
it went through `jsArg(`, printing each offender. I ran it: `✓ handler JS-string interpolations
without jsArg(): 0`. The check is better-targeted than what I would have proposed (it matches the
quoted-literal context rather than a quote-before-interpolation heuristic), and it carries the comment
*"The previous filter here only looked for JSON.stringify/writeText and therefore MISSED the real one —
do not narrow it again."* **Do not touch this check.** Its one blind spot, if anyone extends it: it
covers `onclick|onchange|oninput|ondragover|ondrop` and only **single**-quoted literals, so a new
handler type or a double-quoted inner literal would slip past. (b) `index.html` still maps catalog
`i.id` straight through with no shape check — rejecting ids that fail
`^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)+$` would kill the untrusted-catalog vector at its source rather
than only at the render.

---

## 3. Refuted — do not re-litigate

| Finding | Why it was refuted |
|---|---|
| **`GET /` serves the session token to any `Host`** (DNS rebinding) | Primitive real, impact nil. `Host` is a forbidden header, so a rebound origin's `/api/*` calls hit the `bad host` 403; `OPTIONS` → 501 kills the preflight the custom header requires; no `Access-Control-*` on any response. Any actor that can set `Host` is a local process, which could already read the token. README:111's claim ("cross-origin calls get 403") is true as written. |
| **`/api/validators/run` runs `terraform init` on submitted HCL** | Grants no capability the same gate doesn't already grant more directly — `/api/ai/ask` posts to any body-named URL and `/api/aws/deploy` runs `cloudformation deploy` against the real account, both behind the identical token+Host gate. The proposed fix is **regressive**: dropping `init` makes `tofu validate` fail on every generated template (`Missing required provider hashicorp/aws`, verified rc=1). |
| **Copilot ships the whole handoff to a remote LLM with no consent surface** | Nothing leaves by default: `copReady()` is false without a key, `copSend` hard-returns, and the server independently 400s (`bin/verify.sh:236` already asserts this). Behaviour is disclosed in four places including permanently beside the Send button. No credential is in the payload. Proposed default-redaction of `external_id`/account ids would break the copilot's only genuinely useful task — diagnosing an External-ID/trust-policy mismatch. |
| **`_multipart` does not escape field names** | Field names are hardcoded literals, not user input; no injection path demonstrated. |

---

## 4. Recommendations and gaps (not defects)

### 4.1 The gate's *shape* is wrong, not just its coverage — highest-leverage item here
`bin/verify.sh:111-113` asserts truthiness of generated text. `bin/test_journeys.py:409-413` runs
`bash -n`, blind to heredocs. The partition grep covers the two already-clean generators and searches
for a string the actual leak isn't. **Every defect in §2.1–2.3 lives in that blind spot.** Replace
truthiness with executable evidence — five small checks, each anchored to a defect that shipped:

1. **Execute** every generated CLI script against a stub `aws` on `PATH`; assert exit 0. (D1, D2, D3, D5)
2. `compile()` every heredoc body extracted from generated bash — `bash -n` cannot. (D1, D3)
3. `yaml.safe_load` every Ansible playbook **and** scan `{{ var }}` against `vars:` + `register:`. (D6)
4. Extract CFN `Parameters` with no `Default`; assert set-equality with the workflow's
   `--parameter-overrides` keys, with and without `kms`. (D8)
5. Widen the partition scan to **all six** generators and add `${data.`, `<ACCOUNT_ID>` and
   `PLACEHOLDER` residue to the pattern list. (D4, D5, D7)

### 4.2 Zero live-tenant execution — the top thing a customer will hit
Known, but it is the largest *unmeasured* risk and belongs in the ship decision. Every Abstract API
interaction (launch-url fetch, multipart validate, tenant-gated create, event verify) is unexercised
against a real tenant. The `sqs_url`-uniqueness invariant — two configs on one queue = competing
consumers = **silent partial data** — is enforced only by a client-side guard that multiple reviewers
independently flagged as failing open. **One end-to-end run against a scratch tenant is worth more
than any three fixes in §2.**

### 4.3 What would embarrass us in front of a security reviewer
- **No CSP anywhere.** `_send` (`:2427-2434`) emits only `X-Content-Type-Options` and
  `Referrer-Policy`. `default-src 'self'; connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'`
  would have contained the XSS **exfiltration** step even while the injection existed. Caveat: the app
  relies on inline handlers, so `script-src` must keep `'unsafe-inline'` until a `dataset`+listener
  refactor lands — the benefit is mostly blocking outbound `connect-src`, which is the step that
  actually matters.
- **No `SECURITY.md` / no stated threat model.** The app binds loopback, mints a per-run token, and
  keeps keys in browser memory — all good decisions, currently undocumented, so a reviewer must
  reverse-engineer intent. One page stating *"local single-user tool; the trust boundary is the
  logged-in OS user; the token defends against other **origins**, not other local processes"* would
  pre-empt most of §3's refuted findings before they are raised.
- **Now-fixed but worth noting as a near miss**: `index.html:2076` promises "Credentials are redacted
  before anything is recorded" on a page that tells users to attach the export to a support ticket.
  That was true for 2 of 10 key formats this morning. It is now substantially true — keep it that way,
  and treat any redaction change as touching a printed guarantee.

### 4.4 Capability gaps a customer will ask for
- **21 of 43 scenarios have no generator** (marked "planned"). Honest, but a customer who picks one
  from the Architecture Advisor and lands on a dead end reads it as a broken product. Filter
  ungenerated scenarios out, or make the empty state name the manual path.
- **No CSV support, by design** (`dataformat` is `json|nd|parquet|conj`). Cisco Umbrella DNS exports
  CSV. Say "transform upstream" **at the point of selection**, not only in the README.
- **No org-wide / multi-account StackSet path.** Every generator is single-account; the first customer
  with a Control Tower landing zone asks on day one.
- **No teardown/rollback artifact.** The app creates roles, queues and notifications and offers no
  generated "undo" — and `put-bucket-notification-configuration` REPLACES the whole config, so a
  hand-rolled rollback is precisely the silent-breakage scenario the CLI generator's own comment warns
  about. This is the highest-value missing capability.
- **Ansible is `amazon.aws`-only with no collection-version pin** beyond a comment; Chef/Salt/Octopus
  are deliberately out of scope (reasonable — say so in-product, not only in the README).

### 4.5 Coverage already verified clean — bank it, don't re-test
All 11 CloudFormation templates pass `cfn-lint 1.53.2` with zero findings; `tofu validate` succeeds
for all four single-source and all three multisource cases; SNS `FilterPolicy` shape and `wildcard`
operator correct; DLQ redrive + `Threshold: 0` + `TreatMissingData: notBreaching` is the right alarm
shape; confused-deputy conditions (`aws:SourceArn` + `aws:SourceAccount`) present on every S3→SQS and
S3→SNS resource policy, with `BucketOwnerAccountId` correctly parameterised rather than defaulting to
`AWS::AccountId`; all 9 workflows valid YAML with `id-token: write` and an `environment:`-gated apply.
Path traversal on `/assets/` rejected six ways; no command injection in the deploy job (argv list, no
shell); `log_message` is a no-op so no key reaches stdout; `md()`/`hl()` never build an attribute from
data. Python 3.8+ syntax claim holds (AST-scanned, zero post-3.8 constructs); the `.pyz` runs from a
path with spaces and non-ASCII.

---

## 5. Fix order, effort, and what I would ship unfixed

**Sequencing note**: D1 → D2 → D3 must land **together**. Patching any one alone leaves the script
dead at an earlier line while `bin/verify.sh` still passes — which is exactly how all three shipped.

| # | Fix | Defects | Effort |
|---|---|---|---|
| 1 | CLI generator: un-split the f-string, emit `BUCKET=`, `true`→`True`, derive `notification_attached` | D1, D2, D3 | **~30 min** |
| 2 | Gate: execute generated CLI against stub `aws` (exit 0) + `compile()` extracted heredocs | — | **~1 h** — land *with* #1 or it regresses |
| 3 | Partition/account: `PARTITION_PLACEHOLDER` + `sed`, hoist `ACCT=`, Ansible `aws_caller_info`, fix `gen_crossaccount_policies` | D4, D5, D6, D7 | **~1 h** |
| 4 | GHA: emit scenario params as literals from `o`, reusing the `index.html:1059-1067` mapping | D8 | **~1 h** |
| 5 | Gate: CFN-params vs GHA-overrides equality; widen partition scan to 6 generators; Ansible YAML+vars | — | **~1 h** |
| 6 | `abs_api` non-JSON guard (mirror the `raw_ok` branch); `/api/ai/ask` base validation | D9, D10 | **~30 min** |
| 7 | Regression gate for `jsArg`: the `'${`-nesting regex + a `jsArg`-exists assertion | §2.5 | **~20 min** |
| 8 | CSP header (`connect-src 'self'`) + one-page `SECURITY.md` threat model | §4.3 | **~1 h** |
| 9 | Re-verify the Appendix (unadjudicated) list, prioritising EventBridge suffix-drop and producer-side CMK | Appendix | **~2 h** |

**Roughly 8 hours to a defensible customer release**, dominated by gate work rather than fixes — which
is the correct ratio here.

### What I would ship WITHOUT fixing
- **D7** (`gen_crossaccount_policies` hardcodes `arn:aws:`) — real, but only bites GovCloud/China
  **cross-account**, a combination no current customer is in. Ship with a known-issue note; do correct
  the README-FIRST text that claims otherwise, since that's a 1-line honesty fix.
- **D9** (non-JSON 2xx from the Abstract API) — a wrong diagnosis (422 "malformed payload" for a proxy interstitial), not a hang. One-line fix,
  but not a blocker.
- **D10** (unvalidated `base`) — dead parameter surface, unreachable from the UI, grants nothing a
  local process lacks. Fix it because it's 15 minutes, not because it blocks.
- **The 21 "planned" scenarios** — honest labelling suffices for a first customer, provided §4.4's
  empty state names the manual path.
- **Everything in §3** — refuted with evidence; re-raising them costs more than they're worth.

### What I would NOT ship under any framing
**D1, D2, D3** (CLI path non-executable on all 7 scenarios) and **D8** (GHA cannot deploy on 6 of 7).
These are advertised features that have never been run once.

**The cheaper honest alternative — and my actual recommendation for v1**: **cut the CLI, Ansible and
GitHub Actions generators from the release and ship CloudFormation + Terraform only.** Those two are
verified clean, are the recommended paths, and are the only in-app deploy path. That converts ~4 hours
of fixing into a scoping decision and removes every defect in §2.1, §2.2 and §2.3 from the release —
leaving §4.1's gate work as the thing to fix properly before the other three generators come back.


---

## Appendix — reviewer findings not re-verified in this pass

**Scope of what this review settled.** The **generated-IaC lane was settled exhaustively** — all five
generators (`gen_cfn`/`gen_tf`/`gen_cli`/`gen_ansible`/`gen_gha`) were *executed* across all seven
scenarios, and the CLI output was run end-to-end against a stub `aws`. The **security and portability
lanes were largely settled** (verifier detail plus my own re-runs). The **api-client and frontend lanes
were sampled, not swept** — that is where the residue below is concentrated. The length of this
appendix reflects the truncated verdict input, not unfinished analysis of the lane that decides
shippability.

The verification input was truncated at 10 of 32 confirmed and 4 of 38 refuted. The following raw
reviewer findings are **neither confirmed nor refuted here**. Given the 54 % refutation rate, treat
them as leads to re-verify, **not** as defects. Listed so they are not lost.

- **api-client**: F-001 multisource config created with `sqs_url: ""` · F-002 `secValidate` reports
  "Validation passed" on a body that proves nothing · F-003 CloudWatch-Logs/Kinesis lanes cannot
  produce an importable record · F-005 per-tenant Abstract account extracted by an unanchored text
  scan · F-006 tenant guard is import-time only · F-007 duplicate guard cannot enforce
  one-config-per-queue and fails open · F-010 `stack_name` sent for families that don't take it ·
  F-011 `store_raw_event` hardcoded · F-012 unknown `template_family` silently validated as
  `s3_sqs_role` · F-013 `HandoffJson` stack output generated then discarded.
  *(F-001 appears at least partly remediated — the code now carries a `watch` tuple and comments about
  the API accepting an empty `sqs_url`. Re-verify before acting.)*
- **frontend**: F1 rejected regenerate leaves the previous template in `d.files` · F2 `S.conn.verified`
  survives reload but `KEY` cannot · F3 no `await` has a rejection handler · F5/F7/F8 guard staleness ·
  F6 `setTest()` leaves `verified:true` on failure · F9 deploy poller has no error path · F10
  server-computed prefix-overlap findings never rendered · F12 malformed `BOOT` blanks the page ·
  F13 `devImportPrep` accepts any JSON · F14 unparseable create id reported as success · F15/F16/F17.
- **generated-IaC**: F7 EventBridge routing drops the suffix filter (duplicate ingestion) · F8 CMK
  selection is a no-op for `s3-new`/`multisource` CFN · F9 `rds:DescribeDBInstances` scoped to an ARN
  it cannot be scoped to · F10 CLI ignores multisource entirely · F11 GHA Terraform job fails on the
  Launchpad's own HCL · F13–F18, F20.
- **portability**: P7 README launch command doesn't exist on stock Windows · P8 `make_portable.py`
  flattens asset paths and loses a file on collision · P9 install commands are Homebrew-only.

*(Two of these — EventBridge suffix-drop F7 and producer-side CMK key-policy F18 — map directly onto
the verified domain facts about silent failure modes and deserve priority in the re-verify pass.)*
