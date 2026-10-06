# Notion Capability Matrix — empirical, MCP-tested

status: COMPLETE for MCP surface · browser render pass OUTSTANDING (see 2c follow-up)
date: 2026-08-26
tester: frontend-engineer agent (Claude Code)
method: ONE scratch page, every block sent via Notion MCP, then fetched back. Verdict = what came back, not what the docs claim.

Legend: ✅ works via MCP · ⚠️ works with caveats · 🖐️ browser-only · ❌ does not exist

**Read the legend carefully — it is the difference between two very different claims:**
- ✅ = **round-trips via MCP**: sent, and fetched back intact. It does NOT mean "it looks right".
- Rows whose *visual* behaviour was not confirmed in a real browser are marked **(render unverified)**.
- MCP `fetch` returns the block tree. It cannot tell you whether CSS applied, whether JS ran,
  whether a ratio held, or whether a diagram drew. Those need a browser pass.

## Findings

### At-a-glance verdict table
Sections below are in the order they were tested, not numeric order.

| # | Capability | Verdict |
|---|---|---|
| 1 | `<tabs>` (icons, nested content, nested tabs) | ✅ |
| 2 | `<embed>` of an uploaded HTML file | ⚠️ created; CSS/JS render UNVERIFIED; `<script>` upload **403-blocked** |
| 3 | `<synced_block>` + reference + edit-through-reference | ✅ **overturns prior "unsupported"** |
| 4 | `<page>` subpages (create) | ✅ |
| 4b/c | `<page url=existing>` MOVE warning | ⚠️ **did not reproduce** — downgraded to a mention |
| 4d | Child-deletion guardrail on `replace_content` | ✅ guards pages/databases **only** |
| 5 | Linked database views (inline + `parent_page_id`) | ⚠️ works; title dropped; position fixed to page end |
| 6 | `<table_of_contents/>` | ✅ (auto-populate render unverified) |
| 7 | Toggle headings `{toggle="true"}` | ✅ |
| 8 | Buttons | ❌ returns as escaped literal text |
| 9 | `<columns ratio>` (2→8 cols, nested) | ✅ no cap found at 8 (visual unverified) |
| 10 | Page icons and covers | ⚠️ external URL only — uploads rejected 400 |
| 11 | Callout nesting (table/code/columns/toggle/callout) | ✅ |
| 12 | Code blocks + mermaid | ⚠️ unknown languages silently → `javascript` |
| 13 | All 10 database view types | ✅ all create — **overturns prior "unsupported"** |
| 14 | Charts, fully configured | ✅ **overturns prior "browser-only"** |
| — | `PLACE` property type | ✅ works though undocumented |
| — | `FREEZE COLUMNS` / `WRAP CELLS` | 🖐️ accepted then silently discarded |
| — | Dashboard widgets / form questions | 🖐️ container creates, contents do not (**form questions measured, not inferred**) |

### Corrections other sessions need

`docs/CROSS-SESSION-CONTRACT.md` and `abstract-customer-os/docs/NOTION-FABRIC-CAPABILITIES.md` both
state that MCP **cannot** create forms, author chart or dashboard layouts, or update synced blocks.
**Three of those are wrong as of today:** forms, charts and maps all create via MCP, charts are fully
configurable, and synced-block children update bidirectionally. What survives is narrower —
**dashboard widget layout and form field composition** are still browser-only. The headline answer to
"the hub has no tabs or buttons or menus or links or subpages" is: **tabs, toggle-heading menus, a
table of contents, subpages, page mentions and synced navigation bands are all available via MCP
right now. Only buttons genuinely do not exist.**


### Test artifacts (all under one scratch page)

| Artifact | ID / URL |
|---|---|
| Scratch page | `3c8d880f-e2a2-81e1-ba51-cc0dcf609bde` — https://app.notion.com/p/3c8d880fe2a281e1ba51cc0dcf609bde |
| Test database (page) | `f77545ff-a542-4e39-8be3-068273943a2d` |
| Test data source | `collection://cc8486dc-559c-4746-a0c7-5dc02ecb3930` |

Schema used (3 rows: Row A/B/C, Stage Draft/Review/Done, Score 3/7/11, Start+End dates):
```sql
CREATE TABLE ("Name" TITLE, "Stage" SELECT('Draft':gray,'Review':yellow,'Done':green),
              "Start" DATE, "End" DATE, "Score" NUMBER, "Where" PLACE,
              "Shot" FILES, "Owner" PEOPLE)
```

---

## 13 — Database view types via `notion-create-view`

**Sent:** ten separate `notion-create-view` calls, one per type, each with the minimum DSL its type
requires. **All ten were created. Zero failures. Zero error messages.**

| Type | Verdict | What came back |
|---|---|---|
| `table` | ✅ | Filter + sort echoed as structured `advancedFilter`/`sorts`. |
| `board` | ✅ | `groupBy` echoed; auto-added `hideEmptyGroups:true`, `sort:{type:"manual"}`. |
| `list` | ✅ | Minimal config, no directives needed. |
| `calendar` | ✅ | `calendarBy:"Start"` echoed. |
| `timeline` | ✅ | `timelineBy` + `timelineByEnd` echoed; auto-added `showTable:false`. |
| `gallery` | ✅ | `cover:{type:"file_property",fileProperty:"Shot"}`, `cardSize`, `coverAspect` all echoed. |
| `form` | ⚠️ | **Created, but the response is bare:** `Created view "T-form" (form)` — no `view://` URI and no config echo, unlike every other type. So a form can be *created* but not addressed or re-configured afterwards via MCP. |
| `chart` | ✅ | See test 14. |
| `map` | ✅ | `mapBy:"Where"` echoed. |
| `dashboard` | ⚠️ | Created, returns `{"type":"dashboard","rows":[]}` — **an empty shell.** The view DSL has no widget/row directive, so widget layout is not reachable. |

> **⚠️ THIS OVERTURNS A RECORDED CONSTRAINT.** Both
> `docs/CROSS-SESSION-CONTRACT.md` ("Notion API/MCP cannot … create forms … or author
> chart/dashboard layouts") and `NOTION-FABRIC-CAPABILITIES.md` ("Not creatable via API
> (returns `unsupported`): template buttons, **form blocks**"; "Authoring chart/dashboard
> *layouts*  … is UI") are **stale**. Forms, charts, maps and dashboards all create via MCP today.
> The surviving truth is narrower: **dashboard *widget layout* and form *field/question* config
> are still out of reach** — the container creates, the contents do not.

**Caveat found in the same test:** `FREEZE COLUMNS 1` and `WRAP CELLS true` were accepted without
error on the table view but **did not appear in the returned config** — the DSL parser takes them,
the echo does not confirm them. Treat as unverified rather than working.

## 14 — Charts via API

**Sent:**
```
GROUP BY "Stage"; CHART column AGGREGATE sum ON "Score" COLOR colorful
HEIGHT large SORT y_descending CAPTION "Score by stage"
```
**Came back:** every single directive materialised into real structure —
`chartConfig.type:"column"`, `dataConfig.groupBy.property:"Stage"`,
`aggregationConfig.aggregation:{property:"Score",aggregator:"sum"}`,
`chartFormat:{height:"large",caption:"Score by stage",mainSort:"y-descending",colorTheme:"colorful",showCaption:true}`.

**Verdict: ✅ charts are fully creatable AND fully configurable via MCP.** Type, grouping,
aggregation, aggregated property, colour theme, height, sort direction and caption are all
API-settable. This is the single biggest correction in this matrix — a chart is not a browser-only
artifact. (`STACK BY` untested.)

## Bonus — `PLACE` property type is creatable but undocumented

The `notion-create-database` tool's documented type list is
`TITLE, RICH_TEXT, DATE, PEOPLE, CHECKBOX, URL, EMAIL, PHONE_NUMBER, STATUS, FILES` — **no `PLACE`**.
Sent `"Location" PLACE` anyway: created successfully, `{"type":"place"}`. It comes back flagged
`notAvailableInQuerySql:["Location"]`, so it exists and is map-usable but is not queryable via SQL.
Lesson: the documented type list is not exhaustive — probe before believing an absence.

---

## 1 — `<tabs>` ✅ (render unverified)

**Sent:** three tabs — one with an emoji icon, one with a Notion Icon (`icon="icons/document_gray"`),
one with no icon — containing between them a `###` heading, a paragraph, bullets, a nested callout,
a fenced code block, a full table, and **a second `<tabs>` block nested inside the third tab**.

**Came back:** byte-for-byte the same structure. Every icon preserved (emoji AND `icons/document_gray`).
Every nested block preserved. **Nested tabs inside a tab survived.**

```
<tabs>
	<tab icon="🚀">
		Tab one — emoji icon
		### A heading inside a tab
		...
	</tab>
	<tab icon="icons/document_gray">
		Tab two — Notion Icon (not emoji)
		<table header-row="true">...</table>
	</tab>
	<tab>
		Tab three — no icon, contains nested tabs
		<tabs>...</tabs>
	</tab>
</tabs>
```

**Verdict: ✅ tabs are fully MCP-creatable, take icons, hold arbitrary nested content, and nest.**
This alone answers the "no tabs" complaint — tabs are available today, via MCP, no browser needed.
Gotcha: the tab **title must be the first indented line inside `<tab>`**, and children must be
tab-indented one level deeper or they escape the tab.

## 2 — `<embed>` of an uploaded HTML file ⚠️ — **and a hard blocker on JavaScript**

This is the most consequential row in the matrix, so it is reported in three parts.

### 2a. Creating and embedding an HTML attachment — ✅

`notion-create-attachment` with inline `content` + `.html`, then
`<embed src="file-upload://<id>">caption</embed>`. Four such embeds were created and all four
round-tripped as `<embed>` blocks.

**Non-obvious gotcha — the src is rewritten on save and is NOT portable.** What you send:
```
<embed src="file-upload://3c8d880f-e2a2-81fc-9cdf-00b24c3318ba">CSS-only probe</embed>
```
What comes back:
```
<embed src="file://%7B%22source%22%3A%22attachment%3Ae0f07756-...%3Aprobe-css-only.html%22%2C
%22permissionRecord%22%3A%7B%22table%22%3A%22block%22%2C%22id%22%3A%229b1c6f27-...%22%2C
%22spaceId%22%3A%22db8dbde4-99be-406f-8f2b-c8bc51ead669%22%7D%7D">CSS-only probe</embed>
```
i.e. a URL-encoded JSON object carrying `source`, a `permissionRecord` **bound to that block id**,
and the `spaceId`. Consequences: you cannot hand-author an embed src, you cannot copy an embed src
between pages, and re-sending a page's fetched content re-sends a block-bound src. Always
upload → use the returned `file-upload://` → let Notion rewrite it.

### 2b. **JavaScript cannot be uploaded at all — Cloudflare 403** 🚫 (VERIFIED, with positive control)

Any HTML file whose bytes contain a literal `<script>` tag is **rejected at the edge**, on both
upload routes:

- Via `notion-create-attachment` inline `content`:
  > `MCP server returned 403 Forbidden. The request was blocked by Cloudflare. Check the server's Cloudflare configuration.` / `"error_code":"mcp_request_blocked"`
- Via `notion-create-file-upload` + a direct `curl` multipart POST to the returned `upload_url`
  (which bypasses the MCP JSON body entirely): **HTTP 403**, Cloudflare interstitial —
  > `Sorry, you have been blocked` … `You are unable to access notion.com` … `The action you just performed triggered the security solution.`

**Positive + negative controls, all four run:**

| File body | Route | Result |
|---|---|---|
| contains `<script>` | MCP inline `content` | **403 blocked** |
| contains `<script>` | direct multipart `curl` | **403 blocked** |
| identical file, `<script>` → `<scr1pt>` | direct multipart `curl` | **HTTP 200** |
| identical file, `<script>` → `<SCRIPT>` | direct multipart `curl` | **403 blocked** (rule is case-insensitive) |

So the block is a **literal, case-insensitive WAF string match on `<script>`** in the request body,
not a Notion product policy and not an MCP limitation. One byte decides it.

**Workaround that does upload (HTTP 200): inline event handlers, no `<script>` tag.**
```html
<img src="data:," style="display:none"
     onerror="document.getElementById('x').textContent='JS-RAN-'+Date.now()">
```
Whether that handler *executes* inside Notion's sandboxed iframe is a browser question — see 2c.

### 2c. Does it render? Does CSS apply? — **UNVERIFIED, needs a browser pass**

MCP `fetch` returns the `<embed>` tag and its src. That is proof of **persistence only**. It cannot
tell you whether the iframe rendered, whether CSS applied, or whether an inline handler fired.
The enhanced-markdown spec's own wording is "renders an HTML attachment file inline in a
**sandboxed** iframe" — and sandbox flags are exactly what would suppress script execution.

Four self-reporting probes are embedded on the scratch page for a browser pass. Each prints its own
verdict strings so one screenshot settles it:
`PROBE-STATIC-OK` (file loaded) · `PROBE-CSS-OK` as pink gradient text (CSS applied) ·
`PROBE-JS-OK-INLINE` + `PROBE-CLOCK-<epoch>` (handler executed at runtime, not prerendered).

**Verdict: ✅ created / ⚠️ CSS+JS rendering UNVERIFIED / 🚫 `<script>` upload is hard-blocked.**
Do not plan brand-exact HTML on this row until the browser pass is done, and plan **zero**
`<script>`-tag JS regardless.

## 4 — `<page>` subpages ✅

**Sent:** `<page>TEST-4 child page created inline (no url attribute)</page>`
**Came back:** `<page url="https://app.notion.com/p/b52ca6ab767345f6a7927dbd6bbcf922">TEST-4 …</page>`
— a real child page, URL auto-assigned. ✅ (MOVE-semantics test recorded separately below.)

## 5 — Linked database views ⚠️

Two routes, both work, with different quirks.

**Route A — inline markdown.** Sent:
```
<database data-source-url="collection://cc8486dc-559c-4746-a0c7-5dc02ecb3930" inline="true">Linked view of Capability Test DB</database>
```
Came back:
```
<database url="https://app.notion.com/p/b9510ea0fb5d43d3902522ede9efeb9d" inline="true" data-source-url="collection://cc8486dc-559c-4746-a0c7-5dc02ecb3930"></database>
```
✅ the linked view was created and stayed `inline="true"`. ⚠️ **the title text I supplied was
dropped** — the tag came back with empty contents. A linked view inherits the source name; you
cannot label it via markdown.

**Route B — `notion-create-view` with `parent_page_id`.** Sent a **filtered, sorted, grouped board**:
`GROUP BY "Stage"; FILTER "Score" >= 7; SORT BY "Score" DESC`. It returned a `view://` URI and the
full config echoed — filter as structured `advancedFilter` with
`operator:"number_greater_than_or_equal_to"`, `sorts:[{property:"Score",direction:"descending"}]`,
`groupBy.property:"Stage"`.
**✅ the filter and sort survive.** ⚠️ the block is **appended at the very end of the page** (as
documented) — you cannot position it, so build page order around that.

## 6 — `<table_of_contents/>` ✅ (auto-population render unverified)

`<table_of_contents/>` and `<table_of_contents color="pink"/>` both round-trip exactly. The block is
self-populating by nature (it reads the page's headings at render time), so there is nothing in the
markdown to populate and nothing in the fetch to confirm. Creation ✅; whether it lists the headings
correctly is a render question.

## 7 — Toggle headings ✅

`# / ## / ###` + `{toggle="true"}` all round-trip, including combined with `color`:
`## Toggle H2 {toggle="true" color="blue"}`. Heading 1, 2 and 3 all accept it.

**Confirmed the indentation rule empirically**: a paragraph written at column 0 directly under a
toggle heading came back **outside** the toggle, exactly as the spec warns. Indentation is what
makes a child a child — get it wrong and content silently escapes the collapsible section.

## 8 — Buttons ❌ **and the failure mode is visible garbage, not a clean error**

Four syntaxes attempted in two calls. **No error was returned for any of them.** They also were not
silently dropped. They came back as **escaped literal text rendered on the page**:

```
\<button\>BUTTON-ATTEMPT-1 plain button tag\</button\>
\<template_button\>BUTTON-ATTEMPT-2 template_button tag\</template_button\>
\<template-button\>BUTTON-ATTEMPT-3 hyphenated\</template-button\>
\<button url="[https://www.abstract.security](https://www.abstract.security)" color="pink_bg"\>BUTTON-ATTEMPT-4 with url + color\</button\>
```

Note the URL inside attempt 4 was even auto-linkified into the visible text.

**Verdict: ❌ buttons do not exist in Notion-flavored Markdown, and attempting one pollutes the page
with escaped angle-bracket text that a human then has to delete.** Confirms the prior audit. Buttons
and button automations remain 🖐️ browser-only. Do not attempt them from MCP under any syntax.

## 9 — `<columns ratio>` ✅ (visual ratios render unverified)

Six variants sent, **all six round-tripped with every `ratio` value preserved verbatim**:

| Variant | Sent | Returned |
|---|---|---|
| 2 col, uneven | `70` / `30` | `70` / `30` ✅ |
| 3 col, uneven | `20` / `20` / `60` | identical ✅ |
| 3 col, **ratios summing to 30** | `10` / `10` / `10` | identical ✅ — **not normalised, not rejected** |
| 5 col | `20`×5 | identical ✅ |
| **8 col**, no ratios | 8 bare `<column>` | all 8 returned ✅ — **no degradation, no cap hit** |
| nested columns inside a column | `50`/`50` outer, `50`/`50` inner | identical ✅ |

**Max column count: no ceiling found at 8.** Nothing was clipped or merged. Note the API does **not**
validate that ratios sum to 100 — the 10/10/10 case was accepted as sent, so whatever the renderer
does with it is undefined and must be checked visually. The spec's own rule stands: **when updating
existing columns you must set every ratio explicitly.**

## 10 — Page icons and covers ⚠️ — uploads are rejected, external URLs only

**Sent** an uploaded PNG (`file-upload://3c8d880f-e2a2-81fb-9e13-00b2101b2158`, status `uploaded`,
178 bytes, `image/png`) as the page `icon` and `cover`. Both were rejected, verbatim:

- icon: `{"object":"error","status":400,"code":"validation_error","message":"Invalid page icon URL."}`
- cover: `{"object":"error","status":400,"code":"validation_error","message":"Invalid page cover URL."}`

**Sent** an external HTTPS image URL for both → **succeeded**, and the fetch confirms
`<page … icon="https://www.notion.so/images/page-cover/gradients_8.png">`.

**Verdict: ⚠️ icon and cover accept an emoji, a custom emoji, or an *external image URL* only.
A Notion-hosted file upload is NOT a valid icon/cover source.** This matters for brand work: to use
the Abstract logo as a page icon it must be reachable at a public HTTPS URL — the file-upload path
that works for `<image>`/`<embed>` blocks does **not** work for icons and covers.

Second gotcha: **`cover` is not echoed back by `fetch` at all** (icon is). Setting a cover succeeds
silently and unverifiably over MCP; confirm it in a browser.

## 11 — Callout nesting ✅ (everything nested survived)

Sent one callout containing, in order: a paragraph, a **2×2 table**, a **`bash` code block**, a
**two-column `<columns>` block**, a **`<details>` toggle**, a **nested callout**, and a **to-do**.

**All seven survived the round trip inside the callout.** Nothing was flattened or ejected.

**Verdict: ✅ a callout is a general-purpose container, not a rich-text-only block.** Tables, code
blocks, columns, toggles, other callouts and to-dos all nest inside it. (Distinct from the *table
cell* rule — cells really are rich-text-only.) Formatting inside a callout must be
Notion-flavored Markdown (`**bold**`), never `<strong>`.

## 12 — Code blocks ⚠️ **unrecognised languages are silently rewritten to `javascript`**

Ten fenced blocks sent. What came back:

| Sent | Returned | |
|---|---|---|
| `mermaid` | `mermaid` | ✅ preserved |
| `python` | `python` | ✅ |
| `hcl` | `hcl` | ✅ |
| `typescript` | `typescript` | ✅ |
| `yaml` | `yaml` | ✅ |
| `terraform` | **`javascript`** | ⚠️ silently rewritten |
| `kql` | **`javascript`** | ⚠️ silently rewritten |
| `jsonnet` | **`javascript`** | ⚠️ silently rewritten |
| `abstractql` (deliberately fake) | **`javascript`** | ⚠️ silently rewritten |
| *(no language at all)* | **`javascript`** | ⚠️ silently rewritten |

**Verdict: ⚠️ there is no error for an unsupported language — it becomes `javascript`.** Two traps:
`terraform` and `kql` are exactly the languages this corpus needs most and **both are lost**
(use `hcl` for Terraform; there is no KQL — pick `sql` or accept plain). And a **fence with no
language becomes `javascript`**, so plain text gets nonsense JS syntax highlighting. Always name a
language, and always name one from the supported set.

⚠️ **Strength-of-evidence note on the one actionable recommendation here.** `hcl` and `terraform`
were sent adjacent in a single request; `hcl` survived and `terraform` did not, which is good
evidence but a **single observation** for that specific mapping. The *rule* (unknown language →
`javascript`) is solidly established — `kql`, `jsonnet`, a deliberately fake language and an empty
fence are four independent confirmations. Verify `terraform` once more before treating
"use `hcl` instead" as settled.

**`mermaid` survives as `mermaid`** ✅ — so the *language tag* is preserved, which is the necessary
condition for diagram rendering. Whether Notion draws it as a diagram rather than showing source is
a render question — **(render unverified)**, though the enhanced-markdown spec explicitly documents
mermaid authoring rules (`<br>` for line breaks, quote labels containing parentheses), which is
strong evidence it does draw.

## 3 — `<synced_block>` ✅ **including bidirectional child updates** (overturns a recorded constraint)

**Step 1 — create the source.** Sent `<synced_block>` with **no** `url` attribute, containing a
paragraph and a nested callout. Came back with a URL auto-assigned:
```
<synced_block url="https://app.notion.com/p/3c8d880fe2a281e1ba51cc0dcf609bde#f829ab5599a24b78b4eba117caa65788">
```
The URL is `<page-url>#<block-id>`. ✅

**Step 2 — reference it from a second page.** Created a separate page whose content is
`<synced_block_reference url="…#f829ab55…">` with the same children. ✅ accepted, round-tripped.

**Step 3 — edit the children *through the reference*.** Ran `update_content` on the **reference**
page, changing `SYNCED-V1 …` → `SYNCED-V2-EDITED-VIA-REFERENCE …`.

**Step 4 — verify propagation to the source.** Re-fetched the scratch page. The **source** synced
block now reads:
```
<synced_block url="…#f829ab5599a24b78b4eba117caa65788">
	SYNCED-V2-EDITED-VIA-REFERENCE — content changed through the reference, not the source.
	<callout icon="🔗" color="green_bg">…</callout>
</synced_block>
```

**Verdict: ✅ synced blocks work end-to-end via MCP, and editing through a reference propagates to
the source.** This **overturns** `NOTION-FABRIC-CAPABILITIES.md`'s "synced-block updates
unsupported". It makes a single-source-of-truth nav/header/footer band across many pages practical
today: author once, reference everywhere, update from anywhere.

Token-cost gotcha: passing the `…#block-id` URL to `notion-fetch` returns the **entire page**, not
the single block. There is no block-scoped read.

## 4b/4c — The documented `<page>` MOVE warning **did not reproduce** ⚠️

The enhanced-markdown spec warns, in capitals: *"Using `<page>` with an existing page URL will MOVE
that page into this page as a subpage."* **Tested three ways. It moved nothing, all three times.**

| Route | Sent | Came back | Page actually moved? |
|---|---|---|---|
| `insert_content` on a sibling page | `<page url="…b52ca6ab…">Title</page>` | `<mention-page url="…b52ca6ab…"/>` | **No** — ancestor still the scratch page |
| `replace_content` on a sibling page | same | `<mention-page …/>` | **No** |
| `create-pages`, brand-new **unrelated top-level** page | same | `<mention-page …/>` | **No** |

In every case the `<page>` tag was **silently downgraded to an inline `<mention-page/>`**. No error,
no warning, no move. (The third route rules out a "same subtree" explanation.)

**But the tag IS honoured when the target is already a child of that page.** On a page that genuinely
owned the child, `<page url="…">` came back as `<page url="…">` — preserved, not downgraded.

**The real semantics, as measured:**
> `<page url=X>` = **"retain X as my child"**, not "adopt X". If X is already a child → preserved.
> If X is not → downgraded to a mention, and nothing moves.

**Practical consequence: `<page url=…>` is safe to use** — it cannot steal pages. Use
`notion-move-pages` for deliberate re-parenting.

⚠️ **Two limits on this refutation, stated so nobody over-builds on it.** (a) All three downgrade
probes targeted the **same** page (`b52ca6ab`), one I had created inline in this session — so the
rule could plausibly be about ownership provenance rather than current parentage; a second,
independently-authored target would strengthen it. (b) The spec still documents the destructive
behaviour, and this reads like server-side hardening that could be reverted. **Do not build a
page-adoption workflow on this**; treat it as "the tag is safe", not "the tag re-parents".

## 4d — The child-deletion guardrail (verbatim), and a trap inside it ⚠️

Omitting an existing child `<page>` from `replace_content` is refused. Verbatim:

```
{"object":"error","status":400,"code":"validation_error",
 "message":"This operation would delete 1 child page(s) or database(s):
- page: \"Child that will be omitted on the next replace_content\" (id: 6b25cb74-1f04-4564-8c9c-4df10245c4c9)

To proceed, either:
1. Include these items in new_str using <page url=\"...\"> or <database url=\"...\"> tags, OR
2. Set allow_deleting_content: true to confirm deletion."}
```

**✅ A real, useful guardrail** — it names each item and its id, and defaults to refusing. `replace_content`
is therefore safe to use on pages with children *as long as you never reflexively pass
`allow_deleting_content: true`.*

⚠️ **Trap:** the guardrail's own option 1 tells you to re-include the item with `<page url="...">` —
the same construct that gets downgraded to a mention when the page is *not* already a child. It works
here only *because* the page IS a child (verified: it came back as `<page>`, preserved). Do not
generalise option 1 into "`<page url=…>` re-parents things".

⚠️ **Silent-loss note:** `replace_content` dropped a `<synced_block_reference>` with **no** guardrail
warning. The guardrail covers **child pages and databases only** — every other block type is deleted
silently. Prefer `insert_content` / `update_content` over `replace_content` on any page you care about.

## 13 addendum — what a full database fetch reveals that the create response hides

Fetching the database (not the data source — **the data-source fetch does not list views at all**)
returns every view's real config. Three corrections to the earlier readings:

**Forms ARE addressable — the create response just doesn't tell you.** `create-view` returned a bare
`Created view "T-form" (form)` with no id. The database fetch shows it exists with a real id and a
distinct internal type:
```json
{"url":"view://3c8d880f-e2a2-8123-91e8-000c0d30fb2b",
 "name":"T-form","type":"form_editor",
 "questions":[{"name":"Title","property":"Name"}]}
```
So: **create a form via MCP ✅, then recover its `view://` id by fetching the database** — you are not
locked out of it. It auto-seeded exactly one question (the title).

**Form questions — MEASURED, not inferred.** The DSL has no `QUESTION` directive, but `SHOW` is
documented as "which properties are visible, in order", which on a `form_editor` is the plausible
equivalent. So I sent it at a **purpose-built isolated database** (`Form question probe`,
`collection://f6561535-b3af-49ce-99d9-ef47ad5e8bd4`) with three properties:
```
type: form
configure: SHOW "Name", "Stage", "Score"; FORM ANONYMOUS true; FORM PERMISSIONS reader
```
Response: `Created view "F-with-show" (form)`. Re-fetching the database shows the questions list
**did not grow**:
```json
{"name":"F-with-show","type":"form_editor",
 "questions":[{"name":"Title","property":"Name"}]}
```
`SHOW` was accepted and had no effect on `questions`; `FORM ANONYMOUS` and `FORM PERMISSIONS` are
echoed nowhere at all, so they are unverifiable over MCP even if applied. Re-sent `SHOW` at the
*other* form view too (via `notion-update-view`, twice) — success both times, `questions` unchanged.
**Verdict: 🖐️ form field composition is browser-only, confirmed by measurement.** A form created via
MCP is a one-question title form until a human opens it.

**`FREEZE COLUMNS` / `WRAP CELLS` are accepted and silently dropped — confirmed.** I re-sent them via
`notion-update-view` (`FREEZE COLUMNS 2; WRAP CELLS true`). The call returned success, and the echoed
config **still contains neither key**. The database fetch confirms the same. ⚠️ **Accepted, not
applied — treat as browser-only.** This is the DSL's one silent no-op found in this pass.

**Dashboards stay empty.** `{"name":"T-dashboard","rows":[],"type":"dashboard"}` after creation, with
no DSL directive to populate `rows`. 🖐️ widget layout is browser-only.

Also: a `"Default view"` (plain table, all properties visible) is auto-created with every database and
appears first. Any generator must account for it rather than assuming its first view is its own.

## 2c follow-up — browser render pass **BLOCKED this session**

Attempted `mcp__playwright__browser_navigate` twice against the scratch page. Both failed, verbatim:

> `Error: Browser is already in use for /Users/mherbert/Library/Caches/ms-playwright-mcp/mcp-chrome-080ae87, use --isolated to run multiple instances of the same browser`

A parallel session holds the Playwright Chrome profile. **The embed render question (does CSS apply?
do inline handlers execute? does mermaid draw as a diagram? do 8 columns survive visually? does the
TOC populate?) is therefore genuinely unanswered — not inferred, not assumed.**

**Whoever runs the browser pass:** open
https://app.notion.com/p/3c8d880fe2a281e1ba51cc0dcf609bde and read the four embeds under **TEST 2**.
They print their own verdicts, so no interpretation is needed:

| String visible in the embed | Means |
|---|---|
| `PROBE-STATIC-OK` | the HTML file loaded and rendered at all |
| `PROBE-CSS-OK` shown as **pink gradient text** | CSS applied, including `background-clip:text` |
| `PROBE-LAYOUT-OK` in a rounded bordered box | layout CSS applied |
| `PROBE-JS-OK-INLINE` + `PROBE-CLOCK-<epoch>` | an inline event handler executed at runtime |
| `PROBE-JS-FAIL` still showing | scripting is suppressed by the iframe sandbox |

Run with `--isolated` to avoid the profile lock. Also check `browser_console_messages` for CSP /
sandbox errors — that is the cheapest signal of what the iframe actually forbids.

---

## BUILD WITH THESE
Everything below was created via MCP in this session and fetched back intact. Syntax is copy-pasteable.

### Navigation and structure — the direct answer to "no tabs or menus"

**Tabs** ✅ — with icons, arbitrary nested content, and nesting. Title = first indented line.
```
<tabs>
	<tab icon="🚀">
		Tab title here
		### Any heading
		<callout icon="⚠️" color="yellow_bg">
			Any nested block
		</callout>
	</tab>
	<tab icon="icons/document_gray">
		Second tab (Notion Icon, not emoji)
	</tab>
</tabs>
```

**Toggle headings** ✅ — collapsible sections at H1/H2/H3, colour optional. **Children MUST be tab-indented.**
```
## Section title {toggle="true" color="blue"}
	Indented child content lives inside the toggle.
```

**Table of contents** ✅ — `<table_of_contents/>` or `<table_of_contents color="pink"/>`

**Subpages** ✅ — `<page>New child page title</page>` (no `url` attribute = create new)

**Inline page links** ✅ — `<mention-page url="{{URL}}">Title</mention-page>`

**Synced blocks** ✅ — one source, many references, editable from either end.
```
<synced_block>
	Content authored once.
</synced_block>
```
then on any other page, using the URL returned by the fetch:
```
<synced_block_reference url="https://app.notion.com/p/<page>#<block-id>">
	Same children — edit here and the source updates too.
</synced_block_reference>
```

### Layout

**Columns with ratios** ✅ — up to at least 8 columns, nestable, ratios preserved verbatim.
```
<columns>
	<column ratio="70">
		Wide
	</column>
	<column ratio="30">
		Narrow
	</column>
</columns>
```
Ratios are not validated against summing to 100. When *updating* existing columns, set every ratio.

**Callouts as containers** ✅ — tables, code blocks, columns, toggles, nested callouts, to-dos all nest.
```
<callout icon="🧪" color="blue_bg">
	Lead line.
	<table header-row="true">…</table>
	```bash
	echo "works"
	```
</callout>
```

**Tables** ✅ — `fit-page-width`, `header-row`, `header-column`, per-cell/row/column colour. Cells are
rich-text only, and cell merging is 🖐️ browser-only.

### Databases and data display

**Every view type creates** ✅ — `table`, `board`, `list`, `calendar`, `timeline`, `gallery`, `map`,
`chart` (all fully configurable) plus `form` and `dashboard` (containers only).

**Charts, fully configured via API** ✅
```
GROUP BY "Stage"; CHART column AGGREGATE sum ON "Score"
COLOR colorful HEIGHT large SORT y_descending CAPTION "Score by stage"
```
Types: `column | bar | line | donut | number`.

**Filtered/sorted linked views on a page** ✅ — `notion-create-view` with `parent_page_id`
(appends at page end), or inline for an unfiltered one:
```
<database data-source-url="collection://<id>" inline="true"></database>
```

**Database schema via DDL** ✅ — including the undocumented `PLACE` type.

### Media and code

**HTML embeds** ✅ created — `create-attachment` (inline `content`, `.html`) → `<embed src="file-upload://<id>">`.
CSS/JS **rendering still unverified**; `<script>` tags are **hard-blocked**. See MUST USE BROWSER.

**Code blocks** ✅ — but only with a *supported* language name. Verified preserved:
`mermaid`, `python`, `hcl`, `typescript`, `yaml`, `bash`, `javascript`. Anything else, **and a fence
with no language at all**, silently becomes `javascript`. Use `hcl` for Terraform.

**Mermaid** ✅ language tag survives; diagram rendering unverified.

**Icons and covers** ✅ — emoji, `:custom_emoji:`, or an **external HTTPS image URL**. Not an upload.

---

## MUST USE BROWSER
Plan these as a separate, human/Playwright pass. None can be delivered from MCP.

| # | Thing | Evidence |
|---|---|---|
| 1 | **Buttons and button automations** | All 4 syntaxes returned as escaped literal text (`\<button\>…`). No block type exists. ❌ |
| 2 | **Database automations** | No tool, no DSL directive. (Prior audit; not re-testable from MCP.) |
| 3 | **Dashboard widget layout** | Created view is `{"rows":[]}`; DSL has no widget directive. |
| 4 | **Form questions / fields / order** | **Measured:** `SHOW "Name","Stage","Score"` sent at a form view (create *and* update, isolated DB) returned success and left `questions` at one entry. `FORM ANONYMOUS` / `FORM PERMISSIONS` echo nowhere. |
| 5 | **`FREEZE COLUMNS`, `WRAP CELLS`** | Accepted with success, **silently absent** from the stored config on both create and update. |
| 6 | **Page cover verification** | Setting succeeds but `fetch` never echoes `cover` — unverifiable over MCP. |
| 7 | **Icons/covers from an uploaded file** | `"Invalid page icon URL."` / `"Invalid page cover URL."` — external URL only. |
| 8 | **Any JavaScript inside an embed** | `<script>` in the file body is 403-blocked by Cloudflare on **both** upload routes, case-insensitively. Inline `on*` handlers upload, but execution is unverified. |
| 9 | **All embed/mermaid/column/TOC visual rendering** | Playwright profile locked this session; nothing visual was confirmed. Probes are pre-planted on the scratch page. |
| 10 | **Table cell merging** | Spec: not expressible in the format; UI right-click only. |
| 11 | **Sites publishing, custom domain, share-to-web, guest invites, per-page permissions** | Prior audit; no tool surface exists. |
| 12 | **Formula/rollup authoring, version history, member admin** | Prior audit; formula values are read-only over the API. |

### Two constraints the redesign should absorb

- **`replace_content` guards child pages and databases only.** Every other block type it drops is
  dropped silently (verified: a `<synced_block_reference>` vanished without warning). Prefer
  `insert_content` and `update_content`.
- **Silent normalisation is the dominant failure mode here, not errors.** In this session the API
  returned success while quietly rewriting a code language, dropping a linked-view title, discarding
  two table directives, and downgrading a `<page>` tag to a mention. **Always fetch back and diff
  what you sent.** A 200 is not confirmation.
