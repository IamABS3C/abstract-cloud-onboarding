# Part 1 — Consolidation and the template standard

Date: 2026-10-02. Status: draft for review. Owner: Matt Herbert.

This is part 1 of four. It sets the template standard and brings every cloud template, and the
AWS Launchpad, into this repository. Parts 2–4 each get their own spec and plan (see the end).

## Why

Templates are spread across eight places, the formats are uneven (7 of 8 AWS templates are
CloudFormation only, all 11 GCP templates are Terraform only, 3 of 13 Azure templates have no
portal form), names do not say exactly what a template does, and four generated mirror
repositories drift from the master. Most of the week of 2026-09-29's breakage came from the
export/sync step and from links that only a live click could test. The goal is one place to
edit, one standard for every template on every cloud, and adding, changing or removing a
template being a one-folder change.

## Decisions (agreed 2026-10-02)

| Question | Decision |
|---|---|
| Who uses it | Staff and customers, with different views (part 2) |
| Repository shape | `abstract-cloud-onboarding` is private and the only place anyone edits; CI publishes **one** public mirror, `abstract-cloud-templates` |
| Formats | Each cloud's native formats for every template; Terraform for AWS/Azure only on request, per template |
| Hosting | Stays on AWS (Amplify, Cognito, Lambda, S3) |
| Building | One dev container (`.devcontainer/`) used by DevPod, Codespaces, Claude cloud environments and CI |
| Old links | Break once at cutover; archived public repos keep serving the old files read-only |
| Live testing | Canary set per cloud, deployed and torn down in the test accounts |
| Order | Azure, then AWS, then GCP |
| Current app | Stays live, frozen on release `fbe01ae`, until part 2 replaces it |

## 1. Layout: one folder per template

```
templates/
  azure/
    _modules/<snippet>.bicep
    <template-id>/
      template.yml              authored: the record (see section 3)
      main.bicep                authored
      azuredeploy.json          generated from main.bicep
      createUiDefinition.json   authored, checked against template.yml parameters
      parameters.example.json   generated from template.yml
      deploy.sh                 authored, reads parameters.example.json
      README.md                 generated from template.yml
      diagram.drawio, diagram.png
      terraform/                optional, only when requested
  aws/
    _snippets/<fragment>.yaml   CloudFormation fragments
    <template-id>/
      template.yml  template.yaml  parameters.example.json  deploy.sh  README.md  diagram.*
  gcp/
    _modules/<module>/
    <template-id>/
      template.yml  main.tf  variables.tf  outputs.tf  terraform.tfvars.example
      backend.tf.example  deploy.sh  TUTORIAL.md  README.md  diagram.*
tools/
  gcp-guided-setup/             the guided script and walkthrough (published, like templates/)
  launchpad/                    the AWS Launchpad, imported (folded into the app in part 2)
internal/                       never published: Notion ids, design reviews, engagement notes
```

`tools/gcp-guided-setup/` is the one published folder under `tools/`: its scripts (`*.sh`) and
walkthroughs (`*.md`) go to the public mirror with the templates. Everything else under `tools/`
stays private.

Rules:

1. **A template is a folder.** Adding a folder adds it to the app, the public mirror, the READMEs
   and the buttons; deleting it removes it from all of them. `app/catalog/entries.yml`,
   `corpus/`, `generators/`, `export/` and `dist/` are retired.
2. **Parameters are declared once**, in `template.yml`. CI fails if the IaC source, the
   parameters file, the portal form or the deploy script disagree with it.
3. **Generated files are never edited by hand**: ARM JSON, parameter examples, READMEs, the
   public mirror. CI regenerates them and fails on any difference.

## 2. Names

`<cloud>-<role>-<what it collects or creates>[-<scope>]`, lower case, hyphens.

- role: `foundation` (set up first), `source`, `access`, `destination`, `monitoring`, `archive`
- scope is added only when the same thing exists at more than one scope
- the id is the folder name and is permanent from cutover

Display titles keep the existing convention (`docs/NAMING.md`): sentence case, six words at
most. Resources a template creates keep `abstract-<thing>[-<role>]`. **Terraform state keys do
not change** (`backend.tf.example` `prefix`, `remote_state_prefix`): they address existing state.

### Old → new

Azure (13):

| Old id | New id | Formats after the port |
|---|---|---|
| azure.event-hub.source | azure-foundation-event-hub | bicep, arm, portal-ui, script |
| azure.activity-log.subscription | azure-source-activity-log-subscription | bicep, arm, portal-ui, script |
| azure.entra.diagnostics | azure-source-entra-id-logs-tenant | bicep, arm, portal-ui†, script |
| azure.policy.log-streams | azure-source-all-logs-management-group-policy | bicep, arm, portal-ui, script |
| azure.policy.app-registration | azure-access-app-registration-management-group-policy | bicep, arm, portal-ui, script |
| azure.automation.app-registration | azure-access-app-registration-logic-app | bicep, arm, portal-ui, script |
| azure.event-hub.health-alerts | azure-monitoring-event-hub-health-alerts | bicep, arm, portal-ui, script |
| azure.sentinel.destination | azure-destination-sentinel | bicep, arm, portal-ui, script |
| azure.sentinel.destination-with-app | azure-destination-sentinel-app-by-script | bicep, arm, portal-ui, script |
| azure.sentinel.destination-graph | azure-destination-sentinel-app-by-graph | bicep, script (no arm/portal-ui‡) |
| azure.event-hub.destination | azure-destination-event-hub | bicep, arm, portal-ui, script |
| azure.key-vault.role-assignment | azure-access-key-vault-secrets-reader | bicep, arm, portal-ui, script |
| azure.managed-app | azure-destination-sentinel-content-pack | bicep, arm (mainTemplate), portal-ui, script |

† Tenant-scope deployment from a portal form is unverified; the Azure port proves it or names
the exception. ‡ The Graph Bicep extension does not compile to plain ARM; this variant stays
CLI-only and says so. `eventhub-v2` (held) is decided during the Azure port: ported or archived.

AWS (8 today; the generic S3 source splits per log source):

| Old id | New id(s) |
|---|---|
| aws.s3-sqs.cloudformation | aws-source-cloudtrail-s3-sqs, aws-source-vpc-flow-logs-s3-sqs, aws-source-waf-logs-s3-sqs, aws-source-load-balancer-logs-s3-sqs, aws-source-cloudfront-logs-s3-sqs, aws-source-route53-resolver-logs-s3-sqs, aws-source-s3-access-logs-s3-sqs, aws-source-generic-s3-sqs (one per `LogSource` value, sharing `_snippets`) |
| aws.multi-source | aws-source-multiple-sources-one-bucket |
| aws.stacksets | aws-source-s3-sqs-organization-stackset |
| aws.cloudwatch-logs | aws-source-cloudwatch-logs-api |
| aws.kinesis | aws-source-kinesis-stream |
| aws.waf-security-lake | aws-source-security-lake |
| aws.iam-role-s3-sqs | aws-access-read-role-existing-bucket-and-queue |
| aws.s3-sqs.terraform | becomes the `terraform/` subfolder of the S3 source templates |

New AWS templates, each justified by a Launchpad scenario the current set cannot deploy:
aws-source-guardduty-findings-s3-sqs, aws-source-network-firewall-logs-s3-sqs,
aws-source-eks-control-plane-logs, aws-source-security-hub-findings-firehose,
aws-source-config-history-s3-sqs, aws-access-cloudwatch-metrics-role,
aws-destination-s3-export-role, aws-monitoring-sqs-dead-letter-alarms. The other Launchpad
scenarios (cross-account triangle, notification merge, SNS fan-out, EventBridge, CMK paths,
multi-region, Control Tower) are combinations of templates and options; they become use-case
pages in part 2, not templates. The AWS port lists every scenario against its template(s).

GCP (13; the last two exist only in the public mirror, amended 2026-10-05):

| Old id | New id |
|---|---|
| gcp.bootstrap | gcp-foundation-logging-project |
| gcp.audit-config | gcp-foundation-data-access-audit-logs |
| gcp.pubsub.audit-logs | gcp-source-audit-logs-organization |
| gcp.org-sink.folder | gcp-source-audit-logs-folder |
| gcp.org-sink.project-pilot | gcp-source-audit-logs-project |
| gcp.workspace | gcp-source-google-workspace-logs |
| gcp.scc-findings | gcp-source-security-command-center-findings |
| gcp.asset-inventory | gcp-source-asset-and-iam-changes |
| gcp.gcs.pubsub-notifications | gcp-source-cloud-storage-bucket-logs |
| gcp.monitoring | gcp-monitoring-pipeline-health-alerts |
| gcp.gcs-archive | gcp-archive-log-bucket |
| mirror `deployments/10-billing-account` (no catalog id) | gcp-source-billing-account-logs |
| mirror `deployments/11-network-threats` (no catalog id) | gcp-source-network-threat-logs |

GCP formats: terraform, tfvars example, Cloud Shell tutorial, script. The guided setup moves to
`tools/gcp-guided-setup/`.

## 3. `template.yml`, the contract

```yaml
id: azure-source-activity-log-subscription        # equals the folder name
title: Activity Log, one subscription
cloud: azure
role: source
scope: subscription
summary: Streams one subscription's Activity Log to an Event Hub Abstract reads.
formats: [bicep, arm, portal-ui, script]          # terraform only when requested
depends_on: [azure-foundation-event-hub]
permissions:
  - {role: Contributor, where: target subscription, why: create the diagnostic setting}
creates: [Diagnostic setting abstract-activity-log]
never_touches: [existing diagnostic settings, workload resources]
parameters:
  - {name: eventHubAuthorizationRuleId, type: string, required: true,
     description: ..., find_it: "az eventhubs namespace authorization-rule list ..."}
outputs: [eventHubName, consumerGroup]
abstract:                                          # read by the bulk builder (part 3)
  integration: azure_eventhub                      # resolved to the current version at build time
  parameters_from_outputs:
    event_hub_name: outputs.eventHubName
    consumer_group: outputs.consumerGroup
  parser: null                                     # or a path, when the managed parser cannot read the feed
verify: ["az monitor diagnostic-settings show ..."]
live_test: canary                                  # canary | static
```

`abstract.parser` exists because a deployed feed can need its own parser: the managed GCP
Pub/Sub parser drops Cloud Asset and SCC messages (measured on QA1, 2026-09-29), so the asset
template carries `parsers/cloud-asset-inventory.yml`.

## 4. Checks (CI, in the dev container, fail closed)

| Cloud | Checks on every template |
|---|---|
| Azure | `bicep build` reproduces `azuredeploy.json` byte for byte; ARM-TTK; `createUiDefinition` outputs equal the template parameters; `what-if` for canaries |
| AWS | `cfn-lint`; `cfn-guard`; `aws cloudformation validate-template`; snippet assembly reproducible |
| GCP | `terraform fmt -check`, `terraform validate`, `tflint` per template |
| All | `template.yml` schema; parameters agree across formats; generated files current; `shellcheck`; every relative link and every Deploy/Cloud Shell link resolves in the exported mirror (branch `main`); no secrets, tfvars or state files |

Live canaries (deploy, verify, tear down), at least one per role per cloud, in: AWS SE account
710271909689; Azure subscription AliensFault in a dedicated resource group; GCP project
`gcp-logging-av-se` (no billing, so canaries must not need it). The Sentinel test environment
`abstract-sentinel-qa1-e2e` is not touched. Canaries run on demand and before cutover, not on
every PR.

A failure names the template and the field. The public mirror is published only from a green
`main`.

## 5. Consolidation

Brought in:

| Source | Treatment |
|---|---|
| `abstract-cloud-onboarding` today | Tagged `archive/pre-reset`, then rebuilt to this layout |
| `Abstract-MS-Azure-` | Templates, scripts, ASIM and schema content, and its CI checks come in; it stops being the Azure upstream |
| AWS Launchpad (`abstract-cs-nexus/report-output/abstract-aws-launchpad`, not under version control) | Imported to `tools/launchpad/` first, without `dist/`, `build/` and caches |
| `ABSEC-AWS-CF`, `abstract-gcp-log-export` | Diffed against the ported templates; anything unique is brought in |
| `abstract-gcp-templates` at `d9cb33e`, plus its hotfix (`27ea23f`) | The public mirror's direct edits, kept as private refs `refs/imports/gcp-mirror-d9cb33e` and `refs/imports/gcp-mirror-hotfix`. Diffed against the ported templates; anything sound is brought in through the master's gates with the 2026-10-04 review's corrections, never copied over |

Published: `abstract-cloud-templates`, a new public repository with no inherited history,
containing `templates/`, generated READMEs, diagrams and public docs. Every Deploy to Azure,
Cloud Shell (`cloudshell_git_branch=main`) and Launch Stack link points at it or at the app.

Archived (renamed `<name>-archive`, set read-only, never deleted): `abstract-azure-templates`,
`abstract-aws-templates`, `abstract-gcp-templates`, the current `abstract-cloud-templates`,
`Abstract-MS-Azure-`, `ABSEC-AWS-CF`, `abstract-gcp-log-export`. Archived public repositories
keep serving files, so old links keep working, frozen, until they are turned off on purpose.

Left out: `abstract-launch` (a separate product), and the template copies inside
`abstract-security-academy` and `abstract-cs-nexus` (their divergence is listed for a later
decision). All repositories stay under the personal `IamABS3C` account.

## 6. Migration order

1. Safeguard: tag `archive/pre-reset`; import the Launchpad; pause `pnpm release`.
2. Dev container and CI skeleton: pinned tools, the `template.yml` schema, every check, on an
   empty `templates/`.
3. Azure port, one PR: every Azure template in the new layout, every check green.
4. AWS port, one PR, including the per-source split and the new templates.
5. GCP port, one PR, including `tools/gcp-guided-setup/`.
6. Live canaries on all three clouds.
7. Cutover: create and publish `abstract-cloud-templates`; prove every link from an anonymous
   clone; archive the old repositories.

The current app at `main.d3lmkfjwtkmxi3.amplifyapp.com` stays on release `fbe01ae` throughout.

## 7. Done

- Every template is a folder in this layout, ships every format listed above, and passes every
  check. Exceptions are named in the table, with the reason.
- Canaries deployed, verified and torn down on all three clouds.
- One public mirror serves every button; anonymous-clone link check passes.
- The seven superseded repositories are archived.
- Nothing anyone edits lives outside `abstract-cloud-onboarding`.

## Parts 2–4 (separate specs)

- **Part 2 — the app.** Rebuilt on `template.yml`: a customer view (their cloud, their
  templates, deploy buttons, verify) and a staff view (every template, use-case pages from the
  Launchpad scenarios, internal notes). Hosted on AWS. Replaces the frozen app.
- **Part 3 — bulk integration builder.** Reads deployed outputs through each template's
  `abstract:` block and creates Abstract configurations through `/v2/configurations/validate`
  then `/v2/configurations/`, for many sources at once, QA1 first. Credentials stay in the
  keychain or the server's encrypted store; tokens are never returned to a browser.
- **Part 4 — environment and release.** The dev container in DevPod, Codespaces and Claude cloud
  environments; CI on the same image; `pnpm release` extended to publish the mirror.

## Risks

- The id change breaks existing links once. Mitigated by archived repos still serving files.
- `Abstract-MS-Azure-` has its own GitHub Pages site and CI; both are retired at cutover.
- The per-source AWS split multiplies AWS templates; shared `_snippets` keep them thin, and the
  check that snippet assembly is reproducible keeps them in step.
- Writing to this repository from the local Claude Code sandbox is blocked; the dev container
  removes that dependency.
