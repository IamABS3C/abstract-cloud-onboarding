# Abstract AWS Launchpad — Design Specification

Single-file SPA served by stdlib Python. Dark is the identity; light theme is a token swap. Everything below is prescriptive — implement as written.

---

## 1. Information Architecture

### 1.1 Nav model — slim left rail + thin status bar (decided)
- **Left rail, 72px fixed**, icon-only, full viewport height. On hover/focus it expands to a **240px overlay** (does not push content; 200ms). Items top→bottom: Mark logo (→ Home), `Home`, `DevOps Lane`, `Security Lane`, `Advisor`, `Templates`; pinned bottom: `Settings`, theme toggle. Active item: 3px pink left bar + white icon; inactive icons 55% white.
- **Top status bar, 48px**: breadcrumb (Barlow Semi Condensed, uppercase) · right side: three status LEDs (`AWS CLI`, `Abstract API`, `Handoff`) as dot+label chips, and `⌘K` command palette trigger. LEDs: teal=connected/detected, amber=stale/unknown, pink=error, gray=absent.
- No top command bar for nav — the rail owns navigation; the top bar owns *state*. This split is the mission-control read.

### 1.2 Screen inventory (hash-routed)
| Route | Screen |
|---|---|
| `#/` | Home / Mission Control |
| `#/devops` (+`/step/1..5`) | DevOps wizard |
| `#/security` (+`/step/1..5`) | Security wizard |
| `#/advisor` | Architecture Advisor (tree + patterns + gotchas tabs) |
| `#/templates` | Template Library |
| `#/settings` | Settings / Connections |
| overlay | Handoff export/import takeover (not a route; modal state) |

### 1.3 Lane interconnect
- **Advisor → DevOps**: every tree end-state and pattern card has "Open in DevOps wizard →" which deep-links `#/devops/step/2?pattern=fanout&dlq=on&kms=cmk&filter=prefix&eb=off`. Wizard step 2 renders pre-selected with an amber "Pre-configured by Advisor" chip (dismissible).
- **DevOps → Security**: the *only* sanctioned bridge is `handoff.json` (export takeover at DevOps step 5 → import at Security step 1). Same machine? Security step 1 also offers "Load last export" (server remembers path).
- **Gotchas everywhere**: gotcha cards register against wizard fields (e.g. S3-notification replace-semantics gotcha surfaces inline at DevOps step 2 when EventBridge=off + existing-bucket=true) as amber callouts linking back to `#/advisor?gotcha=<id>`.

---

## 2. Screens

### 2.1 Home / Mission Control
```
┌──┬──────────────────────────────────────────────────────────────┐
│  │ ABSTRACT INTEGRATION STUDIO        ●AWS ●API ●Handoff   ⌘K   │
│R ├──────────────────────────────────────────────────────────────┤
│A │   [white lockup]     ONE SOURCE. TWO TEAMS. ZERO GUESSWORK.  │
│I │   (hero: animated flow line  AWS▣ ─────▶ ◆Abstract)          │
│L │ ┌───────────────────────────┐ ┌───────────────────────────┐  │
│  │ │ ▲ DEVOPS LANE             │ │ ◆ SECURITY LANE           │  │
│  │ │ Build the AWS side.       │ │ Connect the platform.     │  │
│  │ │ S3→SQS · IaC · Deploy     │ │ Import · Validate · Live  │  │
│  │ │ [Start build →]           │ │ [Import handoff →]        │  │
│  │ └───────────────────────────┘ └───────────────────────────┘  │
│  │ ┌────────────┐┌────────────┐┌────────────────────────────┐  │
│  │ │AWS CLI 2.17││API: acme ✓ ││Last handoff: 2h ago · [↓]  │  │
│  │ └────────────┘└────────────┘└────────────────────────────┘  │
│  │  Advisor: "Not sure which routing pattern? Take the tree →" │
└──┴──────────────────────────────────────────────────────────────┘
```
- Hero: 1px pink flow line draws left→right (1.2s, once per load), a 3px teal packet dot then loops along it every 4s. Lane cards are the two largest elements (min 380×200); hover lifts 2px + pink border-glow on DevOps, teal on Security (lane accent identity: DevOps=pink, Security=teal, used consistently in steppers/chips).
- Status tiles are live (server probes `aws --version`, `GET /v2/auth/` on load). Advisor teaser is a single text row, blue link — not a third card (two-lane clarity is sacred).

### 2.2 DevOps wizard — 5 steps, vertical stepper
```
┌──┬───────────────────────────────────────────────────────────────┐
│  │ DEVOPS LANE · BUILD AWS SOURCE            ●AWS ●API      ⌘K   │
│  ├────────────────┬──────────────────────────────────────────────┤
│  │ ① Source     ✓ │  STEP 2 — ARCHITECTURE                       │
│  │   cloudtrail   │  Routing pattern   [Direct] [Fan-out] [EB]   │
│  │ ② Architecture │  ┌ pattern diagram (inline SVG, animated) ┐  │
│  │ ▶ …            │  └─────────────────────────────────────────┘ │
│  │ ③ Generate     │  DLQ            (●) On   ( ) Off             │
│  │ ④ Deploy       │  Filtering      [None|Prefix|Suffix|Both]    │
│  │ ⑤ Outputs &    │  KMS            [None|SSE-S3|CMK]            │
│  │   Handoff      │  ⚠ Gotcha: PutBucketNotification REPLACES…   │
│  │                │                      [← Back]  [Continue →]  │
└──┴────────────────┴──────────────────────────────────────────────┘
```
- **Stepper column 260px**, sticky. Completed steps show chosen values beneath the label in JetBrains Mono 12px (e.g. `cloudtrail · us-east-1`). Steps ahead are 40% white, non-clickable until reached; completed steps clickable.
- **Step 1 Source**: searchable grid of AWS source cards (CloudTrail, VPC Flow, GuardDuty, ALB, S3 access, Route53, custom S3 path); region + bucket-strategy (new/existing) fields.
- **Step 2 Architecture**: as wired above. Each routing choice swaps the inline SVG diagram (S3→SQS boxes; fan-out adds SNS; EB adds EventBridge+transformer) with a 300ms crossfade; the diagram is the explanation — no paragraph copy.
- **Step 3 Generate**: toggle group `[CloudFormation | Terraform | CLI]` above a full-height code viewer (§4.4) with filename tabs (`template.yaml` / `main.tf`+`variables.tf` / `deploy.sh`). Regenerates live on any step-2 change (badge "regenerated" pulses once).
- **Step 4 Deploy**: two path cards — `Deploy now` (enabled only when AWS CLI LED is teal; shows resolved account/region from `aws sts get-caller-identity`, requires typed stack-name confirm) and `Export & hand off` (skips to step 5). Deploy runs stream into a terminal pane (§4.5) via SSE; progress rail lists resources with per-resource state dots.
- **Step 5 Outputs & Handoff**: captured stack outputs (RoleArn, QueueUrl, BucketName, KmsKeyArn, ExternalId) in a mono key/value table — editable if user deployed out-of-band — then the primary CTA **[Export handoff.json]** triggers the signature takeover (§2.6).

### 2.3 Security wizard — 5 steps, same chassis (teal accent)
Steps: **① Import** (drag-drop `handoff.json` onto a 100%-width dropzone, or "paste values" reveals the same key/value form; parsed file renders as a verified manifest with per-field teal checks) → **② Connect** (API key paste *or* mint via login flow; tenant select from `GET /v2/auth/`; key is held server-side in memory only — state a "never written to disk" line under the field) → **③ Integration** (search list from `GET /v2/integrations/`, rows show id/name/version + Managed `default.*` vs Local badge; preselects `default.aws_s3_sqs_source.1_2_0` when handoff says S3-SQS) → **④ Validate** (one big [Run validation] button; platform performs real cross-account AssumeRole; success = the wow moment §3.4) → **⑤ Create & Verify** (multipart config create; then a live "events flowing" panel polling ingest — sparkline + last-event timestamp; empty-queue vs unparseable states distinguished: `0 messages` = AWS-side, `N msgs, 0 events` = parse-side, each with its own guidance card).

### 2.4 Architecture Advisor
```
├────────────────┬──────────────────────────────────────────────┤
│ [Tree|Patterns │  Q3 — Do multiple consumers need this data?  │
│  |Gotchas]     │  ┌──────────────┐  ┌──────────────┐          │
│ PATH           │  │ Just Abstract │  │ 2+ consumers │          │
│ ▸ S3 objects   │  └──────────────┘  └──────────────┘          │
│ ▸ New bucket   │  ────────────────────────────────────────    │
│ ▸ …            │  LEANING: Direct S3→SQS   [confidence ▮▮▮░]  │
```
- **Tree tab**: one question at a time, center column, two–three large answer cards; left rail shows the chosen path (each entry clickable to rewind — forward answers discarded with a toast). A "leaning" strip updates live under the question. End state = full pattern card + **[Open in DevOps wizard →]** deep-link + copy-link.
- **Pattern card anatomy** (used in Patterns tab grid + tree end + step 2): header (name, fit-badge), inline SVG mini-diagram, "Choose when / Avoid when" two-column bullets (max 3 each), cost/complexity meters (1–5 dots), footer actions (deep-link · view template · related gotchas count).
- **Gotchas tab**: filterable card list (search + service chips). Card = amber left border, title, one-paragraph trap, mono "the fix" block, "bitten in the wild" note. Seed with the known set: notification replace-semantics, `sqs_url` as only selector, dataformat has no CSV, KMS producer-permission, prefix overlap OR-vs-AND.

### 2.5 Template Library
Toolbar (search · format toggle CFN/TF/CLI · pattern filter chips) over a **two-pane** layout: left = template list rows (name, pattern badge, resource count, size); right = code viewer with the selected template + [Copy] [Download] [Open in wizard]. `[Download all (N files)]` in toolbar. Empty search state per §4.10.

### 2.6 Handoff moment — THE signature (baton pass)
Full-screen takeover, backdrop `rgba(6,6,8,.88)` + 12px blur.
```
┌────────────────────────────────────────────────┐
│              THE  BATON  PASS                  │
│   ┌─────╮        outputs collapse        ╭───┐ │
│   │DEVOPS├──▶  ▣▣▣▣▣ → [◆ capsule] ──▶───┤SEC│ │
│   ╰─────┘                                ╰───┘ │
│  handoff.json · 5 outputs · sha256 9f3a…c21    │
│  RoleArn        arn:aws:iam::…:role/abs-…  ✓   │
│  QueueUrl       https://sqs.us-east-1…     ✓   │
│  (no secrets included — keys never leave RAM)  │
│  [⬇ Download handoff.json]  [Copy JSON]  [Esc] │
└────────────────────────────────────────────────┘
```
- **Export animation (1.4s total, runs once)**: output rows slide-and-shrink into a hexagonal capsule glyph (pink stroke); capsule seals with a teal ring sweep (320ms); sha256 types on in mono (staggered 20ms/char, capped 400ms). Then buttons fade in.
- **Import (Security step 1)** plays it in reverse: capsule opens, rows fan out with per-row teal check ticks (60ms stagger). Checksum mismatch or missing field → the failing row uses pink text + shake (2×4px, 200ms) and the capsule ring renders pink.
- The capsule glyph becomes the `Handoff` LED icon in the status bar afterward — continuity of the metaphor.

### 2.7 Settings / Connections
Single column, 720px max, three groups: **Abstract API** (base URL prod/dev select, key status `•••• set · 41 chars` with replace/clear, tenant, [Test connection]), **AWS** (detected CLI version/profile/region, re-probe), **Appearance** (theme Dark/Light/System, reduced motion). Destructive "Clear session data" pink-ghost button, bottom, confirm modal.

---

## 3. Visual Language

### 3.1 Tokens (CSS custom properties, exact)
| Token | Value | Use |
|---|---|---|
| `--bg` | `#060608` | page |
| `--surface-1` | `#0C0C11` | rail, status bar |
| `--surface-2` | `#111118` | cards, wizard panels |
| `--surface-3` | `#17171F` | inputs, code bg, nested |
| `--border` | `rgba(255,255,255,.08)` | default 1px borders |
| `--border-strong` | `rgba(255,255,255,.16)` | hover/active borders |
| `--ink` | `#FFFFFF` | headings |
| `--ink-2` | `rgba(255,255,255,.72)` | body |
| `--ink-3` | `rgba(255,255,255,.45)` | labels, disabled |
| `--pink` / `--mid` / `--deep` | `#FF216B` / `#E8005D` / `#C2004C` | brand, primary CTA (mid=hover, deep=pressed/critical) |
| `--teal` / `--amber` / `--blue` | `#01e69d` / `#f5c61e` / `#2e9bf0` | success · warn · info/focus/links |
| `--glow-pink` | `0 0 24px rgba(255,33,107,.35)` | primary hover, hero |
| `--glow-teal` | `0 0 24px rgba(1,230,157,.30)` | validate success |
| `--tint-pink/teal/amber/blue` | color at 10% alpha | badge/callout fills |
| Spacing `--s1..--s8` | `4 8 12 16 24 32 48 64px` | all gaps/padding (no off-scale values) |
| Radii | `6` input/chip · `8` button · `10` card · `14` modal · `999` pill | |
| `--shadow-1` | `0 1px 2px rgba(0,0,0,.5), inset 0 1px 0 rgba(255,255,255,.04)` | cards (top inner bevel does the "premium" work) |
| `--shadow-2` | `0 16px 48px rgba(0,0,0,.6)` | modals/takeover |
| `--focus` | `outline: 2px solid #2e9bf0; outline-offset: 2px` | every focusable, keyboard only (`:focus-visible`) |

### 3.2 Type scale (px/line-height)
| Style | Font | Size | Notes |
|---|---|---|---|
| display-xl | Barlow Semi Condensed 600 | 40/44 | Home hero, UPPERCASE, +2% tracking |
| display | Barlow Semi Condensed 600 | 26/32 | screen titles, uppercase |
| h2 | Barlow 600 | 18/24 | card titles |
| overline | Barlow 600 | 11/16 | UPPERCASE +8% tracking, `--ink-3` — section labels, stepper labels |
| body | Barlow 400 | 14/22 | default |
| small | Barlow 400 | 12.5/18 | captions, meta |
| mono | JetBrains Mono 400 | 13/20 | code, IDs, ARNs, values, checksums — any machine-truth string is mono, always |

### 3.3 Background treatment (exact)
Three fixed layers on `body`: (1) `#060608`; (2) 1px grid, 32px cells, `linear-gradient` cross-hatch at `rgba(255,255,255,.025)`, masked by `radial-gradient(120% 90% at 50% 0%, black 30%, transparent 75%)` so it dissolves toward screen bottom; (3) one radial glow `radial-gradient(900px circle at 85% -10%, rgba(255,33,107,.07), transparent 60%)`. Static everywhere except Home, where layer 3 drifts ±60px horizontally over 60s (paused under reduced-motion). **No particles, no noise, no animated gradients on cards.**

### 3.4 Wow moments (all others stay quiet so these land)
1. **Home hero flow line** (§2.1) — the only always-looping animation in the app.
2. **Validate success**: on AssumeRole pass, the two-node diagram (Your AWS ▣ ⇄ ◆ Abstract) draws a connecting arc (500ms `--ease-out`), teal pulse rings emanate from the joint (2 rings, 900ms), pane border transitions to teal with `--glow-teal`, and the result card counts up `AssumeRole OK · 412ms` in mono. Failure: arc stops at midpoint, breaks with pink fragments (300ms), error card lists the exact failing check.
3. **Deploy progress**: terminal pane streams; above it a resource rail where each resource dot goes gray→amber(pulse)→teal; `CREATE_COMPLETE` on the stack fires a single 600ms teal sweep across the rail. Errors turn the dot pink and auto-scroll the terminal to the matching line.
4. **Baton pass** (§2.6).

### 3.5 State styles
Success `--teal`, warning `--amber`, recoverable error `--pink`, critical/destructive `--deep`. Pattern is always identical: 3px left border in state color + 10%-alpha tint fill + state-colored icon + white text (never colored body text). Banners, callouts, toasts, input errors all reuse it.

---

## 4. Component Inventory (key states)

1. **Stepper (vertical)** — states per step: `locked` (40% white, no pointer), `active` (pink/teal ring by lane, label white, overline "STEP N"), `complete` (filled dot + check, values in mono below, clickable), `error` (pink dot + "needs attention"). Connector line fills top-down as steps complete (200ms).
2. **Pattern card** — rest (surface-2, `--border`) / hover (translateY(-2px), `--border-strong`, 150ms) / selected (2px lane-accent border + tint) / recommended (teal "BEST FIT" pill, top-right) / dimmed (when tree filters it out, 35% opacity).
3. **Decision-tree node (answer card)** — rest / hover (border-strong + 2px lift) / chosen (accent border, path-rail entry appears) / rewound (fades out 150ms). Keyboard: arrow keys move, Enter selects.
4. **Code viewer** — filename tabs (mono 12px; active tab white text + 2px pink underline; inactive `--ink-3`), line numbers `--ink-3`, syntax accents restricted to teal (strings), blue (keys/keywords), amber (numbers) — never pink in code. Top-right icon buttons: [Copy] (→ check + "Copied" toast, 1.2s) and [Download filename]. Horizontal scroll inside pane only. States: loading (3-line skeleton shimmer), stale (amber "settings changed — regenerating…" strip), error (state banner in-pane).
5. **Terminal/log pane** — `--surface-3`, mono 12.5px, `--ink-2` text; levels: INFO plain, WARN amber, ERROR pink line + `▍` gutter mark; auto-follow toggles off on user scroll (amber "paused · jump to live ↓" chip). Streaming caret ▊ blinks 1s.
6. **Form fields** — 40px height, `--surface-3` fill, radius 6, `--border`; focus `--focus` + border-strong; error: pink border + 12.5px pink helper line + icon; disabled 40% opacity; verified (post-handoff-import): teal check suffix. Labels are overline style above field. ARNs/URLs render mono inside inputs.
7. **Toggle group (CFN/TF/CLI, routing)** — pill container `--surface-3`; selected segment `--surface-2` fill + white text + hairline border; 160ms slide of the selection thumb; keyboard: arrows cycle, roving tabindex.
8. **Badges/pills** — 11px overline text, tint fill + state color text exception (badges only place colored text): `MANAGED` blue, `LOCAL` amber, `DEPLOYED`/`LIVE` teal, `DRAFT` gray, `BEST FIT` teal.
9. **Toasts** — bottom-right stack, max 3, surface-2 + state left-border, slide-in 200ms `--ease-out`, auto-dismiss 4s (errors persist with ✕), role=status.
10. **Modal + empty states** — modal: 560px, radius 14, `--shadow-2`, backdrop as §2.6, focus-trapped, Esc closes (never for mid-deploy). Empty states: centered 48px outline glyph in `--ink-3`, one sentence, one primary action ("No handoff yet — build one in the DevOps lane →"); never a blank pane.

---

## 5. Motion Spec & Premium Rules

**Durations/easings** — tokens: `--t-fast: 120ms` (hover, toggles), `--t-base: 200ms` (fades, slides, borders), `--t-slow: 320ms` (step transitions, diagram crossfade), `--t-hero: 600ms+` (wow moments only). Easings: `--ease-out: cubic-bezier(.16,1,.3,1)` (entrances, default), `--ease-in-out: cubic-bezier(.65,0,.35,1)` (moves/crossfades), exits always 40% shorter than entrances. Step change: outgoing fades 120ms, incoming slides up 8px + fades 200ms. Everything honors `prefers-reduced-motion` (durations→0, loops paused, baton pass becomes a crossfade).

**The 5 rules that keep it premium:**
1. **One glow per view.** Pink glow is reserved for the single primary action or hero element on screen; if two things glow, neither is important.
2. **Machine truth is mono.** Every ID, ARN, URL, hash, count, and timestamp renders in JetBrains Mono — the instrument-panel feel comes from this, not from decoration.
3. **Color is state, never paint.** Teal/amber/pink/blue appear only with meaning (§3.5); surfaces stay neutral near-black; no gradients on cards, ever.
4. **Animate meaning, not furniture.** Motion only when it explains causality (flow, validation, handoff, progress). Hover feedback ≤120ms and ≤2px. Nothing loops except the hero line and live-stream caret.
5. **Depth from hairlines, not shadows.** Hierarchy = the three surface steps + 1px borders + the inset top bevel; big blurry drop-shadows are banned outside modals.
