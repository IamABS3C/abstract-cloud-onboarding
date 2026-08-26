# Technical Accuracy Audit — abstract-cloud-onboarding

status: complete — 2026-08-26
auditors: Cloud Architect + Security Engineer (independent pass)
started: 2026-08-25

Scope: `corpus/azure/*.yml`, `corpus/gcp/*.yml` + `_gcp-source-catalog.md`,
`templates/gcp/terraform/*.tf` (new, unreviewed), `docs/EXTERNAL-LANDSCAPE.md`, `docs/ROADMAP.md`.

Method: every claim confirmed or refuted against a cited vendor URL
(learn.microsoft.com / cloud.google.com / registry.terraform.io).
Anything not verifiable is marked `unverified:` rather than guessed.

> ## READ THIS FIRST — this repo was being edited by another session DURING the audit
>
> Discovered at the end of the pass: commit **`a5d109c`** (2026-08-26 05:04:34) landed *while this
> audit was being written* and touched two files under audit —
> `corpus/azure/azure.event-hub.source.yml` and `templates/gcp/terraform/main.tf`. It also committed
> this audit file itself. That is why line references drifted mid-session (the Entra P1 claim moved
> from line 256 to line 273 between two greps of the same file).
>
> **Consequences for anyone acting on this document:**
> 1. **Every `file:line` reference below was re-derived by direct grep at the end of the pass and is
>    correct as of commit `a5d109c`.** They will drift again. **Match on the quoted text, not the
>    line number.** Every correction quotes its exact wrong text for this reason.
> 2. **One finding was already actioned by the parallel session while this ran** — see the F-01
>    addendum. Re-grep before assuming any given item is still open.
> 3. Before editing, coordinate — two sessions writing the same corpus is how F-04, F-36 and F-37
>    (corrections landing in one file and not its duplicates) got created in the first place.

---

## Findings (appended as confirmed)

---

### F-01 — GCP Terraform: the `sink_scope` count-based conditional WORKS (claim confirmed by test)

**File:** `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/templates/gcp/terraform/main.tf`

The pattern under suspicion:

```hcl
locals {
  writer_identity = var.sink_scope == "organization" ? google_logging_organization_sink.abstract[0].writer_identity : google_logging_folder_sink.abstract[0].writer_identity
}
```

When `sink_scope = "organization"`, `google_logging_folder_sink.abstract` has `count = 0`, so the
false branch indexes an empty tuple. The worry was that HCL evaluates BOTH result expressions and
raises `Invalid index`.

**Empirically tested, not reasoned about.** Faithful reproduction using the provider-free built-in
`terraform_data` resource (identical count/conditional shape), OpenTofu v1.12.5, darwin_arm64:

- `tofu plan` + `tofu apply` with `sink_scope=organization` → **succeeds**, `writer_identity = "org-writer-identity"`.
- `tofu plan -var sink_scope=folder` → **succeeds**, plans the folder resource and destroys the org one.
- **Negative control** (proving the test actually exercises the empty-tuple path): the same
  reference *outside* a conditional fails as expected —
  `Error: Invalid index ... terraform_data.folder is empty tuple`.

So the conditional short-circuits and the module is correct here. Repro kept at
`/private/tmp/claude-501/-Users-mherbert--claude/b75436bf-52dd-4ce8-80a1-3a929cc67ea2/scratchpad/cond-test/main.tf`.

**Verdict: CONFIRMED — no change needed.** `one()` / `concat()[0]` would be more defensive but is
not required. Do not "fix" this.

**Residual risk (real, and different from the one suspected):** neither `org_id` nor `folder_id` is
cross-validated against `sink_scope`. Both default to `""`. `sink_scope = "folder"` with
`folder_id` unset produces a provider-level API error at apply time rather than a `terraform validate`
failure. See F-04.

---

### F-02 — GCP Terraform: `enable_dead_letter = true` is a SILENT NO-OP (correctness defect)

**File:** `templates/gcp/terraform/main.tf` lines 60-68, `variables.tf` line 143

`enable_dead_letter` creates a topic and nothing else:

```hcl
resource "google_pubsub_topic" "dead_letter" {
  count   = var.enable_dead_letter ? 1 : 0
  ...
}
```

Verified by exhaustive grep of the whole repo — `dead_letter_policy` appears **nowhere**:

```
$ grep -rn "dead_letter" templates/ corpus/ docs/
templates/gcp/terraform/variables.tf:143:variable "enable_dead_letter" {
templates/gcp/terraform/main.tf:62:resource "google_pubsub_topic" "dead_letter" {
templates/gcp/terraform/main.tf:63:  count   = var.enable_dead_letter ? 1 : 0
```

The subscription never declares `dead_letter_policy { dead_letter_topic = ..., max_delivery_attempts = ... }`,
so setting the flag to `true` creates an **orphan topic that nothing publishes to**, bills for nothing,
and produces exactly the outcome the variable's own docstring warns against — the operator believes
undeliverable messages are being captured, and they are not. There is also no output exposing the
DLQ topic, so nothing can alert on its depth.

This is worse than the flag not existing. It is a false assurance in a security-log pipeline.

A DLQ on Pub/Sub is also not a one-liner: it needs `dead_letter_policy` on the subscription **plus**
two IAM grants to the Pub/Sub service agent (`service-<PROJECT_NUMBER>@gcp-sa-pubsub.iam.gserviceaccount.com`)
— publisher on the dead-letter topic and subscriber on the source subscription. None of that is present.

**CORRECTION REQUIRED.** Either wire it fully (policy + both service-agent grants + a DLQ topic output
+ the `enable_dead_letter` note pointing at the alert), or delete the variable and the resource and say
in the node that DLQ is out of scope. Do not ship the half.

---

### F-03 — GCP Terraform: a plausible variable combination routes THE ENTIRE ORG's logs

**Files:** `templates/gcp/terraform/locals.tf`, `variables.tf`

```hcl
assembled_filter = join("\n  OR ", concat(local.audit_clauses, local.platform_clauses))
effective_filter = var.custom_filter != "" ? var.custom_filter : local.assembled_filter
```

`audit_streams = []` is **accepted** by the validation (it checks membership, not length):

```hcl
condition = length([for s in var.audit_streams : s if !contains([...], s)]) == 0
```

An empty list satisfies that. With `audit_streams = []`, `platform_log_filters = []` (the default) and
`custom_filter = ""` (the default), `effective_filter` evaluates to the **empty string** — and an empty
Log Router sink filter matches *every* log entry in scope. Combined with the module's default
`sink_scope = "organization"` + `include_children = true`, one plausible edit (a customer trimming
`audit_streams` to move the decision into `platform_log_filters` and forgetting to populate it) exports
the entire organization's Cloud Logging volume — including GKE container stdout, which the module's own
docstring says it "deliberately EXCLUDES" — into Pub/Sub and then into Abstract, billed on both sides.

The blast radius is a cost and data-governance incident, and nothing in the module stops it or warns.

**CORRECTION REQUIRED.** Add a guard. Either a `precondition` / validation that
`effective_filter` is non-empty, or a validation that
`length(var.audit_streams) + length(var.platform_log_filters) > 0 || var.custom_filter != ""`.
The `effective_filter` output is good but is read *after* the damage is planned.

---

### F-04 — CONTRADICTION between two corpus nodes on Entra licensing (customer-facing, high)

`corpus/azure/azure.event-hub.source.yml` **line 273** still carries the claim the project
already decided was wrong:

> `NOT need Global Administrator. Entra ID P1/P2 licensing is also required for sign-in logs.`

`corpus/azure/azure.entra.diagnostics.yml` line 166 says the opposite:

> `"Entra ID P1/P2 for ProvisioningLogs and MicrosoftGraphActivityLogs; P2 for the ID Protection risk categories. AuditLogs and SignInLogs are available on Free."`

and line 231 explicitly records the correction:

> `The licensing notes in this template were CORRECTED on 2026-08-26: they previously claimed Entra ID P1/P2 for the sign-in categories, which is not documented.`

The internal research backing the correction is rigorous and worth preserving —
`docs/reviews/entra-log-categories.md` lines 95-108 record a *negative* search
("All 80 files in `docs/identity/monitoring-health/` were grepped for `P1`/`P2`/`premium
license`; no such statement exists") and separate the true nearby statement (P1/P2 for
*accessing sign-in reports* / the Graph API download) from the false one (P1/P2 for the export
category). `docs/reviews/silent-failures-and-tuning.md` lines 1042-1051 goes further and splits
the verdict correctly: **VERIFIED** that P1/P2 is required to ingest sign-in logs into
*Microsoft Sentinel*, `unverified:` for the generic Entra → Event Hub path.

**CORRECTION REQUIRED** — `corpus/azure/azure.event-hub.source.yml:273`. The Event Hub node was
not updated when the Entra node was. Two nodes in the same corpus give a customer opposite
answers to a licensing question that changes what they have to buy. Replace with the Entra
node's wording, and keep the Sentinel-vs-Event-Hub distinction, because that is almost certainly
the origin of the industry-wide misconception.

---

### F-05 — GCP Terraform: `sink_scope` has no companion validation on `org_id` / `folder_id`

**File:** `templates/gcp/terraform/variables.tf`

`sink_scope` is validated (`contains(["organization","folder"], ...)`) but `org_id` and
`folder_id` both default to `""` and neither is cross-checked against it. `log_project` gets a
`length() > 0` validation; the two identifiers that actually determine the sink's scope do not.

Consequence: `sink_scope = "folder"` with `folder_id` unset passes `tofu validate` and fails at
apply time as a provider/API error, after the topic and subscription have already been created —
a partial apply on a security pipeline. Same for `organization` with `org_id` unset.

**CORRECTION REQUIRED (low effort, real).** Add a cross-field check. Either variable-level
validations, or a `lifecycle { precondition }` on each sink resource:

```hcl
precondition {
  condition     = var.sink_scope != "organization" || var.org_id != ""
  error_message = "org_id is required when sink_scope = organization."
}
```

Note this is a *different* defect from the one the count-based conditional was suspected of —
see F-01, which held up.

---

## Azure Event Hubs — limits, metrics and arithmetic

### F-06 — "Event Hubs publishes NO consumer-lag metric of any kind" is OVER-CLAIMED (high)

**Appears in (all customer-facing):**
- `corpus/azure/azure.event-hub.source.yml:685` (troubleshooting) — "Event Hubs has **NO** consumer-lag metric."
- `corpus/azure/azure.event-hub.source.yml:785` (cloud_architect review) — "there is **no consumer-lag metric of any kind**, so a stalled reader is invisible"
- `corpus/azure/azure.event-hub.source.yml` (devops review) — "EVENT HUBS HAS NO CONSUMER-LAG METRIC"
- `docs/ROADMAP.md:127` (defect 14) — "Event Hubs publishes no lag metric"
- `docs/reviews/cloud-architect-azure-event-hub.md:534`

**REFUTED as written.** A `ConsumerLag` signal does exist — as a field in the
**ApplicationMetricsLogs** resource-log category, not as an Azure Monitor platform metric:

> "`ConsumerLag` | Indicate the lag between consumers and producers."
> "Application metrics logs are available only in **premium** and **dedicated** tiers."
> "For AMQP consumers, consumer lag is emitted only as long as there are active receivers on the consumer group."
> "If namespace is idle for an hour, then emission of lag metrics stops."
— https://learn.microsoft.com/en-us/azure/event-hubs/monitor-event-hubs-reference

**CONFIRMED narrowly:** no consumer-lag **platform metric** exists. The complete
`Microsoft.EventHub/Namespaces` metric list was enumerated as negative-existence evidence
(https://learn.microsoft.com/en-us/azure/azure-monitor/reference/supported-metrics/microsoft-eventhub-namespaces-metrics):
`ActiveConnections, CaptureBacklog, CapturedBytes, CapturedMessages, ConnectionsClosed,
ConnectionsOpened, IncomingBytes, IncomingMessages, IncomingRequests, NamespaceCpuUsage,
NamespaceMemoryUsage, OutgoingBytes, OutgoingMessages, QuotaExceededErrors, ReplicationLagCount,
ReplicationLagDuration, ServerErrors, Size, SuccessfulRequests, ThrottledRequests, UserErrors`.
The two near-misses are decoys and should be named as such: `CaptureBacklog` is Capture→Blob
backlog, `ReplicationLagCount`/`ReplicationLagDuration` are geo-replication.

**Why this matters more than a wording nit.** The corpus already tells the customer that
*runtime audit logs* are Premium/Dedicated-only and prices that as the reason to move up a tier.
`ConsumerLag` is a **second Premium/Dedicated-only observability capability on the same lever**,
and the corpus is currently arguing the opposite — that lag is unobtainable at any price. That
weakens a genuine Premium upsell and, worse, a customer who finds `ConsumerLag` in the docs will
conclude the rest of the node is unreliable.

**CORRECTION REQUIRED.** Restate as: *no consumer-lag platform metric exists at any tier, so no
metric alert can be built on lag; `ConsumerLag` is available only as an ApplicationMetricsLogs
field on Premium and Dedicated, which requires a diagnostic setting → Log Analytics → log alert.
On Standard the inferential OutgoingBytes-vs-IncomingMessages approach is the only option.*
The inferential defence and the `health-alerts` node remain correct and necessary — the fix is
the absolute "of any kind", not the mitigation.

Related **CONFIRMED**: runtime audit logs are Premium/Dedicated only —
https://learn.microsoft.com/en-us/azure/event-hubs/compare-tiers shows
`Runtime audit logs | N/A | N/A | Yes | Yes`. Claim 14 holds exactly as written.

---

### F-07 — "Retention capped at 84 GB per throughput unit" — the NUMBER is right, "capped" is WRONG (high)

**Appears in:**
- `corpus/azure/azure.event-hub.source.yml:774` — "that window is simultaneously **capped by** 84 GB of event storage PER THROUGHPUT UNIT"
- `docs/ROADMAP.md:141` — "**Retention is capped by 84 GB per throughput unit**, not just by days"
- `docs/reviews/cloud-architect-azure-event-hub.md:457` — "Standard caps at 7 days *and* at 84 GB per TU, **whichever runs out first**"

The 84 GB figure is **CONFIRMED**:
https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-quotas —
`Event storage for retention | 84 GB per TU | 84 GB per TU | 1 TB per PU | 10 TB per CU`.

The 7-day Standard ceiling is **CONFIRMED**:
same page, `Maximum retention period of event data | 1 day | 7 days | 90 days | 90 days`.

But **"capped" / "whichever runs out first" is REFUTED.** It is an included allowance with billed
overage, not a hard ceiling. Verbatim, https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-faq:

> "If the size of the total number of stored events exceeds the storage allowance for the number
> of selected throughput units (84 GB per throughput unit), **the size that exceeds the allowance
> is charged at the published Azure Blob storage rate.**"
> "...the excess storage is billed using Azure Blob storage rates (at the Locally Redundant Storage rate)."

So exceeding 84 GB/TU is a **cost** event, not an eviction or rejection event. The FinOps review
at `docs/reviews/devops-finops-azure-event-hub.md:927,997` gets this RIGHT ("a STEP disguised as
a linear line", "STEP boundary, then linear overage") — it is the *cloud-architect* framing and
the ROADMAP row that overstate it into a data-loss mechanism.

`docs/reviews/cloud-architect-azure-event-hub.md:106` deserves credit for already flagging the
uncertainty honestly — "`unverified:` Learn states the 84 GB/TU quota but does not state the
eviction semantics when the storage cap is reached before the time cap; plan as though the byte
cap wins." **That hedge is now resolved and the guess went the wrong way.** The byte cap does not
win; you get billed.

**CORRECTION REQUIRED** in `azure.event-hub.source.yml:774` and `docs/ROADMAP.md:141`. This
matters because the current text presents a 1-TU namespace as *silently losing data* when the
real outcome is *an unexpected blob-storage line on the bill*. Those need different customer
conversations, and the false one is the more alarming.

---

### F-08 — "1 TB/day at 3x peak needs ~37 TU and ~37 partitions" — method right, number wrong, and the WRONG constraint is billed as the wall

**Appears in:** `corpus/azure/azure.event-hub.source.yml:761` (cost.volume_shape) and
`:837` (finops review), both verbatim: "1 TB/day at 3x peak needs ~37 TU and 37 partitions and
THEREFORE DOES NOT FIT STANDARD AT ALL (40 TU ceiling, 32-partition hard immutable limit)".

**The conclusion holds. Two of the three supporting numbers do not.**

Arithmetic, on the plain decimal reading Microsoft itself uses ("1 MB per second"):
1 TB/day ÷ 86,400 s = **11.57 MB/s** average; × 3 = **34.72 MB/s** → **35 TU**, not 37.
"~37" is only reachable by assuming TiB *and* MiB simultaneously (the full convention band is
34 / 35 / 37 / 39). **Use 35.**

**The 40-TU ceiling is not what breaks first — the 32-partition limit is.** Microsoft documents
per-partition rates and the sizing method
(https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-scalability):

> "**Standard tier**: ~1 MB/s ingress and ~2 MB/s egress per partition"
> "Estimate partitions by dividing your expected ingress and egress by the applicable
> per-partition rates and taking the larger result."

34.72 ÷ 1 = **~35 partitions against a hard maximum of 32**, and partitions are immutable on
Standard. So partitions break at 35 while TUs still have 5 of 40 left. Honest caveat: Microsoft
frames per-partition rates as "a starting point, then validate with load tests", so this is
documented **sizing guidance Standard cannot satisfy** rather than an enforced quota — but it is
still the discriminating constraint and it should lead.

**The bigger omission: the figure is meaningless without an average event size.** The corpus's own
formula is correct — `TU = max(peak MB/s, peak events/s / 1000, peak egress / 2)` — and its middle
term is exactly the axis the worked example then ignores. 1 TU = "1 MB per second **or** 1,000
events per second (**whichever comes first**)". At 34.72 MB/s peak:

| Avg event size | Peak events/s | TU on the events/s axis |
|---|---|---|
| 300 B (typical syslog / security event) | 115,733 | **~116 TU** |
| 1 KB | 34,720 | ~35 TU |
| 4 KB | 8,477 | ~9 TU |

For sub-1 KB security events the event-count axis blows past 40 TU long before bytes do — which
makes the "does not fit Standard" verdict *more* true, not less, but by a factor the current text
cannot defend if a customer's architect checks it.

**CORRECTION REQUIRED.** Change `~37 TU` → `~35 TU at 1 KB average event size`; lead with the
32-partition wall as the binding constraint; state the event-size assumption every time a TU
number is quoted. The verdict "does not fit Standard" is **CONFIRMED** and should be kept.

Also **CONFIRMED and unchanged**: 1 TU = 1 MB/s or 1,000 events/s ingress. One addition — egress
is "*Up to 2 MB per second or 4,096 events per second*"; the corpus's `peak egress / 2` term
captures the byte half but not the 4,096 events/s cap.

---

### F-09 — Compacted event hub: the mechanism is documented, the Azure Monitor incompatibility is an INFERENCE presented as fact

**Appears in:**
- `corpus/azure/azure.event-hub.source.yml:320` quotas_limits — "A COMPACTED event hub CANNOT be used — it requires a partition key, which Azure Monitor does not include."
- `corpus/azure/azure.entra.diagnostics.yml:171` — same claim.

Both are stated flatly, with no hedge, in a `provenance: validated` node.

**Half CONFIRMED:** the partition key *is* the compaction key —
https://learn.microsoft.com/en-us/azure/event-hubs/log-compaction : "*The partition key that you
set with each event is used as the compaction key.*"

**Half UNVERIFIED:** there is **no Microsoft statement** that Azure Monitor's diagnostic-settings
publisher omits a partition key, and none that compaction is incompatible with diagnostic
settings. The prerequisites page for exactly this scenario
(https://learn.microsoft.com/en-us/azure/azure-monitor/platform/stream-monitoring-data-event-hubs)
lists TU count, partition count, "*Set message retention on your event hub to at least seven
days*" and "*Use the default consumer group for your event hub*" — and **never mentions partition
keys or log compaction in either direction**. The stronger "sending the event with partition keys
is required" phrasing traces to a Microsoft Q&A **support-forum answer**
(https://learn.microsoft.com/en-us/answers/questions/1361632/log-compaction-https-in-azure-event-hub),
not product documentation.

**CORRECTION REQUIRED — downgrade the assertion.** Two *documented* facts support the same
operational advice without the unverifiable premise, and they are strictly better arguments:
1. Compaction discards all but the latest event per key — **semantically wrong for an append-only
   audit stream**, whatever the producer does with partition keys.
2. The cleanup policy is **create-time only and unchangeable**:
   "*You see the cleanup policy... **You can't update it***" —
   https://learn.microsoft.com/en-us/azure/event-hubs/configure-event-hub-properties

Lead with those. Mark the partition-key mechanism `unverified:` unless someone empirically tests
it in a tenant. Note also that a compacted hub gets "*infinite retention time... automatically
enabled*" (same page), which quietly contradicts the node's retention model.

---

### F-10 — Premium Processing Units: the corpus is RIGHT and the template was wrong

**CONFIRMED.** `corpus/azure/azure.event-hub.source.yml` q-tier: "Processing Units are
1/2/4/6/8/10/12/16 (the template header's "1/2/4/8/16" is incomplete)" — and `ROADMAP.md`
defect 13 records the fix.

> "You can purchase 1, 2, 4, 6, 8, 10, 12, or 16 processing Units for each Event Hubs Premium namespace."
— https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-scalability

Independently corroborated at
https://learn.microsoft.com/en-us/azure/event-hubs/configure-processing-units-premium-namespace.
Worth recording that the *quotas* page gives only the max ("16 PUs") — the enumeration lives on
those two other pages, which is presumably how the template got it wrong.

---

### F-11 — Auto-Inflate never scales down: CONFIRMED, with Microsoft's exact wording

The corpus quotes Microsoft almost verbatim already (`azure.event-hub.source.yml:809`,
`ROADMAP.md:145`). Verified:

> "Auto inflate doesn't **automatically scale down** the number of TUs when ingress or egress rates drop below the limits."
> "The Auto inflate feature is currently supported only in the standard tier."
— https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-auto-inflate

> "This feature is a **scale-up only** feature, and you can completely control the scaling down of the number of TUs by updating it."
> "There's **no cost** associated with this feature"
— https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-faq

**CONFIRMED — nobody re-litigate this.** One precision note for the redesign: "never scales down"
is accurate about the *automatic* behaviour; manual scale-down is available and is the customer's
job. The corpus's `surprise_line` already says exactly that. Also note auto-inflate is
**Standard-only**, which the corpus states correctly in the q-tier Premium note.

---

### F-12 — Event Hubs quotas: 5 of 5 CONFIRMED, one attribution nit

Against https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-quotas and
https://learn.microsoft.com/en-us/azure/event-hubs/compare-tiers:

| Corpus claim | Verdict |
|---|---|
| Standard 1-40 TU | **CONFIRMED** — `Maximum TUs or PUs or CUs \| 40 TUs \| 40 TUs` |
| 32 partitions max, immutable on Basic/Standard, increase-only on Premium/Dedicated | **CONFIRMED** — "*For tiers other than the premium and dedicated tiers, you can't change the partition count for an event hub after its creation. For an event hub in a premium or dedicated tier, you can increase the partition count after its creation, but you can't decrease them.*" (scalability page) |
| Standard 10 event hubs per namespace | **CONFIRMED** — `Number of event hubs per namespace \| 10 \| 10` |
| Standard 20 consumer groups per hub | **CONFIRMED** — `\| 1 \| 20 \| 100 \| 1,000` (Basic is 1) |
| 12 authorization rules per namespace | **CONFIRMED, with an attribution fix** — it is listed under **"Common limits for all tiers"**, not as a Standard-tier limit. `azure.event-hub.source.yml` files it under `"Standard tier: 10 event hubs..., 20 consumer groups..., and 12 authorization rules per namespace"`, which implies it is tier-specific. Minor, but the `perHubSasRules` warning that depends on it is a real customer-facing constraint, so get the scope right. **No per-entity authorization-rule figure is documented — `unverified:`; do not assert one.** |
| Basic: 1-day retention, `$Default` only, no auto-inflate, no Kafka | **CONFIRMED** (the `$Default`-only point is a two-source join: Basic = 1 consumer group per the quotas table, and "*Every event hub has a default consumer group (`$Default`)*" from the features page — not a single quote). `unverified:` the corpus's additional "no IP firewall" claim for Basic — not checked. |

---

### F-13 — Zone redundancy automatic and free: CONFIRMED, but the corpus omits the caveat that actually bites

`azure.event-hub.source.yml` quotas_limits and `ROADMAP.md:143` claim zone redundancy is
"AUTOMATIC AND FREE on Standard and Premium — the absent zoneRedundant property is NOT a gap."

**CONFIRMED**, https://learn.microsoft.com/en-us/azure/reliability/reliability-event-hubs:

> "**When you create an Event Hubs namespace in a supported region, zone redundancy is automatically enabled at no extra cost.**"
> "Standard and Premium tiers support availability zones with no extra configuration required."
> "Zone redundancy in Event Hubs doesn't add extra cost."

**Missing caveat, worth adding** — https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-faq:

> "**Can Zone Redundancy be enabled for an existing Event Hubs Namespace?** Currently, this isn't
> possible because old Event Hubs namespaces are in different clusters, and there's no way to
> migrate them to the new clusters..."

So "automatic and free" is true **on create, in an AZ-supported region**. A customer reusing a
pre-existing namespace may not be zone-redundant and **cannot be made so** — relevant because the
corpus recommends one shared namespace for the estate, which is exactly the namespace most likely
to be old. Verification trick from the same FAQ: `nslookup <ns>.servicebus.windows.net` returns a
`-s1`/`-s2`/`-s3` suffix when zone-redundant. Not a correction — an addition.

---

## The Send-only least-privilege question — RESOLVED against the shipped templates

### F-14 — HIGHEST IMPACT. Microsoft documents Manage+Send+Listen; the shipped template chain creates Send-only and every downstream template consumes it

**What Microsoft actually documents.** One authoritative sentence, on the diagnostic-settings page
(https://learn.microsoft.com/en-us/azure/azure-monitor/essentials/diagnostic-settings — the
`/platform/` path serves the same page), Destinations table, Azure Event Hubs row:

> "The shared access policy for an Event Hubs namespace defines the permissions that the streaming
> mechanism has. **Streaming to event hubs requires `Manage`, `Send`, and `Listen` permissions.**
> To update the diagnostic setting to include streaming, you must have the `ListKey` permission on
> that Event Hubs authorization rule."

This is the **only** statement in the entire Azure Monitor doc set about the claims the rule must
carry. Create-time is documented separately and agrees with the corpus
(https://learn.microsoft.com/en-us/azure/azure-monitor/fundamentals/roles-permissions-security):

> "Creating or editing a diagnostic setting that sends data to a storage account or streams to an
> event hub requires the **ListKeys** permission on the target resource... in addition to the
> Monitoring Contributor role."

**The counter-claim ("Send-only is enough") is UNVERIFIED — no Microsoft page supports it and no
Microsoft page refutes it.** Keep that distinction: the corpus's question is a *documentation*
question, and it is answered; whether Azure *enforces* Manage at runtime is a separate,
undocumented question that only a live test settles.

**Very likely origin of the Send-only belief, and it is a different mechanism.**
https://learn.microsoft.com/en-us/azure/azure-monitor/agents/diagnostics-extension-stream-event-hubs :
`"SharedAccessKeyName | Name of a shared access policy for the event hub that has at least Send authority."`
— that is the **WAD guest-OS diagnostics extension, deprecated 31 March 2026**, not Azure Monitor
diagnostic settings. Defender XDR streaming is a third, separate mechanism with its own
requirement ("a Shared Access Policy with Send, Listen Claims" —
https://learn.microsoft.com/en-us/defender-xdr/configure-event-hub). Three mechanisms, three
different documented requirements, which is exactly how this got muddled.

**Now the part that makes this a blocking finding rather than a wording nit.** The shipped
templates do not merely *describe* Send-only — they *build* the whole chain on it. Verified by
reading the files:

`/Users/mherbert/Documents/GitHub/Abstract-MS-Azure /solutions/templates/source/eventhub-source.bicep:365-373`
```bicep
resource diagnosticsSendRule 'Microsoft.EventHub/namespaces/authorizationRules@2024-01-01' = if (enableSas && createDiagnosticsSendRule) {
  parent: ehNamespace
  name: diagnosticsSendRuleName          // default 'abstract-diagnostics-send'
  properties: { rights: [ 'Send' ] }     // <-- Send ONLY
}
```
line 567 then exports that exact rule as the contract for everything downstream:
```bicep
output abstractDiagnosticsAuthRuleId string = (enableSas && createDiagnosticsSendRule) ? diagnosticsSendRule!.id : '(...)'
```
and all three consumers take it as their `eventHubAuthorizationRuleId`:
- `templates/tenant/entra-diagnostics.bicep:49,131`
- `templates/subscription/activitylog.bicep:24,44`
- `templates/policy/abstract-logstreams-policy.bicep:211,285` — whose parameter description at
  line 87 says outright: *"Resource ID of an Event Hubs namespace authorization rule with **Send
  rights**... Use the abstractDiagnosticsAuthRuleId output of main.bicep."*

So if the documented requirement is enforced, **every Azure log path in the product fails at the
same point** — Entra, Activity Log and the policy-driven resource logs — and it fails as
"diagnostic setting created, no data", which is the hardest symptom to attribute.

**The corpus is internally inconsistent about it, which is its own problem.** The `prereqs` block
in `corpus/azure/azure.event-hub.source.yml` hedges correctly and honestly:

> "CAVEAT, corroborated by two independent Microsoft sources: the docs state streaming to Event
> Hubs requires Manage, Send AND Listen... **Live-test before telling a customer this is
> least-privilege**"

But two other places in the same node assert the unhedged version as fact:
- `console_walkthrough` step 6: *"A policy named abstract-diagnostics-send with **Send only**"* /
  *"**Diagnostic settings need Send.**"*
- `reviews.security_iam`: *"The producer side keeps a separate **Send-purposed** SAS rule"*

A customer reading the walkthrough never sees the caveat.

**CORRECTIONS REQUIRED (three, and they are the top of the list):**
1. **`corpus/azure/azure.event-hub.source.yml` console_walkthrough step 6** — the exact wrong text
   is `expected: A policy named abstract-diagnostics-send with Send only.` and
   `gotcha: Diagnostic settings need Send.` Both must carry the Manage caveat or be changed.
2. **Change the recommended posture to a dedicated `Manage` rule.** This is still genuine least
   privilege and it is defensible on Microsoft's own wording
   (https://learn.microsoft.com/en-us/azure/event-hubs/authorize-access-shared-access-signature):
   *"The **Manage** right includes the **Send** and **Listen** rights."* A purpose-made
   `abstract-diagnostics` rule with Manage, kept distinct from `RootManageSharedAccessKey` (same
   page: *"Treat this rule like an administrative root account and don't use it in your
   application"*) and distinct from the Listen-only consumer rule, is the correct recommendation.
   The namespace allows 12 rules, so there is room. Microsoft's own Bicep/Terraform samples on
   https://learn.microsoft.com/en-us/azure/templates/microsoft.insights/diagnosticsettings create
   `rights: ['Listen','Send','Manage']`.
3. **Do not claim least privilege on the producer side in any customer-facing material until a
   live test.** If the redesign publishes the Send-only design as a security selling point and it
   does not work, that is a demo failure in front of a security architect. The honest interim
   statement is: *Microsoft documents Manage+Send+Listen for the diagnostics rule; we split
   producer and consumer credentials so the consumer rule is Listen-only, which is where the
   third-party-access risk actually lives.* That claim is true, verifiable, and survives scrutiny.

**Note for the redesign:** the split-credential design is still right and still a differentiator.
It is the *producer* half of the claim that is unsupported. The Listen-only consumer rule and the
Entra-RBAC `Azure Event Hubs Data Receiver` path are both properly grounded
(https://learn.microsoft.com/en-us/azure/event-hubs/authorize-access-azure-active-directory) and
should carry the least-privilege message instead.

---

### F-15 — "NSG and VNet flow logs cannot reach an Event Hub AT ALL" — the resource claim is CONFIRMED, the blanket claim needs one qualifier

**Appears in (four places, all as an absolute):**
- `corpus/azure/azure.event-hub.source.yml:848` reviews.soc — "CRITICAL ELIGIBILITY FACT: NSG and VNet flow logs **CANNOT REACH AN EVENT HUB AT ALL**"
- `corpus/gcp/_gcp-source-catalog.md:15` — "**NSG and VNet flow logs cannot reach an Event Hub at all**" (used as an Azure-vs-GCP differentiator)
- `docs/ROADMAP.md:140`
- `docs/reviews/soc-azure-event-hub.md:529`

**The schema half is CONFIRMED and unarguable.**
https://learn.microsoft.com/en-us/azure/templates/microsoft.network/networkwatchers/flowlogs —
`CommonFlowLogPropertiesFormat`:

> `storageId | ID of the storage account which is used to store the flow log. | string (required)`
> `targetResourceId | ... | string (required)`

No `eventHub*` property exists in the latest API version (2025-07-01) **or in any of the 34 API
versions listed**. The only other destination-shaped field is
`flowAnalyticsConfiguration...workspaceResourceId` (Traffic Analytics → Log Analytics). One
resource type serves both NSG *and* VNet flow logs — the page's own Bicep sample sets
`targetResourceId: virtualNetwork.id` — so there is no separate VNet resource with different
properties. Destinations corroborated in prose:

> "Flow data from virtual network flow logs is sent to Azure Storage."
— https://learn.microsoft.com/en-us/azure/network-watcher/vnet-flow-logs-overview

**The data half needs one qualifier.** There is no *native* Event Hub destination, but Azure
Monitor documents a generic intermediate-hop pattern:

> "For data that you can't directly stream to an event hub, you can write to Azure Storage and then
> you can use a time-triggered logic app that pulls data from Azure Blob Storage and pushes it as a
> message to the event hub."
— https://learn.microsoft.com/en-us/azure/azure-monitor/essentials/stream-monitoring-data-event-hubs

That sentence never names flow logs — it is a generic statement — so it is **not** proof the path
works, but it is enough that "cannot reach an Event Hub at all" is refutable by a competitor or a
sharp customer architect. Two further hops checked and both remain open:
- Traffic Analytics → Log Analytics → data export → Event Hubs: the data-export mechanism supports
  Event Hubs, but the Traffic Analytics tables are neither listed as supported nor as unsupported
  → `unverified:`, with a trap on that page — *"If the data export rule includes an unsupported
  table, the configuration will succeed, but no data will be exported for that table."*
- AMA + DCR: **no documented customer path.** Traffic Analytics manages its own `NWTA`-prefixed
  DCR/DCE and the FAQ warns against touching them.

**A trap worth documenting so nobody is ambushed.** `NetworkSecurityGroupFlowEvent` *is* listed as
a diagnostic-setting log category for `Microsoft.Network/networksecuritygroups`
(https://learn.microsoft.com/en-us/azure/azure-monitor/reference/supported-logs/microsoft-network-networksecuritygroups-logs),
so **ARM will accept it in a diagnostic setting with an Event Hub destination**. That page is
auto-generated from the provider's category manifest and the category is a legacy artifact from
before the `flowLogs` resource existed. No Network Watcher doc describes it as a working path — so
a customer or engineer can configure it, get no error, and get no data. Add this to
`troubleshooting` with `silent: true`.

**CORRECTION REQUIRED — soften the absolute in all four places.** Recommended wording: *"the
`flowLogs` resource has a required `storageId` and no Event Hub destination in any API version, so
there is **no native path** to an Event Hub. Reaching one requires an intermediate hop (blob →
Logic App → hub) that Microsoft does not document end-to-end for flow logs. Do not size the
streaming pipeline for flow-log volume."* The **operational conclusion is unchanged and correct**
— this is about making the sentence survive a challenge, not about changing the advice.

**CONFIRMED, verbatim** — NSG flow logs retirement, exactly as the corpus states:

> "Network security group (NSG) flow logs retire on **September 30, 2027**... After the retirement
> date, Azure no longer supports traffic analytics enabled for NSG flow logs, and deletes existing
> NSG flow log resources in your subscriptions."
— https://learn.microsoft.com/en-us/azure/network-watcher/nsg-flow-logs-overview
(announcement: https://azure.microsoft.com/updates/v2/Azure-NSG-flow-logs-Retirement)

---

### F-16 — Entra licensing: the corpus's CORRECTED position is CONFIRMED (this is the one to lock down)

The claim under test — *Entra audit and sign-in logs are available on Entra ID Free, and there is
no documented P1/P2 requirement for the non-interactive / service-principal / managed-identity
sign-in export categories* — **holds, verified in both directions.**

**Affirmatively (not merely by absence):** the identical licensing table appears on two Microsoft
pages — https://learn.microsoft.com/en-us/entra/identity/monitoring-health/howto-access-activity-logs
and https://learn.microsoft.com/en-us/entra/fundamentals/licensing ("Microsoft Entra monitoring and
health"):

> | Audit logs | Yes | Yes |
> | Sign-in logs | Yes | Yes |
> | Provisioning logs | No | Yes |
> | Microsoft Graph activity logs | No | Yes |
> | Usage and insights | No | Yes |

**By documented absence, for the four export categories:**
https://learn.microsoft.com/en-us/entra/identity/monitoring-health/concept-diagnostic-settings-logs-options
documents `NonInteractiveUserSIgnInLogs` (the typo is Microsoft's),
`ServicePrincipalSignInLogs` and `ManagedIdentitySignInLogs` with **zero license annotation**, and
https://learn.microsoft.com/en-us/entra/identity/monitoring-health/howto-configure-diagnostic-settings
lists prerequisites as an Azure subscription, Security Administrator, Attribute Log Administrator
and a pre-existing destination — **no license**. Same for
`howto-integrate-activity-logs-with-azure-monitor-logs`. This independently reproduces the negative
search already recorded in `docs/reviews/entra-log-categories.md:95-99`.

**State the evidence asymmetry precisely** (this matters for how it is written up): the
*capability* "Sign-in logs" is affirmatively `Yes` on Free on two pages; the *four
diagnostic-setting categories* are individually un-annotated everywhere. So **"no documented
P1/P2 requirement" is defensible; "documented to work on Free" is not.** The corpus's FAQ wording
at `azure.entra.diagnostics.yml:493-499` gets this right.

**What IS gated — CONFIRMED, and the corpus has all three right:** `ProvisioningLogs`,
`MicrosoftGraphActivityLogs` (P1/P2 — *"Microsoft Graph activity logs are only available for
Microsoft Entra ID P1 and P2 licenses"*, data-retention page footnote), and the ID Protection risk
categories (P2).

**Where the widely-repeated misconception is actually TRUE — add this, it is the useful nuance:**
there *is* a documented P1/P2 requirement, but it is Sentinel-specific, and
`docs/reviews/silent-failures-and-tuning.md:1042-1046` already found it —
*"A Microsoft Entra ID P1 or P2 license is required to ingest sign-in logs into Microsoft Sentinel.
Any Microsoft Entra ID license (Free/O365/P1 or P2) is sufficient to ingest the other log types."*
Naming the Sentinel origin is what stops the claim being re-asserted, and it is a competitive point
in our favour: **the licence gate a customer may have hit on Sentinel does not apply to our path.**

**One factual correction to make while editing** — the Free-vs-premium retention split is
**7 days vs 30 days for BOTH audit and sign-ins**, not 7 for audit / 30 for sign-ins:

> | Audit logs | Seven days | 30 days | 30 days |
> | Sign-ins | Seven days | 30 days | 30 days |
— https://learn.microsoft.com/en-us/entra/identity/monitoring-health/reference-reports-data-retention

`docs/reviews/entra-log-categories.md:107` already states this correctly ("audit and sign-ins are 7
days on Free vs 30 on P1/P2"). Same page adds a point worth surfacing to customers, because it is
an argument for onboarding early: *"When you switch from a free to a premium version, you can only
see up to 7 days of data."*

---

### F-17 — Tenant Root Group: CONFIRMED, and the corpus omits the setting that changes the answer

The ROADMAP row — *"New Azure subscriptions land in the Tenant Root Group by default... a child-MG
assignment is NOT automatic for future subscriptions"* — is **CONFIRMED verbatim**
(https://learn.microsoft.com/en-us/azure/governance/management-groups/overview):

> "**New subscriptions automatically default to the root management group when they're created.**"

**Missing, and it materially changes the customer conversation:** the default is **configurable**.
https://learn.microsoft.com/en-us/azure/governance/management-groups/how-to/protect-resource-hierarchy
documents the setting **"Define the default management group"** (portal: root MG → Settings →
Change default management group; REST:
`PUT /providers/Microsoft.Management/managementGroups/{rootMgID}/settings/default?api-version=2020-05-01`
with `properties.defaultManagementGroup`; requires
`Microsoft.Management/managementgroups/settings/write` + `/read`, available in the built-in
**Hierarchy Settings Administrator** role; no Az PowerShell cmdlet exists — REST only).

That turns a caveat into an **action item we can hand the customer**: point the default management
group at the MG carrying the Abstract policy assignment, and "future subscriptions are automatic"
becomes true again. That is a better answer than the current "must be said" hedge, and it is
exactly the kind of thing a competitor's docs will not contain.

Two operational notes worth carrying: moving to/from root needs no permissions on root ("*Because
the root management group is the default landing spot for all new management groups and
subscriptions, you don't need permissions on it to move an item*"), and "*Azure Resource Manager
caches details of the management group hierarchy for up to 30 minutes*" — which is a plausible
"the policy isn't applying" red herring during an onboarding call.

**Not a correction — a material addition.** Add it to `azure.policy.log-streams` and the ROADMAP row.

---

### F-18 — Diagnostic-setting limits: 3 of 3 CONFIRMED verbatim

All from https://learn.microsoft.com/en-us/azure/azure-monitor/essentials/diagnostic-settings:

| Corpus claim | Verdict | Microsoft's words |
|---|---|---|
| Max 5 diagnostic settings per resource | **CONFIRMED** | "Each resource can have up to five diagnostic settings." |
| One destination of each type per setting | **CONFIRMED** | "A single diagnostic setting can define no more than one of each destination type. To send to multiple destinations of the same type (for example, two Log Analytics workspaces), create multiple settings." |
| "within 90 minutes" first data | **CONFIRMED** | "After you create a diagnostic setting, data should start flowing to your selected destinations within 90 minutes." |
| Entra first data 24 h - 3 days (NOT 90 min) | **CONFIRMED** | "**It might take up to three days for the logs to start appearing in the destination.**" — https://learn.microsoft.com/en-us/entra/identity/monitoring-health/howto-configure-diagnostic-settings |

Nobody re-litigate these. The 90-minute page also gives the useful escalation threshold the corpus
should quote: "If you get no information within **24 hours**, you might be experiencing one of the
following problems: No logs are being generated. Something is wrong in the underlying routing
mechanism." One addition for the Defender path: "*Exported messages can take up to one hour to
appear in Event Hubs*" (https://learn.microsoft.com/en-us/defender-xdr/configure-event-hub).

---

## Azure Policy — the built-ins claim

### F-19 — 140 policies + 2 initiatives: counts and GUIDs CONFIRMED. `DS_EH_*` is NOT a name a customer can search for.

**Both halves of the claim in `docs/EXTERNAL-LANDSCAPE.md` hold.** Verified by reading Microsoft's
own policy repo exhaustively (not sampled):

| GUID | Exact `displayName` | Members observed | Version |
|---|---|---|---|
| `85175a36-2f12-419a-96b4-18d5b0096531` | `Enable allLogs category group resource logging for supported resources to Event Hub` | **140** | 1.0.0 |
| `1020d527-2764-4230-92cc-7035e4fcf8a7` | `Enable audit category group resource logging for supported resources to Event Hub` | **69** | 1.1.0 |

Sources:
https://github.com/Azure/azure-policy/blob/master/built-in-policies/policySetDefinitions/Monitoring/AzureMonitor_DiagSettings_eventHub_allLogs.json
and `.../AzureMonitor_DiagSettings_eventHub_audit.json`. Both `"category": "Monitoring"`, parameter
set `effect, diagnosticSettingName, resourceLocation, eventHubAuthorizationRuleId, eventHubName,
resourceTypeList`. Corroborated by the community mirror azadvertizer (140 / 69, last sync
2026-08-25). Mechanism corroborated in vendor prose (no numbers):
https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings-policy-built-in —
*"Each destination type has a unique initiative for the `allLogs` and `audit` category groups."*

**The `DS_EH_*` naming is REFUTED as customer-visible.** `DS_EH_` is a **filename convention inside
the GitHub repo only**. The definition `name` is a GUID (e.g. `DS_EH_insights-autoscalesettings_DINE.json`
→ `"name": "ac27709a-8e3a-4abf-8122-877af1dd9209"`), and the initiative's
`policyDefinitionReferenceId` values carry no prefix at all (`aad-domainservices`,
`agfoodplatform-farmbeats`, `analysisservices-servers`). A customer grepping their tenant, the
portal, or `az policy definition list` for `DS_EH_` **finds nothing**.

Also worth recording: repo file counts are `DS_EH_*` 140, `DS_LA_*` **142**, `DS_ST_*` 140 — so the
common "140 x 3 destinations = 420" framing is off by two.

**CORRECTION REQUIRED — wording only, but it is customer-facing.** In `docs/EXTERNAL-LANDSCAPE.md`
and `docs/ROADMAP.md`, change "140 built-in `DS_EH_*` Event Hub diagnostic-settings policies" to
"140 built-in Event Hub diagnostic-settings policies (initiative `85175a36-…`)". Keep the GUIDs —
those are what a customer can actually use. Drop the prefix, or label it explicitly as a
GitHub-repo filename convention.

---

### F-20 — ALZ `Deploy-Diagnostics-*` is Log-Analytics-only and deprecated: CONFIRMED, exhaustively

Not sampled — **every** `Deploy-Diagnostics-*` definition in both live repos was enumerated:

| Repo | Files | `metadata.deprecated: true` | `-deprecated` version | Files with any `eventHub*` param |
|---|---|---|---|---|
| `Azure/Enterprise-Scale` | 53 | **53 / 53** | **53 / 53** | **0** |
| `Azure/Azure-Landing-Zones-Library` | 53 | **53 / 53** | **53 / 53** | **0** |

Verbatim from
https://github.com/Azure/Enterprise-Scale/blob/main/src/resources/Microsoft.Authorization/policyDefinitions/Deploy-Diagnostics-Firewall.json:
```
"displayName": "[Deprecated]: Deploy Diagnostic Settings for Firewall to Log Analytics workspace"
"metadata": {"deprecated": true, "version": "1.2.0-deprecated", "category": "Monitoring", ...}
```
`logAnalytics` is the only destination parameter in all 53. Zero files contain
`eventHubAuthorizationRuleId` or `eventHubName`. No filename in either repo matches
`Deploy-Diagnostics-*EventHub*`.

**CONFIRMED. One factual tidy:** `EXTERNAL-LANDSCAPE.md` says "55 such files exist"; the observed
count is **53** in each repo (Enterprise-Scale additionally has 2 regional *policySet* definitions
`Deploy-Diagnostics-LogAnalytics.{AzureChinaCloud,AzureUSGovernment}.json`, which is probably where
55 came from). Say 53 definitions, or say "53 definitions plus 2 regional policy sets."

The document's self-correction and its "Method lesson" ("*'no public module exists' is a claim
about a search, not about the world. Name the catalogue you searched*") are both sound and should
survive the redesign intact — that is the most valuable paragraph in the file.

---

### F-21 — No built-in for Activity Log → Event Hub: CONFIRMED, verified in both directions

This is claimed as a differentiator and it **holds**. Negative control run across all **5,130**
built-in policy definition files, both directions:

1. Every built-in deploying `Microsoft.Insights/diagnosticSettings` with an `eventHub` reference
   and not one of the 140 → **13 hits, all `"mode": "Indexed"`** (resource-scoped: Search, Service
   Bus, Logic Apps, Key Vault/Managed HSM, Batch, Data Lake, Stream Analytics, Event Hub, SQL).
   **Zero subscription-scope.**
2. Every built-in with `"mode": "All"` touching `diagnosticSettings` → **10 hits, none with
   `eventHub`**; exactly one is subscription-scope.

| Activity Log → destination | Built-in exists? | GUID |
|---|---|---|
| Log Analytics | **YES** | `2465583e-4e78-4c15-b6be-a36cbc7c8b0f` |
| **Event Hub** | **NO** | — |
| Storage account | **NO** | — |

The one that exists is
https://github.com/Azure/azure-policy/blob/master/built-in-policies/policyDefinitions/Monitoring/DataConnectorsAzureActivity.json
— *"Configure Azure Activity logs to stream to specified Log Analytics workspace"*, `mode: All`,
`deploymentScope: Subscription`, and its template writes `"workspaceId"` with **no `eventHub` and
no `storageAccountId` parameter**. It is the only subscription-scope Activity Log
diagnostic-setting deployer in the catalogue.

Do **not** let anyone cite these as counter-examples — checked, and they are audit-only policies
about the retired `logProfiles` API, referencing no destination at all:
`b02aacc0-b073-424e-8298-42b22829ee0a`, `7796937f-307b-4598-941c-67d3a05ebfe7`,
`1a4e592a-6a6e-44a5-9814-e36264ca96e7`, `41388f1c-2db0-4c25-95b2-35d7f5ccbfa9`,
`b954148f-4c11-4c38-8221-be76711e194a` (ActivityLogAlerts).

**CONFIRMED — and sharpen the phrasing to make it unassailable:** *"Microsoft ships a built-in
policy to stream subscription Activity Logs to Log Analytics (`2465583e-…`) but ships none for
Event Hub or storage, so that setting must be a custom policy or a per-subscription deployment."*
Naming the one that *does* exist is what makes the claim credible rather than sounding like an
incomplete search.

---

### F-22 — Remediation is per member policy: CONFIRMED. "Portal one-click is subscription-only" is OVERSTATED.

**Per member policy — CONFIRMED, two independent pages.**
https://learn.microsoft.com/en-us/azure/governance/policy/how-to/remediate-resources :
> "**One `deployIfNotExists` or `modify` policy can be remediated through a single Remediation task at a time.**"

https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings-policy-built-in :
> "**For an initiative, you must create a remediation task for each policy in the initiative.**"
> "Remediation tasks are created per policy. Each task is for a specific `definition-reference-id` parameter"

That page even ships a bash `for` loop over every `policyDefinitionReferenceId` because there is no
single-shot initiative remediation. With the verified member count of 140, "140 remediation tasks"
is arithmetic on a confirmed number, not an inference. The ROADMAP row is correct.

**DeployIfNotExists does not fix the existing estate — CONFIRMED**, which validates the corpus's
troubleshooting entry:
> "**Policies are applied to new resources when they're created.** Use a remediation task to apply the policy to existing resources."
> "**Without a remediation task, the initiative or policy assignment applies only to new resources created after the assignment.**"

**CORRECTION REQUIRED — the portal claim.** The ROADMAP says "the portal one-click path is
subscription-only". The doc limits only **Option 3** (creating the remediation task *inside the
assignment wizard*):
> "This is the most streamlined approach... and **is supported for policies assigned on a
> *subscription*. For policies assigned on a *management group*, remediation tasks should be
> created using Option 1 or Option 2** after evaluation has determined resource compliance."

Options 1 (Remediation page) and 2 (from a non-compliant assignment) **do** work at management-group
scope. Stated flatly, "portal remediation is subscription-only" is wrong and a competitor could
dispute it. Correct phrasing: *"the during-assignment one-click remediation is subscription-only;
at management-group scope remediation is a separate post-evaluation flow, still one task per member
policy."*

---

### F-23 — Policy identity roles auto-granted only via the portal: CONFIRMED. The `assignPermissions` claim goes one step past the evidence, and conflates two fields.

**Auto-grant — CONFIRMED, three verbatim quotes on one page**
(https://learn.microsoft.com/en-us/azure/governance/policy/how-to/remediate-resources):
> "**When you use the portal, Azure Policy automatically grants the managed identity the listed roles once assignment starts. When you use an Azure software development kit (SDK), the roles must manually be granted to the managed identity.**"
> "it will be granted permissions *automatically* **only through the portal**... **For all other methods, the assignment's managed identity must be manually granted access**... or else the remediation deployment will fail."
> "**If `roleDefinitionIds` are later edited in the policy definition, the new permissions must be manually granted, even in the portal.**"

That third quote is a gotcha the corpus does not carry and should — editing `roleDefinitionIds`
breaks the portal's own auto-grant.

**CORRECTION REQUIRED — two fixes to the `assignPermissions` claim** in
`corpus/azure/azure.event-hub.source.yml:651` troubleshooting ("the assignPermissions/strongType flag
on the policy parameter is a PORTAL-ONLY convenience and **does nothing** for a Bicep or CLI
deployment"):

1. **"does nothing" is one step beyond the evidence.** The doc
   (https://learn.microsoft.com/en-us/azure/governance/policy/concepts/definition-structure-parameters)
   says: *"`assignPermissions`: (Optional) **Set as *true* to have Azure portal create role
   assignments during policy assignment.**"* It documents what the portal does; it never states the
   field is inert elsewhere. Absence of documented behaviour is not documented absence of
   behaviour. Defensible wording: *"`assignPermissions` is documented as instructing the **Azure
   portal** to create role assignments during assignment; no equivalent behaviour is documented for
   ARM/Bicep/CLI/SDK, which the same docs say require manual grants."* (Community corroboration
   only, not vendor: https://github.com/Azure/azure-cli/issues/17253.)
2. **`strongType` and `assignPermissions` are different fields and must not share a sentence.**
   `strongType` is purely portal picker UX — *"(Optional) Used when assigning the policy definition
   through the portal. Provides a context aware list."* It has nothing to do with permissions.

---

## Provenance-tier honesty audit

### F-24 — The tiers on the corpus nodes ARE honest. The system's blind spot is that it tiers ARTIFACTS, not CLAIMS.

**Tested, not assumed.** The gate defines the vocabulary explicitly in
`corpus/_schema/node.schema.json`:

> `validated = compiler or linter passed locally (bicep build, cfn-lint, terraform validate).`
> `schema-reviewed = written to the current provider schema but never executed.`
> `deployed = executed against a real account.` `planned = terraform plan / az what-if / CFN changeset against real credentials.`

and `ci/validate_corpus.py` enforces it (`EVIDENCE_REQUIRED = {"validated","planned","deployed"}`
must each carry `command`/`result`/`run_on`, and `node.provenance` must equal the *recommended*
artifact's tier). Ran the gate:

```
$ python3 ci/validate_corpus.py
7 node(s) checked, 0 error(s), 4 warning(s)
```

So the four Azure nodes at `provenance: validated` backed by
`python3 solutions/scripts/validate-templates.py` are **correctly tiered** — `validated` means
linter-only *by the repo's own published definition*, and `deployed` is the separate, unclaimed
tier. Nothing was overclaimed and the GCP nodes' self-demotion to `schema-reviewed` is honest
(the ROADMAP records the gate rejecting the overclaim, which reproduces). **This system is better
than most and should survive the redesign.**

**But the tier covers the IaC artifact only — and almost every claim this audit corrected lives in
prose that carries no tier at all.** F-06 (no consumer-lag metric), F-07 (84 GB "cap"), F-08 (37
TU), F-09 (compaction), F-14 (Send-only) are all in `reviews`, `quotas_limits`, `cost` and
`console_walkthrough`. A node can pass the gate at `validated` while its `reviews.cloud_architect`
block asserts a refuted fact, because the gate never connects a sentence to a citation. The
`references[].supports` field is the right idea but is coarse (one reference "supports" a bag of
claims) and `check_citations` only warns when it is *absent*, never that a specific claim is
uncited.

**The sharpest single instance:** `corpus/azure/azure.event-hub.source.yml` is
`provenance: validated` and simultaneously contains
*"Live-test before telling a customer this is least-privilege"* and
*"if Send-only fails, the honest statement is 'the diagnostics rule needs Manage.'"* — i.e. the
node's own text flags an untested, customer-blocking claim while the node badge reads `validated`.
That is not a tier violation under the current definition, but a reader will not make that
distinction, and the redesign will render the badge more prominently than the caveat.

**RECOMMENDATION (not a correction — a gate change).** Add a claim-level marker the gate can see.
Cheapest version that would have caught every finding above: require any sentence containing an
absolute quantifier or a negative-existence claim (`no ... of any kind`, `cannot ... at all`,
`only`, `never`, `always`, `capped at`, a bare number) to carry either an inline
`[ref:<reference-title>]` or an `unverified:` prefix — the corpus **already uses `unverified:`
consistently and well** in `_gcp-source-catalog.md`, `docs/reviews/cloud-architect-azure-event-hub.md`
and `docs/reviews/silent-failures-and-tuning.md`. The convention exists; it is just not enforced
outside the review documents, and the corpus nodes are where it is missing.

### F-25 — `templates/gcp/terraform/` is ORPHANED: outside the gate, and a second divergent copy of the same IaC

Two things, both structural, and together they explain how an unreviewed module shipped:

1. **No corpus node references it.** Every `external_path` in `corpus/` points into
   `Abstract-MS-Azure /solutions/`; grep for `templates/gcp` across `corpus/`, `docs/` and `ci/`
   returns **nothing**. `ci/validate_corpus.py` only walks `corpus/`, so the new module carries
   **no provenance tier at all** and no gate can reject it. The `main.tf` header self-declares
   "Provenance: schema-reviewed", which is honest — but it is a comment, not a checked field.
2. **It diverges from the copy inside the node.** `corpus/gcp/gcp.pubsub.audit-logs.yml` ships its
   own inline `kind: terraform` artifact that is a *different* implementation — no `count`/
   `sink_scope`, no dead-letter, no service-account key, no assembled filter, hard-coded names,
   and `filter = "logName:\"cloudaudit.googleapis.com\""` versus the module's `%2F`-per-stream
   assembly. Two versions of the same IaC, neither designated canonical.

`docs/CANONICAL-SOURCES.md` exists precisely to answer "which copy is real" — and the newest
artifact in the repo is absent from it.

**CORRECTION REQUIRED.** Before publishing: register the module as the `kind: terraform` artifact
of `gcp.pubsub.audit-logs` via `external_path` (so it inherits the gate and renders a tier),
reduce the node's inline block to an excerpt that points at it, and add it to
`docs/CANONICAL-SOURCES.md`. Otherwise the redesign will render two contradictory Terraform
snippets for one node, and the polished one will be the one nobody reviewed.

---

## GCP — Log Router, Pub/Sub and the new Terraform module

*(Note: every `cloud.google.com/...` URL now 301s to `docs.cloud.google.com/...`. Both work; the
corpus cites a mix of both hosts, which is fine.)*

### F-26 — MOST IMPORTANT GCP FINDING. The sink writer identity needs `roles/logging.logWriter` too — the corpus and the module both grant only `roles/pubsub.publisher`

**Verified independently by me, not taken on trust**, because it contradicts every standard
tutorial. Two Microsoft-independent Google pages, fetched directly, both carry the same sentence:

> "**For all destinations, grant the Logs Writer role (`roles/logging.logWriter`). Specifically, a
> principal needs the `logging.logEntries.route` permission.**"
> "Grant one of the following roles based on the destination: ... **Pub/Sub topic, including
> Splunk: Grant the Pub/Sub Publisher role (`roles/pubsub.publisher`)**."
— https://docs.cloud.google.com/logging/docs/export/configure_export_v2
  and https://docs.cloud.google.com/logging/docs/export/aggregated_sinks (identical text)

So `logging.logWriter` is documented as required **in addition to** the destination role, granted
on the destination resource.

**What the corpus and module currently do — `pubsub.publisher` only, in five places:**
- `templates/gcp/terraform/main.tf` — the sole grant is
  `google_pubsub_topic_iam_member.sink_writer` with `role = "roles/pubsub.publisher"`
- `templates/gcp/terraform/outputs.tf` — `sink_writer_identity` description: "*It holds NO
  permissions until granted `pubsub.publisher` on the topic — **which this module does**.*"
- `corpus/gcp/gcp.pubsub.audit-logs.yml` prereqs.identity (`service-identity` entry)
- the same node's `gcloud-cli` artifact (step 3) and its inline `terraform` artifact
- `corpus/gcp/_gcp-source-catalog.md`

**Calibration — read this before "fixing" it.** Google's own end-to-end tutorial
(https://docs.cloud.google.com/logging/docs/central-log-storage) shows only the publisher grant,
and sinks demonstrably work in the field with publisher alone. So I am **not** claiming the current
module is broken. The honest position, and the one to publish:
- **CONFIRMED:** Google's current destination-permissions guidance documents `logging.logWriter`
  for all destinations. Our material omits a documented requirement.
- `unverified:` whether it is *enforced* for a Pub/Sub destination today. Untested here.

**CORRECTION REQUIRED — add the grant.** It is a documented requirement, it is free, it is
harmless if redundant, and its absence is the kind of thing a customer's cloud-security reviewer
finds and uses to question everything else in the pack. Add
`google_project_iam_member`/topic-level `roles/logging.logWriter` for the writer identity, add it to
the gcloud sequence and the prereqs table, and mark the enforcement question `unverified:` until
someone tests it in a sandbox.

### F-27 — "The writer identity holds NO permissions at all" is overstated, and the identity is SHARED

Same two pages:

> "**As of May 22, 2023, when you create a sink and no service account for the underlying resource
> exists, Logging creates the service account. Logging uses the same service account for all sinks
> in the underlying resource.**"

So a second sink in the same organization **reuses an identity that may already carry grants**. The
absolute "holds NO permissions at all until this binding exists"
(`templates/gcp/terraform/main.tf` comment block 3, `outputs.tf`, the corpus node's `prereqs` and
`troubleshooting`, and `_gcp-source-catalog.md`) is therefore wrong in the common
second-sink-in-an-existing-org case — which is precisely the case where a customer already has a
sink to their incumbent SIEM.

The **operational consequence the corpus wants to convey is still fully CONFIRMED**, and there is a
better quote for it:
> "**Until you grant this identity write-access to the destination, log entry exports from this sink
> will fail.**"
— https://docs.cloud.google.com/logging/docs/reference/v2/rest/v2/organizations.sinks

**CORRECTION REQUIRED — reword, keep the warning.** "A newly created sink's writer identity has no
access to your destination topic until you grant it" is true and sufficient. Drop "no permissions
at all", which is refutable and, in a brownfield org, actively misleading.

**Related, and worth fixing in the same edit:** the gcloud artifact's inline comment predicts the
identity's shape —
`echo "$WRITER"   # serviceAccount:service-org-...@gcp-sa-logging.iam.gserviceaccount.com`.
Google explicitly declines to promise it: "*Writer identities **might look different depending on
what resource your sink belongs to***". The script already does the right thing (reads the live
value via `--format='value(writerIdentity)'`) — just soften the comment so nobody hardcodes it.

`unverified:` the exact org-scope writer-identity email format. Do not publish a template string.
Settled and worth recording: `unique_writer_identity` is **moot at org/folder scope** — "*If this
field is set to true, **or if the sink is owned by a non-project resource such as an
organization**, then the value of `writerIdentity` will be a service agent*"
(https://docs.cloud.google.com/logging/docs/reference/v2/rest/v2/organizations.sinks/create). The
module is correct to omit it.

### F-28 — Aggregated sinks cover future projects: CONFIRMED by mechanism. No Google sentence says "later" — and one documented pattern silently breaks it.

The containment mechanism is documented four ways over:

> "the Log Router sends to an aggregated sink the following log entries: **All log entries that
> originate in a folder or organization. All log entries that originate in the child resources of
> the folder or organization.**" — https://docs.cloud.google.com/logging/docs/export/aggregated_sinks_overview
> "If the field is true, then log entries from **all the projects, folders, and billing accounts
> contained in the sink's parent resource** are also available for export."
> — https://docs.cloud.google.com/logging/docs/reference/v2/rest/v2/organizations.sinks
> "`--include-children` Whether to export logs from **all child projects and folders**. Only applies
> to sinks for organizations and folders."
> — https://docs.cloud.google.com/sdk/gcloud/reference/logging/sinks/create

**CONFIRMED** — the corpus's framing ("scope is containment, not an enumerated list") is exactly
right and is the strongest true claim in the GCP material. Keep it.

Two honest caveats to add:
1. **No doc sentence says "projects created later."** The conclusion follows from containment but is
   not directly citable. Cite the containment language, not a promise Google never made.
2. **A documented pattern forfeits the property, and it is the pattern a cost-conscious customer
   will reach for.** Same aggregated-sinks page: "*To route log entries from all child resources,
   don't specify a project, folder, or organization in your sink's inclusion and exclusion
   filters*", and it documents the opposite pattern — "*configure your inclusion filter to specify
   each child resource... the filter must list the folder and each of the projects contained by
   that folder*". Enumerating projects in the filter turns the aggregated sink back into a stale
   list. **This belongs in `troubleshooting` with `silent: true`** — it is invisible until a new
   project goes uncollected, which is the exact failure the node promises cannot happen. The module
   makes this easy to hit via `custom_filter` (see F-03).

### F-29 — GCP's failure signals: all three CONFIRMED, with two precision fixes

| Claim | Verdict | Evidence |
|---|---|---|
| `logging.googleapis.com/exports/error_count` metric | **CONFIRMED** — exact type string; "*Number of log entries that failed to be exported.*", `DELTA/INT64`, resource `logging_sink` | https://docs.cloud.google.com/monitoring/api/metrics_gcp_i_o |
| `sink_error` log entry | **CONFIRMED** — Google publishes the query verbatim: `logName: "logging.googleapis.com%2Fsink_error"` / `resource.type = "logging_sink"`, sample entry carries `error_code: "topic_not_found"`, `severity: "ERROR"` | https://docs.cloud.google.com/logging/docs/export/troubleshoot |
| `[ACTION REQUIRED]` email | **CONFIRMED** — "*Subject: [ACTION REQUIRED] Cloud Logging sink configuration error in `my-project`*", sender "*`logging-noreply@google.com`*" | same page |

**Precision fix 1 — "a daily email" is not what Google says.** The actual wording is
"**For each combination of log sink name and error, the system sends one notification per day.**"
Also restated as "once per day per error group". Say "one notification per day **per sink+error
combination**". Delivery path matters too and is missing from the corpus: it goes to Essential
Contacts under the **Technical** category, falling back to `roles/owner` — i.e. **it may not reach
the security team at all**, which materially weakens "GCP will tell you" unless someone has
configured the contact. Worth saying, because it converts a reassurance into an action item.

**Precision fix 2 — the metric is not prompt.** "*Sampled every 60 seconds. **After sampling, data
is not visible for up to 420 seconds.***" The corpus says "Detectable in minutes rather than
discovered in an incident" — true, but ~7 minutes of visibility lag should be stated where an alert
threshold is being designed.

The comparative claim — GCP is the only one of the four clouds with a first-class signal for this
failure — **holds** and is a legitimate differentiator. Note the corpus is internally inconsistent
on it: `gcp.pubsub.audit-logs.yml` troubleshooting has `silent: false` (correct) while
`_gcp-source-catalog.md` and the node's `faq` both lean on "most people simply are not looking",
which is the right nuance. Keep `silent: false`.

### F-30 — Pub/Sub properties: 4 of 4 CONFIRMED verbatim, including the 31-day expiry

All from https://docs.cloud.google.com/pubsub/docs/subscription-properties (cross-checked against
https://docs.cloud.google.com/pubsub/docs/reference/rest/v1/projects.subscriptions):

| Corpus / module claim | Verdict | Evidence |
|---|---|---|
| Default expiry deletes the subscription after **31 days** idle | **CONFIRMED** | "*Default value = 31 days*"; "*By default, subscriptions expire after 31 days of subscriber inactivity*"; "*If `expirationPolicy` is not set, a default policy with ttl of 31 days will be used.*" |
| `expiration_policy { ttl = "" }` / `--expiration-period=never` = never expire | **CONFIRMED** | "*To prevent a subscription from expiring, set the expiration period to never expire.*" |
| `retention_days` validation 1-31 | **CONFIRMED** | "*Default value = 7 days / Minimum value = 10 minutes / **Maximum value = 31 days***". (Pedantic: the module's `>= 1` floor is stricter than Google's 10-minute floor — fine, and arguably better.) |
| `ack_deadline_seconds = 60` | **CONFIRMED in range** | "*Minimum value = 10 seconds / Maximum value = 600 seconds*" |

**Useful addition the corpus does not have — what "inactivity" actually means:** "*Subscriptions
without any subscriber activity **or changes made to the subscription properties** expire. If
Pub/Sub detects subscriber activity or if you update any of the subscription properties, the
**subscription deletion clock restarts**. Examples of subscriber activities include open
connections, active pulls, or successful pushes.*" This is worth stating because it explains why a
*connected-but-idle* Abstract integration is safe, and a *disconnected* one is not — a distinction
the current "quiet pilot over the holidays" framing blurs.

### F-31 — `roles/pubsub.subscriber` not publisher: CONFIRMED. Plus a least-privilege gap worth watching.

**CONFIRMED, decisively.** https://docs.cloud.google.com/pubsub/docs/access-control —
`roles/pubsub.subscriber` grants exactly three permissions: `pubsub.snapshots.seek`,
**`pubsub.subscriptions.consume`**, `pubsub.topics.attachSubscription`. The method table maps
"*`projects.subscriptions.pull` | Pulls messages from the server. | **`pubsub.subscriptions.consume`
on the requested subscription**.*" `roles/pubsub.publisher` grants the single permission
`pubsub.topics.publish` — the wrong verb entirely.

**Grant level CONFIRMED as the corpus states it** — on the **subscription**, not the topic. Every
consume-gated method (`pull`, `acknowledge`, `modifyAckDeadline`, `seek`) requires it "*on the
requested subscription*"; the topic only matters for `attachSubscription`, i.e. *creating* a
subscription. So both the module (`google_pubsub_subscription_iam_member`) and the gcloud sequence
are right, and `docs/ROADMAP.md` defect 2 (the live Notion page saying Publisher) is a real
customer-harming bug. **This is the claim the corpus is most right about — lock it down.**

**One watch item, flagged `unverified:` rather than asserted.** The enumerated permission set for
`roles/pubsub.subscriber` does **not** include `pubsub.subscriptions.get`. Client libraries
commonly call `getSubscription()` on startup to validate configuration. If Abstract's
`default.google_cloud_pub_sub.0_0_11` connector does that, subscriber-alone will fail with
`PERMISSION_DENIED` **on the subscription that is correctly configured** — indistinguishable from
the publisher-vs-subscriber bug this node exists to fix, and therefore likely to be misdiagnosed
straight back into it. `unverified:` — needs one live test, or a look at the connector source. If
it is needed, `roles/pubsub.viewer` on the subscription is the narrow addition. Worth resolving
before this node is published, precisely because it would masquerade as the known bug.

### F-32 — GCS service agent for Pub/Sub notifications: CONFIRMED including the email format

> "If your Cloud Storage service agent is delivering notifications, it must have the **Pub/Sub
> Publisher role (`roles/pubsub.publisher`)** on the Pub/Sub topic."
> "The service agent email address follows the format:
> **`service-PROJECT_NUMBER@gs-project-accounts.iam.gserviceaccount.com`**"
— https://docs.cloud.google.com/storage/docs/reporting-changes

**No rename happened** — checked specifically, because Google did migrate many agents to
`gcp-sa-*`. The service-agents catalogue (https://docs.cloud.google.com/iam/docs/service-agents)
still lists "*Google Storage Service Agent · `service-PROJECT_NUMBER@gs-project-accounts.iam.gserviceaccount.com`*",
sitting directly beside entries that *did* get the new naming (`...@gcp-sa-iap...`). Both halves of
claim 11 **CONFIRMED**.

Useful addition from the same page: "*There might be a delay of several seconds between assigning
the role and having it applied... If you grant this permission programmatically, wait 30 seconds
before configuring Cloud Storage.*" That is a real race in an IaC run and belongs in the
`gcp.gcs.pubsub-notifications` node.

### F-33 — Audit-log streams: 2 CONFIRMED, and the `unverified:` on Policy Denied is now SETTLED

From https://docs.cloud.google.com/logging/docs/audit and
https://docs.cloud.google.com/stackdriver/pricing:

| Corpus claim | Verdict |
|---|---|
| Admin Activity + System Event always on, cannot be disabled | **CONFIRMED** — "*Admin Activity audit logs are always written; you can't configure, exclude, or disable them.*" / same for System Event |
| Data Access OFF by default except BigQuery, and charged | **CONFIRMED** — "*Except for BigQuery, Data Access audit logs are disabled by default because they can generate large volumes of data... **Enabling these logs might result in your Google Cloud project being charged for additional log usage.***" |
| Policy Denied "always on... **`unverified:` exact billing treatment**" | **SETTLED — always on AND charged** |

The resolution, verbatim: "**Policy Denied audit logs are generated by default and your Google
Cloud project is charged for log storage. You can't disable Policy Denied audit logs**, but you can
use exclusion filters to prevent Policy Denied audit logs from being stored in Cloud Logging."

So Policy Denied behaves like Admin Activity on the on/off axis and like Data Access on the billing
axis, and **an exclusion filter is the only cost lever**. Update the `_gcp-source-catalog.md` table
row and drop the `unverified:`.

**CORRECTION REQUIRED — scope the word "free."** The catalogue's table says Admin Activity and
System Event are "Charged to generate? **No**". The free-ness attaches to the `_Required` bucket,
not to the log type: "*There are no storage charges for logs stored in the `_Required` log
bucket*", and the Log Router is "*No additional charge*" — **but the destination bills separately**
(the audit page points at "Pub/Sub pricing"). Since this whole node exists to route those logs to
Pub/Sub, "free" without that qualifier is the single most likely source of a surprised customer.
The node's `cost.drivers` block gets this right; the catalogue table does not.

### F-34 — Filter syntax CONFIRMED, plus the `log_id()` inversion that silently breaks it

The `logName:"cloudaudit.googleapis.com%2F<stream>"` form used in `locals.tf` and the corpus is
**correct**, component by component:
- URL-encoding is mandatory: "*You must URL-encode the log name, as shown:*
  `logName = "projects/my-project-id/logs/cloudaudit.googleapis.com%2Factivity"`" — shown directly
  beneath `logName = "projects/my-project-id/logs/activity" -- WRONG!`
  (https://docs.cloud.google.com/logging/docs/view/logging-query-language)
- `:` is documented: "*The **substring operator ( : )** ... is handled like equality except that the
  right-hand operand need only equal some part of the left-hand field.*"
- Google's own troubleshooting page uses the identical construction:
  `logName: "logging.googleapis.com%2Fsink_error"`

**Trap to add — the encoding rule INVERTS for `log_id()`:** "*Note: **Don't URL-encode the argument
of the log_id function.** A query statement that uses URL-encoding of the argument, like
`log_id("cloudaudit.googleapis.com%2Factivity")`, **won't match any log entries**.*" A filter that
matches nothing and raises no error is exactly this corpus's `silent: true` category. Add it.

Also **CONFIRMED**, and both are load-bearing for F-03:
- **An empty filter matches everything:** "*If you don't set a filter, all log entries from your
  selected resource are routed to the destination.*" (configure_export_v2 and aggregated_sinks);
  "*An empty filter matches all logs.*" (gcloud reference). This is the vendor confirmation that
  F-03's variable combination is as bad as stated.
- **Write-time, no backfill:** "*Log sinks can't retroactively route log entries. That is, a log
  sink can't route a log entry that was received before the sink was created.*" and "*Previously
  received log entries aren't backfilled.*" (https://docs.cloud.google.com/logging/docs/routing/overview).
  The corpus repeats this correctly in five places — **CONFIRMED, do not soften it.** One escape
  hatch worth knowing: you *can* retroactively copy from a log bucket to Cloud Storage.

Minor over-match note: the gcloud artifact's default filter is
`logName:"cloudaudit.googleapis.com"` (no stream suffix), which by substring semantics catches
activity + data_access + policy + system_event together. That is deliberate ("start broad") and the
comment says so — but it is the *broad* option presented as the default command while the tighter
one is commented out, and `data_access` in it will match nothing until the IAM audit config is
enabled. Both facts are documented elsewhere in the node; consider making the tight filter the
uncommented default.

### F-35 — Sink quotas: CONFIRMED

> "**You can create up to 50 exclusion filters per sink.** Note that the length of a filter can't exceed 20,000 characters."
— https://docs.cloud.google.com/logging/docs/export/configure_export_v2
> "Number of **exclusion filters** | **50 per sink** | **Cannot be increased.** If you need more than 50 exclusion filters, then refine the inclusion filter."
— https://docs.cloud.google.com/logging/quotas

Also **CONFIRMED**: 200 sinks per project/billing account/folder/organization, increasable to
4,000; 20,000-character cap on inclusion *and* exclusion filters. The corpus's
`quotas_limits` block and the module's `exclusions` docstring are both accurate. The corpus's
extra "*and the limit is NOT hierarchical*" is not in the quoted text — `unverified:`, though it is
consistent with the per-container phrasing.

---

## Stale-duplicate sweep (using the ROADMAP's own "facts that changed the corpus" table as seeds)

Every row in that table is a claim that *changed*, so each is a candidate for an uncorrected copy
elsewhere. F-04 was found this way; systematic sweep found three more.

### F-36 — `docs/ROADMAP.md` contradicts its OWN correction row, 110 lines apart

**Lines 35-38** (section "Next, in order → 2. Azure policy node"), verbatim:

> "The highest-value node in the corpus, and the external research explains why: **no public
> alternative exists.** ALZ's diagnostic-settings policies are Log-Analytics-only and deprecated;
> AVM only covers resources you deploy through AVM. **Fork ALZ's 55 policy definitions** for their
> per-resource-type log-category lists (the expensive part, free) and swap the destination."

**Line 149**, in the same file, says the opposite:

> "**Corrected my own earlier claim. Do not fork 140 policies.** The template already used the
> built-ins; my write-up overstated the gap"

And `docs/EXTERNAL-LANDSCAPE.md:137,141` instructs explicitly: "*do not repeat the claim that no
built-in exists*" / "*Say **that**, not 'no public alternative exists.'*"

The corpus node itself (`corpus/azure/azure.policy.log-streams.yml:56-64`) is **correct** and
handles the two-catalogue distinction well. So the defect is isolated to the ROADMAP's planning
section, which was never updated when the correction landed.

**CORRECTION REQUIRED** — `docs/ROADMAP.md:35-38`. Exact wrong text: "**no public alternative
exists**" and "**Fork ALZ's 55 policy definitions**". This is a *planning* section, so it is also
an active instruction to do work the same document already says not to do.

### F-37 — `DS_EH_*` has propagated to 5 files, including the customer-facing guided experience

`grep -rn "DS_EH_"` → 11 hits across `docs/EXTERNAL-LANDSCAPE.md`, `docs/ROADMAP.md`,
`docs/design/guided-experience.md`, `docs/reviews/org-scale-patterns.md`,
`corpus/azure/azure.policy.log-streams.yml`.

Per F-19, `DS_EH_` is a **GitHub-repo filename convention** — the definitions are named by GUID and
the initiative's `policyDefinitionReferenceId`s carry no prefix. A customer told to look for
`DS_EH_*` in their tenant, the portal, or `az policy definition list` finds nothing.

The worst instance is `docs/design/guided-experience.md:770`, which is a **customer-facing surface**
and carries both errors in one cell: "*Uses Microsoft's 140 built-in `DS_EH_*` policies + 2
initiatives — do not fork ALZ's **55**, they are Log-Analytics-only and deprecated.*"

**CORRECTION REQUIRED** in all five files: `DS_EH_*` → "Event Hub diagnostic-settings policies
(initiative `85175a36-2f12-419a-96b4-18d5b0096531`)", and `55` → `53` (see F-20).

### F-38 — Two stale statements in the competitive-gaps table

`docs/ROADMAP.md:172` (gap 4, GCP WIF): "*`corpus/gcp/` is empty, so greenfield*". It is no longer
empty — the same document's section 5 (line 56) describes the two GCP nodes and the catalogue that
now live there. Low severity, but it is in a table earmarked "ready to file as Linear issues", so
it would ship into a ticket.

Also worth noting for the redesign: the ROADMAP's own closing "Note on method" already records the
lesson that produced these — *"have each agent write its report to disk itself, rather than
returning it in the final message."* The same discipline is what is missing for corrections: a
correction landing in one file needs a sweep, not a note. **Recommendation:** add the ROADMAP's
"facts that changed the corpus" table to the CI gate as a grep list — each row's superseded phrasing
becomes a forbidden string. That is cheap and it would have caught F-04, F-36 and F-37
automatically.

### F-39 — CONFIRMED and clean: the `event.action` correction propagated correctly

Checked as a control, to distinguish "corrections don't propagate" from "these three didn't".
`grep -rn "event\.action"` returns **four** hits and every one is a *negative* statement — "*there
is no `event.action` in ACS*", "*not `event.action`*", "*Any rule written against `event.action`
matches nothing*". No file asserts it as a real field. That correction was applied properly, which
shows the process works when someone runs the sweep.

---

## Security review — `templates/gcp/terraform/` (new module)

### F-40 — Least privilege: the IAM design is genuinely good. Three grants, all correctly scoped.

Reviewed every grant in the module. Nothing is over-granted:

| Grant | Scope | Verdict |
|---|---|---|
| `roles/pubsub.publisher` → sink writer identity | the **topic** (`google_pubsub_topic_iam_member`) | **Correct.** Resource-level, not project-level. |
| `roles/pubsub.subscriber` → Abstract's SA | the **subscription** (`google_pubsub_subscription_iam_member`) | **Correct and the best thing in the module.** Not publisher, not project-wide — see F-31. Exactly three permissions, none of them write. |
| (no other bindings) | — | **Correct.** No `google_project_iam_member` anywhere; nothing is granted at project scope. |

Positive notes worth keeping in the redesign: `_iam_member` (additive) is used rather than
`_iam_policy` (authoritative), so the module cannot silently strip a customer's existing bindings —
a genuinely dangerous mistake this module avoids. The dedicated logging project is enforced by
docstring and by a `length() > 0` validation. The `description` on the service account explains its
purpose, which is what an auditor reads.

The one *addition* needed is F-26 (`roles/logging.logWriter`), which is a documented requirement
rather than an over-grant.

### F-41 — Service-account key in state: handled correctly, and better than most. Two hardening gaps.

`create_service_account_key` defaults to **`false`**, the variable docstring names the exact risk
("*it puts the private key in Terraform STATE*"), the `service_account_key` output is
`sensitive = true`, and `abstract_onboarding.credentials` prints the out-of-band `gcloud` command
when the flag is off. **This is the right design** and the honest framing should survive the
redesign as-is.

Two gaps:
1. **`sensitive = true` does not protect state.** The docstring says so, but the *output description*
   ("*Prefer creating it out of band — this value lands in Terraform state*") is the only place a
   reader learns that a `terraform show`, a state file in S3/GCS without CMEK, or a CI artifact
   exposes a permanent credential. Given the module's own finding that the integration has **no
   Workload Identity Federation option** (so this key is long-lived by necessity), the guidance
   should be stronger than "prefer": recommend out-of-band creation as the default path and say
   plainly that enabling the flag makes the state file a secret requiring the same handling as the
   key.
2. **No rotation affordance.** `google_service_account_key` has no `keepers`, so there is no way to
   force rotation through the module. The corpus's answer to the WIF gap is "documented key
   rotation" (`gcp.pubsub.audit-logs.yml` faq) — but the module provides no mechanism for it. Either
   add `keepers = { rotation = var.key_rotation_token }` or drop the in-Terraform key path entirely
   and make out-of-band the only option. The second is cleaner and matches the stated preference.

### F-42 — Insecure/expensive configurations reachable through plausible variable combinations

Enumerated systematically. Three real, one already noted:

| Combination | Outcome | Severity |
|---|---|---|
| `audit_streams = []` + `platform_log_filters = []` (both accepted) | Empty filter → **the entire organization's logs routed**, GKE stdout included, billed on both sides. Vendor-confirmed: "*An empty filter matches all logs*" | **High** — see F-03 |
| `custom_filter` set to anything | Bypasses **all** validation and all three assembly variables. Documented as an escape hatch, but a typo'd or truncated custom filter is the same empty-filter blast radius with no guard | **Medium.** Add a non-empty + sanity check, or at minimum a `precondition` |
| `sink_scope = "folder"` with `folder_id = ""` | Partial apply: topic + subscription created, sink fails at the API | **Medium** — see F-05 |
| `enable_dead_letter = true` | Orphan topic, false assurance of DLQ coverage | **Medium** — see F-02 |
| `data_access` in `audit_streams` + `data_access_services = []` | Data Access across every service — the 1-2 orders-of-magnitude cost case | **Low.** This one is *well* handled: the default is a scoped two-service list and the docstring says "*Empty list means ALL services, which is the expensive option. Choose it deliberately.*" Deliberate and documented. |

### F-43 — Other module observations (not security, but correctness)

1. **No API enablement.** The gcloud artifact runs
   `gcloud services enable pubsub.googleapis.com logging.googleapis.com`; the Terraform module has
   no `google_project_service`. On a fresh logging project `terraform apply` fails on the first
   Pub/Sub call. The corpus lists it under `prereqs.resources`, so it is known — but the two
   artifacts are not at parity and the Terraform path is the one with no operator reading a
   prerequisites list.
2. **No `exclusions[].disabled`.** The `exclusions` object type omits the provider's `disabled`
   field, so a customer cannot temporarily disable an exclusion without removing it (and losing the
   record of why it existed). Minor, cheap to add.
3. **No CMEK on the topic**, and no `message_storage_policy` (data-residency). Not a defect for most
   customers, but for the regulated customers this material explicitly targets — the same ones who
   will raise the WIF gap — both will be asked about. Worth a documented "not included, here is how"
   rather than silence.
4. **`retention_days` docstring says "7 days absorbs an Abstract-side outage without loss"** — true,
   and correctly identified as "your entire recovery window". Note for the cost section: retention
   beyond the 7-day default is billed as unacked backlog storage, which the corpus node's
   `cost.drivers` does state. Consistent.

---

## GCP Terraform — provider-schema verification (independent second pass)

Verified against `hashicorp/terraform-provider-google` (main, plus tags v5.0.0 and v6.0.0),
`hashicorp/hcl` main source, and OpenTofu v1.12.5. Registry docs where they settle it, provider
**source** where the docs are silent.

### F-44 — F-01 independently reproduced, and now with the mechanism

A second, independent pass reached the same verdict as my F-01 test and supplies the *why* from the
HCL source (`hclsyntax/expression.go`, `ConditionalExpr.Value`):

1. **Both arms ARE evaluated** — `trueResult, trueDiags := e.TrueResult.Value(ctx)` /
   `falseResult, falseDiags := e.FalseResult.Value(ctx)`. So "short-circuits" is the wrong word,
   and Terraform builds dependency edges to **both** resources.
2. **Only the selected arm's diagnostics are surfaced** — `if condResult.True() { diags = append(diags, trueDiags...) } else { diags = append(diags, falseDiags...) }`.
   The untaken `[0]` "Invalid index" is **discarded**. *That* is the actual reason the pattern is safe.
3. Type unification is unconditional (both arms must unify — they do here, both `string`).
4. An unknown condition defers rather than rescues; if it later selects the bad arm it errors at apply.
   Not applicable here — `sink_scope` is a known variable.

Independently executed with the same positive control (a condition resolving to *select* the count-0
arm fails with exactly `Invalid index ... is empty tuple`), and `one(...)` / `concat(a[*], b[*])[0]`
verified equivalent in both directions.

**Verdict stands: no change needed.** `one()` / `concat()[0]` are worth adopting as *style* — they
don't rely on diagnostic-suppression semantics, so the intent is legible to the next reader — but
this is not a bug fix. Avoid `try()`, which would mask genuine errors.

**Scope honestly:** verified on **OpenTofu v1.12.5** (both passes) and the HCL source. Terraform is
not installed on this machine, so `unverified:` on the HashiCorp binary — same HCL code path, so
identical behaviour is expected but untested.

### F-45 — Every resource argument in the module checks out. Two things the module got right that are easy to get wrong.

| Resource / argument | Verdict |
|---|---|
| `google_pubsub_topic` — `project`, `name`, `labels` | **CORRECT** |
| `google_pubsub_subscription.topic = google_pubsub_topic.abstract.id` | **CORRECT** — doc: "*of the form projects/{project}/topics/{{name}} (as in the id property of a google_pubsub_topic), or just a topic name*", and the schema carries `DiffSuppressFunc: CompareSelfLinkOrResourceName`, so **no perpetual diff** either way |
| `ack_deadline_seconds = 60` | **CORRECT** — accepted set is `0` or `10–600` |
| `message_retention_duration` (module computes `retention_days * 86400`) | **CORRECT**, and the module's 1-31 day validation matches the current documented max ("*Cannot be more than 31 days (`"2678400s"`)*"). Note a real doc delta: **v5.0.0 documented 7 days**; the ceiling is API-enforced with no client-side validator, so provider version does not gate it |
| `expiration_policy { ttl = "" }` | **CORRECT** — "*If it is set but ttl is "", the resource never expires.*" Note `ttl` is **(Required)** inside the block, so `expiration_policy {}` is *not* equivalent — the module writes it correctly |
| `retry_policy { minimum_backoff = "10s", maximum_backoff = "600s" }` | **CORRECT** — "*Value should be between 0 and 600 seconds*"; 600s is both the max and the default |
| `google_pubsub_topic_iam_member.topic = ....id` (full path) | **CORRECT.** Registry docs do **not** settle this (their examples use short `.name`); provider source does — `CompareSelfLinkOrResourceName` plus "*We may have gotten either a long or short name*" and `GetImportIdQualifiers` handling `projects/…/topics/…`. State normalizes to the long form, so `.id` is the *safer* input |
| `google_pubsub_subscription_iam_member.subscription = ....id` | **CORRECT** — separate handwritten code path (`GetComputedSubscriptionName`) that passes a full path through. **And the module dodges the trap:** `NewPubsubSubscriptionIamUpdater` calls `GetProject()` and returns its error *before* parsing the path, so a full-path `subscription` with no `project` fails even though the path contains the project. The module sets `project = var.log_project` on both IAM resources (main.tf:126,146) — correct, and worth a comment so nobody "simplifies" it away |
| `google_logging_organization_sink` — `name`, `org_id`, `destination`, `filter`, `include_children`, `exclusions{name,description,filter}` | **CORRECT.** `org_id` has a `StateFunc` stripping `organizations/`, so bare numeric or prefixed both work |
| omission of `unique_writer_identity` on the org sink | **CORRECT** — it exists only on `google_logging_project_sink`; the org sink hardcodes it (`.UniqueWriterIdentity(true)`, with the source comment "*Must use a unique writer, since all destinations are in projects*") |
| `google_logging_folder_sink.folder` | **CORRECT** — "*either `[FOLDER_ID]` or `folders/[FOLDER_ID]` is accepted*", with a `StateFunc` normalizing to bare id. Stable back to v5.0.0 |
| `google_service_account` — `project`, `account_id`, `display_name`, `description` | **CORRECT**; `description` exists ("*Must be less than or equal to 256 UTF-8 bytes*") |
| `google_service_account_key.service_account_id = google_service_account.abstract.name` | **CORRECT** — accepts `projects/{PROJECT_ID}/serviceAccounts/{ACCOUNT}`, and the doc's own example is exactly `google_service_account.myaccount.name`. `private_key` is base64 JSON and `Sensitive: true` in the schema (not documented on the registry page — source confirms) |

### F-46 — One version-constraint hazard the module currently avoids, and should keep avoiding

`intercept_children` exists on `google_logging_organization_sink` on main and at **v6.0.0** but is
**absent at v5.0.0**. The module declares `version = ">= 5.0"`, so *if* anyone adds
`intercept_children` (or `deletion_policy`, newer still) while that constraint stands, the module
breaks on a 5.x release that satisfies its own requirement.

Checked — **the module does not use it** (`grep intercept_children` → no match). So this is not a
current defect. **Recommendation:** either bump to `>= 6.0` to make the constraint honest about what
the module is actually written against, or leave `>= 5.0` and add a comment that nothing newer than
the 5.x surface may be used. Right now the constraint is loose in a way that will bite a future
editor rather than today's user.

### F-47 — Minor: `account_id` validation

`service_account_id` defaults to `"abstract-pubsub-reader"` (valid). No validation block. The real
constraint is stricter than "lowercase letters, digits, hyphens": "*must be 6-30 characters long,
and match the regular expression `[a-z]([-a-z0-9]*[a-z0-9])`*" — i.e. **must start with a lowercase
letter and cannot end with a hyphen**. Worth a `validation` block since every other user-facing
variable in the module has one.

---

## Additional locations for findings already raised

Checked the three nodes not covered above (`azure.activity-log.subscription`,
`azure.event-hub.health-alerts`, `gcp.gcs.pubsub-notifications`) specifically for repeats of
corrected claims:

- **F-06 (consumer lag) has a fourth location, and it is the worst one.**
  `corpus/azure/azure.event-hub.health-alerts.yml:14` — in the node **`summary`**, which the
  redesign will render most prominently: "*Azure Event Hubs publishes **NO consumer-lag metric of
  any kind***". Same fix as F-06.
- **F-09 (compaction) has a third location.**
  `corpus/azure/azure.activity-log.subscription.yml:127` — "*A COMPACTED event hub cannot be used —
  it requires a partition key Azure Monitor does not supply.*" Same fix as F-09. (Second location is
  `azure.entra.diagnostics.yml:171`.)
- **`corpus/gcp/gcp.gcs.pubsub-notifications.yml` — clean.** Its service-agent claim
  (`service-<PROJECT_NUMBER>@gs-project-accounts.iam.gserviceaccount.com` + `roles/pubsub.publisher`,
  at lines 140-143, 165, 188, 245-247, 302, 376-379) is **CONFIRMED verbatim** per F-32, is
  internally consistent across all seven mentions, and its one uncertain item is properly marked
  `unverified:` (line 169, the per-bucket notification-config limit). This node is the best-behaved
  in the corpus on provenance discipline — use it as the template.
- **`corpus/azure/azure.activity-log.subscription.yml`** is otherwise accurate: the 5-setting limit,
  the one-destination-per-type rule, and the 90-minute figure with the explicit note that the Entra
  24h-to-3-day figure does not apply here are all **CONFIRMED** (F-18).

---

## Addenda (end-of-pass verification)

### F-01 ADDENDUM — the parallel session reached the same conclusion and hardened the code anyway

Commit `a5d109c` refactored the very expression F-01 cleared:

```hcl
locals {
  # one() rather than a ternary with [0], deliberately.
  #
  # HCL evaluates BOTH arms of a conditional and then discards the diagnostics of the
  # unselected one — verified against hcl v2.0.0 / v2.16.2 / v2.24.0 and the OpenTofu fork,
  ...
```

So `writer_identity = var.sink_scope == "organization" ? ...[0] : ...[0]` **no longer exists in
main.tf** — `grep "writer_identity = var.sink_scope"` returns nothing.

Three independent investigations (mine with `terraform_data` controls, the second pass against the
HCL source across four versions, and the parallel session's) converged on the same verdict: **the
ternary was safe; the suspected bug does not reproduce.** The refactor to `one()` is the style
change F-01 recommended, taken for the right reason — the commit message notes the ternary "was
safe, but only because a validation block constrains `sink_scope`", and `one()` returns `null`
rather than erroring if a later edit widens that variable. Good change; not a bug fix.

**F-01's verdict stands. Nobody should re-open it.** The rest of the module's findings (F-02 dead
letter, F-03 empty filter, F-05 org_id/folder_id, F-26 logWriter) were re-verified against the
post-`a5d109c` file and **all still hold** — `grep -c dead_letter_policy` → `0`,
`grep logging.logWriter` → no match.

### F-26 ADDENDUM — the `logging.logWriter` grant is aimed at the right resource. Confirmed.

The one thing that could have invalidated correction #10 was whether that sentence governs the
sink's writer identity or the human who creates the sink. Fetched the page and read the section
heading and the preceding sentence:

Section heading: **"Set destination permissions"**. Full context, verbatim:

> "**Grant the principal specified in the sink's writer identity** an IAM role based on the
> destination of the log sink:
> - For all destinations, grant the Logs Writer role (`roles/logging.logWriter`). Specifically, a
>   principal needs the `logging.logEntries.route` permission."

So it is the **writer identity service account**, not the deployer. Correction #10 is correctly
aimed at a topic/project binding on the writer identity, not at a deployer prereq.

### F-47b — `docs/EXTERNAL-LANDSCAPE.md` repo tables: 6 of 6 sampled claims CONFIRMED

**Scope disclosure:** the earlier findings (F-19/20/21) audited only that document's *Azure-policy*
section. Its three repo tables — archived/dead, "does not exist", "worth citing" — were not covered,
and they are the fastest-staling claims in the repo. Sampled six against the live GitHub API,
deliberately picking one from each table plus the two most suspicious dates:

| Claim in the document | Verdict | Evidence |
|---|---|---|
| `Azure/alz-monitor` **ARCHIVED** | **CONFIRMED** | API `archived: true`, last push 2023-10-02 |
| `terraform-aws-modules/terraform-aws-cloudtrail` **does not exist** | **CONFIRMED** | API 404 `Not Found` |
| `Azure/terraform-azurerm-eventhub` **does not exist** | **CONFIRMED** | API 404 `Not Found` |
| `oracle-quickstart/oci-observability-and-management` last commit **2026-08-24**, tier A | **CONFIRMED** | last push 2026-08-24T20:31Z |
| `terraform-google-log-export` "last commit **2026-02-24** and it was a **lint chore**" | **CONFIRMED — and precisely so** | default-branch HEAD is `2026-02-24 chore: update .github/workflows/lint.yaml`. Note `pushed_at` is 2026-08-12 (non-default-branch activity) — **I nearly filed this as a stale date before checking the default branch.** The document's method (last *functional* commit on main, not `pushed_at`) is the correct one and it applied it correctly |
| `caf-enterprise-scale` "**Soft-deprecated.** No code change in ~7.5 months... not archived" | **CONFIRMED** | `archived: false`; default-branch HEAD `2026-01-05` → ~7.7 months before the document's 2026-08-25 research date. A `docs: add deprecation notice for Terraform CAF Enterprise Scale module (#1298)` commit exists (2025-07-28), supporting "soft-deprecated" |

**No corrections. This document's repo research is the most reliable material in the repo** — it
distinguishes `archived` from dead, `pushed_at` from default-branch HEAD, and functional commits
from bot chores, which is exactly the standard it sets for itself ("*Never cite a repo without
checking `archived` and the last *functional* commit*"). It meets it.

`unverified:` — not sampled: the OTel `seeking_new: true` codeowner flags, the ~298
`event_hub_authorization_rule_resource_id` AVM hit count, the "11 same-named repos with 0 stars
each" claim, and the `vectordotdev/vector` `aws_s3` assessment. These are lower-stakes (they inform
our roadmap, not a customer's build) but they are unaudited.

### F-48 — Commit `2f091b0` overclaims the GCP module's tier in its own message

`git log --oneline` shows: `2f091b0 Add deployable GCP artifacts — **a validated Terraform module** and a guided deploy script`.

The module's own header says `Provenance: schema-reviewed. ... NOT applied against a live project`,
and `docs/ROADMAP.md` section 5 says "**All GCP artifacts are `schema-reviewed`, not `validated`**".
Under the repo's own vocabulary (F-24), `validated` means a linter passed — `tofu validate` did pass,
so the word is arguably defensible. But it is the tier name, in a commit message, applied to an
artifact the repo elsewhere insists is *not* that tier. Given F-25 (the module sits outside the gate
entirely), the commit message is currently the only place a tier is asserted for it — and it asserts
the wrong one. Low severity; worth a note in `docs/CANONICAL-SOURCES.md` when the module is
registered.

---

---

## CORRECTIONS REQUIRED

Must fix before publishing. Ordered by what does the most damage in front of a customer.

| # | File and exact wrong text | Fix |
|---|---|---|
| **1** | `corpus/azure/azure.event-hub.source.yml` console_walkthrough step 6 (lines 374-375) — `expected: A policy named abstract-diagnostics-send with Send only.` / `gotcha: Diagnostic settings need Send.` **And** the shipped `Abstract-MS-Azure /solutions/templates/source/eventhub-source.bicep:365-373` `properties: { rights: [ 'Send' ] }`, whose output feeds `tenant/entra-diagnostics.bicep`, `subscription/activitylog.bicep` and `policy/abstract-logstreams-policy.bicep` | Microsoft documents **"Streaming to event hubs requires `Manage`, `Send`, and `Listen` permissions."** Change the recommended posture to a dedicated **`Manage`** rule (Manage includes Send and Listen), kept distinct from `RootManageSharedAccessKey`. Stop claiming producer-side least privilege until live-tested. **F-14** |
| **2** | `corpus/azure/azure.event-hub.source.yml:273` — `Entra ID P1/P2 licensing is also required for sign-in logs.` | Contradicts `azure.entra.diagnostics.yml:166` and the project's own recorded correction. Delete/replace with the Entra node's wording; keep the Sentinel-vs-Event-Hub distinction. **F-04 / F-16** |
| **3** | `azure.event-hub.source.yml:685, 785`; `azure.event-hub.health-alerts.yml:14` + `:323` (summary + troubleshooting); `docs/ROADMAP.md:127`; `docs/reviews/cloud-architect-azure-event-hub.md:534` — "no consumer-lag metric **of any kind**" | `ConsumerLag` exists as an **ApplicationMetricsLogs** field on **Premium/Dedicated**. Restate as "no consumer-lag *platform metric* at any tier, so no metric alert is possible; `ConsumerLag` requires Premium/Dedicated + a log alert." **F-06** |
| **4** | `azure.event-hub.source.yml:774` and `docs/ROADMAP.md:141` — retention "**capped by** 84 GB per throughput unit" / "whichever runs out first" | 84 GB/TU is an **included allowance with billed overage**, not a cap: "*the size that exceeds the allowance is charged at the published Azure Blob storage rate.*" Currently reads as silent data loss; the real outcome is a surprise bill. **F-07** |
| **5** | `azure.event-hub.source.yml:761` and `:837` — "1 TB/day at 3x peak needs **~37 TU and 37 partitions**" | ~**35** TU on the plain decimal reading, and the **32-partition limit** is the binding constraint, not the 40-TU ceiling. State the assumed average event size — at 300 B events the same load needs ~116 TU. Verdict "does not fit Standard" is correct and stays. **F-08** |
| **6** | `azure.event-hub.source.yml:320`, `azure.entra.diagnostics.yml:171`, `azure.activity-log.subscription.yml:127` — "A COMPACTED event hub CANNOT be used — it requires a partition key, which Azure Monitor does not include." | No Microsoft statement supports the Azure Monitor half. Re-ground on two documented facts: compaction discards all but the latest event per key (wrong for an append-only audit stream), and the cleanup policy is create-time-only. Mark the partition-key premise `unverified:`. **F-09** |
| **7** | `azure.event-hub.source.yml:848` reviews.soc, `corpus/gcp/_gcp-source-catalog.md:15`, `docs/ROADMAP.md:140`, `docs/reviews/soc-azure-event-hub.md:529` — "NSG and VNet flow logs **cannot reach an Event Hub at all**" | Schema half is confirmed; the absolute is refutable. Say "**no native path**; reaching one needs an intermediate hop Microsoft does not document end-to-end for flow logs." Add the `NetworkSecurityGroupFlowEvent` trap (ARM accepts it, no data arrives) as `silent: true`. **F-15** |
| **8** | `templates/gcp/terraform/main.tf:60-68` + `variables.tf:143` — `enable_dead_letter` | Creates an orphan topic and **no `dead_letter_policy`**. Either wire it fully (policy + Pub/Sub service-agent publisher on the DLQ and subscriber on the subscription + a DLQ output) or delete the variable. Do not ship the half. **F-02** |
| **9** | `templates/gcp/terraform/locals.tf` + `variables.tf` — `audit_streams = []` passes validation | `effective_filter` becomes `""`, and Google confirms "*An empty filter matches all logs*" — the whole org's logs, GKE stdout included. Add a guard that `effective_filter` is non-empty. **F-03** |
| **10** | `templates/gcp/terraform/main.tf:126` + `corpus/gcp/gcp.pubsub.audit-logs.yml` prereqs + gcloud artifact + `_gcp-source-catalog.md` — writer identity granted only `roles/pubsub.publisher` | Google documents "*For all destinations, grant the Logs Writer role (`roles/logging.logWriter`)*" **in addition**. Add it; mark enforcement `unverified:`. **F-26** |
| **11** | `templates/gcp/terraform/main.tf` block-3 comment, `outputs.tf` `sink_writer_identity`, corpus prereqs/troubleshooting, `_gcp-source-catalog.md` — writer identity "holds **NO permissions at all**" | Identity is **shared per parent resource** since 2023-05-22, so a brownfield org's second sink reuses one that may already hold grants. Use the documented line instead: "*Until you grant this identity write-access to the destination, log entry exports from this sink will fail.*" **F-27** |
| **12** | `docs/ROADMAP.md:35-38` — "**no public alternative exists**" and "**Fork ALZ's 55 policy definitions**" | Contradicted by line 149 of the same file and by `EXTERNAL-LANDSCAPE.md:137,141`. Stale planning text that instructs work the document elsewhere forbids. **F-36** |
| **13** | `DS_EH_*` in `docs/EXTERNAL-LANDSCAPE.md`, `docs/ROADMAP.md`, `docs/design/guided-experience.md:770`, `docs/reviews/org-scale-patterns.md`, `corpus/azure/azure.policy.log-streams.yml:60` (11 hits) | `DS_EH_` is a **GitHub filename convention** — definitions are named by GUID; a customer searching their tenant finds nothing. Use "Event Hub diagnostic-settings policies (initiative `85175a36-…`)". Also `55` → `53`. **F-19 / F-37 / F-20** |
| **14** | `docs/ROADMAP.md:151` + `docs/reviews/org-scale-patterns.md:1022` — "the portal one-click path is **subscription-only**" | Only **Option 3** (remediation inside the assignment wizard) is subscription-only; portal Options 1 and 2 work at management-group scope. **F-22** |
| **15** | `azure.event-hub.source.yml:651` troubleshooting — "the `assignPermissions`/`strongType` flag ... is a PORTAL-ONLY convenience and **does nothing** for a Bicep or CLI deployment" | "Does nothing" is one step past the evidence, and `strongType` is a **different field** (portal picker UX, unrelated to permissions). Split them and say "no equivalent behaviour is documented for ARM/Bicep/CLI." **F-23** |
| **16** | `corpus/gcp/_gcp-source-catalog.md` — Policy Denied "`unverified:` exact billing treatment"; and Admin Activity / System Event "Charged to generate? **No**" | Policy Denied is now **SETTLED: always on AND charged**, exclusion filters the only lever. And "free" attaches to the **`_Required` bucket**, not the log type — routing to Pub/Sub bills Pub/Sub. **F-33** |
| **17** | `templates/gcp/terraform/variables.tf` — `org_id` / `folder_id` both default `""` with no cross-check against `sink_scope` | Passes `validate`, fails at apply after the topic and subscription exist — a partial apply on a security pipeline. Add a `precondition` or variable validation. **F-05** |
| **18** | `templates/gcp/terraform/` is referenced by **no** corpus node and absent from `docs/CANONICAL-SOURCES.md`; `gcp.pubsub.audit-logs.yml` ships a **divergent** second copy of the same IaC inline | Register it as the node's `kind: terraform` artifact via `external_path` so it inherits the provenance gate; reduce the inline block to an excerpt. Otherwise the redesign renders two contradictory Terraform snippets and the polished one is the unreviewed one. **F-25** |
| **19** | `docs/ROADMAP.md:172` — "`corpus/gcp/` is empty, so greenfield" | No longer true (see the same file's line 56). It sits in a table marked "ready to file as Linear issues", so it would ship into a ticket. **F-38** |
| **20** | `azure.event-hub.source.yml:323` quotas_limits — "**Standard tier:** 10 event hubs per namespace, 20 consumer groups per hub, and **12 authorization rules per namespace**" | The 12-rule limit is a **"Common limits for all tiers"** entry, not tier-specific. The `perHubSasRules` warning depends on it, so get the scope right. No per-*entity* figure is documented — do not assert one. **F-12** |

### Open items that must be resolved or labelled before publication

- **`unverified:` — whether Send-only actually works** for a diagnostic setting. One live test
  settles it and it gates a least-privilege claim. Highest-value test in this audit.
- **`unverified:` — whether `roles/pubsub.subscriber` alone is sufficient** for Abstract's
  `default.google_cloud_pub_sub.0_0_11` connector. The role does **not** include
  `pubsub.subscriptions.get`; if the connector calls it, the failure is `PERMISSION_DENIED` on a
  correctly-configured subscription and will be misdiagnosed as the publisher-vs-subscriber bug this
  node exists to fix. **F-31**
- **`unverified:` — whether `logging.logWriter` is enforced** for Pub/Sub sink destinations. Add the
  grant regardless (documented, free, harmless). **F-26**
- **`unverified:` — Terraform (HashiCorp binary) behaviour** on the conditional pattern. Verified on
  OpenTofu 1.12.5 twice plus the HCL source; same code path, but not executed on Terraform. **F-01 / F-44**

---

## CONFIRMED

Held up under vendor-doc checking. Nobody should re-litigate these.

**Azure Event Hubs**
- Runtime audit logs are **Premium/Dedicated only** — `compare-tiers` shows `N/A | N/A | Yes | Yes`. Read attribution is genuinely impossible on Standard. (claim 14)
- **Auto-Inflate never scales down automatically** — Microsoft's words: "*Auto inflate doesn't automatically scale down the number of TUs when ingress or egress rates drop below the limits.*" Also Standard-only, and free as a feature. (claim 4) **F-11**
- Standard **1-40 TU**; **32 partitions** max, **immutable on Basic/Standard**, increase-only on Premium/Dedicated; **10 hubs**/namespace; **20 consumer groups**/hub; **12 authorization rules per namespace** (all tiers); 1 TU = 1 MB/s **or** 1,000 events/s ingress. (claim 13) **F-12**
- Premium Processing Units are **1/2/4/6/8/10/12/16** — the corpus is right and the template's "1/2/4/8/16" was wrong. (**F-10**)
- Standard retention ceiling is **7 days**; the **84 GB/TU** figure is real (it is "capped" that is wrong — see corrections). (claim 3) **F-07**
- **Zone redundancy is automatic and free** on Standard/Premium — so the absent `zoneRedundant` property is genuinely not a gap. Add the caveat that an **existing** namespace cannot be converted. **F-13**
- The overall verdict that **1 TB/day at 3x peak does not fit Standard** — correct, and *more* true than stated once event size is considered. (claim 5) **F-08**

**Azure Monitor / diagnostic settings**
- Microsoft documents **Manage + Send + Listen** for streaming to Event Hubs, plus `ListKey` to create the setting. The corpus's caveat was right to exist. (claim 6) **F-14**
- **Max 5 diagnostic settings per resource**; **one destination of each type per setting**; **"within 90 minutes"** for first data on Azure resources. (claim 13) **F-18**
- The `Microsoft.Network/networkWatchers/flowLogs` resource has a **required `storageId` and no Event Hub property in any of 34 API versions**. (claim 1, schema half) **F-15**
- **NSG flow logs retire 2027-09-30**, and Azure will delete existing flow-log resources. **F-15**

**Entra ID**
- **Audit and sign-in logs are `Yes` on Entra ID Free** on two Microsoft pages, and the four sign-in **export categories carry no license annotation anywhere**. The widely-repeated P1/P2 claim is **Sentinel-specific** — a competitive point in our favour. (claim 7) **F-16**
- P1/P2 genuinely required for **ProvisioningLogs**, **MicrosoftGraphActivityLogs**; P2 for ID Protection risk categories.
- Entra first data: **"up to three days"** — the 90-minute figure does not apply. **F-18**
- Free-vs-premium retention is **7 vs 30 days for both** audit and sign-ins.

**Azure governance**
- **New subscriptions default to the Tenant Root Group** — "*New subscriptions automatically default to the root management group when they're created.*" (claim 9) **F-17**
- **140** policies in initiative `85175a36-2f12-419a-96b4-18d5b0096531` (allLogs) and **69** in `1020d527-2764-4230-92cc-7035e4fcf8a7` (audit) — counts and GUIDs exact. (claim 8) **F-19**
- **ALZ's `Deploy-Diagnostics-*` set: 53/53 deprecated, 53/53 Log-Analytics-only, 0 with any `eventHub*` parameter** in both live repos. (claim 8) **F-20**
- **No Microsoft built-in for Activity Log → Event Hub** — verified across all 5,130 built-in definitions in both directions. Log Analytics has one (`2465583e-…`); Event Hub and storage have none. A real, defensible differentiator. (claim 8) **F-21**
- **Remediation is per member policy** (140 tasks for the allLogs initiative), and **DeployIfNotExists does not touch existing resources without one**. **F-22**
- **Policy managed-identity roles are auto-granted only via the portal** — every IaC path must hand-grant. **F-23**

**GCP**
- An aggregated sink at org/folder scope with `--include-children` covers **all contained projects and folders**, so future projects are in scope by containment. (claim 10) **F-28**
- The sink's writer identity must be granted access before exports work; **`exports/error_count`**, a **`sink_error`** entry and an **`[ACTION REQUIRED]`** email from `logging-noreply@google.com` all exist. GCP genuinely is the only one of the four clouds with a first-class signal here. (claim 10) **F-29**
- A Pub/Sub subscription with the default expiration policy is **deleted after 31 days** of subscriber inactivity; `ttl = ""` / `--expiration-period=never` prevents it. (claim 10) **F-30**
- Abstract needs **`roles/pubsub.subscriber` on the subscription**, not publisher — `pubsub.subscriptions.consume` is the pull permission and is required "*on the requested subscription*". `roles/pubsub.publisher` grants only `pubsub.topics.publish`. **The live Notion page telling customers to grant Publisher is a real bug.** (claim 11) **F-31**
- The **GCS service agent** is `service-<PROJECT_NUMBER>@gs-project-accounts.iam.gserviceaccount.com` (no rename to `gcp-sa-*`) and needs **`roles/pubsub.publisher`** on the topic. (claim 11) **F-32**
- Admin Activity + System Event **always on, cannot be disabled**; Data Access **off by default except BigQuery** and charged. **F-33**
- `logName:"...%2F<stream>"` filter syntax is correct; **URL-encoding is mandatory** for `logName`; an **empty filter matches everything**; routing is **write-time with no backfill**. **F-34**
- **50 exclusion filters per sink** (cannot be increased), 20,000-character filters, 200 sinks per container. **F-35**

**The new GCP Terraform module**
- The **`sink_scope` count-based conditional works** — tested twice, with a positive and a negative control, plus the HCL source mechanism. Do not "fix" it. **F-01 / F-44**
- **Every resource argument matches the real google provider**, including the two easy-to-get-wrong ones: full-resource-id inputs to both `_iam_member` resources (safe, and `.id` is the *safer* form), and setting `project` on the subscription IAM member (without which the updater errors before it parses the path). **F-45**
- Omitting `unique_writer_identity` on the org sink is **correct** — it exists only on the project sink. **F-45**
- **The IAM design is genuinely least-privilege**: three grants, all resource-scoped, no project-level bindings, additive `_iam_member` rather than authoritative `_iam_policy`. **F-40**
- **The service-account-key risk is handled correctly** — default `false`, named in the docstring, `sensitive = true`, out-of-band command surfaced when disabled. Better than most modules. **F-41**
- **The dead-letter default (off) is the right call** — and the stated reason ("a DLQ nobody reads converts a loud failure into a silent one") is sound. The defect is that the flag does nothing when turned *on*, not the default. **F-02**

**The corpus's own machinery**
- **Provenance tiers are honest.** `validated` is explicitly defined as linter-only, `deployed` is a separate unclaimed tier, and `ci/validate_corpus.py` enforces the evidence requirement — gate run clean: `7 node(s) checked, 0 error(s), 4 warning(s)`. The GCP nodes' self-demotion to `schema-reviewed` is correct. **F-24**
- **The `event.action` correction propagated cleanly** to every one of its four locations — evidence the sweep process works when it is actually run. **F-39**
- `docs/reviews/entra-log-categories.md` and `docs/reviews/silent-failures-and-tuning.md` are the **strongest documents in the repo**: they record negative searches, separate VERIFIED from `unverified:`, and correctly split the Sentinel-specific licence gate from the general one. `corpus/gcp/gcp.gcs.pubsub-notifications.yml` is the best-behaved corpus node. Use all three as the model for the redesign.
- `docs/EXTERNAL-LANDSCAPE.md`'s method lesson — "*'no public module exists' is a claim about a search, not about the world. Name the catalogue you searched*" — is the most valuable paragraph in the repo and should survive verbatim.

---

**FINAL COUNT (verified):** `grep -c '^### F-'` → 51 finding headings · 20 corrections required ·
audited 2026-08-26 against commit `a5d109c`.
