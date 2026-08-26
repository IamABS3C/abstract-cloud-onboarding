# Abstract Cloud Onboarding — Notion Visual Design System

status: COMPLETE — 5 deliverables + Addendum A (cover-azure review) + Addendum B (columns, tabs, TOC). Hero built and render-verified; fonts installed; all 5 covers viewed.

Owner: Visual / Brand Design
Started: 2026-08-26
Scope: complete visual redesign of the Notion cloud-onboarding knowledge hub — covers, icons, callout semantics, typography, tables, rhythm, illustrations, HTML-block hero, cloud iconography.

## Brand tokens (authoritative — do not invent)

| Token | Hex | Use |
|---|---|---|
| `--abs-pink` | `#FF216B` | primary brand, single accent per composition |
| `--abs-mid` | `#E8005D` | gradient mid-stop, hover |
| `--abs-deep` | `#C2004C` | gradient end-stop, pressed |
| `--abs-white` | `#FFFFFF` | primary type on dark |
| `--abs-bg` | `#060608` | canvas / ground |
| `--acc-teal` | `#01e69d` | healthy / verified / flowing |
| `--acc-amber` | `#f5c61e` | warning / silent-failure / cost |
| `--acc-blue` | `#2e9bf0` | informational / transport |

Type: **Barlow** (body + display), **Barlow Semi Condensed** (labels, eyebrows, dense table headers), **JetBrains Mono** (code, IDs, ARNs, field names).

Logos — embed, never redraw:
- `/Users/mherbert/.claude/projects/-Users-mherbert/memory/assets/abstract-logo-white.svg`
- `/Users/mherbert/.claude/projects/-Users-mherbert/memory/assets/abstract-logo-black.svg`
- `/Users/mherbert/.claude/projects/-Users-mherbert/memory/assets/abstract-logo-mark.svg`

---

## 1. Critique of the current covers

Assessed by rendering and **viewing** all five PNGs at
`/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/assets/notion/`, plus a font probe.
Findings are ordered by severity. Each is evidence-backed, not impression.

### 1.1 CRITICAL — the brand typeface never rendered. Every shipped cover is Helvetica Neue.

`gen_covers.py` sets `font-family="Barlow Semi Condensed, Barlow, Helvetica Neue, Arial, sans-serif"`.
Neither brand font is installed on this machine:

```
$ fc-list | grep -ci barlow          -> 0
$ fc-match "Barlow"                  -> Verdana.ttf: "Verdana"
$ fc-match "Barlow Semi Condensed"   -> Verdana.ttf: "Verdana"
$ fc-match "JetBrains Mono"          -> Andale Mono.ttf: "Andale Mono"
$ fc-match "Helvetica Neue"          -> HelveticaNeue.ttc  (PRESENT)
```

The stack therefore silently falls through to its **third** entry. Proved with a positive control —
a probe SVG rendering the brand stack against a plain `Helvetica Neue, Arial` stack at identical
size/weight/tracking produced **pixel-identical glyphs and identical advance width (~965px)**.
So the fallback stack, which the README presents as a safety feature, is in fact the failure:
it made a missing-font error look like a successful render for five covers.

**This invalidates README design rule #3.** The README says *"titles are downscaled when long — a
character-count estimate under-counts wide glyphs (C, O, D, B, G), so 'CLOUD ONBOARDING' collided
with the motif twice before landing at 62px."* The glyphs were not misestimated; they were the
**wrong typeface**. Helvetica Neue is materially wider than Barlow Semi Condensed (a semi-condensed
grotesque). The 62px downscale is a workaround for a bug, and once Barlow is installed it becomes
actively harmful — the hub title will render visibly smaller and weaker than its four siblings for
no reason.

**Fix, in order:** (1) install the fonts (`brew install --cask font-barlow
font-barlow-semi-condensed font-jetbrains-mono`); (2) make the generator **fail loudly** rather than
degrade — assert `fc-match "Barlow Semi Condensed"` actually returns a Barlow face and `sys.exit`
if not, exactly as it already does for the missing logo mark; (3) delete the per-cover `size`
override and set all five to one size; (4) better still, **convert display text to outline paths**
so the PNG is font-independent and reproducible on any machine or CI runner.

### 1.2 CRITICAL — the accent colour is ~2% of the frame, so the covers do not differentiate

Per-cloud identity is carried only by: two low-opacity radial glows, a 3px 286px rule, and hairline
motif strokes. Everything structural — the mark, the title, the grid — is pink or white in all five.
Consequences visible in the renders:

- **The mark dominates and it is always pink.** At `scale(1.22)` it occupies ~215×185px with a
  greater cap-height than the 80px title, and it is the most saturated, highest-chroma object on the
  canvas. The eye lands on the logo, not on the subject. On a *page cover*, the subject (which
  cloud) must win; the logo is a signature, not the headline.
- **OCI is indistinguishable from the hub.** OCI's accent `#E8005D` sits beside brand pink
  `#FF216B` — no perceptual separation. At sidebar-thumbnail size, `cover-oci` and `cover-hub`
  are the same image.
- The only genuinely differentiating element is the sub-line text, which is unreadable at
  thumbnail scale. **Colour-coding that occupies 2% of the frame is not colour-coding.**

### 1.3 MAJOR — the composition will not survive Notion's crop, and 40% of the canvas is dead

All content sits between y≈180 and y≈360 of 600. The band's optical centre is y≈270 against an
image centre of y=300 — biased 30px high — and **everything below y≈380 is empty** (~37% of the
image). Two failures follow:

- The 5px three-stop gradient bar at `y = H-5` is at the extreme bottom edge. It is guaranteed to
  be cropped away in any shallow Notion band, so it is pure cost: it never renders for a reader,
  and on AWS it renders pink→amber→deep, a three-colour stripe that reads off-brand. **Delete it.**
- The README's own rule says composition should sit "in the middle ~55%". The renders do not comply
  — they occupy the middle 30% biased upward. The rule is right; the implementation drifted.

`unverified:` the exact crop ratio Notion applies. The safe engineering response is not to guess it
but to **stop needing to know**: place all content inside a vertical safe band and make the outer
region carry nothing load-bearing. Better still, generate at Notion's real aspect for a wide banner
rather than 1500×600 and hope.

### 1.4 MAJOR — the pipeline motif is too small to be a counterweight, and its variable count is noise

- **Scale.** The motif is ~260×140px — about 4% of the canvas — sitting at x 1178–1440. Beside an
  80px wordmark it reads as a stray schematic, not a compositional counterweight. On AWS and OCI
  there is a ~600px void between the end of the subtitle and the motif. The layout is: heavy left
  cluster → enormous hole → tiny right artifact. Nothing holds the right edge.
- **The count encodes nothing.** `n` varies 2–6 per cloud (AWS 4, Azure 5, GCP 6, OCI 2). A reader
  cannot decode it, because it does not mean anything — AWS is not "4 sources". The README rightly
  says *"meaningless decoration is worse than none"*, then ships a parameter that is exactly that.
  The fan's *shape* is meaningful (many→one); its *count* is arbitrary.
- **At n=2 the metaphor breaks outright.** Look at `cover-oci`: two near-straight strokes converging
  read as a sideways chevron or a fish, not as fan-in. A motif whose legibility depends on its
  parameter is not yet a mark. **Fix: fix `n` at 5 for every cloud** and let the fan become a stable,
  recognisable brand device. Consistency is what makes a motif readable; variation destroys it.

### 1.5 MAJOR — four stacked full-bleed washes multiply into off-brand mud

The background is four full-canvas layers: `bg` linear gradient, `grid` pattern, `glow`, `glow2`.
On `cover-aws` the result is directly visible: amber glow over a pink-tinted grid over a
near-black maroon base yields a **dull sepia-brown left half**. Brown is not in the palette. Amber
over pink is the specific collision; `#f5c61e` at 0.30 opacity across `#E8005D` at 0.12 across a
`#1a0a16` base is a colour-mixing accident, not a decision.

The 48px grid at `#FF216B` opacity 0.10 is also the wrong texture: dense enough to read as
compression noise rather than structure, and it is the single element that makes the covers feel
like a generic dark "tech template". **Fix:** at most two washes — one directional gradient plus one
accent glow; drop the second glow entirely; either remove the grid or drop it to ~0.04 and widen it
to 96px so it reads as architecture rather than noise. Never let an accent glow overlap a pink glow.

### 1.6 MODERATE — hierarchy inside the text block is flat and carries no wayfinding

Every cover says the same three things in the same three slots: mark, title, dot-separated subtitle.
There is no eyebrow/kicker and no page-type signal, so nothing distinguishes a runbook from a
reference from a decision guide. The covers are interchangeable wallpaper, not navigation. Title
80/700 → subtitle 27/400 at 80% is a reasonable 2.96:1 ratio, but two levels is not a hierarchy.
**Fix:** add a third level — a small Barlow Semi Condensed uppercase eyebrow above the rule carrying
the page *type* (`RUNBOOK` / `REFERENCE` / `DECISION` / `TROUBLESHOOTING`), tinted with the accent.
That is the element that turns a cover into wayfinding.

### 1.7 MODERATE — lockup spacing is cramped inside and unresolved outside

The mark spans x 92→~307; the title starts at x=318. An **11px** gap between mark and 80px type,
while 600px of void sits to the right. Tracking of `6` on 80px semi-condensed caps also over-opens
"ORACLE CLOUD" to ~700px so it reads as two disconnected words. **Fix:** mark→title gap of at least
0.5× cap-height (~40px); tracking 2–3, not 6, once Barlow is in (condensed faces need less
tracking, not more); and give the right side real structure instead of a void.

### 1.8 What is genuinely right and must be kept

Credit where due — do not regress these:

- **The official mark is read from the canonical SVG and embedded, never redrawn.** Correct, and the
  generator hard-exits if the file is missing. Extend that same fail-loud discipline to fonts.
- **No vendor logos.** Correct call, legally and visually. Section 5 keeps that constraint and
  makes the identity system stronger rather than weaker.
- **Generated, not hand-drawn, with the rules written down.** The README documents rules learned by
  *looking at output*. That is the right method; two of its conclusions were simply mis-diagnosed.
- The dark ground, the single-accent-per-page intent, and the many→one pipeline idea are all sound.
  The problems are execution: wrong font, too-timid accent, dead canvas, muddy stacking.

### 1.9 Post-fix verification — fonts installed, covers re-rendered, prediction measured

The recommendation in 1.1 was executed rather than left as advice.

```
$ brew install --cask font-barlow font-barlow-semi-condensed font-jetbrains-mono
$ fc-match "Barlow Semi Condensed" -> BarlowSemiCondensed-Regular.otf: "Barlow Semi Condensed"
$ fc-match "Barlow"                -> Barlow-Regular.otf: "Barlow"
$ fc-match "JetBrains Mono"        -> JetBrainsMono-Regular.ttf: "JetBrains Mono"
$ python3 assets/notion/gen_covers.py   -> re-rendered all five
```

**The width claim in 1.1 was a prediction; it is now measured.** A probe rendering
`CLOUD ONBOARDING` at 80px/700 in both faces at identical tracking:

| Face | tracking | advance width | ratio |
|---|---|---|---|
| Helvetica Neue | 6 | ~955px | 1.00 (what shipped) |
| Barlow Semi Condensed | 6 | ~743px | **0.78** |
| Barlow Semi Condensed | 2 | ~687px | **0.72** |

So Barlow Semi Condensed is **~78% of the shipped width** at equal size and tracking, and ~72% at
the corrected tracking. Confirmed, with a number.

**The 62px downscale is now measurably wrong.** Viewing the re-rendered `cover-hub.png`: the title
in real Barlow occupies x 320→885 (565px) and reads visibly smaller and weaker than its four 80px
siblings — the exact regression predicted. At 80px in Barlow SC the same string would end at
x≈1049 against a motif starting at x=1178, i.e. **129px of clearance**. It fits. Delete the
per-cover `size` override and set all five to 80px.

**Everything else in this critique survives the font fix**, because none of it was a font problem:
the dead lower 37% of canvas, the cropped bottom rule, the 2%-of-frame accent, the pink mark
out-shouting the subject, OCI ≈ hub at thumbnail size, the amber-over-pink mud, the n=2 broken
metaphor, the 11px lockup gap, and the missing third type level are all still present in the
re-rendered files. The font was the invisible bug; these are the visible ones.

---

## 2. The visual system, mapped to what Notion can actually express

### 2.0 The boundary, stated plainly

**Notion's native blocks cannot render a single brand hex.** Block colour and background colour
come from a fixed nine-value palette (`gray, brown, orange, yellow, green, blue, purple, pink, red`
+ `_bg` variants) and there is no custom CSS, no custom font, and no layout grid. Therefore:

| Surface | Brand-exact? | What it can carry |
|---|---|---|
| Generated cover / diagram images | **Yes** | full palette, Barlow, JetBrains Mono, the official mark |
| HTML block (`<embed>` of an attached file) | **Yes** | real CSS, Google-Fonts Barlow, gradients — see §4 |
| Uploaded image page icons | **Yes** | full palette, at ~16px silhouette scale |
| Native callouts / block colours | **No** | *semantics only* |
| Native headings, tables, dividers | **No** | *structure only* |

The consequence is the organising principle of this whole system: **native Notion carries meaning;
generated images carry the brand.** Do not try to make a callout look Abstract-pink — Notion's pink
sits close enough to `#FF216B` to read as a botched match, which is worse than an honest semantic
colour. Colour in native blocks is a *code*, not a decoration.

### 2.1 Page icon convention

Grounded in the real structure from `docs/design/ux-information-architecture.md`: one hub
(`3c8d880f-e2a2-813a-a9e0-ff8977af4a54`), seven path pages that are **database rows** in
`collection://d297b868-c9ae-4bda-82bc-78555f414171`, four clouds, plus the contributor Registry
currently glued to the hub's bottom.

**Two tiers, because they solve two different problems.**

**Tier 1 — the four cloud surfaces get uploaded image icons.** Notion accepts an uploaded image as
a page icon, not just emoji. This is the only way to put brand-exact colour into the sidebar, and
it is where per-cloud identity has to live (§1.2 showed the covers currently fail at exactly this
scale). 128×128 PNG, transparent ground, one accent per cloud, **silhouette-distinct by outline
alone** — see §5 for the forms. Emoji cannot do this job because there is no emoji that means
"Event Hub".

**Tier 2 — every other page gets an emoji, chosen so the sidebar reads *page type* at a glance.**
Cloud identity is already carried by the parent; repeating it wastes the icon. The icon's job on a
leaf page is to answer "what kind of thing is this".

| Icon | Page type | Why this glyph |
|---|---|---|
| *(image)* | The hub | the official mark — brand signature at the root, nothing else earns it |
| 🪣 | Object-store transport path (AWS S3 + SQS) | bucket, literal and unmistakable |
| 📡 | Stream/hub transport path (Azure Event Hubs, Kinesis, OCI Streaming) | one glyph for the whole streaming family |
| 🔀 | Router / fan-out path (GCP Log Router, aggregated sink) | splitter reads as routing, not as transport |
| 🔌 | Connector path (OCI Service Connector Hub) | a connector, distinct in outline from 📡 |
| ⚠️ | Silent-failure catalogue | the 65-entry corpus; the one warning glyph in the system |
| 💸 | Cost & sizing | matches the `Surprise cost line` property |
| 🧱 | Org-scale / foundation | StackSets, org trails, aggregated sinks |
| 🔑 | Prerequisites & permission scope | the IA calls this "the IP" — it earns a distinct icon |
| 🧪 | Provenance & evidence | how a claim was graded |
| 📐 | Reference architecture | drawings, not procedures |
| 🗄️ | Registry / contributor surface | internal-only; visually separates from reader pages |

**Rules that make this survive contact.**

1. **One glyph, one meaning, forever.** A second page using 🪣 for something that is not object
   storage destroys the whole convention. Icons are a namespace, not decoration.
2. **Silhouette-legible only.** Sidebar icons render at roughly 16px. Everything above was chosen
   because its *outline* is distinct — 📡 vs 🔌 differ in shape, not just colour. Rejected for
   16px illegibility: 🛰️ (reads identical to 📡), 🗂️ vs 🗄️ (indistinguishable), any flag,
   any glyph with internal detail smaller than ~3px at 16px.
3. **Never colour-only.** Two icons must never differ solely by hue; a red-green colour-blind
   reader and a 16px render both defeat that.
4. **Status never goes in the icon.** `Trust score`, `Ready to quote`, `Gap`/`Workaround` are
   database properties and belong in badges and views (§3, P2-7). An icon that changes when health
   changes makes the sidebar unlearnable.

### 2.2 Callout colour semantics — six meanings, and an explicit ban list

The current hub uses roughly eight colours inconsistently. Nine colours are available and only six
meanings exist, so the slack itself is the drift vector. **The fix is not just assigning the six —
it is naming the three that are forbidden.** A convention that lists only what is allowed always
drifts back; one that names what is banned does not.

| Meaning | Notion colour | Emoji | Use when | Never for |
|---|---|---|---|---|
| **DANGER** | `red_bg` | 🛑 | irreversible, data-loss, blast-radius, or "this deletes the parser" | ordinary mistakes, anything recoverable |
| **SILENT FAILURE** | `orange_bg` | 🕳️ | every surface reports healthy and zero events arrive | loud errors — those are DANGER or INFO |
| **COST** | `yellow_bg` | 💸 | a bill surprise; the `Surprise cost line` | performance or quota limits |
| **RECOMMENDED** | `green_bg` | ✅ | the sanctioned path, the thing to actually do | "it worked in a lab" |
| **INFO** | `blue_bg` | ℹ️ | neutral context, mechanism, why-it-is-so | anything actionable |
| **GAP** | `gray_bg` | 🚧 | honestly not built / not verified yet; `Gap`, `Workaround`, `unverified:` | things that exist but are hard |

**Banned outright: `purple`, `pink`, `brown`.**

- **`pink`** is banned because it is the one colour that *nearly* matches `#FF216B`. A near-miss
  beside a brand-exact generated image reads as a mistake; an honest semantic colour does not.
  Brand pink lives in images and the HTML block, never in a native block.
- **`purple`** and **`brown`** are banned because they carry no meaning in this domain. They exist
  only to be reached for when someone wants "another colour", which is precisely the drift.

**Two structural rules.**

- **DANGER and SILENT FAILURE are different colours on purpose.** Red means *this will hurt you if
  you do it*. Orange means *you will believe you are fine and you are not*. Those are different
  reader actions — verify vs. don't-touch — so they must not share a colour. Silent failure is the
  corpus's most differentiated editorial position (65 catalogued entries); it earns its own slot.
- **Colour and emoji always travel together.** Colour is unavailable to a colour-blind reader and to
  anyone reading an exported PDF; the emoji is the redundant channel. A callout with the right
  colour and no emoji is non-conforming.

### 2.3 Cover art per page type and per cloud

Two axes, one grid. The cover answers *where am I* and *what kind of page is this* before a word is
read.

| Page type | Ground | Accent | Motif | Eyebrow text |
|---|---|---|---|---|
| Hub | `#060608` + pink field | `#FF216B` | full fan-in, n=5 | `CLOUD ONBOARDING` |
| Cloud landing (×4) | `#060608` + accent field | per-cloud (§5) | fan-in **plus the cloud's transport form-mark** | `AWS` / `AZURE` / `GOOGLE CLOUD` / `ORACLE CLOUD` |
| Path page (×7) | `#060608`, quieter field | per-cloud, 60% opacity | the named transport chain, small | `PATH · <TRANSPORT>` |
| Silent failures | `#060608` | `#f5c61e` amber | the green-board fragment (§3 P0-1) | `SILENT FAILURES` |
| Cost & sizing | `#060608` | `#f5c61e` amber | a stepped volume ramp | `COST` |
| Org-scale | `#060608` | `#01e69d` teal | OU tree with one dashed new node | `ORG SCALE` |
| Registry (internal) | flat `#0e0a11`, **no glow, no motif** | `gray` | none | `INTERNAL · REGISTRY` |

**The Registry cover is deliberately ugly.** It is the contributor surface. Making internal pages
visually plain is the cheapest possible guard against the IA's finding that internal provenance
grading and Claude-session instructions are currently on the reader's front door: if internal pages
never look like reader pages, a mis-filed page is visible from the sidebar.

**Corrections applied to every cover, from §1:**

- **Third type level.** eyebrow (Barlow Semi Condensed, 22px, uppercase, tracking 4, in the accent)
  → 3px rule → title (Barlow Semi Condensed 80px/700 white, tracking 2) → subtitle (Barlow 27px,
  `#FFE3EE` at 80%). Four levels, and the eyebrow is what turns a cover into wayfinding.
- **One size for all titles.** 80px everywhere. The 62px override is deleted (measured in §1.9).
- **Vertical safe band.** All content inside y 150–450 of 600, optically centred on y=300.
  Nothing load-bearing outside it. The bottom gradient bar is **deleted** — it is always cropped.
- **Accent gets real area.** Target ≥15% of pixels carrying the accent, not 2%: the eyebrow, the
  rule, the form-mark, the motif, and a single large low-opacity accent field. One accent per
  composition — never two chromatic glows.
- **At most two background washes.** One directional gradient + one accent radial. `glow2` is
  deleted. Grid either removed or at 0.04 opacity on a 96px pitch.
- **The mark shrinks and moves.** `scale(0.75)`, cap-height at or below the title's, and a
  ≥40px gap to the title. It is a signature, not the headline.
- **Motif count fixed at n=5** for every cloud. A motif whose legibility depends on a parameter is
  not a mark (§1.4, OCI at n=2).

### 2.4 Typographic hierarchy using only H1/H2/H3, bold and toggle headings

**H1 is never used in the body.** Notion already renders the page title as the largest thing on the
page; a body H1 competes with it and flattens the hierarchy. The page title *is* the H1.

| Level | Job | Hard rule |
|---|---|---|
| Page title | the one thing this page answers | a noun phrase, ≤ 8 words |
| **H2** | the questions a reader arrived with | **max 6 per page.** Phrase as a question or an answer — `Does this cover accounts we create later?` not `Scope` |
| **H3** | steps or cases inside one H2 | only when there are ≥2 siblings. A lone H3 is a bold line |
| **Toggle H2/H3** | everything true but not needed on first read | **closed by default** |
| **Bold** | the one clause per paragraph that survives skimming | one bold run per paragraph, never a whole sentence |
| `inline code` | every identifier a reader might paste | if it is pasteable, it is code — `IsLogging`, `treat_missing_data`, ARNs, CLI flags |
| *italic* | reserved for `unverified:` caveats only | never for emphasis — italics are weak on a dark ground and at small sizes |

**The toggle heading is the single most important tool here**, and it is the direct fix for the IA's
central finding that *"roughly half the hub by length is meta-documentation about the documentation
pipeline."* The Registry content, the provenance-tier explainer, the rate-limit notes and the
formula gotchas are all real and worth keeping — they simply must not be *open* on a reader's front
door. A closed toggle heading costs one line of vertical space and loses nothing.

Progressive disclosure, as a default: **answer, then evidence, then caveats.** The answer is plain
text under the H2. The evidence goes in a toggle. The caveat goes in a `gray_bg` GAP callout.

### 2.5 Table conventions — when a table earns its place

A table earns its place only when **all four** hold:

1. ≥3 rows, and
2. ≥2 columns, and
3. every cell in a given column is the *same kind of thing* (all costs, all CLI flags, all verdicts), and
4. the reader's question is **comparative** — "which of these…", "how do they differ".

If any fails, use something else:

| Situation | Use instead | Why |
|---|---|---|
| 2 columns of label → value | bulleted list, or database properties | a 2-column table is a list wearing a costume |
| one row | a sentence | a table with one row hides its own content |
| >5 columns | split it, or make it a **database view** | Notion tables scroll horizontally and die on mobile |
| the answer is causal ("because X, do Y") | prose | tables cannot express *because* |
| reference material consulted rarely | **toggle** containing the table | keeps the page skimmable |
| rows are entities that exist in the database | **linked database view** | never retype database content into a static table |

**That last row is the most important convention in this document.** The IA's finding was that
"nearly all of the navigation this hub needs already exists as data and is simply not being
rendered" — 18 properties and 4 formulas including `Covers future accounts`, `Surprise cost line`,
`Trust score` and `Ready to quote`. A static table duplicating any of that is worse than nothing: it
goes stale silently, and it competes with the view that is actually correct. **If a fact is a
database property, render the database.**

Two formatting rules: **the column the reader scans first goes leftmost** (for silent failures that
is the green surface, not the service name — the reader is looking up what lied to them), and the
first column stays ≤24 characters so nothing wraps.

### 2.6 Divider and whitespace rhythm

- **A divider means "the audience or the mode just changed."** Not "a new heading started" — the
  heading already does that. Reader-facing → internal, or explanation → procedure. A divider under
  every H2 is texture, and texture between every section reads as noise.
- **Never two dividers within one screen.** If you need that many, you need a toggle or a subpage.
- **H2 → lede → content.** Every H2 is followed by one plain unbolded sentence saying what the
  reader is about to look at, *before* any table, callout or diagram. Never `## Heading` immediately
  followed by a table; the reader hits a grid with no idea what it compares.
- **Max two consecutive callouts.** Three stacked callouts is a wall nobody reads and it destroys the
  colour code — when everything is coloured, no colour signals. Convert to a table or a toggle list.
- **One empty paragraph before each H2.** Notion's default H2 top margin is tight on a dark ground.
- **A diagram is followed by its one-sentence claim, never preceded by it.** The picture is the
  argument; the sentence is the caption that confirms the reader saw the right thing.

---

## 3. New illustrations to generate — concrete SVG specs

Grounded in `docs/reviews/silent-failures-and-tuning.md` (65 entries: AWS 30 / Azure 21 / GCP 11 /
OCI 3, plus 11 tuning entries) and `docs/reviews/org-scale-patterns.md`. These are not generic
pipeline art; each one draws a specific finding the corpus already proved.

**Shared drawing standard — applies to all.**

- Ground `#060608`. Type: Barlow Semi Condensed (labels/eyebrows), Barlow (captions), **JetBrains
  Mono for every identifier, field name, CLI flag and value**. Never set an identifier in Barlow.
- Semantic colour, identical to §2.2 so the diagrams and the callouts agree:
  `#01e69d` teal = healthy / flowing / verified · `#f5c61e` amber = silent failure / cost /
  the-thing-that-lied · `#FF216B` pink = Abstract, and the real check to run ·
  `#2e9bf0` blue = transport in motion · `#FFFFFF` primary label · white at 55% = secondary.
- **One accent dominates each drawing.** Never three chromatic accents at equal weight.
- Minimum type size **16px at native resolution** — these are read inline in Notion at roughly 55%
  of native width, so 16px native ≈ 9px on screen. Nothing smaller survives.
- Stroke weights: 3px for the load-bearing path, 1.5px for context, 1px for the grid. No hairlines.
- **Every diagram states its claim in a caption band at the bottom** — one sentence, Barlow 20px,
  white at 70%. A diagram that needs the surrounding prose to be understood has failed.
- Generate via SVG → `rsvg-convert`. Same fail-loud font assertion as the covers (§1.1).
- No vendor logos anywhere (§5).

### P0-1 — `diagram-green-board.svg` · 1600×900 · **highest priority**

*The single most differentiated asset in the corpus.* The silent-failures review found one
structural pattern behind all 15 primary AWS entries: **a configuration field is being read as a
health field.**

- **Left two-thirds — "the board".** Five status tiles in a 2×3 grid (one cell empty), each drawn as
  a rounded rect, `#0e0a11` fill, 1.5px teal border, with a filled teal dot and a JetBrains Mono
  line: `IsLogging: true` · `State: ENABLED` · `DeliveryStreamStatus: ACTIVE` ·
  `FlowLogStatus: ACTIVE` · `access_logs.s3.enabled: true`. All five unambiguously, calmly green.
- **Centre — the pipe.** A single 3px horizontal path leaving the board toward the right. It must be
  **amber and dashed with a visible break** (`stroke-dasharray="14 10"`, and one 60px literal gap
  mid-run). This is the whole idea: the tiles are solid, the pipe is not.
- **Right third — the destination.** A pink-bordered rounded rect labelled `ABSTRACT`, containing a
  single `0` set in Barlow Semi Condensed at 180px/700 white, with `events received` beneath at 20px.
  The `0` must be the largest object in the frame.
- **Bottom strip — the real check.** A `#0e0a11` band, pink 1.5px top rule, eyebrow
  `THE FIELD THAT ACTUALLY ANSWERS IT`, then five JetBrains Mono chips in pink:
  `LatestDeliveryError` · `DeliverLogsErrorMessage` · `accessPolicy` · freshness metric ·
  `test-event-pattern`.
- **Caption.** "Every surface is green. Zero events arrive. The green field answers *is it switched
  on* — never *is data arriving*."
- **Must communicate at a glance:** green ≠ flowing. If a viewer takes only one thing from the
  entire hub, this is it.

### P0-2 — `diagram-path-{aws,azure,gcp,oci}.svg` · 1600×620 each · 4 files

The canonical sources → transport → Abstract chain, **with the silent-failure points marked on it.**
Marking the failures is what makes this information rather than decoration, and it is the reason this
outranks a prettier generic pipeline.

- **Fixed 5 sources** on the left as teal dots with Barlow Semi Condensed labels, fanning via bezier
  into one junction — the corrected motif from §1.4, same geometry in all four so the four read as
  one family.
- **Named stages** as chevron-linked boxes, blue 1.5px borders, JetBrains Mono labels. Not generic:
  - AWS — `services → CloudTrail / VPC Flow / ELB → S3 → Event Notification → SNS → SQS → Abstract`
  - Azure — `resources → Diagnostic Settings → Event Hub namespace → Event Hub → Abstract`
  - GCP — `projects → Log Router sink → Pub/Sub topic → subscription → Abstract`
  - OCI — `services → Service Connector Hub → Streaming → Abstract`
- **Silent-failure markers.** A hollow amber diamond (18px, 2.5px stroke) sits *on the hop* where
  the review says failure hides, each with a small amber `SF-xx` tag keyed to the catalogue. AWS
  carries the most markers, OCI the fewest — which is honest and self-documenting.
- **Abstract terminus** is the only pink object.
- **Caption.** "N documented silent failures on this path. The amber diamonds are where the pipeline
  reports healthy and nothing arrives."
- **Must communicate at a glance:** the shape of my path, and which hops lie to me.

### P0-3 — `diagram-org-scope.svg` · 1600×900

Answers the question `org-scale-patterns.md` names as the customer's first: *"can you deploy to all
our accounts at once, and will accounts we create later be included automatically?"*

- **Three columns**, each a distinct mechanism with its own OU tree:
  1. `DEPLOY INTO EVERY ACCOUNT` — StackSets, service-managed + auto-deployment
  2. `ONE SERVICE LOGS FOR EVERY ACCOUNT` — organization trail
  3. `MANAGED LAKE` — Security Lake
- Each tree: a management-account node, two OUs, three existing accounts (solid teal 1.5px), and
  **one new account drawn in dashed teal, labelled `created tomorrow`** — the visual crux.
- **Verdict chip** at the top of each column: `AUTO` on teal fill / `MANUAL` on amber fill. Large,
  readable at thumbnail size. This is the answer an SE reads off in under ten seconds.
- **Two amber trap footnotes**, drawn as small amber-bordered chips beneath column 1, because both
  are documented blast-radius surprises:
  `parameter overrides do not follow to future accounts` ·
  `account-level filters are ignored once auto-deployment is on`
- **Caption.** "Two of three mechanisms cover tomorrow's account with nothing re-run — and the one
  that does has two documented traps."

### P1-4 — `diagram-insufficient-data.svg` · 1200×520

One precise, quotable idea from SF-A01 that deserves its own picture: **the metric is not zero, it
is absent**, so the alarm never fires.

- **Left panel — the default.** A gauge/dial rendered in flat gray, needle absent, state label
  `INSUFFICIENT_DATA` in gray JetBrains Mono. Beneath, a chart frame with labelled axes and **no
  plotted line at all** — an empty plot area, not a line at zero. Annotation in amber:
  `TriggeredRules is not emitted as 0 — it is not emitted`.
- **Right panel — the fix.** Same dial in amber, state `ALARM`, with the one-line diff in JetBrains
  Mono, pink: `treat_missing_data = breaching`.
- A dividing pink chevron between panels reading `THE ONE-LINE FIX`.
- **Caption.** "An alarm on `TriggeredRules < 1` sits in `INSUFFICIENT_DATA` forever. Missing data
  must be treated as failure, not as OK."
- **Must communicate at a glance:** absence of a metric is not the same as a metric reading zero.

### P1-5 — `chart-silent-failure-density.svg` · 1200×420

- Horizontal bars, direct value labels at the bar end, **no legend, no gridlines**: AWS 30 ·
  Azure 21 · GCP 11 · OCI 3, of n=65.
- **Single-hue amber ramp** by value (dataviz discipline: one variable, one hue). Row labels are the
  per-cloud **form-marks** from §5 plus the vendor name in type — which is what makes the icon
  system pay off twice.
- **Honest caveat in the subtitle, not the footnotes:** "Counts reflect research depth and documented
  surface area — not relative product quality." Without that line the chart makes a claim the corpus
  does not support, and shipping it would be a credibility loss, not a gain.
- **Caption.** "65 documented silent failures. The distribution follows how much of each pipeline you
  are expected to assemble yourself."

### P1-6 — `diagram-permission-handoff.svg` · 1400×700

The IA calls prerequisites *"the IP"* and notes they are buried three navigations deep. This draws
the **humans**, which is the part no vendor diagram shows and the part that actually blocks projects.

- **Three horizontal swim lanes:** `CLOUD / DEVOPS ADMIN` · `SECURITY / TENANT ADMIN` · `ABSTRACT`.
- Ordered steps as numbered pink chips within lanes, with arrows **crossing** lanes at each handoff.
  Every crossing is where a project stalls, so each crossing gets a small amber `HANDOFF` tag.
- **Call out the known blocker explicitly**, in an amber-bordered box straddling the top two lanes:
  the External ID must be minted once and used by both sides — the console regenerates it on each
  pass, so two different people never agree on the value.
- **Caption.** "Nothing starts until two different people hold two different rights. This is the
  handoff that stalls onboarding."

### P2-7 — `badge-provenance.svg` · 960×200 (sheet of 3 chips + 3 status chips)

The IA identifies provenance as "the credibility backbone" and says it should render as a per-row
badge rather than a front-door explainer. Small, high-leverage.

- Six pill chips, 44px tall, JetBrains Mono 18px uppercase, each exported individually too:
  `PRIMARY` (teal fill, dark text) · `SCHEMA-REVIEWED` (amber outline, amber text) ·
  `UNVERIFIED` (gray outline, gray text) · `READY TO QUOTE` (teal outline) · `GAP` (gray fill) ·
  `WORKAROUND` (amber fill, dark text).
- Deliberately austere — these appear inline beside content and must never out-shout it.

### P2-8 — `icons-cloud-forms.svg` + 4× `icon-{aws,azure,gcp,oci}.png` · 128×128 each

The §5 form-marks, exported as page icons. Sheet version shows all four at 16 / 32 / 128px so the
16px silhouette claim in §2.1 is verified by looking rather than asserted.

### Priority rationale

**P0-1 first** because it is the one drawing that is *ours* — no vendor and no competitor publishes
it, it encodes 65 entries of original research in one image, and it converts the corpus's editorial
position into something a reader absorbs in two seconds. **P0-2 next** because seven path pages are
the product and they currently have no diagram at all. **P0-3 third** because it answers the
first question every customer asks, and the IA found that answer currently takes a 90-second read.
P1s deepen credibility; P2s are polish that makes the database views legible.

---

## 4. The HTML-block hero

**Built, rendered and verified — not specified.** The file is at
`/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/assets/notion/hero.html`
(11.5 KB, self-contained). It must be a real file because a Notion HTML block needs something
**attachable**: you upload the file and render it via `<embed>`. HTML that lives only inside a
markdown fence cannot be attached to anything.

### 4.1 Design decisions, and why each one is a constraint rather than a preference

**Committed dark. No `prefers-color-scheme` swap.** This is deliberate and it is the opposite of
normal artifact practice. `prefers-color-scheme` tracks the **operating system**, while Notion has
its own independent light/dark toggle, and the HTML block renders in a **separate iframe document**.
So a theme swap here would desync: a reader on a light OS viewing Notion in dark mode would get a
white hero inside a dark page. `#060608` is the brand ground regardless, so committing to dark is
both correct for the brand and the only choice that cannot desync.

**No `vh`, anywhere.** Verified: `grep -n "vh" hero.html` returns exactly one hit and it is the
comment saying so. The embed height is whatever the reader drags the block handle to, so any
viewport-height unit is meaningless. All vertical rhythm is `clamp(px, vw, px)` — width is knowable,
height is not.

**Legible from ~220px to unbounded.** Verified by rendering in a real headless Chrome inside an
iframe at 220px and 300px and looking at the result. Natural height at 900px wide is ≈262px.
**Degradation order was designed and confirmed:** at a 220px drag the JetBrains Mono breakdown
footer is the only thing clipped — the mark, eyebrow, title, rule, subtitle and the full four-up KPI
strip all survive. The least important element is the one that dies first, which is the whole point.
Above natural height the surplus shows `#060608` body background, so it reads as continuous brand
ground rather than as a gap.

**The mark is inlined as `<svg>`, read from the canonical file.** The iframe has no access to the
repo, so a file reference would silently 404. The gradient `id` is rewritten `abm-grad` →
`absHeroGrad` on inline to prevent an id collision with anything else in the host document — a real
failure mode when two inlined SVGs share a gradient id.

**Alignment fix found by looking.** The first render centred the mark on the whole text block, which
dropped it to the subtitle's baseline and made it look detached. It is now `align-items:flex-start`
with a `margin-top` that optically aligns it to the title's cap-height.

**Only external host is Google Fonts.** Verified: `grep -oE 'https?://[a-z0-9.]+'` returns exactly
`fonts.googleapis.com` and `fonts.gstatic.com`. Every family carries a real fallback stack
(`"Barlow Semi Condensed","Barlow","Helvetica Neue",Arial,sans-serif`), so a blocked-CDN render
degrades to a system grotesque instead of breaking — the §1.1 lesson applied where a silent fallback
is genuinely the right behaviour, because here there is no build step that could fail loudly.

**Two background washes, not four** (§1.5): one radial pink field plus one directional gradient. The
grid is a 96px CSS-gradient hairline pair at 0.04 — architecture, not noise. The brand three-stop
rule sits on the **top** edge, never the bottom, because the bottom is what gets cropped or
obscured.

**KPI numbers use the accent scale semantically**, not decoratively: white `4` clouds, teal `7`
paths (healthy/available), amber `65` silent failures (the warning colour, matching §2.2), blue `11`
tuning entries. All four figures are grounded in `docs/reviews/silent-failures-and-tuning.md`.

`unverified:` **whether HTML blocks render on *published* Notion Sites.** This is not resolved by
guessing. The mitigation is designed in: every fact the hero displays also exists as native Notion
content, so if the block renders blank on a published Site the page loses its hero and loses no
information. **Test before shipping externally** — publish one page with the block and load it in a
logged-out browser.

### 4.2 The hero, in full

```html
<title>Cloud Onboarding</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Barlow:wght@400;500;600&family=Barlow+Semi+Condensed:wght@600;700&family=JetBrains+Mono:wght@500&display=swap" rel="stylesheet">
<style>
  /* Abstract Security — Notion HTML-block hero.
     Committed dark: #060608 is the brand ground, and prefers-color-scheme tracks the OS,
     not Notion's own light/dark toggle, so a theme swap here would desync from the page. */
  :root{
    --pink:#FF216B; --mid:#E8005D; --deep:#C2004C;
    --white:#FFFFFF; --bg:#060608;
    --teal:#01e69d; --amber:#f5c61e; --blue:#2e9bf0;
    --ink:#FFFFFF; --ink-2:rgba(255,255,255,.62); --ink-3:rgba(255,255,255,.40);
    --hair:rgba(255,255,255,.10);
    --sans:"Barlow","Helvetica Neue",Helvetica,Arial,system-ui,sans-serif;
    --cond:"Barlow Semi Condensed","Barlow","Helvetica Neue",Arial,sans-serif;
    --mono:"JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  }
  *{box-sizing:border-box}
  html,body{margin:0;padding:0;background:var(--bg);}
  body{
    font-family:var(--sans); color:var(--ink);
    -webkit-font-smoothing:antialiased; text-rendering:optimizeLegibility;
    /* No vh anywhere: the embed height is whatever the reader drags the block to. */
    overflow-x:hidden;
  }
  .hero{
    position:relative; overflow:hidden;
    background:
      radial-gradient(120% 150% at 8% 42%, rgba(255,33,107,.30) 0%, rgba(232,0,93,.12) 42%, rgba(6,6,8,0) 74%),
      linear-gradient(135deg,#060608 0%,#0e0a11 52%,#1a0a16 100%);
    padding:clamp(16px,2.5vw,32px) clamp(18px,3.4vw,46px);
  }
  /* one hairline architectural grid, 96px pitch, 0.04 — texture, not noise */
  .hero::before{
    content:""; position:absolute; inset:0; pointer-events:none;
    background-image:
      linear-gradient(to right, rgba(255,33,107,.04) 1px, transparent 1px),
      linear-gradient(to bottom, rgba(255,33,107,.04) 1px, transparent 1px);
    background-size:96px 96px;
  }
  /* the brand rule: pink -> mid -> deep, TOP edge, never the bottom (bottom gets cropped) */
  .hero::after{
    content:""; position:absolute; left:0; right:0; top:0; height:3px;
    background:linear-gradient(90deg,var(--pink),var(--mid) 55%,var(--deep));
  }
  .inner{position:relative; z-index:1; max-width:1180px; margin:0 auto;}
  .lockup{display:flex; align-items:flex-start; gap:clamp(12px,1.6vw,24px); flex-wrap:wrap;}
  /* margin-top optically aligns the mark with the title cap-height, not the text block centre */
  .mark{width:clamp(34px,3.9vw,52px); height:auto; flex:none; display:block; margin-top:clamp(14px,1.7vw,22px);}
  .titles{min-width:0;}
  .eyebrow{
    font-family:var(--cond); font-weight:700; text-transform:uppercase;
    font-size:clamp(11px,1.05vw,14px); letter-spacing:.22em; color:var(--pink);
    margin:0 0 .28em;
  }
  h1{
    font-family:var(--cond); font-weight:700; text-transform:uppercase;
    font-size:clamp(24px,4.2vw,52px); line-height:.96; letter-spacing:.02em;
    margin:0; color:var(--ink);
  }
  .rule{
    height:3px; width:clamp(110px,15vw,220px); margin:.42em 0 .46em;
    background:linear-gradient(90deg,var(--pink),rgba(255,33,107,0));
  }
  .sub{
    font-size:clamp(12.5px,1.22vw,17px); line-height:1.38; color:var(--ink-2);
    margin:0; max-width:74ch; font-weight:400;
  }
  .sub b{color:var(--ink); font-weight:600;}
  /* KPI strip — wraps rather than shrinking below legibility */
  .kpis{
    display:flex; flex-wrap:wrap; gap:clamp(10px,1.5vw,20px);
    margin-top:clamp(12px,1.6vw,20px); padding-top:clamp(10px,1.25vw,15px);
    border-top:1px solid var(--hair);
  }
  .kpi{flex:1 1 128px; min-width:112px;}
  .kpi .n{
    font-family:var(--cond); font-weight:700; line-height:.92;
    font-size:clamp(24px,2.95vw,38px); display:block;
  }
  .kpi .l{
    font-family:var(--cond); font-weight:600; text-transform:uppercase;
    font-size:clamp(10px,.92vw,12.5px); letter-spacing:.16em; color:var(--ink-3);
    margin-top:.5em; display:block;
  }
  .kpi.a .n{color:var(--white)}
  .kpi.b .n{color:var(--teal)}
  .kpi.c .n{color:var(--amber)}
  .kpi.d .n{color:var(--blue)}
  .foot{
    margin-top:clamp(9px,1.15vw,14px); font-family:var(--mono); font-weight:500;
    font-size:clamp(9.5px,.86vw,11.5px); letter-spacing:.04em; color:var(--ink-3);
  }
  @media (max-width:560px){
    .rule{width:96px}
    .kpi{flex:1 1 44%}
  }
</style>

<div class="hero">
  <div class="inner">
    <div class="lockup">
      <!-- official mark, inlined from memory/assets/abstract-logo-mark.svg.
           NEVER redrawn. Gradient id rewritten abm-grad -> absHeroGrad to avoid
           colliding with any other inlined SVG in the host document.
           Full 4-path body omitted here for length — see assets/notion/hero.html -->
      <svg class="mark" viewBox="0 0 168.948 149.981" role="img" aria-label="Abstract Security">
        <defs><linearGradient id="absHeroGrad" x1="66.0417" y1="9.0674" x2="112.992" y2="58.4591"
          gradientUnits="userSpaceOnUse"><stop stop-color="#FF216B"/>
          <stop offset="0.671702" stop-color="#E8005D"/></linearGradient></defs>
        <!-- 4 <path> elements, verbatim from the canonical SVG -->
      </svg>
      <div class="titles">
        <p class="eyebrow">Abstract Security</p>
        <h1>Cloud Onboarding</h1>
        <div class="rule"></div>
        <p class="sub">Every path into Abstract &mdash; <b>AWS</b>, <b>Azure</b>, <b>Google Cloud</b>, <b>OCI</b>. Silent failures ranked first: a pipeline that reports healthy and delivers nothing is the expensive one.</p>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi a"><span class="n">4</span><span class="l">Clouds</span></div>
      <div class="kpi b"><span class="n">7</span><span class="l">Onboarding paths</span></div>
      <div class="kpi c"><span class="n">65</span><span class="l">Silent failures documented</span></div>
      <div class="kpi d"><span class="n">11</span><span class="l">Tuning entries</span></div>
    </div>

    <p class="foot">AWS 30 &middot; AZURE 21 &middot; GCP 11 &middot; OCI 3 &nbsp;&mdash;&nbsp; EACH WITH SYMPTOM, ROOT CAUSE, THE GREEN SURFACE, AND THE CONFIRMING CHECK</p>
  </div>
</div>
```

### 4.3 How to install it in Notion

1. Attach `assets/notion/hero.html` to the page as a file.
2. Add an **Embed** block pointing at the attachment's URL.
3. Drag the block to ≈260–300px. It is legible from 220px; below that the footer clips.
4. Put it directly under the page title, **above** the H2 stack, and **do not** put a divider under
   it — the top brand rule already separates it (§2.6).

---

## 5. Iconography for the four clouds, without vendor trademarks

### 5.1 The constraint that decides the whole design

There are **three accent colours and four clouds**, brand colours may not be invented, and §1.2
established that OCI's assigned `#E8005D` is perceptually inseparable from brand pink `#FF216B` at
thumbnail size. Therefore:

> **A four-way distinction cannot be made chromatically.** The differentiator has to be **form**.

That is not a compromise. It is a better system: §2.1 requires sidebar icons to be legible at ~16px
and forbids colour-only distinction, and a colour-blind reader defeats a hue-coded set anyway. Colour
becomes the *secondary*, reinforcing channel.

### 5.2 The proposal — vendor name in type, plus a non-vendor form-mark encoding the transport

Each cloud gets a mark built from primitive geometry that depicts **the transport mechanism**, paired
wherever there is room with the **vendor's name set in Barlow Semi Condensed**.

| Cloud | Form-mark | Geometry | Accent |
|---|---|---|---|
| **AWS** | bucket → queue | a trapezoid (wider at top) feeding a stack of three nested chevrons | `#f5c61e` |
| **Azure** | hub with partitions | a hexagon containing four parallel vertical bars | `#2e9bf0` |
| **Google Cloud** | router → topic | a three-way splitter node resolving into a single open ring | `#01e69d` |
| **OCI** | connector → stream | two offset square brackets feeding one continuous ribbon | `#E8005D` |

**Why these forms work at 16px.** Trapezoid, hexagon, splitter and brackets are distinguishable by
**outline alone** — silhouette them all to solid black and they remain four different shapes. That
satisfies §2.1's rules 2 and 3 in one move, and it means the set still works in an exported PDF, in
a colour-blind reader's view, and in the sidebar.

**Why this beats a vendor logo informationally.** By the time a reader sees the icon they have
already navigated to that cloud — they know which cloud they are in. A vendor logo therefore repeats
information the reader already has. The transport form-mark tells them something new and load-bearing:
*this is the object-store path, not the streaming path.* With seven path pages across four clouds,
that distinction is the one the sidebar most needs to carry. **The icon does work instead of
decoration** — the same standard §1.4 applied to the pipeline motif.

### 5.3 The legal justification

Three options exist, and the middle one is the trap.

1. **Reproduce the vendor logo.** Requires each vendor's brand-guideline compliance, and their
   guidelines generally restrict use that implies partnership or endorsement. Avoidable risk for
   zero informational gain.
2. **Draw a "stylised", "inspired-by" approximation of a vendor glyph.** ❌ **This is the worst of the
   three and must be ruled out explicitly**, because it feels like the safe middle and is not. AWS,
   Microsoft and Google brand guidelines each prohibit **modifying, recolouring, distorting or
   creating derivatives** of their marks. A lookalike is simultaneously a possible derivative work
   *and* a possible source of implied endorsement, so it carries strictly more risk than the real
   logo used under permission, and more than no logo at all.
3. **Vendor name set in plain type + a non-derivative abstract form.** ✅ **Chosen.**
   - The **word mark in type**, used to refer to the actual product being documented, is textbook
     **nominative use**: it uses no more of the mark than necessary to identify the product, adds no
     stylisation of the vendor's mark, and does not suggest sponsorship. Documentation that says
     "AWS" to mean AWS is the paradigm case.
   - The **form-marks depict our architecture of their services.** A trapezoid feeding chevrons is
     not derived from any vendor mark; it is our drawing of a bucket feeding a queue. There is no
     trademark surface to argue about, which is the point — the safe posture was chosen so the
     question never has to be litigated.
   - **Add a trademark attribution line** to any externally-shared surface: *"AWS, Microsoft Azure,
     Google Cloud and Oracle Cloud Infrastructure are trademarks of their respective owners.
     Abstract Security is not affiliated with or endorsed by them."* One line, and it costs nothing.
   - This also **preserves the existing README rule** ("No vendor logos") rather than reversing it —
     §1.8 credited that call and this section strengthens it.

`unverified:` this is design-side reasoning and has **not** been reviewed by counsel. The posture is
chosen specifically so that it does not depend on a favourable reading: name-in-type plus
non-derivative geometry avoids the question rather than answering it. If counsel later clears
option 1, the form-marks remain the better choice on informational grounds anyway.

### 5.4 Where each variant is used

| Context | Form | Vendor name | Accent |
|---|---|---|---|
| Sidebar page icon, ~16px | silhouette only, 2.5px stroke | none — no room | yes, single accent |
| Cover art, 1500×600 | full mark, ~160px | yes, as the 80px title | yes, ≥15% of pixels (§2.3) |
| Chart row label (P1-5) | 32px mark | yes, 20px Barlow SC | single-hue ramp overrides |
| Inline in prose | none — use `inline code` or plain text | plain text | none |

Never scale a form-mark below 16px, and never place two of them adjacent without their names — the
outlines are distinct, but at small sizes adjacency invites comparison the geometry is not designed
for.

---

## Addendum A — `cover-azure.png` reviewed (closes a gap in §1.5 and §1.4)

Azure was the one cover not viewed in the first pass, and it was the wrong one to skip: it is the
**n=5 reference case** for the "fix `n=5` everywhere" recommendation, and the **only cool accent**.
Viewing it changes one finding and adds another.

**A.1 — `n=5` confirmed by looking, not inferred.** The fan-in at n=5 reads unambiguously as
many→one and is the strongest motif of the five renders. The §1.4 recommendation was originally
justified only from OCI's broken n=2; the prescribed value is now verified directly.

**A.2 — §1.5 was too narrow, and the corrected finding is worse.** §1.5 diagnosed "off-brand mud"
from the amber case (amber over pink → dull sepia). Blue does **not** produce sepia. `#2e9bf0` at
0.30 multiplied across the `#E8005D` glow and the pink grid lands on a desaturated **violet-mauve**
left field. So the defect is not "warm accents muddy":

> **Any accent multiplied across the pink glow lands on an off-palette hue.** Amber → sepia brown.
> Blue → violet. Neither brown nor purple is in the palette — and **`purple` is a hue §2.2 bans
> outright** for carrying no meaning. The stacking accident is generating the one colour the system
> forbids.

This makes the §2.3 rule "never let an accent glow overlap a pink glow" non-negotiable rather than
stylistic. The fix stands: one directional gradient plus **one** accent radial, and the pink glow is
the thing that gets deleted on a per-cloud cover.

**A.3 — new finding: `#2e9bf0` needs more area than the other accents to reach parity.** Blue is
substantially lower in contrast against a dark maroon ground than amber or teal. On this render the
3px rule under `AZURE` is barely visible and the motif visibly recedes, where the same elements read
clearly on `cover-aws` and `cover-gcp`. The ≥15%-accent-area floor in §2.3 is therefore a **floor,
not a target, for blue specifically** — budget roughly 1.4× the area, or lift the stroke to 4px and
the fill opacity by ~15%, on any Azure surface. Do not solve it by brightening the hue; the hex is
fixed.

**A.4 — the void is worst on short titles.** `AZURE` at 80px/tracking-6 ends near x=555, leaving
~620px of empty canvas before the motif — the largest gap in the set. §1.4's "nothing holds the
right edge" is most acute for one-word titles, which is three of the five covers. The eyebrow +
form-mark additions in §2.3 and §5 are what fill it.

**A.5 — §1.9's claim is now verified rather than asserted.** §1.9 said the non-font defects were
"all still present in the re-rendered files." That was confirmed on `hub` and is now confirmed on
`azure` too: dead lower third, cropped bottom bar (here pink→blue→deep, reading unmistakably as a
decorative stripe), 2%-area accent, pink mark out-shouting the subject, four stacked washes, ~11px
lockup gap, two type levels only.

---

## Addendum B — §2.7 Columns, tabs, and the table of contents

The layout primitives. The stakeholder said *"styling **and layout**"*, and **columns and tabs are
the only two layout tools Notion gives you** — everything in §2.1–§2.6 addresses styling and depth.
`docs/design/ux-information-architecture.md` names this independently as a top defect: *"one linear
scroll with no `<table_of_contents/>`, no `<tabs>`, and no in-page anchors,"* with the database entry
point sitting below roughly four screenfuls. §2.4's toggle rule fixes **depth**; this fixes **width
and lateral navigation**.

### B.1 Columns — when a two-column layout earns its place

**The discriminator: columns pay off only when the two blocks are *read together*.** Side-by-side is
a claim that the reader's eye should move horizontally between them. If either block can be read
alone, stack it.

| Use columns | Do not use columns |
|---|---|
| A diagram beside the table it explains — e.g. the org-scope drawing beside the "one thing worth knowing about each cloud" table | Two unrelated sections that merely happen to be short |
| A `RECOMMENDED` callout beside the `DANGER` it is the alternative to — the contrast *is* the content | Anything containing a table wider than 3 columns |
| A 2×2 grid of the four cloud entry points, each a link | A column that will grow later — see below |

**Three hard rules.**

1. **Never more than two columns of prose.** Notion's content width is ~900px; a third column drops
   each to ~280px, which is ~35 characters per line. Prose dies there.
2. **Notion columns do not reflow on narrow screens** — they compress. So a column whose content can
   grow independently will eventually squeeze its neighbour into an unreadable ribbon. **If either
   side is likely to grow, stack instead.** This is the failure mode that makes most Notion
   two-column layouts degrade within a month of use.
3. **Never put the primary call to action in the right column.** In a linear scroll the left column
   is read first and the right is frequently skipped entirely.

**The one column layout this hub actually needs:** a 2×2 grid of four cloud cards near the top, each
an image-icon + name + `Silent failures: N` + a real link to that cloud's landing page. That
directly fixes the IA's finding that *"four cloud callouts that look like buttons are inert text…
the visual affordance of navigation and none of the behaviour, which is worse than no affordance at
all."* Callouts with links, arranged in columns, is the whole fix — it needs no new Notion feature.

### B.2 Tabs vs toggles — a real distinction, not a style choice

They look interchangeable and they are not:

- **Tabs are for peer alternatives the reader picks exactly *one* of.** The four clouds. A reader is
  on AWS or on GCP, never both — showing the other three is pure noise. Tabs make the set visible
  (you can see all four labels) while showing only the relevant one.
- **Toggles are for optional depth on the path the reader is already on.** Evidence, provenance,
  edge cases, the Registry. The reader wants one thing and *may* want more of it.

The test: **if the reader would ever want two of them open at once, use toggles.** Tabs assert
mutual exclusivity, and asserting it wrongly hides content.

| Content | Primitive | Why |
|---|---|---|
| The four clouds | **Tabs** | mutually exclusive; all four labels stay visible as navigation |
| Transport variants within one cloud (S3+SQS vs Kinesis) | **Tabs** | the reader chose one architecture |
| Evidence / provenance / citations | Toggle | optional depth on the current path |
| The Registry and contributor notes | Toggle, closed, **or a subpage** | wrong audience entirely (§2.3) |
| Prerequisites | **Neither — always open** | the IA calls this "the IP"; it must never be behind a click |

`unverified:` whether Notion's tabs block is available in this workspace and whether it survives
export and published Sites. **Mitigation, and it is the same pattern as §4.1:** every tab's content
must also be reachable as a linked page, so if tabs render as a flat stack nothing is lost — only
compactness. Never let tabs be the *only* route to content.

### B.3 The table of contents

- **`<table_of_contents/>` goes immediately below the hero block and above the first H2** — before
  any content, because its entire job is to let a reader skip content.
- It is the cheapest possible fix for "the database sits below four screenfuls," and it costs one
  block.
- It only works if §2.4's rules hold: **max 6 H2s, each phrased as a question or an answer.** A TOC
  over 14 noun-phrase headings is a wall of nouns and is worse than no TOC. **The TOC is the test of
  the heading discipline** — if the generated list does not read as the questions a reader arrived
  with, the headings are wrong, not the TOC.
- Toggle-heading H2s **do** appear in the TOC, which is exactly right: the reader sees that the
  evidence exists without it occupying the page.

### B.4 The resulting page skeleton

```
  [ HTML-block hero            ]   <- §4, no divider beneath it
  [ <table_of_contents/>       ]   <- B.3
  [ 2x2 columns: four cloud cards, each a real link ]  <- B.1
  ---                              <- audience/mode change (§2.6)
  ## <question 1>  ... lede ... content
  ## <question 2>  ... lede ... content
  [ tabs: AWS | Azure | GCP | OCI ]  <- B.2, if available
  [ linked database view — never a retyped table ]  <- §2.5
  ---
  > toggle H2: Evidence & provenance     (closed)
  > toggle H2: Registry — internal       (closed, or a subpage)
```

Six H2s or fewer, one divider per audience change, the database rendered rather than described, and
everything a reader does not need on first read behind a closed toggle heading.
---

## GENERATE THESE

Ordered. Everything is programmatic SVG → `rsvg-convert`, or already-built HTML. Paths are relative
to `/Users/mherbert/Documents/GitHub/abstract-cloud-onboarding/`.

**Blocking prerequisite — do this once, first.** Patch `assets/notion/gen_covers.py` to **fail loudly
on a missing font**, mirroring the guard it already has for the missing mark. Without this, every
asset below can silently ship in the wrong typeface, which is exactly what happened to all five
existing covers (§1.1):

```python
import subprocess
for fam in ("Barlow Semi Condensed", "Barlow", "JetBrains Mono"):
    got = subprocess.run(["fc-match", fam], capture_output=True, text=True).stdout
    if fam.split()[0].lower() not in got.lower():
        sys.exit(f"{fam} is not installed - fc-match returned {got.strip()}. "
                 f"brew install --cask font-barlow font-barlow-semi-condensed font-jetbrains-mono")
```

| # | File | Dimensions | Spec |
|---|---|---|---|
| 0 | `assets/notion/gen_covers.py` | — | Add the fail-loud font assert above; delete the per-cover `size` override (all titles 80px); delete `glow2` and the bottom gradient bar; fix motif `n=5` for all clouds; add the accent eyebrow level; move all content into the y 150–450 safe band; mark to `scale(0.75)` with a ≥40px gap to the title. |
| 1 | `assets/notion/diagram-green-board.png` | 1600×900 | **P0.** Five green config tiles (`IsLogging: true`, `State: ENABLED`, `DeliveryStreamStatus: ACTIVE`, `FlowLogStatus: ACTIVE`, `access_logs.s3.enabled: true`) → a broken amber dashed pipe → a pink `ABSTRACT` box containing a 180px white `0`. Pink bottom strip lists the fields that actually answer the question. Caption: green answers *switched on*, never *arriving*. |
| 2 | `assets/notion/diagram-path-aws.png` | 1600×620 | **P0.** 5 sources → `CloudTrail/VPC/ELB → S3 → Event Notification → SNS → SQS → Abstract`, with hollow amber diamonds on each documented silent-failure hop, tagged `SF-Axx`. |
| 3 | `assets/notion/diagram-path-azure.png` | 1600×620 | **P0.** Same family. `resources → Diagnostic Settings → Event Hub namespace → Event Hub → Abstract`. Amber diamonds keyed to `SF-Zxx`. |
| 4 | `assets/notion/diagram-path-gcp.png` | 1600×620 | **P0.** Same family. `projects → Log Router sink → Pub/Sub topic → subscription → Abstract`. Keyed to `SF-Gxx`. |
| 5 | `assets/notion/diagram-path-oci.png` | 1600×620 | **P0.** Same family. `services → Service Connector Hub → Streaming → Abstract`. Keyed to `SF-Oxx`. |
| 6 | `assets/notion/diagram-org-scope.png` | 1600×900 | **P0.** Three columns (StackSets / org trail / Security Lake), each an OU tree with one dashed teal `created tomorrow` account and a large `AUTO` or `MANUAL` verdict chip. Two amber trap chips under column 1: overrides don't follow; account filters ignored once auto-deploy is on. |
| 7 | `assets/notion/icon-{aws,azure,gcp,oci}.png` | 128×128 ×4 | **P0.** The §5.2 form-marks as uploaded Notion page icons: AWS trapezoid→chevrons `#f5c61e`; Azure hexagon+4 bars `#2e9bf0`; GCP splitter→ring `#01e69d`; OCI brackets→ribbon `#E8005D`. Transparent ground, 2.5px stroke, silhouette-legible at 16px. |
| 8 | `assets/notion/cover-{hub,aws,azure,gcp,oci}.png` | 1500×600 ×5 | **P0.** Re-render after item 0. These are the five that currently ship with every §1 defect. |
| 9 | `assets/notion/cover-{silent-failures,cost,org-scale,registry}.png` | 1500×600 ×4 | **P1.** The four page-type covers from §2.3. Registry is deliberately flat and glow-free so internal pages never look like reader pages. |
| 10 | `assets/notion/diagram-insufficient-data.png` | 1200×520 | **P1.** Gray dial stuck at `INSUFFICIENT_DATA` with an **empty** plot area (not a line at zero) → amber dial at `ALARM`. One-line pink fix: `treat_missing_data = breaching`. |
| 11 | `assets/notion/chart-silent-failure-density.png` | 1200×420 | **P1.** Horizontal bars AWS 30 / Azure 21 / GCP 11 / OCI 3 of n=65. Single-hue amber ramp, direct labels, no legend, no gridlines. Form-marks as row labels. Subtitle carries the honest caveat: counts reflect research depth and surface area, not product quality. |
| 12 | `assets/notion/diagram-permission-handoff.png` | 1400×700 | **P1.** Three swim lanes (Cloud/DevOps admin · Security/tenant admin · Abstract), numbered pink step chips, amber `HANDOFF` tags on every lane crossing, and an amber box for the External-ID collision: it must be minted once, but the console regenerates it each pass so the two sides never agree. |
| 13 | `assets/notion/badge-provenance.png` + 6 individual crops | 960×200 | **P2.** `PRIMARY` teal fill · `SCHEMA-REVIEWED` amber outline · `UNVERIFIED` gray outline · `READY TO QUOTE` teal outline · `GAP` gray fill · `WORKAROUND` amber fill. 44px pills, JetBrains Mono 18px. |
| 14 | `assets/notion/icons-cloud-forms.png` | 1200×400 | **P2.** Proof sheet: all four form-marks at 16 / 32 / 128px, plus a solid-black silhouette row, so the "legible at 16px by outline alone" claim in §5.2 is verified by looking rather than asserted. |
| 15 | `assets/notion/hero.html` | — | **DONE.** Built, rendered in headless Chrome inside an iframe at 220px and 300px, and verified: real Barlow via Google Fonts, mark inlined, zero `vh`, Google Fonts the only external host, correct degradation order. Remaining action: **test on a published Notion Site while logged out** (§4.1 `unverified:`). |
| 16 | `assets/notion/README.md` | — | Rewrite. Correct design rule #3 (it was a missing font, not wide glyphs — §1.1/§1.9), add the fail-loud font requirement, add the accent-area floor (≥15%), the fixed `n=5` motif rule, the y 150–450 safe band, and the §5.3 trademark attribution line. |

### Definition of done for any asset above

1. `fc-match` confirms a real Barlow face **before** rendering, and the generator exits non-zero if not.
2. The PNG is **opened and looked at** — the §1 defects were all invisible in the source and obvious in the render.
3. Legible at 55% scale (Notion's inline width) — nothing below 16px native.
4. One accent dominates; no two chromatic glows overlap.
5. It states its own claim in a caption; it does not depend on surrounding prose.
6. No vendor logos, and the attribution line is present on anything externally shared.
