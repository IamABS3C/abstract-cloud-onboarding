# Abstract AWS Launchpad

One portable app that splits AWS log-source onboarding cleanly between **the team
with AWS access** and **the team with the Abstract tenant** — and makes both sides
feel like mission control.

## Run it

### macOS / Linux

```bash
python3 launchpad.py                        # full app, from this folder
python3 dist/abstract-launchpad.pyz         # single-file portable build
python3 dist/abstract-launchpad.pyz --light # the linear 8-step Light flow
```

### Windows

Use the `py` launcher. There is no `python3` executable on Windows:
python.org installs `python.exe`, and Windows 10/11 ship `python.exe`/`python3.exe`
aliases that open the Microsoft Store instead of running anything.

```bat
py -3 launchpad.py
py -3 dist\abstract-launchpad.pyz --light
```

**No Python at all?** Ship `dist/Abstract-AWS-Launchpad-Windows.zip` — it carries
the official PSF-signed python.org embeddable runtime (pinned + SHA-256-verified at
build time), installs nothing, and starts with a double-click on
`Start Launchpad.cmd`. Tested in CI on a real Windows Server runner. For machines
that do have Python, `dist/Abstract-AWS-Launchpad-Light.zip` (or the loose
`dist/share/` folder) is the same Light flow with double-click launchers for
macOS and Windows. Both zips ship a `.sha256` sidecar for allowlisting.

Opens `http://127.0.0.1:8321` in your browser (`--native` uses a pywebview window
if installed, `--no-open` for headless). **Zero dependencies** — stdlib only,
Python 3.8+, macOS/Linux/Windows. No MCP, no SDKs: its job is to create, update,
and troubleshoot Abstract AWS integrations via the platform API, in a way a
customer can run without batting an eye.

The generated `abstract-onboard.sh` is a bash script that also uses `python3`
internally: on Windows run it in **AWS CloudShell** (bash, python3 and the aws CLI
preinstalled) or WSL — plain Git Bash has no python3. CloudFormation is the
Windows-native path. Everything else the app produces is platform-neutral, and the
in-app "Validate locally" ladder skips any tool that isn't installed rather than
failing.

## Why it exists

Role-based onboarding assumes **one person** holds both AWS deploy rights and the
Abstract tenant. When they're different people — the normal case — the UI flow
regenerates the External ID and every derived field on each pass, so the AWS side
and the platform side can never agree. The API bypasses that: Security mints the
External ID, DevOps bakes it into the role trust policy, and the *same* value goes
into `parameters.external_id`. That one move makes a clean two-lane split possible.

```text
SECURITY (no AWS)          DEVOPS (no Abstract)           SECURITY (no AWS)
─────────────────          ────────────────────           ─────────────────
Phase 0: connect →         import trust pack →            import deployment record →
fetch per-tenant           choose architecture            pick the integration →
Abstract AWS acct +        (direct/SNS/EventBridge,       VALIDATE (platform does a
mint External ID →         DLQ, filters, KMS) →           real cross-account
export TRUST PACK          generate CloudFormation or     AssumeRole) → CREATE
                           CLI script with the values     (tenant confirm gate) →
                           baked in → deploy →            verify events flowing →
                           paste outputs → export         revoke key, done
                           DEPLOYMENT RECORD
```

The **baton pass** (trust pack → deployment record) is the product: versioned,
validated JSON contracts, so nobody retypes an ARN and the External ID never gets
regenerated mid-flight.

## What's inside

| Path | What |
|---|---|
| `launchpad.py` | server + template engine + Abstract API client + validators + copilot proxy (stdlib only) |
| `static/index.html` | the full SPA — intent-driven Home (Onboard / Diagnose / Templates / Reference), DevOps + Security lanes, Architecture Advisor, Settings |
| `static/index-light.html` | the Light build — one page, eight numbered steps (what `--light` and the Windows package serve) |
| `data/architecture-advisor.json` | routing patterns, decision tree, gotchas (incl. at-least-once delivery), DLQ/KMS/filtering/quota guidance |
| `data/api-contract.json` | provenance-tagged API contract (endpoints, template families, handoff schema) |
| `data/scenarios.json` | the 43-scenario contract the generators, diagrams and reference tab share |
| `data/integration-truth.json` | the 28-integration catalog snapshot (synced from the live platform) |
| `data/runbooks/*.json` | deep-dive runbooks (CloudTrail → SNS → SQS with a customer-managed CMK, API-only setup) — surfaced behind a feature flag, shipped off by default |
| `templates_tf/` | validated multi-source Terraform module (`routing_mode = direct\|sns\|eventbridge`, DLQ+alarm per source, overlap guard, plan-mode tests) — repo-only, not embedded in the .pyz |
| `bin/` | the gate: `verify.sh`, `test_journeys.py` (assertion floor), `gen_cfn_samples.py`, `build_scenarios.py`, `build_guide.py`, `capture_screenshots.py` |
| `build/` | Windows no-Python package build (`build-windows-nopython.sh`, launcher + Read Me + runtime check), Light zip build (`build-light.sh`), Wine exe build |
| `dist/guide/` | the text guide and the illustrated (screenshot) guide, HTML + PDF |
| `dist/share/` | the customer-shareable Light folder: pyz + double-click launchers + README + both guide PDFs |
| `make_portable.py` | builds `dist/abstract-launchpad.pyz` (reproducible; leak-gates customer identifiers out of every build) |

**Extending it needs no code change** — edit or add `data/*.json`, then re-run
`make_portable.py`.

## Generators

Every format is offered in the full app: **CloudFormation**, the **AWS CLI script**,
**Terraform** (role-only, or instantiating the shipped module), **Ansible**
(amazon.aws + community.aws), **GitHub Actions** (OIDC, no stored keys, cfn-lint
job, environment-gated deploy), and **plain IAM role JSON** (trust + permission
policies + README — what a security-review process actually approves). Pick one in
"Just give me the IAM templates" or in the Reference template library. The Light
build (`--light`, and the hosted instance) offers CloudFormation and the CLI script
only.

- Template **scopes**: combined (infra + role), infrastructure-only, role-only —
  for shops where different teams own the queue and the role.
- **Routing**: direct S3→SQS, SNS fan-out (single- and multi-source), EventBridge.
  The CLI/Ansible paths are direct-only by design and say so; SNS/EventBridge
  bucket attachment ships as explicit manual steps (a raw
  `put-bucket-notification-configuration` REPLACES every existing rule — the
  read-merge-write in the CLI script exists because of that).
- **Multi-source**: one queue per source, per-prefix-scoped role, overlap guard
  implementing S3's real rule (conflict requires both prefix AND suffix overlap).
- **Official quick-create link** — the Security lane can fetch Abstract's hosted
  console launch URL for the zero-typing path.
- Chef / Salt / Octopus: drive the CLI script or the CFN template from your
  runbook — same resources, deliberately no bespoke generators.

## Validate before you deploy

`Validate locally` runs whatever's installed against the generated artifact:
`cfn-lint`, `aws cloudformation validate-template` (skipped without credentials —
an auth failure there is a false negative, not a template problem), `terraform
validate` + `fmt`, `bash -n`, plus a CFN-tag-aware YAML parse.

## Copilot (optional, bring your own key)

Press ⌘J. Pick a provider — free tiers (Google AI Studio, Groq, Cerebras), paid
(Anthropic, OpenAI, Mistral, Together, OpenRouter), or a **local model** (Ollama,
LM Studio, llama.cpp) where nothing leaves the machine. Hosted providers get a
consent dialog showing exactly what would be sent, with a redaction mode that
strips ARNs, account IDs and the External ID. It sees the screen you're on plus
the file in front of you. Keys live in the browser tab's memory only — never
written to disk, never logged, gone on reload.

## Hard-won facts baked in

- The Abstract-managed AWS account is **per-tenant** — fetched live, never a constant.
- `validate` = real `sts:AssumeRole` proof; it does **not** prove the S3→SQS
  notification exists ("validated but zero events" is real → `notification_attached`).
- Create re-runs that same check and **creates nothing** on failure — the role
  must exist (and IAM propagation settle, ~60s) before the Security lane runs.
- One Abstract configuration == one SQS queue (`sqs_url` is the only selector;
  SQS is competing-consumer — two readers get a random split forever).
- `dataformat`: `json | nd | parquet | conj` — **no csv** (transform upstream).
- Create/validate are **multipart form**; PATCH always requires `active`; delete
  is v1-only and needs `vendor_account_id` as a query param.
- Integrations search is `GET /v1/integrations/?name=…` — there is no `/search` path.
- Prefix overlap is rejected only when **both** prefix AND suffix collide.
- Ingestion is **at-least-once in every routing mode** — an event count a few
  percent above the object count is normal, not a parser bug.
- CMK: the role needs `kms:Decrypt` (loud failure) **and** the producer service
  principal needs `kms:GenerateDataKey*`+`Decrypt` in the **key policy** (silent
  failure, before the queue, invisible to DLQ alarms).
- S3 notifications are **not retroactive** — history already in the bucket will
  not be ingested.
- API keys have no scopes — short-expiry mint, revoke after onboarding (the
  Settings page has a one-click revoke for the key it minted).

## Security posture

### Hosted mode never takes an Abstract API key

A hosted Launchpad (`LAUNCHPAD_EXPORT_ONLY=1`, which both `docker-compose.yml` and
`deploy/apprunner-deploy.sh` set, **or any non-loopback `LAUNCHPAD_BIND`**) refuses
`/api/abstract/request` with HTTP 403 (`kind: api_proxy_refused`) before it reads the
request body, and `/api/bootstrap` reports `apiProxy: false`. Both pages then hide
the API key field: Connect, Fetch, Validate, Create and Diagnose run only in the
local tool (`python3 tools/launchpad/launchpad.py`). In hosted mode you generate the
External ID in the page, type the Abstract AWS account in, download the templates,
and create the integration in the Abstract console with the values the page shows.
There is no override: running the local tool is the way to use the API steps.

### Local mode

- Binds `127.0.0.1` only; every `/api` call requires a per-run session token
  injected into the page (cross-origin calls get 403 — verified). Host-header
  check on the page and the API (DNS-rebinding defense).
- The Abstract API key and any copilot key live in the browser tab's memory,
  passed per request, **never written to disk, never logged**. AWS actions use
  *your* local CLI credentials; the Launchpad never holds AWS keys.
- Asset path traversal blocked; Abstract actions are a fixed whitelist (no open
  proxy); mutating create/update paths refuse empty selector fields.
- Exports contain no secrets beyond the External ID (an anti-confused-deputy
  nonce, deliberately visible; the deployment record is labeled semi-sensitive).
- Every `make_portable.py` build runs a **leak gate** that fails the build if any
  customer identifier reaches the payload.

## Verified

- `bash bin/verify.sh` is the gate: 23 generated CFN templates pass **cfn-lint**,
  generated HCL passes `fmt -check` + `validate` for 8 scenarios (tofu), 43
  scenarios validate against the contract, the full HTTP suite (page, token
  guard, content packs, all generator kinds, validator ladder, handoff
  validation, traversal block, action whitelist, copilot key guard) passes in
  **both** folder mode and the `.pyz` run from a neutral directory, and the
  journey suite runs end-to-end behind an assertion floor (a suite that silently
  shrinks fails instead of printing a green tick).
- **Live-verified against a real tenant** (2026-07-29/30): real role, real
  AssumeRole validate, real events ingested — see `TROUBLESHOOTING.md`.
- The **Windows package runs in CI on a real Windows Server runner**: the zip a
  customer receives is extracted, launched via `Start Launchpad.cmd`, and must
  serve and exercise the app (`.github/workflows/test-windows-package.yml`).

---

*Internal (not for customer handoff): expert-panel working docs live in `panel/`;
build lessons in `$HOME/.claude/skills/abstract-integrations-grandmaster/history/lessons-learned.md`;
workflow in `$HOME/.claude/workflows/aws-onboarding-launchpad.js`.*
