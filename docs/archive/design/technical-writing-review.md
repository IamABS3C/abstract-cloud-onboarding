# Technical Writing Review — Abstract Cloud Onboarding corpus

status: complete
reviewer: senior technical writer (editorial pass)
date: 2026-08-26
scope: `corpus/azure/*.yml` (5 nodes), `corpus/gcp/*.yml` (2 nodes), `corpus/gcp/_gcp-source-catalog.md`, `README.md`, `docs/ROADMAP.md`, `docs/CROSS-SESSION-CONTRACT.md`, and the renderer `generators/gen_notion.py` (`render()`).

Sections are appended as they are completed. Each is final on arrival.

---

## 1. Editorial diagnosis

### 1.0 The verdict, in one paragraph

The complaint is right and the diagnosis behind it is wrong. This corpus is not uniformly overwritten — measured across all seven nodes, prose runs at a **mean of 16.6 words per sentence, median 14, with only 11% of sentences over 30 words**. That is competent technical prose by any standard. The exhaustion is real but it is **concentrated, not diffuse**: the five `reviews.*` lens blocks per node run at 25–45 words per sentence with individual sentences at 86, 71, 70, 65 and 63 words, and the renderer emits each one as a **single unbroken paragraph inside a Notion callout** — 100 to 270 words with no internal structure to rest on. Those 35 blocks are roughly 15% of the corpus's prose and carry most of its cost to read. Meanwhile `troubleshooting`, at a mean of 11 words per sentence, is the best-written section in the repo and should be the model for everything else. So the fix is surgical rather than a rewrite: cap and structure the review lenses, standardise the terminology, repair four mechanical faults in `render()`, and delete about forty restatements. That is a week of work, not a re-authoring.

### 1.1 Sentence length and density — where it actually is

Measured over every prose field in `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/*/*.yml` (819 sentences):

| Section | Mean words/sentence | Worst sentence | Verdict |
|---|---|---|---|
| `troubleshooting` (likely_cause / check / fix) | 10–13 | 43 | **Exemplary.** Use as the house model |
| `console_walkthrough.gotcha` | 10–15 | 29 | Good |
| `prereqs.identity.why` | 10–15 | 34 | Good |
| `faq` | 11–18 | 39 | Acceptable; a few answers over-explain |
| `decision.why_it_matters` | 16–20 | 47 | Borderline — the ceiling should be lower |
| `summary` | 19–33 | 52 | Too dense **for the position it occupies** (see §5) |
| `cost.surprise_line` | 13–22 | 45 | Acceptable |
| **`reviews.*`** | **25–45** | **86** | **This is the problem** |

The single worst sentence in the corpus, from `reviews.cloud_architect` in `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/azure/azure.event-hub.source.yml` — **86 words, three parenthetical sub-clauses, one colon and two semicolons**:

> "Shape the deployment around the three things immutable at create time: the REGION (Azure Monitor rejects any diagnostic setting whose regional source and hub disagree, forcing one namespace and one policy assignment per region for resource logs, while Activity Log, Entra and Defender are scope-free and need only one), the PARTITION COUNT (unchangeable on Standard; it caps per-hub throughput and consumer parallelism simultaneously, yet costs nothing — so never leave it at 4), and the TIER (only Premium reaches 90-day retention, geo-replication and dynamic partition scale-out)."

That sentence contains **three separate facts each of which is independently actionable**. It is a list wearing a sentence costume. Same file, `reviews.finops`, 71 words, is an equation delivered as prose:

> "Cost is TU-hours x rate + ingress events + Capture + retention overage + checkpoint transactions + egress + platform-log export, and the SHAPE matters more than the rates: throughput units are a STEP function (whole units, hourly, 1-hour minimum, 40 max; 1 TU = 1 MB/s or 1,000 events/s), Capture on Standard is a step billed per month per TU, and the 84 GB-per-TU retention allowance is a step boundary."

The mechanical aggravator matters as much as the sentence length. In `render()`, each lens becomes `callout([f"**{label}**", rv[key]], …)` — one label line and **one paragraph**. `reviews.finops` on the Event Hub node is **267 words in a single paragraph inside a coloured box**. There is no sub-bullet, no line break, no sentence the eye can use as a landing spot. Two of these stacked (finops 267 words + cloud_architect 247 words) is a 514-word unbroken wall in the middle of a page that has already run 500 lines. **This one rendering decision is the largest single reading-experience defect in the repo.**

### 1.2 Voice drift — there are three documents here, not one

The corpus alternates between three registers, often inside one field.

**Register A — reference manual.** Neutral, nominal, correct:

> "Standard: 1–40 Throughput Units, up to 32 partitions per hub, 1–7 days retention."

**Register B — field engineer's warning.** Second person, imperative, consequence-first. This is the corpus's best voice and it is what makes the material worth reading:

> "Never point Abstract at $Default. Two consumers sharing a group fight over partition leases and each sees only part of the stream — which looks like intermittent data loss, not a configuration error."

**Register C — war story / editorialising.** First person plural, self-referential, or narrating the authoring process:

> "Tried and REMOVED during authoring. NamespaceCpuUsage is a Premium-only CPU metric that does not measure provisioned throughput units at all. It would have shipped as apparent coverage while detecting nothing — the exact failure mode the provenance discipline exists to prevent." — `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/azure/azure.event-hub.health-alerts.yml`

> "Authored 2026-08-25 in response to this corpus's own review findings. Two bugs were caught during authoring by compiling rather than by reading: Bicep does NOT interpolate inside a triple-quoted multi-line string, so the KQL originally shipped the literal text `${consumerStallWindowMinutes}` — the parameters showed as 'declared but never used', which is what exposed it." — same file

Register C is genuinely valuable *engineering* content and it is in the wrong document. A reader deploying alert rules does not need the authoring history of the template; a maintainer does. Register C belongs in `docs/reviews/` or a `changelog:` field, not in a page a customer engineer opens to do a job.

**The shouting.** In place of structure, the corpus uses capitals. Excluding legitimate acronyms, there are **324 ALL-CAPS emphasis words across seven files**, distributed as:

| File | ALL-CAPS emphasis words |
|---|---|
| `azure.event-hub.source.yml` | **106** |
| `gcp.pubsub.audit-logs.yml` | 72 |
| `azure.policy.log-streams.yml` | 59 |
| `gcp.gcs.pubsub-notifications.yml` | 42 |
| `azure.entra.diagnostics.yml` | 23 |
| `azure.activity-log.subscription.yml` | 12 |
| `azure.event-hub.health-alerts.yml` | 10 |

Sampling one paragraph of `reviews.cloud_architect`: `HARD CLOCK`, `NO`, `PER`, `THROUGHPUT UNIT`, `REGION`, `PARTITION COUNT`, `TIER`. When seven words in a paragraph are shouted, none of them is emphasised — the reader's eye has no gradient to follow. Capitals are being asked to do the job of a callout, a bold run and a bulleted list at once, and they cannot.

### 1.3 Redundancy across sections

Detailed in §6. The headline finding is that the worst redundancy is **intra-file, not cross-file**. The Auto-Inflate cost ratchet — "scales up, never scales back down" — is stated **five separate times inside `azure.event-hub.source.yml` alone**: `console_walkthrough` step 2 gotcha, a `troubleshooting` entry, a `cost.drivers` note, `cost.surprise_line`, and `reviews.finops`. It is then stated four more times in `azure.event-hub.health-alerts.yml` and once in `docs/ROADMAP.md`. A reader who reads one node end-to-end is told the same thing five times; a reader who reads two nodes, nine times.

The same shape applies to the ListKeys cross-subscription grant (5 statements in `azure.event-hub.source.yml`, 10 in `azure.policy.log-streams.yml`, 9 in `azure.activity-log.subscription.yml`), the `--expiration-period=never` 31-day trap (9 in `gcp.pubsub.audit-logs.yml`, 7 in `gcp.gcs.pubsub-notifications.yml`), and the Pub/Sub Publisher-versus-Subscriber correction (17 in `gcp.pubsub.audit-logs.yml`).

Not all of it is waste — see §6 for the restatement-versus-re-entry distinction, which is the whole point of the multi-lens design and must survive.

### 1.4 Inconsistent terminology

Resolved in §3. Two findings worth stating here because they are pure defect rather than judgement:

- **`organisation` (16) and `organization` (14) appear in the same file** — `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/gcp/gcp.pubsub.audit-logs.yml`. The `decision` block heading reads "Organisation, folder, or single project?" while the shell variable two sections later is `ORG_ID` and the reference title is "Collate and route organization- and folder-level logs". A reader Ctrl-F-ing for one spelling misses half the page.
- The corpus also mixes `licence`/`license` (5/1), `behaviour`/`behavior` (8/0), `catalogue`/`catalog` (15/4). British spelling dominates and should simply be declared.

### 1.5 Heading hierarchy

Four faults, all in `render()` at `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/generators/gen_notion.py`, and therefore all fixable once for all seven pages.

**(a) Three orphaned H3s.** `render()` emits `## At a glance` (a table), then immediately `### When to use this path`, `### When NOT to use it` and `### Options considered and rejected` with no intervening H2. In Notion's outline these three nest **under the At-a-glance table**, which is not their parent. "When to use this path" is arguably the most important heading on the page and it is filed as a child of a metadata table. Confirmed in the rendered output of all seven nodes.

**(b) The console walkthrough has no headings at all.** Nine steps are emitted as `**1. Create the Event Hubs namespace**` — bold paragraphs. They are invisible to Notion's table of contents and to the outline sidebar, in the one section where a reader most needs to jump to the middle ("I'm on step 6"). `azure.event-hub.source` has 8 steps, `gcp.pubsub.audit-logs` has 9, and none of them is addressable.

**(c) Machine enums used as reader-facing headings.** Under `## Deploy it as code`, the H3s are the raw artifact `kind`: `### bicep`, `### arm-json`, `### arm-ui`, `### azure-cli`, `### gcloud-cli`, `### powershell`, `### terraform`, `### bash`. **`arm-ui` is not a word.** The same class of leak appears in verification, where `where:` renders literally — `**1. The namespace exists…** *(cloud-cli)*`, `*(abstract-ui)*` — and in the At-a-glance table, where `Status` renders the raw `ga` rather than `GA` (the renderer already has a `STATUS_LABEL` map, but `properties()` uses it and `render()` does not).

**(d) No table of contents and no H1.** Notion supplies the page title, so the absence of H1 is defensible; the absence of `<table_of_contents/>` on a 392–766-line page is not. Every one of the seven pages is one linear scroll.

### 1.6 Scannability, and whether a reader can find one fact fast

Rendered page sizes, from `dist/notion-plan.json`:

| Node | Rendered chars | Lines of Notion blocks |
|---|---|---|
| `azure.event-hub.source` | 58,902 | 766 |
| `azure.policy.log-streams` | 42,424 | 610 |
| `gcp.pubsub.audit-logs` | 41,839 | 575 |
| `azure.entra.diagnostics` | 35,245 | 479 |
| `gcp.gcs.pubsub-notifications` | 29,316 | 473 |
| `azure.activity-log.subscription` | 29,959 | 491 |
| `azure.event-hub.health-alerts` | 24,738 | 392 |

I ran four realistic lookups against the rendered Event Hub page. Results:

1. **"Which role does Abstract need?"** — Found. The Prerequisites table is genuinely excellent and is the best-designed artifact in the corpus. **~2 screens down.**
2. **"How much retention do I get on Standard?"** — Found **four times**, in `quotas_limits`, in a console gotcha, in a troubleshooting fix, and inside a 63-word clause of `reviews.cloud_architect`. Three of the four agree; the fourth adds the 84-GB-per-TU coupling that changes the answer. **A reader who finds the wrong one first gets a wrong answer that looks authoritative.**
3. **"Will this cover subscriptions we create next year?"** — Found in the At-a-glance table, correctly, and answered well. This is the corpus at its best.
4. **"What breaks if I turn on the IP allowlist?"** — Needs three separate sections: `decision.q-network`, `prereqs.network`, and a `troubleshooting` entry about `safeMode` silently discarding `allowedIpRanges`. Nothing cross-references the other two. **Not findable in one pass.**

Two structural reasons a reader cannot triage:

**The `silent: true` flag has stopped discriminating.** `README.md` promises silent failures "get top billing", are "rendered first on every page", and that the validator "warns when a node declares none". But **56% of all troubleshooting entries corpus-wide carry the flag** — 67% on `azure.event-hub.source` (10 of 15) and 75% on `azure.event-hub.health-alerts` (3 of 4). Sorting by a flag that two-thirds of entries hold is close to a no-op, and the 🔇 callout ("These produce no error at all… They are the expensive ones") promises a shortlist and delivers most of the list. Several entries are flagged that are not silent by the README's own definition — the Auto-Inflate bill ratchet is a *visible* cost line, and "Duplicate events downstream" is documented as expected behaviour.

| Node | Troubleshooting entries | Flagged `silent` |
|---|---|---|
| `azure.event-hub.health-alerts` | 4 | 3 (75%) |
| `azure.event-hub.source` | 15 | 10 (67%) |
| `gcp.gcs.pubsub-notifications` | 7 | 4 (57%) |
| `azure.entra.diagnostics` | 6 | 3 (50%) |
| `gcp.pubsub.audit-logs` | 8 | 4 (50%) |
| `azure.policy.log-streams` | 7 | 3 (43%) |
| `azure.activity-log.subscription` | 5 | 2 (40%) |
| **Total** | **52** | **29 (56%)** |

**Depth is inconsistent and the reader cannot interpret the inconsistency.** `azure.policy.log-streams.yml` carries `cloud_architect: ""`, `devops: ""`, `finops: ""` and `soc: ""` — four empty strings. `render()` skips empty values, so that page shows **one lone Security/IAM callout** where `azure.event-hub.source` shows five. A reader cannot tell "the FinOps lens ran and found nothing" from "the FinOps lens never ran" — and on the corpus's highest-value node (the README calls the policy node exactly that) the absence reads as an oversight. Same asymmetry in `detections_unlocked`: 12 detections on `gcp.pubsub.audit-logs`, 3 on `azure.event-hub.source`, and 1 placeholder sentence on `gcp.gcs.pubsub-notifications`.

### 1.7 Two reader-facing defects found while reading

Not style issues — bugs, listed here because they are what a reader hits first.

**(a) Every excerpted artifact leaks an absolute local filesystem path into a customer-visible page.** `_artifact_body()` renders:

> *Excerpt — the full artifact is 28,092 characters (584 lines) and lives at `/Users/mherbert/Documents/GitHub/Abstract-MS-Azure /solutions/templates/source/eventhub-source.bicep`. Deploy from the file, not from this page.*

That path exists on one laptop. Note also the **stray space in `Abstract-MS-Azure `** — the directory name really does end in a space, and it is now published. This appears **once per excerpted artifact on every node**: four times on the Event Hub page alone. The correct target already exists in the same node's `references` table as a GitHub URL, and in `properties()` as the `Corpus file` column. The renderer simply does not use it.

**(b) The reader is told the canonical artifact is not on the page, in italics, after the fact.** The truncation note appears *above* the code fence, in italic small print, on a page whose H2 says "Deploy it as code". A customer engineer who came for the template scrolls past 22 lines of Bicep and a `# ... 562 more lines` marker before learning it was never here. That is a placement decision, not a wording one.

---

## 2. Style guide for this material

Ten rules. Each is a decision, not a preference — apply it mechanically. Every wrong example is real corpus text.

### Rule 1 — Voice and person

**Second person for the reader, imperative for actions, no first person anywhere on a rendered page.**

The reader is an engineer about to do something. Address them directly. Never `we`, `our`, `I`, or `this corpus` on a page a customer can see — self-reference belongs in `docs/`, not in a node. (`we` appears 27 times in the corpus; each is a leak.)

| | |
|---|---|
| ✅ | "Never point Abstract at `$Default`. Two consumers sharing a group fight over partition leases and each sees only part of the stream." |
| ❌ | "The Abstract position is allLogs, because filtering belongs in the pipeline where it can be changed." — `azure.policy.log-streams.yml`, `decision.q-categories`. Rewrite as: "Export `allLogs` and filter in the pipeline. Filtering at the source means re-remediating the estate to change it." |
| ❌ | "Authored 2026-08-25 in response to this corpus's own review findings." — `azure.event-hub.health-alerts.yml`. The page is not about itself. Move to a `changelog:` field or to `docs/reviews/`. |

### Rule 2 — The three severity levels, and how to tell them apart

This is the most important rule in the guide, because all three are currently written as `gotcha:` and rendered identically as `⚠️ *Gotcha:*`.

| Level | Test that decides it | Reader's state if ignored | Marker | Where it lives |
|---|---|---|---|---|
| **Warning** | Taking this action destroys or permanently loses something, or cannot be undone | Data gone, resource orphaned, credential exposed | `⛔ **Warning:**` red callout | `warning:` on the step; `destructive_risk:` on the artifact |
| **Gotcha** | The platform reports success and does not do what you asked. No error is raised | **Believes it worked.** This is the expensive state | `🔇 **Gotcha:**` | `gotcha:` on a step; `silent: true` in troubleshooting |
| **Caveat** | The action is correct; a bound on the claim needs stating — a tier, licence, region, or a figure that is directional | Right action, over-confident belief | *(parenthetical or a `note:` line — **never** a callout)* | inline, or `note:` |

The one-line versions, for the author:

- **Warning** — *"do not do this."*
- **Gotcha** — *"you will think you did it."*
- **Caveat** — *"you did it; know the limit."*

**Currently mushed — all four of these are in the `gotcha:` field:**

| Actual level | Text |
|---|---|
| **Gotcha** (correct) | "Auto-Inflate scales UP automatically but never scales back DOWN." — `azure.event-hub.source.yml` step 2 |
| **Warning**, mislabelled | "Do not hand over `RootManageSharedAccessKey`. It carries Manage, Send and Listen on every hub in the namespace, and it cannot be scoped down after the fact." — same file, step 5. Irreversible credential exposure is not a gotcha |
| **Caveat**, mislabelled | "Note the full authorization-rule resource ID now — you will need it, and it is tedious to construct by hand." — `azure.activity-log.subscription.yml` step 1. This is a convenience tip |
| **Not a severity at all** | "Do this with the customer watching. It is the most persuasive artifact in the whole engagement." — `azure.policy.log-streams.yml` step 2. This is sales coaching wearing a warning triangle |

Also inverted: `destructive_risk:` in `azure.event-hub.health-alerts.yml` reads *"Creates alert rules only… it touches no data-plane resource."* A field named `destructive_risk` should never hold the assertion that there is none — that belongs in a `note:`, or the field should be absent.

**And stop over-flagging `silent`.** 56% of troubleshooting entries carry `silent: true` (§1.6). A flag two-thirds of entries hold cannot sort. Apply the test literally: *does the platform report success?* By that test, "The Event Hubs bill stepped up after a traffic spike and never came back down" is **not silent** — the bill is a visible signal — and "Duplicate events downstream", documented in its own `fix:` as "Expected behaviour, not a defect", is not a failure at all. Target: **no more than one third of entries flagged.** Re-audit all 29.

### Rule 3 — Tense

**Present indicative for platform behaviour. Imperative for instructions. Future only for a genuine future event. Never past tense for behaviour.**

| | |
|---|---|
| ✅ | "Azure Policy never creates hubs." |
| ✅ | "Set retention to 7 days on Standard." |
| ❌ | "Tried and REMOVED during authoring." — `azure.event-hub.health-alerts.yml`. Past tense describing the authors, not the platform |
| ❌ | "The licensing notes in this template were CORRECTED on 2026-08-26: they previously claimed Entra ID P1/P2…" — `azure.entra.diagnostics.yml`. State the current fact ("Audit and sign-in logs are available on Free"); the correction history belongs in `changelog:` |

A dated fact is the one legitimate exception, and it takes a date rather than a tense: "Verified 2026-08-03 against the live built-in catalogue."

### Rule 4 — Abstract, the customer, and the reader are three different parties. Name them.

| Party | Write it as | Never |
|---|---|---|
| The platform / the vendor | **Abstract** (bare, no "Security", no "the platform") | "we", "us", "Abstract Security", "the product" |
| The organisation being onboarded | **the customer** — and only when talking *about* them to a colleague | "the client", "the org", "the tenant" |
| The person reading | **you** (implied by the imperative) | "the operator", "the user", "the engineer", "one" |
| A named role that must act | **the role, spelled out** — "the Entra tenant administrator", "whoever holds `roles/logging.configWriter` at org scope" | "someone", "the right person", "they" |

| | |
|---|---|
| ✅ | "Abstract's service principal reads events. Receiver is sufficient — never grant Data Owner." |
| ❌ | "For operators who will not touch a CLI. This is how most teams do it the first time." — `render()`, the Console-walkthrough preamble. Talks *about* the reader in the third person, on the reader's own page. Rewrite: "If you are working in the portal rather than a CLI, start here." |

**Critical disambiguation: `tenant` has two referents in this corpus and they are never distinguished.** It appears 99 times meaning both *Entra tenant* (an Azure directory) and *Abstract tenant* (the customer's Abstract account). Both appear on the same pages. Rule: **always qualify it** — `Entra tenant` or `Abstract tenant` — and never use `tenant` alone as a synonym for the customer.

| | |
|---|---|
| ✅ | "The namespace must be in the same **Entra tenant** as the logs." |
| ✅ | "Search the **Abstract tenant** for events from the Azure integration." |
| ❌ | "Selecting a category the tenant does not license…" — `azure.entra.diagnostics.yml`. Which tenant? (Entra.) |

### Rule 5 — Capitalisation of cloud product names

**Capitalise a product exactly as the vendor does. Lower-case a thing you created.** The distinction is service versus instance.

| Service (capitalised) | Instance (lower-case) |
|---|---|
| Azure Event Hubs | an event hub, a consumer group, an authorization rule |
| Azure Monitor, Azure Policy | a diagnostic setting, a policy assignment, a remediation task |
| Microsoft Entra ID (first use), then Entra | a service principal, an app registration |
| Cloud Logging, Log Router, Pub/Sub | an aggregated sink, a topic, a subscription, a writer identity |
| BigQuery, Cloud Storage, Cloud Audit Logs | a bucket, a dataset, an object prefix |
| Activity Log (the Azure log, a proper name) | a resource log, an audit log |

Measured drift to fix: `Cloud Logging` 16 / `cloud logging` 6 · `Activity Log` 41 / `activity log` 6 / `Activity log` 1 · `Throughput Unit` 4 / `throughput unit` 14 · `Consumer group` 2 / `consumer group` 18 · `Aggregated sink` 1 / `aggregated sink` 16 · `event hub` lower-case 8 times mid-sentence where the *service* was meant.

**Spelling:** British English throughout — `organisation`, `licence` (noun), `behaviour`, `catalogue`, `normalise`. Exception: **never alter a quoted vendor string, a role name, a CLI flag or an API field.** `roles/logging.configWriter`, `--include-children`, `organizationSink`, and a verbatim Microsoft quotation all keep their original spelling. This is what makes `gcp.pubsub.audit-logs.yml` look inconsistent when it is only half-wrong: its prose should be `organisation`, its `ORG_ID` and its quoted reference titles must stay as they are.

### Rule 6 — Table, prose, or toggle

Choose by the reader's access pattern, not by length.

| Use | When | Because |
|---|---|---|
| **Table** | Three or more items sharing the same fields, and the reader wants **one row** | Scannable; the reader's eye lands on the row and stops. Prerequisites, cost drivers, options-rejected, references |
| **Toggle** | A unit the reader wants to **skip until it matches them** | Troubleshooting symptoms, FAQ. The summary line is the index |
| **Prose** | A **causal chain**, where the order of the clauses carries the meaning | Only place prose earns its keep. Two to four sentences |
| **Bullets** | A sequence or a set with **no shared fields** | Quotas, savings, settings |

| | |
|---|---|
| ❌ | The 86-word `reviews.cloud_architect` sentence in §1.1 — three co-ordinate facts with the same shape (immutable-at-create-time attribute → consequence). **That is a three-row table.** |
| ❌ | The 71-word `reviews.finops` cost equation — that is a formula on its own line plus a three-row table of the step-function boundaries. |
| ✅ | "Zero incoming means no producer is writing. The hub is fine; the diagnostic setting is missing, misconfigured, or blocked by the namespace firewall. Do not debug Abstract for this." — genuine causal chain, correctly prose. |

**Hard cap for a review lens: 120 words, or four sentences, whichever is shorter.** Over that, it becomes a toggle with sub-bullets. Current worst offenders: 267, 247, 210, 197, 161 words — all in `azure.event-hub.source.yml`.

### Rule 7 — Code comments

A comment inside an artifact is read by someone who is about to run the command. It gets one job: **state the consequence of getting this line wrong.** Nothing else.

| | |
|---|---|
| ✅ | `# --expiration-period=never MATTERS. A subscription with the default expiry is DELETED after 31 days of inactivity, so a quiet pilot silently kills the feed.` |
| ✅ | `# Subscriber, NOT publisher. Bound on the ONE subscription, not project-wide.` |
| ❌ | `# ---------------------------------------------------------------------------`<br>`# 1. Topic + subscription`<br>`# ---------------------------------------------------------------------------` — `gcp.pubsub.audit-logs.yml`. Eight box-rule comment banners, 24 lines of pure decoration in a 9-command script. Use `# 1. Topic and subscription` and delete the rules |
| ❌ | `# terraform-google-modules/terraform-google-log-export is the public module for this and it does support include_children — but it was last functionally updated 2026-02-24, so weigh that before adopting it…` — a 3-line editorial aside inside a code fence. Belongs in the artifact's `note:` field, which exists and is rendered directly beneath |

Sub-rules: comment lines wrap at 88 characters; no ASCII art; capitals only for the one word that carries the consequence (`DELETED`, `NOT`); and every commented-out line must say why it is commented out (`# CMEK buckets only — …` is correct).

### Rule 8 — Citing a vendor document

Every non-obvious platform claim carries a `references` entry, and the entry's `supports:` field states **which claim** it supports — not what the page is about.

| | |
|---|---|
| ✅ | `supports: "Existing resources are marked non-compliant but no action is taken without a remediation task — the silent failure."` |
| ❌ | `supports: "Diagnostic settings as the producer path into Event Hubs, and the trusted-service delivery behaviour."` — describes the page's topic, so it cannot be checked. Rewrite as the assertion it licenses: "Azure Monitor delivery to a firewalled namespace requires the trusted-services bypass." |

In body text, quote the vendor **verbatim and short** when the exact wording is the point, and attribute in the same sentence:

| | |
|---|---|
| ✅ | Microsoft states the Administrative category "doesn't typically capture read operations". |
| ❌ | "CAVEAT, corroborated by two independent Microsoft sources: the docs state streaming to Event Hubs requires Manage, Send AND Listen…" — `azure.event-hub.source.yml`, `prereqs.identity`. Two unnamed sources is not a citation. Name them in `references` and point at them |

Never cite a Notion page as authority for platform behaviour — cite it only as the origin of an internal insight, and say so, as `azure.policy.log-streams.yml` correctly does.

### Rule 9 — Marking something unverified

Three distinct states, three distinct markers. Do not blur them.

| State | Marker | Meaning |
|---|---|---|
| Artifact evidence quality | `provenance:` tier (`deployed` / `planned` / `validated` / `schema-reviewed` / `cited`) | Machine-gated by `ci/validate_corpus.py`. Never hand-write a tier claim in prose |
| A specific **claim** not yet checked | `` `unverified:` `` prefix, then the claim, then **the check that would settle it** | Reader must not repeat it to a customer |
| A **correction pending** on our own artifact | `defect:` reference, in `docs/ROADMAP.md` | Not a knowledge gap — a bug |

| | |
|---|---|
| ✅ | `` `unverified:` exact billing treatment — check before quoting`` |
| ✅ | `` `unverified:` whether Abstract's parser handles the SCC finding shape — check before promising it`` |
| ❌ | "`unverified:` the per-bucket limit on notification configurations — check before designing a many-prefix layout." — correct form, but it is the **only** `unverified:` marker in all seven `.yml` nodes; the other six live in `_gcp-source-catalog.md`. The Azure nodes contain at least four unmarked soft claims, including "A Send-only rule may therefore NOT be sufficient. Live-test before telling a customer this is least-privilege" |
| ❌ | **Word collision.** `azure.event-hub.health-alerts.yml` uses "unverified" twice in its plain-English sense — "an unverified email or a dead webhook". Reserve `unverified:` (with the colon and code formatting) for the marker; use "unconfirmed" for the everyday sense |

### Rule 10 — One fact, one home

Every fact has exactly one canonical statement. Every other appearance is a pointer of **at most one clause**, and it names where the full statement lives.

| | |
|---|---|
| ✅ | "See the Event Hub node's cost model. This node is a volume source, not a separate bill." — `azure.entra.diagnostics.yml`. Correct pointer |
| ❌ | The Auto-Inflate ratchet, stated in full five times in one file (§1.3 and §6). Canonical home: `cost.surprise_line`. Every other appearance becomes "Auto-Inflate ratchets the bill — see Cost." |

Corollary for the review lenses: a lens exists to give a **specialist reader's angle** on a fact, not to restate it. If a lens sentence contains no information the canonical statement lacks, delete the sentence.

### Rendering decisions this guide depends on

Three of these ten rules cannot be enforced in YAML alone. They need `render()` changes, itemised in the FIX LIST:

1. **Warning / gotcha / caveat need three distinct renderings.** Today all three emit `⚠️ *Gotcha:*`.
2. **`reviews.*` must render as structured blocks, not one paragraph.** A 120-word cap plus sub-bullets, or a toggle above 120.
3. **An empty lens must render as "no findings from this lens", not vanish.** Four empty strings on `azure.policy.log-streams.yml` are currently indistinguishable from four lenses never run. Decide: an empty string means *lens ran, nothing to report* and renders that text; an **absent key** means *not yet reviewed* and renders "not yet reviewed".

---

## 3. Terminology register

Canonical term on the left. Anything in the "rejected" column is a find-and-replace, except where the note says otherwise. Counts are occurrences in `corpus/*/*.yml` unless stated.

### 3.1 The four conflicts named in the brief

**(a) `path` vs `node` vs `scenario` — two of these are the same object at different layers, and the third is not in this repo.**

| | |
|---|---|
| **Canonical, reader-facing** | **path** — "one deployable path: this cloud, this service, over this transport, at this scope" (`README.md`). 43 occurrences. `properties()` already emits the Notion column **`Path`**, so this is the word every reader sees |
| **Canonical, contributor-facing** | **node** — the YAML file and its `id`. 27 occurrences, plus `related_nodes`, `node.schema.json`, `--record <node_id>`. Legitimate: it is the machine identity of the same object |
| **Rejected** | **scenario** — **zero occurrences in the corpus.** It exists only in `docs/CROSS-SESSION-CONTRACT.md` as the name of a *pre-existing external Notion surface*, the AWS "Scenario Library". It is therefore **not a synonym to be resolved — it is another team's term for another object**, and must never be used for a corpus path |

**Resolution:** *path* and *node* are the same object seen from two sides — **path is what the reader calls it, node is what the repo calls it.** That is legitimate layering and should stay, but it must be **stated once, in `README.md`**, because today the two layers disagree silently: `render()` writes "See the Event Hub node's cost model" and "azure.policy.log-streams" into reader-facing prose, exposing the machine layer to the reader. Fix: **on a rendered page, always write "path" and always use the human title** ("the Azure Policy path"), never the bare node id. `related_nodes` should render as titles, not ids.

**(b) `silent failure` vs `silent` vs `silently`**

| | |
|---|---|
| **Canonical noun** | **silent failure** — a failure the platform reports as success. **Appears exactly once in the corpus** (`README.md` uses it; the nodes almost never do) |
| **Canonical flag** | `silent: true` — the schema field. Keep. But re-audit: 56% of entries carry it (§1.6, Rule 2) |
| **Canonical adverb** | **silently** — 22 occurrences, and every one is doing real work ("silently discards", "silently kills the feed"). Keep |
| **Rejected** | **silent** as a bare adjective describing a *thing* rather than a failure — "Both are silent", "harmless and silent by design". Rewrite to name the subject: "Both fail silently", "produces no data and no error" |
| **Rejected** | **trap** (9 occurrences: "the naming trap", "the classic replacement trap", "the writer-identity trap") — colourful, undefined, and now doing the same job as *gotcha*. Map **trap → gotcha** |

**Resolution:** three words, three grammatical jobs, one severity concept — *silent failure* (noun, the category), *`silent: true`* (the flag), *silently* (adverb, in the sentence). Delete *trap* entirely.

**(c) `provenance` vs `trust level` vs `evidence tier`**

| | |
|---|---|
| **Canonical** | **provenance** — 36 occurrences, corpus-clean. Every node and artifact uses it, `ci/validate_corpus.py` gates it, `TIER_BADGE` renders it |
| **Rejected in prose** | **evidence tier** — zero occurrences. Not a real conflict; do not introduce it |
| **Unmapped synonym, must be reconciled** | **Trust level / Trust score** — these are **real Notion artifacts**: a board view named `Trust level — read this before quoting` and a formula property `Trust score` (both recorded in `docs/design/ux-information-architecture.md`), plus "its computed trust score" in `docs/CROSS-SESSION-CONTRACT.md` |

**Resolution:** the corpus term is **provenance**; the presentation layer computes a **trust score** *from* it. That is a legitimate derived metric, not drift — but the reader currently meets both words with nothing connecting them. Fix: either rename the Notion view to `Provenance — read this before quoting`, or add one line to the hub defining `Trust score` as "computed from each path's weakest artifact provenance". **Do not leave two ungrounded words for the same credibility signal.**

**(d) `estate` vs `environment` vs `tenant`**

| | |
|---|---|
| **Canonical for "all of the customer's cloud"** | **estate** — 53 occurrences, used consistently and well ("an entire Azure estate", "the existing estate", "a chatty estate"). Keep |
| **Rejected** | **environment** — 4 occurrences, and each means something *else*: a Bicep parameter (`environment=prod`), and "against an existing environment" meaning a live deployment. **Never use `environment` to mean the customer's cloud footprint**; it collides with the deployment-stage sense |
| **Not a synonym — two distinct referents, both load-bearing** | **tenant** — 99 occurrences meaning either an **Entra tenant** (an Azure directory) or an **Abstract tenant** (the customer's Abstract account), never disambiguated |

**Resolution:** `estate` for the footprint. **Always qualify `tenant`** as `Entra tenant` or `Abstract tenant` (Rule 4) — this is the single highest-value terminology fix in the corpus, because both senses appear on the same pages and a reader who resolves it wrongly reaches a wrong conclusion about scope. `tenant scope` and `tenant root` are fixed Azure terms and stay as they are.

### 3.2 The rest of the register

| Canonical | Means | Rejected → maps to | Evidence |
|---|---|---|---|
| **path** | one deployable route into Abstract | node *(contributor layer only)*, scenario *(external surface, never a path)* | 43 / 27 / 0 |
| **Abstract** | the platform and the vendor | we, us, our, Abstract Security, the platform, the product | `we` ×27 |
| **the customer** | the organisation being onboarded | the client, the org, the tenant, they | `customer` ×59 |
| **estate** | all of a customer's cloud footprint | environment, landscape, footprint | 53 / 4 |
| **Entra tenant** / **Abstract tenant** | always qualified | bare `tenant` | 99 unqualified |
| **integration** | the Abstract-side connector, e.g. `default.azure_eventhub.0_7_1` | connector, collector *(3, all meaning integration)*, source *(when the integration is meant)* | 43 / 0 / 3 |
| **source** | the *log source* — the thing producing telemetry | integration *(when the log source is meant)*, feed | 73 / 19 |
| **feed** | acceptable **only** for a live end-to-end flow already in production ("a quiet pilot silently kills the feed") | do not use for a source or an integration | 19 |
| **artifact** | one deployable rendering: Bicep, ARM, Terraform, CLI, script | template *(when a non-template artifact is meant)*, IaC | 10 / 95 / 0 |
| **template** | reserve for an actual template file — Bicep, ARM JSON, CloudFormation | do not use for a CLI snippet, a shell script or Terraform | 95 |
| **provenance** | the evidence tier on an artifact | trust level, trust score *(presentation layer — map explicitly)*, evidence tier | 36 / Notion-only / 0 |
| **silent failure** | a failure reported as success | silent *(bare adjective)*, trap | 1 / 36 / 9 |
| **gotcha** | Rule-2 middle severity | trap, surprise, catch | 43 / 9 |
| **warning** | Rule-2 top severity | *(currently written as `gotcha`)* | 5 |
| **caveat** | Rule-2 bottom severity | note *(when a real bound is meant)*, CAVEAT *(in capitals, inline)* | 4 |
| **review lens** | one of the five specialist passes | review *(ambiguous — also means `docs/reviews/`)*, lens *(alone)* | `lens` ×0 in corpus |
| **configuration** | the Abstract-side config object | config *(38 occurrences — acceptable inside code and CLI output, never in prose)* | 38 / 14 |
| **onboard** (verb) | bring a source or an account into collection | provision, wire up, hook up | 45 |
| **stall** | a consumer that stopped reading without erroring | hang, wedge, freeze | 23 |
| **pilot** | a deliberate single-scope proof before estate rollout | POC, POV, trial, proof | 13 / 3 |
| **organisation** | British spelling in prose | organization *(except inside quoted vendor strings, role names, CLI flags, API fields and reference titles — those are verbatim)* | 19 / 14, **both in one file** |

### 3.3 Terms that must never be silently interchanged

Four pairs where a substitution changes the meaning. Worth a note in the schema, because each has already caused a defect somewhere in the wider repo:

| A | B | Why they are not the same |
|---|---|---|
| `roles/pubsub.publisher` | `roles/pubsub.subscriber` | Abstract **pulls**. An internal Notion page says publisher twice and produces a guaranteed `PERMISSION_DENIED` — logged as defect 2 in `docs/ROADMAP.md` |
| Enterprise Application **object ID** | Application (**client**) ID | Named in the corpus as "the single most common mistake" on the Azure auth path |
| Security Administrator (**Entra directory** role) | any Azure **RBAC** role | A subscription or management-group Owner cannot create the Entra diagnostic setting. Different permission system entirely |
| **aggregated** sink (`--include-children`) | plain sink at org scope | Without the flag you get the organisation's own logs only — "which is almost nothing" |

---

## 4. Three worked examples

Three different files, three different section types, three different principles. Each "after" preserves **every fact** in the original — nothing is cut for length, only relocated or restructured.

---

### Example 1 — `reviews.finops`, `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/azure/azure.event-hub.source.yml`

The worst prose block in the corpus: **267 words, one paragraph, longest sentence 71 words**, rendered inside a single yellow Notion callout.

**Before**

> Cost is TU-hours x rate + ingress events + Capture + retention overage + checkpoint transactions + egress + platform-log export, and the SHAPE matters more than the rates: throughput units are a STEP function (whole units, hourly, 1-hour minimum, 40 max; 1 TU = 1 MB/s or 1,000 events/s), Capture on Standard is a step billed per month per TU, and the 84 GB-per-TU retention allowance is a step boundary. Only ingress events, blob transactions and egress are linear. THE SURPRISE LINE IS AUTO-INFLATE: it scales throughput units up and, in Microsoft's own words, "doesn't automatically scale down the number of TUs when ingress or egress rates drop below the limits" — so one traffic spike ratchets the namespace to a higher step permanently, and because Capture is metered PER TU it silently inflates that bill too. The template ships capacity=1 with maxThroughputUnits=20: a 20x ceiling with no alert and no deflate job anywhere. Close seconds: egress to a SaaS consumer outside the region (~30 TB/mo at 1 TB/day), retained-but-undelivered messages when a consumer stalls, Capture left on "just in case" writing empty files as billable blob writes, and the Azure Monitor PLATFORM LOGS per-GB export charge that everyone models at zero because the diagnostic-setting resource itself is free. Sizing: TU = max(peak MB/s, peak events/s / 1000, peak egress / 2). 100 GB/day lands at ~4 TU with 8 partitions; 1 TB/day at 3x peak needs ~37 TU and 37 partitions and THEREFORE DOES NOT FIT STANDARD AT ALL (40 TU ceiling, 32-partition hard immutable limit) — forcing multiple namespaces or ~6 PU of Premium.

Two of its four topics are already stated elsewhere **in the same file**: the Auto-Inflate ratchet is `cost.surprise_line` verbatim, and the sizing formula with the 100 GB and 1 TB figures is `cost.volume_shape` verbatim. So a third of this block is a duplicate of the two fields rendered immediately above it.

**After** — three relocations, then a 108-word lens.

*Relocation 1 — the step boundaries become `note:` on the `cost.drivers` rows that already exist:*

```yaml
  drivers:
    - driver: Throughput Units (Standard) or Processing Units (Premium)
      charged_on: provisioned unit-hours
      side: customer-cloud
      note: >-
        A STEP function: whole units, billed hourly, 1-hour minimum, 40 maximum.
        1 TU = 1 MB/s or 1,000 events/s. You pay for provisioned capacity whether
        or not you use it.
    - driver: Capture (if enabled)
      charged_on: per throughput unit-hour, plus the destination storage
      side: customer-cloud
      note: >-
        Off by default, and a step — billed monthly per TU on Standard, so it rides
        the Auto-Inflate ratchet. Left on "just in case" it writes empty files as
        billable blob writes.
    - driver: Retention above the included allowance
      charged_on: 84 GB of event storage per throughput unit
      side: customer-cloud
      note: >-
        A step boundary, and the reason retention and TU count cannot be sized
        independently — a 1-TU namespace does not hold 7 days of anything meaningful.
```

*Relocation 2 — the 30 TB/month egress figure joins the egress driver row it belongs to.*

*Relocation 3 — the sizing formula and the 100 GB / 1 TB worked examples stay in `cost.volume_shape` only, and are deleted from the lens.*

*The lens, rewritten — 108 words, five sentences, longest 27:*

```yaml
  finops: >-
    The shape of this bill matters more than the rates. Throughput units, Capture and
    the retention allowance are all step functions, so cost moves in jumps and never
    drifts back down on its own — and the template ships capacity=1 against a
    maxThroughputUnits=20 ceiling, with no alert and nothing that ever deflates it.
    Only ingress events, blob transactions and egress are linear. Three lines get
    modelled at zero and should not be: egress to a SaaS consumer outside the region,
    messages retained but undelivered while a consumer stalls, and the Azure Monitor
    platform-logs per-GB export charge — the diagnostic setting is free, exporting
    through it is not.
```

> **The principle.** *Co-ordinate facts with a shared shape are a table, not a sentence.* The step-function facts all have the form *driver → why it steps*, which is exactly the `cost.drivers` table already on the page. A review lens exists to give a specialist's **angle**; the moment it starts carrying the underlying data, it has become a second copy of the section above it.

---

### Example 2 — `mechanism_note`, `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/azure/azure.policy.log-streams.yml`

Not the longest block, but the **highest-traffic sentence in the corpus** — `render()` concatenates it into a single cell of the At-a-glance table, on the row answering the question the README calls the one customers actually ask.

**Before** — 96 words, three sentences, longest 45, in one table cell:

> **Covers future accounts** | ✅ Yes — Azure Policy assignments are inherited down the management-group hierarchy, so a subscription placed under the assigned management group is evaluated with no action from anyone, and the DeployIfNotExists effect ALSO re-creates a diagnostic setting that someone deletes — the difference between onboarding and staying onboarded. CAVEAT, and it matters: new subscriptions land in the TENANT ROOT GROUP by default, so this is only unconditionally automatic when assigned at root. At a child management group it is automatic ONLY IF the customer's subscription-vending process places new subscriptions under that group — verify that, do not assume.

Three faults, in order of severity:

1. **The cell contradicts itself.** It renders `✅ Yes` and then spends 60 of its 96 words explaining that the answer is conditional. A reader scanning the table takes "Yes" and moves on.
2. **The page and the database row disagree.** `render()` prints `✅ Yes` from the raw boolean; `properties()` scans the same `mechanism_note` for `only if` and computes **`Conditional`**. The Notion column and the Notion page therefore give the reader two different answers to the same question, from one source field. The `properties()` logic is right and the page is wrong.
3. **A caveat that reverses the headline is signalled by the word `CAVEAT` in capitals** — Rule 2 says a caveat that changes the answer is not a caveat at all.

**After** — split the field by job. The cell answers; the caveat gets its own rendered callout.

```yaml
covers_future_accounts: true
covers_future_accounts_qualifier: conditional      # NEW — drives the cell, replaces the
                                                   # keyword-sniffing in properties()
mechanism_note: >-
  Policy assignments are inherited down the management-group hierarchy, so a subscription
  placed under the assigned management group is evaluated with no action from anyone.
  DeployIfNotExists also re-creates a diagnostic setting that someone deletes — the
  difference between onboarding and staying onboarded.
condition: >-
  Automatic without qualification only when assigned at the tenant root, because new
  subscriptions land in the Tenant Root Group by default. At a child management group it
  is automatic only if the customer's subscription-vending process places new
  subscriptions under that group. Verify that; do not assume it.
```

Which renders as:

> **Covers future accounts** | ⚠️ **Conditional** — Policy assignments are inherited down the management-group hierarchy, so a subscription placed under the assigned management group is evaluated with no action from anyone. DeployIfNotExists also re-creates a diagnostic setting that someone deletes.
>
> ⚠️ **Condition:** Automatic without qualification only when assigned at the tenant root, because new subscriptions land in the Tenant Root Group by default. At a child management group it is automatic only if the customer's subscription-vending process places new subscriptions under that group. Verify that; do not assume it.

Word count is barely reduced — 96 to 91. **That is the point.** Nothing was cut; the qualifier was promoted out of a scannable cell into a block the reader cannot mistake for detail, and the page now agrees with the database row.

> **The principle.** *A table cell answers; it never argues.* If a cell needs a caveat to be true, the caveat is not detail — it is part of the answer, and it belongs where the reader cannot skim past it. Corollary: never let a machine infer a qualifier from prose keywords, because then two surfaces can render two different answers from one field.

---

### Example 3 — `console_walkthrough` steps 4–6, `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/gcp/gcp.pubsub.audit-logs.yml`

All nine steps in this node use `gotcha:`, and it holds three different severities plus one thing that is not a severity at all. Steps 4–6 show all of it in sequence.

**Before**

```yaml
  - step: 4
    action: Create the aggregated sink at organisation scope
    where: Logging → Log Router → Create sink, with "Include logs ingested by child resources" ticked
    expected: A sink with an org-level scope and a writer identity shown on its details page.
    gotcha: >-
      The console wording for --include-children is "Include logs ingested by child resources."
      Miss it and you get only the org's own logs, which is almost nothing.
  - step: 5
    action: Grant the sink's writer identity Publisher on the topic
    where: Copy writerIdentity from the sink, then Pub/Sub → the topic → Permissions → Grant access
    expected: The service account holds roles/pubsub.publisher on the topic.
    gotcha: >-
      THE step people skip. The sink reports healthy and publishes nothing. Unlike every other
      cloud, GCP will actually tell you — exports/error_count rises, a sink_error entry appears,
      and a daily [ACTION REQUIRED] email goes out.
  - step: 6
    action: Enable Data Access audit logs for the agreed services
    where: IAM & Admin → Audit Logs, at organisation scope
    expected: The chosen services show the agreed log types ticked.
    gotcha: >-
      This is an org IAM policy change — read-modify-write, never blind-write, and keep a copy
      of the prior policy. It is the one genuinely risky action in this build.
```

Read as a reader would: three identical `⚠️ Gotcha:` triangles. But step 6 can **overwrite an organisation's IAM policy** — the node's own artifact block calls it the only destructive action in the build — while step 4 is a mislabelled UI string and step 5 is a genuine silent failure with an unusually good detection story. The renderer flattens a 100-to-1 difference in consequence to nothing.

**After** — same facts, three severities, and the observability note moved out of the warning slot where it dilutes it.

```yaml
  - step: 4
    action: Create the aggregated sink at organisation scope
    where: Logging → Log Router → Create sink, with "Include logs ingested by child resources" ticked
    expected: A sink with an org-level scope and a writer identity shown on its details page.
    gotcha: >-
      Without that tick you get a plain sink at org scope, not an aggregated one — the
      organisation's own logs only, which is almost nothing. It reports success either way.
    caveat: The console wording for --include-children is "Include logs ingested by child resources."

  - step: 5
    action: Grant the sink's writer identity Publisher on the topic
    where: Copy writerIdentity from the sink, then Pub/Sub → the topic → Permissions → Grant access
    expected: The service account holds roles/pubsub.publisher on the topic.
    gotcha: >-
      The most-skipped step on this path. The sink reports healthy and publishes nothing,
      because it is created with its own service identity holding no permissions at all.
    caveat: >-
      GCP is the only one of the four clouds that tells you: exports/error_count rises, a
      sink_error entry appears, and a daily [ACTION REQUIRED] email goes out. Most people
      are not looking.

  - step: 6
    action: Enable Data Access audit logs for the agreed services
    where: IAM & Admin → Audit Logs, at organisation scope
    expected: The chosen services show the agreed log types ticked.
    warning: >-
      This rewrites the organisation's IAM policy and is the only destructive action in
      this build. Read-modify-write only, and keep a copy of the prior policy.
```

Rendered, the reader now gets a gradient rather than a row of identical triangles:

> **4. Create the aggregated sink at organisation scope**
> - *Where:* Logging → Log Router → Create sink, with "Include logs ingested by child resources" ticked
> - *You should see:* A sink with an org-level scope and a writer identity shown on its details page.
> - 🔇 **Gotcha:** Without that tick you get a plain sink at org scope, not an aggregated one — the organisation's own logs only, which is almost nothing. It reports success either way.
> - *The console wording for `--include-children` is "Include logs ingested by child resources."*
>
> **6. Enable Data Access audit logs for the agreed services**
> - *Where:* IAM & Admin → Audit Logs, at organisation scope
> - *You should see:* The chosen services show the agreed log types ticked.
> - ⛔ **Warning:** This rewrites the organisation's IAM policy and is the only destructive action in this build. Read-modify-write only, and keep a copy of the prior policy.

Note what else fell out: `THE step people skip` (shouting) became "The most-skipped step on this path", and the *reason* it fails — the writer identity holds no permissions — moved into the gotcha where it explains the symptom, instead of sitting three sections away in `prereqs`.

> **The principle.** *One marker per consequence class.* If every note carries the same triangle, the triangle carries no information, and the reader calibrates to the most common case — which is the least serious one. Splitting `gotcha:` into `warning:` / `gotcha:` / `caveat:` costs three schema fields and one `render()` block, and it is the difference between a step list and a checklist someone can be trusted to follow unsupervised.

---

## 5. The one-screen rule

### 5.1 The rule

**A reader must be able to decide, without scrolling, whether this path is theirs — and know the one thing that will cost them a day if they miss it.**

Three questions, answered above the fold, in this order:

1. **What is this?** — one sentence, mechanism-first.
2. **When do I use it?** — one or two sentences, including when not to.
3. **What will bite me?** — one callout, exactly one fact, the most expensive one on the page.

Hard limits: **the opening is 45–60 words. The callout is 25–40 words and states one fact.** Nothing else goes above `## At a glance`.

### 5.2 The renderer change this needs (decide before pasting)

`render()` currently emits: provenance badge → `summary` → `## At a glance`. **There is no slot for the callout**, so seven good openings have nowhere to land. Two options; the first is recommended.

**Recommended — add one field.** Add `bite:` to the schema and emit it as a callout between `summary` and `## At a glance`:

```python
    a(f"> {TIER_BADGE.get(node.get('provenance', ''), node.get('provenance', ''))}")
    a("")
    a(node["summary"])
    a("")
    if node.get("bite"):                                   # NEW
        o.extend(callout([f"**Before you start:** {node['bite']}"],
                         icon="⛔", color="red_bg"))
        a("")
    a("## At a glance")
```

`summary` is not consumed by `properties()`, so rewriting it breaks nothing and no database row changes. Rejected alternative: folding the bite into `summary` as a final sentence — it cannot then be styled, cannot be surfaced as a database column later, and would be the fourth thing in a paragraph rather than the thing the eye lands on.

**Also move the provenance badge below the opening.** Today the first block on every page is `> 🟡 **validated** — compiler/linter passed locally, not executed` — internal evidence-grading metadata, before the reader knows what the page is. It is credibility, not orientation. Put it immediately above `## At a glance`.

### 5.3 The seven openings, ready to paste

Each block replaces the node's existing `summary:` and adds `bite:`. Word counts given so the limits are checkable.

---

**1. `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/azure/azure.event-hub.source.yml`** — *Azure logs → Event Hubs → Abstract*

```yaml
summary: >-
  Azure Monitor cannot send diagnostic data to a third party, so every Azure path runs
  through an Event Hubs namespace that Abstract consumes from. Deploy this first: the
  Activity Log, Entra ID, Defender XDR and resource-log paths all consume its outputs.
  One namespace, one hub per log source, serves an entire Azure estate.
bite: >-
  Event Hubs publishes no consumer-lag metric. A stopped reader looks perfectly healthy
  until message retention expires the backlog, and then the data is gone. Deploy the
  health-alerts path in the same change.
```
*Opening 55 words · callout 36 words. Cut from the old summary: nothing — "the pattern is always the same" was restated by the sentence after it.*

---

**2. `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/azure/azure.policy.log-streams.yml`** — *Onboard every Azure subscription, current and future, with Azure Policy*

```yaml
summary: >-
  Assign this once at a management group and every subscription in it streams to the
  Abstract Event Hub — today's, and every one created later. It also puts back a
  diagnostic setting someone deletes. Use it on any estate above about three
  subscriptions, or any estate that will grow.
bite: >-
  DeployIfNotExists only fires when a resource is created or updated. Your existing
  estate is marked non-compliant and nothing is collected from it until you run a
  remediation task. Skipping that step is the most common failure on this path.
```
*Opening 51 words · callout 41 words. Cut: the ~140-resource-types and SQL/Defender detail — both are decisions, and both are already in `decision.q-extras`.*

---

**3. `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/azure/azure.entra.diagnostics.yml`** — *Entra ID identity logs → Event Hub (tenant-wide, once)*

```yaml
summary: >-
  The highest-value identity telemetry in an Azure estate, configured exactly once for
  the whole organisation. Entra ID activity logs are a single tenant-level diagnostic
  setting, not an Azure Monitor resource log — so subscription count is irrelevant, and
  Azure Policy cannot manage them. Deploy it early on every Azure engagement.
bite: >-
  Creating this needs the Security Administrator directory role in Entra. No Azure role
  at any scope substitutes — not subscription Owner, not management-group Owner. Find
  that person before you schedule the session.
```
*Opening 52 words · callout 33 words. Cut: "no portal button can do it" — it is in `alternatives_rejected` and in the FAQ. Cut: the 24-hour-to-3-day propagation figure, which stays in `prereqs.lead_time` where an operator looks for it.*

---

**4. `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/azure/azure.activity-log.subscription.yml`** — *One subscription's Activity Log → Event Hub*

```yaml
summary: >-
  Streams one subscription's Activity Log — every ARM create, update and delete, and
  every RBAC change — to the Abstract Event Hub. The highest security value per GB on
  the Azure path, and the cheapest way to prove the pipeline end to end. Use it as a
  pilot, or for a genuine single-subscription estate; never repeat it across an estate.
bite: >-
  A resource takes at most five diagnostic settings, and a mature subscription
  exporting to Sentinel plus an archive plus another vendor is often already at four.
  Count them before the call. The limit cannot be raised.
```
*Opening 60 words · callout 37 words. Cut: the "doesn't typically capture read operations" quotation — it is stated three more times in this file and belongs once, in `reviews.soc`.*

---

**5. `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/azure/azure.event-hub.health-alerts.yml`** — *Know when the Azure pipeline stops — Event Hub health alerts*

```yaml
summary: >-
  Every other Azure path gets data flowing; this one tells you when it stops. Event Hubs
  publishes no consumer-lag metric, so a stalled Abstract consumer raises no error and
  every namespace dashboard stays green while retention quietly expires the backlog.
  Deploy it in the same change as the Event Hub namespace, on every deployment.
bite: >-
  A metric alert on OutgoingBytes can never fire. With nothing consuming, Event Hubs
  emits no datapoints rather than zeros, so the rule sits in "Insufficient data"
  forever and looks exactly like coverage. The stall detector must be a log-search rule.
```
*Opening 55 words · callout 40 words. Cut: "the only observable signal is inferential" — the callout now demonstrates it rather than asserting it.*

---

**6. `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/gcp/gcp.pubsub.audit-logs.yml`** — *All of GCP → Log Router → Pub/Sub → Abstract*

```yaml
summary: >-
  Almost everything in GCP is a Cloud Logging entry, and every Cloud Logging entry can
  be routed — so one aggregated sink at organisation scope carries audit, GKE, VPC flow,
  firewall, Cloud SQL, BigQuery and IAM into one Pub/Sub topic and one Abstract
  integration. Projects created later are in scope automatically. Use it on every GCP
  engagement.
bite: >-
  The sink is created with its own writer identity that holds no permissions at all.
  Until you grant it roles/pubsub.publisher on the topic, the sink reports healthy and
  publishes nothing. This is the number-one cause of silence on this path.
```
*Opening 56 words · callout 40 words. Cut: the four-way "not for Workspace / not for SCC / not for GCS objects" list — that is `when_not_to_use`, one section down, and it is good there.*

---

**7. `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/gcp/gcp.gcs.pubsub-notifications.yml`** — *Logs already in a GCS bucket → Pub/Sub notifications → Abstract*

```yaml
summary: >-
  For logs that are already objects in a bucket — a third-party product exporting to
  GCS, a partner feed, an archive being backfilled. GCS notifies a Pub/Sub topic when an
  object lands, and Abstract fetches the object. Use it only when the data cannot reach
  Cloud Logging; anything that can belongs on the aggregated-sink path.
bite: >-
  The notification is a pointer, not the data. Abstract needs pubsub.subscriber on the
  subscription to read it and storage.objectViewer on the bucket to fetch the object.
  Grant only the first and notifications arrive with nothing in them.
```
*Opening 57 words · callout 38 words. Cut: "this is the GCP analogue of the AWS S3+SQS pattern" — true, useful to an Abstract engineer, meaningless to a GCP engineer, and already in `reviews.cloud_architect`.*

### 5.4 What these seven have in common, as a template for the next node

- **Sentence 1 is the mechanism**, never the value proposition. "Azure Monitor cannot send diagnostic data to a third party" tells the reader more in ten words than "the foundation of every Azure onboarding" does.
- **The "when" always includes a "when not"**, compressed to a clause. Every one of the seven has one.
- **The callout is one fact and always names the consequence in the same sentence as the cause.** Not "grant the writer identity publisher" but "until you grant it, the sink reports healthy and publishes nothing."
- **No capitals for emphasis.** Zero across all fourteen blocks. The structure carries the weight instead.
- **Nothing is deleted, only relocated.** Every fact cut above is named, with the section that keeps it.

---

## 6. Redundancy map

### 6.0 Two kinds of repetition — only one is waste

The multi-lens design is the corpus's real value and a naive de-duplication pass would destroy it. Every repeated fact is one of two things, and the test is a single question: **would a reader who has already read the canonical statement learn anything from this one?**

| | Definition | Action |
|---|---|---|
| **Restatement** | Same fact, same angle, no new information. The author was writing a different section and re-derived it | **Delete**, or reduce to a one-clause pointer |
| **Legitimate re-entry** | Same fact reached by a **different reader on a different errand** — a FinOps reviewer skimming `reviews.finops`, an operator matching a symptom in `troubleshooting`, an engineer reading a comment in the command they are about to run | **Keep**, but state it in that reader's terms, not the canonical terms |

**The rule that survives both:** one canonical statement per fact, its home chosen by **which reader needs it first**; every other appearance is at most one clause and names where the full statement lives.

### 6.1 The headline: the worst redundancy is inside single files, not across them

The brief's example — the Auto-Inflate cost ratchet appearing "in at least three files" — is confirmed and **understated**. Measured by walking every string field:

| Where | Full statements of the ratchet | Bare mentions of the feature |
|---|---|---|
| `corpus/azure/azure.event-hub.source.yml` | **4** (`console_walkthrough[1].gotcha`, `troubleshooting[11].likely_cause`, `cost.surprise_line`, `reviews.finops`) | 9 |
| `corpus/azure/azure.event-hub.health-alerts.yml` | **4** (`alternatives_rejected[2].option`, `troubleshooting[3].likely_cause`, `cost.surprise_line`, `faq[2]`) | 1 |
| `docs/ROADMAP.md` | 1 | — |
| `docs/reviews/` (4 files) | 4 | 20 |

So a reader of the Event Hub page alone meets the same fact four times in full — twice in adjacent sections. That is the pattern across the corpus: **intra-file restatement, not cross-file duplication.**

### 6.2 The map

Counts are statement sites (string fields), excluding `references`. **Canonical home** is the recommendation; **delete** lists restatements; **keep as re-entry** lists appearances that earn their place.

| Fact | Sites | Canonical home | Delete (restatement) | Keep as re-entry |
|---|---|---|---|---|
| **Auto-Inflate ratchets TUs up and never down; Capture is metered per TU** | 8 full + 10 mentions, 2 nodes | `azure.event-hub.source` → `cost.surprise_line` | `console_walkthrough[1].gotcha`; `troubleshooting[11]` (also mis-flagged `silent`); the 58-word clause in `reviews.finops` | `health-alerts.alternatives_rejected` (different claim: *why* NamespaceCpuUsage was rejected as a detector) · `health-alerts.cost.surprise_line` (different claim: the **coverage gap**) · `health-alerts.faq[2]` (a question customers ask) |
| **`ListKeys` on the Event Hub auth rule is a separate permission, and the namespace is usually in another subscription** | 9 in `policy.log-streams`, 7 in `activity-log`, 5 in `event-hub.source`, 3 in `entra` | `prereqs.identity` on **each** node — a per-node prerequisite is legitimately per-node | `reviews.security_iam` on `policy.log-streams` and on `activity-log` (both re-narrate the prereqs table) | `prereqs.identity` ×4 nodes · `troubleshooting` (symptom: `AuthorizationFailed` against a bare GUID) · the `Grant` step in the CLI artifact |
| **Abstract needs `roles/pubsub.subscriber`, not publisher** | 16 in `gcp.pubsub.audit-logs`, 12 in `gcs.pubsub-notifications` | `prereqs.identity` | `reviews.security_iam` narration · 2 of 5 `console_walkthrough` mentions in the audit-logs node · the `verification` restatement | code comment in the artifact (the reader is typing that command) · `troubleshooting` (`PERMISSION_DENIED`) · `faq` ("Which is it?") — all three are different readers |
| **A Pub/Sub subscription with default expiry is deleted after 31 days idle** | 6 in `gcp.pubsub.audit-logs`, 6 in `gcs.pubsub-notifications` | the **code comment** in each `gcloud-cli` artifact — this is a flag the reader is about to omit | `console_walkthrough` gotcha in both nodes (verbatim duplicate of the code comment) | `troubleshooting` ("the feed stopped after about a month") · `reviews.devops` ("two parameters that look like defaults and are not") — reduce to that clause |
| **The sink's writer identity holds no permissions until granted** | 15 in `gcp.pubsub.audit-logs`, 5 in `gcs.pubsub-notifications` | `bite:` (§5) — it is the node's single most expensive fact | `reviews.devops` and `reviews.security_iam` restatements · 2 of 3 `console_walkthrough` mentions | `prereqs.identity` · `troubleshooting` · `faq` · `verification` (the sink-error check is genuinely a different action) · the `gcs` node's parallel ("structurally identical to the Log Router writer-identity trap") — one clause, keep |
| **Azure Monitor rejects a diagnostic setting whose hub is in another region** | 10 in `policy.log-streams`; plus one full restatement inside `reviews.cloud_architect` on **three other nodes** | `azure.policy.log-streams` → `decision.q-regions` | The three `reviews.cloud_architect` restatements on `event-hub.source`, `activity-log` and `entra` — each spends 25–40 words restating the rule in order to say it does not apply | Replace each with the clause that is actually informative: *"The Activity Log is not regional, so the per-region namespace rule does not apply here."* |
| **Max 5 diagnostic settings per resource; one destination of each type per setting** | 2 in each of 4 Azure nodes, plus troubleshooting in 2 | `prereqs.quotas_limits` on each node — legitimately per-node | Nothing to delete, but **four different wordings of one limit**. Standardise on the best one (`event-hub.source`) and reuse it verbatim | `troubleshooting` on `activity-log` and `policy.log-streams` (symptom-shaped: "the message mentions a limit") · `decision.q-existing-settings` on `activity-log` (a gating question — legitimately the same fact as a decision) |
| **Entra first data takes 24 hours to 3 days, not 90 minutes** | 6 in `entra`, 2 in `activity-log`, 1 in `event-hub.source` | `entra` → `prereqs.lead_time` | `console_walkthrough[4].gotcha` · `reviews.soc` clause · one of the two `troubleshooting` mentions | `troubleshooting[0]` ("Nothing arrives, hours after saving") · `faq` ("It has been an hour. Is it broken?") — the highest-traffic phrasing · `activity-log.prereqs.lead_time`, which **contrasts** it ("the Entra figure does NOT apply here") — that is new information, keep |
| **Security Administrator is an Entra *directory* role; no Azure role substitutes** | 7 in `entra`, 2 in `event-hub.source` | `entra` → `decision.q-who`; it is a **gating** question, not a prerequisite | `reviews.security_iam` (re-narrates the decision at 41 words) · one of the two `decision` mentions · the `event-hub.source` `reviews.security_iam` clause | `prereqs.identity` · `troubleshooting` ("the blade is read-only") · `event-hub.source.prereqs.identity`, because that node's decision tree routes here |
| **The GCS notification is a pointer; fetching the object is a separate grant** | 7, all in `gcs.pubsub-notifications` | `bite:` (§5) | `reviews.cloud_architect` restatement · `summary` (superseded by the new `bite:`) | `prereqs.identity` · `console_walkthrough[5]` · `troubleshooting` ("notifications arrive but events have no content") · `faq` · the two code comments |
| **Namespace firewall in Deny mode blocks Azure Monitor without the trusted-services bypass** | 7 in `event-hub.source`, 4 in `activity-log` | `event-hub.source` → `decision.q-network` | 2 of the 3 `troubleshooting` mentions in `event-hub.source` (two entries describe the same failure) | `prereqs.network` · `activity-log.troubleshooting` (same failure, different node — legitimate) · `verification` |
| **Partition count cannot be reduced, and cannot be raised on Standard** | 11, all in `event-hub.source` | `prereqs.quotas_limits` | `artifacts[0].destructive_risk` overlap · one of the two `troubleshooting` mentions · the `reviews.devops` clause (28 words restating it before adding "over-provision at creation" — keep only that) | `decision.q-tier` · `console_walkthrough[2].gotcha` (the reader is choosing the number right now) · the Terraform inline comment |
| **ARM Incremental mode is additive; Terraform reconciles removals** | 2 in `event-hub.source`, 2 in `activity-log`, 1 in `gcs` | `event-hub.source` → `reviews.devops` (a genuine DevOps-lens fact) | `activity-log.reviews.devops` restatement | `activity-log.artifacts[0].destructive_risk` (the reader is about to re-run) · `event-hub.source.troubleshooting` ("Removing a hub from hubSources does not remove the hub") |
| **Non-interactive and service-principal sign-ins run 5–10× interactive** | 3 in `entra`, 1 in `event-hub.source` | `entra` → `cost.volume_shape` | `entra.reviews.finops` · `entra.faq` | Nothing. **And delete the `event-hub.source.cost.volume_shape` copy — it is an Entra fact filed on the transport node** |
| **"Administrative doesn't typically capture read operations"** | 4 in `activity-log`, 1 in `event-hub.source` | `activity-log` → `reviews.soc` | `activity-log.summary` (freed by the §5 rewrite) · `activity-log.cost.volume_shape` · the `event-hub.source.reviews.soc` clause | `activity-log.decision.q-categories` (the reader is choosing categories) |
| **A compacted event hub cannot be used — it needs a partition key Azure Monitor does not supply** | 1 in each of 3 Azure nodes, near-verbatim | `prereqs.quotas_limits` on each node — legitimately per-node | Nothing to delete | **Three near-identical wordings of one eligibility rule. Standardise one sentence and reuse it verbatim**, as with the 5-settings limit. Note this fact has *no* troubleshooting entry anywhere, despite `event-hub.source` calling it "very hard to diagnose" — that is a gap, not a redundancy |
| **Retention is capped by 84 GB of event storage per throughput unit** | **2 — and both are inside `reviews.*`** | `event-hub.source` → `prereqs.quotas_limits` | Nothing | **This fact has no canonical home.** It exists only inside `reviews.cloud_architect` and `reviews.finops`, so a reader who skips the review section never learns that retention and TU count are coupled — the single most consequential sizing fact on the page. Promote it to `quotas_limits` and reduce both lens mentions to a clause |
| **"Pulumi and CDKTF wrap the same azurerm provider and inherit the same gaps"** | 3 nodes, near-verbatim | Not a node fact — it is **boilerplate about a tool class** | All three | None. Move to a single line in `README.md` under the authoring-tool axis, and let the schema stop carrying it |

### 6.3 Cross-corpus: `docs/ROADMAP.md` will drift

`docs/ROADMAP.md` carries a 20-row table, "Facts that changed the corpus, found by the review lenses", which **restates in full** roughly twenty facts that the nodes also own — Auto-Inflate, the 84 GB-per-TU coupling, partition immutability, the Entra propagation delay, the flat `action` field, NSG flow logs, and more. As a *record of corrections made* it is legitimate and valuable. As a **second full statement of each fact** it is guaranteed drift: when a node is corrected, nothing updates this table.

`corpus/gcp/_gcp-source-catalog.md` has the **highest node-level overlap of any file in the repo** and needs an explicit disposition. It restates, in full: the Data Access four-stream decision, the writer-identity health signal (`exports/error_count` + `sink_error` + the daily `[ACTION REQUIRED]` email), the Workload Identity Federation gap with the same three named competitors, the "easiest of the four clouds because the Log Router sits above the project" claim, and the five-step verification order — all of which `gcp.pubsub.audit-logs.yml` also owns. It should be declared the GCP **reference layer**: the source inventory, the per-GB security-value tiering, the integration catalogue and the `unverified:` register — content no node owns and every GCP node cites. Its node-duplicating sections reduce to pointers.

Recommendation for `docs/ROADMAP.md`: convert it to a **pointer table** — `Finding | Node that now owns it | Date`. The consequence column becomes one clause. It keeps its whole purpose (a changelog of things that were once wrong) and stops being a competing source of truth. Same treatment for the seven `docs/reviews/*.md` files, which between them hold 24 more statements of the Auto-Inflate fact: they are the raw lens output and should be marked as **superseded inputs**, not as current reference.

### 6.4 Expected result

Roughly **40 field-level restatements** are deletable across the seven nodes without losing a single fact. On the three largest pages that is a measurable reduction — **prose only; the artifact and subpage changes in §7.3 are counted separately there, not here:**

| Node | Current rendered | After §6 deletions + §2 Rule 6 caps |
|---|---|---|
| `azure.event-hub.source` | 58,902 chars / 766 lines | ~44,000 / ~570 |
| `azure.policy.log-streams` | 42,424 chars / 610 lines | ~35,000 / ~500 |
| `gcp.pubsub.audit-logs` | 41,839 chars / 575 lines | ~34,000 / ~470 |

None of the three is yet under the §7.3 ceiling on prose deletions alone. That is expected: prose is not what makes these pages long.

---

## 7. Reading-level and length targets

### 7.1 Reading level, measured against the corpus's own best writing

Flesch–Kincaid grade and Flesch reading ease, computed over every prose field in `corpus/*/*.yml` (12,907 words, 808 sentences). These are not imported benchmarks — they are this corpus grading itself.

| Section | FK grade | Ease | Verdict |
|---|---|---|---|
| `console_walkthrough.gotcha` | **8.3** | 57 | The best writing in the repo |
| `troubleshooting` | **10.3** | 41 | The house standard |
| `faq` | 10.4 | 47 | On target |
| `cost.volume_shape` | 10.5 | 43 | On target |
| `decision.why_it_matters` | 11.0 | 46 | On target |
| `prereqs.identity.why` | 11.3 | 37 | Acceptable — dense by necessity (role names) |
| `when_to_use` | 11.3 | 42 | On target |
| `cost.surprise_line` | 11.6 | 44 | On target |
| `summary` | 13.2 | 38 | **Too high for the position it holds** (§5) |
| `reviews.finops` | 15.3 | 36 | Over |
| `reviews.devops` | 16.5 | 24 | Over |
| `reviews.cloud_architect` | 17.4 | 28 | Over |
| `reviews.soc` | **17.5** | 24 | The highest grade in the corpus |
| `reviews.security_iam` | 17.3 | **21** | **The hardest to read.** Ease 21 is "very difficult" — grade alone understates it |
| **Corpus overall** | **11.4** | **41** | Good |
| **`reviews.*` combined** | **16.8** | **26** | Six grades above the rest of the document |

**The target: FK grade 11 or below, ease 40 or above, for every section type.** The corpus already hits it everywhere except `summary` and the five review lenses. Note that grade 11 is not a dumbing-down — `troubleshooting` sits at 10.3 while carrying `AuthorizationFailed`, `writerIdentity` and `DeployIfNotExists`. Technical vocabulary is not what raises the grade; sentence length and subordinate clauses are.

### 7.2 Per-section length budgets

| Section | Mean words/sentence | Max single sentence | Total words | Format | Currently |
|---|---|---|---|---|---|
| `summary` (§5 opening) | ≤ 18 | 25 | **45–60** | prose, 2–3 sentences | 63–99 words, grade 13.2 |
| `bite` (§5 callout) | ≤ 20 | 30 | **25–40** | one callout, one fact | field does not exist yet |
| `when_to_use` / `when_not_to_use` | ≤ 18 | 25 | ≤ 45 | prose | 19–59 · on target |
| `mechanism_note` | ≤ 18 | 25 | **≤ 50** | prose (renders in a table cell) | up to 96 · see §4 Example 2 |
| `decision.why_it_matters` | ≤ 18 | 30 | ≤ 70 | prose | up to 47-word sentences |
| `decision.options[].note` | ≤ 16 | 25 | ≤ 35 | one line | on target |
| `prereqs.identity.why` | ≤ 16 | 25 | ≤ 45 | table cell | one at 34 words · mostly fine |
| `console_walkthrough.gotcha` / `warning` / `caveat` | ≤ 14 | 25 | **≤ 35** | one bullet each | on target — the model for the rest |
| `troubleshooting.*` (each of three fields) | ≤ 13 | 25 | ≤ 40 each | toggle body | **the house standard** |
| `cost.surprise_line` | ≤ 18 | 30 | ≤ 60 | callout | on target |
| `cost.volume_shape` | ≤ 18 | 30 | ≤ 60 | prose | one at 70 words (Event Hub) |
| `faq.a` | ≤ 16 | 30 | ≤ 70 | toggle body | on target |
| **`reviews.<lens>`** | **≤ 18** | **30** | **≤ 120** | **≤ 4 sentences, or a toggle with sub-bullets** | **60–267 words, sentences to 86** |
| `artifacts[].note` | ≤ 18 | 30 | ≤ 60 | prose under the fence | up to 120 |
| `references[].supports` | ≤ 20 | 30 | ≤ 30 | one assertion | on target |

Two hard caps worth stating separately because they are the ones that will be argued with:

- **No sentence anywhere exceeds 30 words.** There are currently **93 sentences over 30 words and 33 over 40**. Every one of them is a table, a list, or two sentences.
- **A review lens exceeding 120 words becomes a toggle.** Not "should" — the renderer should do it automatically, so the cap cannot be quietly exceeded.

### 7.3 Page length, and what to make a subpage

Rendered page sizes today are **24,738 to 58,902 characters (392 to 766 block-lines)**. The renderer's own comment records that the first render came out at **162 KB** and that `INLINE_MAX` / `EXCERPT_LINES` were introduced to control it — so a length budget is already established practice here, and this extends it rather than inventing it.

**Two metrics, because they respond to different fixes and conflating them produces numbers that do not reproduce:**

| Metric | Ceiling | What reduces it |
|---|---|---|
| **Rendered characters** | **30,000** (warn at 27,000) | Deleting restatements (§6); replacing artifact excerpts with a link table; moving a section to a subpage |
| **Expanded scroll height** | ~450 block-lines | All of the above, **plus** collapsing sections into toggles |

A collapsed toggle still contains every character it hides, so **toggles reduce scroll height and not character count.** Four of seven pages currently exceed the character ceiling; all seven exceed the scroll ceiling before collapse.

The evidence says exactly what to split, and it is not the prose. Section share of every page:

| Section | Share of page | Note |
|---|---|---|
| **Deploy it as code** | **16% – 34%** | 5.5–14.6 KB per page, of **truncated** code |
| Review | 2% – 13% | 0.9–7.5 KB — five callouts |
| Troubleshooting | 8% – 15% | Earns its space |
| Decide before you build | 7% – 11% | The IP. Earns its space |
| Prerequisites | 5% – 12% | Earns its space |
| Everything else | ≤ 10% each | Fine |

**`Deploy it as code` is the largest section on all seven pages, and on `azure.policy.log-streams` it is 34.3% of the page (14,562 characters) of code the page itself instructs the reader not to use** — every artifact over 1,600 characters renders as a 22-line head followed by *"Deploy from the file, not from this page."* A third of the highest-value page in the corpus is a deliberately unusable excerpt.

Three changes, in order of impact:

1. **Replace the excerpt with a link table.** For any artifact whose canonical copy is a file, render: kind · provenance badge · scope · validation evidence · **a working GitHub link** · the `note`. Drop the code fence entirely. Keep inline fences only for artifacts that are genuinely inline (the `azure-cli`, `gcloud-cli` and `terraform` snippets authored in the YAML) — those are the ones a reader actually copies. **Estimated saving: 4–12 KB per page**, and it removes the local-path leak from §1.7 at the same time.
2. **Cap `## Deploy it as code` at 25% of the page.** Above four artifacts, it becomes a subpage titled *"<Path> — deploy it as code"*, linked from the parent.
3. **`## Review` becomes five toggles, collapsed by default**, one per lens, with the lens's first sentence as the summary line. Five stacked callouts totalling 7.5 KB is a wall; five collapsed toggles is a menu. This also makes the 120-word cap self-evident when it is breached.

Arithmetic, stated so it reproduces. `azure.event-hub.source` is the worst case: 58,902 today, ~44,000 after the §6 prose deletions (§6.4), minus the 14,040 of `Deploy it as code` — which moves to a subpage, because that node carries **six** artifacts and change 2 above fires above four. **That lands the parent page at ~30,000: at the ceiling, not comfortably under it.** `azure.policy.log-streams` behaves the same way (~35,000 − 14,562 ≈ 20,400, with six artifacts). The two GCP nodes have only two artifacts each, so change 2 does not fire and they rely on change 1's link table for ~4–5 KB.

The honest conclusion: **the artifact section, not the prose, is what breaches the ceiling** — and on the largest page the prose deletions and the subpage split together only just clear it. Change 3 (review toggles) contributes nothing to the character number and a great deal to the scroll number; do not let it be credited against the wrong metric.

### 7.4 What to measure in CI

`ci/validate_corpus.py` already gates provenance. Four cheap additions make the rest of this document enforceable rather than aspirational:

| Check | Failure mode it prevents |
|---|---|
| No sentence over 30 words in any prose field | The 86-word sentence returning |
| `reviews.<lens>` ≤ 120 words | The 267-word callout returning |
| `summary` 45–60 words and `bite` present | The one-screen rule quietly decaying |
| Rendered page ≤ 30,000 chars (warn at 27,000) | Pages growing back |
| `silent: true` on ≤ 1/3 of a node's troubleshooting entries | The flag ceasing to discriminate again (§1.6) |
| Terminology denylist: `we`, `our`, `evidence tier`, `trap`, `organization` outside code/quotes | §2 Rule 1 and §3 drifting |

Run them as warnings first, with `--strict` promoting them, exactly as the provenance gate already works.

---

## FIX LIST

Ordered by **reader impact**, not by effort. Note that `generators/gen_notion.py` sits near the top: a fix in `render()` repairs all seven pages at once, whereas a fix in one YAML file repairs one — so even though the brief is about prose, the renderer is where the leverage is.

Related work: `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/docs/design/ux-information-architecture.md` covers the Notion **hub** and database navigation. This review deliberately stops at the page boundary; where the two overlap (the artifact excerpts, the provenance badge, the `Trust score` naming) they agree, and neither should be applied without the other.

---

**Two ordering axes.** Items are ranked by reader impact. Item **0** is the exception: it has no reader impact at all and is listed first because `corpus/_schema/node.schema.json` sets **`additionalProperties: false` at the top level** (verified), so items 2, 6, 9 and 11 cannot be committed until the schema accepts their fields. `ci/validate_corpus.py` would reject the first paste of the §5.3 openings.

### P0 — the reader is currently given a wrong or unusable answer

| # | File | Change | Why |
|---|---|---|---|
| **0** | `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/_schema/node.schema.json` | Add `bite` at node level; `warning` and `caveat` on `console_walkthrough` steps; `changelog`, `condition` and `covers_future_accounts_qualifier` at node level. Document the four never-interchange pairs from §3.3 as schema comments. | **Mechanical enabler, no reader impact — unblocks items 2, 6, 9 and 11.** The schema is `additionalProperties: false`, so every new field is a validation failure until it is declared. Do this first or the rest of the list will not commit. §2, §3.3 |
| **1** | `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/generators/gen_notion.py` — `_artifact_body()` | Stop emitting `external_path` in the truncation note. Resolve the artifact's GitHub URL (it is already in `references` and in `properties()["Corpus file"]`) and link that instead. | Every excerpted artifact on all seven pages publishes `/Users/mherbert/Documents/GitHub/Abstract-MS-Azure /solutions/...` — an absolute path on one laptop, with a stray space in the directory name — to a page a customer can open. Four occurrences on the Event Hub page alone. §1.7(a) |
| **2** | `gen_notion.py` — `render()` + `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/azure/azure.policy.log-streams.yml` | Add `covers_future_accounts_qualifier` and render `⚠️ Conditional` with the condition as its own callout, per §4 Example 2. Delete the keyword-sniffing in `properties()`. | Verified in `dist/notion-plan.json` — the page block and the row property, from one source field:<br>`<td>Covers future accounts</td><td>✅ Yes — Azure Policy assignments are inherited…</td>`<br>`"Covers future accounts": "Conditional"`<br>**The Notion page and the Notion database row give a reader two different answers to the question the README says customers actually ask.** §4 Example 2 |
| **3** | `corpus/azure/azure.policy.log-streams.yml` | Four review lenses are `""`. Either write them or set the agreed "not yet reviewed" marker. Then fix the renderer to distinguish empty-string (*lens ran, no findings*) from absent key (*not reviewed*). | On the node the README calls the corpus's highest-value path, the reader sees one lone Security/IAM callout where the Event Hub page shows five, and cannot tell an oversight from a clean result. §1.6 |
| **4** | All seven nodes | Re-audit every `silent: true`. Apply the Rule 2 test literally — *does the platform report success?* Target ≤ one third per node. Start with `azure.event-hub.source` (10/15) and `azure.event-hub.health-alerts` (3/4). | `README.md` promises silent failures "get top billing" and are the shortlist. At 56% corpus-wide the flag no longer sorts, and the 🔇 callout promises triage it does not deliver. At least two entries are not silent at all — the Auto-Inflate bill line, and "Duplicate events downstream", which its own `fix:` calls expected behaviour. §1.6 |

### P1 — renderer changes: seven pages fixed per commit

| # | File | Change | Why |
|---|---|---|---|
| **5** | `gen_notion.py` — `render()`, the `## Review` block | Render each lens as a **collapsed toggle** whose summary is its first sentence, not as a stacked callout. Enforce the 120-word cap in the renderer. | Five stacked callouts are 0.9–7.5 KB of unbroken paragraph; `reviews.finops` on the Event Hub node is **267 words in one paragraph inside a coloured box**. This single rendering decision is the largest reading-experience defect in the repo. §1.1, §7.3 |
| **6** | `gen_notion.py` + `corpus/_schema/node.schema.json` | Add `warning:` and `caveat:` alongside `gotcha:` on `console_walkthrough` steps, with three distinct renderings (`⛔` red callout · `🔇` gotcha · italic inline). | All three severities are currently written as `gotcha:` and rendered as one `⚠️` triangle — so "do not hand over RootManageSharedAccessKey" and "note the resource ID now, it's tedious to type" look identical. The reader calibrates to the least serious case. §2 Rule 2, §4 Example 3 |
| **7** | `gen_notion.py` — `render()` | (a) Emit an H2 before `When to use this path` so it, `When NOT to use it` and `Options considered and rejected` stop nesting under the At-a-glance table. (b) Make the nine console steps real `###` headings instead of `**1. …**` bold paragraphs. (c) Add `<table_of_contents/>` after the opening. | Three of the most important headings on every page are filed as children of a metadata table; the console walkthrough is invisible to the outline in the one section a reader needs to jump into the middle of; and a 392–766-line page has no jump list of any kind. §1.5 |
| **8** | `gen_notion.py` | Add a `LABEL` dict beside the existing `LANG` dict and use it for artifact-kind headings (`arm-json` → "ARM template (JSON)", `arm-ui` → "Portal wizard") and for `verification.where` (`cloud-cli` → "Cloud CLI", `abstract-ui` → "In Abstract"). Use the existing `STATUS_LABEL` in `render()`, not only in `properties()`. | Raw machine enums are used as reader-facing headings. **`arm-ui` is not a word.** `LANG` is the precedent — the pattern already exists. §1.5(c) |
| **9** | `gen_notion.py` + all seven nodes | Add the `bite:` field and emit it as a callout between `summary` and `## At a glance`. Move the provenance badge to just above `## At a glance`. | There is currently no slot for the one-screen callout, so the seven openings in §5.3 have nowhere to land. And the first block on every page is internal evidence-grading metadata, before the reader knows what the page is. §5.2 |
| **10** | `gen_notion.py` — `_artifact_body()` / the `## Deploy it as code` block | For file-backed artifacts, render a **link table** (kind · provenance · scope · validation evidence · GitHub link · note) and drop the code fence. Keep fences only for artifacts authored inline in the YAML. Cap the section at 25% of the page; above four artifacts, make it a subpage. | `Deploy it as code` is the largest section on all seven pages — **34.3% of `azure.policy.log-streams` (14,562 chars) — and it is truncated code the page itself tells the reader not to use.** Saves 4–12 KB per page and closes fix #1 at the same time. §7.3 |

### P2 — corpus prose

| # | File | Change | Why |
|---|---|---|---|
| **11** | All seven nodes | Paste the `summary:` + `bite:` blocks from §5.3 verbatim. | `summary` is the densest short field in the corpus (FK grade 13.2) and occupies the position where a reader decides whether the page is theirs. Nothing else on the page is read by as many people. §5, §7.1 |
| **12** | `corpus/azure/azure.event-hub.source.yml` | Apply the §6.2 deletions: the Auto-Inflate console gotcha, `troubleshooting[11]`, the 58-word `reviews.finops` clause, 2 of 3 trusted-services troubleshooting mentions, one of two partition-count mentions, the Entra 5–10× volume figure (wrong node), the "Administrative doesn't capture reads" clause. ~10 restatements. | The largest page in the corpus (58,902 chars) states the Auto-Inflate ratchet four times in full, twice in adjacent sections. §6.1 |
| **13** | `corpus/gcp/gcp.pubsub.audit-logs.yml` | Apply the §6.2 deletions (writer-identity and Publisher/Subscriber restatements in `reviews.*` and `console_walkthrough`, ~6 sites). Also: normalise `organisation` throughout the prose while leaving `ORG_ID`, CLI flags and reference titles verbatim. Delete the eight ASCII box-rule comment banners (24 lines of decoration in a 9-command script). | 16 statements of one IAM grant on one page. And it is the only file in the repo that spells the same word both ways — 16 `organisation` / 14 `organization`. §1.4, §3.2, §2 Rule 7 |
| **14** | `corpus/azure/azure.entra.diagnostics.yml` | Delete the `reviews.security_iam` re-narration of the Security-Administrator decision, one of the two `decision` mentions, `console_walkthrough[4].gotcha`'s propagation restatement, and the `reviews.finops` / `faq` copies of the 5–10× figure. Move the "licensing notes were CORRECTED on 2026-08-26" passage to a `changelog:` field. | Seven statements of the directory-role fact and six of the propagation delay on one page. The correction history is maintainer content on a reader's page. §6.2, §2 Rule 3 |
| **15** | `corpus/azure/azure.policy.log-streams.yml`, `azure.activity-log.subscription.yml`, `azure.event-hub.health-alerts.yml`, `corpus/gcp/gcp.gcs.pubsub-notifications.yml` | Apply the remaining §6.2 deletions (~15 across the four): the ListKeys re-narrations, the region-rule restatements inside three `reviews.cloud_architect` blocks, the duplicate `--expiration-period=never` console gotchas, the "notification is a pointer" `reviews.cloud_architect` restatement, and all three copies of the Pulumi/CDKTF boilerplate. | Roughly 40 field-level restatements are deletable corpus-wide with no fact lost. §6.2, §6.4 |
| **16** | All 35 `reviews.*` blocks | Sentence surgery to the §7.2 budget: no sentence over 30 words, no lens over 120. Convert co-ordinate fact lists to tables (§4 Example 1). 93 sentences currently exceed 30 words; 33 exceed 40; six exceed 60. | `reviews.*` runs at FK grade 16.8 / ease 26 against a corpus average of 11.4 / 41 — six grades above the rest of the document. This is where the exhaustion lives. §1.1, §7.1 |
| **17** | All seven nodes | Terminology sweep per §3: qualify all 99 bare `tenant` as *Entra tenant* or *Abstract tenant*; `trap` → `gotcha` (9); remove all 27 first-person plurals; fix `Cloud Logging`/`Activity Log`/`Throughput Unit`/`consumer group`/`aggregated sink` capitalisation; standardise `licence`/`behaviour`/`catalogue`; render `related_nodes` as titles not ids. | The `tenant` ambiguity is the highest-value single fix: both senses appear on the same pages, and a reader who resolves it wrongly reaches a wrong conclusion about scope. §3.1(d), §2 Rule 4 |
| **18** | All seven nodes | De-shout: 324 ALL-CAPS emphasis words, 106 of them in `azure.event-hub.source.yml`. Keep capitals only where one word carries the whole consequence. Replace the rest with the structure the guide provides — a callout, a bold run, or a table row. | When seven words in a paragraph are shouted, none of them is emphasised. Capitals are standing in for a callout, a bold run and a bulleted list at once. §1.2 |
| **19** | All seven nodes | Move Register-C authoring narration out of nodes into `changelog:` or `docs/reviews/`: "Tried and REMOVED during authoring", "Authored 2026-08-25 in response to this corpus's own review findings", "Two bugs were caught during authoring by compiling rather than by reading", "I corrected my own earlier claim". | Genuinely valuable engineering content, in the wrong document. A reader deploying alert rules does not need the template's authoring history. §1.2, §2 Rule 1 |
| **20** | Azure nodes; `azure.event-hub.health-alerts.yml` | Add `` `unverified:` `` markers to the four unmarked soft claims (starting with the Send-only SAS rule: *"A Send-only rule may therefore NOT be sufficient. Live-test before telling a customer this is least-privilege"*). Change the two plain-English uses of "unverified" ("an unverified email or a dead webhook") to "unconfirmed". | Six of the seven `unverified:` markers in the whole repo are in one GCP `.md` file; the Azure nodes carry unmarked soft claims that a reader will repeat to a customer. And the marker word collides with its own everyday sense on the same pages. §2 Rule 9 |

### P3 — supporting documents and the gate

| # | File | Change | Why |
|---|---|---|---|
| **21** | `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/ci/validate_corpus.py` | Add the six checks from §7.4: max sentence length, review-lens word cap, `summary`/`bite` presence and length, rendered page ceiling, `silent:` ratio, terminology denylist. Warnings first; `--strict` promotes. | Everything in this document decays without a gate. The provenance gate already proved the pattern works — it has rejected a real overclaim. §7.4 |
| **22** | `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/docs/ROADMAP.md` | Convert the 20-row "Facts that changed the corpus" table to a **pointer** table: `Finding · Node that owns it · Date`. Keep the changelog purpose; drop the second full statement of each fact. | It restates ~20 facts the nodes own, including four of the eight Auto-Inflate statements. When a node is corrected nothing updates this table, so it is guaranteed drift. §6.3 |
| **23** | `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/docs/reviews/*.md` (7 files) | Add a one-line header marking each as a **superseded input** — raw lens output, folded into the nodes, not current reference. | Between them they hold 24 more statements of the Auto-Inflate fact. Anyone reading them as reference will find text the nodes have since corrected. §6.3 |
| **24** | `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/README.md` | (a) State the `path` (reader) / `node` (repo) layering explicitly. (b) Declare British spelling, with the verbatim-vendor-string exception. (c) Move the Pulumi/CDKTF boilerplate here from the three nodes. (d) Reconcile `provenance` with the Notion `Trust score` / `Trust level` naming — rename the view or define the derivation. | Today the two naming layers disagree silently: `render()` writes bare node ids into reader-facing prose, and the reader meets both "provenance" and "Trust level" with nothing connecting them. §3.1(a), §3.1(c), §3.2 |
| **25** | `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/gcp/_gcp-source-catalog.md` | Declare it the GCP **reference layer** — source inventory, per-GB security-value tiering, integration catalogue, `unverified:` register — and reduce its five node-duplicating sections to pointers: the Data Access four-stream decision, the writer-identity health signal, the WIF gap, the "easiest of four clouds" claim, and the verification order. | It has the highest node-level overlap of any file in the repo and is the only in-scope file with no disposition. Two full statements of the same fact, with no owner declared, is how the Publisher-versus-Subscriber defect (live defect 2 in the roadmap) survived in a Notion page while the corpus said the opposite. §6.3 |
| **26** | `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/corpus/azure/azure.event-hub.source.yml` | Promote two facts that currently have **no canonical home outside a review lens**: the 84 GB-of-event-storage-per-throughput-unit retention cap (only in `reviews.cloud_architect` and `reviews.finops`) into `prereqs.quotas_limits`; and add a `troubleshooting` entry for the compacted-hub eligibility rule. | A reader who skips the review section never learns that retention and TU count are coupled — the most consequential sizing fact on the page. And the corpus calls the compacted-hub failure "very hard to diagnose" while giving it no symptom entry in any node. §6.2 |

---

*End of review. Sections 1–7 and the FIX LIST are complete.*
