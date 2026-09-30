<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/abstract-logo-white.svg">
  <img alt="Abstract Security" src="brand/abstract-logo-black.svg" width="260">
</picture>

# GCP log export

**Every GCP audit log — from every project, current and future — into Abstract Security,
from one deployment at organization scope.**

[Quick start](#quick-start) · [Scenarios](#choose-a-scenario) · [How it works](#how-it-works) · [Docs](#documentation)

![How it flows](diagrams/flow-animated.svg)

</div>

<div align="center">

[![gate](https://github.com/IamABS3C/abstract-gcp-templates/actions/workflows/gate.yml/badge.svg)](https://github.com/IamABS3C/abstract-gcp-templates/actions/workflows/gate.yml)
[![License](https://img.shields.io/badge/license-Apache%202.0-FF216B)](LICENSE)
[![Verified](https://img.shields.io/badge/core%20path-deployed%20%26%20verified-01e69d)](docs/VERIFIED.md)

</div>

> **What is actually proven:** `02-audit-logs-organization`, `03-data-access` and `05-health-alerts` have
> been **applied to a live GCP organization** and verified — real audit events pulled end to
> end. Everything else validates but has not been run. The honest split, including what a
> live run found that no amount of local checking would have, is in
> **[docs/VERIFIED.md](docs/VERIFIED.md)**.

---

## Quick start

**Three steps. Everything else is optional.**

<table>
<tr>
<td width="34%" valign="top">

### 1 · Assess

Read-only. Tells you whether you can deploy, and what is missing.

<a href="https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_git_branch=main&cloudshell_workspace=templates/gcp/terraform/deployments/00-preflight&cloudshell_tutorial=TUTORIAL.md"><img alt="Open in Cloud Shell" src="https://gstatic.com/cloudssh/images/open-btn.svg" height="24"></a>

</td>
<td width="33%" valign="top">

### 2 · Deploy

One sink. Every project, current **and future**.

<a href="https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_git_branch=main&cloudshell_workspace=templates/gcp/terraform/deployments/02-audit-logs-organization&cloudshell_tutorial=TUTORIAL.md"><img alt="Open in Cloud Shell" src="https://gstatic.com/cloudssh/images/open-btn.svg" height="24"></a>

</td>
<td width="33%" valign="top">

### 3 · Alert

Every failure here is silent by default.

<a href="https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_git_branch=main&cloudshell_workspace=templates/gcp/terraform/deployments/05-health-alerts&cloudshell_tutorial=TUTORIAL.md"><img alt="Open in Cloud Shell" src="https://gstatic.com/cloudssh/images/open-btn.svg" height="24"></a>

</td>
</tr>
</table>

Each button opens Cloud Shell already signed in, clones this repo, and runs a guided
walkthrough beside a live terminal. Nothing installs locally. Every step is plan-first.

---

## Add more later

You do not need any of these on day one. Come back when the question comes up.

| If you need to… | Deploy |
|---|---|
| Collect **who signed in** to Google Workspace | [Workspace identity](deployments/04-workspace/) |
| Collect **Security Command Center** findings | [Security Command Center findings](deployments/06-scc-findings/) |
| Collect **resource and IAM-policy diffs** | [Asset and IAM changes](deployments/07-asset-inventory/) |
| Collect logs **already sitting in a bucket** | [Logs in a Cloud Storage bucket](deployments/08-bucket-logs/) |
| Turn on **Data Access** audit logging | [Data Access audit logging](deployments/03-data-access/) |
| Keep a **cold archive** for replay | [Log archive bucket](deployments/09-log-archive/) |
| Bind at a **folder** instead of the org | [Audit logs, one folder](deployments/02-audit-logs-folder/) |
| Run a **single-project pilot** first | [Audit logs, one project](deployments/02-audit-logs-project/) |
| **Create** the logging project | [Logging project](deployments/01-logging-project/) |

Every one has its own Cloud Shell button in its README — follow the link.

---

## How it works

<details open>
<summary><b>One sink, not seventy</b></summary>

![Sink scope](diagrams/01-sink-scope.png)

An **aggregated sink** routes log entries originating anywhere in its container. Scope is
defined by **containment, not by a list** — so a project created next year is in scope the
moment it exists. Nothing deploys into it. It needs no identity, no grant, no agent.

That is why this is one deployment rather than a per-project automation, and why it does
not change shape at 70 projects or 700.

Note **Project C**: bind at ② and you silently miss it. Bind at ① and you never think
about it again.

</details>

<details>
<summary><b>What a sink can never carry</b></summary>

![Log Router boundary](diagrams/03-log-router-boundary.png)

Widening the filter for the right-hand column collects **nothing**, forever. Each needs its
own mechanism — which is why they are separate deployments rather than flags.

</details>

<details>
<summary><b>Workspace and Cloud Identity</b></summary>

![Workspace identity](diagrams/02-workspace-identity.png)

> A customer asking for **"GCP identity logs"** almost always means **Workspace sign-ins**.
> GCP console and gcloud logins *do* appear in `admin_activity`. Workspace user auth does
> not, and no filter will ever produce it. Settle which they mean on the first call.

Terraform creates the delegated service account and prints the exact client ID and scopes.
It **cannot** grant domain-wide delegation — that is a Workspace **super admin** action,
with no API and no provider. A GCP Owner cannot do it.

Full detail: [docs/WORKSPACE.md](docs/WORKSPACE.md)

</details>

---

## Documentation

| | |
|---|---|
| [**Configuring Abstract**](docs/ABSTRACT-INTEGRATION.md) | Every field for every integration, and what to check before blaming it |
| [**Setting up from nothing**](docs/SETUP.md) | Scope choice · creating the project · billing · quota · every permission |
| [**Architecture & design**](docs/ARCHITECTURE.md) | Which scope · one logging project or several · limits · regions · VPC-SC |
| [**Filters**](docs/FILTERS.md) | Every category · inclusion and exclusion · Data Access · what each costs |
| [**Permissions**](docs/PERMISSIONS.md) | Every grant at every scope · org policies that block you · key handling |
| [**Google Workspace**](docs/WORKSPACE.md) | All 23 applications · domain-wide delegation · the identity-logs trap |
| [**Cloud Shell button**](docs/DEPLOY-CLOUD-SHELL.md) | What it does · how to add one |
| [**Infrastructure Manager**](docs/DEPLOY-INFRA-MANAGER.md) | Full runbook · the list-variable constraint |
| [**Scripts & preflight**](docs/SCRIPTS.md) | Every flag · every check · testing without GCP |
| [**VPC Service Controls**](docs/VPC-SC.md) | Ingress rules · dry-run first · the opaque 403 |
| [**What is actually verified**](docs/VERIFIED.md) | Deployed vs validated vs blocked — and the behaviours only a live run found |

---

## Repository layout

```
modules/            reusable building blocks
  log-export/         topic + subscription + sink (4 scopes) + the log catalog
  workspace/          delegated SA + the Admin-console values
  scc/                Security Command Center NotificationConfig
  gcs-notifications/  objects already in a bucket
  archive/            second sink to GCS, for cold storage and replay
  audit-config/       Data Access at org / folder / project
  monitoring/         alert policies for the silent failures
  bootstrap/          create the logging project, enable APIs

deployments/        one root per scenario, one button each
scripts/            preflight.sh (read-only) · deploy-abstract-gcp.sh
tests/              guards.sh — every guard must reject what it claims to
docs/               the references above
diagrams/           .png to read, .drawio to edit at diagrams.net
```

> **Deployed from an older copy?** The deployment folders were renamed in the order you set them up
> (`01-organization` is now `02-audit-logs-organization`; the full list is in `docs/NAMING.md` at the root of the repository).
> Before running `plan` in a renamed folder, move your `backend.tf`, `terraform.tfvars`,
> `.terraform/` and any local `terraform.tfstate` across from the old folder. The state keys in
> `backend.tf.example` keep the old names, so remote state is found as before.

<details>
<summary><b>Terraform, the script, or Infrastructure Manager?</b></summary>

| Use | When |
|---|---|
| **Cloud Shell button** | Default. Guided, nothing to install, runs in the customer's own project |
| **Terraform / OpenTofu** | You already run IaC and want plan and state in your own CI |
| **Infrastructure Manager** | You want Google to hold the state. Pin `--git-source-ref` to a **tag** |
| **`scripts/deploy-abstract-gcp.sh`** | The customer has no IaC practice at all. Dry-run by default |
| **`scripts/preflight.sh`** | **Always, first.** Read-only |

State: every root ships `backend.tf.example`. Configure it **before** your first apply —
the Open in Cloud Shell buttons start a temporary session, and an organization-scoped
sink's state would be deleted with it when the session ends.

</details>

---

<details>
<summary><b>Two silent failures worth knowing before you hit them</b></summary>

**A filter referencing `data_access` matches nothing** until Data Access audit logging is
enabled. It is off by default, and zero events reads exactly like a broken sink.
`preflight.sh` tells you which state you are in.

**A Pub/Sub subscription is deleted after 31 days idle** on the default expiry, so a quiet
pilot silently kills the feed a month in. Everything here sets expiry to never.

</details>


---

<div align="center">
<sub>
<a href="LICENSE">Apache 2.0</a> ·
<a href="SECURITY.md">Security</a> ·
<a href="CONTRIBUTING.md">Contributing</a> ·
<a href="docs/VERIFIED.md">What is verified</a>
<br><br>
Diagrams are editable — open the <code>.drawio</code> files at <a href="https://app.diagrams.net">diagrams.net</a>.
</sub>
</div>
