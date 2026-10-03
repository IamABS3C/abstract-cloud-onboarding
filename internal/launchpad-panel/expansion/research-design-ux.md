# Design + UX intel — why the Launchpad reads PLAIN, and the one thing that fixes it

Scope: a **delta against** [`panel/design-spec.md`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/design-spec.md) (cited by its § numbers) and the shipped
[`static/index.html`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html). Nothing here re-derives §3/§5 — it overrides, adds, or cuts.
Constraint respected throughout: **one self-contained HTML file, no CDN, no framework, no network at runtime.**
Brand is fixed (bg `#060608`; pink `#FF216B`/`#E8005D`/`#C2004C`; teal `#01e69d`; amber `#f5c61e`; blue `#2e9bf0`; Barlow + Barlow Semi Condensed + JetBrains Mono).

---

## 0. Diagnosis — a good spec landed flat for four measurable reasons

| # | Cause | Evidence (measured, not asserted) | Severity |
|---|---|---|---|
| **1** | **The brand typefaces are not rendering. At all.** | `grep -c '@font-face' static/index.html` → **0**. `grep -c 'font/woff2'` → **0**. No `woff`/`Barlow` reference in `launchpad.py` or `make_portable.py`. `system_profiler SPFontsDataType` → no Barlow, no JetBrains Mono installed on this machine. Every heading falls back to Avenir Next, every ARN to SF Mono, `Barlow Semi Condensed` → `Arial Narrow`. | **Blocking** |
| **2** | **Surface ramp + border alpha are below perceptual threshold, and inconsistent.** | `--border:rgba(255,255,255,.08)` composites to **#1A** on `--bg`, **#1F** on `--surface-1`, **#24** on `--surface-2`, **#2A** on `--surface-3` — one token, a 16-level swing, four different edges. Even `--border-strong` (#37) lands *below* Radix's step-6 "subtle border for non-interactive components" (#3a3a3a). | High |
| **3** | **The five premium rules stack into a prohibition that guarantees flatness.** | §5: one glow per view **+** color-is-state-never-paint **+** no-gradients-on-cards-**ever** **+** nothing-loops **+** depth-from-hairlines (at alphas that don't read, per #2). Every at-rest hierarchy device is removed simultaneously. Restraint with nothing to be restrained *around* is just grey. | High |
| **4** | **Nav is confusing for a diagnosable reason, not a taste reason.** | `.rail{position:sticky}` → `.rail:hover{position:fixed;width:240px}` + `.rail:hover~.shell{margin-left:72px}`: a **layout-mode change on hover**. Labels sit at `opacity:0` until hover, so five abstract concepts ("Advisor", "DevOps Lane") are carried by unlabeled 22px glyphs. There is no spatial model of *where you are in the pipeline*. | High |

**The through-line:** the spec spent its entire budget on restraint and none on a signature. Fix #1 and #2 and it becomes competent. Fix #3 and #4 and it becomes navigable. Only §4 below makes it *unforgettable*.

---

## 1. Fix #1 — embed the fonts (headline; do this before any other visual work)

"No external fonts" means **no network request**, not *no fonts*. Barlow, Barlow Semi Condensed and JetBrains Mono are OFL-1.1 — embedding is explicitly permitted.
Measured at build time (Google Fonts `latin` subset woff2, fetched 2026-07-28 with a Chrome UA):

| Face | woff2 | base64 |
|---|---:|---:|
| Barlow 400 | 15,656 B | 20,874 B |
| Barlow 500 | 15,640 B | 20,853 B |
| Barlow 600 | 15,832 B | 21,109 B |
| Barlow Semi Condensed 600 | 15,960 B | 21,280 B |
| JetBrains Mono 400 | 21,212 B | 28,282 B |
| **4-face set** (drop Barlow 500) | **68,660 B** | **91,545 B** |

**Decision: two-track, both zero-CDN.**

| Mode | Delivery | Cost |
|---|---|---|
| Server mode (`python3 launchpad.py`) | ship 4 `.woff2` under `static/assets/fonts/`, `@font-face{src:url('/assets/fonts/…')}` — `launchpad.py` already serves `static/assets` with traversal blocked | HTML stays ~118 KB; fonts cached by the browser |
| Portable / single-file export (`.pyz`, air-gap runbook, artifact) | base64 `data:font/woff2;base64,…` inlined | +91.5 KB → ~209 KB total. woff2 is already Brotli'd, so it will **not** compress further inside the `.pyz` — budget the full 91.5 KB |

Build step (add to [`make_portable.py`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/make_portable.py)): fetch the CSS2 API once with a Chrome UA, pull the `/* latin */` blocks only, write `static/assets/fonts/*.woff2` + a generated `fonts.css`; inline-vs-link chosen by mode. `pyftsubset` is **not** required — Google already serves per-subset files (verified: 18 subset URLs in the response, `latin` isolated cleanly). Commit `OFL.txt` next to the fonts. *(verify: confirm JetBrains Mono ships OFL-1.1 in the version you vendor — assumed, not fetched.)*

**Type-scale changes this unlocks** (overrides §3.2): Barlow Semi Condensed 600 is narrow enough to go big — `display-xl` **40px → 64/60px, tracking .01em, `text-wrap:balance`**. Uppercase condensed at 64px *is* the identity; at 40px in Avenir Next it is nothing. Add `font-variant-numeric: tabular-nums` to every mono value so ARNs/counts/timers stop jittering.
**Degradation (air-gap, fonts unavailable):** fall back to `'Roboto Condensed', 'Arial Narrow'` for display, drop uppercase tracking to .04em, and reduce `display-xl` to 48px — but state plainly that the identity is halved without the real faces.

---

## 2. Fix #2 — corrected surface + edge system (overrides §3.1)

Anchor: Radix dark-gray semantics — 1–2 app background, 3–5 component fills, **6 = subtle border on non-interactive containers, 7 = subtle border on interactive, 8 = strong border + focus ring**, 11–12 text ([usage](https://www.radix-ui.com/colors/docs/overview/usage), [values](https://unpkg.com/@radix-ui/colors@3.0.0/gray-dark.css): `#111111 #191919 #222222 #2a2a2a #313131 #3a3a3a #484848 #606060`).

| Token | Now (dark) | **Dark → change to** | **Light `[data-theme=light]` (required)** | Why |
|---|---|---|---|---|
| `--bg` | `#060608` | `#060608` (keep) | `#F4F4F6` (keep) | brand-fixed |
| `--surface-1` (rail, statusbar) | `#0C0C11` | `#0B0B10` | `#EDEDF1` | keep the rail *dimmer* than content — Linear: "don't compete for attention you haven't earned" |
| `--surface-2` (cards) | `#111118` | `#15151D` | `#FFFFFF` | content plane must win; +6 levels is the cheapest hierarchy you can buy |
| `--surface-3` (inputs, code) | `#17171F` | `#1D1D27` | `#E9E9EF` | code/terminal reads as a recessed instrument, not as page |
| `--surface-4` *(new)* | — | `#262633` | `#DEDEE6` | nested rows, hover fills, chip backgrounds — the missing step |
| `--edge` | `rgba(255,255,255,.08)` | **`#2E2E3A` (solid)** | **`#D6D6DE`** | one token = one rendered edge everywhere; ≈ Radix step 6 relative to this base |
| `--edge-strong` | `rgba(255,255,255,.16)` | **`#42424F` (solid)** | **`#B4B4C0`** | interactive/hover borders ≈ Radix 7 |
| `--edge-focus` | — | **`#5A5A6E`** + the blue ring | **`#8A8A99`** | Radix 8 |
| `--ink-3` | `rgba(255,255,255,.45)` | `.45` for ≥14px only; **`.58`** for 11px overlines | `rgba(6,6,8,.45)` → **`.55`** for 11px | `.45` on `--surface-2` = `#7C7C7E` ≈ 4.5:1 — right at threshold, and overlines are 11px/600 (normal-text rules apply) |

⚠ **Going solid means the `[data-theme=light]` block must now redefine `--edge`, `--edge-strong`, `--edge-focus` and `--surface-4` explicitly** — the current alpha tokens only survived light mode because the light block overrode them. Ship both columns together or light mode gets dark slabs on `#F4F4F6`. (Light values above are starting points — **verify: not contrast-tested**.)

**Rule (new):** *borders are solid hex per theme, never alpha.* Alpha borders over a four-step ramp produce four different edges from one token — that is exactly why the UI reads as undifferentiated black. Keep alpha only for the `rgba(255,255,255,.05)` hairline between rows **inside** a single dense table.
Keep §3.1's `--shadow-1` inset top bevel; Vercel's Geist does the same border-first thing — 1px border defines static elements, real shadow is reserved for transient overlays, with an inner highlight ring doing the "glow from within" ([Geist breakdown](https://www.designsystems.one/design-systems/vercel-geist), secondary source).

---

## 3. Fix #3 — spend the restraint budget (amends §5)

| §5 rule | Verdict | Amendment |
|---|---|---|
| 1. One glow per view | **Keep** | unchanged — it's what makes §4 land |
| 2. Machine truth is mono | **Keep + strengthen** | add `tabular-nums`, a recessed 1px inset well behind every value, and click-to-copy on every mono string (see §6) |
| 3. Color is state, never paint | **Keep** | unchanged |
| 3b. "No gradients on cards, **ever**" | **Amend** | → *"No gradient as decoration. Exactly one animated conic hairline is permitted, on the single element that is currently in play."* This is the whole difference between austere and dead. |
| 4. Nothing loops | **Amend** | → *"Nothing loops except THE WIRE (§4), and the wire only carries packets when real data moved."* Motion that reports state is not decoration. |
| 5. Depth from hairlines | **Keep, but at the alphas in §2** | the rule was right; the values made it invisible |

**The three signature devices** (all the visual identity, nothing else):

| Device | Technique (single-file safe) | Where it may appear |
|---|---|---|
| **A. THE WIRE** | one inline `<svg>`, `stroke-dasharray` draw + `offset-path` packets, morphed across routes with `view-transition-name` | everywhere — §4 |
| **B. Engraved machine-truth** | `background:var(--surface-3); box-shadow: inset 0 1px 0 #0000008c, inset 0 -1px 0 #ffffff0a; border-radius:5px` around every mono value; hover reveals a 12px copy glyph | every ARN, queue URL, external ID, sha256, count, duration |
| **C. Live hairline** | `@property --a{syntax:'<angle>';…}` + `border:1px solid transparent; background: linear-gradient(var(--surface-2),var(--surface-2)) padding-box, conic-gradient(from var(--a), transparent 0 70%, var(--pink) 85%, transparent 100%) border-box;` animating `--a` 0→360deg over 6s | **one** element per view: active wizard pane, or the running job card, or the primary CTA — never two |

`@property` is Baseline since 2024-07-09 (Chrome 85, Safari 16.4, Firefox 128) — [web.dev](https://web.dev/blog/at-property-baseline), [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/@property), technique writeup [ryanmulligan.dev](https://ryanmulligan.dev/blog/css-property-new-style/).

---

## 4. THE signature moment — **ENERGIZE** (commit to this; it replaces §3.4's four-wow list)

**The device: THE WIRE.** One persistent inline-SVG object that renders *the topology the user is actually building* — `[S3] → (SNS?) → [SQS] → ⤵DLQ? → ◆ABSTRACT` — and lives on every screen. It is not a diagram *of* the app; it **is** the app's spatial model, which is also the fix for cause #4.

| Screen | The wire's form | Behaviour |
|---|---|---|
| Home | hero, full width, ~180px tall | gray, unenergized; one slow idle packet — "nothing is wired yet" |
| Advisor | same object, center stage | each tree answer **inserts/removes a node** live; the "leaning" strip is the wire's own shape |
| DevOps step 2 | same object, 120px | **Keep the labeled `[Direct][Fan-out][EB]` toggle group as the input — the wire is the feedback.** Diagram-as-control fails discoverability ("click between S3 and SQS to insert SNS" is not an affordance anyone finds cold). Toggling inserts/removes the node (320ms `--ease-out`, siblings translate to make room); DLQ drops a stub branch; CMK stamps a key glyph **on the edge it actually protects**. Nodes are *also* clickable once present, as a shortcut, never as the only path |
| Steps 3–4 | collapses to a **56px strip** pinned under the status bar | the node you are configuring is the lit one — permanent "where am I" |
| Baton pass (step 5 → Security step 1) | takeover | outputs collapse into the capsule, and the capsule **travels the wire** from the AWS half to the Abstract half. Not a separate scene — the same object, zoomed |
| Validate | strip | `AssumeRole` OK draws the arc into `◆ABSTRACT` and turns **that segment only** teal |
| **Verify events** | strip → expands to hero one last time | **ENERGIZE** |

**ENERGIZE — the moment.** When the verify poll returns its first real event:

1. A teal duplicate of the wire path, `stroke-dashoffset` at full, wipes **left→right end-to-end in 900ms** (`--ease-in-out`) — the circuit lights, in the order the data actually traveled.
2. Each node pops to teal as the wipe crosses it (60ms stagger), with an SVG `feGaussianBlur` glow — not `box-shadow`, so the glow follows the stroke geometry.
3. **N real packets** (capped 8) launch along `offset-path`, one per event in the poll — *this is the honesty that makes it memorable: the motion is data, not decoration.*
4. The last packet lands in a card that expands with **the actual first parsed record**, ACS fields highlighted (`related.user`, `event.action`, `cloud.account.id`), and one mono line: `first event · 4m 12s after create · parsed OK`.
5. One toast, the app's only exclamation mark (per [`flows-and-copy.md`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/flows-and-copy.md) §B7): "Onboarding complete!"

**Why this one and not the baton pass:** the baton pass is a *process* milestone (two humans agreeing); ENERGIZE is the *outcome* the customer bought — their data, moving, proven parsed, with a stopwatch. It also subsumes the baton pass as a beat on the same object, so the app has one metaphor instead of four unrelated wows. And it directly serves the onboarding KPI the competitive research already identified (`panel/research.md` §1.3, §4.2: time-to-first-value; Orca sells "24 hours" — this shows *minutes, live, with proof of parsing*).

**Implementation notes (all verified-supported):**
- Single source of truth for the path: author `<path id="wire" d="…">`, then in JS `el.style.offsetPath = 'path("' + document.getElementById('wire').getAttribute('d') + '")'` — never duplicate the `d` string into CSS (the current `.flowline .packet` rule hard-codes it; that will drift).
- Route-to-route morph (hero ↔ 56px strip) via `document.startViewTransition()` + `view-transition-name:wire`. **Same-document view transitions are Baseline Newly available since 2025-10-14** ([web.dev](https://web.dev/blog/same-document-view-transitions-are-now-baseline-newly-available)). Do **not** use the `@view-transition` at-rule (cross-document; Chromium-only). Failure mode is "no morph", never "broken".
- **Two VT constraints that will bite** — a view transition interpolates a *snapshot's* size and position; it does **not** tween SVG geometry. So (a) keep `viewBox` and every path `d` **identical** across a route change and let VT interpolate only the container box — otherwise the hero→strip change renders as a stretched bitmap cross-fade, not a morph; run node insertion/removal as its own CSS animation **inside** the wire, sequenced before or after the transition, never during. (b) `view-transition-name` must be unique at any instant — if a hero wire and a strip wire are both in the DOM mid-swap the transition silently skips; render **one** wire element and re-parent/resize it.
- Segment states are class swaps on `<g>` elements: `.seg{stroke:var(--edge-strong)} .seg.live{stroke:var(--teal)} .seg.err{stroke:var(--pink)}` — the wire doubles as the error display (a broken segment shows exactly *which hop* failed: notification not attached = the `S3→SQS` segment is dashed amber, which is precisely the "validated but zero events" state).
- `prefers-reduced-motion`: no wipe, no packets — segments switch color instantly and the first-event card appears. Same information, zero motion.

---

## 5. Fix #4 — navigation (overrides §2.1)

| Change | Detail |
|---|---|
| Kill the hover-expand | Rail is **fixed 208px** with always-visible labels, or **collapsed 72px** by explicit user toggle (persisted). No `position` change on hover, ever — that is the jump users read as "confusing". |
| Rail dims, content wins | `--surface-1` stays below `--surface-2`; rail label ink `--ink-3`, active item `--ink` + 3px pink bar. Linear's refresh made the sidebar "a few notches dimmer" so the main area takes precedence ([Linear](https://linear.app/now/behind-the-latest-design-refresh)). |
| Group the rail by role | `LANES` → DevOps · Security. `REFERENCE` → Advisor · Templates · Runbooks. `SETTINGS`. Five flat icons with no headings is the confusion. |
| Command palette is primary nav, not a bonus | ⌘K should reach every route **and** every action (generate CFN, copy role ARN, run validate, mint key). Evil Martians' 2026 dev-tool brief puts searchable command surfaces at #2 and notes they should expose their own keybindings so learning is a side effect ([Evil Martians](https://evilmartians.com/chronicles/six-things-developer-tools-must-have-to-earn-trust-and-adoption)). |
| Spatial anchor | THE WIRE strip (§4) under the status bar answers "where am I in the pipeline" better than any rail icon can. |
| Stepper is not the map | Keep the vertical stepper (§2.2) but make step transitions use `view-transition-name: pane` — near-free premium feel on multi-step flows, degrades to the existing 200ms fade. |

---

## 6. States — where the app currently loses (adds to §4.10)

| State | Now | Prescription |
|---|---|---|
| Loading (generate) | none | 3-line skeleton with a **left-to-right shimmer using `mask-image` + a translating gradient**, not opacity pulsing. ≤100ms perceived feedback on every interaction; 200ms is the comfort ceiling ([Evil Martians](https://evilmartians.com/chronicles/six-things-developer-tools-must-have-to-earn-trust-and-adoption)). |
| Long job (deploy, validate, verify poll) | `.term` log pane | **Stream partial results immediately**; resource rail dots gray→amber(pulse)→teal; make cancel cheap and always visible; after 15s offer "keep running in background", after 60s show an ETA — the documented escalation ladder for long tasks ([Particula](https://particula.tech/blog/long-running-ai-tasks-user-interface-patterns)). Elapsed timer in mono, tabular-nums. |
| Empty | `.empty` = a 44px emoji glyph | Replace with a **ghosted WIRE** at 20% opacity plus one sentence + one action ("No handoff yet — build one in the DevOps lane →"). Every empty state should show the object the screen is *about*, unpowered. |
| Success | toast | Reserve the full ENERGIZE for verify. Lesser successes: teal segment + a 1.2s "Copied"/"Validated" chip. Never two celebrations in one session. |
| Error | pink callout | Errors name **the hop**, not the API: light the failing wire segment, and put the fix in a mono block that is one click to copy. Never colored body text (§3.5 — keep). |
| Destructive / tenant writes | confirm modal | Keep the typed-tenant gate. Add the "propose → preview diff → apply/revert" shape for anything the copilot suggests ([Evil Martians](https://evilmartians.com/chronicles/six-things-developer-tools-must-have-to-earn-trust-and-adoption) #6). |
| Resilience | none | Persist wizard state, filters, and log-follow across reload ("lossless by default", same source). A DevOps user who reloads mid-deploy must not lose the External ID. |

---

## 7. Technique menu — everything usable inside one file

| Technique | Buys | Support | Fallback |
|---|---|---|---|
| `@property` + conic border | live hairline (device C) | Baseline 2024-07-09 ([web.dev](https://web.dev/blog/at-property-baseline)) | static 1px `--edge-strong` |
| `document.startViewTransition()` + `view-transition-name` | wire morph, step transitions | **Baseline newly available 2025-10-14** ([web.dev](https://web.dev/blog/same-document-view-transitions-are-now-baseline-newly-available)) | instant swap (already the current behaviour) |
| `@view-transition` at-rule | — | **Chromium-only**, not Baseline ([MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/@view-transition)) | **do not use** |
| `offset-path:path()` | packets on the wire | already shipping in `.flowline` | opacity fade |
| SVG `<filter>` `feGaussianBlur` + `feMerge` | glow that follows stroke geometry | universal | `filter: drop-shadow()` |
| `mask-image` gradient | grid dissolve (already used), skeleton shimmer, wipe reveals | universal | plain opacity |
| `color-mix()` | tint/state colors from 3 brand hues without hand-mixing 20 tokens | Baseline 2023; already used in `.statusbar` | precomputed rgba |
| `tabular-nums` / `font-variant-numeric` | non-jittering counters, timers, byte counts | universal (needs real JBM — §1) | — |
| `@container` | wire strip + code pane reflow without media-query thresholds | Baseline 2023 | existing `max-width:1280px` query |
| `scroll-driven animations` (`animation-timeline`) | — | **not Baseline** — Firefox stable still flagged as of 2026 | **enhancement only, or skip** |
| Canvas 2D | — | — | **not needed**; SVG covers every effect above and stays inspectable/themeable |

---

## 8. Reference teardown — what to take, and from where

**Documented (cited):**

| Source | Technique | Take into Launchpad |
|---|---|---|
| [Linear — design refresh](https://linear.app/now/behind-the-latest-design-refresh) | "Structure should be felt not seen" — softened dividers; sidebar dimmed so content takes precedence; smaller icons, no colored icon backgrounds | §2 ramp, §5 rail dimming; strip decorative color from rail icons |
| [Radix Colors](https://www.radix-ui.com/colors/docs/overview/usage) + [dark gray values](https://unpkg.com/@radix-ui/colors@3.0.0/gray-dark.css) | 12-step scale with borders at 6/7/8 | §2 edge tokens |
| [Vercel Geist breakdown](https://www.designsystems.one/design-systems/vercel-geist) *(secondary source)* | border-first elevation; multi-layer shadow with inner highlight ring; shadow reserved for transient layers | keep §3.1 `--shadow-1` bevel, restrict `--shadow-2` to overlays |
| [Evil Martians — 6 things dev tools must have in 2026](https://evilmartians.com/chronicles/six-things-developer-tools-must-have-to-earn-trust-and-adoption) | ~100ms feedback / 200ms ceiling; stream partial results; cheap cancel; command palette as primary discovery; lossless state; propose→preview→apply for AI | §5 palette, §6 states, copilot dock |
| [Long-running task UI patterns](https://particula.tech/blog/long-running-ai-tasks-user-interface-patterns) | 15s → background offer, 30s → prominent, 60s → ETA | deploy + verify-poll |
| [Same-document view transitions Baseline](https://web.dev/blog/same-document-view-transitions-are-now-baseline-newly-available) · [`@property` Baseline](https://web.dev/blog/at-property-baseline) | the two APIs the signature depends on | §4, §7 |

**Observed, not documented** — treat as design judgement, not evidence: Stripe/Datadog's "one accent, everything else neutral" density discipline; Warp/Raycast's mono-first instrument feel and palette-first navigation; Sentry's "show the failing hop, not the stack trace" error framing; Grafana Saga's dense-panel calm. Grafana publishes Saga assets + Storybook ([grafana.com/developers/saga](https://grafana.com/developers/saga/resources/)) if hard tokens are wanted later.

---

## 9. Cut list — remove from `design-spec.md`

| Cut | Reason |
|---|---|
| §2.1 rail hover-expand overlay + `~ .shell` margin hack | layout-mode change on hover = the reported confusion |
| §3.4's four co-equal "wow moments" | four wows = zero wows; keep ENERGIZE as *the* moment, baton pass + validate demoted to beats **on the wire** |
| §5 rule 3's absolute "no gradients, ever" | amended in §3 above |
| §3.1 alpha borders | replaced by solid `--edge` / `--edge-strong` |
| `.empty .glyph` emoji | replaced by the ghosted wire |

---

## 10. Do-this-first order

1. **Embed the fonts** (§1). Nothing else moves the needle until Barlow Semi Condensed is on screen. ~2h.
2. **Swap the ramp + solid edges + `display-xl` 64px** (§2). Pure token edit, no markup. ~1h.
3. **Rail: fixed labels, grouped, dimmed; ⌘K reaches every action** (§5). ~3h.
4. **Build THE WIRE as one component**, drive it from wizard state, morph via view transitions (§4). ~1–2d — this is the product's face.
5. **ENERGIZE on first real event**, wired to the existing verify poll (§4). ~4h once the wire exists.
6. States pass (§6), live-hairline device on exactly one element per view (§3). ~4h.

---

### Unverified / to confirm
- JetBrains Mono license file in the vendored version is OFL-1.1 (assumed from upstream; not fetched here).
- Google Fonts CSS2 `latin` subsets remain stable byte-for-byte — vendor the files, don't fetch at runtime (runtime fetch would also violate no-CDN).
- Geist token specifics come from a secondary breakdown, not Vercel's own docs.
- The 15s/30s/60s background-offer ladder is one vendor's published pattern, not a standard.
- Contrast figures in §0/§2 are computed from the shipped CSS by hand — re-check with a contrast tool after the ramp change.
