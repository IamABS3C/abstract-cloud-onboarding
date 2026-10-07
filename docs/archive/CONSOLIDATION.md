# Consolidation audit — what already exists, and what this corpus does about it

**Audited 2026-08-25.** Read-only pass over the Notion workspace and the local repos.
Nothing was modified. This document is the authority on which existing asset is canonical,
which gets merged, and which gets superseded — read it before authoring any node.

---

## The headline: AWS is not greenfield. Azure is.

An **AWS Log Ingestion — Design & Operations Hub** already exists (`3c6d880f-e2a2-81d3-b9a6-f324fed87b4b`,
built 2026-08-24/25) and it is thorough: a 5-stage model, a scoping designer, a policy
builder, 15 editable draw.io sources, plus a **Scenario Library database**
(`collection://76e6db8b-3bf8-4483-b0f4-7028f7721d99`) holding 15 deployment shapes each with
a verdict, routing mechanism, queue count and complexity rating. Around it sit a
troubleshooting decision tree, an ops cookbook, an integration matrix with exact integration
IDs, a measured S3-vs-SNS-vs-EventBridge routing comparison, a shared-queue analysis, and an FAQ.

**Therefore this corpus does not rebuild AWS.** It cites the hub, extends the Scenario
Library with a `Cloud` property, and spends its effort where the workspace is actually
empty.

| Cloud | State | What this corpus does |
|---|---|---|
| **AWS** | Mature hub + 15-scenario library + ~15 per-vendor pages | **Cite and bind.** Add nodes only for paths the hub does not cover. Do not re-author. |
| **Azure** | Strong individual pages, **no hub, no scenario library, no troubleshooting tree** | **Build.** This is the priority. |
| **GCP** | Thin, and the main page is **factually wrong** (see below) | **Correct, then build.** |
| **OCI** | Total void — zero Notion pages; only Linear issues, one **cancelled** 2026-07-02 | **Greenfield.** Highest fabrication risk; build last, behind the provenance gate. |

---

## Three defects that need action independent of this corpus

These are live, they affect customers now, and they should not wait for a knowledge-base
release.

### 1. The GCP Pub/Sub page tells customers to grant the wrong role

`268d880f-e2a2-8038-95d1-c5b8225b0c42` states twice that the service account needs
**Pub/Sub Publisher**, and describes the key as authorising Abstract *"to publish messages
to your specified topic."* Abstract **pulls** — it needs **Subscriber**. A customer following
this page gets `PERMISSION_DENIED` and no obvious reason why.

The same page's sink filter — `(resource.type=(pubsub_snapshot OR pubsub_subscription OR
pubsub_topic))` — captures only Pub/Sub's *own* audit logs, not GCP audit logs generally,
which is far narrower than its own introduction implies.

**Action: fix the page.** This is a documentation bug, not a corpus item.

### 2. Austin's VPC Flow Lambda deletes and recreates every flow log daily

`3bbd880f-e2a2-8049-829b-f7e8f5daaea5` ships a Lambda-backed custom resource that
auto-discovers VPCs — the right pattern, and better than a hand-maintained VPC list. But
`sync()` unconditionally deletes before recreating:

```python
old = existing_ids()
if old:
    ec2.delete_flow_logs(FlowLogIds=old)
```

That runs on the **daily reconciliation** too, so every 24 hours all managed flow logs are
destroyed and rebuilt even when nothing changed — producing a coverage gap on every
reconcile and churning flow-log IDs. It should diff (VPCs missing a managed flow log →
create; managed flow logs with no VPC → delete) and no-op otherwise.

**Action: fix before this goes to any customer.**

### 3. ARM Template 1 emits connection strings as deployment outputs

`3bad880f-e2a2-8039-9e79-eb3403d05e7b` outputs `eventHubSenderConnectionString`,
`eventHubRootManageConnectionString` and `storageAccountConnectionString` via `listKeys(...)`.
ARM deployment outputs persist in the resource group's deployment history in plaintext and
are readable by anyone with Reader on the RG. Emit the **resource ID** only.

This also contradicts the workspace's own stated standard elsewhere: *"Secrets are created
empty in all six stacks and populated out of band, so no plaintext reaches Terraform state
or deployment history."*

---

## Austin Green's work — confirmed, assessed, and how it is used here

**Authorship was verified, not assumed.** `notion-search` with `created_by_user_ids` is
silently ignored by the AI-search backend but honoured by `workspace_search`; running the
same query under Austin's ID and Matt's ID returned fully disjoint sets. Six cloud-relevant
pages are confirmed his. Note the API exposes `last_edited_by` only for database rows, so
*creation* is confirmed but later edits are not attributable.

One page often assumed to be his — "AWS Integration Setup Instructions using API"
(`3a5d880f-e2a2-80b5-8099-f62753e3262c`) — is **not**. It is unattributed. Do not credit it
to him.

### What to preserve

| Asset | Why it is the best in the workspace |
|---|---|
| **The Azure Policy `deployIfNotExists` architecture** (`3bad880f`) | Nothing else in Notion covers fleet-wide Azure diagnostic settings. This anchors the Azure corpus. |
| **The `ListKeys` cross-subscription insight** | Most Azure guides get this wrong. Creating a diagnostic setting that streams to an Event Hub needs `ListKeys` on the target authorization rule — a permission separate from writing the diagnostic-setting resource. If the namespace lives in a hub subscription outside the management group, the policy identity cannot read the auth rule and remediation fails `AuthorizationFailed`. |
| **A dedicated `Send`-only auth rule** instead of `RootManageSharedAccessKey`, and narrowing the policy identity to `Monitoring Contributor` | Correct least-privilege calls, independently arrived at. |
| **CloudTrail org-trail vs per-account reasoning** (`3c6d880f-e2a2-8183`) | Including two things people get wrong: the org trail's `PutObject` calls come from the management/delegated-admin account, not each member; and no `s3:x-amz-acl` condition belongs on a `BucketOwnerEnforced` bucket — adding one causes AccessDenied. |
| **The paired CloudFormation + Terraform format** | Serves both DevOps lanes from one page. Worth adopting as a corpus convention. |
| **Honesty about limits** | "Cross-tenant — still not supported"; "no StackSets equivalent exists in open-source Terraform," followed by three concrete fan-out options. |

### What to supersede

| Item | Problem |
|---|---|
| SQS `MessageRetentionPeriod: 345600` (4 days) and `VisibilityTimeout: 300` on the **primary** queue | The hub's non-negotiables are `1209600` (14 days — the entire recovery window) and `≥3600` (matching what the collector requests per message). The 14-day value *was* applied — to the DLQ. The queue that actually holds the recovery window got 4 days. A 300s visibility timeout against a 3600s collector causes redelivery of in-flight messages. |
| *"Get this value from Abstract's onboarding flow — do not invent one locally"* (External ID) | This is precisely what a split DevOps/Security team cannot rely on. The integration manifest types `external_id` as `uuid`, so the wizard regenerates it read-only on every pass — a field-type defect, not a platform limit; the value is freely settable through the API. **Customer-generated is correct.** |
| The VPC Flow `sync()` loop | See defect 2 above. |
| ARM Template 1's connection-string outputs | See defect 3 above. |
| `existenceCondition` hard-coding `"equals": 8` log categories | Correct today; every subscription flags non-compliant the moment Azure adds a ninth category. |

**Net:** Austin's Azure work is the strongest Azure asset in the workspace and anchors the
Azure corpus. His AWS IaC folds into the existing hub's Policy & Template Builder rather
than standing alone, so queue values and External ID doctrine come from one place.

---

## Conflicts to resolve once, centrally

| # | Conflict | Resolution |
|---|---|---|
| 1 | **External ID** — three pages disagree (Abstract-provided / uuidgenerator.net / customer-generated) | **Customer-generated**, set via the API's `parameters.external_id`. Tiebreaker is a verified finding against the live manifest. |
| 2 | **SQS queue settings** — hub vs both Austin IaC pages | Hub wins: `1209600` retention, `≥3600` visibility. |
| 3 | **Auth model** — one page teaches access keys while its own later section says *"prefer roles over long-lived access keys"* | Role/AssumeRole. Everything from 2026-07 onward is role-based. |
| 4 | **Secrets in deployment history** — ARM outputs vs the stated no-plaintext standard | No secrets in outputs, ever. |
| 5 | **GCP Pub/Sub role** — Publisher vs Subscriber | **Subscriber.** Abstract pulls. |

---

## Duplicates

| Topic | Pages | Disposition |
|---|---|---|
| AWS S3 SQS Source | `273d880f-e2a2-8015-930d-e80aa63f8a82` (docs tree) vs `35ad880f-e2a2-80a1-b690-e16c4319786b` (Field Eng copy) | Archive the duplicate. **And note:** the docs-tree original has **six literal placeholder sections** — Data Configuration, Authentication Method, Generate Assume Role Authentication, Generate IAM Role Permissions, Assume Role ARN, Access Key Authentication. The entire Abstract-side auth half is unwritten. That is very likely *why* two people each built their own toolkit. |
| AWS CloudFront via S3 + SQS | `255d880f-...` vs `364d880f-...` | Merge. |
| AWS onboarding tooling | Three generations: script + 6 CFN templates → productized toolkit → the hub's builder | Keep the productized toolkit as the customer-facing lane; the hub builder is the internal lane; archive the predecessor. |
| CloudTrail | Four+ overlapping treatments across vendor page, KMS deep dive, Austin's IaC, and scenarios 1/2/4/5/6/7 | One canonical treatment in the hub; the rest cite it. |

---

## Local repo duplication

Confirmed by file sweep (full canonical-copy determination is in the repo audit):

- **`ABSEC-AWS-CF` contains a nested duplicate of itself**, and the same 7 CloudFormation
  templates appear a **third** time under `abstract-security-academy/infra/aws-cf/templates/`.
- **`abstract-s3-event-routing` Terraform exists in three places** under `abstract-cs-nexus`,
  one of them explicitly labelled `superseded/`.
- **`abstract-security-academy/infra/azure/eventhub.bicep`** is a strict subset of the
  canonical `eventhub-source.bicep` and is **missing the checkpoint storage account** — a
  student following it builds a consumer that cannot checkpoint.

No corpus node may reference a non-canonical copy. `ci/validate_corpus.py` checks that every
`external_path` resolves, but it cannot tell a stale fork from the real thing — that is what
this document is for.

---

## Where the corpus publishes to

**Do not create a new "Cloud Onboarding" hub.** The recommendation from the audit, adopted here:

1. **Document home: the Field Engineering Document Hub**
   (`collection://2fdd880f-e2a2-80a0-ac9b-000baa44f967`). Add a `Cloud` multi-select
   (AWS/Azure/GCP/OCI/multi) and a `Lifecycle` select (Canonical / Merged / Superseded /
   Archived) — that gives the sync registry its status column without a new database.
2. **One thin cross-cloud index page** — the only new hub-level page needed.
3. **Three cloud hubs cloned from the AWS hub's structure** (pick-your-lane → 5-stage model →
   scoping designer → scenario library → non-negotiables → policy builder → editable diagram
   sources → an explicit "what is not here yet"). Azure first, anchored on Austin's ARM page
   plus the Event Hub build page.
4. **Extend the Scenario Library, do not fork it.** Add a `Cloud` property so Azure/GCP/OCI
   scenarios become rows in the same database and the existing "by verdict" and "by routing
   mechanism" views work cross-cloud immediately.
5. **Keep the Skills-database registration.** Each cloud hub is registered as a Skills row as
   well as a document — the Skills row is the AI/Slack answering surface, the Field
   Engineering row is the document home. Both, not either.
6. **Leave the customer-facing documentation tree alone.** This corpus is the internal /
   field-engineering layer that cites into it. The two items worth pushing upstream as doc
   bugs are the GCP Publisher/Subscriber error and the six unwritten auth sections.

---

## Gaps this corpus exists to fill

**Azure** — no hub, no scenario library, no troubleshooting decision tree; no dedicated Entra
ID diagnostic-settings page (a live POC recorded Entra sign-in logs being parsed as Activity
Logs); no Storage Account/blob source path; no Arc/multi-tenant/Lighthouse story; no Bicep
variant of the ARM templates.

**GCP** — no hub; no organization-level aggregated sink guide (the analogue of the AWS org
trail, and the single largest simplification available at scale); no GCS + Pub/Sub
notification source page; no Workload Identity Federation alternative to a downloaded
service-account key — every existing page assumes a long-lived key file; no Pub/Sub ack
deadline / ordering / dead-letter guidance.

**OCI** — everything.

**Cross-cloud** — no single comparison of equivalent concepts across the four clouds; no
prerequisites-and-permissions matrix a customer's cloud team can read before a kickoff call;
no per-cloud "prove events are flowing" acceptance page; no cost/volume estimation; no
versioned Terraform module registry (IaC is pasted into page bodies); no offboarding runbook
for any cloud.
