# Sentinel walkthrough content model

`python -m tools.sentinel_walkthrough.model` writes `docs/public/sentinel-walkthrough/walkthrough.json` and every
download under `docs/public/sentinel-walkthrough/files/`. It is data only: a separate page renders it as a guided
wizard (questions first, then one step per screen). Tests: `tools/templates/tests/test_sentinel_walkthrough.py`.

Every fact comes from the template folder, the two existing guides (`tools/sentinel_guides/manual.py`, `arm.py`), the
per-component reference (`tools/sentinel_playbook/manual_steps.py`) and their lab records. The destination's field
labels are a snapshot of the integration manifest (`destination_manifest.json`; refresh with `--refresh-manifest`,
which only reads that repository).

## walkthrough.json

| Key | What it holds |
| --- | --- |
| `methods`, `method_groups` | The seven setup methods; `manual` and `template` groups. |
| `phases` | Prepare, Azure resources, Tables and mappings, Data collection rules, Content, Connect Abstract, Verify. |
| `questions` | Ordered. `method`, `sources`, then one entry per option. Each: `id`, `label`, `type` (`single`, `multi`, `bool`, `text`), `choices`, `default`, `default_source`, `what` (one line), `detail` (more detail), `parameters` (template parameters it sets), `form` (Deploy to Azure form fields, "Tab › Field"), optional `shown_when` (a condition). |
| `default_answers` | The answers object at every default. |
| `param_map` | How each template parameter follows from the answers (see below). |
| `steps` | Ordered list (below). |
| `files` | `{file id: entry}`; the id is the path under `files/`. |
| `assembly` | The parts and the rule for building each Data Collection Rule (below). |
| `content_fills` | The two tokens some content files carry and where their values come from. |
| `content_hub` | Per vendor lane: Microsoft Content hub solution(s), content id, what installing it gives, the duplicate-data warning. `null` where the repo has no source. |
| `ingestion_modes` | Table plans, retention and the lake: what the parameter descriptions state, the cost or limit sentences they contain (else "not stated"), how to set each per method. |
| `connectors` | The Abstract tile, Microsoft's vendor connectors and the Abstract-side destination, and how each is installed per method. |
| `abstract_side` | The Azure Sentinel Destination: its fields (labels from the manifest), where each value is in Azure, one destination per rule, routing, which sources need Store Raw Events. |
| `gaps` | Everything the repo has no source for. |
| `unverified` | Every `do` variant and query written for this walkthrough rather than copied from an existing guide. |

### Answers

```json
{"method": "manual-cli",
 "sources": ["csl-cef", "okta", "anything-else"],
 "options": {"workspace": "existing", "tablePlan": "Keep", "storeOnce": true, "asim": false, "asimSchemas": ["*"],
             "excludeNativeVendorsFromAsim": true, "lake": false, "lakeCategories": ["network"], "laneFamilies": [],
             "matchLaneKey": false, "oktaDomain": "", "content": ["connector", "parsers", "..."],
             "enabledAnalyticsRules": [], "enableAutomationRules": false, "playbooks": false, "keyVaultMode": "None",
             "discovery": false}}
```

`anything-else` (the catch-all into AbstractEventLogs_CL) is always in `sources`.

### Steps

Each step: `id`, `title`, `phase`, `applies_when` (condition), `needs` (step ids that must come first; `needs_by_method`
overrides it for a method), `why`, `do`, `downloads`, `screenshot` (first of `screenshots`, or null), `done_when` (inside
each `do` variant), `advanced` (longer detail, HTML, hidden by default), `sets` (template parameters the step sets or
corresponds to). Optional: `queries` (verify), `store_raw_events`, `deploy_button`.

`do` maps a method to a variant; `"*"` is the variant for every method. A variant: `kind` (`portal`, `cli`,
`powershell`, `abstract-console`, `files`), `clicks` (list; inline `<b>`, `<code>`, `<i>` only) or `code` with `shell`,
`provenance` ("Run in the lab", "From Microsoft Learn", "Not run", "Not labelled in the source guide"),
`proof_status` (the raw lab record), `source` (where it was copied from), `verified` (false when written for this
walkthrough, with `why_unverified`), `done_when`, optional `note`, optional `also` (a portal variant whose clicks
say to run a command: show the named method's variant beside it). The step-level `done_when` maps each method to its
variant's text. A choice may carry its own `shown_when` (keyVaultMode Create is hidden on the file-based template routes,
because a parameters file must not hold the key).

`verify` steps carry `queries`: `tables`, `kql`, `applies_when`, `expect`, `row_marker` (false when the table has no
column marking Abstract's rows, with a `note`), and `page_fills` where the query holds the lane-list token
(fill with `enabledNativeVendors`).

A download: `file` (a file id), optional `note`, optional `applies_when`.

### Files

Each entry: `category`, `what`, `where` (`portal`, `cli`), `generated_from`, `sha256`, `bytes`, `used_by` (step ids),
`shell_placeholders` (markers such as `__WORKSPACE_RESOURCE_ID__` that the guide's `fill` helper replaces on the
reader's machine), optional `page_fills` (tokens the page replaces from the answers), `page_sets`, `applies_when`.
An entry with `assembled: true` is not in `files/`: the page builds it (`abstract-dcr.template.json`, one
`rules/family/abstract-dcr-<family>.template.json` per family rule, `abstract.parameters.json`).

Content files with `page_fills` (the parser, the six rules, a hunting query, the connector) carry
`__ABSTRACT_NATIVE_VENDORS__` (a compact JSON array of lane names) and `__ABSTRACT_READ_ASIM__` (`true`/`false`), as the
template does. Compute the values as `content_fills.values` says (reference: `model.content_values`); in a `.json` file
replace inside the parsed strings and serialise with two-space indentation (`model.fill_text`). Rule files also get
`properties.enabled` from `options.enabledAnalyticsRules`.

### param_map

Each entry: `parameter`, `op`, `from` (an answer path), optional `value`, `form` (the Deploy to Azure fields that set
it), `form_shown_when` (fields that must be on first), `form_advanced_only` (shown only under Show every setting),
`default`. Ops: `copy` (the answer),
`eq` (answer == value), `has` (value in the answer list), `lake_table` (value when the answer is true, else ""),
`if_lake` (the answer when `options.lake`, else []), `sources` (sources minus `anything-else`), `families`
(`options.laneFamilies` plus the family of each chosen family-only source, in `family_order`). Reference:
`model.params_for`; `model.params_file` writes only values that differ from the template defaults.

### assembly

Combining rules is not plain concatenation: each lane loses what earlier lanes of the same rule take, the ASIM routes
and the catch-all exclude the lanes, store-once and the lake rewrite the catch-all, and family lanes move to their own
rule. `assembly.rule` states the algorithm; `catalog`, `order`, `routes`, `schema`, `limits` are its inputs.
Reference: `model.assemble_rules(params, assembly)`, which runs `dcr_model.rules` on these parts; the tests compare it
with the template compiled by `az bicep build` and evaluated by `tools/templates/armeval.py`.

## Conditions

JSON, evaluated by `applies()` in `model.py` and `applies.js` (same results; a test runs both):

- `true` (or absent): always.
- `{"all": [c, ...]}`, `{"any": [c, ...]}`, `{"not": c}`.
- `{"nonempty": "<path>"}`: the answer at the path is a non-empty list or string, or true.
- `{"<path>": [v, ...]}`: the answer at the dotted path (`method`, `sources`, `options.asim`, ...) is one of the
  values; when the answer is a list, at least one of its items is.

Example: `{"all": [{"method": ["manual-portal", "manual-cli", "manual-powershell"]}, {"options.lake": [true]}]}`.

## The setup playbook (the page)

`python -m tools.sentinel_walkthrough.page` renders `docs/public/sentinel-walkthrough/index.html` from walkthrough.json
as one guided flow: a short title and one sentence, five method cards (`page_text.CARDS`: the form, Azure CLI, Bicep,
by hand in the portal, by hand with the Azure CLI; each card's line is what that way is best for) with one closed
Options line (vendors, workspace, the three template switches), then one numbered list of that method's steps. Each
step carries its reason, its actions or command, its files and its Done when, and a closed More detail with the detail
the chapters used to hold (`STEP_PARTS`). Check it worked is the last numbered step; a closed Reference (`REF_GROUPS`)
follows. A `#form`, `#azure-cli`, `#bicep`, `#by-hand-portal` or `#by-hand-cli` link opens that method. PowerShell is
off the page and out of the PDF for now (`page.NO_PS`, `PS_METHODS`, `PAGE_HIDDEN_STEPS`): its blocks, files and the
by-hand discovery step stay in the model, the repo and the zip, ready to come back once proven. The PDF edition follows the same order: the methods as a table, one chapter
per method, Check it worked, the Reference. It also writes `shots/`,
`files/assembled/<vendor>/` (the rule files and the content files that name the vendor lanes, built for one vendor at a
time) and `files/abstract-sentinel-files.zip`. Authored text is in `page_text.py`; `page.css` and `page.js` sit on the CS
kit's `guide.css` and `theme.css`, copied into `kit/` with its link check, print and gate scripts.

| File | What it does |
| --- | --- |
| `blocks.py` | Every command block and query as printed, and whether it has proof. |
| `lab.py` | Runs the Azure CLI blocks in scratch resource groups and the queries read-only; writes `proof.json`. |
| `proof.json` | One entry per printed text (SHA-256): passed, where it ran, what was replaced. |
| `page.py` | The page, the wording gate (`BANNED`), the per-vendor files and the zip. |
| `pdf_edition.py` | The PDF edition in the CS kit's document template (run in its venv; see the docstring). |
| `checks/shoot.mjs` | Headless screenshots, sideways-scroll and print-overflow measurements. |

Rules the build enforces: a command block or query is printed only with proof (a lab record in the guide it was copied
from, or a passing entry in proof.json); a PowerShell block without one is left off and its step points to the Azure
CLI tab; the build stops on wording the house rules ban. The template's three opt-ins (`appMode` CreateWithScript,
`installContentHubSolutions`, `createAbstractDestination`) are questions `appMode`, `installContentHub` and
`createDestination`; steps `app`, `content-hub` and `abstract-destination` carry `template_does`, shown in place of
the step for a template method with the option on.
