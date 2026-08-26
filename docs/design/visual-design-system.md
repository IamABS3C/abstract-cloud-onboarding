# Abstract Cloud Onboarding — Notion Visual Design System

status: in progress — sections 1 and 1.9 complete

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

