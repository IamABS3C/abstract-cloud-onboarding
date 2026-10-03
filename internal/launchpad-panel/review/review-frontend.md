# Review — SPA correctness and failure behaviour

Target: [`static/index.html`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html)
(1,953 lines; all CSS + JS inline). Reviewed 2026-07-28.

**Method — everything below was executed, not read.** The `<script>` block was extracted the
same way [`bin/verify.sh`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/bin/verify.sh)
does it, the real session token substituted in, and the source evaluated in node 26 under a
shim that provides `sessionStorage`, `crypto`, `fetch`, and a `document.querySelector` that
returns an element **only for the 18 ids that actually exist in the served page's static
markup** (`app, cop, cop-body, cop-chips, cop-fab, cop-in, cop-state, crumb, led-api, led-aws,
led-handoff, main, nav, pal-in, pal-opts, palette, rail, toasts`) and `null` for everything
else — so a null-deref in the harness is a null-deref in the browser. A live `launchpad.py`
ran on 127.0.0.1:8399 throughout, and `api()`/`abs()` made real HTTP calls to it.

Harness: `scratchpad/{shim.js,extract.py,tests.js}` → `run.js`. Raw output quoted inline.

Out of scope by instruction (not re-reported): never run against a live tenant, cfn-lint
absent, `s3_export_role` runtime resolution, 21/43 scenarios without generators, unbuilt
design overhaul.

---

## F1 · A rejected regenerate leaves the *previous* template in `d.files` — step 4 deploys it

`devStep3` (836–850). On a generation error the branch paints `#d-code`, blanks `#d-perms`
and `#d-valid`, and `return`s at 848 — it never touches `d.files` (850, only on success) and
never touches `window.__cv.devcv` (851). "Continue →" at 835 is unconditional. `devDeploy`
(898) picks its template out of `d.files`; `devValidate` (863) reads `window.__cv.devcv`.

Live replay (T9):

```
pass 1 files: [ 'abstract-multisource-direct.yaml' ]  queues: QueueCloudtrail, QueueGuardduty
pass 2 -> REJECTED: Sources 'cloudtrail' and 'vpcflow' overlap. Both prefix AND …
         devStep3 returns early WITHOUT touching S.devops.files
S.devops.files still  : [ 'abstract-multisource-direct.yaml' ]
devDeploy() would ship: abstract-multisource-direct.yaml | contains vpcflow queue? false
```

Failure: DevOps has a working 2-source stack, goes back to step 2, adds `vpcflow` on
`AWSLogs/vpc/`, step 3 shows a red overlap error, they click Continue → Deploy. CloudFormation
succeeds — same stack, same `BucketName` parameter — and ships **two** queues. The user
believes three sources are wired. VPC flow logs never reach Abstract and nothing in AWS
errors. `devValidate` in that same state validates the stale file while the pane shows the
error. Fix: `d.files=[]; delete window.__cv.devcv;` in the error branch, and gate 835 on
`d.files.length`.

## F2 · `S.conn.verified` survives a reload; `KEY` cannot — panes hang or silently no-op

`KEY` is a module-level `let` (379). `S.conn` lives in sessionStorage (382/385). Nothing at
boot (1940–1950) reconciles them.

```
T7  sessionStorage.conn : {"base":"","tenant":"T3n4nt","tenantName":"Acme","verified":true}
    KEY persisted?      : false
T8  abs("verify") with KEY="" -> REJECTS with: no-key      (live call)
```

`abs()` throws at 394 before any HTTP. Twenty-one functions `await abs(...)`/`await api(...)`;
**three** protect the call (`devStep3` 820, `secConnect` 1068, `setTest` 1910) and **eighteen**
do not. (`secLoadRecord` 1177 looks protected to a script scan but its `try` wraps only
`JSON.parse`; the `await api("/api/handoff/validate")` at 1179 sits outside it.)

| function | line | what the user sees after a reload |
|---|---|---|
| `secValidate` | 1343 | pane frozen on "Validating — Abstract is performing the cross-account AssumeRole…" forever |
| `secSearch` | 1234 | frozen on "Searching the live catalog…"; `secStep3` auto-fires it at 1224 |
| `secVerify` | 1422 | frozen on "Checking execution logs…" |
| `secCreate` | 1398 | **nothing at all — after the user confirmed a write to the tenant** |
| `secFetchAcct` / `secResolveLatest` / `secOfficialLink` / `setMint` | 1084/1270/1112/1919 | button does nothing, no toast |
| `devValidate` / `renderTemplates` / `setDiagnostics` / `copTest` | 862/1703/1872/1824 | frozen on their loading string |
| `secLoadRecord` | 1177 | dropped file/paste produces no toast, no record, no error |

Meanwhile `leds()` (500) and the Home tile (634) both read `S.conn.verified`, so the status
bar and Home report **"connected · Acme"** with no key in memory. One-line root fix: `S.conn.verified=false`
at boot.

## F3 · No `await` has a rejection handler — any transport error hangs the same panes

Same 18 functions, second trigger, independent of F2: `api()` (387) rejects if `fetch` rejects
or the body isn't JSON. The two SPA-reachable causes are mundane — the user quits
`launchpad.py` (or it crashes) and then clicks anything, or the laptop sleeps mid-request.
A third exists at the endpoint level but is **not** reachable from the SPA (`devDeploy` always
sends both keys): `do_POST` dereferences `p["template"]` / `p["stack_name"]` outside any try
(launchpad.py 2212, 2219), so such a request dies with **no HTTP response at all**:

```
$ curl -s -i -m5 -H "X-Launchpad-Token: …" -d '{}' :8399/api/aws/deploy
(empty — connection closed)   ; server still alive: 200
```

Effect is identical: a pane stuck on "Loading…"/"Validating…" with no error, and no entry in
Diagnostics (the error journal is server-side only).

## F4 · The copilot ships the external ID, role ARN and AWS account numbers to a third party

`copCtx()` (527) puts the whole deployment record and `secParams()` into the prompt (538–539);
`copSend` (591) POSTs it to `/api/ai/ask`, and `ai_ask` (launchpad.py 1653–1690) forwards
`str(context)[:60000]` verbatim — `redact()` (1756) is only wired to the error journal.
Actual `copCtx()` output on the Security screen (T16):

```
HANDOFF: {"…","aws":{"role_arn":"arn:aws:iam::111122223333:role/AbstractIntegrationRole",
          "external_id":"3f2504e0-4f89-11d3-9a0c-0305e82c3301",
          "s3_bucket":"acme-prod-security-logs","sqs_url":"https://sqs…/abstract-notify",…}}
PARAMETERS: {…,"role_arn":"arn:…","external_id":"3f2504e0-…","s3_bucket":"acme-prod-security-logs",…}
```

The app itself gates that same external ID behind two confirm dialogs ("share it over an
approved channel, not public chat", 1102; "semi-sensitive", 979). One click on the
"Diagnose the last result" chip sends it to Anthropic/Google/Groq/OpenRouter with no
confirmation and no mention in the dock's footer text (366). README:92 says only that the
*key* stays in the tab.

## F5 · The duplicate-configuration guard fails open, and never looks at the queue

`secCreate` 1405–1408:

```js
const dup=await abs("configs",{name:s.cfg.name});
const items=dup.body?.items||[];
if(items.some(i=>i.name===s.cfg.name)) …
```

No status check. A 401/429/500 → `dup.body` has no `items` → `items=[]` → **no duplicate
found → create proceeds**. (`secSearch` at 1240 does check `r.status>=300`; this path
doesn't.) Second half: the check is by *name only*. The toast at 1408 says "never run two
configs on one queue" — nothing anywhere compares `secParams().sqs_url` against existing
configurations, and `sqs_url` is the only selector, so two differently-named configs on one
queue sail through and become competing consumers with silent partial data.
`GET /v2/configurations/` is documented with a `name` filter and an `items[]` envelope
(`data/api-contract.json`), so the shape is right — only the error handling is wrong.

## F6 · `setTest()` overwrites the tenant, then leaves `verified: true` on failure

1910–1918:

```js
S.conn.base=$("#set-base").value; S.conn.tenant=$("#set-tenant").value.trim(); save();
try{ const r=await abs("verify");
  if(r.status<300){ S.conn.verified=true; … }
  else toast("Verification failed ("+r.status+")","err");   // verified NOT cleared
}catch(e){ toast("Set the key first","warn"); }              // wrong message for a network error
```

Connected to tenant A → Settings → type tenant B → Test → fails. `S.conn.tenant` is now **B**,
`verified` is still **true**, the LED still reads green, and the Security lane's create button
(1376) now says "Create in B". `secConnect` (1080) gets this right by setting
`verified=false`; Settings doesn't. Wrong-tenant create is the failure mode the app's own copy
calls "the most expensive mistake in this flow" (1377).

## F7 · The tenant/record mismatch check only runs at import time

`secLoadRecord` 1181–1183 compares the record's tenant to `S.conn.tenant` **only if both are
already set**. Import a record while disconnected (the documented order — step 2 works
offline), then connect in step 1 with a key for a different tenant: no re-check happens, in
step 2, 4 or 5. `secCreate` (1398) never compares `s.record.tenant_vendor_account_id` to
`S.conn.tenant` again. The confirm modal shows the tenant but not the mismatch.

## F8 · `s.validated` is never invalidated

Set true in `secValidate` (1354); never cleared by `secPickInt` (1286), `secReadCfg` (1331),
or a tenant change. Step 4's "Continue →" is rendered from it (1329). Route: validate with
integration A → stepper back to step 3 → pick integration B → Continue is already enabled →
step 5 → Create. A configuration is created for an integration/parameter set that was never
run through the cross-account AssumeRole proof, while the UI's step-4 tick claims it was.

## F9 · The deploy poller has no error path — infinite throwing interval, deploy result lost

916–925. Every 1500 ms it does `$("#d-term").innerHTML = j.log.map(...)`, and `clearInterval`
is only reachable from inside that same statement's success path.

* `GET /api/jobs/<unknown>` → `{"detail":"unknown job"}` (curled) → `j.log` is `undefined` →
  `.map` throws → interval never cleared. Reachable by restarting `launchpad.py` mid-deploy
  (jobs are in-memory).
* Click any nav item while deploying → `#d-term` is gone → `$(...)` is `null` →
  `.innerHTML` throws → same.

In both cases the CloudFormation deploy keeps running, `S.devops.outputs` is never captured,
`devGoto(5)` never fires, and the user gets no completion signal — plus a rejected promise
every 1.5 s for the life of the tab.

## F10 · Server-computed prefix-overlap findings are never rendered; four generators bypass the guard

`devStep2` renders `<div id="d-overlap"></div>` at 769. Nothing in the file ever writes to it
(grep: one hit, the declaration). `/api/templates/generate` returns an `overlap` array
(launchpad.py 2201) that the SPA never reads. Live (T11), same overlapping sources:

```
kind=cfn      -> 422, files: none              (guard fires)
kind=tf       -> 200, main.tf,                 overlap[]: 1   (never shown)
kind=cli      -> 200, abstract-onboard.sh,     overlap[]: 1   (never shown)
kind=ansible  -> 200, abstract-role.yml,       overlap[]: 1   (never shown)
kind=gha      -> 200, …/abstract-onboarding.yml, overlap[]: 1 (never shown)
```

The emitted `main.tf` carries both colliding prefixes into `module.sources`. The shipped
module's `variables.tf` validation (161–200) catches it at `terraform plan`, so the TF path
fails loudly — but the user gets zero warning in the UI, and the CLI/Ansible/GHA paths have no
equivalent guard at all. Given the verified rule (illegal only when prefix **and** suffix
collide), this is the exact case the app was built to prevent.

## F11 · `esc()` is the wrong escaper for `onclick="f('…')"`, and two sinks aren't escaped at all

`esc` (377) turns `'` into `&#39;`. In an attribute the HTML parser decodes the entity
*before* the JS is parsed, so the quote comes back. Emitted attribute for a scenario id of
`a')-alert(document.domain)-('b` (T2, real `scnCard()` output):

```
onclick="scnBuild('a&#39;)-alert(document.domain)-(&#39;b')"
   what the browser executes:  scnBuild('a')-alert(document.domain)-('b')
```

Sinks: `secPickInt('${esc(i.id)}')` at 1263 (ids from the **live Abstract catalog**),
`advPick('${esc(o.next)}','${esc(o.label)}')` at 1462, `scnBuild`/`copAskScenario` at
1617/1618. Two more have no escaping whatever — `onclick="SCN.sel='${…s.id}'"` at 1581
(confirmed: `onclick="SCN.sel='a')-alert(document.domain)-('b';renderScenariosList()"`),
`onclick="RB.sel='${k}'"` at 1672 (runbook keys come from `data/runbooks/*.json` filenames),
`onclick="SCN.cat='${c}'"` at 1560. `bin/verify.sh` 48–52 only flags onclicks containing
`JSON.stringify` or `writeText('`, so none of these are caught. Benign today (content packs
are local, catalog ids are conservative); the pattern is one hostile string from any of three
data planes away from script execution. Fix: pass an index or `data-` attribute, or
`encodeURIComponent`.

## F12 · A `BOOT` of the wrong shape blanks the page with no message

`api()` resolves 4xx bodies (403 is not a fetch rejection), so the `catch` at 1941 cannot fire
for a token failure; `BOOT` simply becomes `{"detail":"missing/invalid session token"}`
(curled). `renderHome` (601) reads `const p = BOOT.preflight` at 603 and dereferences
`p.aws_cli` at 633 — inside the template literal, i.e. **before** `#main.innerHTML` is
assigned. Harness (T13), with the real `#main` element:

```
TypeError: Cannot read properties of undefined (reading 'aws_cli')
#main still = "SENTINEL"   -> page body blank, no error shown
```

Reachability is narrow and worth stating honestly: `/` injects a fresh token on every serve,
so this needs a document that wasn't re-fetched — bfcache/back-forward after a server restart.
`_send` (2097) sets no `Cache-Control`, which makes that easier than it needs to be. Cheap
fix: default the fields (`BOOT = {...defaults, ...(await api(...))}`) and show a banner when
`detail` is present.

## F13 · `devImportPrep` accepts any JSON and destroys typed values

728–738: the only validation is `JSON.parse`. The product defines exactly two files, so
importing `deployment-record.json` into "Import trust pack" is the obvious slip — and that
file has no top-level `abstract_aws_account_id` or `external_id` (they live under `.abstract`
and `.aws`, per `devExport` 968–976). Both fields are overwritten with `""`, wiping anything
already typed, and the success toast reads *"Trust pack loaded — trusting Abstract account "*
with nothing after it. `prepTenant` **does** populate (top-level in both files), so it looks
half-correct. `devNext1` catches it two clicks later with an accurate message, but the typed
values are gone.

## F14 · A create whose id can't be parsed is reported as success

1413: `s.created = r.body?.nanoid || r.body?.id || r.body?.configuration_id || "(created)"`.
The literal `"(created)"` then flows into the success callout (1379), the cleanup checklist
("Record the config ID `(created)` in your runbook", 1393) and — worse — into
`secVerify` → `abs("execution_logs",{config_id:"(created)"})` (1425), which queries
`/v2/configurations/(created)/execution-logs`. That errors or returns nothing, `items=[]` is
unchecked (1426), and the user is sent down the three-branch "no events" troubleshooting tree
(1433) for a configuration that actually exists and may be working.

## F15 · "Explain with Copilot" ignores a configured local provider

830: `onclick="AIKEY?copSend(...):copKey();$('#cop').classList.add('open')"`. `AIKEY` (519) is
only ever assigned in `copSaveKey` (1813) — it stays `""` for local providers, while
`copReady()` (526) correctly returns true for them. Boot auto-selects a detected local server
(1947) and toasts "copilot ready". A user with Ollama running clicks "Explain with Copilot" in
step 3 and is thrown to Settings with the dock opening over it. Every other entry point
(chips, Send) uses `copReady()`.

## F16 · Keyboard: the command palette can't be used, and 12 primary controls aren't focusable

* `openPalette` (505–510) wires `oninput` only. There is no Enter or Arrow handler anywhere
  (`grep keydown` → 4 hits: two modal Escape handlers, the global ⌘K/⌘J/Escape listener, and
  `#s-q`). The CSS defines `#palette .opts button.hl` (288) but nothing ever sets `.hl`.
  ⌘K → type "advisor" → Enter does nothing.
* `grep -c 'role="'` → **0**. `tabindex` → **0**. `aria-` → **0**. Twelve `<div onclick=…>`
  controls carry the primary flows: the source picker (695), the integration picker (1263),
  the runbook list (1672), the home lane cards (619/625), the decision-tree options (1462), the
  scenario cards/categories (1558/1581). DevOps step 1 and Security step 3 cannot be completed
  with a keyboard or a screen reader.
* Modals (402–410) get no focus move, no focus trap, no `role="dialog"`; focus stays on the
  button behind the overlay.

## F17 · `secSearch` renders transport errors as "Nothing matches"

`/api/abstract/request` returns `{"detail": …}` **without** a `status` field on its own 400s
(launchpad.py 2170–2186; curled: `{"detail": "unknown action 'nope'"}`). At 1240
`r.status>=300` is `undefined>=300` → false, so execution falls through to 1245, `items`
becomes `[]`, and the pane says "Nothing matches ''. Try a family name…". The user retries
search terms against a request that never reached the platform.

---

## Checked and clean — reported so it isn't re-litigated

**`md()` (574–583) cannot re-introduce HTML.** It escapes first and every replacement emits
only attribute-free tags (`<pre> <code> <h3> <b> <ul> <li> <br>`), so no `<` can survive to be
re-parsed. Adversarial model output, actual `md()` return values (T1):

```
<img src=x onerror=alert(1)>              -> &lt;img src=x onerror=alert(1)&gt;
`<b>bold</b>`                             -> <code>&lt;b&gt;bold&lt;/b&gt;</code>
**<script>alert(1)</script>**             -> <b>&lt;script&gt;alert(1)&lt;/script&gt;</b>
```js\n</pre><img src=x onerror=…>\n```   -> <pre>&lt;/pre&gt;&lt;img src=x onerror=…&gt;\n</pre>
### <svg onload=alert(1)>                 -> <h3>&lt;svg onload=alert(1)&gt;</h3>
**a" onmouseover="alert(1)                -> **a&quot; onmouseover=&quot;alert(1)
```

`hl()` (424–430) is the same shape and is likewise safe. `#cop-body` (563–565) escapes the
user's own turn and runs model turns through `md()`; both are fine.

**Advisor decision tree terminates.** `advTree`'s reset at 1459 recurses into itself if the
node is missing; `data/architecture-advisor.json` does contain `id:"start"`, and all eight
nodes' `next` targets resolve to a node or to one of the ten pattern ids (checked
programmatically). No unbounded recursion today — but it is one content edit away, and the
reset silently discards the user's answer.

**`i.category` is an array**, per `data/api-contract.json` ("category": "array filter"), so
`(i.category||[]).join(" ")` at 1253 is consistent with the contract. Dropped.

**`hl`/`codeViewer`/`toast`/`setDiagnostics`/`patCard`/`scnCard` bodies** escape their text
positions correctly; the only escaping defect is the attribute-context one in F11.

## F18 · (adjacent to this dimension) Every S3 CLI script the app emits is dead on arrival

Found while exercising the SPA's generate path; flagged once here so it isn't lost. Owner is
whoever reviews `gen_cli` (`launchpad.py` 1155), not this review.

`POST /api/templates/generate {"kind":"cli"}` with `bucket=zzz-distinct-bucket`, saved to
`/tmp/gen.sh` (113 lines). Four defects in one file:

```
line 42  policy={… "aws:SourceArn":"arn:$PARTITION:s3:::{b}"} , "StringEquals":{{"aws:SourceAccount":"$ACCT"}}}}}}]}}
         ^ literal {b} — the bucket name never substituted; braces doubled and unbalanced
line 48  python3 - "$BUCKET" "$QUEUE_ARN" "" ""      # $BUCKET is never assigned anywhere
line 79  "Resource": "arn:${data.aws_partition.cur.partition}:s3:::zzz-distinct-bucket"
         ^ a Terraform interpolation inside a quoted (<<'EOF') bash heredoc — stays literal
line 35  aws sqs create-queue --queue-name abstract-source-notify    # one queue, N sources
```

Compiling the three embedded Python heredocs:

```
blocks found: 3
  block0: SyntaxError: closing parenthesis '}' does not match opening parenthesis '[' (line 2)
  block1: compiles OK
  block2: compiles OK
```

Across scenarios:

```
s3-existing   py-blocks:3 broken:[0] | literal {b}: True  | TF-interp: True  | $BUCKET undef: True
s3-new        py-blocks:3 broken:[0] | literal {b}: True  | TF-interp: True  | $BUCKET undef: True
multisource   py-blocks:3 broken:[0] | literal {b}: True  | TF-interp: True  | $BUCKET undef: True
crossaccount  py-blocks:1 broken:[]  | literal {b}: False | TF-interp: True  | $BUCKET undef: False
kinesis       py-blocks:1 broken:[]  | literal {b}: False | TF-interp: True  | $BUCKET undef: False
sqs           py-blocks:1 broken:[]  | literal {b}: False | TF-interp: False | $BUCKET undef: False
```

Run it: `set -Eeuo pipefail` is on (line 5), so the step-3 command substitution invokes a
Python that won't compile, the substitution fails, and the script aborts **after** creating
the SQS queue and **before** the queue policy, the notification merge and the IAM role. The
customer is left with an orphan queue and no role. Even if it got past that, `$BUCKET` is
unbound under `set -u`, and `perms.json` would carry a literal
`arn:${data.aws_partition.cur.partition}:s3:::…` that IAM rejects.

`bash -n /tmp/gen.sh` **passes** — heredoc bodies are opaque to it — so the app's own
"Validate locally" ladder reports the script as clean. This is the path the SPA tells the user
to take for existing buckets (index.html:780, "the generated CLI script wires it with a
read-merge-write") and the one the README offers Chef/Salt/Octopus shops.
