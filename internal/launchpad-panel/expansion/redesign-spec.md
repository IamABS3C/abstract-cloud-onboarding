# Abstract AWS Launchpad — Redesign Specification

Supersedes [`panel/design-spec.md`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/design-spec.md) where they conflict; implements the three
[`panel/expansion/`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/expansion/) research docs. Verdict being fixed: **plain, nothing pops, nav confusing, diagrams bad, no identity.**

**Constraints (hard).** One self-contained `static/index.html`. No CDN, no framework, no runtime network, no external
font/image/icon requests. Works offline and inside `dist/abstract-launchpad.pyz`. Theme-aware (dark identity, light a token swap). Responsive to 1280px, degrading below.

**The one architectural call everything hangs off — read this first.** THE WIRE and the diagram engine are **the same object**:

```
S.devops.opts + S.security ──derive()──▶ spec {meta,groups,nodes,edges,marks,steps}
                                            ├─ JS  renderSVG(spec,{density:'strip'|'hero'|'full'|'mini'})
                                            └─ PY  emit_drawio(spec) → customer-editable .drawio
```

Home hero, Advisor pattern minis, Build step 2, the 56px pinned strip, the baton pass and ENERGIZE are **one renderer at four densities** — not two SVG systems.

## 1. Information architecture

### 1.1 Route map (nav 7 → 5 + Settings)

| Route | Screen | Act / owner | Origin |
|---|---|---|---|
| `#/` | **Start** — 3 doors + file-as-router | triage | rebuilt Home |
| `#/prep` | **Prep** (teal) — 3 steps: Connect · Trust material · Hand to DevOps | Act 1 · Security | split from `secStep1` |
| `#/devops` (+`/step/1..5`) | **Build** (pink) — 5 steps, unchanged flow | Act 2 · DevOps | unchanged route |
| `#/connect` (+`/step/1..4`) | **Connect** (teal) — Import · Integration · Validate · Create & verify | Act 3 · Security | `SEC_STEPS[2..5]` |
| `#/advisor` | **Advisor** — Tree · Patterns · Gotchas · **Code** | decide before | + code tab |
| `#/diagnose` | **Diagnose** — symptom-first triage | fix after | **new shell, 0 new content** |
| `#/settings` | Settings (pinned bottom) | — | absorbs the duplicated connect form |

**Route label ≠ route id.** `#/devops` is labelled "Build" and is **not renamed** — `#/devops/step/2?pattern=X` is a
documented deep-link contract with three live call sites (`patCard`, the Security cross-link, `copCtx()`).

Task-screen → new-IA map: *Home*→Start · *DevOps lane*→Build · *Security lane*→**Prep + Connect** · *Advisor*→Advisor (+Code
tab) · *Template Library*→**deleted, 3 jobs rehomed (§5.6)** · *Settings*→Settings · *Diagnose*→new.

### 1.2 MERGE / DELETE / NEW ledger

| Action | Item | Why |
|---|---|---|
| SPLIT | `#/security` → `#/prep` + `#/connect` | one stepper spanning two teams' workdays lies about time; Security is act 1 **and** act 3 |
| DELETE | `#/templates` + `renderTemplates()` + `#/runbooks` + `renderRunbooks()` | duplicate generator on dummy inputs; doc-reader inside a tool |
| DELETE | `docGaps[]` rendering; `.empty .glyph` emoji; the three `DIAGRAMS` strings | audit metadata; placeholder art; light-theme-invisible SVG |
| DELETE | symmetric two-lane Home cards | pink primary CTA on the lane that must go **second** |
| MERGE | Settings ⟷ Prep connect form | connection is app state: collected once, read everywhere. Prep shows status + `[Change]` → Settings |
| MERGE | prep-pack export/import, when one person holds both roles | **Express mode**: in-memory pass, External ID **reused, never re-minted** (visible chip) |
| NEW | `#/diagnose`; the Relay Rail; Advisor **Code** tab | the recurring job; the "one app" glue; the rehomed library |
| KEEP | Advisor tree/patterns/gotchas, all 5 generators, Copilot dock, `validate_handoff`, baton pass | earning their place |

**Redirect stubs in `route()`** (support docs may already link them): `#/runbooks?id=X` → `#/diagnose?from=X`; `#/templates` →
`#/advisor?tab=code`; `#/security` → `#/prep`.

**Prerequisite fixes — ship first, everything links through them.** (a) `if(q.gotcha) advTab="gotchas"` before dispatch; (b)
pattern Copy-link must emit `#/advisor?tab=patterns&p=<id>`; (c) serialise `advTab/advNode/advPath` into the query string.
Diagnose and inline gotcha callouts are dead links without all three.

### 1.3 Argued position on Runbooks — split it, and delete the noun

Runbooks is two unrelated things wearing one name — a different verdict for each half:

| Half | Verdict | Destination |
|---|---|---|
| `phases[]` + `architecture[]` + `snippet` | **FOLD** | contextual guidance drawer keyed to the current wizard step |
| `troubleshooting[]` + `verification[]` | **EXPAND** | `#/diagnose`, top-level |
| `docGaps[]` | **CUT from UI** | stays in JSON for the CS/doc team |
| browsing shell + reading pane | **DELETE** | — |

Three reasons Diagnose earns the slot Runbooks loses: **frequency** (onboarding is once per source; "events stopped" recurs
for the life of the integration, and today's nav gives every slot to once-ever jobs); **silence** (this product's worst
failures — CMK producer key-policy, notification replace, competing consumers — produce *no error string*, so a user cannot
search their way in and needs a symptom door); **cost** (a re-index of `troubleshooting[]` ×13, `gotchas[]` ×20 and the flows
edge-cases — zero authoring).

Four doors: *Validate fails* · *Validated, zero events* · *Was flowing, stopped* · *Events look wrong/partial*. Every terminal
card = `Cause / Check (mono, click-to-copy) / Fix` + a link to the governing gotcha; the primary fork is the verified one, `0
messages` = AWS-side vs `N messages, 0 events` = parse-side. **Not chosen: leave it to the Copilot** — the dock is
BYO-Anthropic-key, and the route to the most dangerous failure modes in the product cannot require a second vendor's billing.

## 2. Visual system

### 2.0 Fonts — do this before any other visual work (blocking)

`grep -c '@font-face' static/index.html` → **0**, and none of the three families is installed on target machines: every
heading renders Avenir Next, every ARN SF Mono. The condensed-uppercase + mono pairing **is** the identity and it has never
been on screen. "No external fonts" means **no request**, not no fonts — and under the single-file constraint there is exactly
one delivery path: **base64 `data:font/woff2;base64,…` inlined in the `<style>` block.** Do not reintroduce a
`static/assets/fonts/` URL track; it breaks single-file and the `.pyz`. Four latin-subset faces, measured: Barlow 400 (15,656
B) · Barlow 600 (15,832 B) · Barlow Semi Condensed 600 (15,960 B) · JetBrains Mono 400 (21,212 B) = **68,660 B woff2 → 91,545
B base64**; woff2 is already Brotli'd, so budget the full 91.5 KB. Both families are OFL-1.1 — ship `OFL.txt`, keep the
copyright in a comment above the font block, encode once in `make_portable.py` (`pyftsubset` unnecessary — Google serves
per-subset files). `verify:` the JetBrains Mono license file in the version you vendor. Air-gapped degradation:
`--font-disp:'Roboto Condensed','Arial Narrow'`, tracking `.04em`, `display-xl` 48px — and say plainly that the identity is
halved without the real faces.

### 2.1 Tokens (replaces design-spec §3.1)

**Rule: borders are solid hex per theme, never alpha.** One alpha token over a four-step ramp composites to four different
edges (#1A/#1F/#24/#2A) — most of why the UI reads as undifferentiated black. Ramp anchored on Radix dark-gray semantics
(6 = subtle border, 7 = interactive border, 8 = strong/focus).

```css
:root{ /* changed vs today: surfaces, all edges (now SOLID), +surface-4, +ink-3-sm, +well */
  --bg:#060608; --surface-1:#0B0B10; --surface-2:#15151D; --surface-3:#1D1D27; --surface-4:#262633;
  --edge:#2E2E3A; --edge-strong:#42424F; --edge-focus:#5A5A6E;
  --ink:#FFF; --ink-2:rgba(255,255,255,.72); --ink-3:rgba(255,255,255,.45); --ink-3-sm:rgba(255,255,255,.58);
  --well: inset 0 1px 0 rgba(0,0,0,.55), inset 0 -1px 0 rgba(255,255,255,.04);
  --shadow-1:0 1px 2px rgba(0,0,0,.5), inset 0 1px 0 rgba(255,255,255,.05);
  --glow-teal:0 0 28px rgba(1,230,157,.32); --t-hero:600ms;
  /* unchanged: brand hues, tints, glow-pink, shadow-2, spacing --s1..--s8, --t-*, easings */
}
[data-theme=light]{ /* MANDATORY companion — solid edges no longer inherit safely */
  --bg:#F4F4F6; --surface-1:#EDEDF1; --surface-2:#FFFFFF; --surface-3:#E9E9EF; --surface-4:#DEDEE6;
  --edge:#D6D6DE; --edge-strong:#B4B4C0; --edge-focus:#8A8A99;
  --ink:#060608; --ink-2:rgba(6,6,8,.75); --ink-3:rgba(6,6,8,.45); --ink-3-sm:rgba(6,6,8,.55);
  --well: inset 0 1px 0 rgba(6,6,8,.10), inset 0 -1px 0 rgba(255,255,255,.9);
  --shadow-1:0 1px 2px rgba(6,6,8,.08); --shadow-2:0 16px 48px rgba(6,6,8,.18);
}
```

Ship both columns together or light mode gets dark slabs. `verify:` light values un-contrast-tested. `--ink-3-sm` exists
because `.45` at 11px/600 sits at the 4.5:1 threshold — use it for every overline.

**Type scale.** `display-xl` **64/60, tracking .01em, `text-wrap:balance`** (Barlow Semi Condensed 600 uppercase — this is the
identity; at 40px in a fallback face it is nothing) · `display` 26/32 uppercase · `h2` Barlow 600 18/24 · `overline` 600 11/16
+.08em `--ink-3-sm` · `body` 400 14/22 · `small` 12.5/18 · `mono` JetBrains Mono 400 13/20 with
**`font-variant-numeric:tabular-nums`** on every value.

### 2.2 Background / material

Three fixed `body` layers, unchanged in structure: `#060608`; a 32px cross-hatch grid at `rgba(255,255,255,.025)` masked by
`radial-gradient(120% 90% at 50% 0%,#000 30%,transparent 75%)`; one radial `radial-gradient(900px circle at 85% -10%,
rgba(255,33,107,.07), transparent 60%)` that drifts ±60px over 60s **on Start only**. No particles, no noise, no card
gradients. **Depth = ramp + solid hairline + inset bevel;** `--shadow-2` is for transient layers only (modal, takeover,
palette, copilot dock, rail-over-content <1280px).

### 2.3 The three signature devices (all the identity; nothing else)

| Device | Technique | Where |
|---|---|---|
| **A · THE WIRE** | one inline `<svg>` rendering the topology the user is actually building, `renderSVG(spec,…)`, re-parented between hero/strip via `document.startViewTransition()` | every screen — §3, §4 |
| **B · Engraved machine truth** | every ARN/URL/id/hash/count/timestamp in a well: `font:var(--font-mono);background:var(--surface-3);box-shadow:var(--well);border-radius:5px;padding:1px 6px` + a 12px copy glyph on hover, click-to-copy | everywhere |
| **C · Live hairline** | `@property --a{syntax:'<angle>';inherits:false;initial-value:0deg}` then `border:1px solid transparent; background:linear-gradient(var(--surface-2),var(--surface-2)) padding-box, conic-gradient(from var(--a),transparent 0 70%,var(--pink) 85%,transparent 100%) border-box; animation:spin 6s linear infinite` | **exactly one** element per view: the active wizard pane, or the running job card, or the primary CTA |

`@property` is Baseline since 2024-07-09; same-document view transitions since 2025-10-14. Both fail soft (static border /
instant swap). Do **not** use the `@view-transition` at-rule (cross-document, Chromium-only).
**Amendments to design-spec §5:** rules 1 (one glow per view), 2 (machine truth is mono), 3 (colour is state) and 5 (depth
from hairlines) stand; rule 3b "no gradients on cards, **ever**" → *"no gradient as decoration; exactly one animated conic
hairline, on the element currently in play"*; rule 4 "nothing loops" → the §6 motion rule.
**Inline the last two assets:** `/assets/abstract-logo-white.svg` and `…-mark.svg` are network requests today; both become
`<symbol id="lg-lockup">` / `<symbol id="lg-mark">` in the §4.1 sprite. Never redraw the mark.

## 3. THE signature moment — **ENERGIZE**

Fires **once per onboarding**, when the verify poll in Connect step 4 returns its first real execution log. Chosen over the
baton pass because the baton pass is a *process* milestone between two humans, while ENERGIZE is the *outcome the customer
bought* — their data, moving, proven parsed, with a stopwatch. Baton pass and validate demote to **beats on the same wire
object**: one metaphor instead of four unrelated wows. Precondition: the strip wire is on screen (`density:'strip'`, 56px,
pinned), grey at `--edge-strong`. On the first event it expands to hero density, then plays:

| Frame | t | What | How |
|---|---|---|---|
| 0 | 0ms | strip → hero | `startViewTransition()`; `viewBox` and every `d` identical, only the container box interpolates |
| 1 | 0–900ms | circuit lights left→right, in the order the data travelled | teal duplicate path wipes on |
| 2 | staggered | each node pops teal as the wipe crosses it | 60ms × hop index, SVG `feGaussianBlur` glow (follows stroke geometry; `box-shadow` cannot) |
| 3 | 900ms | **N real packets** launch, one per event in the poll, capped 8 | `offset-path` from the live `d` |
| 4–5 | 1.6–1.8s | the first parsed record card expands under the wire (ACS fields `related.user`, `event.action`, `cloud.account.id` highlighted), then one mono line + the app's only exclamation mark | `first event · 4m 12s after create · parsed OK` + toast "Onboarding complete!" |

The honesty is the point: **packet count is event count.** Motion that reports state is not decoration.

```css
@keyframes wire-wipe { to { stroke-dashoffset:0 } }
.wire .live-overlay{ stroke:var(--teal); stroke-width:2.5; fill:none; filter:url(#glow);
  stroke-dasharray:100; stroke-dashoffset:100; }              /* pathLength="100" on every edge */
.wire.energized .live-overlay{ animation:wire-wipe 900ms var(--ease-in-out) forwards }
.wire.energized .n{ animation:node-pop 260ms var(--ease-out) both;
  animation-delay:calc(var(--hop) * 60ms + 120ms) }
@keyframes node-pop{ 0%{transform:scale(1)} 45%{transform:scale(1.06)} 100%{transform:scale(1)} }
.wire.energized .n rect{ stroke:var(--teal) }
@keyframes pkt-run{ from{offset-distance:0%} to{offset-distance:100%} }
.wire .pkt{ r:3.5; fill:var(--teal); animation:pkt-run 1100ms linear both;
  animation-delay:calc(900ms + var(--i) * 90ms) }
/* the glow, defined once in <defs> — follows stroke geometry, which box-shadow cannot */
/* <filter id="glow" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="3"
     result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter> */
```

Packets are created in JS with `el.style.offsetPath='path("'+edgeEl.getAttribute('d')+'")'` — **never** duplicate a `d` string
into CSS (today's `.flowline .packet` hard-codes it and will drift).

**Reduced motion.** The blanket `@media (prefers-reduced-motion){*{animation-duration:.01ms!important}}` would make ENERGIZE
flash and vanish. Per-device instead: no wipe, no packets, no node pop — `.wire` simply gets `.energized` as a **class-set end
state** (segments teal instantly) and the record card appears untransitioned. **Every animated end state is a class, never an
animation `forwards` fill** — that one invariant makes reduced-motion, reload persistence and view transitions all correct for
free.

## 4. Diagram system

**Why the current diagrams are bad (measured, not taste).** Colors hardcoded `rgba(255,255,255,.5)` → **invisible in the
app's own light theme** (a real bug); diagonal edges read as sketch; three static strings ignore bucket/sources/DLQ/KMS; no
boundaries, so the two-account trust story — the product thesis — is undrawn; no icons, no legend, no a11y text.

### 4.1 Vocabulary and exact technique

24px grid; node box 168×72; lane pitch 112; gutter 72. `derive()` computes layout deterministically — no measurement, no
layout lib.

| Element | SVG | Technique / trap |
|---|---|---|
| Icon | `<use href="#ic-s3"/>` into one hidden `<svg><symbol viewBox="0 0 24 24">` sprite | same-document `<use>` only; external `<use href="f.svg#x">` breaks the `.pyz` |
| Node | `<g class="n" style="--hop:2" transform="translate(x,y)">` → `rect rx=10` + `use` + `text.lbl` + `text.sub` | `text.sub` carries the user's literal value, truncated at 22 chars with a `<title>` |
| Boundary | `<rect class="bnd" rx=14>` + corner chip | customer account solid `--edge-strong`; Abstract account `--pink` @40% + `--tint-pink`; region `stroke-dasharray:6 5`. Max two depths |
| Flow edge | two coincident paths, `path.wire` + `path.pkt`, **both `pathLength="100"`** | one CSS rule animates every edge identically regardless of real length — the highest-leverage trick in the system; no per-edge JS, no `getTotalLength()` |
| Draw-on trace | same normalization: `stroke-dasharray:100;stroke-dashoffset:100;animation:draw 600ms var(--ease-out) forwards;animation-delay:calc(var(--hop)*60ms)` | reused verbatim by ENERGIZE |
| Routing | orthogonal only: `M x0 y0 H xm A 8 8 0 0 1 … V y1 H x1`, 8px corners, **no diagonals** | fan-out uses one vertical bus at `xm`; one `<marker orient="auto-start-reverse" markerUnits="userSpaceOnUse">` (userSpaceOnUse stops the head scaling with stroke-width) |
| Control edge (IAM trust) | `stroke-dasharray:2 4`, no marker, no packet, `--ink-3` | **control edges never animate** — the anti-clutter engine |
| Gate mark (KMS) | `<g class="gate">` straddling an edge: `rect 18×18 rx=4` + key glyph | sits **on** an edge, never in the flow |
| Break (loud) / Ghost (silent) / Blind-spot | pink X notch + a 6px `--surface-2` gap punched through the wire · amber `stroke-dasharray:1 5` overlay + `⚠ silent` chip · grey bracket + `no DLQ on this hop` | three deliberately different shapes: severed ≠ silent ≠ absent. Nothing else can draw absence |
| Callout | `<circle r=9 class="step">` + N, tied to an ordered list **below** the SVG | prose never goes on the canvas |
| Theme / A11y | every stroke/fill `var(--…)` or `currentColor`; `role="img" aria-labelledby` + `<title>`/`<desc>` built from the spec | **never** a literal `rgba()` inside SVG (fixes the light-theme bug); the `<desc>` is also the Copilot's screen context — one string, two consumers |

Densities: `hero` (Start, ENERGIZE) · `strip` 56px (Build 3–4, Connect, pinned) · `full` (Build step 2, Diagnose) · `mini`
scale .6 (Advisor pattern cards). Below ~720px `derive()` emits `orientation:"v"` — a **different spec**, not a CSS reflow, so
the export matches what was on screen.

### 4.2 Binding to the user's own inputs

`derive()` reads `S.devops.opts` and nothing else. Two honesty rules: **an unset field is drawn as unset**, never silently
defaulted (the diagram doubles as a completeness check); **never draw a resource the generated template does not create.**

| Input | Spec effect |
|---|---|
| `bucket` | S3 node sub-label = the literal name; empty → `your-log-bucket` italic `--ink-3` + `unset` chip |
| `sources[]` | one lane each, cap 4, then a `+N more sources` ghost lane |
| per-source `prefix`/`suffix` | chip on the S3→queue edge; if two sources collide on **both** prefix and suffix → break mark + `overlap-semantics`. Prefix overlap alone is legal |
| `routing` | topology changes, not labels: `direct` = N QueueConfigurations on one bucket (chip: 100 notifications/bucket ceiling) · `sns` = filter policy chip on the edge **leaving SNS**, i.e. on the subscription · `eventbridge` = input-transformer badge on each rule→queue edge emitting `{"Records":[{"s3":{…}}]}`; amber ghost when the transformer is off, because event-shape support is per-integration |
| `dlq` | on → DLQ node + redrive edge per lane + alarm chip; off → blind-spot bracket on every consumer hop |
| `kms:'sse'` | lock chip on the queue node, no gate |
| `kms:'cmk'` | **two gates per lane**: role-side `kms:Decrypt` (break mark if unset — loud failure) and producer-side `kms:GenerateDataKey*`+`Decrypt` in the **key policy** (ghost mark — silent, fires before the queue, invisible to DLQ alarms). Rendering them differently is the whole point |
| `scenario:'s3-existing'` | S3 node gets an `existing — read-merge-write` chip; a raw put replaces the entire bucket notification subresource |
| `abstract_account_id` | Abstract boundary label; unset → **`Abstract (per-tenant — fetch from Security)`**, never a constant |
| `external_id` | control-edge label `sts:AssumeRole · ExternalId ✓`, or amber `ExternalId missing` |
| one queue → two configs | hatched competing-consumer fork + `silent partial data` chip. `sqs_url` is the only source selector — a diagram that argues beats one that decorates |

**Layers.** Three toggles above the canvas — `Flow` · `Security` (boundaries, trust edges, gates) · `Failure` (DLQ, breaks,
ghosts, blind spots). Each is `<g class="lyr" data-layer>`; toggling is one class, no re-render. Default Flow+Security;
Failure auto-enables when the user turns on DLQ or CMK, so the toggle teaches itself.

### 4.3 Export

`.drawio` primary — `emit_drawio(spec)` vendored into `launchpad.py` (~140 lines, plain uncompressed XML), style builders
**copied verbatim** from the stencil-verified `drawio_gen.py`, which must **not** be called at runtime (it lives outside the
repo and shells to `/Applications/draw.io.app`). Editable `.svg` = the same emitter plus `content="<mxfile…>"` on the root.
PNG is browser-side (`XMLSerializer` → Blob → Image → canvas @2× → `toBlob`) with literal resolved colors inlined at export —
document CSS does not travel with a serialized SVG. In-app SVG uses brand-neutral Abstract glyphs; only the `.drawio`
references `mxgraph.aws4.*`, resolved by the customer's own install — zero AWS artwork redistributed. **The trap:** an
unresolvable stencil name renders a **blank square, not an error** — ship a ~15-entry `data/diagram-stencils.json` and raise
at build time (`…aws4.key_management_service` is real, `…aws4.kms` is not; `route_53` not `route53`).

**Cited AWS facts the diagrams encode.** Quota: *"Event notifications | Each Account: 100 | The maximum number of event
notifications per Amazon S3 bucket"* — [General Reference · S3
quotas](https://docs.aws.amazon.com/general/latest/gr/s3.html#limits_s3). Replace semantics follow from the config being a
single bucket subresource — *"You store this configuration in the notification subresource that's associated with a bucket"* —
[S3 Event Notifications](https://docs.aws.amazon.com/AmazonS3/latest/userguide/EventNotifications.html) ·
[PutBucketNotificationConfiguration](https://docs.aws.amazon.com/AmazonS3/latest/API/API_PutBucketNotificationConfiguration.html).

## 5. Per-screen redesign

Shell, all screens: **rail 208px fixed, labels always visible**, grouped `LANES` (Prep · Build · Connect) / `REFERENCE`
(Advisor · Diagnose) / pinned Settings + theme; collapsible to 72px by explicit toggle, persisted. **Invariant: `position`
never changes on hover** — the current `sticky→fixed` hover jump is the reported "confusing nav", not the icons. Rail sits
below content in the ramp (`--surface-1`), labels `--ink-3`, active `--ink` + 3px pink bar. ⌘K is primary navigation: every
route **and** every action (generate CFN, copy role ARN, run validate, mint key), each row showing its own shortcut. Under the
48px status bar, everywhere, the 32px **Relay Rail**:

```
◇ PREP ─────▶ ■ BUILD ─────▶ ◇ CONNECT ─────▶ ● LIVE
  teal ✓        pink ▶ you      teal locked       grey
```
- Locked segments state the reason on hover ("needs a prep pack"). The segment you own glows; the other team's is dimmed but
  always visible — that is what makes it one product with two owners instead of two apps. Ownership colour never moves between
  acts. Below 1280px it collapses to `◇✓ ■▶ ◇ ●` plus a text label.

### 5.1 Start `#/`

```
┌─────────┬─────────────────────────────────────────────────────────┐
│ LANES   │ START                   ●AWS ●API ●Handoff         ⌘K  │
│ ◇ Prep  │ ◇ PREP ──▶ ■ BUILD ──▶ ◇ CONNECT ──▶ ● LIVE            │
│ ■ Build ├─────────────────────────────────────────────────────────┤
│ ◇ Connct│   ONE SOURCE. TWO TEAMS. ZERO GUESSWORK.   (64px)       │
│ REFERNCE│   ┌ THE WIRE · hero · grey, one idle packet ──────────┐ │
│ ◈ Advisr│   │  [S3] ──▶ [SQS] ──────────────▶ ◆ ABSTRACT        │ │
│ ⚑ Diagns│   └──────────────────────────────────────────────────┘ │
│         │  ┌ ⬓ SOMEONE SENT ME A FILE ────────────────────────┐  │
│ ⚙ Settgs│  │  drop prep pack / handoff.json — it knows the lane│  │
└─────────┴──┴──────────────────────────────────────────────────┴──┘
    [ I'm starting a new AWS source → ]  [ Events aren't flowing → ]
```
- Door 1 is the largest element and takes **zero decisions**. Router sniff: `prep_pack_version`, no `aws` object →
  `#/devops/step/1` prefilled · `handoff_version` + `aws.role_arn`/`aws.sqs_url` → `#/connect/step/1` prefilled · neither →
  inline error naming both file types. `validate_handoff()` already returns `{ok,missing,warnings,family}` — this is a
  ~10-line key sniff, not new validation.
- Door 2 asks one sub-question — *"tenant, AWS access, or both?"* → `#/prep` / "wait for the prep pack" / **Express**. Door 3
  → `#/diagnose`. No symmetric lane cards: the old layout put the pink primary CTA on the lane that must go second, then
  apologised for it in a callout on DevOps step 1.
- Status tiles fold into the status-bar LEDs; the hero wire is unenergized grey — "nothing is wired yet."

### 5.2 Prep `#/prep` (teal) — Act 1

```
│ ① Connect  ✓ │ STEP 2 — TRUST MATERIAL                            │
│   acme · prod│ Abstract AWS account  ⟨027053844615⟩  per-tenant    │
│ ▶② Trust     │ External ID           ⟨5f3c…a91⟩  minted 14:02 ✓    │
│ ③ Hand off   │ ┌ WIRE · strip · Abstract half lit ───────────────┐ │
│              │ └────────────────────────────────────────────────┘ │
│              │ ⚠ Minted ONCE. Never regenerate — that is the bug  │
│              │   this product exists to remove.  [Export pack →]  │
```
- Step 1 shows connection **status + [Change] → Settings**; the duplicated key/tenant/Test form is deleted. Every machine
  value renders in an engraved well (device B), click-to-copy.
- Step 3 = the baton-pass takeover as a beat on the wire: rows collapse into the hexagonal capsule, it seals with a teal ring
  sweep (320ms), sha256 types on in mono, and the capsule **travels the wire** toward the DevOps half — then becomes the
  `Handoff` LED glyph. Continuity of the metaphor.

### 5.3 Build `#/devops` (pink) — Act 2, five steps

```
│ BUILD · AWS SOURCE                                     ⌘K        │
├──────────────┬───────────────────────────────────────────────────┤
│ ① Source   ✓ │ STEP 2 — ARCHITECTURE                             │
│   cloudtrail │ Routing  [Direct] [SNS fan-out] [EventBridge]      │
│ ▶② Architect │ ┌ WIRE · full · layers: Flow ▣ Security ▣ Fail ▢ ┐ │
│ ③ Generate   │ │ ┌customer account────────┐ ┌Abstract (per-   │ │
│ ④ Deploy     │ │ │[S3 my-logs]→[SQS ct]⚿  │ │  tenant)      ◆ │ │
│ ⑤ Outputs &  │ │ │      └─────→[SQS gd]───┼─┼──▶             │ │
│   handoff    │ │ └────────────────────────┘ └─────────────────┘ │
│              │ └───────────────────────────────────────────────┘ │
│              │ DLQ (●)On ( )Off   KMS [None|SSE|CMK]             │
│              │ ⚠ silent: producer needs kms:GenerateDataKey* in  │
│              │   the KEY POLICY  [← Back]         [Continue →]   │
```
- **Toggle group stays the input; the wire is the feedback.** "Click between S3 and SQS to insert SNS" is not an affordance
  anyone finds cold. Toggling inserts/removes a node in 320ms, siblings translate to make room. Nodes are *also* clickable
  once present — a shortcut, never the only path.
- Step 3 gains the two missing formats: `[CFN | Terraform | CLI | Ansible | GitHub Actions]` (all five generators exist). Wire
  collapses to the 56px strip, the node being configured lit. Regeneration = a 3-line skeleton with a `mask-image` shimmer,
  not an opacity pulse.
- Step 4 deploy: resource-rail dots grey→amber(pulse)→teal above the streaming terminal; elapsed timer in mono tabular-nums;
  cancel always visible; 15s → offer background, 60s → ETA. Step 5 → the baton pass (§5.2).

### 5.4 Connect `#/connect` (teal) — Act 3, four steps

Import (dropzone → per-field teal checks) · Integration (`default.*` MANAGED vs `<acct>.*` LOCAL badges; preselects the S3-SQS
source when the handoff says so) · Validate · Create & verify.

```
│ ▶③ Validate  │ STEP 3 — VALIDATE                                  │
│              │ ┌ [S3]──▶[SQS]═══teal arc═══▶◆ ABSTRACT ────────┐  │
│              │ └───────────────────────────────────────────────┘  │
│              │ ✓ AssumeRole OK · 412ms      ⟨arn:aws:iam::…⟩      │
│              │ ⚠ proves TRUST, not delivery — notification_       │
│              │   attached: false                                  │
```
- Validate success draws the arc into `◆ABSTRACT` and turns **that segment only** teal. Failure lights the failing hop instead
  — the error names the hop, not the API.
- Step 4 verify: `0 messages` (AWS-side) and `N messages, 0 events` (parse-side) are distinct wire states — the first dashes
  `S3→SQS` amber, the second dashes `SQS→Abstract`. On first real event: **ENERGIZE** (§3). Then the cleanup card: revoke the
  onboarding key (keys have no scopes; short expiry is the only control).

### 5.5 Advisor `#/advisor` — four tabs `[Tree | Patterns | Gotchas | Code]`

Tree: one question, 2–3 large answer cards, left path rail (clickable to rewind), a live "leaning" strip that **is the wire's
own shape** — each answer inserts or removes a node. End state = full pattern card + `[Open in Build →]` + `[See the code →]`
+ a Copy-link that actually carries `&p=<id>`. Pattern cards render the **same** spec at `density:'mini'` — one renderer, four
sizes. Gotchas keep the amber-left-border card list, a service-chip filter and a stable `#g-<id>` anchor.

### 5.6 Template Library — **deleted**, with all three jobs rehomed

It called `/api/templates/generate` with `bucket:"YOUR-BUCKET"`, an invented account and a fixed source list: two nav items,
the same artifacts, one strictly worse. Deleting it costs nothing **iff** all three real jobs land:

| Job | New home | Mechanism |
|---|---|---|
| "Show me the code for the EventBridge pattern before I commit" | **Advisor → Code tab** | pattern card gains `[See the code →]`; the tab renders the code viewer against the *pattern's* spec, not dummy input. Honest home: it is an Advisor question asked in Advisor tense |
| "Same scenario, other format" | **Build step 3** | the format toggle already lives there; it gains Ansible + GitHub Actions |
| **Bulk "download all 7 scenarios"** | **Settings → Export** | `tplDownloadAll()` survives verbatim; only the entry point moves. Do not orphan it — the one thing the wizard genuinely cannot reproduce |
| *net* | — | −1 nav item, −1 duplicate generator path, +1 Advisor tab, **0 capability lost** |

### 5.7 Settings `#/settings`

Single column, 720px. **Abstract API** (env select, key status `•••• set · 41 chars` + replace/clear, tenant, Test connection,
mint short-expiry key) — now the *only* place connection state is edited · **AWS** (detected CLI version/profile/region,
re-probe) · **Export** (Download all scenarios + format toggle) · **Appearance** (theme, reduced motion, rail collapsed).
Destructive "Clear session data" pink-ghost, bottom, typed confirm. Every key line repeats: held in this tab's memory only,
never written to disk.

## 6. Motion — one rule, and the guardrails

**The single loop rule (replaces the three conflicting versions).** Nothing loops, with three exceptions: **packets on the
wire loop while the diagram is hovered or keyboard-focused**, and **continuously only while real events are actively
arriving** (live poll returning rows) — stopping the moment the poll goes quiet; plus the streaming-log caret. Everything
else — path traces, node inserts, the ENERGIZE wipe, the validate arc, the baton pass — is **one-shot, state-triggered**.

| Trigger | Motion | Duration |
|---|---|---|
| Hover / toggle / border change | fade + ≤2px lift | `--t-fast` 120ms |
| Step change, pane swap | out fade 120ms; in slide 8px + fade | `--t-base` 200ms (`view-transition-name:pane`) |
| Diagram mount, routing change, source added, DLQ/KMS toggled | one-shot path trace, source→sink, 60ms per hop | `--t-hero` 600ms `--ease-out` |
| Validate pass | arc draw + 2 pulse rings | 500 / 900ms |
| Baton pass | rows → capsule → seal → sha type-on | 1.4s total, once |
| First real event | **ENERGIZE** | 1.8s, once per onboarding |

**Premium guardrails.** One glow per view — if two things glow, neither is important · machine truth is always mono in a well
· colour is state, never paint · animate causality, never furniture · depth from the ramp and hairlines, `--shadow-2` only for
transient layers · exits 40% shorter than entrances · control edges never animate ("if everything moves, nothing is moving") ·
never two celebrations in one session — lesser successes get a teal segment and a 1.2s chip · **every animated end state is
also a class**, so reduced-motion, reload and view transitions all land in the same place.

**Reduced motion** is per-device, not a blanket `*` override (§3): traces and packets off, state colours applied instantly,
wire + Relay Rail still carrying all the information, arrowheads and numbered callouts carrying direction. **Resilience:**
persist wizard state, filters, layer toggles and log-follow across reload — a DevOps user who reloads mid-deploy must not lose
the External ID.

## 7. Implementation checklist — ordered by impact per effort

| # | Task | Effort | Unblocks / why here |
|---|---|---|---|
| 1 | **Embed the 4 base64 woff2 faces + OFL**; set `display-xl` to 64px | ~2h | Nothing else visual moves the needle until Barlow Semi Condensed is on screen. Blocks every other design item |
| 2 | **Token swap**: solid `--edge*`, new surface ramp + `--surface-4`, light column, `--ink-3-sm`, tabular-nums | ~1h | Pure token edit, no markup. Fixes the "undifferentiated black" and the light-theme edge bug |
| 3 | Deep-link fixes P1/P2/P3 (`q.gotcha` sets the tab; Copy-link carries `&p=`; tree state in the URL) | ~15 lines | Diagnose, inline gotcha callouts and SE link-sharing all depend on these |
| 4 | Rail: fixed 208px labelled, grouped, dimmed, no `position` change on hover; inline both logo `<symbol>`s | ~3h | Kills the reported nav confusion and the last two network requests |
| 5 | **Build THE WIRE**: `derive()` + `renderSVG(spec,{density})` + sprite; delete `DIAGRAMS`; wire into Build step 2 | ~1–2d | The product's face; §3, §4, §5 all consume it. Biggest single item — start it as soon as 1–2 land |
| 6 | Relay Rail component | ~2h | The "one app" glue; makes the split in 7 legible |
| 7 | **Split `#/security` → `#/prep` + `#/connect`** (leave `#/devops`), redirect stubs, Copilot chip re-key | ~120 lines | Delivers the IA argument; ends the stepper that spans two teams' workdays |
| 8 | **ENERGIZE** on first real event, wired to the existing verify poll | ~4h | Cheap once the wire exists; it is the moment the app is remembered for |
| 9 | 3-door Start + file-as-router key sniff | ~60 lines | Removes the wrong-order lesson; zero-decision entry |
| 10 | `#/diagnose` shell over existing JSON | ~90 lines, **0 new content** | The recurring job finally gets a door |
| 11 | Delete Templates; Advisor **Code** tab; `tplDownloadAll` → Settings | net −40 lines | −1 duplicate generator, 0 capability lost |
| 12 | States pass: skeleton shimmer, long-job ladder, ghosted-wire empty states, engraved wells + click-to-copy | ~4h | Where the app currently loses on every screen |
| 13 | Live hairline (device C) on exactly one element per view | ~1h | The difference between austere and dead |
| 14 | `emit_drawio(spec)` + `/api/export/drawio`; browser-side PNG; `data/diagram-stencils.json` | ~1d | Customer-editable artifact; strictly additive, ship last |
| 15 | Merge Settings ⟷ Prep form; Express mode (External ID reused, never re-minted) | ~110 lines | Removes duplicate state; serves one-person customers |

**Open — all `verify:`** light-theme token contrast (untested) · JetBrains Mono OFL file in the vendored version ·
`pathLength="100"` normalization inside `<marker>`-terminated paths in Safari · draw.io `content`-attribute SVG round-trip
after our own post-processing · canvas `toBlob` labels when Barlow is absent on the customer machine · whether any
customer-facing doc already links `#/runbooks?id=…` (if so the redirect stub is mandatory, not optional).
