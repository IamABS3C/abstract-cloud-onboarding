# Guided Experience Design — Azure/GCP Cloud Onboarding Hub

status: complete · 2026-08-26

_Owner: product design. Started 2026-08-25. Sections appended as completed._

---

## 0. Three findings that reshape the brief

The stakeholder asked for "options, menus, builders, designers, validators, scenarios, use
cases." Before designing those, three things in the existing data change what they should be.

### 0.1 The `decision` blocks are mostly facets, not a tree

The brief assumes the decision data is a directed graph waiting for a walker. Read the actual
`leads_to` values:

<table fit-page-width="true" header-row="true">
	<tr><td>Node</td><td>Decisions</td><td>Hops to another node</td><td>Resolve to the same artifact</td><td>`stop:` terminals</td></tr>
	<tr><td>`azure.event-hub.source`</td><td>7</td><td>**1** (`q-scope`)</td><td>6 → `bicep`</td><td>1 (Basic tier)</td></tr>
	<tr><td>`gcp.pubsub.audit-logs`</td><td>5</td><td>**0**</td><td>5 → `gcloud-cli`</td><td>1 (filter = Everything)</td></tr>
</table>

`q-tier` does not lead to `q-auth`. Within a node the questions are **orthogonal facets** that
each set a parameter on one recommended artifact — `enableRbac`, `createStorageAccount`,
`allowedIpRanges`, `capacity`, `--include-children`, the sink filter. Only Azure's `q-scope`
genuinely routes, to three sibling nodes.

**Consequence: Azure needs a router, GCP needs a configurator.** Two different UIs, and a
seven-level nested-toggle wizard would be the wrong structure for both — nobody finishes seven
levels to arrive where they started. Design the depth-1 case as depth-1.

### 0.2 The two `stop:` terminals are the most valuable UI element in the corpus

Twelve decisions produce two hard "no"s:

- `azure.event-hub.source / q-tier` → *"Basic cannot meet the requirements — 1-day retention,
  `$Default` consumer group only, no firewall. Lab use only."*
- `gcp.pubsub.audit-logs / q-filter` → *"This routes GKE container stdout/stderr and all Data
  Access. Nobody has budgeted for that. Narrow it or agree the number first."*

A flow that can tell a customer **no** reads as a recommendation engine. A flow that always says
yes reads as documentation with extra clicking. Every `stop:` gets a red terminal callout that
visibly ends the branch, and the scenario library gets at least one `Anti-pattern` row per cloud
for the same reason.

### 0.3 Everything here is a generator spec, not a page design

`docs/CROSS-SESSION-CONTRACT.md` is explicit: hand-editing a generated page is silently
overwritten on the next sync. So progressive disclosure, per-flavour tabs, trust badges and the
calculator embed are all **things `gen_notion.py` must emit**. This document specifies blocks and
collapse rules, not layouts. Where a section needs a page mock, read it as "what the generator
produces," and the acceptance test is a `--plan` diff, not a screenshot.

Block vocabulary is limited to what the MCP can actually create (verified against
`notion://docs/enhanced-markdown-spec`): `<details>`, toggle headings (`{toggle="true"}`),
`<tabs>`, `<columns>`, `<callout>`, `<database data-source-url=…>` linked views,
`<synced_block>`, ` ```mermaid `, `<embed>`, `<table_of_contents/>`. **Not** buttons, forms,
database automations or chart layouts — those are browser-only and must never be promised as
part of an MCP deliverable.

---

## 1. The jobs to be done

Anchored on the corpus's own `ask_who` field rather than invented personas — the customer-side
humans are already enumerated per question (cloud platform owner, security architect, network
security, FinOps sign-off, compliance/control owner, data owner, org-IAM holder). GCP's `q-scope`
literally instructs *"IDENTIFY THIS HUMAN BEFORE THE CALL."* That is the job.

### 1.1 SE on a call, screen shared, 40 minutes

**Trying to accomplish:** convert a vague "we're on Azure and GCP" into a shape with a name, a
number, and a list of who-owes-what — without ever saying "let me check and get back to you."

**Failure mode today:** the SE reads a 4,000-word page aloud, or improvises. Both produce a
call recording nobody can act on.

**Done looks like:** a filled decision set for the chosen node, plus **a named owner against
every question they could not answer on the call**. Not "learn Azure." The deliverable is a
paste-able block:

```text
Azure Event Hub source — decisions captured 2026-08-26
  q-tier          Standard                        ✔ answered on call
  q-auth          Service principal               ✔ answered on call
  q-ingestion     AMQP                            ✔ answered on call
  q-scope         ↳ ROUTES TO azure.policy.log-streams
  q-network       UNANSWERED → network security team (Priya?)  ← blocks deploy
  q-audit         UNANSWERED → control owner                   ← blocks tier choice
  q-region        westeurope                      ✔
Sizing: 340 GB/day measured peak → 13 TU / 32 partitions → Standard, fits
            (partitions = min(32, next_pow2(2 x 13)); immutable, so over-provision now)
Next action: SE emails the two unanswered questions with the `why_it_matters` text attached
```

The last line is the whole product. `why_it_matters` exists so the SE does not have to justify
the question themselves.

### 1.2 Customer's cloud engineer, alone, on a Tuesday

**Trying to accomplish:** deploy the thing without becoming an expert in Abstract, and prove it
worked well enough to close the ticket.

**Failure mode today:** they get a template with unexplained parameters, deploy it, see no
events, and cannot tell whether the fault is theirs, Azure's, or Abstract's. Ten of fifteen
Azure troubleshooting entries are `silent: true` — no error, just zero events. That is the
experience being designed against.

**Done looks like:** (a) a **parameter set** they can drop into their own IaC in their own
pipeline — not our repo, not our CI; (b) the `verification` ladder run top to bottom, each step
isolating one layer so a failure localises; (c) having read the silent-failure list *before*
deploying, because after is too late. Their success criterion is `data_ingested > 0` with a
named cause for every step that failed.

They will not use a wizard that requires an account. Every artifact must be obtainable
anonymously, over HTTPS, in one click.

### 1.3 Abstract engineer (CSA / integrations)

**Trying to accomplish:** decide whether a path is safe to recommend, and if it breaks, localise
it in minutes.

**Failure mode today:** cannot tell a validated artifact from a plausible one. Provenance exists
in the corpus precisely because "writing plausible-looking Terraform from recall is the single
fastest way to destroy a knowledgebase's credibility."

**Done looks like:** the Abstract-side integration config fields resolved (`abstract_integration.config_fields`),
the silent-failure list checked against the symptom, and **the artifact's own provenance tier
plus the exact command that produced it** visible without leaving the page. Node-level trust is
not enough — see §4.

### 1.4 The shared object all three want

All three jobs terminate in the same artifact: **a decision set + a parameter set + an owner
list**. That is a handoff contract, and the Launchpad already ships one for AWS (trust pack →
deployment record, versioned JSON). It is the reason §2's "result screen" is not a wizard's
victory page but an exportable record.

---

## 2. The guided decision flow, designed for real Notion

### 2.1 The shape: a shallow router, then a flat configurator

Two layers, and never more than two.

**Layer 1 — the router (hub page).** One question per cloud, at most. Azure's is `q-scope`,
which is the only decision in either node that genuinely selects a different node. GCP has no
router at all: one aggregated sink at organisation scope *is* the answer, and `q-scope` there is
a parameter (`--include-children` at org / folder / project), not a fork. Saying so is more
useful than manufacturing symmetry.

**Layer 2 — the configurator (node page).** Every remaining decision is a **flat sibling
toggle**, not a nested one. Six of Azure's seven and five of five on GCP resolve to the same
recommended artifact with different parameter values, so nesting them encodes a dependency that
does not exist and buries `q-region` six clicks deep for no reason. Flat also means a reader can
answer them in any order, which is how a call actually goes.

The mermaid below is the **interaction**, i.e. the reader's click path through blocks — not the
data model. Validated as a `flowchart` before committing.

```mermaid
flowchart TD
    HUB["HUB PAGE<br>Start here"] --> CLOUD{"Which cloud?<br>tab group"}

    CLOUD -->|Azure tab| ROUTER["ROUTER — one question<br>q-scope: one subscription, whole<br>estate, or Entra identity?<br><i>3 nested details, depth 1</i>"]
    CLOUD -->|GCP tab| GNODE["gcp.pubsub.audit-logs<br>no router — one node<br>covers the whole estate"]

    ROUTER -->|One subscription| N1["azure.activity-log.subscription"]
    ROUTER -->|Whole estate + future subs| N2["azure.policy.log-streams"]
    ROUTER -->|Entra tenant identity| N3["azure.entra.diagnostics"]
    ROUTER -->|Build the hub first| N4["azure.event-hub.source"]

    N1 --> CFG
    N2 --> CFG
    N3 --> CFG
    N4 --> CFG
    GNODE --> CFG

    CFG["CONFIGURATOR — flat, not nested<br>one details block per decision<br>each sets a PARAMETER, not a branch"]

    CFG --> F1["why_it_matters callout"]
    CFG --> F2["ask_who chip + owner to-do"]
    CFG --> F3["options table with consequence"]
    CFG --> STOP{"any option a stop: ?"}

    STOP -->|yes| DEAD["RED TERMINAL CALLOUT<br>branch ends here<br>Basic tier / filter=Everything"]
    STOP -->|no| RESULT

    F1 --> RESULT
    F2 --> RESULT
    F3 --> RESULT

    RESULT["RESULT SCREEN<br>same page, below the fold"]
    RESULT --> R1["tabs: one per IaC flavour<br>each with its OWN trust badge"]
    RESULT --> R2["parameter set<br>copy-paste code block"]
    RESULT --> R3["linked db view<br>filtered to this transport"]
    RESULT --> R4["scenario row mention<br>the named shape"]
    RESULT --> R5["worksheet: duplicate this page<br>checkboxes become engagement state"]

    DEAD --> BACK["back to ROUTER<br>with the reason stated"]
```

### 2.2 The interactivity that survives the no-buttons constraint

Buttons, forms and database automations are browser-only and cannot be part of an MCP
deliverable. Three mechanisms remain, and they are enough:

1. **`<details>` toggles** — click to reveal. The only navigation primitive available.
2. **To-do checkboxes (`- [ ]`)** — reader-editable state, no automation required. A reader
   ticking a box on a Notion page is real, persistent interaction. This is the single most
   under-used affordance available to us and it carries the whole worksheet idea.
3. **`notion-duplicate-page`** — the MCP *can* duplicate a page. Template buttons are
   browser-only, but the thing a template button does is available both agent-side (MCP) and
   reader-side (right-click → Duplicate). So "start a worksheet for this engagement" ships
   without a button.

### 2.3 Block specification — the router (hub page)

Emitted by `gen_notion.py` into the hub, one `<tab>` per cloud with rows in the database.

```markdown
## Start here — pick your path {toggle="false"}

<callout icon="🧭" color="blue_bg">
	Two questions get you to the right page. Everything after that sets parameters on one
	template, not a different path.
</callout>

<tabs>
	<tab icon="icons/cloud_blue">
		Azure
		**Q. One subscription, or the whole estate including subscriptions created later?**
		*Ask: Azure platform / governance owner — needs rights at the management group, which is
		usually NOT the subscription owner.*

		<details>
			<summary>One subscription — pilot, or a single-subscription estate</summary>
			→ <mention-page url="{{azure.activity-log.subscription}}"/>
			You still need the hub first: <mention-page url="{{azure.event-hub.source}}"/>
		</details>
		<details>
			<summary>Whole estate, current and future subscriptions</summary>
			→ <mention-page url="{{azure.policy.log-streams}}"/>
			<callout icon="⚠️" color="yellow_bg">
				New subscriptions land in the Tenant Root Group by default. A child-MG assignment
				is NOT automatic for future subscriptions unless the customer's vending process
				places them there. Confirm before promising "future subscriptions are automatic".
			</callout>
		</details>
		<details>
			<summary>Entra ID tenant-wide identity logs</summary>
			→ <mention-page url="{{azure.entra.diagnostics}}"/>
			Tenant scope, deployed once. Separate from subscription telemetry.
		</details>
	</tab>
	<tab icon="icons/cloud_green">
		GCP
		<callout icon="✅" color="green_bg">
			**There is no routing question on GCP.** One aggregated sink at organisation scope
			with `--include-children` carries the whole estate, including projects that do not
			exist yet. Scope is a parameter on that one path, not a different path.
		</callout>
		→ <mention-page url="{{gcp.pubsub.audit-logs}}"/>
		Object-storage sources are separate: <mention-page url="{{gcp.gcs.pubsub-notifications}}"/>
	</tab>
</tabs>
```

Depth: **1**. A reader reaches a node page in two clicks from the hub.

### 2.4 Block specification — one decision (node page)

The repeating unit. Generated once per entry in `node.decision[]`, all siblings, in corpus order.

```markdown
### Decisions — answer these before anyone opens a console {toggle="true"}
	<callout icon="🔑" color="pink_bg">
		7 decisions. **This is the part that determines whether onboarding takes 30 minutes or
		three weeks.** Each one names the human who holds the answer — if that person is not
		identified, the decision is not answered, it is deferred.
	</callout>

	<details color="gray_bg">
		<summary>**q-auth** · Will Abstract authenticate with a SAS connection string, or with an Entra service principal? — *Security architect / Entra tenant owner*</summary>
		<callout icon="💡" color="blue_bg">
			**Why it matters.** Decides what the customer hands over and what happens when it
			leaks. A SAS string is a bearer credential with no identity behind it; a service
			principal is revocable, auditable and rotatable centrally. Many regulated customers
			will refuse the SAS path outright.
		</callout>

		<table fit-page-width="true" header-row="true">
			<tr><td>Option</td><td>Sets</td><td>Watch out</td></tr>
			<tr><td>**Service principal (Entra RBAC)** — recommended</td><td>`enableRbac=true`, `principalId=…`</td><td>Supply the **enterprise application object ID**, not the app/client ID. Single most common mistake on this path.</td></tr>
			<tr><td>SAS connection string</td><td>`enableSas=true`</td><td>Creates a least-privilege rule named `abstract-access` rather than handing over `RootManageSharedAccessKey`.</td></tr>
			<tr><td>Both, during a migration</td><td>both flags</td><td>Valid transitional state. **Put the date you turn `enableSas` off in the ticket** — otherwise it never happens.</td></tr>
		</table>

		- [ ] Answered · owner: ______________ · date: __________
	</details>
```

Four things about that unit, each deliberate:

- **The `ask_who` is in the `<summary>`, not the body.** It is visible while collapsed, so
  scanning the collapsed list answers "who do I need on this call?" without expanding anything.
- **`why_it_matters` is a callout, not body text**, because it is the sentence the SE reads
  aloud to justify the question. It needs to be findable at a glance.
- **The options table's second column is the parameter it sets**, which is what turns a decision
  list into a parameter set. The corpus `note` field becomes "Watch out."
- **The to-do line is the state.** Tick it and the page has recorded an answer with no
  automation. In a duplicated worksheet page these become the engagement record.

### 2.5 `stop:` terminals

Rendered differently on purpose — a red callout that visibly ends the branch, no template
offered, no tab group beneath it:

```markdown
<callout icon="🛑" color="red_bg">
	**Stop — this path cannot meet the requirement.**
	Basic tier gives 1-day retention, the `$Default` consumer group only, and no firewall. Lab
	use only. **Go back to `q-tier` and choose Standard.**
</callout>
```

Generator rule: any option whose `leads_to` starts with `stop:` renders as this callout and
**suppresses the artifact tabs for that branch**. A guided experience that hands you a template
after telling you the path is wrong is not guided.

### 2.6 The result screen

Same page, below the decisions — not a separate page, because a reader who has just answered
seven questions should not lose them by navigating.

````markdown
### Your path {toggle="false"}

<columns>
	<column ratio="60">
		**Recommended:** Bicep · `eventhub-source.bicep`
		🟡 `validated` — `az bicep build` passed 2026-08-25 · [evidence ↓](#trust)
		[⚡ Deploy to Azure](https://portal.azure.com/#create/Microsoft.Template/uri/…)
	</column>
	<column ratio="40">
		<callout icon="📐" color="gray_bg">
			**Shape:** AZ-1 · One namespace, one hub per source type
			<mention-page url="{{scenario-row}}"/>
			**Queues/hubs:** one hub per source type
			**Complexity:** Low
		</callout>
	</column>
</columns>

<tabs>
	<tab>Bicep    …artifact + its own trust badge…</tab>
	<tab>ARM JSON …</tab>
	<tab>Portal form (createUiDefinition) …</tab>
	<tab>PowerShell …</tab>
	<tab>Azure CLI …</tab>
	<tab>Terraform …</tab>
</tabs>

**Parameters, from your answers above** — paste into your own pipeline:
```json
{ "capacity": 13, "partitionCount": 32, "enableRbac": true, "createStorageAccount": true,
  "allowedIpRanges": [], "messageRetentionInDays": 7, "location": "westeurope" }
```

<database data-source-url="{{collection://d297b868-c9ae-4bda-82bc-78555f414171}}" inline="true">Other paths on this transport</database>
````

The linked database view is the "menu" the stakeholder is missing — a filtered view of the real
database (`Transport = event-hub`), which stays correct as rows are added because it is a view,
not a list.

### 2.7 The engagement worksheet

The closest thing to a builder that Notion permits without buttons:

1. `gen_notion.py` emits one **worksheet template page** per node — the decisions section only,
   with every to-do unticked and the owner blanks empty.
2. An SE duplicates it per engagement (right-click → Duplicate in the browser; or `notion-duplicate-page`
   agent-side), renames it `<Customer> — Azure Event Hub decisions`, and ticks boxes live on the
   call.
3. The worksheet ends with a copy-paste block for the two unanswered-question emails.

This is the only place a reader **writes**. Everything else is read-only and generated, which
keeps the sync contract intact: worksheets are duplicates, so the next sync does not touch them.

---

## 3. The scoping / sizing calculator

Volume and cost are the recurring blocker, and they are **two different problems** on the two
clouds. One calculator that does both would be wrong on both.

### 3.1 Azure is a capacity solver whose most valuable output is "no"

Three constraints from `azure.event-hub.source`, all in `cost.volume_shape` and the roadmap's
"facts that changed the corpus":

- `TU = max(peak MB/s, peak events/s ÷ 1000, peak egress ÷ 2)`, sized on a **measured peak**.
- **Retention is capped at 84 GB per throughput unit**, not just by days. Retention and TU count
  are coupled; sizing one without the other is wrong.
- **Partition count is immutable on Basic and Standard.** Hard ceiling of 32. Standard's TU
  ceiling is 40.

Model, with a positive control against the corpus's own worked examples:

```text
avg MB/s          = GB_day × 1024 ÷ 86400
TU_throughput     = ceil(avg MB/s × peak_factor)          peak_factor default 3
TU_retention      = ceil(GB_day × buffer_days ÷ 84)
TU_required       = max(TU_throughput, TU_retention)
partition_floor   = TU_throughput                          a partition carries ~1 MB/s
partition_rec     = min(32, next_pow2(2 × TU_throughput))  over-provision: immutable
verdict           = Standard impossible if partition_floor > 32 or TU_required > 40
PU_premium        ≈ ceil(TU_required ÷ 6)                  derived, see caveat
```

**Positive control** — the model reproduces every anchor the corpus published, which is the only
reason it is safe to ship:

| Corpus claim | Model output |
|---|---|
| "100 GB/day lands at ~4 TU with 8 partitions" | 4 TU, 8 partitions ✔ |
| "1 TB/day at a 3× peak needs ~37 TU and ~37 partitions" | 37 TU, floor 37 ✔ |
| "DOES NOT FIT STANDARD AT ALL" at 1 TB/day | partition floor 37 > 32 → impossible ✔ |
| "forcing … ~6 PU of Premium" | 7 PU (÷6 divisor derived from this single anchor) ~✔ |

Note **why** 1 TB/day fails: it is the immutable 32-partition limit, not the 40-TU ceiling
(37 < 40). Getting that reason right is the difference between "buy Premium" and "you could have
avoided this by over-provisioning partitions on day one."

**The ladder — precomputed, read off, no input required.** 3× peak, 1-day consumer-outage buffer:

<table fit-page-width="true" header-row="true">
	<tr><td>GB/day</td><td>avg MB/s</td><td>TU (throughput)</td><td>TU (1-day buffer)</td><td>TU required</td><td>Partitions</td><td>Verdict</td></tr>
	<tr><td>10</td><td>0.12</td><td>1</td><td>1</td><td>**1**</td><td>2</td><td>Standard fits</td></tr>
	<tr><td>50</td><td>0.59</td><td>2</td><td>1</td><td>**2**</td><td>4</td><td>Standard fits</td></tr>
	<tr><td>100</td><td>1.19</td><td>4</td><td>2</td><td>**4**</td><td>8</td><td>Standard fits</td></tr>
	<tr><td>250</td><td>2.96</td><td>9</td><td>3</td><td>**9**</td><td>32</td><td>Standard fits</td></tr>
	<tr><td>500</td><td>5.93</td><td>18</td><td>6</td><td>**18**</td><td>32 *(capped; 2× rec would be 36)*</td><td>Standard fits — at the partition cap</td></tr>
	<tr><td>750</td><td>8.89</td><td>27</td><td>9</td><td>**27**</td><td>32 *(floor 27, no headroom)*</td><td>Standard fits — no room to grow</td></tr>
	<tr color="red_bg"><td>1024 (1 TB)</td><td>12.14</td><td>37</td><td>13</td><td>**37**</td><td>needs 37 — **cap is 32**</td><td>**Standard IMPOSSIBLE** → ~7 PU Premium or split namespaces</td></tr>
	<tr color="red_bg"><td>2048 (2 TB)</td><td>24.27</td><td>73</td><td>25</td><td>**73**</td><td>needs 73</td><td>**Standard IMPOSSIBLE** → ~13 PU or Dedicated</td></tr>
</table>

**The second table nobody asks for, and it is the one that changes the bill** — what buffered
retention costs in TU, at 84 GB per TU:

<table fit-page-width="true" header-row="true">
	<tr><td>GB/day</td><td>1 day</td><td>2 days</td><td>3 days</td><td>7 days</td></tr>
	<tr><td>100</td><td>2 TU</td><td>3 TU</td><td>4 TU</td><td>**9 TU** — more than double the throughput answer</td></tr>
	<tr><td>250</td><td>3 TU</td><td>6 TU</td><td>9 TU</td><td>**21 TU**</td></tr>
	<tr><td>500</td><td>6 TU</td><td>12 TU</td><td>18 TU</td><td>**42 TU** — past the Standard ceiling on retention alone</td></tr>
	<tr><td>1024</td><td>13 TU</td><td>25 TU</td><td>37 TU</td><td>**86 TU**</td></tr>
</table>

<callout icon="⚠️" color="yellow_bg">
	Read the two tables together. At 100 GB/day, throughput says 4 TU and 7-day retention says
	9 TU. Provision 4 and you have **3.4 days** of buffer, not 7 — and the corpus records three
	independent paths to unalarmed data loss that this buffer is the last defence against.
	*Buffer days is an input nobody thinks to ask for, and it is often the binding constraint.*
</callout>

The `cost.surprise_line` renders directly beneath, verbatim from the corpus: **Auto-Inflate
scales TUs up and never scales them back down.** A calculator that sizes correctly and then lets
Auto-Inflate ratchet the bill has solved nothing.

### 3.2 GCP is not a capacity solver — it is a measurement harness

Pub/Sub scales; there is no infeasibility verdict to compute. What can go wrong is the **bill**,
and the corpus is unambiguous about the shape: `DATA_READ` on BigQuery is *"simultaneously the
highest-value security telemetry available and the single biggest cost driver in the whole
engagement, capable of moving volume by one to two orders of magnitude."*

**We do not have per-service multipliers and must not invent them.** One-to-two-orders-of-
magnitude is a two-decade range; a calculator that presents `×34` from that is a fabrication with
a decimal point. So the GCP tool is deliberately not an estimator:

1. **Measure first.** Emit the query that reports current volume per audit stream per service
   *before* anything is enabled. This is the corpus's own recommended answer to `q-filter` —
   *"All four audit streams for a 7-day baseline, then tighten. Converts a cost argument into a
   measurement."* It is also the idea worth copying from Google SecOps' export-filter dry run,
   already logged as competitive gap #5.
2. **Then do arithmetic that is actually defensible.** On a *measured* GB/day, every GCP line in
   `cost.drivers` is linear: Cloud Logging ingestion per GiB, Pub/Sub publish+deliver per GiB,
   egress per GB, unacked-backlog GB-hours, plus Abstract-side retention. Linear × measured is a
   real number. Non-linear × guessed is not.
3. **Output the delta, not the total.** The decision is never "what will this cost" in the
   abstract — it is "what does adding `DATA_READ` on BigQuery cost *relative to* Admin Activity
   only." Two columns, one measured baseline, one measured pilot.

```text
GCP scoping worksheet (all inputs MEASURED, never assumed)

  A. Baseline, already flowing
     Admin Activity + System Event, org-wide         ____ GiB/day   [measured 7 days]
  B. Candidate additions, measured one at a time on ONE project first
     DATA_WRITE, all services                        ____ GiB/day
     ADMIN_READ, all services                        ____ GiB/day
     DATA_READ, BigQuery only                        ____ GiB/day   ← the order-of-magnitude term
     DATA_READ, regulated GCS buckets only           ____ GiB/day
  C. Exclusions that are pure saving
     Exclude from _Default (export-only)             −___ GiB/day   [not retroactive]
     VPC Flow Logs native sampling rate              −___ GiB/day   [sample, do not post-filter]
  D. Cost = (A + B − C) × [Logging $/GiB + PubSub $/GiB + egress $/GB] + Abstract retention

  Feasibility checks that are NOT arithmetic:
    □ Pub/Sub publish quota headroom in the destination project   [unverified — check live]
    □ Abstract-side storage_retention ≥ the replay window promised
```

<callout icon="🛑" color="red_bg">
	**The `stop:` belongs in the calculator too.** `q-filter = Everything` routes GKE container
	stdout/stderr and all Data Access. The corpus's verdict is *"Nobody has budgeted for that."*
	The calculator must refuse to produce a number for that configuration and say why — the same
	way the Azure one refuses Standard at 1 TB/day.
</callout>

### 3.3 What Notion can and cannot do here — plainly

**Can:**

- Render the precomputed ladders as static tables. For an SE on a call, reading a row off a
  ladder is *faster* than typing into a calculator, and it cannot be wrong in a way nobody
  notices.
- Render the corpus's `cost.drivers`, `cost.surprise_line`, `cost.volume_shape` and `savings`
  verbatim as generated content.
- Render the worksheet above as a to-do list the reader ticks and fills in on a duplicated page.

**Cannot, and no amount of formula cleverness changes it:**

- **Notion formulas are per-row properties.** They compute over one row's own values. A reader
  supplying `GB/day` therefore means a reader **creating a row** — which needs edit access on the
  canonical database and pollutes it with scratch rows. That alone disqualifies the
  formula-as-calculator design for a shared knowledge surface.
- **The four existing formula columns are in `notAvailableInQuerySql` and return
  `formulaResult://` over the API.** They resolve in the UI only. So we cannot even read
  computed values back to build a report — which rules out a "calculator database" whose results
  feed anything downstream.
- **No input widget exists without buttons or forms**, and both are browser-only per the
  cross-session contract. There is no MCP-creatable way to give a reader a text box.
- The formula 2.0 traps are already logged: `join(sep,[list])` fails with a bare `Type error`,
  batched `ADD COLUMN`s fail as a group with no indication which one broke. Anything ambitious
  here burns an hour before it burns a design.

**The honest interactive answer: an HTML calculator as an `<embed>`.** The
`notion-create-attachment` → `file-upload://` → `<embed src=…>` path is documented in the
enhanced-markdown spec and renders an HTML attachment inline in a sandboxed iframe. That is
MCP-creatable, needs no buttons, and can carry both solvers plus the infeasibility verdicts. One
self-contained file, generated from the same corpus fields.

<callout icon="🧪" color="orange_bg">
	**Gate before committing to this.** The attachment → `file-upload://` → `<embed>` round trip
	is documented but **unverified in this workspace**. Test it on a scratch page and confirm the
	iframe renders and survives a re-sync *before* the embed becomes the primary calculator. If
	it does not survive, the ladders are the deliverable and the app is the interactive path.
</callout>

**Where the app is the right answer instead.** The Launchpad has **no calculator** — one grep
hit for `sizing` across `launchpad.py` and `static/index.html`, and no volume estimator anywhere.
That is competitive gap #5 in this repo's own roadmap: *"No pre-ingest cost or volume estimation
… nearly empty column across the whole field — a differentiation opportunity as much as a gap."*
A solver that tells a customer **"1 TB/day does not fit Standard, here is why, here is the
Premium number"** before they deploy is a thing no competitor of twelve ships. It belongs in the
app, where it can also feed the parameter set it just computed straight into the generated IaC —
which is the part Notion structurally cannot do.

---

## 4. The validator experience — making "is this trustworthy?" answerable at a glance

### 4.1 There are four kinds of validator, not one ladder

They answer genuinely different questions, and collapsing them loses the useful part:

<table fit-page-width="true" header-row="true">
	<tr><td>Rung</td><td>Validator</td><td>Question it answers</td><td>Maps to tier</td></tr>
	<tr><td>1 · Honesty</td><td>`ci/validate_corpus.py`</td><td>Does the *claim* match the recorded evidence? Fails the build if an artifact claims `validated`+ without a command and its output.</td><td>gates all of them</td></tr>
	<tr><td>2 · Compile</td><td>`az bicep build`, `cfn-lint`, `terraform validate`</td><td>Is it syntactically real against the current provider schema?</td><td>🟡 `validated`</td></tr>
	<tr><td>3 · **Cross-artifact contract**</td><td>`solutions/scripts/validate-templates.py`</td><td>**Do the flavours agree with each other?** Regenerates the ARM from the Bicep and diffs it (catches ARM drift); checks every `createUiDefinition` output maps to a real ARM parameter; checks step/basics references resolve.</td><td>**nothing — see 4.2**</td></tr>
	<tr><td>4 · Live</td><td>`az deployment what-if`, `terraform plan`, real deploy</td><td>Will the cloud actually accept it?</td><td>🔵 `planned` / 🟢 `deployed`</td></tr>
</table>

### 4.2 The gap worth naming: rung 3 has no tier

The provenance ladder runs `cited → schema-reviewed → validated → planned → deployed`. **None of
those represents cross-artifact consistency**, and yet that is the class that produced the most
expensive defects in this repo's own list:

- **Defect 11** — `Deploy-AbstractEventHub.ps1` validated `PartitionCount` to 1024 and
  `RetentionDays` to 90 while the Bicep caps them at 32 and 7. The script accepted the value,
  then ARM rejected the deployment — *"a failure that looks like a platform fault rather than a
  wrapper bug."*
- **Defect 9** — the Sentinel Content Hub wizard collects an API key the template has no
  parameter to receive.

Both artifacts were individually `validated`. Both compiled. The pair was broken. So the design
adds a **second, orthogonal badge** rather than inventing a tier:

```markdown
🟡 validated · `az bicep build` 2026-08-25   ⇄ 🟢 flavours agree · `validate-templates.py` 2026-08-25
```

Generator rule: a node whose artifacts include more than one flavour of the same template
(bicep + arm-json + arm-ui + powershell) and which has **no** cross-artifact validation record
renders `⇄ ⚪ flavour consistency unchecked`. That is the honest label, and it is a visible to-do.

### 4.3 The badge goes per artifact, not per node

The schema says `node.provenance` equals the **recommended** artifact's tier. So a single
node-level badge over-trusts everything sitting next to it. The corpus gate already says this
out loud — run today, 4 of 7 nodes emit:

> `warn : azure.event-hub.source: recommended path is 'validated' but these artifacts are only
> 'schema-reviewed': azure-cli, terraform — each renders its own tier, so this is fine, but
> **confirm the weaker ones are labelled clearly enough for a reader lifting them.**`

That warning *is* the design requirement. A reader who opens the Terraform tab because Terraform
is what their shop uses must not inherit the Bicep's trust. Block spec, per artifact tab:

````markdown
<tabs>
	<tab icon="icons/code_blue">
		Terraform
		<callout icon="🟠" color="orange_bg">
			**`schema-reviewed` — written to the current provider schema, never executed.**
			The recommended path on this node is Bicep (🟡 `validated`). This flavour is provided
			for shops that standardise on Terraform; **you are the first person to run it.**
			To raise the tier: `terraform init && terraform validate` in a scratch workspace,
			then paste the command and its output into the corpus `validation` block.
		</callout>
		```hcl
		…artifact or excerpt…
		```
	</tab>
</tabs>
````

Two rules, both generated:

1. **Every artifact tab opens with its own tier callout**, coloured by tier (🟢 green / 🔵 blue /
   🟡 yellow / 🟠 orange / ⚪ gray). Colour is the glance-level answer.
2. **A tab weaker than the node's recommended tier must say so and name the recommended one.**
   Otherwise the tab is an invitation to lift an unvalidated template while feeling safe.

### 4.4 Evidence is one click away, never on the page

The `validation` block already carries `command`, `result`, `run_on`, `tool_version`. Collapsed
by default, because nobody reads it until they doubt something — and then they need all of it:

```markdown
<details>
	<summary>Evidence — what was actually run</summary>
	<table fit-page-width="true" header-row="true">
		<tr><td>Command</td><td>Result</td><td>Run on</td><td>Tool version</td></tr>
		<tr><td>`az bicep build --file eventhub-source.bicep`</td><td>exit 0, no diagnostics</td><td>2026-08-25</td><td>Bicep CLI 0.3x</td></tr>
	</table>
</details>
```

### 4.5 GCP: design `schema-reviewed` to read as honest, not weak

Every GCP artifact is `schema-reviewed` — there are no GCP credentials on this machine, and the
gate **rejected the node when it claimed `validated`**. That is the system working, and the page
should say so in those words. A tier with a named reason and a stated path to raising it is more
trustworthy than a vague tick:

```markdown
<callout icon="🟠" color="orange_bg">
	**All artifacts on this node are `schema-reviewed`.** Nothing here has been executed,
	planned, or linted against a live GCP project.
	**Why:** no GCP credentials or sandbox project are available to the corpus authors.
	**What would raise it:** `terraform init && terraform validate` → 🟡 `validated`;
	`terraform plan` against a sandbox project → 🔵 `planned`; one real `gcloud logging sinks
	create` → 🟢 `deployed`.
	**What this means for you:** the *decisions*, *prerequisites*, *silent failures* and *cost
	shape* on this page are cited to vendor documentation and are the valuable part. The HCL is
	a starting point, not a tested module.
</callout>
```

That last line matters commercially: the IP is the decision block, and it does not lose value
because the Terraform is untested. Saying so protects the credible parts from the uncertain ones.

### 4.6 The database columns already answer "can I quote this?"

`Trust score`, `Staleness`, `Risk flags` and `Ready to quote` exist as formulas. **Do not
reinvent them — render them, and build views on them.** Three surfaces, all generated:

1. **Hub-level triage view** — the existing `Trust level — read this before quoting`
   (`view://3c8d880f-e2a2-8197-afa8-000c5abfa1eb`) embedded on the hub as a linked database. It
   is the "is this trustworthy?" answer at portfolio level, in one screen.
2. **Node-level breadcrumb** — the four computed values rendered inline at the top of every node
   page as a single row, so a reader gets the verdict before the prose:
   `Trust 4/5 · Staleness fresh (1d) · Risk: 10 silent failures · **Ready to quote: yes**`
   ⚠ *The four formulas' **exact output format is unread** — the `formulaCode://` URLs are in the
   registry but formula results are `notAvailableInQuerySql` and resolve in the UI only. Fetch one
   synced node page and read the resolved values before implementing this row; the strings above
   are illustrative, not the contract.*
3. **A `Not ready to quote` view**, filtered on the same formula, as the authoring backlog. The
   same column that stops an SE over-promising becomes the work queue — no second tracker.

<callout icon="⚠️" color="yellow_bg">
	**Constraint on views, and it is a real one.** Formula columns are `notAvailableInQuerySql`
	and return `formulaResult://` over the API. So a view *filtered on a formula* can be created
	and read by a human in the browser, but its results **cannot be read back programmatically** —
	ruling out any generated report or digest that depends on them. Filter-on-formula views are
	`[BROWSER-ONLY]` and verifiable only by a human looking at them. Plan accordingly: do not
	build a Slack digest on top of `Ready to quote`.
</callout>

### 4.7 What a reader sees, in order

The whole point is that trust is answerable **before** reading:

1. Page cover + title.
2. **One trust row** — the four computed values (§4.6.2).
3. **Silent failures callout** — count and the top three, because ten of fifteen Azure entries
   are `silent: true` and they are the expensive ones.
4. Summary paragraph.
5. Everything else, collapsed (§7).

---

## 5. The scenario library for Azure and GCP

This is the biggest visible gap and it is net-new content. The AWS Scenario Library
(`collection://76e6db8b-3bf8-4483-b0f4-7028f7721d99`) is the model: 15 named shapes, each with a
verdict, a routing mechanism, a queue count, a complexity, and the one condition that selects it.
Its value is that it has **opinions** — `15 · ANTI-PATTERN: mixed formats on one queue` is what
makes the other fourteen credible.

### 5.1 Mechanism first — this extends a surface we do not own

`docs/CROSS-SESSION-CONTRACT.md` is explicit: *"Add a `Cloud` property to the Scenario Library
rather than forking it."* Four consequences, and the first three are coordination points that
need a stated reason before the change lands:

1. **Add a `Cloud` select property** (`AWS` / `Azure` / `GCP` / `OCI`), defaulting existing rows
   to `AWS`. Cheap, additive, no existing view breaks. `[MCP]` via `update-data-source`.
2. **`Routing` needs new options.** Today it is AWS-only: `S3 to SQS direct`, `SNS fan-out`,
   `EventBridge`, `Firehose`, `Non-S3`, `Any`. Azure and GCP need:
   `Diagnostic setting → Event Hub`, `Azure Policy DINE`, `Storage account`, `Graph API pull`,
   `Log Router sink → Pub/Sub`, `GCS notification → Pub/Sub`, `Direct API`. Adding select
   options to a pre-existing database is a schema change on someone else's surface — **flag it,
   state the reason, do not just do it.**
3. **`Covers` needs new options** — `Activity Log`, `Entra ID`, `Defender XDR`, `Azure resource
   logs`, `NSG flow`, `Cloud Audit`, `Data Access`, `GKE`, `VPC Flow (GCP)`, `SCC`,
   `Workspace` — plus the existing cloud-neutral ones (`Multi-account`, `Multi-region`,
   `Cross-account`, `KMS`, `Backfill`) which carry over unchanged.
4. **`Queues` is a text field, so per-cloud semantics work — but say so or the column becomes
   meaningless.** Azure: *hubs / consumer groups*. GCP: *topics / subscriptions / sinks*. Rename
   the column description to "Pipes this shape implies (queues / hubs / subscriptions)"; do not
   rename the column itself, which would break existing views.

**Title prefixes are mandatory.** Existing rows are numbered `1 ·` … `15 ·`. New rows must be
`AZ-1 ·` … and `GCP-1 ·` … or the two clouds collide the moment both land.

Verdict vocabulary stays **exactly** as-is — `Recommended` / `Supported` / `Situational` /
`Anti-pattern`. Every cloud gets at least one `Anti-pattern` row, for the reason in §0.2.

### 5.2 Azure — 15 shapes

<table fit-page-width="true" header-row="true">
	<tr><td>Shape</td><td>Verdict</td><td>Routing</td><td>Hubs / consumer groups</td><td>Cx</td><td>Use when</td></tr>
	<tr><td>**AZ-1 · One namespace, one hub per source type**</td><td>Recommended</td><td>Diagnostic setting → Event Hub</td><td>One namespace; one hub per source type; one consumer group each</td><td>Low</td><td>The default starting shape for every Azure estate. `One Event Hub for everything` is an explicitly rejected alternative — mixing Activity Log, Entra sign-ins and Defender XDR means one noisy source's retention pressure evicts another's data.</td></tr>
	<tr><td>**AZ-2 · Single-subscription diagnostic setting**</td><td>Supported</td><td>Diagnostic setting → Event Hub</td><td>One hub</td><td>Low</td><td>A genuine single-subscription estate, or a pilot before committing to estate-wide governance. Also when the customer will not grant management-group rights yet. **Covers future subscriptions: No, forever.**</td></tr>
	<tr><td>**AZ-3 · Management-group Azure Policy (DeployIfNotExists)**</td><td>Recommended</td><td>Azure Policy DINE</td><td>One namespace; hub per source type</td><td>High</td><td>More than about three subscriptions, or an estate that will grow. Uses Microsoft's 140 built-in `DS_EH_*` policies + 2 initiatives — **do not fork ALZ's 55, they are Log-Analytics-only and deprecated.** Caveats: new subscriptions land in the Tenant Root Group by default, so a child-MG assignment is not automatic; remediation is **per member policy** (140 tasks for the allLogs initiative); policy identity roles are auto-granted only via the portal, so every IaC path must hand-grant on the out-of-scope namespace.</td></tr>
	<tr><td>**AZ-4 · Entra tenant diagnostic setting**</td><td>Recommended</td><td>Diagnostic setting → Event Hub</td><td>One dedicated hub</td><td>Low</td><td>Always, and early — sign-in and audit logs carry the detections customers actually care about. Tenant scope, deployed once, independent of subscription count. **No portal path exists:** `createUiDefinition` cannot bind a deployment above a resource group, so this is CLI/PowerShell only. First data takes **24 hours to 3 days** — do not declare it broken on day one.</td></tr>
	<tr><td>**AZ-5 · Entra depth via Microsoft Graph API poll, alongside the hub**</td><td>Recommended</td><td>Graph API pull</td><td>None — no hub involved</td><td>Medium</td><td>Whenever the detection set needs the fields the Event Hub stream does not carry. The deepest Entra parsing is on the `microsoft_graph_api` poll, not Event Hub, and needs **Entra P1**. Roughly half a serious Entra detection set is unreachable through AZ-4 alone. Not either/or — you likely need both.</td></tr>
	<tr><td>**AZ-6 · Region-pinned namespaces (one per region with monitored resources)**</td><td>Recommended</td><td>Diagnostic setting → Event Hub</td><td>One namespace per region</td><td>Medium</td><td>Any estate spanning regions. **`azure.policy.log-streams` records this as a hard platform constraint: Azure Monitor rejects a diagnostic setting whose Event Hub is in a different region from the monitored resource.** ⚠ *This contradicts `azure.event-hub.source / q-region`, which offers "a central platform region, accepting cross-region charges" as defensible. **Resolve before either page is quoted from** — one of the two is wrong.*</td></tr>
	<tr><td>**AZ-7 · AMQP ingestion with a checkpoint storage account**</td><td>Supported</td><td>Diagnostic setting → Event Hub</td><td>Any tier; + one storage account and a private blob container</td><td>Low</td><td>The default, and the only option below Standard-with-Kafka. The container is **mandatory** — the consumer cannot checkpoint without it. Two silent failures live here: a lost checkpoint container resumes from the default position (if that is "latest", buffered data is skipped with no error), and the shipped `Standard_LRS` checkpoint account is the real availability gap in this design.</td></tr>
	<tr><td>**AZ-8 · Kafka ingestion mode (no checkpoint account at all)**</td><td>Supported</td><td>Diagnostic setting → Event Hub</td><td>Standard+; no storage account</td><td>Low</td><td>Standard tier or above, higher throughput wanted, and you would rather delete a component than operate it. Kafka commits offsets to Event Hubs, which **removes the third path to unalarmed data loss entirely.** Scale with `num_consumers`, capped at the partition count. Decide this *before* the Bicep runs — deploying the wrong one means a storage account you do not need or a missing one you do.</td></tr>
	<tr><td>**AZ-9 · Entra service-principal auth (RBAC)**</td><td>Recommended</td><td>Any Azure</td><td>n/a</td><td>Low</td><td>Default, and mandatory for most regulated customers. Revocable, auditable, rotatable centrally. **Supply the enterprise application object ID, not the app/client ID** — the single most common mistake on this path. Measured against twelve competitors this is ahead of the field; only Cribl matches it, with certificate auth as the one increment worth taking.</td></tr>
	<tr><td>**AZ-10 · SAS with a purpose-made least-privilege rule**</td><td>Situational</td><td>Any Azure</td><td>n/a</td><td>Low</td><td>Only where Entra RBAC is genuinely unavailable, or as a dated transitional state during migration. Creates `abstract-access` rather than handing over `RootManageSharedAccessKey`. A SAS string is a bearer credential with no identity behind it. **If you choose "both", put the `enableSas=false` date in the ticket — otherwise it never happens.**</td></tr>
	<tr><td>**AZ-11 · Premium namespace — read attribution and/or volume above the Standard cap**</td><td>Situational</td><td>Diagnostic setting → Event Hub</td><td>One namespace, Processing Units not TUs</td><td>High</td><td>Two independent triggers. (a) **Compliance needs to prove what Abstract read** — Event Hubs runtime audit logs exist on Premium and Dedicated only, and are N/A on Standard. Price it in early; it is not a switch you flip later. (b) **Volume exceeds Standard** — at ~1 TB/day you need ~37 partitions against a hard, immutable 32 cap (§3.1). Premium PUs are 1/2/4/6/8/10/12/16 and Auto-Inflate does not apply.</td></tr>
	<tr><td>**AZ-12 · Coexistence — Abstract alongside Sentinel or an existing consumer**</td><td>Supported</td><td>Diagnostic setting → Event Hub</td><td>One hub, one consumer group per consumer</td><td>Low</td><td>The customer already streams to Sentinel or their own consumer and is not giving it up. **Event Hubs does not delete on read**, so independent consumers coexist cleanly — this is a genuine advantage over the AWS competing-consumer problem (AWS shape `15 · ANTI-PATTERN`). Custom consumer groups need Standard or above; Basic has `$Default` only. ⚠ *`unverified:` confirm the Abstract `azure_eventhub` integration exposes a settable consumer group — it is not among the four config fields recorded on the node (`ingestion_mode`, `num_consumers`, `backfill_hours`, `max_batch_size`).*</td></tr>
	<tr><td>**AZ-13 · NSG / VNet flow logs via a storage account**</td><td>Situational</td><td>Storage account</td><td>No hub — blobs</td><td>Medium</td><td>The only option, because **NSG and VNet flow logs cannot reach an Event Hub at all** — the `flowLogs` resource has a required `storageId` and no Event Hub property. Azure's biggest-volume source is simply not on the streaming path: **do not size the hub for it.** Batches rather than streams, so detection latency becomes minutes to hours. Also note NSG flow logs **retire 2027-09-30**.</td></tr>
	<tr><td>**AZ-14 · ANTI-PATTERN: Basic tier namespace**</td><td>Anti-pattern</td><td>Diagnostic setting → Event Hub</td><td>One hub, `$Default` only</td><td>Low</td><td>**Never, outside a lab.** 1-day retention, `$Default` consumer group only, no IP firewall, no Auto-Inflate, no Kafka mode, and immutable partition count. A single day of retention does not survive a weekend incident. Documented so it is recognised and argued against — this is one of the corpus's two `stop:` terminals.</td></tr>
	<tr><td>**AZ-15 · ANTI-PATTERN: a namespace per subscription, exporting `allLogs`**</td><td>Anti-pattern</td><td>Azure Policy DINE</td><td>N namespaces, N × TU floor</td><td>Low</td><td>The two compounding cost mistakes, usually made together. **Per-subscription namespaces**: TUs are a step function billed on provisioned capacity, so N namespaces means N minimum bills — one namespace serving the estate is the corpus's first listed saving. **`allLogs`**: four of the eight Activity Log categories (`Alert`, `Autoscale`, `Recommendation`, `ResourceHealth`) carry effectively no detection signal at real volume; they were removed from the deploy script's defaults for exactly this reason (defect 12). Compounding both: `MicrosoftServicePrincipalSignInLogs` is preview, 5–10× the volume of interactive sign-ins, and **Microsoft advises against acting on it.**</td></tr>
</table>

### 5.3 GCP — 15 shapes

<table fit-page-width="true" header-row="true">
	<tr><td>Shape</td><td>Verdict</td><td>Routing</td><td>Sinks / topics / subscriptions</td><td>Cx</td><td>Use when</td></tr>
	<tr><td>**GCP-1 · Organisation aggregated sink, `--include-children`, dedicated logging project**</td><td>Recommended</td><td>Log Router sink → Pub/Sub</td><td>1 sink, 1 topic, 1 subscription</td><td>Low</td><td>Almost everyone, from a single project up to a multi-folder organisation. **The whole of GCP through one pipe**, and the only GCP shape that covers projects created later. Deploys nothing into any project. The blocker is never technical: it is **who holds `roles/logging.configWriter` at org scope** — identify that human before the call.</td></tr>
	<tr><td>**GCP-2 · Folder aggregated sink, `--include-children`**</td><td>Supported</td><td>Log Router sink → Pub/Sub</td><td>1 sink per folder, 1 topic</td><td>Low</td><td>The customer will not grant org scope yet, or only one division is in scope. Identical mechanics, narrower containment. Still covers future projects **within that folder**.</td></tr>
	<tr><td>**GCP-3 · Single-project sink**</td><td>Situational</td><td>Log Router sink → Pub/Sub</td><td>1 sink, 1 topic per project</td><td>Low</td><td>Pilot only — say so explicitly and schedule the org conversation. Covers exactly that project forever. **Do not deploy it N times as a substitute for GCP-1**: that is linear toil that silently decays and needs an identity and a grant in every project.</td></tr>
	<tr><td>**GCP-4 · Broad 7-day baseline filter, then tighten**</td><td>Recommended</td><td>Log Router sink → Pub/Sub</td><td>Same as GCP-1</td><td>Low</td><td>Day one of every engagement. **Routing is evaluated at write time and there is no backfill** — a filter that was too narrow leaves a permanent hole, while one that was too wide costs money you can stop spending. The asymmetry says start broad and measure. Converts a cost argument into a measurement, which is exactly the move competitors do not make (roadmap gap #5).</td></tr>
	<tr><td>**GCP-5 · Targeted Data Access — `ADMIN_READ` + `DATA_WRITE` everywhere, `DATA_READ` on BigQuery and regulated buckets only**</td><td>Recommended</td><td>Log Router sink → Pub/Sub</td><td>Same as GCP-1 + per-service IAM audit config</td><td>Medium</td><td>The default recommendation once a baseline exists. Captures the exfiltration-shaped signal without ingesting every routine read. Decided **jointly by the data owner and whoever owns the cloud bill** — not the cloud engineer alone. ⚠ *`unverified:` BigQuery `INFORMATION_SCHEMA` as a cheaper substitute for `DATA_READ` — worth grounding before it is offered.*</td></tr>
	<tr><td>**GCP-6 · Admin Activity + System Event only**</td><td>Supported</td><td>Log Router sink → Pub/Sub</td><td>Same as GCP-1</td><td>Low</td><td>A defensible starting point when the budget conversation has not happened. Always on and free to generate; still delivers most control-plane detections — IAM, GKE-admin, configuration change. Small and predictable. Name what is missing (data-plane exfiltration signal) so nobody believes coverage is complete.</td></tr>
	<tr><td>**GCP-7 · Exclude the exported logs from the `_Default` bucket**</td><td>Supported</td><td>Log Router sink → Pub/Sub</td><td>Same, plus an exclusion filter</td><td>Medium</td><td>Logs are only being exported and nobody uses Logs Explorer for them. Routing to Pub/Sub does not itself require bucket storage, so paying Cloud Logging ingestion into `_Default` as well is avoidable spend. **Confirm nobody depends on in-console search first — it is not reversible for past data.**</td></tr>
	<tr><td>**GCP-8 · GCS bucket notifications for logs that are objects, not entries**</td><td>Supported</td><td>GCS notification → Pub/Sub</td><td>1 notification config per bucket, 1 topic, 1 subscription</td><td>Medium</td><td>A vendor or internal system writes files to a bucket and cannot stream. Also the right path for backfilling an archive and for CSV that never existed as a Cloud Logging entry. **Not** for anything already in Cloud Logging. Use `gcp_cloud_storage_pubsub_notifications` — the older *Google Cloud Storage Source* integration is deprecated in its own description. ⚠ *`unverified:` the per-bucket notification-config limit.*</td></tr>
	<tr><td>**GCP-9 · A second subscription for a co-existing consumer**</td><td>Recommended</td><td>Log Router sink → Pub/Sub</td><td>1 topic, N subscriptions</td><td>Low</td><td>The customer already consumes these logs (SecOps, a data lake, their own tooling) and is not giving it up. Pub/Sub is genuine pub/sub: **each subscription receives a full copy**, so Abstract and the incumbent do not compete. This is structurally better than the AWS equivalent, where a shared SQS queue splits messages randomly forever — worth saying on the call.</td></tr>
	<tr><td>**GCP-10 · Multiple GCP organisations — one sink per org**</td><td>Supported</td><td>Log Router sink → Pub/Sub</td><td>1 sink + 1 topic per org; subscriptions may converge</td><td>Medium</td><td>Acquisitions, or a customer with genuinely separate orgs. There is **no cross-organisation aggregated sink** — the org is the ceiling. Run GCP-1 per org; decide whether the topics converge into one project (fewer Abstract configs, shared blast radius) or stay separate (attributable, more configs).</td></tr>
	<tr><td>**GCP-11 · VPC Flow Logs at a native sampling rate**</td><td>Supported</td><td>Log Router sink → Pub/Sub</td><td>Same as GCP-1</td><td>Low</td><td>Network telemetry is wanted and full-fidelity flow logs are unaffordable. **Use the native sampling rate rather than filtering after the fact** — sampling reduces what is generated, a filter only reduces what is routed, and you pay generation either way. This is the one GCP source with a first-class volume dial.</td></tr>
	<tr><td>**GCP-12 · Security Command Center findings via `NotificationConfig`**</td><td>Situational</td><td>Direct API → Pub/Sub</td><td>1 NotificationConfig, 1 topic, 1 subscription</td><td>Medium</td><td>SCC Premium/Enterprise is in use and its findings should reach Abstract. Bypasses the Log Router entirely — a separate mechanism with its own IAM. ⚠ *`unverified:` whether the SCC finding shape has parser support. Do not quote this until it is grounded; the corpus flags it as an open item.*</td></tr>
	<tr><td>**GCP-13 · Google Workspace / Cloud Identity audit**</td><td>Situational</td><td>Direct API</td><td>None — no sink, no topic</td><td>Medium</td><td>User sign-ins and Workspace admin activity are in scope. **These do not flow through the Log Router at all**, so GCP-1 does not cover them regardless of scope — a coverage gap customers assume away. ⚠ *`unverified:` whether Workspace audit sharing into Cloud Logging covers the needed categories. Until grounded, treat this as the separate GWS OAuth/Reports-API path.*</td></tr>
	<tr><td>**GCP-14 · ANTI-PATTERN: one sink with an "everything" filter**</td><td>Anti-pattern</td><td>Log Router sink → Pub/Sub</td><td>1 sink — the problem is what is in it</td><td>Low</td><td>**Never.** Routes GKE container `stdout`/`stderr` and all Data Access. On a real estate that is enormous and almost entirely not security signal, and **nobody has budgeted for it.** This is the corpus's second `stop:` terminal — the flow refuses to produce a number for this configuration. Narrow the filter or agree the number in writing first.</td></tr>
	<tr><td>**GCP-15 · ANTI-PATTERN: per-project sinks estate-wide, with `pubsub.publisher` granted to Abstract**</td><td>Anti-pattern</td><td>Log Router sink → Pub/Sub</td><td>N sinks, N topics, N grants</td><td>Low</td><td>Two mistakes that travel together. **Per-project sinks**: linear toil, an identity and a grant in every project, silent decay, and no coverage of future projects. **The permission error**: the customer-facing page instructs granting **Publisher** — Abstract *pulls* and needs **Subscriber**, so this produces a guaranteed `PERMISSION_DENIED` (open defect #2, harming customers today). Fix the page before citing it. Related silent failure worth listing beside it: **a Pub/Sub subscription is deleted after 31 days idle.**</td></tr>
</table>

### 5.4 What the scenario library is for, stated so it does not drift

A scenario is **not** a node. A node is *how to deploy one path*; a scenario is *which shape this
customer's estate is*. The SE picks the shape on the call, in one row, and the shape points at
the nodes. Three uses, all served by views on one database:

- **`Verdict = Anti-pattern`** filtered view — the "arguments you will need" list. Read before a
  design review, not during.
- **`Cloud = Azure AND Complexity = Low`** — the pilot menu.
- **`Covers contains Multi-account`** — the estate-scale conversation, across all three clouds at
  once, which is only possible because the library was extended rather than forked.

<callout icon="🟠" color="orange_bg">
	**Provenance of this section.** These 30 shapes are synthesised from the corpus's
	`when_to_use` / `when_not_to_use` / `alternatives_rejected` / `troubleshooting` / `cost`
	blocks and from `docs/ROADMAP.md`'s recorded findings — i.e. from material that is already
	cited. They are **`schema-reviewed` as a set**: no shape here has been walked end-to-end on a
	live engagement. Three carry explicit `unverified:` markers (AZ-12 consumer group, GCP-12 SCC
	parser support, GCP-13 Workspace coverage) and one carries an unresolved **contradiction**
	(AZ-6 vs `q-region`). Land them with those flags visible, not stripped.
</callout>

---

## 6. Template delivery — how a person actually gets the template

### 6.1 The blocking question, resolved

The recommendation depends entirely on whether the artifacts sit at a publicly reachable URL.
**Checked, not assumed:**

<table fit-page-width="true" header-row="true">
	<tr><td>Repo</td><td>Visibility</td><td>Raw URL reachable</td></tr>
	<tr><td>`IamABS3C/Abstract-MS-Azure-`</td><td>**PUBLIC** (`gh repo view`)</td><td>`eventhub-source.azuredeploy.json` **200** · `.createUiDefinition.json` **200** · `.bicep` **200**</td></tr>
	<tr><td>`abstract-cloud-onboarding` (this repo)</td><td>**no git remote at all**</td><td>nothing — not published</td></tr>
</table>

So **Deploy-to-Azure is shippable today** and **GCP has no equivalent, because there is nowhere
public to point at.** That asymmetry drives the whole section. (Note the local directory name
carries a trailing space and the repo name a trailing hyphen — `Abstract-MS-Azure ` vs
`Abstract-MS-Azure-`. Generate these URLs from the remote, never by hand.)

### 6.2 Azure already has a native guided experience, and we are not using it

`eventhub-source.createUiDefinition.json` is a **portal form** — validated, and gated by
`validate-templates.py`, which checks that every UI output maps to a real ARM parameter. Combined
with the ARM JSON it produces a real wizard: typed fields, dropdowns, validation, resource
pickers, in Microsoft's own UI.

That is a better guided experience than anything Notion can render, and it exists, and it is
public, and nothing links to it. Working URLs, generated from the remote:

```text
Deploy to Azure — plain template, portal's generic parameter form
https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fsource%2Feventhub-source.azuredeploy.json

Deploy to Azure — WITH the createUiDefinition form (the real wizard)
https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fsource%2Feventhub-source.azuredeploy.json/createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fsource%2Feventhub-source.createUiDefinition.json
```

**Where it works and where it does not — this is the constraint that matters:**

<table fit-page-width="true" header-row="true">
	<tr><td>Node</td><td>Scope</td><td>One-click?</td></tr>
	<tr><td>`azure.event-hub.source`</td><td>resource-group</td><td>✅ **Yes** — form UI and all</td></tr>
	<tr><td>`azure.activity-log.subscription`</td><td>subscription</td><td>⚠️ Plain-URI only. *`unverified:` whether a subscription-scoped template deploys through `#create/Microsoft.Template/uri` without a UI definition — test before publishing the button.*</td></tr>
	<tr><td>`azure.policy.log-streams`</td><td>management-group</td><td>❌ No</td></tr>
	<tr><td>`azure.entra.diagnostics`</td><td>tenant</td><td>❌ No — the corpus states plainly that `createUiDefinition` cannot bind a portal deployment above a resource group, and the Form-view model tops out below tenant scope for this provider</td></tr>
</table>

So the button is **the hub node's delivery mechanism, not the corpus's.** Offering it on a
management-group page would be a broken promise, and a broken one-click button costs more trust
than no button.

### 6.3 Pin the URL to a tag, not to `main`

A raw link to `main` changes under the reader. Today's HEAD is `2d9f22e`, and the repo carries an
open branch (`fix/review-findings-2026-08-25`) whose merge will silently change what every
published button deploys. A customer who deploys on Tuesday and again on Thursday must get the
same resources.

**Rule: every published Deploy-to-Azure URL and every raw link pins a tag or a commit SHA**, and
the node page states which. `gen_notion.py` emits the ref from the corpus, so bumping it is a
corpus change with a diff and a review — not a silent one.

### 6.4 The recommendation

**Primary: GitHub raw link at a pinned ref, with the Deploy-to-Azure button layered on top
wherever scope permits.** One source, one copy, versioned, diffable, reviewable, and reachable
anonymously by a customer's cloud engineer who has no Notion account and never will.

Ranked, with the reason each lost:

<table fit-page-width="true" header-row="true">
	<tr><td>Mechanism</td><td>Verdict</td><td>Why</td></tr>
	<tr><td>**GitHub raw at a pinned ref**</td><td>**Primary**</td><td>Single copy. Versioned and diffable. Anonymous HTTPS. Feeds the button, the CLI (`curl … | az deployment group create`), and CI. Already gated by `cfn-lint`/`az bicep build`/`validate-templates.py` — and the ARM-freshness check means the JSON cannot silently drift from the Bicep.</td></tr>
	<tr><td>**Deploy-to-Azure button (+ createUiDefinition)**</td><td>**Primary where scope permits**</td><td>The strongest guided experience available to us, and it costs one generated URL. Resource-group-scoped nodes only (§6.2). Also the honest answer to "we do not have a builder": Microsoft built one.</td></tr>
	<tr><td>**Copy-paste code block**</td><td>**Always present, as the fallback**</td><td>Works with no network egress from a locked-down browser, no GitHub access, and inside a screenshot in a compliance ticket. The corpus's `inline` field exists for this. Non-negotiable for the CLI artifacts, which *are* copy-paste by nature — GCP's recommended artifact is `gcloud-cli`, so on GCP this is the primary path today.</td></tr>
	<tr><td>**Open in Cloud Shell (GCP)**</td><td>Blocked</td><td>Needs a public git repo. `abstract-cloud-onboarding` has **no remote**, and `templates/gcp/` is empty. Unblocking it is a publish decision, not a design one — and it is the single change that would give GCP parity.</td></tr>
	<tr><td>**Notion file attachment**</td><td>**Reject**</td><td>An attached template is **copy #4**, and it goes stale silently. This repo exists because three byte-identical copies of the same CloudFormation templates were found in three places, and because the older Event Hub Bicep is missing a resource that makes it quietly broken. A Notion attachment has no diff, no linter, no provenance, no way to tell which version a customer holds — and re-uploading it on every sync is exactly the duplication the cross-session contract forbids. **The one legitimate use of `create-attachment` is the HTML calculator (§3.3), which is generated, not a template.**</td></tr>
	<tr><td>**Terraform Registry module**</td><td>Deferred, correctly</td><td>Already deferred in the roadmap as *"a distribution problem, not a knowledge problem."* Agreed — but note it is the mechanism that would let a customer's own pipeline pin a version without touching our repo, which is what a mature shop will ask for next.</td></tr>
</table>

### 6.5 Block spec for the delivery row

```markdown
<callout icon="⚡" color="pink_bg">
	**Deploy to Azure** — resource-group scope, opens Microsoft's own parameter form
	[⚡ Deploy to Azure](https://portal.azure.com/#create/Microsoft.Template/uri/…/createUIDefinitionUri/…)
	Pinned to `v1.4.0` (`2d9f22e`) · 🟡 `validated` `az bicep build` + `validate-templates.py`
	[Raw ARM JSON](https://raw.githubusercontent.com/…/v1.4.0/…azuredeploy.json) ·
	[Raw Bicep](https://raw.githubusercontent.com/…/v1.4.0/…bicep) ·
	[Repo](https://github.com/IamABS3C/Abstract-MS-Azure-)
</callout>
```

On a node where scope forbids the button, the generator emits the **reason** rather than omitting
the row silently — an absent button reads as an oversight, a stated constraint reads as expertise:

```markdown
<callout icon="🚫" color="gray_bg">
	**No one-click deploy for this path.** `createUiDefinition` cannot bind a portal deployment
	above a resource group, so management-group and tenant scopes are CLI or PowerShell only.
	This is an Azure platform limit, not a gap in our tooling.
</callout>
```

---

## 7. Progressive disclosure

### 7.1 The problem, measured

`gen_notion.py --plan` rendered today:

<table fit-page-width="true" header-row="true">
	<tr><td>Node</td><td>Chars</td><td>Words</td></tr>
	<tr><td>`azure.event-hub.source`</td><td>**58,902**</td><td>**7,852**</td></tr>
	<tr><td>`azure.policy.log-streams`</td><td>42,424</td><td>5,433</td></tr>
	<tr><td>`gcp.pubsub.audit-logs`</td><td>41,839</td><td>5,559</td></tr>
	<tr><td>`azure.entra.diagnostics`</td><td>35,245</td><td>4,695</td></tr>
	<tr><td>`azure.activity-log.subscription`</td><td>29,959</td><td>3,807</td></tr>
	<tr><td>`gcp.gcs.pubsub-notifications`</td><td>29,316</td><td>3,823</td></tr>
	<tr><td>`azure.event-hub.health-alerts`</td><td>24,738</td><td>3,347</td></tr>
</table>

7,852 words is a **30-minute read**. Nobody on a call reads it, so they skim, miss the silent
failures, and deploy anyway. The content is not the problem — the *ordering* is.

Where the weight sits in the largest node:

| Block | Share |
|---|---|
| `troubleshooting` (15 entries, 10 silent) | 15.5% |
| **`reviews` (the five lenses)** | **14.6%** |
| `artifacts` (6 flavours) | 14.4% |
| `decision` (7 questions) | 13.5% |
| `prereqs` | 12.4% |
| everything else | 29.6% |

`reviews` is the standout: **14.6% of the page is internal reviewer rationale.** It is genuinely
valuable and it is not what a customer's cloud engineer opened the page for.

### 7.2 Three tiers, and a generator rule for each

**Tier A — SEEN (zero clicks).** Hard budget: **≤ 350 words.** Everything else collapses.

1. Cover + title + `<table_of_contents/>`
2. **Trust row** — `Trust score · Staleness · Risk flags · Ready to quote` (§4.6)
3. **Silent-failure callout** — the count and the top three, *always expanded, never collapsed.*
   Ten of fifteen on the Azure hub node produce no error at all. This is the one thing on the
   page that must be impossible to skim past.
4. `summary` (485 chars) + `when_to_use` / `when_not_to_use` (549 chars) as a two-column row
5. **The delivery row** — Deploy-to-Azure / raw link / scope constraint (§6.5)
6. **`Covers future accounts`** as a single coloured chip, because it is the most-asked customer
   question and answering it costs one line

**Tier B — OPEN (one click, same page).** Toggle headings, collapsed by default, in this order:

| Order | Block | Collapsed summary carries |
|---|---|---|
| 1 | **Decisions** | `7 decisions · 2 owners not yet identified` |
| 2 | Prerequisites | `4 identity grants · scope: management-group` — the scope mismatch is the #1 blocker across all clouds, so it belongs in the summary line |
| 3 | Your path / artifacts (`<tabs>`) | recommended flavour + its tier badge |
| 4 | Verification ladder | `5 checks · cloud-side first` |
| 5 | Troubleshooting | `15 entries · **10 silent**` |
| 6 | Console walkthrough | `8 steps` — stays one click, not a subpage: the GUI is how most customers do it the first time |
| 7 | Cost & sizing | the `surprise_line`, verbatim, in the summary |
| 8 | Detections unlocked | `3 detections · MITRE` |
| 9 | FAQ | `5 questions` |

**Tier C — SUBPAGE (a child page).** Only three things, and each earns it:

- **`reviews` → `<page>` "Design review — five lenses"**. 14.6% of the weight, near-zero
  first-read value, high value to the engineer deciding whether to trust the design. Moving it
  off the page recovers roughly a seventh of the length for free.
- **Full artifact bodies over 4 KB**. The generator already excerpts these (the first render was
  162 KB) — extend that policy rather than inventing a parallel one: excerpt on the page, full
  body on the subpage, raw link to GitHub as the canonical copy.
- **`references` → "Sources"**. A reader who wants the citation wants all of them, sorted by
  tier, and never mid-paragraph.

> **🚨 Tier C requires a registry change, and shipping it without one is a duplication bug.**

Three subpages × 7 nodes is up to **21 new Notion pages**, and `generators/notion-registry.json`
has no slot for them — `nodes` maps a node id to a single `page_id`/`hash`/`synced`. Untracked
pages are exactly what the cross-session contract warns about: *"a surface not in the registry
will be duplicated by the next session, and that is on the creator."* So Tier C ships **with**
the schema extension, in the same change:

```json
"nodes": { "<node-id>": { "page_id": "...", "hash": "...", "synced": "...",
  "subpages": { "reviews":          {"page_id": "...", "hash": "..."},
                "sources":          {"page_id": "...", "hash": "..."},
                "artifact:<kind>":  {"page_id": "...", "hash": "..."} } } }
```

`gen_notion.py --plan` diffs subpage hashes independently, and `--record` writes them back.
Without this, the second sync creates 21 duplicates with no way to untangle them.

### 7.3 First-time reader vs expert — the same page, different depth

The two readers are not served by two pages; they are served by **where they stop.**

<columns>
	<column ratio="50">
		**First-timer stops at Tier A + Decisions.**
		They need: is this the right path, who do I need in the room, and what is the one-click
		deploy. 350 words and one toggle. If they open nothing else, they should still not be
		able to deploy blind into a silent failure — which is why the silent-failure callout is
		Tier A and not Tier B.
	</column>
	<column ratio="50">
		**Expert opens Tier B directly and skips the summary.**
		They need: the exact parameter, the evidence behind the tier, the failure they are
		looking at right now. So every Tier-B summary line **carries a number** (`10 silent`,
		`4 identity grants`, `scope: management-group`) — an expert navigates by counts and
		scopes, not by prose. That single rule does more for expert speed than any layout.
	</column>
</columns>

### 7.4 Rules that keep it honest

- **A collapsed toggle must summarise, never tease.** `Troubleshooting (15 entries, 10 silent)`
  is a summary. `Troubleshooting` alone is a tease, and a reader in a hurry skips it.
- **Nothing that can cause silent data loss may start collapsed.** Three such paths exist on the
  Azure hub node (lost checkpoint container, stopped consumer with no lag metric, Auto-Inflate
  ratchet). All three are Tier A.
- **No nesting past depth 2.** A toggle inside a toggle inside a tab is where content goes to
  die.
- **The budget is a build gate, not a guideline.** `gen_notion.py` should fail — or at minimum
  warn — when Tier A exceeds 350 words, the same way `ci/validate_corpus.py` already fails an
  over-claimed provenance tier. A budget nobody enforces is a preference.

---

## 8. Where this lives: Notion, the Launchpad, or split

**Split — and the seam is one question: does this need arithmetic, execution, or a credential?**

<table fit-page-width="true" header-row="true">
	<tr><td>Surface</td><td>Owns</td><td>Because</td></tr>
	<tr><td>**Notion**</td><td>Browse · decide · trust-check · scenario selection · the decision worksheet · precomputed ladders</td><td>It is where the SE, the CSA and the customer already read, it needs no install, and the corpus generates it. Its ceiling is that it cannot compute, cannot take input, cannot execute, and cannot hold a credential.</td></tr>
	<tr><td>**The Launchpad app**</td><td>The sizing solver · the validator ladder · parameter emission · the versioned two-team handoff · anything touching an API key</td><td>It already does exactly this for AWS: phases, a two-lane split, a versioned JSON contract, an architecture advisor with a decision tree, runbooks, and a validator ladder that skips missing tools rather than failing. Zero-dependency stdlib Python a customer can run without batting an eye.</td></tr>
	<tr><td>**Azure Portal / gcloud**</td><td>The actual deploy</td><td>`createUiDefinition` is a better form than anything we would build (§6.2). Use the vendor's wizard; do not clone it.</td></tr>
</table>

### 8.1 The thing that must not happen

The Launchpad's knowledge lives in `data/*.json` **in a different repo**. Extending it to
Azure/GCP by hand-authoring new JSON there recreates precisely the failure this repo exists to
fix — three copies of the same CloudFormation templates, two Model Forge pages, an older Event
Hub Bicep that is silently broken.

The structures are already isomorphic, which is the strongest available argument that one
generator can feed both:

```text
corpus decision[]                     data/architecture-advisor.json decisionTree[]
  id                        ↔           id
  question                  ↔           question
  options[].value           ↔           options[].label
  options[].leads_to        ↔           options[].next
  "stop:<reason>"           ↔           (no equivalent — the app has no refusal terminal)
  ask_who                   ↔           (no equivalent — the app never names the human)
```

**Target state: `data/scenarios.json` and `data/architecture-advisor.json` become generated from
the corpus**, and the app gains the two things the corpus has that it lacks — `stop:` terminals
and `ask_who`. Both are the parts customers actually feel. This is an `[APP]` item and almost
certainly post-MVP, but it belongs on record now so nobody hand-authors Azure JSON next month and
creates copy #4 of the decision tree.

### 8.2 What crosses the seam

One object, already designed for AWS: **the handoff contract.** Notion produces a *decision set +
parameter set + owner list* (§1.4, §2.7); the app consumes it, sizes it, validates it, emits the
IaC, and hands back a deployment record. Versioned JSON, so nobody retypes a value — which is the
same insight that made the AWS External-ID split work.

---

## MVP

Ordered. Everything above the cut line is one generator change plus one schema change — no new
surfaces, no new repos, no new databases. `[MCP]` = doable now through the connector.
`[BROWSER-ONLY]` = needs a human in a browser and **cannot be verified by the generator**.
`[APP]` = belongs in the Launchpad, not in Notion.

### The cut line — five items

**1. `[MCP]` Extend the existing Scenario Library schema.**
Add the `Cloud` select (`AWS`/`Azure`/`GCP`/`OCI`, existing rows default `AWS`), the new `Routing`
options, the new `Covers` options, and a corrected description on `Queues` (§5.1). Additive, no
existing view breaks. **First because it unblocks item 2, and cheapest of everything here.**
⚠ This edits a **pre-existing surface this repo does not own** — state the reason in the change,
per the cross-session contract's own rule.

**2. `[MCP]` Land the 30 scenario rows.**
`AZ-1 … AZ-15` and `GCP-1 … GCP-15` from §5.2 and §5.3, prefixed so they cannot collide with the
existing `1 ·`…`15 ·`. Ship the `unverified:` markers and the AZ-6 contradiction **visible, not
stripped**. This is the biggest visible gap and it closes in one pass — the stakeholder's
"scenarios, use cases" complaint is answered here and nowhere else.

**3. `[MCP]` Rewrite the node page shape in `gen_notion.py` — Tier A / B / C.**
The 350-word Tier A budget, the always-expanded silent-failure callout, the trust row, numbered
collapsed summaries, per-artifact tier badges inside `<tabs>`, and `reviews` moved to a subpage
(§4.3, §7.2). **One code change regenerates all seven pages**, taking `azure.event-hub.source`
from 7,852 words of flat text to 350 words and nine labelled toggles. Highest leverage item on
the list.
**Ships with the `notion-registry.json` `subpages` extension in the same change** — Tier C creates
up to 21 child pages and the registry currently cannot track one of them (§7.2). Do not split
these two; an untracked subpage duplicates on the next sync.

**4. `[MCP]` The hub router and the two `stop:` terminals.**
Two tabs, depth 1, one question on the Azure side and an explicit "there is no routing question"
on the GCP side (§2.3). Render `leads_to: stop:*` as a red terminal callout that **suppresses the
artifact tabs** (§2.5). Small, and it is what turns the hub from a list into a guided experience —
a flow that can say *no* reads as a recommendation engine.

**5. `[MCP]` Deploy-to-Azure buttons and pinned raw links.**
The URLs are generated and verified working (§6.2). Pin to a tag, not `main` (§6.3). On
management-group and tenant nodes, emit the **stated constraint** instead of omitting the row.
This is the "one-click builder" the stakeholder is missing, and Microsoft already built the form.

### Immediately after

**6. `[MCP]` The sizing ladders as generated content.** Both Azure tables and the GCP measurement
worksheet (§3.1, §3.2), rendered from `cost.volume_shape` and `cost.drivers`. Read-off beats
type-in for an SE on a call, and it cannot silently compute the wrong answer.

**7. `[MCP]` Per-node worksheet template pages.** Decisions-only, checkboxes unticked, owner
blanks empty; started per engagement by duplicating (§2.7). The nearest thing to a builder that
survives the no-buttons constraint, and it is the artifact the SE actually leaves the call with.

**8. `[BROWSER-ONLY]` Three views.** The existing `Trust level — read this before quoting`
embedded on the hub; a `Not ready to quote` backlog view; a `Verdict = Anti-pattern` view across
all clouds. All three filter on formula columns, so **they cannot be verified by the generator or
read back over the API** — a human confirms them in the browser, and nothing downstream may
depend on them (§4.6).

**9. `[MCP]` — gated on a test.** The HTML calculator as `create-attachment` → `file-upload://`
→ `<embed>`. Documented, **unverified in this workspace.** Test the round trip on a scratch page
and confirm it survives a re-sync *before* it becomes the interactive answer. If it fails, item 6
is the deliverable and item 10 is the interactive path.

### Not MVP, on record so it is not re-invented

**10. `[APP]` The sizing solver in the Launchpad**, with the infeasibility verdict ("1 TB/day does
not fit Standard, here is why, here is the Premium number"). Competitive gap #5, a nearly empty
column across twelve vendors, and structurally impossible in Notion.

**11. `[APP]` Generate `data/scenarios.json` and `data/architecture-advisor.json` from the
corpus** (§8.1), and give the app the two things it lacks: `stop:` terminals and `ask_who`.
Hand-authoring Azure JSON in the other repo is how copy #4 gets created.

### Blocked on a decision, not on design

- **GCP one-click parity** needs `abstract-cloud-onboarding` (or a templates repo) **published**.
  It currently has no git remote and `templates/gcp/` is empty. Until then GCP's delivery is
  copy-paste `gcloud` — which is honest, but it is the asymmetry a customer will notice.
- **The AZ-6 contradiction** — `azure.policy.log-streams` states cross-region diagnostic settings
  are rejected by Azure Monitor as a hard platform constraint, while
  `azure.event-hub.source / q-region` offers a central platform region as defensible. **One is
  wrong. Resolve before either page is quoted from.**
- **Subscription-scope Deploy-to-Azure** is untested (§6.2). Test before publishing that button.

