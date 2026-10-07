# Guided Setup: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (lean: one PR, CI, one review at the PR).

**Goal:** A customer answers a few questions per cloud and gets one ordered plan: check, foundation,
sources, verify, clean up. Every step names who does it, where, what to bring and what it gives, with the
template's own button. Every template gets a descriptive title, and the GCP tutorials lose their dead ends.

**Spec:** `docs/superpowers/specs/2026-10-07-guided-setup-design.md`

## Global Constraints

- Template ids never change. Titles do.
- Guides point only at existing templates. A gap is stated in `gaps`, never invented.
- The guide data in `tools/guides/<cloud>.yml` is the single source for the app pages and for
  `docs/<cloud>/GUIDE.md`.
- No generated IaC, no saved state, no accounts. The answers live in the URL.
- GCP: the guided setup script is the one path, and Terraform is a complete appendix.
  `deploy-abstract-gcp.sh` is not offered to customers.
- Clean-up never deletes the GCP logging project and never deletes anything it did not create.
  It is a dry run unless `--confirm` is given.
- Commits: an imperative one-sentence subject, and no co-author footer.

## The new titles (review before Task 1 runs)

The rule: say what reaches Abstract (or what the step sets up) and the method; at most ten words;
"Abstract" is allowed; foundation templates say "first step".

| id | Today | New |
|---|---|---|
| aws-source-cloudtrail-s3-sqs | CloudTrail logs | CloudTrail to Abstract: new trail, bucket and queue |
| aws-source-vpc-flow-logs-s3-sqs | VPC Flow Logs | VPC Flow Logs to Abstract: new bucket and queue |
| aws-source-waf-logs-s3-sqs | WAF logs | WAF logs to Abstract: new bucket and queue |
| aws-source-load-balancer-logs-s3-sqs | Load balancer access logs | Load balancer logs to Abstract: new bucket and queue |
| aws-source-cloudfront-logs-s3-sqs | CloudFront logs | CloudFront logs to Abstract: new bucket and queue |
| aws-source-route53-resolver-logs-s3-sqs | Route 53 Resolver query logs | Route 53 DNS logs to Abstract: new bucket and queue |
| aws-source-s3-access-logs-s3-sqs | S3 server access logs | S3 access logs to Abstract: new bucket and queue |
| aws-source-generic-s3-sqs | Any logs in an S3 bucket | Any S3 logs to Abstract: new bucket and queue |
| aws-access-read-role-existing-bucket-and-queue | Read role, existing bucket | Existing S3 logs to Abstract: read-only access role |
| aws-source-existing-bucket-queues | Queues for an existing bucket | Shared S3 bucket to Abstract: one queue per source |
| aws-source-multiple-sources-one-bucket | Several sources, one stack | Several AWS sources to Abstract in one deploy |
| aws-source-s3-sqs-organization-stackset | One source, every account | One AWS source in every account: organization StackSet |
| aws-source-cloudwatch-logs-api | CloudWatch Logs by API | CloudWatch Logs to Abstract: direct API read |
| aws-source-kinesis-stream | Kinesis data stream | Kinesis stream to Abstract: direct stream read |
| aws-source-security-lake | Security Lake subscriber | Security Lake to Abstract: subscriber and SQS notification |
| aws-foundation-log-delivery-helper | Log delivery lookup helper | AWS helper: look up resources and switch on logging |
| azure-foundation-event-hub | Event Hub source | Azure first step: Event Hub that receives all logs |
| azure-source-all-logs-management-group-policy | Azure logs, every subscription | All Azure logs to Abstract: every subscription by Policy |
| azure-source-activity-log-subscription | Activity Log, one subscription | Activity Log to Abstract: one subscription |
| azure-source-entra-id-logs-tenant | Entra ID logs | Entra ID sign-in and audit logs to Abstract |
| azure-access-app-registration-management-group-policy | App registrations, by policy | Abstract access to every subscription: app registrations by Policy |
| azure-access-app-registration-logic-app | App registrations, by Logic App | Abstract access to new subscriptions: app registrations by Logic App |
| azure-access-key-vault-secrets-reader | Key Vault secrets reader | Read access to a Key Vault: one role assignment |
| azure-monitoring-event-hub-health-alerts | Pipeline health alerts | Azure alerts when the Abstract feed stalls |
| azure-destination-sentinel | Sentinel destination | Abstract to Microsoft Sentinel: with your app registration |
| azure-destination-sentinel-app-by-script | Sentinel destination, app by script | Abstract to Sentinel: app registration created by script |
| azure-destination-sentinel-app-by-graph | Sentinel destination, app by Graph | Abstract to Sentinel: app registration created by Graph |
| azure-destination-sentinel-content-pack | Sentinel content pack | Sentinel content for Abstract data: rules and workbooks |
| azure-destination-event-hub | Event Hub destination | Abstract to your Event Hub: namespace and hub |
| gcp-foundation-logging-project | Logging project | Google Cloud first step: logging project and APIs |
| gcp-foundation-data-access-audit-logs | Data Access audit logging | Turn on Data Access audit logs: organization, folder or project |
| gcp-source-audit-logs-organization | Audit logs, whole organization | All Google Cloud audit logs to Abstract: organization sink |
| gcp-source-audit-logs-folder | Audit logs, one folder | One folder's audit logs to Abstract: folder sink |
| gcp-source-audit-logs-project | Audit logs, one project | One project's audit logs to Abstract: project sink |
| gcp-source-google-workspace-logs | Google Workspace logs | Google Workspace audit logs to Abstract: Reports API |
| gcp-source-security-command-center-findings | Security Command Center findings | Security Command Center findings to Abstract: notification feed |
| gcp-source-asset-and-iam-changes | Asset and IAM changes | Asset and IAM changes to Abstract: asset feed |
| gcp-source-cloud-storage-bucket-logs | Logs in a Cloud Storage bucket | Cloud Storage bucket logs to Abstract: object notifications |
| gcp-source-network-threat-logs | Network threat logs | Firewall, DNS and IDS logs to Abstract: filtered sink |
| gcp-source-billing-account-logs | Billing account audit logs | Billing account audit logs to Abstract: billing sink |
| gcp-monitoring-pipeline-health-alerts | Pipeline health alerts | Google Cloud alerts when the Abstract feed stalls |
| gcp-archive-log-bucket | Log archive bucket | Archive Google Cloud logs to Cloud Storage: second sink |

## Tasks

### Task 1: The title rule and the 42 titles
- `tools/templates/model.py`: the title is at most ten words, may contain "Abstract", and still starts
  with a capital. Update `test_model.py`: a failing test first for an 11-word title, and for a title
  containing "Abstract" that now passes.
- Set every title from the table above. Run `generate` (READMEs and the mirror index change),
  `generate --check`, `validate` and the tests.
- Diagram banners keep their own wording; no change is needed.

### Task 2: The guide schema, loader and gate
- `tools/guides/schema.json`: the shape in spec section 1 and the lifecycle stages from 2a. Each step
  has a `stage`: `assess`, `foundation`, `source`, `verify` or `cleanup`.
- `tools/templates/guides.py`: `load(cloud) -> Guide` and `problems(guide, templates) -> list[str]`.
- `tools/templates/tests/test_guides.py`, failing before the implementation. It fails on:
  - an unresolved `next`, or an unreachable question or plan;
  - an unknown template, or a `set` parameter the template lacks or a value outside its `allowed`;
  - a `needs` value no earlier step gives;
  - a template in no plan and not listed in `gaps` or `advanced`;
  - a plan missing an `assess`, `verify` or `cleanup` stage.

### Task 3: The AWS guide (`tools/guides/aws.yml`)
- The questions are the Launchpad decision tree (`tools/launchpad/data/architecture-advisor.json`),
  reworded for a customer.
- The plans are the table in spec section 2, each with stages:
  - **Assess:** `discover.sh`.
  - **Abstract steps:** start the integration, copy the Abstract account ID and External ID, keep the
    page open; after the deploy, paste the outputs.
  - **Deploy:** the template, with any `set` values.
  - **Verify:** the template's `verify` steps.
  - **Clean up:** delete the stack, then empty and remove the retained bucket.
- `gaps`: EventBridge in CloudFormation, Firehose aggregation, the discriminator.
- "The options explained": `docs/public/aws/OPTIONS.md`, from the advisor's patterns, gotchas and
  anti-patterns.

### Task 4: The Azure guide (`tools/guides/azure.yml`)
- **Assess:** read-only `az` commands, written in the guide (subscriptions, management groups, existing
  diagnostic settings and Event Hub namespaces).
- **Foundation:** the Event Hub.
- **Sources:** all subscriptions by Policy, one subscription, and Entra ID.
- **Access:** app registrations by Policy or by Logic App, or the hub's listen rule.
- **Alerts:** health alerts.
- **Destinations:** a second tree for Sentinel (three variants and the content pack) and the Event Hub
  destination.
- **Clean up:** in a stated order: Policy assignments, then the diagnostic settings the Policy created,
  then the deployments, then the resource group.
- Each plan states what was ruled out, using the templates' `when_not_to_use`.
- `docs/public/azure/OPTIONS.md`.

### Task 5: Google Cloud: the guide, the clean-up mode and the tutorials
- `tools/guides/gcp.yml`:
  - **Assess:** `audit-gcp-estate.sh`, then `preflight.sh`.
  - **Foundation, first:** create or choose the logging project, then choose organization, folder or
    project.
  - **Sources:** the guided script's steps for each, with Workspace, SCC, asset changes, bucket logs,
    network threats, billing, Data Access, alerts and archive as questions.
  - **Verify:** with the probe subscription.
  - **Clean up.**
- `abstract-gcp-setup.sh --remove [--confirm]`:
  - lists, by name, the sinks, topics, subscriptions, service accounts, keys, feeds, notification
    configs and alert policies the script creates;
  - removes them only with `--confirm`;
  - never removes the logging project or anything it did not create;
  - has a test harness (stub `gcloud`) that pins the dry run.
- Rewrite every `templates/gcp/*/TUTORIAL.md` to the shape in spec 2b. Terraform goes in a complete
  appendix (state bucket, `init`, `plan`, `apply`, `destroy`), with no heredoc tfvars.
- `tools/templates/tests/test_tutorials.py` enforces the shape.
- `WALKTHROUGH.md` gains "Check first" and "Clean up".
- `docs/public/gcp/OPTIONS.md`.

### Task 6: The generated public guide pages
- `python -m tools.templates guides` writes `docs/public/<cloud>/GUIDE.md` from the yml:
  - every question as a short "if this, go there" list;
  - every plan as numbered steps with links to the template READMEs.
- `generate --check` covers them.
- `CHOOSE.md` is replaced by `GUIDE.md`. The links in the root index (`publish._root_readme`), the
  template READMEs and the app move with it.

### Task 7: The app
- `catalog` emits `guides.json` (public).
- New routes: `/setup/aws`, `/setup/azure` and `/setup/gcp`.
  - One question at a time, with Back.
  - The answers are in the URL query, so a plan is a shareable link.
  - The plan page shows the steps grouped by stage. Each step shows who, where, what to do, the
    template's button and diagram thumbnail, what it needs and gives, and how to verify.
- Home leads with three "Set up …" cards. Templates stays, as "Browse all templates".
- The template page gains "Used in these plans".
- Unit tests cover the URL-to-path resolution, and an unknown answer, which falls back to the first
  question.
- e2e adds a check that `guides.json` loads and that every plan's templates exist.

### Task 8: Verify and ship
- The full Python and pnpm suites.
- `render.py --check`.
- A publish dry run.
- A by-eye walk through all three guides in the built app (headless screenshots).
- PR → CI → merge → `publish-mirror.sh --push` → `pnpm release`.
