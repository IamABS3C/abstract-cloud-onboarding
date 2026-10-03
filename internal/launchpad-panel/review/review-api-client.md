# Review — Abstract API client + data flow correctness

Target: `/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad`
Dimension: every call in `ABS_ACTIONS`, the multipart encoder, the deployment-record round trip
(devExport → validate_handoff → secParams), `CFN_OUTPUT_MAP` vs declared template outputs, the
tenant guard, the duplicate-name guard.

Line numbers verified against `launchpad.py` @ 2332 lines (mtime 2026-07-28 02:12) and
`static/index.html` @ 1953 lines (mtime 2026-07-28 01:49). **`launchpad.py` was edited by another
process mid-review (2304 → 2332 lines); numbers below are from the final re-grep.**

Everything below was executed, not read. Nothing was run against a live tenant (already-known
limitation) — all API behaviour was exercised against a local stub server or by replaying the
exact JS logic in Python.

---

## What I verified as CORRECT (no finding)

- **`_multipart` (launchpad.py:1774) handles newlines, quotes, unicode, and a large `parameters`
  JSON.** Encoded a value containing `"` and a bare `\n`, a UTF-8 value, and a long JSON blob. The
  body is well-formed; boundary is 24 random hex chars so collision with payload content is not a
  practical risk. `json.dumps` escapes non-ASCII to `\uXXXX` before it reaches the encoder, so the
  missing per-part charset never bites `parameters`. Only defect is caller-supplied non-strings
  (see F-006).
- **204 / empty body** → `abs_api:1807` returns `{}`. Correct at the transport layer (the damage is
  downstream — see F-002).
- **`CFN_OUTPUT_MAP` (launchpad.py:79-87) covers every output key the generators declare.** Checked
  all 9 templates: `RoleArn`, `AbstractIntegrationRoleArn`,
  `AbstractCloudWatchLogsIntegrationRoleArn`, `AbstractCloudWatchMetricsIntegrationRoleArn`,
  `AbstractKinesisIntegrationRoleArn`, `AbstractSQSIntegrationRoleArn`, `ExternalIdOut`, `QueueUrl`,
  `QueueArn`, `BucketName`, `HandoffJson`. `ManualStep` / `BucketPolicyRequired` are advisory and
  correctly ignored. The `Queue(Url|Arn)(.+)` regex at 2027/2231 does **not** false-match the
  single-source `QueueUrl` (requires ≥1 trailing char) — correct.
- **Endpoint/method/field agreement with `data/api-contract.json`** for `verify`, `mint_key`,
  `integrations`, `versions`, `config_get`, `config_delete` (v1 path — correct, no v2 delete
  exists), `validate`, `create`, `execution_logs`. `config_update` correctly rejects a PATCH
  without `active`. `create` sends the two required text fields (`active`, `store_raw_event`) plus
  optional `interval`.
- **The `dataformat` guard is right**: `secParams` (index.html:1296) only emits `dataformat` /
  `json_key` when the integration id contains `aws_s3_sqs_source`, and the picker
  (index.html:1309) offers exactly `json | nd | parquet | conj` — no csv. Matches the domain fact.

---

## F-001 · CRITICAL — a multi-source deployment record silently creates a config with `sqs_url: ""`

`static/index.html:1287-1298` (`secParams`) reads **only** `h.aws.sqs_url` / `h.aws.sqs_queue_arn`.
It never reads `h.sources[]`. But `devExport` (index.html:974-975) puts the per-source queues in
`h.sources[]` and leaves `h.aws.sqs_url` empty for the multisource scenario, and `validate_handoff`
(launchpad.py:2069-2076) **does not require `aws.sqs_url` when `sources` is present** — so the
record imports clean.

Executed:

```
validate_handoff: {"ok": true, "missing": [], "warnings": [], "family": "s3_sqs_role"}
parameters sent for a MULTI-SOURCE record:
{ "region": "us-east-1", "auth_type": "assume_role", "role_arn": "arn:aws:iam::111122223333:role/R",
  "external_id": "eeee…", "stack_name": "st", "s3_bucket": "acme-logs",
  "sqs_url": "", "sqs_queue_arn": "" }
```

Failure: DevOps deploys the queue-per-source stack, exports the record; Security imports it and the
UI states *"Multi-source deployment record — 2 sources. You'll create one configuration per source;
Launchpad walks them in order"* (index.html:1200) — no such walk exists. `POST
/v2/configurations/validate` performs only the cross-account `sts:AssumeRole`, which genuinely
succeeds (the role is correct), so the user gets **"Validation passed — Abstract assumed the
role"**. Create then registers a configuration with an empty `sqs_url`. It is active, green, and
ingests nothing, forever. Silent + green + a UI promise of a feature that isn't implemented.

Fix: either loop `h.sources[]` (one validate/create per source, `sqs_url` from
`sources[i].sqs_url`) or hard-block step 4 when `h.sources?.length` and refuse to build parameters
from `h.aws`.

---

## F-002 · HIGH — `secValidate` reports "Validation passed" on a body that proves nothing

`static/index.html:1353`: `if(r.status<300 && r.body?.success!==false)`. The contract
(`data/api-contract.json:80`) defines `response200 = {"success": boolean, "message": string}`, so
the test must be `success===true`. Combined with `abs_api:1807` returning `{}` for an empty body:

```
empty body -> abs_api returns {}       status=200 -> UI shows PASS: True
204 no content                         status=204 -> UI shows PASS: True
proxy JSON without 'success'           status=200 -> UI shows PASS: True
real failure                           status=200 -> UI shows PASS: False   (only this case works)
```

Failure: any 200/204 whose body lacks `success` — an empty body, a gateway acknowledgement, a
future response-shape change — paints the green pulse, writes `s.validated=true`, enables
**Continue**, and lets the user create a configuration whose AssumeRole was never proven. This is
the app's single most important gate and it is the one thing the whole two-lane design is sold on.

Same class, same function family: `secCreate` (index.html:1413)
`s.created=r.body?.nanoid||r.body?.id||r.body?.configuration_id||"(created)"`. An unrecognised 200
yields the literal string `(created)`; `secVerify` then calls `execution-logs` on `(created)` (404 →
`items=[]`) and shows the "No execution logs yet" troubleshooting tree instead of "I lost the config
id", and the cleanup panel (index.html:1393) instructs the user to record config ID `(created)` in
their runbook.

---

## F-003 · HIGH — the CloudWatch-Logs and Kinesis lanes cannot produce an importable record

`devStep5` (index.html:929-930) builds the editable handoff table from a **fixed** key set:
`role_arn, external_id, s3_bucket, sqs_url, sqs_queue_arn, region`. `devExport` (index.html:973)
spreads exactly those into `aws` plus `prefix, kms_key_arn, stack_name, notification_attached`.
There is no `log_group_name` and no `stream_name` anywhere in the DevOps lane — even though
`SCENARIOS` (index.html:648, 650) offers both scenarios and the generators emit their templates.

Executed against the real `validate_handoff`:

```
cloudwatch-logs -> {"ok": false, "missing": ["aws.log_group_name"], ...}
kinesis         -> {"ok": false, "missing": ["aws.stream_name"], ...}
cloudwatch-metrics -> {"ok": true, ...}
record aws keys: [external_id, kms_key_arn, notification_attached, prefix, region,
                  role_arn, s3_bucket, sqs_queue_arn, sqs_url, stack_name]
```

Failure: DevOps completes the CloudWatch Logs lane, exports `deployment-record.json`; Security drops
it on step 2 and `secLoadRecord` (index.html:1180) hard-rejects — *"This deployment record is
missing aws.log_group_name. Ask DevOps to re-export rather than patching by hand."* Re-exporting
produces the identical file. The lane is a dead end. Two of the six template families are affected.
`bin/test_journeys.py:150` hand-writes an s3_sqs_role record, so the gate never catches it.

Fix: make `devStep5`'s row set family-driven — add `log_group_name` (from `o.log_group`) for
`cloudwatch_logs_api_role` and `stream_name` (from `o.stream`) for `kinesis_role`.

---

## F-004 · HIGH — `cap()` in JS ≠ `.title()` in Python: multi-word source names lose their queues

Backend `_cfn_multisource` (launchpad.py:710) builds output keys with
`re.sub(r"[^A-Za-z0-9]", "", s["name"].title())`. Frontend `cap()` (index.html:986) is
`replace(/[^A-Za-z0-9]/g,"").replace(/^./,c=>c.toUpperCase())`. `.title()` upper-cases after every
separator; `cap()` upper-cases only the first character.

Generated the real template and replayed both:

```
CFN output keys: [QueueUrlCloudtrail, QueueArnCloudtrail, QueueUrlVpcFlow, QueueArnVpcFlow,
                  QueueUrlWafLogs, QueueArnWafLogs]
backend queues keys: [Cloudtrail, VpcFlow, WafLogs]
  source 'cloudtrail' -> js cap() = 'Cloudtrail' -> hit
  source 'vpc-flow'   -> js cap() = 'Vpcflow'    -> *** MISS -> sqs_url="" ***
  source 'waf_logs'   -> js cap() = 'Waflogs'    -> *** MISS -> sqs_url="" ***
```

Failure: any source named with a hyphen or underscore — `vpc-flow`, `waf_logs`, `s3-access` are the
natural names, and the generator's own validator (launchpad.py:448) explicitly permits `-` and `_`
and its error message literally suggests `'vpc-flow'` — silently exports `sqs_url: ""` /
`sqs_queue_arn: ""`. Loud at the boundary: `validate_handoff` flags
`sources[vpc-flow].sqs_url` and `secLoadRecord` refuses the import. One-line fix (make `cap()`
title-case each `[^A-Za-z0-9]`-separated token).

Secondary, same code path: `devParseOutputs` (index.html:953-957) has **no** `Queue<Name>` handling
at all — its `MAP` is exact-key only. A user who pastes `describe-stacks` JSON by hand (the offered
alternative to in-app deploy) gets zero queues for **every** multisource source, including
single-word ones.

---

## F-005 · HIGH — the per-tenant Abstract AWS account is extracted by an unanchored text scan, unvalidated

`_a_launch` (launchpad.py:1918-1929) sets `seen=True` on the **first line anywhere** containing
`AbstractAWSAccountId`, then takes the **first subsequent line anywhere** containing `Default:`,
greps any 12 digits out of it, and `break`s regardless of whether it matched. There is no check that
the `Default:` line belongs to that parameter, no check that the marker was in the `Parameters`
block, and no validation of the result before it is used.

Replayed the extractor verbatim:

```
official-shape         -> '027053844615'   (correct)
no-default-on-param    -> '489287384955'   (the NEXT parameter's default — WRONG)
resources-first        -> '999988887777'   (a 12-digit default from an unrelated parameter — WRONG)
```

Failure: the extracted value is presented as *"Abstract's AWS account for this tenant"*
(index.html:1089), exported in the prep pack, and becomes the `AbstractAWSAccountId` CFN parameter —
i.e. the `Principal: AWS: arn:aws:iam::${AbstractAWSAccountId}:root` in the role's **trust policy**.
The DevOps-side check (index.html:748) is `/^[0-9]{12}$/`, which a wrong account passes. Result:
either a role that trusts the wrong AWS account (and AssumeRole fails opaquely at validate), or in
the pathological case a role trusting a third party's account.

I cannot claim the official template is shaped like my variants — the contract
(`api-contract.json:148`) asserts it has `Parameters.AbstractAWSAccountId.Default`. The defect is
that the parser is unanchored and the result is never validated, on the most security-relevant value
in the flow.

Fix: parse the `Parameters:` block properly (indent-aware), require the `Default:` to be inside the
`AbstractAWSAccountId` mapping, and cross-check the result against `GET /v2/auth/` /
a second `launch-url` call before writing it into a trust policy.

---

## F-006 · HIGH — the tenant guard is import-time only, skipped when the record has no tenant, and never re-checked before create

Three independent holes in the same guard:

1. **Skipped by default on the documented DevOps path.** `secLoadRecord` (index.html:1181-1183):
   `const ht=h.tenant_vendor_account_id||h.abstract?.tenant; if(ht && S.conn.tenant && ht!==S.conn.tenant) reject`.
   `devExport` (index.html:969) writes `tenant_vendor_account_id: d.prepTenant||S.conn.tenant||""`.
   `d.prepTenant` is only set by importing a prep-pack file (index.html:734), and the DevOps lane
   explicitly offers the alternative *"or type the two values if they were sent another way"*
   (index.html:680). DevOps is defined as **"has AWS, no Abstract"**, so `S.conn.tenant` is also
   empty. The normal record therefore carries `""` → `ht` falsy → **guard never fires, in any
   tenant.**
2. **No re-check at write time.** `secCreate` (index.html:1398-1411) reads `S.conn.tenant` and never
   compares it to `s.record.tenant_vendor_account_id`. The record persists in `sessionStorage`
   (index.html:382) while `S.conn.tenant` is a free-text field the user can change and re-verify at
   any time (index.html:1912 / step-1 connect). Import a record for tenant A → reconnect to tenant B
   → Create writes A's role/queue configuration into B's tenant. The confirm modal
   (index.html:1400) shows B and never mentions the record's tenant.
3. **`verify` never confirms the typed tenant.** `setTest` (index.html:1913-1914) sets
   `S.conn.tenantName` from `current_organization.name` and never compares it to the typed
   `X-AS-Vendor-Account-ID`. A typo'd vendor-account id shows *"connected · <org from key>"* while
   every write carries the typo'd header.

Server side there is no pinning at all — `/api/abstract/request` (launchpad.py:2172-2181) takes
`tenant` straight from the request body. The guard is purely advisory by construction.

Given the app's own warning — *"Read the tenant ID out loud. Wrong-tenant creates are the most
expensive mistake in this flow"* (index.html:1377) — the guard should be the strongest thing in the
file.

---

## F-007 · HIGH — the duplicate guard cannot enforce one-config-per-queue, and fails open

`secCreate` (index.html:1405-1408). Three causes, one failure — an existing config is missed and a
second consumer is attached to the same SQS queue:

1. **It checks `name`, not `sqs_url`.** The real invariant is one Abstract configuration per SQS
   queue; `sqs_url` is the only selector. Two configs named `cloudtrail-prod` and
   `cloudtrail-prod-v2` on the same queue are competing consumers → each message goes to exactly one
   of them → silent partial data, no error anywhere. The toast text even says *"never run two
   configs on one queue"* — the code does not check it.
2. **Fail-open.** `const items=dup.body?.items||[]` — the status is never inspected. An expired key,
   a 403, a rate limit, or a network error (`abs_api` returns `(0, {"detail": …})`) all yield
   `items=[]` → "no duplicate" → create proceeds.
3. **No pagination.** `_a_configs` (launchpad.py:1944-1949) requests `page_size=100` with no
   `page_number` loop and never reads `total_count`. Per the contract the `name` filter is a
   substring match, so a large multi-account tenant with >100 configs containing `cloudtrail` can
   hide the duplicate on page 2. Nothing in `ABS_ACTIONS` paginates any list call.

Fix note: `configList`'s response items (`api-contract.json:108`) carry no `parameters`, so
enforcing one-config-per-`sqs_url` means listing candidates then `GET /v2/configurations/:id` on each
and comparing `parameters.sqs_url` — plus failing closed when the list call is not 2xx.

---

## F-008 · MEDIUM — any exception in an `ABS_ACTIONS` handler kills the connection with no status and no journal entry

`do_POST` (launchpad.py:2181) calls `fn(base, key, tenant, p.get("payload") or {})` with **no**
`try/except`, unlike `/api/templates/generate` (which has both a 422 and a 500 branch) and
`/api/validators/run`. Any handler exception escapes to `socketserver`, which prints a traceback to
the terminal and drops the socket. The browser's `fetch` rejects; `abs()` has no `.catch`, so the
user gets a dead pane and **nothing reaches the error journal** — the app's headline diagnostic
feature.

Proven end to end against the real `Handler`:

```
POST /api/abstract/request {"action":"config_update", …,"fields":{"active":true,"interval":300}}
  → TypeError: 'bool' object is not subscriptable   (launchpad.py:1798)
  → client: RemoteDisconnected('Remote end closed connection without response')
```

The crash is in the *diagnostic* line — `sent = {k: (v[:300] …)}` slices every form value, so any
non-string (`active: true`, `interval: 300` — the natural JSON types for those fields, and exactly
what `config_update` invites since it takes a free-form `fields` object) kills the request before a
single byte is sent. `_multipart` itself would have handled them, badly (`f"{v}"` renders Python
`True`, not `true`). Same shape: `_a_validate` / `_a_create` (launchpad.py:1937, 1941) index
`p["fields"]` unguarded → `KeyError` → identical dead socket.

Fix: wrap the dispatch in `try/except Exception` → `record_error(...)` + a 500 JSON body, and
coerce form values with `str(v)` (with `bool` → `"true"/"false"`) in `_multipart`.

---

## F-009 · MEDIUM — a non-JSON 200 crashes the success path, in exactly the environment the code anticipates

`abs_api:1807`: `return r.status, (json.loads(raw) if raw else {})` — unguarded. The error path
(1811-1813) and the `raw_ok=True` path (1802-1806) both catch `JSONDecodeError`; the success path
does not.

Proven against a stub returning `200 text/html`:

```
B CRASH: JSONDecodeError Expecting value: line 1 column 1 (char 0)
```

Combined with F-008 this is a dead socket, not an error message. The trigger is named by the code
itself: the network-error hint a few lines below (launchpad.py:1825) reads *"Check the base URL
(Prod vs Dev1), your network, and any corporate proxy or TLS interception."* A TLS-intercepting
proxy or captive portal returning an HTML block page with status 200 is the canonical case — the
author anticipated the environment, and the success path still crashes on it.

---

## F-010 · MEDIUM — `stack_name` is sent as a parameter for every family, including the four that don't take it

`secParams` (index.html:1289-1290) puts `stack_name` in the base parameter object unconditionally,
before any family branch. Executed:

```
parameters sent for a KINESIS record:
{ "region": …, "auth_type": "assume_role", "role_arn": …, "external_id": …,
  "stack_name": "st", "stream_name": "s" }
```

The contract's per-connector notes list the accepted parameters without `stack_name` for
`default.cloudwatch_logs.1_0_2` (`region + role_arn + external_id + extraParams`,
api-contract.json:251), `default.aws_kinesis.1_0_1` (:254), `default.cloudwatch_metrics.1_0_1`
(:253) and `default.aws_sqs_source.0_0_2` (:255); it is a base param only for the s3sqs family
(:238), and `handoffSchema.stack_name` says *"→ also passed as parameters.stack_name **for
s3sqs-family sources**"* (:276). The app's own `ERROR_PLAYBOOK` carries the matching entry —
*"A parameter this connector doesn't accept was sent … Extra field"* (launchpad.py:1965).

Failure: the Kinesis / CloudWatch Logs / CloudWatch Metrics / SQS lanes get
`400 Extra fields: stack_name` at validate, and the playbook fires an error whose fix text tells the
user to remove a field the app itself injected and provides no control for. (Those two lanes are
already blocked earlier by F-003; SQS and CloudWatch-Metrics reach here.)

Fix: move `stack_name` into the `fam==="s3_sqs_role"` branch.

---

## F-011 · MEDIUM — `store_raw_event` is hardcoded `"true"`; the state field that implies it is configurable is dead

`S.security.cfg` declares `store_raw_event:"true"` (index.html:384). `secStep4`
(index.html:1302-1313) renders controls for name, interval, dataformat and json_key — and nothing
for it. `secCreate` (index.html:1410) then sends the string literal `store_raw_event:"true"` rather
than `s.cfg.store_raw_event`, and never sends `store_parsed_event` at all.

Failure: every configuration the Launchpad creates stores raw events on the customer's tenant, with
no way to change it in the app and no mention of it in the confirm modal or the created-config
summary. On a TB/day source (CloudTrail, VPC Flow, ALB) that is a material retention and cost
decision made silently on the customer's behalf. The dead `cfg.store_raw_event` field is the
evidence the author intended it to be a choice.

---

## F-012 · LOW — an unknown `template_family` is silently validated against `s3_sqs_role`

`validate_handoff` (launchpad.py:2068): `req = FAMILY_REQUIRED.get(fam, FAMILY_REQUIRED["s3_sqs_role"])`.
`FAMILY_REQUIRED` (2053) has five entries; the contract's enum has six — `s3_export_role`
(the destination family) is absent, as is any handling of a typo or an empty
`template_family`.

Failure: a hand-edited or future record with `template_family: "s3_export_role"` (or a typo like
`"sqs"`) is judged against S3-source requirements and reports
`missing: [aws.s3_bucket, aws.sqs_url, aws.sqs_queue_arn]` — three fields that are meaningless for
that family. `secLoadRecord` hard-rejects with that misleading list and the user has no way to
proceed. Should be an explicit "unknown template_family" rejection.

---

## F-013 · LOW — the `HandoffJson` stack output is generated, mapped, and then discarded

`_cfn_role_s3_new` emits a `HandoffJson` output (launchpad.py:371) described as *"Paste into the
Launchpad's Security lane (one value = whole handoff)"*. `CFN_OUTPUT_MAP` maps it to
`_handoff_json` (launchpad.py:86) and both consumers explicitly skip it —
`if k and k != "_handoff_json"` at 2023 and 2228. Nothing else in the codebase reads
`_handoff_json`. `devParseOutputs` (index.html:953-955) has no entry for `HandoffJson` either.

Failure: a user who follows the output's own instruction and pastes that value into the Security
lane's "Paste deployment record JSON" box gets a record with no `tenant_vendor_account_id`, no
`abstract.abstract_account_id`, and `template_family` at the top level but a differently-shaped
`aws` block — it parses, `validate_handoff` returns `ok:true` for the s3-new case, and the
tenant guard (F-006) is bypassed because there is no tenant field. A documented affordance that
routes around the app's own checks.
