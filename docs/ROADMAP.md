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

### 1. Finish the Azure Event Hub node
Three review lenses are still missing — cloud architect, DevOps, FinOps, SOC. The security
lens landed and materially improved the node; the others were killed by a session limit
mid-flight and need re-running.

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

### 5. GCP — correct the live error first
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
| 11 | **`Deploy-AbstractEventHub.ps1` validates ranges the Bicep rejects** — `[ValidateRange(1,1024)] $PartitionCount` and `[ValidateRange(1,90)] $RetentionDays` vs the template's `@maxValue(32)` and `@maxValue(7)`. Confirmed by reading both files. The script accepts the value, then ARM rejects the deployment — a failure that looks like a platform fault rather than a wrapper bug | Medium |
| 12 | **The same script's default Activity Log categories include `ResourceHealth`, `Alert`, `Autoscale`, `Recommendation`** — high volume, effectively zero detection value. Confirmed at line 546. Customers pay to ingest them by default | Medium |
| 13 | `capacity` carries `@maxValue(40)`, which is the Standard TU ceiling — it does not apply to Premium, whose Processing Units cap at 16. The template header also lists PUs as "1/2/4/8/16"; the real set is 1/2/4/6/8/10/12/16 | Low |
| 14 | **No consumer-lag alerting anywhere.** Event Hubs publishes no lag metric, so a stopped consumer shows as healthy `IncomingMessages` with zero `OutgoingBytes`. Nothing in the repo alerts on this, and a metric alert on a sparse Sum may never fire at all — it needs a log-search rule whose KQL always returns a row | **High** |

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

## Note on method

The parallel-agent fan-out worked, but roughly half the agents died on a session limit
mid-flight. The two that completed — the Notion audit and the repo IaC audit — produced
findings that changed the plan (AWS is not greenfield; three copies of the CFN templates are
byte-identical; the Launchpad ships two different IAM postures). Both were written to disk
immediately on arrival, which is why they survived.

**When re-running the remaining lenses: have each agent write its report to
`docs/reviews/<lens>-<node>.md` itself, rather than returning it in the final message.** A
report that exists only in a completion notification is lost if the session ends first.
