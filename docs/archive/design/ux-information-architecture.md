# Cloud Onboarding Hub — UX & Information Architecture Redesign

status: complete
author: UX/IA architect pass
date: 2026-08-26
target: Notion hub `3c8d880f-e2a2-813a-a9e0-ff8977af4a54` + database `collection://d297b868-c9ae-4bda-82bc-78555f414171`

Sections are appended as they are completed. Do not treat an absent section as a decision.

---

## 1. Diagnosis

### 1.1 The structural root cause

The hub is a **document that contains a database link**. It should be an **application shell that contains the database**. Every symptom below descends from that one inversion.

Three specific, verifiable facts drive most of the pain:

**(a) The database block is `inline="false"`.** The hub's only entry point to all seven paths is:

```
<database url="…fdf86a95…" inline="false" data-source-url="collection://d297b868-…">Cloud Onboarding Paths</database>
```

`inline="false"` renders the database **as a sub-page link, not as an interactive view**. The three board views that were carefully built (`By cloud`, `Covers future accounts`, `Trust level — read this before quoting`) are therefore invisible from the hub. A reader has to click through to a separate database page and then know to switch views. This single attribute is a large share of "no navigation" — the views exist and nobody can see them. The section header even promises "Filtered views below" and there are none.

**(b) The seven path pages are database rows, not subpages.** Their ancestor path is `page → data-source → database → hub`. That is architecturally correct and must not change — but it means the hub can never grow a subpage tree of paths, and Notion renders no sidebar children under the hub. **The hub looks like a leaf node in the sidebar.** For a Notion user, "no subpages" is literally what they see, and it is a consequence of the (right) decision to make paths rows.

**(c) The page is one linear scroll with no `<table_of_contents/>`, no `<tabs>`, and no in-page anchors.** Eight H2 sections, four of them about how the corpus works rather than about clouds. There is no jump list of any kind. On a laptop the "Every path, as a database" section — the only actual entry point to content — sits below roughly four screenfuls of preamble.

### 1.2 The hub spends its most valuable real estate on the wrong audience

Measured by vertical position, the hub's priorities are:

| Position | Content | Who needs it |
|---|---|---|
| Screen 1 | Hero image + mission callout | Nobody, operationally |
| Screen 1–2 | "Start here" — 4 cloud callouts | SE ✅ — but they are **plain callouts, not links**. They describe the clouds and go nowhere |
| Screen 2 | "One thing worth knowing about each cloud" table | SE ✅ genuinely good content |
| Screen 3 | "How to read a path page" — provenance tiers + silent failures | Abstract engineers; a customer does not care how we grade our own evidence before they know what to deploy |
| Screen 3–4 | Org-scope pattern + mermaid | SE ✅ answers the top customer question |
| Screen 4 | The database (as a dead link) | **Everyone. This is the product.** |
| Screen 5–8 | **The Registry** — cross-session contract, Model Forge collision, rate limits, formula gotchas | Abstract engineers only, and really only Claude sessions |

**Roughly half the hub by length is meta-documentation about the documentation pipeline.** The Model Forge collision, the `join()` formula type error, the ~3 req/s rate limit and "never delete the registry" are all real and worth recording — but they are *contributor* concerns published on the *reader's* front door. If this ever faces a prospect, it advertises that we have two conflicting pages about our own data model.

### 1.3 Per audience

**Audience 1 — Abstract SE on a live customer call (needs an answer in <30 seconds).**

- *"Can you cover all our accounts?"* — Answerable, and answered well, but only by reading a 4-row table plus a mermaid diagram plus a fine-print callout. That is a 90-second read, not a 10-second glance. The `Covers future accounts` property and its dedicated board view are the right instrument and are **not surfaced on the hub at all**.
- *"What does this cost?"* — **Unanswerable from the hub.** There is no cost content above the database, and the `Surprise cost line` property (which is the single best sentence in the whole corpus per path) is invisible until you open a row. On a call this loses.
- *"What do I click?"* — There is nothing to click. Four cloud callouts that look like buttons are inert text. This is the exact complaint: *"no tabs or buttons or menus or links."* The callouts have the visual affordance of navigation and none of the behaviour, which is worse than no affordance at all.
- No page-level search, no "start here for a customer who has X" entry, and no way to filter by what the customer actually said ("we're all-in on GCP and we have 40 projects").

**Audience 2 — Customer cloud/DevOps engineer handed a task.**

- Cannot get to their task without traversing content that is not for them. The hub has no per-cloud landing surface; a GCP engineer must scroll past Azure, AWS and OCI facts, past the provenance-tier explainer, past the Registry, to reach a database link that lands them in an unfiltered table of seven rows spanning four clouds.
- **The permissions question — the thing the README correctly calls "the IP" — is buried.** Each path page has an excellent "Prerequisites — and the scope they are needed at" table naming *which human holds each right*. It is behind three navigations (hub → database → row → scroll to mid-page). It should be one of the first things a customer engineer sees, because it is the thing they must forward to somebody else before they can start.
- **The artifacts they need are excerpts.** `gen_notion.py::_excerpt()` truncates any artifact over 4 KB. So the Notion copy of the very template they came for is deliberately incomplete, and the `Corpus file` property that points at the real thing in GitHub is a row property they will likely never see. Nothing on the page tells them "the canonical template is not here."
- No prerequisites checklist they can actually tick. Everything is prose in tables; there is not one `- [ ]` to-do block in the corpus renderer.

**Audience 3 — Abstract engineer extending the corpus.**

Best-served audience, but by accident: the Registry they need is glued to the bottom of the customer-facing hub instead of living in a contributor surface. There is no link from the hub to `gen_notion.py`, to the schema, to `validate_corpus.py`, or to the review lenses in `docs/reviews/`. The "how to add a node" procedure exists in `README.md` and is not in Notion at all — so the audience that most needs Notion to point at the repo gets a Notion page that points at nothing.

**Audience 4 — Prospective customer.**

Currently unshippable, and not because of polish. It exposes: our internal provenance grading (including that most GCP content is `schema-reviewed`, i.e. never executed), our unresolved Model Forge duplication, a `Gap`/`Workaround` status vocabulary, an OCI section that says "nothing built yet", and instructions addressed to Claude sessions. Every one of those is correct internally and disqualifying externally. **There is no separation between the internal and external view**, and no `Audience` property on the database to create one.

### 1.4 What is genuinely good and must survive the redesign

Being critical is only useful if it is calibrated. These are strong and the redesign must not lose them:

- The **"one thing worth knowing about each cloud"** table is the best 30-second asset in the corpus. It belongs *higher*, and each row belongs *linked* to its cloud.
- The **org-scope mermaid** answers the most-asked customer question with one picture. Keep it, above the fold.
- **Silent failures ranked first** is a genuinely differentiated editorial decision. Keep the doctrine; surface the *count* (`Silent failures` is already a numeric property) rather than the essay.
- The **provenance tier system** is the credibility backbone. It should render as a per-row badge, not as an explainer paragraph on the front door.
- The **database schema is excellent** — 18 properties + 4 formulas, including `Covers future accounts`, `Surprise cost line`, `Decisions`, `Silent failures`, `Trust score`, `Ready to quote`, `Risk flags`. **Nearly all of the navigation this hub needs already exists as data and is simply not being rendered.** The fix is overwhelmingly a presentation fix, not a content fix.

---

## 2. Platform findings — verified live, 2026-08-26

These were tested against the real workspace on scratch page `3c8d880f-e2a2-81e0-8f70-f74175e98efe` (a child of the hub — **archive it**, see BUILD ORDER step 0). They change the build recipe, so they are stated before the design that depends on them.

| # | Finding | Evidence |
|---|---|---|
| **F1** | **You cannot author a *new* linked database view in page markdown.** A `<database>` tag carrying `data-source-url` but **no `url` attribute** is **rejected** with `validation_error: Data source not found` — both the bare form and the `{{…}}` compressed form. **The discriminator is the missing `url`, not the tool:** a tag whose `url` points at an existing database or an existing linked-view block resolves fine and can be rewritten freely (see F3). | Two failed `create-pages` calls, request ids `361195f7…` and `6e1d2ea2…`; contrast with the successful `update-page` in F3, whose tag carried both `url` and `data-source-url` |
| **F2** | **`notion-create-view` with `parent_page_id` is the only MCP path to a linked view**, and it **appends the block at the end of the page** — you cannot choose the position. | `create-view` returned `view://3c8d880f-e2a2-8123-a44b-000c3ebf3013`; a subsequent fetch showed the block last on the page, after the "End marker" paragraph |
| **F3** | **A created linked view CAN then be moved anywhere, including inside a `<tab>`, via `update-page`/`update_content`** — by relocating the emitted `<database url="<block-id>" inline="true" data-source-url="collection://…">` tag. **Its filter, sort and visible-column set all survive the move.** | Moved into the Azure tab; re-fetch of the block showed `advancedFilter` `Cloud = Azure`, `sorts` `Path ascending`, `displayProperties` intact, and an ancestor path of `tab "Azure" → tabs container → page` |
| **F4** | **So the build recipe for every filtered view on this hub is three MCP calls, in this order:** `create-view(parent_page_id=…, configure="FILTER …")` → `fetch` the page to read back the block id → `update-page` to move the tag into its tab or column. **Never author the tag from scratch** — F1 means an invented `<database>` tag fails, and a tag whose `url` is a *database* rather than a *linked-view block* would MOVE the source database. | Composite of F1–F3 |
| **F5** | **Tabs render, and nested toggles nest inside them.** A `<details>` inside a `<details>` inside a `<tab>` round-tripped correctly. Tabs are internally implemented as pages (the tab appears as `parent-page` in a child's ancestor path), which is why they can host a linked view at all. | Scratch page fetch |
| **F6** | **Synced blocks created from markdown return their URL on read-back**, so the create-then-reference pattern works: create once with no `url`, fetch to obtain `https://…#f3e6eb33c70a4a70bca0a7dfd0084db8`, then use `<synced_block_reference url="…">` everywhere else. | Scratch page fetch |
| **F7** | **`chart` views ARE creatable over MCP** — `create-view(type="chart", configure='GROUP BY "Cloud"; CHART donut AGGREGATE count COLOR colorful')` succeeded and returned a fully-formed `chartConfig`. This **contradicts** the line in `CROSS-SESSION-CONTRACT.md` that chart/dashboard layouts are browser-only. | Positive control: `view://3c8d880f-e2a2-81a3-8325-000c3a40e6c1`, a donut chart grouped by `Cloud` |
| **F7b** | *Documented but NOT verified:* the DSL also lists `dashboard`, `map`, `timeline`, `calendar` and `FORM` directives. **None of these was tested.** `dashboard` in particular should not be assumed from F7 — a chart is one block, a dashboard is a layout. And a `FORM` view still needs browser work to be *shared*, whatever the DSL accepts. | Spec text only — treat as unverified |

**Consequence for the design:** tabs-with-filtered-views is buildable over MCP today, so the navigation model below does not need a browser fallback for its core. It does need one for buttons, and that is named where it applies.

---

## 3. Full information architecture

### 3.1 The principle

**The hub is a launchpad, not a document.** Its job is to get four different people to four different places without any of them reading the other three's content. Everything that is *about* the corpus moves off the front door; everything that is *an answer* moves onto it.

Three rules follow:

1. **Answers live in properties, not prose.** Nearly every question the SE gets asked is already a column on the database (`Covers future accounts`, `Surprise cost line`, `Silent failures`, `Scopes`, `Provenance`, `Trust score`). The redesign renders columns; it barely writes new content.
2. **Path pages stay database rows.** They are already `page → data-source → database → hub`. A `<page>` tag with an existing URL **MOVES** that page — using one here would rip all seven rows out of the database and orphan the `nodes` map in `generators/notion-registry.json`. **Never propose a subpage tree of paths.** Per-cloud grouping is therefore *always* a filtered linked view, plus `<mention-page>` for inline references.
3. **The tree is asymmetric on purpose.** `corpus/aws/` and `corpus/oci/` are empty. Azure has 5 nodes, GCP has 2. AWS is explicitly *cite-don't-rebuild* against the pre-existing AWS Log Ingestion hub and its Scenario Library (`collection://76e6db8b-3bf8-4483-b0f4-7028f7721d99`). OCI is gated by `ROADMAP.md` §6 as the highest fabrication-risk area. **Four symmetric cloud hubs would be four lies, two of them empty.** So: Azure and GCP get real hubs, AWS gets a *bridge*, OCI gets one honest gap page.

### 3.2 Depth versus breadth

**Breadth, hard.** Two levels below the hub, never three.

The justification is audience behaviour, not taste. None of the four audiences *browses* — every one of them arrives with an axis already chosen. The SE arrives with a customer's sentence ("we're all GCP, 40 projects"). The customer engineer arrives with a ticket. The Abstract engineer arrives with a node id. Browsing structures reward exploration; these people need **arrival**. Depth is a tax on arrival.

The ≤2-click budget spends as: **click 1 = which surface, click 2 = which row.** That leaves nothing for an intermediate category page, so there must not be one. Where a category would be useful (e.g. "Azure, at management-group scope") it is expressed as a *filter on a view already visible*, which costs zero clicks.

The corollary is that the hub must be **wide** — 7 tabs and ~10 sibling subpages is correct here, not sprawl, because tab switching is free and the sidebar renders siblings flat.

### 3.3 The page tree

```mermaid
flowchart TD
    HUB["☁️ Cloud Onboarding — HUB<br/>launchpad · 7 in-page tabs"]

    subgraph T["In-page tabs — zero clicks to switch"]
        T1["① Start here<br/>30-second answers"]
        T2["② Azure · 5 paths"]
        T3["③ Google Cloud · 2 paths"]
        T4["④ AWS · bridge"]
        T5["⑤ OCI · gap"]
        T6["⑥ Cost + scale"]
        T7["⑦ Silent failures"]
    end

    HUB --> T1
    HUB --> T2
    HUB --> T3
    HUB --> T4
    HUB --> T5
    HUB --> T6
    HUB --> T7

    DB[("Cloud Onboarding Paths<br/>1 database · 7 rows · 18 props · 4 formulas")]
    T2 -.->|"each tab holds a filtered<br/>linked view of the ONE database"| DB
    T3 -.-> DB
    T6 -.-> DB
    T7 -.-> DB

    DB --> R1["Path page — Azure Event Hub source"]
    DB --> R2["Path page — Azure Policy log-streams"]
    DB --> R3["Path page — 5 more rows"]

    HUB --> S1["🧭 Find your path<br/>guided decision flow"]
    HUB --> S2["🧰 Templates + IaC index<br/>points AT GitHub"]
    HUB --> S3["🎬 Scenarios + use cases"]
    HUB --> S4["🛠️ Contributor guide<br/>Registry moves HERE"]
    HUB --> S5["🔒 Customer-safe view<br/>external audience"]

    S1 -.->|"toggle tree ends in<br/>mention-page + filtered view"| DB
    S2 -.->|"Corpus file property<br/>is the canonical link"| GH["GitHub<br/>abstract-cloud-onboarding"]
    S3 -.->|"Cloud property added,<br/>NOT forked"| AWSLIB[("Pre-existing AWS<br/>Scenario Library")]
    T4 -.-> AWSLIB
    S4 --> CI["validate_corpus.py<br/>gen_notion.py<br/>node.schema.json"]

    NAV["📌 Synced nav block<br/>ONE source, referenced everywhere"]
    NAV -.-> S1
    NAV -.-> S2
    NAV -.-> S3
    NAV -.-> R1
    NAV -.-> R2
    NAV -.-> R3
```

*Both mermaid blocks in this document were validated with the Mermaid renderer on 2026-08-26 (`valid: true`, `diagramType: flowchart`). Note the edges deliberately target **member nodes** (`HUB --> T1`), never the subgraph id `T` — edges to a subgraph id are the least portable construct in flowchart and render inconsistently across versions. Keep it that way when editing, and re-validate before pasting into Notion.*

### 3.4 Where each thing sits, and why

| Surface | Type | Contains | Why here |
|---|---|---|---|
| **Hub** | page | 7 tabs + the synced nav block source + the database | The only page anyone needs to bookmark. Everything reachable in ≤2 |
| **Tab ① Start here** | tab | The 30-second answer strip, the org-scope mermaid, the "one thing per cloud" table with each row **linked** | Default tab. This is the SE's call surface |
| **Tab ② Azure / ③ GCP** | tab | Filtered linked view (`FILTER "Cloud" = "Azure"`), gallery layout, plus the 2–3 cloud-specific gotchas that are true across all its paths | Real content, real hubs. Zero-click switch between clouds |
| **Tab ④ AWS** | tab | A bridge: `<mention-database>` of the existing Scenario Library + a `FILTER "Cloud" = "AWS"` view of *this* database (currently empty, honestly labelled) | Honours cite-don't-rebuild. An empty shell pretending to be a hub is the failure mode |
| **Tab ⑤ OCI** | tab | One callout: what the path is (`oci_sch_service_connector`, `modules/sch/`), what blocks it (no cross-region connector, no `PutBucketNotification`), and what would unblock it | The gate from ROADMAP §6, made visible instead of implied |
| **Tab ⑥ Cost + scale** | tab | A view showing `Path`, `Surprise cost line`, `Scopes`, `Covers future accounts` — nothing else | Answers "what does this cost" in one glance. Today unanswerable from the hub |
| **Tab ⑦ Silent failures** | tab | A view sorted `SORT BY "Silent failures" DESC` + the three canonical examples | The corpus's differentiated editorial position, as data |
| **🧭 Find your path** | subpage | The guided flow (section 6) | Too tall for a tab; it is a destination, not a glance |
| **🧰 Templates + IaC index** | subpage | A table of artifact → canonical GitHub path → provenance tier → validator command actually run. Sourced from `docs/CANONICAL-SOURCES.md` | **The single highest-value missing surface.** `gen_notion.py::_excerpt()` truncates artifacts over 4 KB, so the Notion copy is deliberately not canonical and nothing currently says so |
| **🎬 Scenarios + use cases** | subpage | Customer-shaped situations ("40 GCP projects, one SOC"), each ending in a `<mention-page>`. Bridges to the AWS Scenario Library by **adding a `Cloud` property to it** | The stakeholder asked for scenarios; they are an *entry vocabulary*, not new content |
| **🛠️ Contributor guide** | subpage | **The entire Registry section, moved.** Plus the add-a-node procedure from `README.md`, links to `node.schema.json`, `validate_corpus.py`, `gen_notion.py`, `docs/reviews/` | Removes ~40% of the hub's length and the whole Model Forge / rate-limit / formula-gotcha payload from the reader's front door |
| **🔒 Customer-safe view** | subpage | A view filtered to `Provenance IN ("deployed","planned","validated")` AND `Status IN ("GA","Preview")`, with internal columns hidden | Makes audience 4 possible at all. Needs a new `Audience` property — see BUILD ORDER |
| **The database** | database | Unchanged, 7 rows | Already good. Do not touch the schema except to *add* |
| **Path pages** | database rows | Generated by `gen_notion.py::render()` | **Not editable in Notion** — the footer says so and the next sync enforces it. All per-page change is code change (section 7) |

### 3.5 Slots deliberately left empty

Naming these prevents a future session from building a shell:

- **The interactive builder** (`ROADMAP` §7) is deferred until the corpus is worth navigating. It gets a slot in the guided-flow page and a stated mechanism (`<embed>` HTML artifact, section 6.5) — **not a page**.
- **The FAQ page** and **troubleshooting database** are deferred pending node count. Tab ⑦ is the interim rendering of the same data, and it needs no new surface.
- **A versioned Terraform module registry** is a distribution problem. The Templates index links GitHub; it does not pretend to be a registry.

---

## 4. Navigation model — how anyone reaches anything in ≤2 clicks

Four mechanisms, each with a specific job. Nothing is decorative.

### 4.1 Mechanism 1 — `<tabs>` on the hub: the menu bar (0 clicks)

**Block:** `<tabs>` with seven `<tab icon="…">` children, each tab's first indented line being its title.

Tabs are the closest thing Notion has to a button bar, and the *only* mechanism where changing what you are looking at costs **zero navigations**. That is what makes the ≤2-click promise achievable at all: if the top-level axis (which cloud / cost / failures) is a tab switch, then the entire click budget is available for reaching a row.

Verified (F5) that tabs render and that a filtered linked view can live inside one (F3). The tab titles carry emoji icons so they read as a control strip rather than headings.

**Constraint to respect:** each `<tab>`'s content is a page internally. Keep each tab to roughly one screenful — a tab that scrolls is a document again.

### 4.2 Mechanism 2 — filtered linked views: the launchpad (click 1 → click 2)

**Block:** `<database url="<linked-view-block-id>" inline="true" data-source-url="collection://d297b868-c9ae-4bda-82bc-78555f414171">`, built by the three-call recipe in **F4**, never hand-authored (**F1**).

This is the load-bearing mechanism. One database, seven rows, rendered eight different ways — and because every rendering is a *view of the same rows*, there is exactly one copy of every fact and no sync problem between surfaces.

The view set, with the exact DSL to configure each:

| Where | Type | `configure` DSL |
|---|---|---|
| Tab ① Start here | `gallery` | `FILTER "Status" != "Gap"; SORT BY "Cloud" ASC; SHOW "Path", "Cloud", "Covers future accounts", "Provenance"` |
| Tab ② Azure | `gallery` | `FILTER "Cloud" = "Azure"; SORT BY "Path" ASC; SHOW "Path", "Service", "Scopes", "Covers future accounts", "Silent failures", "Provenance"` |
| Tab ③ GCP | `gallery` | `FILTER "Cloud" = "GCP"; SORT BY "Path" ASC; SHOW "Path", "Service", "Scopes", "Covers future accounts", "Silent failures", "Provenance"` |
| Tab ④ AWS | `table` | `FILTER "Cloud" = "AWS"; SHOW "Path", "Service", "Status"` — will render empty today, and the callout above it says why |
| Tab ⑥ Cost | `table` | `SORT BY "Cloud" ASC; SHOW "Path", "Cloud", "Surprise cost line", "Scopes", "Covers future accounts"` |
| Tab ⑦ Silent failures | `table` | `SORT BY "Silent failures" DESC; SHOW "Path", "Cloud", "Silent failures", "Decisions", "Provenance"` |
| Guided-flow leaves | `table` | one per leaf, e.g. `FILTER "Covers future accounts" = "Yes"` |
| 🔒 Customer-safe | `table` | `FILTER "Provenance" IN ("deployed", "planned", "validated") AND "Status" IN ("GA", "Preview"); SHOW "Path", "Cloud", "Service", "Covers future accounts"` |

Use **`gallery`** for the cloud tabs specifically: gallery cards surface several properties per row at a glance, which is what a 30-second read needs, where a table row forces horizontal scanning. Use **`table`** where the answer *is* one column (cost, silent-failure count).

**Do not delete the three existing board views** (`By cloud`, `Covers future accounts`, `Trust level — read this before quoting`). They are recorded in `notion-registry.json` under `views` and are legitimate database-level tabs. The new views are *page-level linked views*, a different object; both can coexist.

### 4.3 Mechanism 3 — one synced nav block, referenced on every page (1 click, anywhere → anywhere)

**Blocks:** `<synced_block>` once on the hub (source), then `<synced_block_reference url="…">` on every other page.

This is the answer to "no menus." Notion's sidebar shows hierarchy, not a menu; a synced block gives every page an identical, centrally-editable nav strip. Verified in F6 that a markdown-created synced block returns a reusable URL.

Content of the nav block — five `<mention-page>` links in one line, deliberately short:

> **☁️ Hub** · 🧭 Find your path · 🧰 Templates · 🎬 Scenarios · 🛠️ Contribute

Placed as the **first block** on every subpage and every generated path page. Edit it once, it changes in eleven places.

**The load-bearing detail:** getting it onto the seven path pages is a **code change**, not a Notion edit — `gen_notion.py::render()` must emit `<synced_block_reference url="…">` as its first line, with the URL held in a module constant and recorded in `notion-registry.json` under a new `nav_synced_block` key. Hand-adding it in Notion is overwritten on the next sync.

### 4.4 Mechanism 4 — breadcrumbs and in-page anchors

- **Breadcrumbs come free and already work.** Notion renders the ancestor path natively for both subpages and database rows — the Event Hub row already resolves `page → data-source → database → hub`. Nothing to build. This is why depth is capped at two: a three-level breadcrumb on a *row* reads as four levels and stops being scannable.
- **`<table_of_contents/>`** goes on every page taller than two screens: the guided flow, the templates index, the contributor guide, and — via `render()` — every path page. Its absence today is a real part of "no links": a 400-line path page with no jump list.
- **Toggle headings** (`## Heading {toggle="true"}`) are the other half of in-page navigation. Collapsing the lower half of a path page into toggle headings turns a scroll into a menu of sections. This is the single cheapest legibility win available on the generated pages.

### 4.5 The ≤2-click proof

| Someone needs | Click 1 | Click 2 | Total |
|---|---|---|---|
| "Can you cover all our accounts?" | — (Tab ① is the default; the answer strip is above the fold) | — | **0** |
| The GCP aggregated-sink path | Tab ③ (free) → the row | — | **1** |
| "What does Azure Event Hubs cost us?" | Tab ⑥ (free) → read `Surprise cost line` in the view | — | **0–1** |
| The canonical Bicep template | 🧰 Templates | GitHub link | **2** |
| Which human grants the GCP permission | Tab ③ → the row | scroll to Prerequisites *(or click it in the row's ToC)* | **2** |
| The guided flow, from cold | 🧭 Find your path | expand Q1 | **2** |
| How to add a node | 🛠️ Contribute | — | **1** |
| Anywhere → anywhere else | the synced nav block | — | **1** |

Nothing in the tree costs three.

---

## 5. The landing page, block by block

### 5.1 What earns the scroll

**The first screenful must contain an answer, not an introduction.** Today it contains a hero image and a mission statement — 100% framing, 0% answer. The redesign puts the four things an SE gets asked on a call *above the fold*, and moves every word about how the corpus works below or off the page.

Two structural moves free the space:

1. **The hero image becomes the page cover, not a content block.** A Notion page cover renders above the title and consumes no in-page scroll; the same image as a content block costs a full screenful. Same asset (`assets/notion/gen_covers.py`, upload id `3c8d880f-e2a2-8169-a3aa-00b2aca72823`), one third the cost. **This alone reclaims the most valuable screen on the page.**
2. **The Registry moves out** to 🛠️ Contribute — removing roughly 40% of the page's length and 100% of its contributor-only content.

### 5.2 The blocks, top to bottom

Written as buildable Notion-flavored markdown. `⟦…⟧` marks a value resolved at build time.

**Page-level, no scroll cost**

- `icon`: ☁️ (unchanged)
- `cover`: the existing hero asset, **moved here from the content**

**Block 1 — the nav source. One line.**

````
<synced_block>
	**☁️ Hub** · <mention-page url="⟦find-your-path⟧">🧭 Find your path</mention-page> · <mention-page url="⟦templates⟧">🧰 Templates</mention-page> · <mention-page url="⟦scenarios⟧">🎬 Scenarios</mention-page> · <mention-page url="⟦contribute⟧">🛠️ Contribute</mention-page>
</synced_block>
````

This is the **source** block; every other page carries a `<synced_block_reference>` to it. Its URL is read back after creation (F6) and recorded in `notion-registry.json` as `nav_synced_block`.

**Block 2 — one sentence of positioning, and only one.**

````
<callout icon="🎯" color="pink_bg">
	**Every way to get cloud telemetry into Abstract — AWS, Azure, GCP, OCI — with the decision questions that make an onboarding succeed.** Templates are commodity; knowing *which question to ask before anyone opens a console*, and *which human holds the answer*, is not.
</callout>
````

Cut from two paragraphs to two sentences. The old version said the same thing twice.

**Block 3 — the tab strip. This is the whole navigation.**

````
<tabs>
	<tab icon="🚀">
		Start here
		⟦ see 5.3 ⟧
	</tab>
	<tab icon="🔵">
		Azure · 5 paths
		⟦ cloud-tab template, 5.4 ⟧
	</tab>
	<tab icon="🟢">
		Google Cloud · 2 paths
		⟦ cloud-tab template, 5.4 ⟧
	</tab>
	<tab icon="🟡">
		AWS · use the existing hub
		⟦ bridge, 5.5 ⟧
	</tab>
	<tab icon="🔴">
		Oracle Cloud · not yet
		⟦ gap page, 5.6 ⟧
	</tab>
	<tab icon="💸">
		Cost + scale
		⟦ cost view, 4.2 ⟧
	</tab>
	<tab icon="🔇">
		Silent failures
		⟦ silent-failure view, 4.2 ⟧
	</tab>
</tabs>
````

Tab ① is selected by default, so **5.3 is literally what a visitor sees.**

**Block 4 — the database itself, made visible.**

The existing block is `inline="false"`, which renders as a dead sub-page link (diagnosis 1.1a). Set it `inline="true"` so the database and its three board views are interactive on the page. It sits *below* the tabs as the "show me everything" escape hatch, not as the primary entry.

**Block 5 — a two-line footer, replacing the entire Registry section.**

````
<callout icon="🛠️" color="gray_bg">
	**Extending this?** Everything here is generated from YAML in the `abstract-cloud-onboarding` repo — read <mention-page url="⟦contribute⟧">🛠️ Contribute</mention-page> **before** creating any Notion page or database for this domain. Do not hand-edit a generated page; the next sync overwrites it silently.
</callout>
````

### 5.3 Tab ① "Start here" — the first screenful, in full

This is the SE's call surface. Four blocks, roughly one screen.

**5.3.1 The 30-second answer strip.** Four columns, each a callout, each answering one thing an SE is actually asked. Every number is already a database property — nothing new is authored.

````
<columns>
	<column ratio="25">
		<callout icon="🌍" color="green_bg">
			**"All our accounts?"**
			**Yes, in all four clouds** — bind collection to the *organizational* scope, not the account. New accounts inherit it by being born inside that scope.
			⚠️ One exception: new Azure subscriptions land in the **Tenant Root Group**, so a child-MG assignment is not automatic.
		</callout>
	</column>
	<column ratio="25">
		<callout icon="💸" color="yellow_bg">
			**"What does it cost?"**
			The infrastructure is cheap; the **surprise lines** are not. Azure Auto-Inflate scales throughput units up and **never back down** — one spike ratchets the bill permanently.
			→ **Cost + scale** tab for the surprise line on every path.
		</callout>
	</column>
	<column ratio="25">
		<callout icon="🔇" color="red_bg">
			**"How will we know it broke?"**
			Often you won't — that is the point. Event Hubs publishes **no consumer-lag metric on Standard**, so a stalled consumer looks healthy while retention expires. (`ConsumerLag` exists only in ApplicationMetricsLogs on Premium/Dedicated.)
			→ **Silent failures** tab, ranked worst first.
		</callout>
	</column>
	<column ratio="25">
		<callout icon="🔑" color="purple_bg">
			**"Who has to do it?"**
			Almost never one person. Every path names each permission, the **scope** it is needed at, and **which human holds it** — the difference between a 30-minute onboarding and a three-week thread.
			→ any path page, Prerequisites.
		</callout>
	</column>
</columns>
````

**5.3.2 The cloud picker — the four callouts, now actually clickable.** The current four are inert text with the visual affordance of buttons, which is worse than no affordance. Each becomes a real link plus the one fact that changes scoping. Keep the existing colour coding (blue/green/yellow/red matches the `Cloud` select colours, so the tabs, callouts and database badges agree).

````
<columns>
	<column ratio="25">
		<callout icon="🔵" color="blue_bg">
			**Azure** — 5 paths, complete
			**NSG and VNet flow logs cannot reach an Event Hub at all.** Azure's biggest-volume source is not on this path — do not size for it.
			<mention-page url="⟦azure.event-hub.source⟧">Start with Event Hubs →</mention-page>
		</callout>
	</column>
	<column ratio="25">
		<callout icon="🟢" color="green_bg">
			**Google Cloud** — 2 paths, core done
			**One aggregated sink carries the whole estate.** The question is never *can we get it*, only *which filter, and what it costs*.
			<mention-page url="⟦gcp.pubsub.audit-logs⟧">Start with the org sink →</mention-page>
		</callout>
	</column>
	<column ratio="25">
		<callout icon="🟡" color="yellow_bg">
			**AWS** — documented elsewhere
			**One SQS queue cannot serve multiple source types.** Collapse *one* type across accounts with an Organizations trail.
			15 scenarios already exist — **AWS** tab →
		</callout>
	</column>
	<column ratio="25">
		<callout icon="🔴" color="red_bg">
			**Oracle Cloud** — not yet
			**S3-compat has no `PutBucketNotification`**, so an S3+SQS collector can never be repointed at OCI. Kafka against OCI Streaming is the only path.
			**OCI** tab for the gate →
		</callout>
	</column>
</columns>
````

**5.3.3 The org-scope diagram.** Keep the existing mermaid unchanged — it answers the most-asked customer question in one picture and is the best asset on the page. It moves *up*, into tab ①, directly under the cloud picker.

**5.3.4 The "everything, at a glance" gallery.** One linked view, `gallery`, `FILTER "Status" != "Gap"`, grouped by `Cloud`. Ends the tab with the full inventory so nobody has to wonder whether there is more.

**Deliberately NOT in tab ①:** the provenance-tier explainer, the silent-failure doctrine essay, the "how to read a path page" section, and every word of the Registry. A visitor does not need to understand our evidence-grading scheme before they know what to deploy. The tier still shows — as a colour-coded `Provenance` badge on every gallery card, which communicates the same thing at zero cost.

### 5.4 The cloud-tab template (tabs ② and ③)

Identical structure for both, so switching clouds feels like switching a filter rather than reading a new document:

1. **One callout: the fact that changes how you scope this cloud** (already written, in the "one thing worth knowing" table — dissolve that table and distribute its four rows into the four cloud surfaces where they belong).
2. **The filtered gallery view** — the paths, as cards.
3. **One toggle: "Gotchas true across every path in this cloud"** — e.g. for Azure: the 5-diagnostic-settings-per-resource limit, the 90-minute propagation delay, Incremental mode being additive-only. Facts that are per-*cloud*, not per-path, and are currently repeated on every path page.
4. **A `<mention-page>` to the deploy-first path** — Azure has an explicit ordering (`azure.event-hub.source` first; everything else consumes its outputs). Surface that ordering here; today it is buried in a callout inside one row.

### 5.5 Tab ④ AWS — a bridge, not a shell

````
<callout icon="🔗" color="yellow_bg">
	**AWS is documented in the existing AWS Log Ingestion hub, and this corpus deliberately does not duplicate it.** A 15-scenario library is already there and is thorough.
	**What lives here instead:** only AWS paths the existing hub does not cover. That set is currently **empty**, and the view below will be empty until it isn't. That is honest, not broken.
	**If you are extending AWS:** add a `Cloud` property to the existing Scenario Library — **do not fork it.** See <mention-page url="⟦contribute⟧">🛠️ Contribute</mention-page>.
</callout>
<mention-database url="⟦aws-scenario-library⟧">AWS Scenario Library — 15 scenarios</mention-database>
````

Note `<mention-database>`, **not** `<database url=…>`: the latter would **move** the Scenario Library into this page, out of its own hub. That is the single most destructive mistake available on this build.

### 5.6 Tab ⑤ OCI — the honest gap

One callout stating the path (`oci_sch_service_connector` is a real provider resource; `oracle-quickstart/oci-observability-and-management` ships `modules/sch/` and `modules/audit-logs/`), the three blockers (no cross-region connector, cross-tenancy is CLI-only, no `PutBucketNotification` so S3+SQS can never be repointed), the one non-obvious asset (`logGroupId: "_Audit_Include_Subcompartment"`, documented only in an Oracle Learn tutorial), and the gate: **`ROADMAP.md` §6 — do not author the OCI node until it is re-grounded; it is the highest fabrication-risk area in the corpus.**

A tab that says "not yet, here is exactly what is missing, here is why we have not guessed" is a **credibility asset**. An empty tab styled like the others is a liability.

---

## 6. The guided flow — "choose your own adventure" without buttons

### 6.1 The honest constraint, stated first

**Notion buttons, database automations and forms are browser-only** — not creatable over the API or MCP (`docs/CROSS-SESSION-CONTRACT.md`, and nothing in the enhanced-markdown spec contradicts it). So a literal "click to continue" wizard is not buildable by this pipeline.

What *is* buildable is better than it sounds, because the three mechanisms that remain are each genuinely interactive:

| Mechanism | Interaction it provides | Cost |
|---|---|---|
| `<tabs>` | Switch between parallel worlds at zero navigation | Flat, not branching — a tab cannot depend on another tab |
| `<details>` nested toggles | **Progressive disclosure with real branching.** Verified: a toggle inside a toggle inside a tab round-trips (F5) | No state. The reader tracks their own path |
| Filtered linked views | The *answer set* for a branch, live from the database | One MCP three-call recipe per leaf (F4) |
| `<embed>` HTML artifact | True branching **with state** — a real wizard | A separate artifact to maintain; not editable by non-engineers |

**The design decision:** build the flow from nested toggles and filtered views, which are native, editable and always in sync with the database. Name the HTML artifact as the upgrade path, and do not build it yet.

### 6.2 The flow, as a question tree

Four questions, in this order, because it is the order that eliminates the most options soonest. Each is a `<details>`; each answer is a nested `<details>` that reveals the next question; each leaf ends in a filtered view plus a `<mention-page>`.

**The question order is the IP.** It is deliberately not "which cloud" first — the org-scope question eliminates more paths and is the one customers actually lead with.

```mermaid
flowchart TD
    Q0["🧭 Find your path"]
    Q1{"Q1 · What is the SCOPE<br/>of the ask?"}
    Q0 --> Q1

    Q1 -->|"One account or subscription"| A1["Single-scope paths<br/>FILTER Scopes CONTAINS<br/>subscription, account, project"]
    Q1 -->|"The whole estate, and<br/>future accounts too"| A2["FILTER Covers future accounts = Yes"]
    Q1 -->|"I don't know yet"| A3["→ Ask the discriminating question:<br/>WHO holds the org-scope right,<br/>and is it the same person<br/>who owns the account?"]

    A1 --> Q2
    A2 --> Q2
    A3 --> Q2

    Q2{"Q2 · Which cloud?"}
    Q2 -->|Azure| AZ["5 paths · deploy Event Hubs FIRST"]
    Q2 -->|GCP| GC["2 paths · one aggregated sink"]
    Q2 -->|AWS| AW["→ existing AWS hub, 15 scenarios"]
    Q2 -->|OCI| OC["→ gated, see the gap page"]

    AZ --> Q3
    GC --> Q3

    Q3{"Q3 · Who writes the<br/>infrastructure, and<br/>how do they ship it?"}
    Q3 -->|"Console, once"| C1["Console walkthrough section"]
    Q3 -->|"IaC in a repo"| C2["FILTER IaC CONTAINS<br/>terraform / bicep / cloudformation"]
    Q3 -->|"CI pipeline"| C3["github-actions · OIDC, no stored keys"]
    Q3 -->|"Policy at scale"| C4["azure-policy · self-healing"]

    C1 --> Q4
    C2 --> Q4
    C3 --> Q4
    C4 --> Q4

    Q4{"Q4 · How much do you<br/>need to TRUST it?"}
    Q4 -->|"Customer deployment"| T1["FILTER Provenance IN<br/>deployed, planned, validated"]
    Q4 -->|"Internal or lab"| T2["Everything, tier shown per row"]

    T1 --> OUT["Your path + the humans<br/>who must approve it"]
    T2 --> OUT
```

### 6.3 The same tree, as buildable blocks

Pattern for one branch — repeat for each:

````
<details color="blue_bg">
<summary>**Q1 · What is the scope of the ask?** — answer this before choosing a cloud</summary>
	*Why first: scope eliminates more paths than cloud does, and it is the question with a **human** attached — the one that decides whether this takes 30 minutes or three weeks.*
	<details>
	<summary>**"The whole estate — and accounts we create later"**</summary>
		**Then you are binding to the organizational scope, and there are only four shapes of that.**
		⟦ filtered view: FILTER "Covers future accounts" = "Yes" ⟧
		<callout icon="🔑" color="purple_bg">
			**Ask this now, not later:** who holds the org-scope right — `roles/logging.configWriter` at organization scope, role-assignment write at the management group, `CreateOrganizationTrail` in the payer account — and **is that the same person who owns the account?** If not, you need two humans on the call.
		</callout>
		<details>
		<summary>→ **Next: Q2, which cloud?**</summary>
			⟦ Q2's four answers nest here ⟧
		</details>
	</details>
	<details>
	<summary>**"One account, one subscription, one project"**</summary>
		⟦ filtered view: FILTER "Scopes" CONTAINS … ⟧
	</details>
	<details>
	<summary>**"I don't know yet"**</summary>
		**That is the most useful answer, and it has a fix.** ⟦ the discriminating-question checklist ⟧
	</details>
</details>
````

Three details that make this work rather than merely exist:

- **Every leaf ends in a live view, never a hand-written list.** A leaf that lists paths in prose is stale the moment a node is added; a leaf that holds `FILTER "Covers future accounts" = "Yes"` is correct forever.
- **Colour-code by depth** (`color="blue_bg"` on Q-level toggles, none on answers) so the nesting is legible when three levels are open at once.
- **Every summary line is a *question or an answer*, never a noun.** "Q1 · What is the scope of the ask?" navigates; "Scope" does not.

### 6.4 Where Notion cannot do it, and the named fallback

Stated plainly, because promising a wizard and shipping toggles is how a redesign loses trust:

| Wanted | Notion native? | Fallback |
|---|---|---|
| A **button** that advances a step | **No** — browser-only, not API-creatable | A toggle whose summary reads as an action (`→ Next: Q2, which cloud?`). Reads as a control, costs one click, no state |
| **Conditional show/hide** driven by an earlier answer | **No** | Nesting *is* the condition — Q2 only exists inside a Q1 answer. It cannot enforce order, only suggest it |
| **Remembering** the reader's answers / a "your configuration" summary | **No.** Nothing in Notion holds per-reader state | `<embed>` HTML artifact (6.5), or the existing `abstract-launchpad.pyz` which already does exactly this for AWS |
| A **form** the customer fills in that creates a row | **Browser-only.** The DSL has `FORM` directives but sharing needs the browser | A `<database>` view the customer edits directly, or the Launchpad's `handoff.json` contract |
| **Computed recommendation** from multiple inputs | **No** | Formula properties compute *per row* — `Trust score`, `Ready to quote`, `Risk flags` already do this. Push logic into formulas rather than into the flow |
| **Progress tracking** across a real onboarding | Partially | A checklist of `- [ ]` to-dos on the path page. Per-reader ticks are not shared state, but for a single engineer working one deployment that is sufficient |

### 6.5 The builder / designer / validator slots — what they honestly are

The stakeholder asked for builders, designers, validators. Each already exists somewhere; the flow should **route to them**, not reimplement them:

| Asked for | What actually exists | How the flow surfaces it |
|---|---|---|
| **Builder** | `abstract-launchpad.pyz` — zero-dependency, stdlib-only, generates CFN / Terraform / CLI / Ansible / GitHub-Actions-with-OIDC and carries a real architecture advisor. Already the answer for AWS | A callout in the AWS tab and at the Q3 "IaC in a repo" leaf: download and run it. **Do not rebuild this in Notion** |
| **Designer** | Nothing, and it is genuinely deferred (`ROADMAP` §7 — building a UI against one node is building a UI for a demo) | Named as deferred in 🧰 Templates. When built, it ships as an `<embed>` HTML artifact: create the file, `notion-create-attachment`, use the returned `file-upload://` id as the `<embed src>` |
| **Validator** | `ci/validate_corpus.py` (the provenance gate, which has already rejected a real overclaim) and the per-artifact validators recorded in `docs/CANONICAL-SOURCES.md` | 🧰 Templates lists, per artifact, **the exact validator command that was run and its output**. That is what a provenance tier means, and it is currently invisible in Notion |
| **Scenarios** | The pre-existing AWS Scenario Library, 15 entries | 🎬 Scenarios bridges to it by **adding a `Cloud` property**, and adds non-AWS scenarios as rows there. Not a second library |

**The one honest gap:** there is no interactive, stateful, customer-facing configurator for Azure/GCP equivalent to what the Launchpad does for AWS. That is a real product gap, not a documentation gap, and the flow should say so rather than paper over it with toggles.

---

## 7. The per-page template — one structure for all seven, and every future path

### 7.1 This is a code change, not a Notion edit

**Every path page is generated.** `gen_notion.py::render()` (lines 183–464) emits the whole body, and the page footer says *"Do not edit this page — edit the corpus and re-sync."* Any restructuring applied by hand in Notion is **silently overwritten on the next sync**.

So the deliverable is a diff to `render()`, and where a new above-the-fold value is needed, to `corpus/_schema/node.schema.json` plus the seven YAML files.

**Two consequences that belong in the plan, not in a surprise:**

- Changing `render()` changes `content_hash()` for **all seven nodes**, so `--plan` will emit seven `update` actions. That is seven page rewrites against a ~3 req/s ceiling. It is one batch, but it is not free.
- The `nodes` map in `notion-registry.json` must not be touched: the page ids are stable, only the content changes. **Do not let a re-render become a re-create.**

### 7.2 Above the fold — the first screenful of every path page

Currently the first screenful is: a provenance callout, a paragraph, a "deploy this first" callout, and the start of an `## At a glance` table. It is not bad — it is just not answering the four questions the reader arrived with. The new order:

| # | Block | Source | Insert at |
|---|---|---|---|
| 1 | `<synced_block_reference url="⟦nav⟧">` — the nav strip | new module constant | top of `render()`, before line 193 |
| 2 | Provenance badge callout | **exists**, keep verbatim | unchanged |
| 3 | **NEW: the 30-second answer strip** — 4 columns: `Covers future accounts` · deploys-at `scopes` · `Surprise cost line` (first sentence only) · count of silent failures | **all existing corpus fields** — nothing new to author | new, immediately after the provenance callout |
| 4 | **NEW: two action links** — "📄 Canonical template in GitHub" (from the `Corpus file` property / the artifact's repo path) and "🔑 Who must approve this" (anchor to Prerequisites) | `Corpus file` exists as a property but is invisible on the page body | new |
| 5 | `summary` paragraph | exists | unchanged |
| 6 | **NEW: `<table_of_contents/>`** | — | new. Its absence is a real defect on a 400-line page |
| 7 | `## At a glance` table | exists, line 193 | demote to position 7 |

**Why block 4 matters more than it looks:** `_excerpt()` (line 94) truncates any artifact over 4 KB, so the Notion copy of the template is **deliberately incomplete** and nothing on the page currently says so. A customer engineer can copy a truncated Bicep file and not know. **The excerpt must carry an explicit "truncated — canonical copy in GitHub" line with the link**, and that is a change to `_artifact_body()` / `_excerpt()`, not a cosmetic one. This is the most defect-shaped finding in this review.

### 7.3 The section order, with what collapses

Sections stay in their current order — it is already correct, moving from decide → prepare → build → verify → fix → cost → review. What changes is **which are open by default**. A path page should present as roughly two screens of open content plus a menu of collapsed sections.

| Section | Line | Change |
|---|---|---|
| `## At a glance` | 193 | Keep open. Drop the rows now duplicated in the answer strip (`Cloud`, `Covers future accounts`) |
| `### When to use / NOT to use / rejected` | 218–237 | **Merge into one two-column block**, open. Three H3s for three short lists is heavier than the content |
| `## Decide before you build` | 238 | **Keep open — this is the IP.** Each question is already a `<details>`. Add the *human who answers* into the summary line, not the body: `**Kafka or AMQP?** — ask the platform owner` |
| `## Prerequisites` | 260 | Keep open. **Add a `- [ ]` to-do per row** so a reader can work it as a checklist; today it is an unusable-as-a-list table |
| `## Console walkthrough` | 291 | → **toggle heading** `{toggle="true"}`. Anyone deploying as code never needs it |
| `## Deploy it as code` | 307 | Keep open, but **only the recommended flavour**. Every other flavour → one `<details>` each (the Terraform block already does this correctly — generalise that pattern) |
| `## Verify it works` | 348 | Keep open, and convert the numbered list to `- [ ]` to-dos. It is a procedure, not prose |
| `## Troubleshooting` | 364 | **Split: silent failures stay open** (the doctrine is right), **loud failures → one toggle heading.** On the Event Hub page that is 10 open + 4 collapsed instead of 14 open |
| `## Cost` | 385 | → **toggle heading**, with the `Surprise cost line` promoted out of it into the answer strip. The full driver table is reference material |
| `## What this unlocks for the SOC` | 407 | → **toggle heading** |
| `## Review` | 419 | → **toggle heading.** Five large lens callouts are the single tallest block on the page and are read by roughly one audience in four |
| `## FAQ` | 433 | → **toggle heading** |
| `## References` | 443 | → **toggle heading** |
| Footer | end | Keep, shorten to one line, and **add the `Corpus file` link** so "edit the corpus" is actionable rather than an instruction with no address |

Net effect on the Event Hub page: from ~14 always-open H2 sections to **5 open + 7 collapsed**, with a ToC above them. Same content, same corpus, one code change.

### 7.4 New corpus fields required

Only two, and both are cheap because the information already exists in prose:

| Field | Type | Why | Where it renders |
|---|---|---|---|
| `decision[].who` | string | The README says naming *which human holds the answer* is "the actual IP", but the schema has no field for it — it is currently embedded in prose inside each question. Promoting it makes it renderable, filterable and countable | The `<details>` summary line, and eventually a rollup |
| `audience` | enum `internal` / `customer-safe` | There is no way to build the external view of the hub without it. A `Provenance`+`Status` filter is a proxy, not a decision | The 🔒 Customer-safe view's filter |

Add both to `node.schema.json` as **optional** so the gate does not fail the existing seven nodes on day one, then backfill.

---

## 8. What to cut

Ordered by how much room it frees.

### 8.1 Cut from the hub

| Cut | Where it goes | Why |
|---|---|---|
| **The entire `# 🗂️ Registry` section** — canonical-surfaces table, Model Forge collision, machine-readable-half, do/don't columns, two-constraints table, formula gotcha | **Move whole to 🛠️ Contribute** | Roughly 40% of the page, 0% of it for the reader. It also publishes an unresolved internal contradiction (two "Model Forge" masters) on a page that may face customers |
| **`## How to read a path page`** — the provenance-tier table and the silent-failures essay | Tier table → 🛠️ Contribute; the tier itself → a per-row badge. The three silent-failure examples → tab ⑦ | A visitor should not have to learn our evidence-grading scheme before they learn what to deploy. **Delete the section; keep a one-line legend** |
| **The hero image as a content block** | Becomes the **page cover** | Same asset, one third the vertical cost, and it reclaims the most valuable screen on the page |
| **`## The one thing worth knowing about each cloud`** (as a table) | **Dissolve it** — each of the four rows moves into its own cloud tab and cloud callout | Excellent content in the wrong shape: a reader interested in GCP should not read three irrelevant rows to reach theirs |
| **`## Every path, as a database`** heading + its "Filtered views below" preamble | Delete the heading; the tabs *are* the filtered views | The preamble currently promises views that are not there — the single most literal instance of the stakeholder's complaint |
| The second paragraph of the mission callout | Delete | It restates the first |

### 8.2 Cut from every path page (via `render()`)

| Cut | Action |
|---|---|
| Non-recommended IaC flavours rendered inline | One `<details>` each. Generalise the pattern the Terraform block already uses |
| `## Review` — five full lens callouts | Toggle heading. Keep every word; change only the default state |
| `## Cost` driver table | Toggle heading; promote `Surprise cost line` above the fold |
| `## Console walkthrough` | Toggle heading |
| `## FAQ`, `## References`, `## What this unlocks for the SOC` | Toggle headings |
| Loud (non-silent) troubleshooting entries | Group under one toggle heading, below the silent ones |
| Cloud-wide facts repeated on every path page in the same cloud — the 5-diagnostic-settings limit, the 90-minute propagation delay, ARM Incremental being additive-only | **Move up to the cloud tab.** Say each once per cloud, not once per node |
| Truncated artifacts with no truncation notice | **Not a cut — a fix.** Every excerpt gains an explicit "truncated, canonical copy →" link (7.2) |

### 8.3 Delete outright

- Instructions addressed to Claude sessions, from any customer-visible page. They belong in `docs/CROSS-SESSION-CONTRACT.md` (where they already are, verbatim) and in 🛠️ Contribute. Publishing them twice on the front door is not redundancy, it is noise.
- The scratch page `3c8d880f-e2a2-81e0-8f70-f74175e98efe` created for the verification in section 2. **Archive, do not delete** — per the contract's own rule.

### 8.4 Do not cut

Guarding these explicitly, because a length-driven edit would take them first:

- The **org-scope mermaid** — highest answer-per-pixel on the page.
- The **`decision` blocks** on every path page. The README is right that they are the IP. They are also the longest section, which makes them the obvious victim of a trim. **Never trim them.**
- **Silent failures ranked before loud ones.** The differentiated editorial position.
- The **provenance tier on every artifact.** Move the *explainer*; never the tier.
- The **fine-print callout** about new Azure subscriptions landing in the Tenant Root Group. It weakens the headline claim, which is exactly why it must stay.

---

## BUILD ORDER

Dependency-ordered. `[MCP]` = doable now from a Claude Code session. `[REPO]` = a code change in this repo. `[BROWSER-ONLY]` = needs an authenticated browser session (Playwright or a human); **do not promise these as part of an MCP deliverable.**

Throttle every MCP write — the workspace caps at ~3 req/s and there is no paid raise.

### Phase 0 — housekeeping and safety

1. **[MCP]** Dispose of the verification scratch page `3c8d880f-e2a2-81e0-8f70-f74175e98efe`. **It has already been moved out of the hub to workspace level** (a private page) so it no longer clutters the hub — look for it there, not under the hub. It holds two real linked views (one table, one chart); archive rather than delete, per the contract.
2. **[REPO]** Commit this document. Add a `nav_synced_block` key (empty) and a `page_tree` map to `generators/notion-registry.json` so every surface created below has somewhere to be recorded **in the same change that creates it**. A surface not in the registry gets duplicated by the next session.
3. **[MCP]** Re-read `notion-registry.json` and confirm the seven `nodes` page ids still resolve. Nothing below may create a path page.

### Phase 1 — schema first (everything downstream filters on it)

4. **[MCP]** Add the `Audience` property to `collection://d297b868-c9ae-4bda-82bc-78555f414171` — select, options `internal` / `customer-safe`. **One `ADD COLUMN` at a time**; batching is how the last four formula additions failed together with an unattributable type error.
5. **[MCP]** Backfill `Audience` on all seven rows.
6. **[REPO]** Add `audience` and `decision[].who` to `corpus/_schema/node.schema.json` as **optional**, so `ci/validate_corpus.py` does not fail the existing seven. Add `audience` to `properties()` (line 465) so the next sync writes it.

### Phase 2 — the nav spine (must exist before any page references it)

7. **[MCP]** Create the five subpages as children of the hub, **empty except a title and icon**: 🧭 Find your path · 🧰 Templates + IaC index · 🎬 Scenarios + use cases · 🛠️ Contributor guide · 🔒 Customer-safe view. Record all five ids in `notion-registry.json` → `page_tree`. *They must exist before the nav block, because the nav block mentions them.*
8. **[MCP]** Create the `<synced_block>` nav source on the hub, containing five `<mention-page>` links to the pages from step 7.
9. **[MCP]** Fetch the hub and **read back the synced block URL** (it is only available after creation — F6). Record it as `nav_synced_block` in the registry.
10. **[MCP]** Add `<synced_block_reference url="…">` as the first block of each of the five subpages.

### Phase 3 — move the contributor content off the front door

11. **[MCP]** Copy the whole `# 🗂️ Registry` section into 🛠️ Contributor guide, and add the add-a-node procedure from `README.md` plus links to `node.schema.json`, `ci/validate_corpus.py`, `generators/gen_notion.py` and `docs/reviews/`.
12. **[MCP]** **Only after 11 is verified by a fetch**, remove the Registry section from the hub and replace it with the two-line footer callout in 5.2 Block 5. *Sequence matters — never delete the source before the copy is confirmed.*

### Phase 4 — the hub shell

13. **[MCP]** Set the hub `cover` to the existing hero asset and delete the hero image content block. Frees the first screenful.
14. **[MCP]** Replace the hub body per section 5.2: trimmed mission callout, then the seven-tab `<tabs>` block with **text-only placeholders** in each tab, then the database block, then the footer. Delete `## How to read a path page`, dissolve `## The one thing worth knowing about each cloud` into the cloud tabs, delete the `## Every path, as a database` heading and its false "filtered views below" promise.
15. **[MCP]** Flip the existing database block from `inline="false"` to `inline="true"`. **Keep the `url` attribute pointing at database `fdf86a95-cc63-49a8-a9e5-83b5ec4a6dd0`.** This write is safe and is *not* blocked by F1: the tag carries a `url`, which is what F1 requires, and the database is already a child of this page, so re-emitting the tag is a no-op move rather than a relocation.
16. **[MCP]** Build tab ① "Start here": the 30-second answer strip, the clickable cloud picker, the existing org-scope mermaid moved up. All prose — no views yet.

### Phase 5 — the eight linked views (the three-call recipe, per view)

For **each** view in the table at 4.2, in this exact order — **never hand-author a `<database>` tag (F1), and never point one at a source database (it would MOVE it)**:

17. **[MCP]** `notion-create-view(parent_page_id=<hub or subpage>, data_source_id="collection://d297b868-…", type=…, configure="FILTER …; SORT BY …; SHOW …")`. The block lands at the **end** of the page (F2).
18. **[MCP]** `notion-fetch` the page and read back the emitted `<database url="<block-id>" inline="true" data-source-url="collection://…">` tag.
19. **[MCP]** `notion-update-page` / `update_content` to move that exact tag into its tab or column. **Verified: the filter, sort and column set survive the move (F3).**
20. **[MCP]** Fetch once more and confirm the view is inside the tab and still filtered. Record the `view://` id in `notion-registry.json` → `views`.

Order the eight as: tab ② Azure → tab ③ GCP → tab ⑥ Cost → tab ⑦ Silent failures → tab ① gallery → tab ④ AWS → 🔒 Customer-safe → guided-flow leaves. Azure first because it is the one with content, so a failure is visible immediately.

### Phase 6 — the bridge and gap surfaces (highest destructive risk — read before acting)

21. **[MCP]** Build tab ④ AWS: the bridge callout plus **`<mention-database url="…">`** for the AWS Scenario Library. 🛑 **`<mention-database>`, never `<database url=…>`** — the latter would MOVE the Scenario Library out of its own hub and into this page. This is the single most destructive mistake available on this build.
22. **[MCP]** Build tab ⑤ OCI: the honest gap callout, including the `ROADMAP` §6 gate.
23. **[MCP]** Build 🎬 Scenarios: link out to the Scenario Library and state the extend-don't-fork rule.
24. **[MCP]** Add a `Cloud` property to the AWS Scenario Library `collection://76e6db8b-3bf8-4483-b0f4-7028f7721d99` and set it to `AWS` on its 15 rows. **This modifies a surface this repo does not own** — confirm with its owner first. *Defer to a separate change if there is any doubt; nothing above depends on it.*

### Phase 7 — the guided flow

25. **[MCP]** Build 🧭 Find your path: the Q1–Q4 nested-toggle tree from 6.3, with the four questions and their answers, plus a `<table_of_contents/>`.
26. **[MCP]** Add the leaf views via the Phase-5 recipe, moving each into its leaf toggle.
27. **[MCP]** Add the builder / designer / validator routing callouts from 6.5 — pointing at `abstract-launchpad.pyz` and `ci/validate_corpus.py`, and naming the designer as deferred.

### Phase 8 — the generated path pages (`render()`)

28. **[REPO]** 🛑 **Fix `_excerpt()` / `_artifact_body()` first** (lines 94–138): every truncated artifact must emit an explicit *"truncated — canonical copy in GitHub →"* link. This is a correctness defect, not a layout preference: a customer engineer can currently copy a truncated template with no indication it is incomplete. Ship it even if nothing else in this phase ships.
29. **[REPO]** Add to the top of `render()` (before line 193): the `<synced_block_reference>` nav, the 30-second answer strip, the two action links, and `<table_of_contents/>`.
30. **[REPO]** Convert to toggle headings (`{toggle="true"}`): `## Console walkthrough` (291), `## Cost` (385), `## What this unlocks for the SOC` (407), `## Review` (419), `## FAQ` (433), `## References` (443).
31. **[REPO]** Split `## Troubleshooting` (364) — silent entries open, loud entries under one toggle heading.
32. **[REPO]** Convert `## Prerequisites` (260) rows and `## Verify it works` (348) steps to `- [ ]` to-do blocks.
33. **[REPO]** Render non-recommended IaC flavours as `<details>`, generalising the existing Terraform pattern (310).
34. **[REPO]** `python3 ci/validate_corpus.py` until clean, then `python3 generators/gen_notion.py --plan`. **Expect seven `update` actions** — `render()` changed, so every `content_hash` changed.
35. **[MCP]** Execute the seven updates against `dist/notion-plan.json`, throttled. Then `--record` each. 🛑 **These are updates, not creates** — the page ids in `nodes` must not change, or the registry is orphaned.
36. **[MCP]** Fetch one path page and confirm the nav block, the answer strip, the ToC and the collapsed sections all rendered before doing the other six.

### Phase 9 — content that needs authoring

37. **[REPO+MCP]** Build 🧰 Templates + IaC index from `docs/CANONICAL-SOURCES.md`: one row per artifact — canonical GitHub path, provenance tier, **and the exact validator command that was run plus its output**. This is the highest-value missing surface in the whole hub.
38. **[REPO]** Backfill `decision[].who` across the seven nodes, promoting the human out of the prose where it already exists.
39. **[MCP]** Build 🔒 Customer-safe view with its filter, and re-read it **as the audience-4 reader** — anything internal that survives is a leak.

### Phase 10 — browser-only, and a separate pass

40. **[BROWSER-ONLY]** A real Notion **button** on the hub (e.g. "Add a path") — not API-creatable. Only worth doing after the corpus outgrows YAML authoring, which it has not.
41. **[BROWSER-ONLY]** Database **automations** (e.g. re-flag a row when `Last reviewed` ages past 90 days, which the `Staleness` formula already computes but cannot act on).
42. **[BROWSER-ONLY]** A **form** view for customer-submitted path requests. The DSL has `FORM` directives, but sharing and permissions are browser-bound.
43. **[BROWSER-ONLY]** **Publishing to Notion Sites / share-to-web** for audience 4, plus per-page permissions. Gate this behind step 39 — do not publish before the customer-safe view has been read adversarially.
44. **[MCP]** *Reclassified, on verified evidence:* **`chart` views are creatable over MCP** (F7 — positive control `view://3c8d880f-e2a2-81a3-8325-000c3a40e6c1`, a donut grouped by `Cloud`). A count-by-`Cloud` chart on the hub is a Phase-5-style build, not browser work. **Correct the chart half of that line in `CROSS-SESSION-CONTRACT.md`, and only that half** — `dashboard` was never tested (F7b), so leave it listed as browser-only until someone runs `create-view(type="dashboard")` and records the result.

### The three things that will break this build if forgotten

1. **`<page url=…>` MOVES an existing page.** Never use it for a path page — the seven are database rows, and moving one rips it out of the database and orphans `notion-registry.json`.
2. **`<database url=…>` MOVES an existing database.** Use `<mention-database>` to reference the AWS Scenario Library. Only ever put a *linked-view block id* in a `<database url>` you author.
3. **`<database data-source-url=…>` cannot be authored in markdown at all** (F1). Every filtered view is `create-view` → `fetch` → `update-page`. There is no shortcut, and inventing the tag fails with a `Data source not found` validation error rather than anything descriptive.

