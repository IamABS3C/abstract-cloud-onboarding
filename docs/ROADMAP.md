# Roadmap

**Updated 2026-08-25.** What is built, what is next, and what is deliberately deferred.

---

## Built

| Piece | State |
|---|---|
| Corpus schema (`corpus/_schema/node.schema.json`) | Working. Covers decision trees, prereqs-with-scope, console walkthroughs, multi-flavour artifacts, verification, troubleshooting-with-silent-flag, cost, detections, five review lenses, FAQ, tiered references |
| Provenance gate (`ci/validate_corpus.py`) | Working, and has already rejected a real overclaim |
| Notion sync planner (`generators/gen_notion.py`) | Renders + hashes + diffs; emits create/update/skip. Artifacts >4 KB excerpted (first render was 162 KB) |
| `azure.event-hub.source` | Complete through the security lens |
| `docs/CONSOLIDATION.md` | Notion + repo audit, with the merge/supersede verdicts |
| `docs/CANONICAL-SOURCES.md` | Which copy of each IaC artifact is real, every validator run recorded |
| `docs/EXTERNAL-LANDSCAPE.md` | What exists publicly, what is archived, what does not exist |

---

## Next, in order

### 1. ~~Finish the Azure Event Hub node~~ — DONE
All five lenses are folded in (security, cloud architect, DevOps, FinOps, SOC). The node now
carries findings no single reviewer would have produced: three independent paths to unalarmed
data loss, the ACS flat-`action` correction, and the fact that NSG flow logs cannot reach an
Event Hub at all.

### 1b. Apply the fixes the lenses surfaced
Defects 11-14 in the table below are in `Abstract-MS-Azure`, are small, and are worth doing
before the next customer deployment — particularly **14 (no consumer-lag alerting)**, which is
the one that loses data silently.

### 2. Azure policy node — `azure.policy.log-streams`
The highest-value node in the corpus, and the external research explains why: **no public
alternative exists.** ALZ's diagnostic-settings policies are Log-Analytics-only and
deprecated; AVM only covers resources you deploy through AVM. Fork ALZ's 55 policy
definitions for their per-resource-type log-category lists (the expensive part, free) and
swap the destination.

Anchor on Austin's ARM page for the architecture, including the `ListKeys` cross-subscription
insight — but fix the connection-string outputs and the hard-coded `"equals": 8` category count
before it becomes canonical.

### 3. `azure.entra.diagnostics` and `azure.activity-log.subscription`
Both are referenced by the Event Hub node's decision tree and currently dangle. Entra is
also a live gap — a POC recorded Entra sign-in logs being parsed as Activity Logs.

### 4. AWS — cite, do not rebuild
An AWS hub with a 15-scenario library already exists and is thorough. Add the `Cloud`
property to the existing Scenario Library rather than forking it. Author AWS nodes **only**
for paths the hub does not cover.

### 5. GCP — CORE DONE, polish next
`gcp.pubsub.audit-logs` (the org-wide aggregated sink — the whole of GCP through one pipe) and
`gcp.gcs.pubsub-notifications` are authored, plus `corpus/gcp/_gcp-source-catalog.md` covering
every collectable GCP surface tiered by security value per GB.

**All GCP artifacts are `schema-reviewed`, not `validated`** — there are no GCP credentials on
this machine, so nothing has been executed, planned or linted against a live project. The gate
enforced that honestly: it rejected the node when it claimed `validated`. Raising the tier needs
a sandbox project and `terraform validate && plan` plus a gcloud dry run.

Still to do for GCP:
- **Fix the live Publisher/Subscriber doc error** (defect 2) — highest priority, it is harming
  customers today.
- Nodes for the org-level IAM audit config (the Data Access decision as its own node), Security
  Command Center findings via NotificationConfig, and Google Workspace.
- `unverified:` items flagged in the catalogue: SCC finding-shape parser support, Policy Denied
  billing treatment, Access Transparency prerequisites, BigQuery INFORMATION_SCHEMA as a
  cheaper alternative to Data Access, the per-bucket notification-config limit, and the
  Workspace-audit-sharing-to-Cloud-Logging coverage question.

### 5b. GCP — the original note, retained
The Pub/Sub page tells customers to grant **Publisher**; Abstract pulls and needs
**Subscriber**. Fix the page before authoring anything that cites it. Then the org-level
aggregated sink node, which is GCP's biggest simplification and the cheapest win of the four
clouds.

### 6. OCI — revisit before authoring
The Notion audit found a total void. The external research found `oci_sch_service_connector`
is a real provider resource and `oracle-quickstart/oci-observability-and-management` ships
`modules/sch/` + `modules/audit-logs/`, actively maintained. That is a better starting point
than the Function-relay workaround currently recommended in the CRA capability doc. **Do not
author the OCI node until that is re-grounded** — it is the highest fabrication-risk area in
the corpus.

### 7. The interactive builder
Deferred deliberately until the corpus has enough nodes to be worth navigating. It generates
from the same YAML; building it against one node would be building a UI for a demo.

---

## Deferred, with reasons

**The FAQ page** — accumulates from node `faq` blocks. Needs nodes first.

**The troubleshooting database** — same. The `silent: true` flag is the interesting axis;
a database of three entries is not.

**A versioned Terraform module registry** — a real gap (IaC currently lives pasted in Notion
page bodies), but it is a distribution problem, not a knowledge problem, and it should not
block the corpus.

---

## Open defects this work uncovered

Tracked here because they affect customers now and should not wait for a corpus release.
Detail in `docs/CONSOLIDATION.md` and `docs/CANONICAL-SOURCES.md`.

| # | Defect | Severity |
|---|---|---|
| 1 | Launchpad's Terraform path ships an **unhardened `s3:ListBucket`** and no sibling-prefix guard, while its own CloudFormation path is hardened. Customer-facing | **High** |
| 2 | GCP Pub/Sub page instructs customers to grant **Publisher** instead of Subscriber — guaranteed `PERMISSION_DENIED` | **High** |
| 3 | VPC Flow Lambda **deletes and recreates every flow log daily** on the reconcile path — coverage gap every 24h | **High** |
| 4 | ARM Template 1 emits **connection strings as deployment outputs**, readable by anyone with Reader on the RG | **High** |
| 5 | `fleet_deployment/iac.py` emits **Terraform that cannot parse** on all three clouds | Medium |
| 6 | `splunk-migrate-fargate.yaml` has a **duplicate `Description`** — cfn-lint exit 2 | Medium |
| 7 | Azure template's `safeMode: true` **silently discards `allowedIpRanges`** | Medium |
| 8 | `abstract-ms-provisioner` README claims Application Administrator can grant consent; Microsoft Graph **application** permissions need Privileged Role Administrator or Global Admin | Medium |
| 9 | Sentinel Content Hub wizard collects an **API key the template has no parameter to receive** | Medium |
| 10 | 20 unpushed commits exist only in a nested clone | Low, but irrecoverable if mishandled |
| 11 | **`Deploy-AbstractEventHub.ps1` validates ranges the Bicep rejects** — `[ValidateRange(1,1024)] $PartitionCount` and `[ValidateRange(1,90)] $RetentionDays` vs the template's `@maxValue(32)` and `@maxValue(7)`. Confirmed by reading both files. The script accepts the value, then ARM rejects the deployment — a failure that looks like a platform fault rather than a wrapper bug | Medium · **FIXED** 2026-08-25 (branch `fix/review-findings-2026-08-25`) — ranges aligned to 32/7 with a comment explaining why |
| 12 | **The same script's default Activity Log categories include `ResourceHealth`, `Alert`, `Autoscale`, `Recommendation`** — high volume, effectively zero detection value. Confirmed at line 546. Customers pay to ingest them by default | Medium · **FIXED** — Alert/Autoscale/Recommendation/ResourceHealth removed from the defaults; Administrative/Security/ServiceHealth/Policy retained |
| 13 | `capacity` carries `@maxValue(40)`, which is the Standard TU ceiling — it does not apply to Premium, whose Processing Units cap at 16. The template header also lists PUs as "1/2/4/8/16"; the real set is 1/2/4/6/8/10/12/16 | Low · **FIXED** — header PU list corrected to 1/2/4/6/8/10/12/16, param doc notes the @maxValue(40) is the Standard ceiling, and a Premium PU guard added to the script |
| 14 | **No consumer-lag alerting anywhere.** Event Hubs publishes no lag metric, so a stopped consumer shows as healthy `IncomingMessages` with zero `OutgoingBytes`. Nothing in the repo alerts on this, and a metric alert on a sparse Sum may never fire at all — it needs a log-search rule whose KQL always returns a row | **High** · **FIXED** — new `pipeline-health-alerts` template (10th in the repo), all gates green |

---

## Facts that changed the corpus, found by the review lenses

Recorded because each one invalidated something previously written, and because they are the
kind of thing that gets re-asserted from memory later.

| Finding | Consequence |
|---|---|
| **There is no `event.action` in ACS.** `azure_eventhub` 0.7.1 maps `operationName` to a FLAT `action` field | Both Azure nodes carried the wrong field name. Corrected. Any rule written against `event.action` matches nothing |
| **`event.category` is a dynamic text field** where `term`/`match` silently return zero | Detection queries must use `query_string`. Same class as the known StreamViewer trap |
| **NSG and VNet flow logs cannot reach an Event Hub at all** — the `flowLogs` resource has a required `storageId` and no Event Hub property | Azure's biggest-volume source is simply not on this path. Do not size for it. NSG flow logs also retire 2027-09-30 |
| **Retention is capped by 84 GB per throughput unit**, not just by days | A 1-TU namespace does not hold 7 days of anything meaningful. Retention and TU count are coupled — sizing one without the other is wrong |
| **Zone redundancy is automatic and free on Standard/Premium** | The absent `zoneRedundant` property is NOT a gap — a naive review would flag it. The real availability gap is the `Standard_LRS` checkpoint account |
| **Partition count is immutable on Basic and Standard**; only Premium/Dedicated allow increase-never-decrease | Over-provision at creation. Partitions are free — billing follows TUs/PUs |
| **ARM Incremental mode is additive-only** | Dropping a hub from `hubSources` does not delete it. Renaming orphans it *and* every integration pointed at it |
| **Auto-Inflate never scales back down** (Microsoft's own wording), and Capture is metered per TU | One spike permanently ratchets two bill lines. Template ships a 20x ceiling with no alert |
| **A lost checkpoint container resumes from the default position** — if that is "latest", buffered data is silently skipped | Third independent path to unalarmed data loss. Kafka ingestion mode removes it |
| **Entra first-data delay is 24 hours to 3 days**, not 90 minutes (which is the Azure-resource figure) | Do not declare an Entra setting broken on day one |
| **Deepest Entra parsing is on the `microsoft_graph_api` poll, not Event Hub**, and needs Entra P1 | Roughly half a serious Entra detection set is not reachable through this node at all |
| **Microsoft ships 140 built-in `DS_EH_*` Event Hub policies + 2 initiatives** — a DIFFERENT catalogue from ALZ's deprecated Log-Analytics-only set | **Corrected my own earlier claim.** Do not fork 140 policies. The template already used the built-ins; my write-up overstated the gap |
| **New Azure subscriptions land in the Tenant Root Group by default** | A child-MG assignment is NOT automatic for future subscriptions unless the customer's vending process places them there. This weakens the headline "future subscriptions are automatic" claim and must be said |
| **Azure remediation is per member policy** — 140 tasks for the allLogs initiative — and the portal one-click path is subscription-only | "Run a remediation task" is not one action at estate scale |
| **Policy identity roles are auto-granted ONLY via the portal** | Every IaC-driven deployment must hand-grant on the out-of-scope Event Hub namespace |
| **AWS StackSets auto-deploy ignores account-level targeting filters and drops parameter overrides** for newly added accounts | A new account can join and get the stack with the wrong parameters |
| **StackSets can report `SUCCEEDED` while instances failed** inside the failure tolerance | Alert on `FailedStackInstancesCount`, never on operation status |
| **An AWS org trail is created successfully even when the bucket policy is wrong** | Provisioning success proves nothing; every runbook must end with `get-trail-status` |
| **GCP's writer-identity failure is NOT fully silent** — GCP emits `exports/error_count`, a `sink_error` log, and a daily `[ACTION REQUIRED]` email | Corrects the assumption in my brief. GCP is the only cloud of the four with a first-class health signal for this exact failure |
| **OCI has a compartment-tree-wide selector**: `logGroupId: "_Audit_Include_Subcompartment"` | Documented only in an Oracle Learn tutorial, not the console reference. But there is **no cross-region connector**, cross-tenancy is CLI-only, and non-audit log groups are enumerated per group |
| **OCI S3-compat has no `PutBucketNotification`** | An S3+SQS collector **cannot** be repointed at OCI. The consumer must be a Kafka client against OCI Streaming. Settles the OCI transport question |

---

## Competitive gaps — ready to file as Linear issues

From the 12-vendor teardown in `docs/reviews/competitor-onboarding.md`. Each names the
competitor doing it better as evidence. Ordered by how directly the evidence indicts us.

| # | Gap | Evidence | Note |
|---|---|---|---|
| **1** | **The wizard regenerates the External ID on every pass**, blocking split Security/DevOps teams | **No competitor of twelve does this.** Customer-supplied at Cribl, Elastic, Devo, Exabeam; derived from a value the customer already holds at Sumo and Sentinel; vendor-minted but explicitly stable at Datadog ("not regenerated for 48 hours"). **Devo is the sharpest indictment** — it publishes its principal as a documented constant and lets the customer invent the External ID, so a cloud team can finish the whole AWS lane from the docs before anyone logs in | **This is a UI defect, not a missing capability** — the API path already works and the Launchpad depends on it. Should be cheap |
| **2** | **No StackSet or org-wide deploy** | `grep -rn "StackSet"` across the Launchpad returns nothing; it exists only as a catalogued scenario. Splunk Data Manager, Datadog and Wiz all ship one — Wiz's is service-managed **with auto-deployment**, so future accounts self-enrol | Honour two gotchas our own catalog already records: service-managed StackSets never deploy to the management account, and overlap detection is needed |
| **3** | **No OIDC / web-identity federation for AWS** | Sentinel has **removed** `sts:ExternalId` entirely in favour of `AssumeRoleWithWebIdentity`. Elastic goes further with an agentless OIDC issuer plus `sts:SourceIdentity` pinned to the resource ID | Cheapest first increment: adopt Elastic's `sts:SourceIdentity` as a *second* condition alongside the existing External ID — hardens today's model with no new IdP |
| **4** | **No GCP Workload Identity Federation** | Panther, Sentinel and Datadog all support it; Datadog has **deprecated** service-account keys outright | Matches the gap already found on the GCP Pub/Sub source (static SA key, three fields, no WIF). `corpus/gcp/` is empty, so greenfield |
| **5** | **No pre-ingest cost or volume estimation** | Sentinel ships an estimator. The more copyable idea is Google SecOps' export-filter dry run — compose the filter, Run Query, verify the matched logs, *then* commit | Nearly empty column across the whole field — a differentiation opportunity as much as a gap |
| **6** | **No named, reusable connection object** — trust is re-established per config | Elastic's cloud connectors are named and reusable (`aws-prod`, `aws-testing`); CrowdStrike does the same via `config_id` | Also shrinks gap 1's blast radius: the External ID would belong to a durable object rather than a wizard session |
| **7** | **No multi-hop / split-credential AssumeRole** for the queue vs the bucket | Cribl supports independent 3-hop chains for S3 and SQS separately, explicitly for "queue in the security account, buckets in N workload accounts" | That is exactly the topology our multi-account customers have |
| **8** | **No customer-facing schema inference** | Panther infers schemas from an uploaded sample, live S3/HTTP data, historical S3, or a CLI | We have the engine (`parser-scaffold`), it is just engineer-facing |
| **9** | No content-sniffed decompression; no source-side ingest-lag instrumentation | Panther sniffs **file content, not extension**. Cribl stamps the raw S3 event so latency = `eventTime` vs `_time` | Given a past engagement where a 124-minute lag read as a total outage, per-object lag instrumentation is worth more to us than to most |
| **10** | Onboarding artifacts ship no dry run | Splunk deploys ARM in `what-if` mode | Minor; listed last deliberately |

**A gap that turned out to be a win, worth recording so it is not re-raised.** Azure federation
was assumed to be a gap. It is not: our corpus already treats the Entra service-principal path
as first-class and preferred, with a purpose-made least-privilege SAS rule where SAS is
unavoidable. Measured against this field that is ahead — Sumo terminates in a pasted SAS primary
key, Panther in a SAS or long-lived client secret, Splunk in an SP secret, and Google SecOps'
Event Hub path has **no federation arm at all**. Only Cribl matches us, with Entra SP plus
**certificate auth** — the one increment worth taking from them.

**Where we genuinely lead**, stated narrowly enough to survive scrutiny: a **per-tenant** AWS
assume-role principal (Datadog, Sumo, Devo and Sentinel-legacy all use one shared account for
every customer; Panther trusts `:root` with **no External ID at all**) — though note federation
removes that problem entirely while a per-tenant principal only narrows it, which is what gap 3
asks us to close. Also: a **versioned machine-readable handoff contract** between the two teams,
which nobody else publishes; **five IaC renderings** from one input including OIDC-based CI,
where the nearest competitor ships two; **fail-fast validation via a real AssumeRole** at create
time; and **ingest-time normalization**, which puts us with Elastic, Chronicle, Panther and Sumo
and ahead of Splunk (CIM is explicitly search-time) and Cribl (no ingest normalization at all).
ACS-not-OCSF is a design choice, not a win — the win is normalizing at ingest rather than
deferring the cost to every query forever.

---

## Fixed in the 2026-08-26 "fix it all" pass

| Item | What actually happened |
|---|---|
| **BLOCKER shipped to customers.** `main` was serving `rights: ["Send"]` on the diagnostics rule — the fix existed only on an unmerged branch. Deploy-to-Azure buttons published that day would have given customers one-click deployment of a template that creates the setting and collects nothing | Merged and pushed. All 10 templates now live on `main`; `pipeline-health-alerts` was 404 before this |
| **Invented URL parameters.** My first button generator emitted `createUIDefinitionUri` and `uiFormDefinitionUri`. Microsoft documents **neither** for this button — the format is only `#create/Microsoft.Template/uri/<encoded>`, and `uiFormDefinition` belongs to *template specs*, not Deploy buttons | Re-grounded against Microsoft's own page. Scope comes from the template `$schema`; the generator now asserts schema-matches-declared-scope, with a negative control proving it catches a mismatch |
| **492 of 564 Azure stencils were malformed** — stored as file paths (`mscae/ADFS`) rather than shape names (`mxgraph.mscae.cloud.adfs`). Every Azure icon rendered as a blank white square **while passing the catalog's own existence check**. The failure the catalog exists to prevent, hiding inside the catalog | Re-extracted from the draw.io bundle and verified by render size against a fake negative control (909 b baseline; real shapes 1.9–3.4 KB). **The original verifier counted path primitives, which these stencils do not emit — so it reported a false negative on every Azure name** |
| **`silent:` over-applied** — 29 of 52, the majority on 5 of 7 nodes | Re-classified to 15, no node above 40%, against a strict rule: zero events **and** no error signal. A wrong-but-discoverable result, a state the platform reports, or a cost surprise is not silent. Gate warns above 50% |
| **Review lenses unreadable** — mean grade 15.2, worst 25.1, an 86-word sentence, every lens one unbroken paragraph | Six worst rewritten; mean now **13.8**, longest sentence 65 w. Gate warns on grade >17, sentences >45 w, and single-paragraph lenses — which is why the warning count rose to 45. That number is the remaining editorial debt, stated rather than hidden |
| Console walkthroughs had **no image field at all** | Schema, gate, renderer and uploader added. Licence terms are enforced per image, not per page |
| Registry `assets` map held a **local path** under a non-asset key | Moved to `meta`; `notion_asset_url()` now refuses anything that is not `file-upload://` or `https://` |
| Hub database was still `inline="false"` under text promising "views below" | Now inline. Three saved views given a heading instead of dangling after the registry |
| Hub still asserted **"no consumer-lag metric at all"** — a claim disproved the day before | Corrected on the live page |

**Deploy-to-Azure buttons are live on the hub**, in four scope tabs, all 10 verified 200 against `main`.

> **The merge is publication, NOT promotion.** `db57414` reached `main` on the strength of
> `json-lint`, `secrets-scan` and a Bicep↔ARM drift check. **None of those exercise
> `rights: [...]` on the diagnostics rule.** The whole reason `ManageSendListen` is the
> default is that Send-only *might* be rejected — and the reverse was never established
> either. So the template's tier is unchanged and **both** arms stay `unverified:` until
> someone deploys against a real tenant. Validates ≠ deploys, and `main` being current is
> not evidence it works.

> **The hub's button section is hand-placed.** It was authored from `dist/deploy-buttons.json`
> but nothing regenerates it onto the page, so **adding an 11th template will not appear
> there** — the hub silently falls behind. Re-run `gen_deploy_buttons.py` and update the
> section by hand, or teach the generator to emit the block.

**All 7 nodes now carry a path diagram**, and **all 7 live pages carry a console walkthrough** — none of them had one before, which was the single most visible gap against "no guided experience".

**The review-lens editorial pass is complete.**

| | Start of day | Now |
|---|---|---|
| Mean grade | 15.2 | **13.6** |
| Worst lens | 25.1 | **16.0** |
| Longest sentence | 86 w | **41 w** |
| Single-paragraph lenses | 35 of 35 | **0** |

Warnings fell 45 → 4, and the 4 remaining are the original informational tier notes, not editorial debt.

**The readability metric was itself wrong and was fixed first.** It split only on `[.!?]`, so a markdown bullet list — which rarely ends in a full stop — measured as ONE sentence. That flagged an already-well-structured lens at 72 words. Measure the prose, not the formatting; otherwise the gate makes you damage good writing to satisfy it.

**The consumer-lag absolute turned out to be in five places, not one.** Corrected in `azure.event-hub.source` (devops lens), `azure.event-hub.health-alerts` (summary), the hub, a design-doc mockup, and two live page sections. A retracted claim propagates further than the retraction does — grep for it, do not fix the instance you happened to see.

### The generator could not reproduce its own pages — fixed

**This is the most consequential finding of the pass, and it invalidated the instruction printed on every page footer.**

Every path page ends with *"Do not edit this page — edit the corpus and re-sync."* But the generator produced **no `<columns>` at all** and emitted plain `>` blockquotes in six places where the live pages carry callouts. So a re-sync would have **flattened the Review section from a two-column layout into a single stack** and downgraded six callouts. The documented workflow was actively destructive, which is why every correction in this pass had to be hand-patched onto Notion instead.

A third defect made it worse: `callout()` tab-indented only the **first** line it was given. A multi-paragraph review lens arrives as one string containing newlines, so everything after the first paragraph would have **silently escaped the callout** and rendered as loose page blocks. That bug only became reachable once the lenses were rewritten into paragraphs — the editorial pass would have broken every Review section on its first sync.

All three fixed. The generator now emits `columns()`, callouts instead of blockquotes, and indents every line. Verified: 10 callouts, 2 column pairs, **0 blockquotes**, image and walkthrough intact, zero `/Users/` paths.

### The consumer-lag absolute was in SEVEN places

I corrected it once, said so, and it kept reappearing: the `azure.event-hub.source` devops lens, its troubleshooting entry, the `health-alerts` summary, the `health-alerts` FAQ, a reference note, the hub page, and a design-doc mockup — plus two more copies on live pages, one of which also still described 84 GB as a hard cap in two further places.

**A retracted claim propagates further than the retraction.** Grep for the claim; never fix only the instance you happened to see. Every corpus instance is now tier-scoped, verified by a regex sweep with the qualified forms excluded.

### Still open after this pass

| Item | Why |
|---|---|
| **Azure/GCP scenario libraries** — 15 shapes each | Untouched. Still the biggest net-new content gap, and it needs a `Cloud` property added to an AWS Scenario Library **this repo does not own** |
| **Tier A/B/C restructure** | Not started. `subpages` is now node-scoped so the duplicate-21-pages trap is closed, but the generator does not read or write it yet |
| **Live pages carry the OLD review-lens prose** | All 30 lenses were rewritten in the corpus; only one was hand-patched onto Notion. Facts on the live pages are correct — the stale consumer-lag and 84-GB claims were fixed in place — but the prose is still the pre-editorial wall of text. **A full re-sync is now SAFE to run** (it was not, before the generator fix) and is the single next action. Run `--plan`, sync, then `--record`, which has never been run and is why the registry hashes still describe the pre-diagram state |
| **23 lenses still single-paragraph** | Now measured by the gate rather than asserted |
| **Two `unverified:` items** | Need live credentials. Not fixable here |
| **Model Forge collision** | Needs a human decision. Both pages stay read-only |
| **Portal screenshots** | Blocked on a purpose-built demo tenant — a real tenant breaches Microsoft's no-identifiable-individual and no-third-party-content conditions, and the edits that would fix that are themselves prohibited. See `docs/IMAGE-SOURCING.md` |

---

## Outstanding from the discipline review (2026-08-26)

Six reviews landed in `docs/design/`. What is fixed, and what is not.

**Fixed and verified**

| Defect | Fix |
|---|---|
| Database block was `inline="false"` — all three board views **invisible** while the page promised "filtered views below". The single largest cause of "no tabs or menus or anything" | Three live inline views on the hub, aimed at what an SE needs mid-call |
| Every excerpted artifact published an **absolute local path** (`/Users/mherbert/…/Abstract-MS-Azure ` — with the stray trailing space) onto customer-visible pages | `public_ref()` maps known public repos to GitHub URLs and otherwise emits basename only. Verified: **zero** `/Users/` occurrences across all 7 pages |
| `azure.policy.log-streams` rendered `✅ Yes` in the page body while its database row computed `Conditional` — **from the same field, on the same screen** | One shared `covers_future()` used by both. Verified body/row agreement on all 7 |
| `bicep` code blocks were **silently rewritten to `javascript`** by Notion | Mapped to `typescript` deliberately. Whole LANG map audited — nothing else was wrong |
| Two nodes **contradicted each other** on the Event Hub region rule | Resolved: it is a platform rejection, not a cost trade-off, and applies only to regional sources |
| GCP `writer_identity` used a ternary safe only because a validation block constrains the variable | `one()`/`coalesce`, which cannot be broken by a later edit |
| The **84 GB-per-TU retention cap** existed only inside two review lenses | Promoted into `quotas_limits` and the sizing guidance |
| This repo's own contract wrongly said chart views were browser-only | Corrected; `dashboard` still unverified |

**Rejected after checking**

- `_excerpt()` was reported to truncate artifacts with no notice. It emits **two** — an italic note with the full character and line count, and a `# ... N more lines` marker inside the block. Verified in rendered output; no change made.

**Fixed from the technical-accuracy audit (2026-08-26)**

| Finding | Action |
|---|---|
| **BLOCKER — `rights: ['Send']` on the diagnostics rule.** Microsoft documents Manage+Send+Listen as required for Event Hubs streaming, and this rule's id is consumed by the Activity Log, Entra AND both policy templates. If enforced, **every Azure path fails identically as "setting created, no data"** | Parameterised, defaulting to the documented set. `SendOnly` stays selectable for whoever live-tests it. The over-grant is stated plainly rather than glossed — Manage is close in power to `RootManageSharedAccessKey` and we no longer claim producer-side least privilege |
| **84 GB/TU is a billed-overage ALLOWANCE, not a cap** — I had promoted the wrong version of this into `quotas_limits` an hour earlier, describing silent data loss where the real outcome is a surprise bill | Corrected in all four places. The clock is the hard limit; the 84 GB is the expensive one |
| **"No consumer-lag metric of any kind" is refuted** — `ConsumerLag` exists as an ApplicationMetricsLogs field on Premium/Dedicated. I was using an absolute claim to argue *against* Premium when it is actually an argument *for* it | Narrowed to "on Standard" across both nodes, with the Premium capability named |
| **Two nodes gave opposite answers on Entra P1/P2** — I corrected the Entra node and never updated `azure.event-hub.source`, which still said sign-in logs need P1 | Corrected, and it now defers to the Entra node explicitly rather than restating |
| **`enable_dead_letter = true` was a silent no-op** in the Terraform I shipped that morning — it created the topic and never referenced it in a `dead_letter_policy` | Policy wired, plus the Pub/Sub **service-agent** IAM that dead-lettering actually requires, plus a 5–100 bound on delivery attempts. `tofu validate` clean |

**Cleared — do not "fix" these**

- The `sink_scope` conditional in the GCP module. Three independent checks cleared it: `terraform_data` positive/negative controls, an HCL-source pass across four versions, and a parallel review. It is safe *because* a validation block constrains the variable, and it now uses `one()`/`coalesce` so a later edit cannot break it.
- `_excerpt()` truncation notices. Reported missing; there are two. Verified in rendered output.

**Outstanding — not quietly fixed**

| Item | Why it is still open |
|---|---|
| **`silent:` flag is over-applied** — the majority on 5 of 7 nodes, so the sort no longer discriminates | Re-classifying 52 entries is a judgement call per entry. Needs a pass separating "zero events, no error" from "wrong result, discoverable" |
| **Review lenses are the actual readability problem** — grade 16.8 vs 11.4 for the rest, with 86-, 71- and 70-word sentences as single unbroken paragraphs (`reviews.finops` on the Event Hub node is 267 words in one paragraph). `troubleshooting` at grade 10.3 is the best writing in the repo and should be the house standard | A `render()` change plus a corpus editorial pass |
| **`Deploy it as code` is the largest section on every page** (34.3% of the policy node) and is truncated code the page itself says not to use | Tier A/B/C restructure. **Must ship with a `subpages` registry extension or the next sync duplicates 21 pages** |
| **Tier A/B/C page restructure** — would take the Azure node from 7,852 words to ~350 plus 9 toggles | Same subpage-registry dependency |
| **Azure and GCP scenario libraries** — 15 shapes each, modelled on the existing AWS library | Biggest net-new content gap. Extending the AWS Scenario Library schema edits a surface this repo does not own |
| **HTML-block hero** | Creation works, but files containing a literal `<script>` are **403-blocked by Cloudflare** (verified with a `<scr1pt>` positive control). Whether CSS renders at all is **unverified** — the Playwright profile was locked by a parallel session |
| **Two `unverified:` items gate customer claims, and each needs one live test** | (1) whether `Send`-only actually delivers — determines if the least-privilege claim can ever be made; (2) whether `roles/pubsub.subscriber` alone suffices for Abstract's Pub/Sub connector. The role does **not** include `pubsub.subscriptions.get`, and that failure would masquerade as exactly the publisher-vs-subscriber bug the GCP node exists to warn about |
| **`abstract-cloud-onboarding` has no git remote** | So GCP artifacts have no public URL and GCP delivery stays copy-paste. Azure's Deploy-to-Azure buttons work because that repo *is* public — verified, raw URLs return 200 |

---

## Note on method

The parallel-agent fan-out worked, but roughly half the agents died on a session limit
mid-flight. The two that completed — the Notion audit and the repo IaC audit — produced
findings that changed the plan (AWS is not greenfield; three copies of the CFN templates are
byte-identical; the Launchpad ships two different IAM postures). Both were written to disk
immediately on arrival, which is why they survived.

**When re-running the remaining lenses: have each agent write its report to
`docs/reviews/<lens>-<node>.md` itself, rather than returning it in the final message.** A
report that exists only in a completion notification is lost if the session ends first.
