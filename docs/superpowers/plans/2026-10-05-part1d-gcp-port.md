# Part 1D — Google Cloud Port Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every Google Cloud template is a `templates/gcp/<id>/` folder with a `template.yml`, every check green, in one PR: the 11 deployments in the master, plus the two the public mirror added (billing account, network threats) with the 2026-10-04 review's corrections, the guided setup moved to `tools/gcp-guided-setup/`, diagrams and docs rebuilt from the code, and the GCP half of the old layer retired. Nothing from the mirror's `d9cb33e` is lost or shipped uncorrected.

**Architecture:** Each `deployments/<NN-name>/` moves with `git mv` to `templates/gcp/<id>/`; shared Terraform modules move to `templates/gcp/_modules/<module>/` and every call site's `source = "../../modules/x"` becomes `"../_modules/x"` (module addresses unchanged, so state is unaffected). The proof that a move changed nothing is `terraform validate` plus a normalized-HCL comparison of each root's resources and module calls before and after (only the `source` strings may differ). The four deployments with LOCAL live state keep working: their ignored state and `terraform.tfvars` move with them, and a `terraform plan` in each must report "No changes". Content from the mirror enters only through the gates (ACS field gate for parsers, shellcheck for scripts, the docs-accuracy rules from the review).

**Tech Stack:** Terraform 1.15.8 (`google`/`google-beta` ~> 6.0), tflint 0.64, Python 3.12 `tools/templates`, ShellCheck, the ACS field gate `$HOME/Documents/GitHub/abstract-customer-os/integrations/_ci/check-acs-fields.py`, Abstract `POST /v1/kql/validate` on QA1 (validate-only), draw.io + `drawio_gen.py`.

**Spec:** `docs/superpowers/specs/2026-10-02-consolidation-and-template-standard-design.md` (§1 `gcp/_modules`, `tools/gcp-guided-setup/`; §2 GCP table; §3; §4 GCP checks; §5 — amended in Task 0 to add the mirror's `d9cb33e`).

**Inputs:** GCP inventory (2026-10-05) → `inventory-gcp.md`; the review `report-output/gcp-templates-review-2026-10-04/` (REVIEW.md, ci-mirror-hygiene.md Appendix A, terraform-parsers.md, diagrams-1/2.md, dataflow-docs.md, setup-path.md); the mirror content at `refs/imports/gcp-mirror-d9cb33e` and the hotfix branch merged after it.

## Global Constraints

- One folder per template; id `gcp-<role>-<what>[-<scope>]` from spec §2 verbatim; titles ≤6 words, no "Abstract".
- GCP formats: `terraform`, `script`, `cloud-shell`.
- **Terraform state keys never change.** `backend.tf.example` `prefix` stays exactly (01 `06-bootstrap`, 02-org `01-organization`, 02-folder `02-folder`, 02-project `03-project-pilot`, 03 `05-audit-config`, 04 `04-workspace`, 05 `10-monitoring`, 06 `07-scc-findings`, 07 `11-asset-inventory`, 08 `09-gcs-notifications`, 09 `08-gcs-archive`, new 10 `10-billing-account`, new 11 `11-network-threats`); `remote_state_prefix` default stays `01-organization` in 06, 07, 09. No `module.<name>` label or resource address changes.
- **Local live state is sacred.** `02-audit-logs-organization`, `03-data-access`, `05-health-alerts`, `07-asset-inventory` hold the only copy of live state (backed up 2026-10-05 at `~/abstract-tfstate-backup/2026-10-05/`, mode 0700). Never `git clean -fdx`, never copy state into anything tracked, never run `apply`.
- Generated files never hand-edited (`terraform.tfvars.example`, `README.md`, `WALKTHROUGH.md`, the mirror).
- Abstract facts (binding, from live measurement): the managed GCP Pub/Sub parser drops every non-AuditLog payload; SCC, asset inventory, bucket logs and network logs need a configuration-level parser on THEIR OWN configuration; a configuration-level parser replaces the managed one; Workspace logs come through Abstract's Google Workspace integration (Reports API), not Pub/Sub. ACS has no `event.kind/action/type`, no `related.ip`; `resource` is a list. A KQL rule ships only after `POST /v1/kql/validate` accepts it on QA1.
- Never pull from a subscription Abstract reads (use a throwaway probe subscription); never `set-iam-policy` without get→edit→set with the etag.
- No customer name or real org/project/billing id in anything that publishes.
- Branch `part1d/gcp-port` from `main` after 1C merges; one PR; merge only when every check is green; commits imperative one sentence, **no co-author trailer**; git/terraform/gcloud run with the Bash sandbox off.

## Review Focus

- A root whose resources or module arguments change in the move → the normalized-HCL comparison fails naming the root.
- A `backend.tf.example` prefix or `remote_state_prefix` default that changes → `test_state_keys_unchanged` fails.
- A parser that writes a field ACS does not have → the ACS field gate (wired as a test) fails.
- A doc command that pulls from Abstract's subscription with `--auto-ack`, or runs `set-iam-policy` from a file → `test_no_harmful_commands` fails.
- A diagram arrow with no resource in the code → the diagram review step names it (manual, by eye, against a checklist generated from the Terraform).

---

## Rulings made while writing this plan

1. **00-preflight** (tutorial only, no Terraform) and `scripts/{preflight.sh, abstract-gcp-setup.sh}` + the mirror's `audit-gcp-estate.sh` → `tools/gcp-guided-setup/`. The spec's 11 ids stay. `publish.py` gains a `tools/gcp-guided-setup/` root (`*.sh`, `*.md`) so the guided setup reaches the mirror.
2. **Lockfiles:** keep committed `.terraform.lock.hcl` in each root (reproducible provider selection), regenerated once with Terraform 1.15.8 against registry.terraform.io (today they are split OpenTofu/Terraform); publish allows exactly that dotfile name in GCP template folders; module lockfiles are dropped (inert).
3. **Billing account scope:** add `billing-account` to the schema's scope enum.
4. **`deploy.sh`** per template (standard body): copy `terraform.tfvars.example` to `terraform.tfvars` if missing and stop asking the customer to fill it; else `terraform init` + `plan`, and `apply` only with `--yes`. Satisfies `params.check` (names `terraform.tfvars`). The mirror's `setup-*.sh` become the `scripts/` of their templates only after the hotfixed versions pass shellcheck and fail loudly on error.
5. **Generated `terraform.tfvars.example`** gains comments: each variable's description as a `#` line above it, required ones uncommented with a `<placeholder>`, optional ones commented out with their default. The richer authored examples (02-org, 10, 11) feed `example:` values in `template.yml` so nothing they say is lost.
6. **Deployments 10 and 11** get ids `gcp-source-billing-account-logs` and `gcp-source-network-threat-logs` (amend spec §2 in Task 0). 11 ships with `acknowledge_high_volume = false`, the regional/internal Application Load Balancer log names, an org-scope precondition, a cost section, and `live_test: static` + a README banner: "Abstract's managed GCP parser does not yet store these logs." Its parser is NOT invented here; it needs a captured payload (1E).
7. **Parsers:** `cloud-asset-inventory.yml` ships (its one ACS-gate hit `resource` is the list-append idiom — prove it with a captured sample through the local engine, or fix it); `scc-findings.yml` ships only if it passes the ACS gate after correction, otherwise stays out with the template saying "parser pending"; `workspace-reports.yml` and `gcp-identity-auth.yml` are not ported (the review: harmful/redundant).
8. **Diagrams:** one per template (`diagram.drawio/png/svg/spec.json`) generated from a spec that is itself checked against the template's Terraform (every node names a resource or an external system, every edge a real data path). The review's verdicts decide: REDO 04, 06, 07, 08, 09, 11 and drop the OneUptime diagrams; FIX 01, 02-*, 03, 05, 10. Cross-cutting diagrams (sink scope, log-router boundary, flow) → `docs/public/gcp/`. Generators → `tools/gcp-diagrams/` with the `$HOME/.claude` path replaced by an env/repo-relative path; the stencil catalog stays private (it is the skill's file).
9. **The architecture explorer** is not ported in 1D (the review: wrong content, no publish home); part 2's app owns interactive views.

---

### Task 0: Ledger, spec amendment, inputs, branch

- [ ] Branch `part1d/gcp-port` from `main`. Copy the GCP inventory into the workspace as `inventory-gcp.md`.
- [ ] Amend the spec: §2 GCP table adds `10-billing-account → gcp-source-billing-account-logs` and `11-network-threats → gcp-source-network-threat-logs`; §5 "Brought in" adds `abstract-gcp-templates@d9cb33e (+ hotfix)`; §1 notes `tools/gcp-guided-setup/` is published. One commit.
- [ ] Bring in the mirror's sound Terraform first, in the CURRENT layout (so the move is one diff and nothing is lost even if the port slips): from `refs/imports/gcp-mirror-d9cb33e` + the hotfix commit, take `deployments/10-billing-account/`, `deployments/11-network-threats/` (with the hotfix's cost-guard default), the `modules/log-export` `identity_access` category + precondition, `modules/workspace` scope toggle, `modules/archive` (drop the two unused variables tflint names, or wire them), and delete `modules/log-export/zz.tf`. Gates: fmt, init -backend=false, validate, tflint on all 13 roots + 9 modules. Commit per item.

### Task 1: Tooling for GCP

**Files:** schema (scope `billing-account`), `model.py` (LEGACY_DIRS keeps `("gcp","terraform")` until Task 6), `scaffold.py` (`--tf <folder>`: variables via `params.from_tf`, outputs via `tf_outputs`, `sensitive` → securestring/secret, `validation` messages → description notes, default → default; GCP scope map Organization/Folder/Project/billing account), `generate.py` (Ruling 5), `publish.py` (Ruling 1 root, Ruling 2 lockfile exception, `docs/public/gcp/` already allowed), `lint.py` (nothing new — confirm `_terraform_copy` resolves `../_modules`), new tests: `test_state_keys_unchanged` (reads every `backend.tf.example` and `remote_state_prefix` default and compares to the table in Global Constraints), `test_no_harmful_commands` (greps every published `.md`/`.sh` under `templates/gcp` and `tools/gcp-guided-setup` for `subscriptions pull` with `--auto-ack` against a name that is not a probe, and `set-iam-policy` without `get-iam-policy` in the same block), the ACS field gate as a test over every declared `abstract.parser`, and `test_hcl_moved_unchanged` (normalized HCL of each root before/after, only `source` may differ — baseline captured in Task 2).

### Task 2: Baseline and the move

- [ ] Capture the baseline: for every root and module at the Task 0 head, the normalized HCL (resources, data, module blocks with arguments, variables, outputs) as JSON under `internal/migration/gcp-baseline/`.
- [ ] `git mv templates/gcp/terraform/modules/<m> templates/gcp/_modules/<m>` for all 9; then per deployment `git mv templates/gcp/terraform/deployments/<NN> templates/gcp/<id>` (table below) and change only `source` strings to `../_modules/<m>`.
- [ ] Move the LOCAL state for the four live roots: `mv` (not git) `terraform.tfstate`, `terraform.tfstate.backup`, `terraform.tfvars` from the old folder into the new one; confirm `git status` shows them ignored; then in each, with the user's gcloud credentials: `terraform init` (local backend) and `terraform plan -input=false` → must print "No changes". If credentials are unavailable to the session, STOP this sub-step and ask the user to run the four plans (print the exact commands); never `apply`.
- [ ] `test_hcl_moved_unchanged` green; fmt/init/validate/tflint green on all 13 + 9.

| Old folder | New id | Role / scope | Title (catalog) |
|---|---|---|---|
| 01-logging-project | gcp-foundation-logging-project | foundation / project | Logging project |
| 03-data-access | gcp-foundation-data-access-audit-logs | foundation / organization | Data Access audit logging |
| 02-audit-logs-organization | gcp-source-audit-logs-organization | source / organization | Audit logs, whole organization |
| 02-audit-logs-folder | gcp-source-audit-logs-folder | source / folder | Audit logs, one folder |
| 02-audit-logs-project | gcp-source-audit-logs-project | source / project | Audit logs, one project |
| 04-workspace | gcp-source-google-workspace-logs | source / project | Google Workspace logs |
| 06-scc-findings | gcp-source-security-command-center-findings | source / organization | Security Command Center findings |
| 07-asset-inventory | gcp-source-asset-and-iam-changes | source / organization | Asset and IAM changes |
| 08-bucket-logs | gcp-source-cloud-storage-bucket-logs | source / project | Logs in a Cloud Storage bucket |
| 05-health-alerts | gcp-monitoring-pipeline-health-alerts | monitoring / project | Pipeline health alerts |
| 09-log-archive | gcp-archive-log-bucket | archive / organization | Log archive bucket |
| 10-billing-account | gcp-source-billing-account-logs | source / billing-account | Billing account audit logs |
| 11-network-threats | gcp-source-network-threat-logs | source / organization | Network threat logs |

### Task 3: template.yml, deploy.sh, TUTORIAL for each of the 13

Per template: scaffold `--tf`, curate (permissions from the catalog entry and the review's PERMISSIONS corrections; `creates`; `never_touches` authored for the 7 that lack it; `prerequisites` incl. the Cloud Asset billing-project service agent and `roles/cloudasset.owner` for 07; `abstract: {integration: google_cloud_pub_sub}` (or `gcp_cloud_storage_pubsub_notifications` for 08), `parser:` per Ruling 7, `parameters_from_outputs` only where known); `deploy.sh` per Ruling 4; TUTORIAL.md: keep the content, fix every `../../` link for the new depth (brand → `../../../docs/public/brand/…` or the mirror path; docs → `docs/public/gcp/`), every `cd deployments/...` → the new id, keep "Sign in first" with both auth commands (add the missing second one to preflight's tutorial in tools/), apply the review's corrections that touch that template (resource names from the Terraform defaults, real variable names, probe-subscription verification, no invalid gcloud commands). Generate; validate; lint; commit per template.

### Task 4: Docs, parsers, scripts, guided setup

- [ ] `templates/gcp/terraform/docs/*.md` → `docs/public/gcp/` and the mirror's new docs (DATAFLOW reference, TROUBLESHOOTING, IDENTITY) only after applying `dataflow-docs.md` §D top-10 corrections and removing every unvalidated KQL/BigQuery rule; invented terms out (OneUptime, "ASTRO Threat Engine", ECS/OCSF, unsourced SLA/eps columns); VERIFIED.md updated for 10/11 with the honest status.
- [ ] Parsers per Ruling 7 into their template folders (`parsers/<name>.yml`, declared in `abstract.parser`).
- [ ] `tools/gcp-guided-setup/`: `abstract-gcp-setup.sh` (ROOT resolution to the new template paths; step 8's health-alerts path; `DA_SERVICES` change only with its cost note), `preflight.sh` (its "proceed with deployments/02-…" line → the new id), the preflight TUTORIAL, `audit-gcp-estate.sh` (hotfixed, shellcheck clean); `app/catalog/guides.yml` `ship` paths updated; `WALKTHROUGH.md` regenerated, and every step the review found broken (missing tfvars examples, skipped guided steps, only one subscription connected) fixed in its source.
- [ ] `tests/{guards.sh, check-buttons.sh, check-tutorials.py, check-leaks.sh}` from the mirror move into the master's tooling as pytest or CI steps, fixed per the review (check-buttons must fail on `cloudshell_git_branch=master`; guards must not pass when plan cannot run; leak check fails closed).

### Task 5: Diagrams

- [ ] Port the generators to `tools/gcp-diagrams/` (Ruling 8). For each template, generate the spec FROM a checklist derived from its Terraform (resources, IAM bindings, the Abstract pull with the reader service account + key) and render; LOOK at each PNG at README width (≥ 14 px effective text; no edge through a label; brand: background #060608, official logo, GCP stencils from the verified catalog, Abstract shown as one "Abstract — GCP Pub/Sub source (+ parser)" box, no unsourced numbers). Diagram review checklist recorded per template in the report.
- [ ] Cross-cutting diagrams into `docs/public/gcp/`; drop duplicates and the `images/diagrams/` copy; one directory only.

### Task 6: Retire the old GCP layer, CI green, PR

- [ ] Delete the 11 GCP catalog entries; `export/build-public.sh --cloud gcp` → message + exit 0; `gen_public_readmes.py` / `gen_walkthrough.py` / `build_catalog.py` (DOC_GLOBS, CLOUD_COUNTS) / `deploy.py` / `generators/gen_site.py` updated so the frozen app still builds and its tests pass (e2e fixture paths that name `deployments/02-audit-logs-organization/terraform.tfvars` repointed); `gate.yml` `iac` job's GCP terraform loop removed (it would silently pass on nothing — templates.yml owns GCP), the guided-script lint step repointed to `tools/gcp-guided-setup/`; `LEGACY_DIRS` empty for gcp (the old `templates/gcp/terraform` folder must be gone, apart from nothing — confirm no ignored files remain there after the Task 2 state move); `templates/gcp/README.md` and the stale `templates/gcp/deploy-abstract-gcp.sh` removed.
- [ ] Gates: `validate` all templates valid; `generate --check` 0 stale; `lint` clean; `publish` builds, every link resolves, content gates clean; pytest green; push; PR "Part 1D: Google Cloud port"; `gh pr checks --watch`; merge only when every check passes.

## Self-review notes

- Every row of spec §2's GCP table has a template; 10/11 added by amendment.
- §4 GCP checks: fmt/validate/tflint per template ✓ (lint), plus state-key and moved-HCL tests the spec implies.
- The mirror's d9cb33e: every path in ci-mirror-hygiene.md Appendix A has a disposition here (keep → Tasks 0/3/4/5; junk/duplicate/editor config/explorer → not ported; generators → tools/).
- Not here: live canaries (1E), the new public mirror and archiving (1E), GCP parsers needing captured payloads (1E).
