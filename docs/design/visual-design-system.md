# Abstract Cloud Onboarding — Notion Visual Design System

status: in progress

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

