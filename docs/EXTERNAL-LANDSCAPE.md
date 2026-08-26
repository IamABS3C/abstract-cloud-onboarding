# External landscape — what exists publicly, and what genuinely does not

**Researched 2026-08-25** against live GitHub, with commit dates and archive flags pulled
from the API rather than READMEs. Tiers: **A** production-grade and current · **B** usable
with caveats · **C** reference only · **F** dead.

This file exists so nobody re-searches for a module that does not exist, and so nobody
recommends an archived repo to a customer.

---

## The finding that changes the Azure plan

**Azure Landing Zones will not give you Event Hub fan-out at scale.** Verified by reading
the policy JSON, not the README: ALZ's `Deploy-Diagnostics-*` definitions are
**Log Analytics only** *and* **flagged deprecated**. `Deploy-Diagnostics-Firewall.json`
carries `displayName: "[Deprecated]: … to Log Analytics workspace"`,
`metadata.deprecated: true`, `version: 1.2.0-deprecated`, and its only destination parameter
is `logAnalytics`. There is no event-hub parameter. 55 such files exist; the policy *sets*
are literally named `Deploy-Diagnostics-LogAnalytics.json`.

The counterpart: Azure Verified Modules **do** support Event Hub —
`event_hub_authorization_rule_resource_id` appears ~298 times across ~40
`Azure/terraform-azurerm-avm-res-*` repos as part of the standard AVM `diagnostic_settings`
interface. But that only helps for resources *you deploy through AVM*. Retrofitting an
existing estate is a policy job.

**So: Event Hub at scale means a custom `deployIfNotExists` policy.** There is no
off-the-shelf path. The pragmatic build is to fork ALZ's `Deploy-Diagnostics-*` JSON and
swap the `logAnalytics` parameter for `eventHubAuthorizationRuleId` + `eventHubName`. The 55
files already enumerate per-resource-type log categories — that is the expensive part, and
it is free. **This directly validates the existing Abstract-MS-Azure policy template**: it is
not reinventing a wheel, because the wheel does not exist.

---

## Archived or dead — never recommend

| Repo | Status |
|---|---|
| `oracle-quickstart/oci-arch-logging-splunk` | **ARCHIVED.** Last commit 2023-04-05, message literally `doc: Archiving this project` |
| `oracle-terraform-modules/terraform-oci-logging` | Not archived but **dead** — last commit 2023-06-10 |
| `Azure/alz-monitor` | **ARCHIVED** |
| `Azure/terraform-azurerm-alz-management` | **ARCHIVED** |
| `Azure/terraform-azurerm-sec-audit-diagnostics-package` | **ARCHIVED**, 0 stars |
| `Azure/terraform-azurerm-caf-enterprise-scale` | **Soft-deprecated.** No code change in ~7.5 months; its last commit redirects users elsewhere. **This is the module most people reach for first — don't** |

## Does not exist (stop looking)

| Assumed | Reality |
|---|---|
| `terraform-aws-modules/terraform-aws-cloudtrail` | **Does not exist.** Verified against the full 61-repo org listing |
| A single CloudTrail→S3→SNS→SQS module | Does not exist anywhere. It is a composition |
| A standalone S3-event-notification→SQS repo | Not a repo — a **submodule**: `terraform-aws-s3-bucket//modules/notification` |
| `Azure/terraform-azurerm-eventhub` | Does not exist. The Azure-org module is `Azure/terraform-azurerm-avm-res-eventhub-namespace` |
| `Azure/terraform-azurerm-diagnostic-settings` | Does not exist under the Azure org. All 11 same-named repos are personal/community with **0 stars each** — recommend none |
| ALZ deploys diagnostic settings to Event Hub | **False** — Log Analytics only, and deprecated |

## Worth citing

**AWS** — the composition that works: `aws-samples/aws-security-reference-architecture-examples`
ships a real org-wide CloudTrail solution in **both** CloudFormation and Terraform
(`cloudtrail_org/` with `s3/`, `kms/`, `org/` submodules; last commit 2026-07-29), then
`terraform-aws-s3-bucket//modules/notification` for S3→SQS, then `terraform-aws-sqs` for the
queue *and its policy* — the part people get wrong. All tier A, all updated 2026-08-06.

**GCP — the cheapest win of the four clouds.** `terraform-google-modules/terraform-google-log-export`
exists exactly as named, creates sinks at project/folder/org/billing level, and
`include_children` is confirmed present in `main.tf` and `variables.tf`, so **org-level
aggregated sinks are supported**. Destination submodules include `pubsub`, `storage`,
`bigquery`, `logbucket`. Tier A−, with an honest caveat: last commit 2026-02-24 and it was a
lint chore — ~6 months without functional change.

**OCI** — `oracle-quickstart/oci-observability-and-management` is the answer: it has
`modules/sch/` (Service Connector Hub) *and* `modules/audit-logs/`, i.e. audit logs → SCH →
target as reusable modules. Last commit 2026-08-24, tier A. The provider resource name is
confirmed real: **`oci_sch_service_connector`**. This is a much better starting point for the
OCI gap than the Function-relay workaround.

**Azure** — `Azure/terraform-azurerm-avm-res-eventhub-namespace` (2026-08-25) for the
namespace itself; `Azure/terraform-azurerm-avm-ptn-alz` (2026-08-19) is the live Terraform
successor to caf-enterprise-scale. For Entra logs, `azurerm_monitor_aad_diagnostic_setting`
is the correct resource and is **separate** from `azurerm_monitor_diagnostic_setting` — but
**no Azure-org module consumes it**. All 235 code hits are the provider itself, wrappers, or
personal repos. It is ~15 lines of raw HCL you write yourself.

## Collector components — read the maintainer signal, not the commit date

All four OTel receivers are present in `opentelemetry-collector-contrib`, but the last commit
touching each path is the same monorepo-wide dependency bump. Their five most recent commits
are **all bot traffic**, which proves the monorepo is alive, not the component:

| Component | Stability | Signal |
|---|---|---|
| `azureeventhubreceiver` | beta | ⚠️ **`seeking_new: true`** — actively looking for codeowners |
| `googlecloudpubsubreceiver` | beta | ⚠️ single codeowner (bus factor 1); has real internal telemetry |
| `awss3receiver` | alpha | two codeowners |
| `awscloudwatchreceiver` | alpha | ⚠️ **`seeking_new: true`** |

By contrast **`vectordotdev/vector`'s `aws_s3` source is the healthiest component here** —
SQS-based (the directory is `mod.rs` + `sqs.rs`), with a genuine human feature commit
(`feat(s3): add request payer support`) on 2026-08-24. Tier A. Worth watching as a
differentiation input: two of the four OTel receivers we would depend on are advertising for
maintainers.

---

## What this means for the corpus

1. **The Azure policy template is validated by absence.** No public alternative exists, and
   the obvious candidates are deprecated or Log-Analytics-only. Say this explicitly — it is
   a differentiation point, not just an implementation detail.
2. **Fork ALZ's 55 policy definitions for their log-category lists**, not their destination
   logic. Cite them as `reference-architecture`.
3. **OCI is less greenfield than the Notion audit suggested.** `oci_sch_service_connector`
   plus `oci-observability-and-management`'s `sch/` + `audit-logs/` modules is a real
   starting point. Revisit the OCI recommendation before authoring that node.
4. **Never cite a repo without checking `archived` and the last *functional* commit.** Six of
   the first-choice candidates here are dead, and two are Oracle repos that a reasonable
   person would have trusted on name alone.
