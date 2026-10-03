# Architecture visuals that are actually good — diagram system for the AWS Launchpad

Scope: replace the three hardcoded `DIAGRAMS` strings at
[`static/index.html:743-747`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html)
with a data-driven diagram engine, and add a customer-editable export path.
Extends — does not restate — [`README.md`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/README.md),
[`panel/design-spec.md`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/design-spec.md),
[`data/architecture-advisor.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/data/architecture-advisor.json).

## 0. The one decision everything hangs off

**One spec object is the source of truth; two renderers consume it.**

```
S.devops.opts  ──derive()──▶  spec {meta, layers, groups[], nodes[], edges[], marks[], steps[]}
   (user choices)                    │
                                     ├─ JS  renderSVG(spec)   → inline SVG in the app  (live, animated)
                                     └─ PY  emit_drawio(spec) → .drawio mxfile         (customer-editable)
```

`derive()` is pure and lives in `data/diagram-vocab.json` + ~120 lines of JS; the
mxfile emitter is ~140 lines of stdlib Python vendored into `launchpad.py`. Sync
is structural, not procedural: **there is no second drawing to keep in step.**
If a spec key doesn't exist, neither renderer can invent it.

Everything below is downstream of that: the vocabulary defines the spec's node/
edge/mark types, the pattern table defines what `derive()` emits per routing mode,
the export section defines how the same spec becomes a file the customer owns.

## 1. Why the current diagrams are judged bad (concrete defects)

| Defect | Evidence | Consequence |
|---|---|---|
| Colors hardcoded `rgba(255,255,255,.5)` | `index.html:744-746` | **Invisible in light theme** (`--bg:#F4F4F6`) — an actual bug, not taste |
| Diagonal edges (`M260 60 330 24`) | `index.html:745-746` | Reads as sketch; every professional cloud diagram is orthogonal |
| Static strings, 3 of them | `DIAGRAMS` const | Ignores bucket, prefix, sources[], `dlq`, `kms` — the user's own architecture is absent |
| No boundaries | — | The two-account trust story (the entire product thesis) is undrawn |
| No failure surface | — | The 20 gotchas in the advisor pack have no visual home |
| No icons, no legend, no a11y text | — | Boxes with words are not a diagram |

## 2. Amendment to the motion rule (resolves a spec conflict)

`design-spec.md:196` says *"Nothing loops except the hero line and live-stream
caret"*; the brief asks for animation showing data flowing. Reconciliation, to be
written into the design spec as an amendment:

| Trigger | Motion | Duration |
|---|---|---|
| Diagram mounts / routing changes / source added / DLQ or KMS toggled | one-shot **path trace** (wires draw in, source→sink order, 60ms stagger per hop) | 600ms `--ease-out` |
| Card hovered or keyboard-focused | **packet loop** on flow edges only | 2.4s linear, infinite, stops on blur |
| Validate success (existing behaviour) | teal pulse, unchanged | 500ms |
| `prefers-reduced-motion: reduce` | no trace, no packets; arrowheads + numbered callouts carry direction | 0 |

Ambient looping is still banned. Flow animation is **event- and intent-driven** —
it answers "what did my change do?" and "which way does data move?", then stops.

## 3. Component vocabulary + exact technique

All geometry on a **24px grid**; node box **168×72**; lane pitch 112; gutter 72.
Layout is computed by `derive()` (deterministic, no measurement, no layout lib).

| Element | SVG | Technique / gotcha |
|---|---|---|
| **Icon** | `<use href="#ic-s3"/>` into a hidden `<svg><symbol id="ic-s3" viewBox="0 0 24 24">` sprite defined once in the page | Same-document `<use>` only. External `<use href="file.svg#x">` is blocked and would break the `.pyz`/CSP posture |
| **Node** | `<g class="n" transform="translate(x,y)">` → `rect rx=10` + `use` + `text.lbl` + `text.sub` | `text.sub` carries the user's literal value (`my-security-logs`, `AWSLogs/`), truncated at 22 chars with `<title>` full text |
| **Boundary** | `<rect class="bnd" rx=14>` + `<g class="chip">` label at top-left | Customer account: solid `--border-strong`. Abstract-managed account: `--pink` @ 40% + `--tint-pink` fill. Region: `stroke-dasharray:6 5`. Never nest >2 deep |
| **Flow edge** | two coincident paths: `path.wire` (static) + `path.pkt` (animated) | Set **`pathLength="100"`** on both. Then one CSS rule animates every edge identically regardless of real length: `stroke-dasharray:4 96; animation: pkt 2.4s linear infinite` with `@keyframes pkt{to{stroke-dashoffset:-100}}`. This is the single highest-leverage trick in the system — no per-edge JS, no `getTotalLength()` |
| **Draw-on trace** | same `pathLength=100`: `stroke-dasharray:100;stroke-dashoffset:100;animation:draw .6s var(--ease-out) forwards` | Reuses the same normalization; `animation-delay` = hop index × 60ms |
| **Edge routing** | orthogonal only: `M x0 y0 H xm A 8 8 0 0 1 … V y1 H x1` | 8px rounded corners. **No diagonals.** Fan-out uses one vertical bus column at `xm` |
| **Arrowhead** | one `<marker id="ah" orient="auto-start-reverse" markerUnits="userSpaceOnUse">` | `markerUnits="userSpaceOnUse"` stops the head scaling with stroke-width |
| **Control edge** (IAM trust, not data) | `stroke-dasharray:2 4`, no packet, no arrowhead, `--ink-3` | Data edges animate; control edges never do. That distinction is the anti-clutter engine |
| **Numbered callout** | `<circle r=9 class="step">` + `<text>N</text>`, tied to an ordered list rendered under the SVG | Stolen from AWS reference architectures — the sidebar list carries the prose so the canvas stays clean |
| **Gate mark** (KMS) | `<g class="gate">` straddling an edge: `<rect w=18 h=18 rx=4>` + key glyph | A gate sits **on** an edge, never in the flow. See §5 |
| **Break mark** (loud failure) | pink `<path>` X notch + 6px gap punched in `path.wire` via a second `<rect>` in `--surface-2` | Reads as a severed wire |
| **Ghost mark** (silent failure) | amber `stroke-dasharray:1 5` overlay + `⚠ silent` chip | Visually different from a break **on purpose** — silent ≠ loud |
| **Blind-spot mark** | grey bracket under a hop + `no DLQ on this hop` chip | Marks absence, which no other vocabulary element can |
| **Legend** | inline chip row under the SVG, not a boxed legend | Boxed legends steal canvas and get ignored |
| **Theme** | every stroke/fill = `var(--pink)`, `var(--ink-2)`, `currentColor` | **Never** literal `rgba(255,255,255,…)` inside SVG. Fixes the light-theme bug outright |
| **A11y** | `<svg role="img" aria-labelledby="t d">` + `<title>` + `<desc>` auto-built from the spec | The `<desc>` is the same sentence the copilot gets as screen context — one string, two consumers |

Responsiveness: `viewBox` from computed extents, `width:100%;height:auto`,
`max-width:880px`. Below ~720px `derive()` emits `orientation:"v"` (stacked lanes)
— a **different spec**, not a CSS reflow, so the export matches what was on screen.

## 4. How the diagram reacts to the user's own choices

`derive()` reads `S.devops.opts` (see `devStep2()` at `index.html:748`) and nothing else.

| User input | Spec effect |
|---|---|
| `opts.bucket` | S3 node `sub` = literal bucket name; empty → `your-log-bucket` in `--ink-3` italic + `unset` chip |
| `opts.prefix` / per-source `prefix`,`suffix` | prefix chip on the S3→queue edge; if two sources share **both** prefix and suffix, that edge gets a **break** mark + the `overlap-semantics` gotcha id (matches the app's existing overlap guard) |
| `opts.sources[]` | one lane per source. Cap render at **4 lanes**; beyond that collapse to `+N more sources` ghost lane (clutter cap, see §6) |
| `opts.routing` | see §5 table — changes topology, not just labels |
| `opts.dlq` | on → DLQ node + redrive edge per lane + `ApproximateNumberOfMessagesVisible` alarm chip; off → **blind-spot bracket** on every consumer hop |
| `opts.kms` = `sse` | small lock chip on queue node, no gate |
| `opts.kms` = `cmk` | **two** gate marks per lane (§5) + `key_management_service` node in the customer account, wired with control edges only |
| `opts.kms_key_arn` | gate tooltip/`<title>` shows the ARN tail; blank → gate turns amber `unset` |
| `opts.scenario` = `s3-existing` | S3 node gets an `existing — read-merge-write` chip and a control edge from a `PutBucketNotificationConfiguration` note |
| `opts.abstract_account_id` | Abstract boundary label = `Abstract ${id}`; blank → `Abstract (per-tenant — fetch from Security)` |
| `opts.external_id` | control edge label `sts:AssumeRole · ExternalId ✓` (present) or amber `ExternalId missing` |
| scenario `cloudwatch-logs` / `kinesis` / `sqs` | wholly different node set (log group→subscription filter→Firehose→S3, or stream→role) driven by the same vocabulary |

Two rules that keep it honest: (a) **an unset field is drawn as unset**, never
silently defaulted — the diagram is also a completeness check; (b) the diagram
never shows a resource the generated template doesn't create.

## 5. Per-pattern diagram design

Pattern ids match `architecture-advisor.json`. The differentiator column is what
the picture must make obvious in under two seconds.

| Pattern | Topology | Must-show differentiator | Marks |
|---|---|---|---|
| `direct` | S3 → SQS ×N (one QueueConfiguration per prefix) | N notification rules on **one** bucket; the 100/bucket ceiling | blind-spot bracket on S3→SQS (`direct-hop-has-no-dlq`); prefix chips |
| `sns-fanout` | S3 → SNS → SQS ×N | filter policy lives on the **subscription**, drawn as a chip **on the edge leaving SNS**, not on the topic | subscription-DLQ nodes (delivery-side) distinct from redrive DLQs (consumer-side) |
| `eventbridge` | S3 → default bus → rule ×N → SQS ×N | the **input transformer** as a small inline transform badge on each rule→queue edge, emitting `{"Records":[…]}` | amber ghost if transformer off (`eventbridge-shape-per-integration`); note on the EventBridge-flag-wipes trap |
| `eventbridge-pipes` | queue → Pipe → target | Pipe drawn **consuming** the queue with a competing-consumer split arrow | break mark: a Pipe on an Abstract queue steals messages |
| `firehose` | many small events → Firehose buffer → S3 → SQS | buffer node shows `size/interval`; object gets **bigger** downstream (visual weight) | visibility-timeout chip (bigger objects → longer parse) |
| `central-log-archive` | org trail → central bucket → **one** queue | inverted lesson: one source/one queue is *correct* here | note `parser-never-sees-key`; cross-account CMK gate |
| `bucket-per-source` | N buckets → N queues, no shared state | no shared notification document → **no read-merge-write risk** (absence shown as a green-chip annotation) | — |
| `single-queue-discriminator` | one queue → one config, parser branches | branch happens **inside** the Abstract boundary — draw the split after the boundary edge | — |
| `shared-queue-multi-config` **(avoid)** | one queue → two configs | **competing consumers**: fork arrow where each branch is 50% hatched | hatched-loss fill + `silent partial data` chip. A diagram that argues is worth more than one that decorates |
| `lambda-rerouter` **(avoid)** | queue → Lambda → queues | extra hop drawn in `--ink-3` with a cost/latency chip | break mark on the "and now you own it" operational edge |

## 6. Anti-clutter

1. **Three layer toggles** above the canvas — `Flow` (default on) · `Security`
   (boundaries, trust edges, KMS gates) · `Failure` (DLQs, breaks, ghosts, blind
   spots). Each layer is an SVG `<g class="lyr" data-layer>`; toggling is one
   class, no re-render. Default: Flow + Security on, Failure off (turned on
   automatically when the user enables DLQ or CMK — the toggle teaches itself).
2. **Lane cap 4**, then `+N more` — N-source fan-outs are self-similar; the 5th
   lane adds pixels, not information.
3. **Two boundary depths max** (account → service group). Region is a chip on the
   account boundary, not a third rectangle.
4. **Prose lives in the numbered list**, never on the canvas. Canvas text budget:
   node label + one sublabel + ≤3 edge chips per lane.
5. **Control edges never animate.** If everything moves, nothing is moving.

## 7. Export path (customer-editable) and how it stays in sync

| Target | How | Notes |
|---|---|---|
| **`.drawio` (primary)** | vendored `emit_drawio(spec)` in `launchpad.py`, plain-XML mxfile | draw.io's native format is uncompressed XML by default — human-readable and git-diffable ([drawio docs](https://www.drawio.com/doc/faq/save-file-formats)). Copy the group/node/edge style builders verbatim from `~/.claude/skills/abstract-integrations-grandmaster/scripts/drawio_gen.py:80-235` (already stencil-verified) — **do not call that script at runtime**: it lives outside the repo and shells out to `/Applications/draw.io.app` |
| **Editable `.svg`** | same emitter, then set `content="<mxfile …>"` on the root `<svg>` | draw.io re-imports the embedded mxfile from the `content` attribute, so one file is both the image and the editable source ([embed-svg](https://www.drawio.com/doc/faq/embed-svg)) |
| **PNG** | **browser-side**: `XMLSerializer` → `Blob('image/svg+xml')` → `Image` → `canvas` @2× → `toBlob('image/png')` | Zero dependency, works in the `.pyz`. Requires the SVG to be fully self-contained (no external refs) — which the design already mandates. Inline a `<style>` block with **literal resolved colors** at export time; document-level CSS does not travel with a serialized SVG |
| **Mermaid `.mmd`** (tertiary) | trivial text emit from the same spec | Give-away artifact for wiki/PR embedding only. Disqualified in-app: needs a JS lib, and `architecture-beta` icons come from iconify packs fetched at runtime ([mermaid icons](https://mermaid.js.org/config/icons.html)) |

**Sync guarantees.** Both renderers read the same spec; the spec is embedded as a
JSON comment in the `.drawio` (`<mxfile … data-launchpad-spec>`) and in the
handoff pack, so a re-export from the same options is byte-comparable and a
customer edit is detectable. Ship `bin/diagram-check` that re-derives from the
handoff and diffs node/edge sets — same posture as the existing validator ladder.

**Licensing split (decision).** In-app inline SVG uses **brand-neutral Abstract
glyphs** — the Launchpad never redistributes AWS artwork, and neutral glyphs read
better on `#060608`. The **`.drawio` export references `mxgraph.aws4.*` shape
names**, resolved by the customer's own draw.io install — official icons, zero
redistribution. AWS states the icons may be used to create architecture diagrams
([AWS Architecture Icons](https://aws.amazon.com/architecture/icons/)); the
prohibition on *modifying* them appears only in secondary sources —
**verify:** against the AWS Trademark / asset-usage guidelines before shipping any
redrawn AWS-alike glyph.

### Verified stencil names (from the 1,288-entry catalog)

`assets/stencils/stencil-catalog.json` — ship a ~15-entry subset as
`data/diagram-stencils.json`, not the full catalog.

| Need | Shape | Trap |
|---|---|---|
| S3 | `mxgraph.aws4.s3` | — |
| SQS | `mxgraph.aws4.sqs` | — |
| SNS | `mxgraph.aws4.sns` | — |
| EventBridge | `mxgraph.aws4.eventbridge` | — |
| **KMS** | `mxgraph.aws4.key_management_service` | **`…aws4.kms` does not exist** |
| Firehose | `mxgraph.aws4.kinesis_data_firehose` | not `firehose` |
| Kinesis stream | `mxgraph.aws4.kinesis_data_streams` | — |
| IAM role | `mxgraph.aws4.identity_and_access_management` | not `iam` |
| CloudTrail / GuardDuty / WAF / CloudFront / CloudWatch | `…aws4.cloudtrail` · `guardduty` · `waf` · `cloudfront` · `cloudwatch` | — |
| Route 53 | `mxgraph.aws4.route_53` | not `route53` |
| Lambda | `mxgraph.aws4.lambda` | — |
| Boundaries | `group_aws_cloud_alt` · `group_account` · `group_region` · `group_vpc` | — |

**The trap that governs the whole export path:** an unresolvable stencil name does
not error — draw.io renders a **blank coloured square**. So the emitter resolves
every name through the shipped subset and raises at build time. (Same family as
the exporter returning exit 0 on failure — judge by output-file evidence.)

## 8. Prior art — steal / avoid

| Source | Steal | Avoid |
|---|---|---|
| [AWS reference architectures](https://docs.aws.amazon.com/prescriptive-guidance/latest/security-reference-architecture/architecture.html) | numbered step callouts + prose in a sidebar list; grouping rectangles as **network semantics**, not decoration; official icon grammar | their density (full-page, print-scale); flat grey palette |
| [AWS Architecture Icons](https://aws.amazon.com/architecture/icons/) | group frames with a type icon in the top-left corner; category-coloured service tiles | quarterly icon churn — pin a subset; don't redraw AWS glyphs |
| [Cloudcraft](https://www.cloudcraft.co/) | live-state overlay and **cost/estimate annotations attached to nodes**; the fact they added a 2D mode | isometric-by-default — [harder to read for complex architectures](https://infrasketch.net/blog/best-cloud-architecture-diagram-tools-2026); 3D is a screenshot format, not a working format |
| [Excalidraw](https://excalidraw.com/) | deliberate low-fidelity signals "this is editable, argue with it"; tiny reusable element libraries | rough/hand-drawn styling collides with the Launchpad's precision brand; no semantic model to export from |
| [Mermaid](https://mermaid.js.org/syntax/architecture) | text-as-source-of-truth, diff-able in PRs — the reason our spec is JSON | auto-layout you cannot control; `architecture-beta` icons need runtime iconify fetch; adding a JS lib breaks the zero-dependency promise |
| [PlantUML AWS icons](https://github.com/awslabs/aws-icons-for-plantuml) | proof that a curated icon subset + naming convention beats a 1,000-icon dump | server-side rendering dependency |

## 9. Build order

1. `data/diagram-vocab.json` — node/edge/mark/boundary types, glyph paths, layer
   membership, per-pattern topology recipes. **Geometry and vocabulary live in
   `data/`**, honouring the README's "extend by editing `data/*.json`" contract.
2. `data/diagram-stencils.json` — the 15-shape subset above.
3. `renderSVG(spec)` + `derive(opts)` in `index.html`; delete `DIAGRAMS`.
4. Wire into `devStep2()` (`index.html:748`) — replace `#d-diagram` innerHTML swap
   with a spec re-derive; keep the 320ms crossfade token.
5. `emit_drawio(spec)` vendored into `launchpad.py`; new `/api/export/drawio`
   alongside the existing generators; PNG stays client-side.
6. Add the diagram `<desc>` sentence to the copilot screen context.
7. Extend the pattern cards in the Advisor tab to render the **same** mini-spec at
   `scale:0.6` — one renderer, two sizes.

## 10. Unverified / to confirm

- `verify:` AWS icon **modification** prohibition — only secondary sources found;
  aws.amazon.com/architecture/icons does not state it. Governs whether neutral
  Abstract glyphs are a preference or a requirement.
- `verify:` exact draw.io style strings for AWS group frames and category fill
  colours — copy from `drawio_gen.py` (catalog-verified) rather than reconstruct,
  then round-trip one exported file through draw.io before shipping.
- `verify:` `content`-attribute SVG round-trip after our post-processing (we write
  the attribute ourselves rather than exporting from the app) — test by opening a
  generated `.svg` in diagrams.net and confirming the edit pen appears.
- `verify:` canvas `toBlob` PNG path with `Barlow` unavailable on the customer's
  machine — confirm the fallback stack renders acceptably, or convert labels to
  paths for export only.
- Untested: `pathLength="100"` normalization inside `<marker>`-terminated paths in
  Safari; validate before relying on uniform packet speed.
