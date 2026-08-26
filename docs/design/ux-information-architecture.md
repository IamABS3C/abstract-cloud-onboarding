# Cloud Onboarding Hub — UX & Information Architecture Redesign

status: in progress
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

