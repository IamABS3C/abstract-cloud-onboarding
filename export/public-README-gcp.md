# Abstract Security — Google Cloud Templates

Terraform to route Google Cloud telemetry into Abstract Security: an aggregated
organization sink into Pub/Sub, Workspace identity logs, Data Access audit configuration,
Security Command Center findings, GCS archive and notifications, asset inventory, and
pipeline monitoring.

Twelve deployment roots, nine reusable modules, each with a guided Cloud Shell tutorial.

---

## The GCP fact that makes scoping easy

Almost everything in Google Cloud is a Cloud Logging entry, and **every entry can be
routed.** One aggregated sink with `--include-children` carries GKE audit, VPC flow,
firewall, BigQuery, IAM and the rest for the whole organization.

The question is never *can we get it* — only *which filter, and what does it cost.* And
because the sink binds to the organization by containment, **projects created later are
included automatically**, with nothing to go stale.

## There is no "Deploy to GCP" button

Google has no portal-deploy equivalent to Azure's. **Open in Cloud Shell is the closest
thing**, and it is arguably better here: it opens a real terminal, already authenticated as
you, with a step-by-step tutorial rendered in a pane beside it.

Every deployment below has one.

| # | Deployment | What it does | Open |
|---|---|---|---|
| 00 | Assessment | Read-only preflight: what you hold, what is missing, what already exists | [Cloud Shell](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_workspace=templates/gcp/terraform/deployments/00-assessment&cloudshell_tutorial=TUTORIAL.md) |
| 01 | Organization | The aggregated org sink → Pub/Sub. **The main event** | [Cloud Shell](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_workspace=templates/gcp/terraform/deployments/01-organization&cloudshell_tutorial=TUTORIAL.md) |
| 02 | Folder | Same, scoped to one folder | [Cloud Shell](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_workspace=templates/gcp/terraform/deployments/02-folder&cloudshell_tutorial=TUTORIAL.md) |
| 03 | Project pilot | One project, for proving the path before going wide | [Cloud Shell](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_workspace=templates/gcp/terraform/deployments/03-project-pilot&cloudshell_tutorial=TUTORIAL.md) |
| 04 | Workspace | Google Workspace identity logs — a **separate pipeline**, see below | [Cloud Shell](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_workspace=templates/gcp/terraform/deployments/04-workspace&cloudshell_tutorial=TUTORIAL.md) |
| 05 | Audit config | Turns Data Access logging **on**. Read the two-switch note below | [Cloud Shell](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_workspace=templates/gcp/terraform/deployments/05-audit-config&cloudshell_tutorial=TUTORIAL.md) |
| 06 | Bootstrap | Creates the logging project, service accounts and permissions | [Cloud Shell](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_workspace=templates/gcp/terraform/deployments/06-bootstrap&cloudshell_tutorial=TUTORIAL.md) |
| 07 | SCC findings | Security Command Center → Pub/Sub (needs Premium/Enterprise) | [Cloud Shell](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_workspace=templates/gcp/terraform/deployments/07-scc-findings&cloudshell_tutorial=TUTORIAL.md) |
| 08 | GCS archive | Long-term retention bucket, optionally WORM-locked | [Cloud Shell](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_workspace=templates/gcp/terraform/deployments/08-gcs-archive&cloudshell_tutorial=TUTORIAL.md) |
| 09 | GCS notifications | Logs already in a bucket → Pub/Sub object notifications | [Cloud Shell](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_workspace=templates/gcp/terraform/deployments/09-gcs-notifications&cloudshell_tutorial=TUTORIAL.md) |
| 10 | Monitoring | Alerts for the failures that are otherwise silent | [Cloud Shell](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_workspace=templates/gcp/terraform/deployments/10-monitoring&cloudshell_tutorial=TUTORIAL.md) |
| 11 | Asset inventory | Cloud Asset Inventory org feed — IAM policy **diffs**, not API calls | [Cloud Shell](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_workspace=templates/gcp/terraform/deployments/11-asset-inventory&cloudshell_tutorial=TUTORIAL.md) |

**Start with 00-assessment.** It is read-only and tells you whether the person running it
holds `roles/logging.configWriter` at organization scope — which is the single question
that decides whether this takes thirty minutes or three weeks.

## Or run it locally

```bash
git clone https://github.com/IamABS3C/abstract-gcp-templates
cd abstract-gcp-templates/templates/gcp/terraform/deployments/01-organization
cp terraform.tfvars.example terraform.tfvars   # edit it
terraform init && terraform plan
```

Infrastructure Manager is also supported — see
`templates/gcp/terraform/docs/DEPLOY-INFRA-MANAGER.md`. Note it runs Terraform on Cloud
Build and therefore **requires an open billing account**, while the Cloud Shell path does
not.

---

## Three things that cost people days

**Data Access logging needs two switches, and one alone does nothing.** Enabling it in the
IAM audit config makes the log *generated*. It does not make it *routed* — the sink filter
must include it too. Flip only the filter and it matches nothing, with no error. Keep the
service lists identical on both sides.

**A sink is not live when Terraform returns.** Routing is evaluated at write time, so
events written during the propagation window are never routed and cannot be recovered.
Measured: events at ~30 s and ~2 min after `CreateSink` were **never delivered**; ~3 min
arrived normally. Wait five minutes, then fire a *fresh* event. This is the most likely
reason someone concludes a working pipeline is broken.

**A sink whose writer identity lacks `roles/pubsub.publisher` reports healthy and publishes
nothing.** It is the single most common GCP onboarding failure, and it is completely
silent. `00-assessment` checks for it.

## Workspace identity logs are a different pipeline

A customer asking for "GCP identity logs" almost always means **Workspace sign-ins**. Those
come from the Admin SDK Reports API — a poll, with domain-wide delegation — and they never
touch Cloud Logging. No sink filter at any scope will produce them. See `04-workspace` and
`corpus/gcp/`.

---

## Layout

```text
templates/gcp/terraform/
  deployments/     12 roots, each with README + TUTORIAL + backend example
  modules/         9 reusable modules
  docs/            architecture, filters, permissions, VPC-SC, verification status
  diagrams/        architecture diagrams
  scripts/         preflight assessment
  tests/           guard tests, button and tutorial checks
corpus/gcp/        when and why to use each path
```

## Provenance

Every artifact declares how well it is evidenced — `deployed`, `planned`, `validated`,
`schema-reviewed`, or `cited`. What has actually been executed against a live organization,
and what has not, is recorded in `templates/gcp/terraform/docs/VERIFIED.md`. Read it before
quoting anything as proven.

Licensed under Apache 2.0.
