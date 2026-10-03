# Navigation & Information Architecture — rework

Target: [`/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad)
Evidence base: [`static/index.html`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html) @ **1610 lines**, [`launchpad.py`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py) @ 1822, [`data/architecture-advisor.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/data/architecture-advisor.json), [`data/api-contract.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/data/api-contract.json), [`panel/design-spec.md`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/design-spec.md), [`panel/flows-and-copy.md`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/flows-and-copy.md).

> ⚠ `index.html` grew 1577 → 1610 lines **during** this review — another session is editing it. Every line number below was re-grepped against the 1610-line file. Re-anchor by symbol, not by number, if it has moved again.

---

## 1. The one structural call — 2 lanes is the wrong primitive

**The product is 3 acts owned by 2 people, not 2 lanes.** Security is both *first* and *last*. Every confusion below is downstream of forcing a 3-act relay into a 2-item nav.

| Act | Owner | Happens | Today's home | Honest home |
|---|---|---|---|---|
| **1. Prep** — mint External ID, fetch per-tenant Abstract AWS account, export prep pack | Security | t₀ | Security step 1 ([`index.html:1004`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1004)) | its own surface |
| **2. Build** — routing choice, IaC, deploy, capture outputs, export handoff | DevOps | t₀ + hours…days | DevOps lane (5 steps) | unchanged |
| **3. Connect** — import handoff, find integration, validate, create, verify events | Security | t₀ + hours…days | Security steps 2–5 | its own surface |

`SEC_STEPS` = `["Prep & connect","Import handoff","Integration","Configure & validate","Create & verify"]` ([`:1004`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1004)). Step 1 and step 2 are **separated by another team's entire workday**, yet a 5-dot linear stepper promises one sitting. A user who completes step 1 and hits "Continue →" is dropped onto an import screen for a file that does not exist yet.

**Decision: split `SEC_STEPS` into two nav-level surfaces.** Tradeoff named: it makes the nav 3 wizards instead of 2, and it breaks the pleasing pink/teal symmetry of the Home hero. Accept both — symmetry is currently being paid for with a wizard that lies about time. Ownership colour (pink = DevOps, teal = Security) still carries the "two teams" story across all three acts, which is what actually answers *"how do lanes stay separate without feeling like two apps."*

---

## 2. Diagnosis — six defects, each traced to code

| # | Defect | Evidence | Why it reads as "confusing" |
|---|---|---|---|
| D1 | **Home teaches the wrong order.** DevOps card is first, left, with the pink *primary* CTA "Start build →"; Security is second with a secondary teal "Open lane →" | [`:618`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L618), [`:624`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L624) | Visual hierarchy says *start on the left*. The flow requires Security first — DevOps step 1 has to apologise for it in a callout: *"Security goes first…"* [`:678`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L678). The UI creates the error, then explains it. |
| D2 | **7 flat peers, zero sequence.** `NAV` = Home, DevOps Lane, Security Lane, Advisor, Runbooks, Templates (+ Settings pinned) | [`:462–467`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L462), [`:502`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L502) | Wizards, reference, and a generator sit at the same altitude. Nothing encodes "do this, then that." |
| D3 | **Security stepper spans two sessions.** See §1 | [`:1004`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1004) | Continue → leads to a dead end for hours. |
| D4 | **Template Library is the wizard's generator fed dummy inputs.** `renderTemplates()` calls the same `/api/templates/generate` with hardcoded `bucket:"YOUR-BUCKET"`, a fixed 2-source list, `111122223333` | [`:1517–1521`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1517) | Two nav items produce the same artifacts; one produces a *worse* one. Users can't tell which is authoritative. |
| D5 | **Runbooks is the only surface indexed by scenario**, while everything else is indexed by role+stage | [`:1464`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1464) | It has no relationship to where you are; it is a mismatched noun in a role-shaped nav. |
| D6 | **The recurring job has no door.** Onboarding happens once per source; *"events stopped"* happens forever. Nav offers only build-new wizards | [`:462–467`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L462) | Returning users have nowhere to land. |

---

## 3. Proposed IA — nav arithmetic **7 → 5** (+ Settings pinned)

| Route | Surface | Act / job | Origin |
|---|---|---|---|
| `#/` | **Start** | triage + file-as-router (§4) | rebuilt Home |
| `#/prep` | **Prep** (Security, teal) — 3 steps: Connect · Trust material · Hand to DevOps | Act 1 | split out of `secStep1` |
| `#/devops` | **Build** (DevOps, pink) — 5 steps, unchanged | Act 2 | **route kept deliberately** — renaming it is cosmetic and would break the Advisor deep-link contract (§8) |
| `#/connect` | **Connect** (Security, teal) — 4 steps: Import · Integration · Validate · Create & verify | Act 3 | `SEC_STEPS[2..5]` |
| `#/advisor` | **Advisor** — Tree · Patterns · Gotchas · **Code** (new tab, §6) | decide *before* | unchanged + code tab |
| `#/diagnose` | **Diagnose** — symptom-first triage | fix *after* | **new shell, zero new content** (§5) |
| `#/settings` | Settings — pinned bottom | — | absorbs connect form (§7) |

**Deleted nav nouns: `Runbooks`, `Templates`.** Both capabilities survive; neither keeps a door (§5, §6).

### 3.1 Rail treatment
Design spec §1.1 mandates a 72px **icon-only** rail expanding on hover ([`panel/design-spec.md:10`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/design-spec.md#L10)). That is itself a cold-start defect: a first-time user cannot decode five unfamiliar nouns as glyphs. **Ship the rail expanded (240px, labels visible) until the user completes one act, then collapse it** — a one-line state flag, and it retires the hover-to-discover tax exactly when discovery matters.

### 3.2 The Relay Rail (this is the "one app" glue)
A 32px strip under the status bar, on **every** screen, rendering the whole relay with your position:

```
◇ PREP ──────▶ ■ BUILD ──────▶ ◇ CONNECT ──────▶ ● LIVE
  teal ✓         pink ▶ you       teal locked        gray
```

Rules: segments not yet reachable render locked with the reason on hover (*"needs a prep pack"*). The segment you own glows; the other team's segment is dimmed but always visible — that is what makes it one product with two owners rather than two apps. Ownership colour never moves between acts. Cost: one component, no backend.

---

## 4. Cold start — the 3-door Start screen

Replace the two symmetric lane cards with **one question and three doors**, in this priority order:

| Door | Trigger | Destination | Notes |
|---|---|---|---|
| **1. "Someone sent me a file"** — a dropzone, largest element on the page | drop `.json` | auto-routes (below) | **Zero decisions.** The file knows which lane you are. |
| **2. "I'm starting a new AWS source"** | click | one sub-question: *"Do you have the Abstract tenant, AWS access, or both?"* → `#/prep`, "wait for the prep pack", or **Express** (§4.2) | role self-identification, not lane guessing |
| **3. "Events aren't flowing"** | click | `#/diagnose` | the returning-user door |

### 4.1 File-as-router — verified discriminator

| File | Top-level key | Has `aws` object | Route to |
|---|---|---|---|
| prep pack | `prep_pack_version` ([`:1094`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1094)) | no | `#/devops/step/1` (prefilled) |
| handoff | `handoff_version` ([`:957`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L957)) | yes (`aws.role_arn`, `aws.sqs_url`) | `#/connect/step/1` (prefilled) |
| neither | — | — | inline error: *"Not a Launchpad file. Ask for a prep pack (DevOps) or handoff.json (Security)."* |

Server-side validation already exists — `validate_handoff()` at [`launchpad.py:1581`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py#L1581) returns `{ok, missing, warnings, family}` and already raises the `notification_attached` warning. The router needs a ~10-line key sniff, not new validation.

### 4.2 Express mode (one person, both roles) — a MERGE, not a new lane
Small customers and SEs hold both credentials; today they must export a prep pack and import it to themselves. Express runs Prep → Build → Connect as one continuous stepper with the export/import ceremony collapsed to an in-memory pass.

> **Load-bearing constraint, must stay visible in Express:** the External ID is minted **once** and never regenerated. Regeneration-on-every-pass in the role-based UI is the entire reason this product exists ([`README.md:20–25`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/README.md#L20)). Express must reuse, never re-mint. Add a visible "External ID minted at {t}, reused" chip.

---

## 5. Runbooks — **argued position: split it, and delete the noun**

The task offers expand / fold / cut. The answer is **all three, applied to different halves** — because Runbooks is two unrelated things wearing one name.

| Half of a runbook JSON | What it is | Verdict | Where it goes |
|---|---|---|---|
| `phases[]` + `architecture[]` + `snippet` | a scenario walkthrough that duplicates the wizard | **FOLD** | contextual guidance drawer, keyed to the current wizard step |
| `troubleshooting[]` (symptom → cause → check → fix) + `verification[]` | the only symptom-indexed content in the product | **EXPAND** | `#/diagnose`, promoted to top-level |
| `docGaps[]` | audit metadata for the CS/doc team, not the operator | **CUT from the UI** | keep in JSON; surface in the panel docs only |
| the browsing shell (`renderRunbooks` list + reading pane) | a doc reader inside a tool | **DELETE** | — |

**Why Diagnose earns a nav slot and Runbooks does not:**

1. **Frequency beats novelty.** Onboarding a source is a once-per-source event. "Events stopped" recurs for the life of the integration. The nav currently gives all six slots to once-ever jobs (D6).
2. **This product's hardest facts are all silent failures.** CMK producer key-policy omission fires *before* the queue and is invisible to DLQ alarms; `put-bucket-notification-configuration` replaces the whole document atomically; two configurations on one queue split the stream with no error anywhere. Those are in [`data/architecture-advisor.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/data/architecture-advisor.json) as `kms-producer-key-policy`, `notification-replace`, `competing-consumer`. A silent failure has **no error string to paste** — the user cannot search their way in. They need a symptom door.
3. **It is a re-index, not authoring.** Every entry already exists:

| Diagnose content | Already lives at |
|---|---|
| 13 symptom→cause→check→fix rows | `troubleshooting[]` in [`data/runbooks/cloudtrail-sns-sqs-cmk.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/data/runbooks/cloudtrail-sns-sqs-cmk.json) (6) + [`api-only-integration-setup.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/data/runbooks/api-only-integration-setup.json) (7) |
| 6 edge-case playbooks (AssumeRole denied, KMS loud/silent, extra-field 400, name exists, zero events, wrong tenant) | [`panel/flows-and-copy.md` §4.1–4.6](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/flows-and-copy.md#L123) |
| 20 gotchas, severity-tagged | `gotchas[]` in [`data/architecture-advisor.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/data/architecture-advisor.json) |
| the primary fork | `zero-events-diagnosis` gotcha: `0 messages` = AWS-side · `N messages, 0 events` = format/parse-side |

**Diagnose IA** — four symptom doors, then a decision path, ending in a fix + the *check* command:

| Door | First fork |
|---|---|
| Validate fails | trust policy account (per-tenant!) · External ID mismatch · IAM propagation |
| Validated, zero events | `notification_attached` false → wire it · else → `0 messages` vs `N msgs, 0 events` |
| Events were flowing, stopped | someone re-PUT the bucket notification (replace semantics) · queue backlog/age alarm · key rotation |
| Events look wrong / partial | two configs on one queue (competing consumer) · `dataformat` mismatch · overlapping SNS/EventBridge rules double-delivering |

Each terminal card renders `Cause / Check (mono command) / Fix`, and links to the governing gotcha via `#/advisor?tab=gotchas&gotcha=<id>` — which **requires the fix in §8**.

**Not chosen: leave it to the Copilot.** The dock already offers *"My events aren't flowing"* ([`:559–565`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L559)), but the Copilot is BYO-Anthropic-key. A diagnosis path that only works if you paid for a second vendor's key cannot be the primary route to the product's most dangerous failure modes.

---

## 6. Template Library — **delete the surface, keep every capability**

The wizard already generates templates; a second door that generates *worse* ones (placeholder bucket, invented account, fixed source list — [`:1517`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1517)) is strictly negative. But three real jobs hide inside it. Rehome each:

| Job it served | Rehomed to | Mechanism |
|---|---|---|
| "Show me the code for the EventBridge pattern before I commit" | **Advisor → Code tab** (new, 4th tab) | pattern card gains **[See the code →]**, mirroring the existing **[Open in DevOps wizard →]** at [`:1440`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1440). This is the honest home: it is an Advisor question, asked in Advisor tense. |
| "Same scenario, other format" (CFN ↔ TF ↔ CLI ↔ Ansible ↔ GHA) | **Build step 3** | the format toggle already lives there; add the two formats the library lacks. All five generators exist: `gen_cfn` / `gen_tf` / `gen_cli` / `gen_ansible` / `gen_gha` ([`launchpad.py:231, 833, 942, 1017, 1098`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/launchpad.py#L231)) |
| **Bulk "download all 7 scenarios"** — genuinely not reproducible in the wizard | **Settings → Export** or Build step 3 secondary action | `tplDownloadAll()` ([`:1524`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1524)) survives verbatim; only its entry point moves. Do **not** orphan this. |

Net: −1 nav item, −1 duplicate generator path, +1 Advisor tab, 0 capability lost.

---

## 7. MERGE / DELETE / KEEP ledger

| Action | Item | Rationale |
|---|---|---|
| **SPLIT** | `#/security` → `#/prep` + `#/connect` | one nav item = one moment in the relay (§1) |
| **DELETE** | `#/templates` nav item + `renderTemplates()` shell | duplicate generator, dummy inputs (D4) |
| **DELETE** | `#/runbooks` nav item + `renderRunbooks()` browsing shell | wrong index; halves rehomed (§5) |
| **DELETE** | `docGaps[]` rendering ([`:1479–1480`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1479)) | audit metadata, not operator content |
| **DELETE** | symmetric two-lane Home cards | teaches wrong order (D1) |
| **NEW** | `#/diagnose` | re-index of existing content (§5) |
| **NEW** | Relay Rail component | the "one app" glue (§3.2) |
| **MERGE** | Settings ⟷ Prep connect form — env/key/tenant/Test appear **twice** ([`renderSettings` :1538+](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1538) vs `secStep1` :1016+) | connection is app state, collected once, read everywhere. Prep step 1 shows status + **[Change]** → Settings. Removes a whole class of "which key am I using?" |
| **MERGE** | prep-pack export/import ceremony, when one person holds both roles | Express mode (§4.2) |
| **KEEP** | Advisor tree/patterns/gotchas, all 5 generators, Copilot dock, `validate_handoff`, baton-pass animation | all earning their place |

---

## 8. Prerequisites — deep-link defects the new IA depends on

Contextual guidance and Diagnose both work by linking *into* Advisor. Those links are broken today.

| # | Defect | Evidence | Fix |
|---|---|---|---|
| P1 | `#/advisor?gotcha=<id>` **silently drops the param.** `advGotchas(adv, q.gotcha)` only runs when `advTab==="gotchas"`, and tab defaults to `"tree"` | [`:1391`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1391), [`:1400`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1400), [`:1387`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1387) | `if(q.gotcha) advTab="gotchas";` before dispatch — 1 line |
| P2 | Pattern **"Copy link" copies the wrong URL** — always `#/advisor?tab=patterns`, never the pattern | [`:1441`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1441) | emit `#/advisor?tab=patterns&p=${p.id}`; scroll+focus on load. Fails [`design-spec.md §2.4`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/design-spec.md#L92) and acceptance item 24 in [`flows-and-copy.md`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/flows-and-copy.md#L168) |
| P3 | **Advisor tree state is not in the URL.** `advTab` / `advNode` / `advPath` are module globals | [`:1387`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1387) | serialise path to the query string so an SE can paste *"here's the branch you're on"* into a customer thread |
| — | *Not a defect:* Runbooks deep-linking works — `renderRunbooks(q)` honours `q.id` | [`:1468`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1468) | preserve the behaviour when folding |

**Dead routes — and the rename you should NOT do.** Add redirect stubs in `route()` ([`:479`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L479)):

| Old route | Redirect to | Why it exists |
|---|---|---|
| `#/runbooks?id=X` | `#/diagnose?from=X` | support/panel docs may already share these |
| `#/templates` | `#/advisor?tab=code` | same |
| `#/security` | `#/prep` | the split's only casualty; `#/prep` then advances to `#/connect` |
| `#/devops` | **no redirect — do not rename** | see below |

**`#/devops` stays `#/devops`.** Renaming it to `#/build` is cosmetic and carries none of the §1 argument, but it would break three live call sites: the Advisor→wizard interconnect `#/devops/step/2?pattern=X` ([`:1440`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1440)) which [`design-spec.md §1.3`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/panel/design-spec.md#L26) documents as a contract; a Security→DevOps cross-link at [`:1126`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L1126) that **appeared during this review** (more are being added); and the `#/devops` prefix branch in `copCtx()` ([`:534`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L534)). Label it "Build" in the rail; leave the route alone. Deletes a whole migration class for zero argumentative cost.

---

## 9. Copilot dock consequences (do not orphan)

`COP_CHIPS` is keyed by route with a `|| "#/advisor"` fallback ([`:559–568`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L559)), so a deleted route does not error — it **silently shows Advisor chips on the wrong screen**. `copCtx()` ([`:534`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/static/index.html#L534)) likewise branches on `#/templates` and `#/runbooks`.

| Old key | New key | Chips | `copCtx()` payload |
|---|---|---|---|
| `#/devops` | `#/devops` — unchanged | unchanged (explain / review / gha) | unchanged |
| `#/security` | `#/prep` | "Explain the external ID" · "What does DevOps need from me?" | tenant + prep state |
| `#/security` | `#/connect` | unchanged (troubleshoot / explain) | handoff + params + last result |
| `#/templates` | `#/advisor` (code tab) | "Explain this template" · "Least-privilege review" | move the `window.__cv.tplcv` branch to the code tab's viewer |
| `#/runbooks` | `#/diagnose` | "Apply this to my setup" · "My events aren't flowing" | **send the selected symptom path**, not a whole runbook blob |
| — | `#/` | "Which door do I need?" | preflight + relay position |

---

## 10. Considered and rejected

| Option | Why not |
|---|---|
| Reorder Home to put Security first | Moves the lie instead of removing it — Security is first *and* last (§1). Only the 3-act split is honest. |
| Fold Advisor into Build step 2 | Advisor is used **standalone** by SEs mid-customer-call ("which pattern fits you?") and as a gotcha reference with no build in flight. Keep top-level; cross-link. |
| Merge Advisor + Diagnose into one "Knowledge" surface | Opposite tense — *decide before* vs *fix after*. Merging them forces a broken-pipeline user to browse architecture theory. |
| Tabs instead of a rail | Three wizards × 4–5 steps overflows a tab bar, and tabs cannot express sequence or locked state — which is the whole job (§3.2). |
| Keep Templates as a "reference gallery" | It generates from dummy inputs (D4). A gallery of examples nobody can deploy is documentation, and documentation belongs in Advisor. |

---

## 11. Sequenced implementation (each step independently shippable)

| # | Change | Size | Unblocks |
|---|---|---|---|
| 1 | P1 + P2 + P3 deep-link fixes | ~15 lines | everything downstream |
| 2 | 3-door Start + file-as-router key sniff | ~60 lines | fixes D1 — the most visible *symptom* of §1 |
| 3 | **Split `#/security` → `#/prep` + `#/connect`** (`#/devops` untouched); Relay Rail | ~120 lines | **delivers §1, the actual recommendation**; fixes D3 |
| 4 | `#/diagnose` shell over existing JSON + redirect stubs | ~90 lines, **0 new content** | fixes D5, D6 |
| 5 | Delete Templates; Advisor **Code** tab; rehome `tplDownloadAll` | net −40 lines | fixes D4 |
| 6 | Merge Settings ⟷ Prep connect form; rail labels-first | ~30 lines | removes duplicate state |
| 7 | Express mode | ~80 lines | one-person customers |

---

## 12. Notes on verification

- All `index.html` / `launchpad.py` line numbers re-grepped against the **1610-line** working copy at time of writing. The file is under concurrent edit — re-anchor by symbol.
- No Abstract endpoint, limit, or role family is asserted here beyond what [`data/api-contract.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/data/api-contract.json) and [`data/architecture-advisor.json`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/data/architecture-advisor.json) already carry.
- **verify:** the Relay Rail's "locked segment" reasons assume Prep must precede Build. That is true for `s3_sqs_role` (trust policy needs the per-tenant account + External ID before deploy). Confirm it also holds for `s3_export_role`, whose internals [`README.md:130`](/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad/README.md#L130) records as resolved at runtime only.
- **verify:** whether any customer-facing doc already links `#/runbooks?id=…`; if so the redirect stub is mandatory, not optional.
- External source cited for the one AWS-side claim reused above (notification config is a single bucket-level document, replaced wholesale): [AWS S3 Event Notifications](https://docs.aws.amazon.com/AmazonS3/latest/userguide/EventNotifications.html) · [`PutBucketNotificationConfiguration`](https://docs.aws.amazon.com/AmazonS3/latest/API/API_PutBucketNotificationConfiguration.html).
