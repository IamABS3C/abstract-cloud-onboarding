# Part 1B — Azure Port Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move all 13 Azure templates into the one-folder-per-template layout with a `template.yml` each, every check green, in one PR — and retire the Azure half of the old catalog/corpus/export layer so nothing Azure is edited outside the new layout again.

**Architecture:** Each old Bicep template becomes `templates/azure/<new-id>/` holding `template.yml` (drafted mechanically by a new `scaffold` command from the compiled ARM and the old catalog entry, then curated), `main.bicep` (moved with `git mv`, so history follows), the portal form named by its deployment scope, an authored `deploy.sh`, and the generated `azuredeploy.json`, `parameters.example.json` and `README.md`. Shared pieces live in `templates/azure/_modules/` (the Sentinel deployment script, the app-registration operator script, the Sentinel schema and ASIM inputs with their generated JSON). The proof that a move changed nothing is byte-equality of the compiled ARM before and after, ignoring only Bicep's `_generator` stamp. The old `app/catalog/entries.yml` Azure entries, `corpus/azure`, the Azure branch of `export/`, `eventhub-v2` and the superseded `scripts/gen-*.py` are retired in the same PR; `gate.yml` loses its Azure steps because `templates.yml` now owns them.

**Tech Stack:** Python 3.12 (`tools/templates`), Bicep CLI 0.47.16 via `az`, ARM-TTK, ShellCheck, pytest; the pinned dev container; GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-10-02-consolidation-and-template-standard-design.md` (§1 layout, §2 old→new table and footnotes † ‡, §3 contract, §4 checks, §5 consolidation, §6 step 3).

**Depends on:** Part 1A, merged as `e2ee512` (PR #22). Later plans: 1C AWS port, 1D GCP port, 1E canaries and cutover.

## Global Constraints

- One folder per template: `templates/azure/<template-id>/`, recognised only by `template.yml`. Id pattern `azure-<role>-<what>[-<scope>]`; the id equals the folder name; new ids come from spec §2 verbatim.
- Titles: sentence case, six words at most, no "Abstract" (`docs/NAMING.md`).
- Azure formats: `bicep`, `arm`, `portal-ui`, `script`, `terraform` (terraform only on request — none in this plan).
- Generated files are never hand-edited: `azuredeploy.json`, `parameters.example.json`, `README.md`, the Sentinel generated JSON, the public mirror. `python -m tools.templates generate --check` is the arbiter.
- Never published: `*.tfvars` (except `*.tfvars.example`), `*.tfstate*`, `.terraform/`, `backend.tf`, `*.pem`, `*.key`, `.env`, `internal/`, dotfiles, anything off the publish allowlist. No customer name in any file under `templates/`, `docs/public/` or `tools/templates/tests/`.
- Public mirror `IamABS3C/abstract-cloud-templates`, branch `main`. Deploy to Azure links point at it; they do not resolve until 1E creates it, so portal-side proofs (spec † tenant-scope form) are 1E canary work, not this plan's.
- The live app stays on release `fbe01ae`; releases stay paused (`RELEASE_PAUSED`).
- Resources the templates create keep their names (`abstract-*`); a rename replaces the resource. Compiled ARM must be byte-identical before and after each move, ignoring `metadata._generator`.
- The Sentinel test environment `abstract-sentinel-qa1-e2e` is not touched. No template is deployed in this plan.
- All work on branch `part1b/azure-port` from `main`; one PR; merge only when every check is green. Commit subjects imperative, one sentence, no co-author footer. Git, `az` and anything writing in the repo run with the Bash sandbox off (user permission, as in 1A).
- Tests: `PATH=<scratchpad venv>/bin:$PATH REQUIRE_TOOLS=1 python -m pytest -q` from the repo root; baseline 157 passed. ARM-TTK is CI-only on this Mac, so ARM-TTK findings surface in the `templates (dev container)` job.

## Review Focus

- A move that changes the compiled ARM (a `loadTextContent`/`loadJsonContent`/`module` path edited wrongly, a dropped `bicepconfig.json`) → the byte-equality proof fails and names the template (Task 4–8 Step "Prove", `tools/templates/tests/test_armdiff.py::test_equal_ignoring_generator`).
- A subscription-, management-group- or tenant-scope template with a `createUiDefinition.json`, or a `uiFormDefinition.json` whose `view.outputs.kind` does not match the scope → `validate` fails naming the file and the kind (Task 1 `test_portal_form_kind_must_match_scope`).
- A `.ps1`, a JSONC parameters file or any file off the allowlist left in a template folder → `publish` refuses and names it (Task 1 `test_examples_only_parameters_json`, existing `test_publish_refuses_off_allowlist`).
- An `examples/<profile>.parameters.json` naming a parameter the template does not have → `validate` fails (Task 1 `test_example_profile_keys_subset`).
- A scaffolded placeholder left in `template.yml` (`REVIEW:` prefix) → `validate` fails (Task 1 `test_review_placeholder_is_rejected`).

---

## File structure

| Path | Responsibility |
|---|---|
| `tools/templates/model.py` | + optional `prerequisites`, `cost`, `when_to_use`, `when_not_to_use`; `verify` items as string or `{check, command, healthy}`; portal form by scope; `arm` without `bicep` via `mainTemplate.json`; `REVIEW:` guard; Azure removed from `LEGACY_DIRS` |
| `tools/templates/schema/template.schema.json` | the schema for the above |
| `tools/templates/params.py` | `portal_form(t)`; `portal_outputs` for both form schemas; form kind vs scope; `examples/*.parameters.json` keys ⊆ parameters |
| `tools/templates/links.py` | `/uiFormDefinitionUri/` when the form is a uiFormDefinition |
| `tools/templates/generate.py` | README sections for the new fields and the verify table; `azuredeploy.json` from `mainTemplate.json` when there is no Bicep |
| `tools/templates/lint.py` | shellcheck every `*.sh` in the folder (and `_modules/*.sh` once); no `bicep-lint` without Bicep |
| `tools/templates/publish.py` | allowlist: `uiFormDefinition.json`, `bicepconfig.json`, `diagram.spec.json`, `mainTemplate.json`; `SUBDIR_GLOBS` for `examples/`, `content/`, `scripts/`; `_modules` globs; two more content gates (SharedAccessKey, AccountKey) |
| `tools/templates/scaffold.py` | `python -m tools.templates scaffold` — drafts `template.yml` from compiled ARM + old catalog entry (+ corpus node) |
| `tools/templates/sentinel.py` | port of `gen-sentinel-schema.py` + `gen-sentinel-asim.py`: regenerates `_modules/sentinel/*.generated.json` deterministically; wired into `generate` |
| `tools/templates/armdiff.py` | `equal_ignoring_generator(a, b)` and the CLI used by every "Prove" step |
| `tools/templates/tests/test_sentinel_app_script.py` + `fixtures/stub-az/` | the upstream `test-sentinel-app-script.sh` decisions, as pytest |
| `templates/azure/_modules/` | `sentinel-app-deploymentscript.sh`, `deploy-appreg.sh`, `sentinel/{acs-fields.json, asim/*.kql, sentinel-destination.schema.json, sentinel-asim-routes.generated.json, all_fields.json, all_fields.transform.kql}` |
| `templates/azure/<13 ids>/` | the templates (table in Task 4) |
| `docs/public/azure/*.md` | the four Azure docs, moved |
| `internal/corpus/azure/` | the five corpus nodes, moved (never published) |
| `internal/migration/azure-arm-baseline/` | the 12 old compiled ARM files + `mainTemplate.json`, copied before any move, for the byte-equality proof (never published) |
| `tools/sentinel-content-pack/` | the content pack's Python side tools (`abstract_api.py`, `seed_sentinel.py`, `mcp/`, `osint/`) from `Abstract-MS-Azure-/solution` |
| `app/catalog/entries.yml`, `corpus/azure`, `export/*`, `generators/`, `.github/workflows/gate.yml`, `dist/cloud-onboarding.html` | Azure retired from the old layer (Task 9) |

---

### Task 1: Contract and tooling the Azure port needs

**Files:**
- Modify: `tools/templates/schema/template.schema.json`, `tools/templates/model.py`, `tools/templates/params.py`, `tools/templates/links.py`, `tools/templates/generate.py`, `tools/templates/lint.py`, `tools/templates/publish.py`, `tools/templates/__main__.py`
- Create: `tools/templates/scaffold.py`, `tools/templates/armdiff.py`, `tools/templates/tests/test_scaffold.py`, `tools/templates/tests/test_armdiff.py`, `tools/templates/tests/test_portal_forms.py`, `tools/templates/tests/fixtures/templates/azure/azure-source-fixture-sub/` (a subscription-scope fixture with a `uiFormDefinition.json`), `tools/templates/tests/fixtures/catalog/azure.fixture.yml`
- Test: the existing suite plus the new files

**Interfaces:**
- Consumes: Part 1A's `Template`, `Parameter`, `load_all`, `params.check`, `generate.expected_files`, `lint.commands`, `publish.build_mirror`.
- Produces (used by Tasks 2–9):
  - `model.PORTAL_FORM: dict[str, str]` = `{"resource-group": "createUiDefinition.json", "subscription": "uiFormDefinition.json", "management-group": "uiFormDefinition.json", "tenant": "uiFormDefinition.json"}` and `model.FORM_KIND = {"subscription": "Subscription", "management-group": "ManagementGroup", "tenant": "Tenant"}`
  - `params.portal_form(t) -> Path` and `params.portal_outputs(path) -> set[str]` (both schemas)
  - `publish.SUBDIR_GLOBS = {"examples": ["*.parameters.json"], "content": ["*.yaml", "*.yml", "*.json", "*.kql"], "scripts": ["*.sh"]}`
  - `scaffold.draft(cloud, new_id, arm: dict, entry: dict, corpus: dict | None) -> str` (YAML text) and the CLI `python -m tools.templates scaffold azure <new-id> --arm <compiled.json> --catalog <old-id> [--corpus <node.yml>] --out <folder>`
  - `armdiff.equal_ignoring_generator(a: dict, b: dict) -> bool` and the CLI `python -m tools.templates.armdiff <old.json> <new.json>` (exit 1 and a unified diff on inequality)

Work in this order; each sub-step is red → green → commit.

- [ ] **Step 1: Schema additions.** In `template.schema.json` add optional properties:

```json
"prerequisites": {"type": "array", "items": {"type": "string", "minLength": 3}},
"cost": {"type": "string", "minLength": 3},
"when_to_use": {"type": "string", "minLength": 3},
"when_not_to_use": {"type": "string", "minLength": 3},
```

and replace `verify` with:

```json
"verify": {"type": "array", "items": {"oneOf": [
  {"type": "string", "minLength": 3},
  {"type": "object", "additionalProperties": false, "required": ["check"],
   "properties": {"check": {"type": "string", "minLength": 3}, "command": {"type": "string", "minLength": 3},
                  "healthy": {"type": "string", "minLength": 3}}}]}},
```

Test (`test_model.py`): a template with `verify: [{check: "Hubs exist", command: "az eventhubs eventhub list", healthy: "Three hubs"}]`, `prerequisites: ["Register Microsoft.EventHub"]`, `cost: "Per throughput unit"` loads; `verify: [{healthy: "x"}]` (no `check`) fails naming `verify/0`.

- [ ] **Step 2: `REVIEW:` guard.** In `model._problems`, after the duplicate-parameter check:

```python
    for path, text in _strings(data):
        if isinstance(text, str) and text.startswith("REVIEW:"):
            out.append(f"{where}: {path} still carries a scaffold placeholder: {text!r}")
```

with `_strings(obj, prefix="")` yielding `(dotted.path, value)` for every string in nested dicts/lists. Test `test_review_placeholder_is_rejected`: a `never_touches: ["REVIEW: fill in"]` fails with the path `never_touches/0`.

- [ ] **Step 3: Portal form by scope.** In `model.py`:

```python
PORTAL_FORM = {"resource-group": "createUiDefinition.json", "subscription": "uiFormDefinition.json",
               "management-group": "uiFormDefinition.json", "tenant": "uiFormDefinition.json"}
FORM_KIND = {"subscription": "Subscription", "management-group": "ManagementGroup", "tenant": "Tenant"}
FORM_KIND_FIELDS = {"Subscription": {"subscriptionId", "location", "parameters"},
                    "ManagementGroup": {"managementGroupId", "location", "parameters"},
                    "Tenant": {"location", "parameters"}}
```

Change `AUTHORED_FILES["azure"]["portal-ui"]` to `[]` and, in `_problems`, when `"portal-ui" in data["formats"]` and `data["cloud"] == "azure"`: the file `PORTAL_FORM[data["scope"]]` must exist, and the other form file must not (`"{where}: scope {scope} needs {want}, not {other}"`). In `params.py`:

```python
def portal_form(t: Template) -> Path:
    return t.path / PORTAL_FORM[t.raw["scope"]]

def portal_outputs(path: Path) -> set[str]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if "view" in doc:                                   # uiFormDefinition
        return set(doc["view"]["outputs"]["parameters"])
    return set(doc["parameters"]["outputs"])            # createUiDefinition

def portal_kind_problems(t: Template) -> list[str]:
    path = portal_form(t)
    if path.name != "uiFormDefinition.json":
        return []
    doc = json.loads(path.read_text(encoding="utf-8"))
    outputs = doc["view"]["outputs"]
    want = FORM_KIND[t.raw["scope"]]
    out = []
    if outputs.get("kind") != want:
        out.append(f"{t.cloud}/{t.id}: uiFormDefinition.json outputs.kind is {outputs.get('kind')!r}, scope {t.raw['scope']} needs {want!r}")
    for field in sorted(FORM_KIND_FIELDS[want] - set(outputs)):
        out.append(f"{t.cloud}/{t.id}: uiFormDefinition.json outputs lacks {field!r}, which kind {want} requires")
    return out
```

`params.check` uses `portal_form(t)` instead of the hard-coded name, adds `portal_kind_problems(t)`, and its messages name `path.name`. In `links.deploy_to_azure`:

```python
    if "portal-ui" in t.formats:
        form = PORTAL_FORM[t.raw["scope"]]
        seg = "/uiFormDefinitionUri/" if form == "uiFormDefinition.json" else "/createUIDefinitionUri/"
        url += seg + quote(raw_url(t, form), safe="")
```

Fixture: `azure/azure-source-fixture-sub/` — `template.yml` scope `subscription`, formats `[bicep, arm, portal-ui, script]`, `main.bicep` with `targetScope = 'subscription'`, one param `hubId string`, one output `done string = hubId`; `uiFormDefinition.json` with `view.outputs = {kind: "Subscription", subscriptionId: "[steps('basics').subscriptionId]", location: "[steps('basics').location]", parameters: {hubId: "[steps('basics').hubId]"}}`; compiled `azuredeploy.json` produced by `az bicep build`; `deploy.sh` per Step 7's subscription pattern. Tests (`test_portal_forms.py`): the fixture validates; renaming its form to `createUiDefinition.json` → problem names `uiFormDefinition.json`; `kind: "ResourceGroup"` → problem; missing `subscriptionId` → problem; `links.deploy_to_azure` on it contains `/uiFormDefinitionUri/` and on the RG fixture `/createUIDefinitionUri/`. Update `test_publish`'s expectations for the new fixture count.

- [ ] **Step 4: `arm` without `bicep` through `mainTemplate.json`.** Model rule becomes: `arm` needs `bicep`, or an authored `mainTemplate.json` in the folder (message: `"arm needs the bicep format or an authored mainTemplate.json"`); when both `main.bicep` and `mainTemplate.json` exist → problem (two sources). `generate.expected_files`: when `"arm" in t.formats and "bicep" not in t.formats`, `files["azuredeploy.json"] = (t.path / "mainTemplate.json").read_text()` (a byte copy, so every link and ARM-TTK stays uniform). `params.check` for azure: `compiled = arm if arm is not None else (compile_bicep(...) if "bicep" in t.formats else json.loads((t.path / "mainTemplate.json").read_text()))`. `lint.commands`: `bicep-lint` only with `bicep`. Test: a fixture copy with `mainTemplate.json` instead of `main.bicep`, formats `[arm, portal-ui, script]`, validates; `generate --check` wants `azuredeploy.json` identical to `mainTemplate.json`.

- [ ] **Step 5: Allowlist.** In `publish.py`:

```python
TEMPLATE_FILES["azure"] |= {"uiFormDefinition.json", "bicepconfig.json", "diagram.spec.json"}
TEMPLATE_FILES["aws"]  |= {"diagram.spec.json"}
TEMPLATE_FILES["gcp"]  |= {"diagram.spec.json"}
TEMPLATE_GLOBS = ["*.tf", "*.bicep", "*.md", "*.drawio", "*.png", "*.svg", "backend.tf.example", "*.tfvars.example"]
SUBDIR_GLOBS = {"examples": ["*.parameters.json"], "content": ["*.yaml", "*.yml", "*.json", "*.kql"], "scripts": ["*.sh"]}
SHARED_GLOBS = {"_modules": ["*.bicep", "*.tf", "*.md", "*.sh", "*.kql", "*.json"], "_snippets": ["*.yaml", "*.md"]}
```

`_allowed` gains: when `len(rel.parts) >= 2 and rel.parts[0] in SUBDIR_GLOBS`, the name must match one of that subfolder's globs (and `globs` no longer applies below top level — a `.bicep` under `scripts/` is refused). Tests: `examples/hybrid.parameters.json` published; `examples/hybrid.json` refused; `content/rule.yaml` and `content/parser.kql` published; `content/tool.py` refused; `scripts/x.sh` published; `x.ps1` refused; `_modules/sentinel/acs-fields.json` published.

- [ ] **Step 6: Lint and example-profile checks.** `lint.commands`: for `script`, one `shellcheck -S warning` per `*.sh` found by `sorted(t.path.rglob("*.sh"))` (check name `shellcheck:<relative path>`), and `lint.run` additionally shellchecks each `templates/<cloud>/_modules/**/*.sh` once (template label `<cloud>/_modules`). `params.check`: for every `t.path/examples/*.parameters.json`, load strict JSON (a `json.JSONDecodeError` is reported as `"{where}: examples/{name} is not strict JSON (JSONC comments are not allowed)"`), and every key under `parameters` must be a declared parameter (`"{where}: examples/{name} sets {key!r}, which is not a parameter"`). Tests for each message.

- [ ] **Step 7: README additions.** In `generate._readme`, after the summary line: `## When to use` (two paragraphs: `when_to_use`, then `**Not for:** when_not_to_use`) when present; after Deploy: `## Prerequisites` as a list when present; `## Cost` when present; `## Verify` becomes a table `| Check | Command | Healthy when |` for object items, with string items rendered as a bare code block as today. Also: when `t.path/examples` has files, a `## Example parameter profiles` list naming each file. Tests: snapshot assertions on the headings and the table row for the Step 1 fixture.

- [ ] **Step 8: `armdiff.py`.**

```python
"""Compare two compiled ARM templates ignoring Bicep's metadata._generator stamp."""
from __future__ import annotations
import copy, difflib, json, sys
from pathlib import Path

def _strip(doc: dict) -> dict:
    d = copy.deepcopy(doc)
    (d.get("metadata") or {}).pop("_generator", None)
    if d.get("metadata") == {}:
        d.pop("metadata")
    return d

def equal_ignoring_generator(a: dict, b: dict) -> bool:
    return _strip(a) == _strip(b)

def main(argv=None) -> int:
    old, new = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (argv or sys.argv[1:])[:2])
    if equal_ignoring_generator(old, new):
        print("identical ignoring metadata._generator"); return 0
    a, b = (json.dumps(_strip(x), indent=2, sort_keys=True).splitlines() for x in (old, new))
    sys.stdout.write("\n".join(difflib.unified_diff(a, b, "old", "new", lineterm="")) + "\n"); return 1

if __name__ == "__main__":
    sys.exit(main())
```

Tests: equal docs with different `_generator` → True and exit 0; a changed default → False, exit 1, diff names the key.

- [ ] **Step 9: `scaffold.py`.** `draft(cloud, new_id, arm, entry, corpus)` builds a dict and dumps YAML (`yaml.safe_dump(..., sort_keys=False, allow_unicode=True, width=100)`):

```python
TYPE = {"string": "string", "securestring": "securestring", "int": "int", "bool": "bool",
        "array": "array", "object": "object", "secureObject": "object"}
SCOPE = {"Resource group": "resource-group", "Subscription": "subscription",
         "Management group": "management-group", "Tenant": "tenant"}

def _param(name, p):
    d = {"name": name, "type": TYPE[p["type"]], "required": "defaultValue" not in p,
         "description": (p.get("metadata") or {}).get("description") or f"REVIEW: describe {name}"}
    if p["type"] == "secureObject":
        d["secret"] = True
    if "defaultValue" in p and p["type"] not in ("securestring", "secureObject"):
        d["default"] = p["defaultValue"]
    if p.get("allowedValues"):
        d["allowed"] = p["allowedValues"]
    return d
```

Fields: `id`, `title` (entry title; if it has more than six words → `REVIEW: ` prefix), `cloud`, `role` (entry `category`), `scope` (`SCOPE[entry["scope"]]`), `summary` (entry `summary`), `formats` (from the spec table — passed in as `--formats bicep,arm,portal-ui,script`), `depends_on` (`--depends-on` ids, default `[]`), `permissions` (`[{role: p["role"], where: p["scope"], why: f"{p['who']}: {p['why']}"}]`), `creates`, `never_touches` (entry's list, else `["REVIEW: what this template never changes"]`), `prerequisites`, `parameters` (every ARM parameter, in ARM order), `outputs` (ARM output names), `abstract` (when the corpus node has `abstract_integration.id`: `{"integration": <id stripped of the leading "default." and the trailing ".<version>">}` — `default.azure_eventhub.0_7_1` → `azure_eventhub`; omitted otherwise), `verify` (entry `verification` → `[{check, command?, healthy?}]`, dropping absent keys), `cost`, `when_to_use`, `when_not_to_use` (when present), `live_test: canary` for `source`/`foundation`, else `static`. Every `REVIEW:` placeholder is also printed to stderr so the implementer sees what to curate. CLI in `__main__.py`: `scaffold` with `--arm`, `--catalog` (old id, read from `app/catalog/entries.yml`), `--corpus` (optional path), `--formats`, `--depends-on`, `--out <folder>` (writes `<folder>/template.yml`, refusing to overwrite). Tests on the fixture ARM + `fixtures/catalog/azure.fixture.yml`: parameter mapping (required/default/securestring without default), `secureObject` → `secret: true`, permissions mapping, verify mapping, `abstract.integration` derivation, the title placeholder, and that `--out` refuses an existing `template.yml`.

- [ ] **Step 10: Full suite and commit.** `REQUIRE_TOOLS=1 python -m pytest -q` → all pass, 0 skipped. Commit per step as you go; the last subject: `Teach the template tooling scope-bound portal forms, example profiles, a content-pack ARM source and a template.yml scaffold`.

---

### Task 2: The Sentinel schema and ASIM generators, as `generate` steps

**Files:**
- Create: `tools/templates/sentinel.py`, `tools/templates/tests/test_sentinel.py`, `tools/templates/tests/fixtures/sentinel/` (a 3-field `acs-fields.json`, two tiny `asim/*.kql`, and the expected outputs produced ONCE by the old scripts — see Step 1)
- Create (moved content): `templates/azure/_modules/sentinel/acs-fields.json` (from `templates/azure/schema/acs-fields.json`), `templates/azure/_modules/sentinel/asim/*.kql` (the 8 from `templates/azure/asim/`), `templates/azure/_modules/sentinel/sentinel-destination.schema.json` and `sentinel-asim-routes.generated.json` (from `templates/azure/parameters/`), `all_fields.json` and `all_fields.transform.kql` (from `templates/azure/schema/`)
- Delete: `templates/azure/scripts/gen-sentinel-schema.py`, `templates/azure/scripts/gen-sentinel-asim.py`, `templates/azure/asim/tables/` (9 JSON files that nothing references — inventory 2026-10-03)
- Modify: `tools/templates/generate.py` (call `sentinel.expected_files(root)` when `templates/azure/_modules/sentinel` exists), `tools/templates/__main__.py` (nothing new; `generate --check` covers it)

**Interfaces:**
- Consumes: the two old scripts' logic (read them in full first: `templates/azure/scripts/gen-sentinel-schema.py`, `gen-sentinel-asim.py`).
- Produces: `sentinel.expected_files(modules_dir: Path) -> dict[str, str]` returning `{filename: text}` for the four generated files, deterministic (`json.dumps(..., indent=2, sort_keys=False) + "\n"`, inputs read in sorted order).

- [ ] **Step 1: Freeze the oracle.** Before touching anything, run the OLD scripts' `--check` mode from the repo root to confirm the committed generated files are current (they read `solutions/...` paths; run them with the paths patched by a temporary symlink `solutions -> templates/azure` in `$TMPDIR` copy of the repo, never in the repo). Copy the four committed generated files to `internal/migration/sentinel-generated-baseline/`. Record in the report whether `--check` was clean.
- [ ] **Step 2: Write the failing test.** `test_regenerates_committed_outputs_byte_identical`: `sentinel.expected_files(repo/templates/azure/_modules/sentinel)` equals the baseline files byte for byte. Plus the small fixture test for the schema derivation rules (column types, the transform KQL shape) and for the ASIM routes (one route per `.kql`, sorted by stem).
- [ ] **Step 3: Move the inputs** (`git mv`) into `_modules/sentinel/` as listed; delete `asim/tables/`.
- [ ] **Step 4: Port the generators** into `sentinel.py`, dropping: the `solutions/` path handling, the `az bicep build` rebuild (our `generate` does that per template), and the "sync the portal forms' asimSchemas list" edit — that becomes a CHECK in `params.check` for Sentinel templates: the form element whose name is `asimSchemas` must list exactly the `.kql` stems (`"{where}: {form} asimSchemas offers {x}, which has no _modules/sentinel/asim/{x}.kql"` and the reverse).
- [ ] **Step 5: Wire into `generate.run`** so `generate` writes and `generate --check` reports stale Sentinel outputs with the path `templates/azure/_modules/sentinel/<file>`.
- [ ] **Step 6: Run** `python -m tools.templates generate --check` → 0 stale. Full suite green. Commit: `Regenerate the Sentinel schema and ASIM routes from tools.templates instead of the retired scripts`.

---

### Task 3: Shared `_modules`, docs, the ARM baseline, and retirements

**Files:**
- Create: `internal/migration/azure-arm-baseline/` — copies of all 12 `templates/azure/bicep/**/*.azuredeploy.json` named `<new-id>.json`, plus `templates/azure/managed-app/mainTemplate.json` as `azure-destination-sentinel-content-pack.json`
- Move: `templates/azure/bicep/destinations/scripts/sentinel-app-deploymentscript.sh` → `templates/azure/_modules/sentinel-app-deploymentscript.sh`; `templates/azure/scripts/Deploy-AbstractAppReg.sh` → `templates/azure/_modules/deploy-appreg.sh`; `templates/azure/docs/{azure-app-registrations,azure-log-streams,sentinel-asim,sentinel-destination-assurance}.md` → `docs/public/azure/`; `corpus/azure/*.yml` (5) → `internal/corpus/azure/`
- Create: `tools/templates/tests/test_sentinel_app_script.py`, `tools/templates/tests/fixtures/stub-az/{az,sleep}` (from `$HOME/Documents/GitHub/Abstract-MS-Azure-/solutions/ci/stub-az/`, with the cases of `ci/test-sentinel-app-script.sh` turned into parametrised pytest cases)
- Delete: `templates/azure/scripts/gen-deploy-links.py`, `gen-pages.py`, `validate-templates.py` (superseded by `tools/templates`; they read a `solutions/` layout that does not exist here), `templates/azure/scripts/Deploy-AbstractEventHub.ps1`, `templates/azure/scripts/New-AbstractSentinelApp.ps1` (the spec's `script` format is bash `deploy.sh`; the archived repositories keep serving the PowerShell), `templates/azure/eventhub-v2/` (an earlier snapshot of the Event Hub source: 43 of its 46 parameters, a stale compiled ARM, a diverged `.ps1`; superseded — its five networking profiles are carried into Task 4's `examples/`)
- Modify: `tools/templates/publish.py` (two content gates: `SharedAccessKey=[A-Za-z0-9+/]{20,}` and `AccountKey=[A-Za-z0-9+/]{40,}`, fail-closed, from the upstream `ci/secrets-scan.sh`), `docs/public/azure/*.md` (fix relative links so they resolve inside `docs/public/azure/`; link to templates as `../../templates/azure/<id>/README.md`)

- [ ] **Step 1: Baseline first.** Copy the 13 ARM files as named above and commit them alone: `Freeze the compiled Azure ARM baseline the port is proven against`. Nothing after this step may edit the baseline.
- [ ] **Step 2: Content gates.** Test: a planted `content/x.json` with `SharedAccessKey=` + 24 base64 chars in a mirror → `check_mirror` problem naming the file; an ARM expression `"[listKeys(...)]"` and `SharedAccessKey=<your-key>` are NOT flagged. Implement in `_content_problems`.
- [ ] **Step 3: Moves** as listed, with `git mv`. Update the one relative link in `docs/public/azure/azure-app-registrations.md` and the cross-links between the four docs; `python -m tools.templates.check_links docs/public` → 0 broken.
- [ ] **Step 4: The deployment-script decision tests.** Read `$HOME/Documents/GitHub/Abstract-MS-Azure-/solutions/ci/test-sentinel-app-script.sh` in full; port each `run` case to a pytest parametrisation that runs `_modules/sentinel-app-deploymentscript.sh` under the stub PATH exactly as the shell test does (same env, same assertions, including "the secret never appears on a command line"). All cases must pass unchanged; a failing case is a finding, not something to loosen.
- [ ] **Step 5: Deletions** as listed (`git rm -r`). For each deleted script, the commit message names its replacement.
- [ ] **Step 6: Commit** (several commits, one concern each). Suite green.

---

### Task 4: Port the Event Hub family (foundation, two sources, monitoring)

The procedure below is the same for every template in Tasks 4–8; the table gives each template's values. Treat the procedure as the code of each step.

**Procedure `port <new-id>`:**

1. `mkdir -p templates/azure/<new-id>` and `git mv` each source file to its new name (table column "Files").
2. `az bicep build --file templates/azure/<new-id>/main.bicep --stdout > "$TMPDIR/<new-id>.json"` must succeed. If it fails because of a moved `module`/`loadTextContent`/`loadJsonContent` path, edit ONLY that path string in `main.bicep` (table column "Path edits") and rebuild.
3. **Prove:** `python -m tools.templates.armdiff internal/migration/azure-arm-baseline/<new-id>.json "$TMPDIR/<new-id>.json"` → `identical ignoring metadata._generator`. A difference stops the task until explained in the report (the only acceptable one is none).
4. `python -m tools.templates scaffold azure <new-id> --arm "$TMPDIR/<new-id>.json" --catalog <old-id> [--corpus internal/corpus/azure/<old-id>.yml] --formats <formats> --depends-on <ids> --out templates/azure/<new-id>`.
5. Curate `template.yml`: replace every `REVIEW:` (title within six words, `never_touches`), add `find_it` to every required parameter and to any parameter a customer must look up (an `az` command that prints it), set `abstract.parameters_from_outputs` only when the mapping is known (Part 3 grounds the rest). Keep every description from the Bicep.
6. Write `deploy.sh` (column "deploy.sh"), `chmod +x`, `shellcheck -S warning` clean. The standard body by scope:

```bash
#!/usr/bin/env bash
# Preview with what-if, then deploy with --yes. Parameters come from parameters.example.json
# (copy it and edit, or pass --parameters key=value after the scope arguments).
set -euo pipefail
cd "$(dirname "$0")"
MODE=what-if; ARGS=()
for a in "$@"; do [ "$a" = "--yes" ] && MODE=create || ARGS+=("$a"); done
# resource-group:    az deployment group  $MODE --resource-group "${ARGS[0]:?resource group}" ...
# subscription:      az deployment sub    $MODE --location "${ARGS[0]:?location}" ...
# management-group:  az deployment mg     $MODE --management-group-id "${ARGS[0]:?management group id}" --location "${ARGS[1]:?location}" ...
# tenant:            az deployment tenant $MODE --location "${ARGS[0]:?location}" ...
az deployment group "$MODE" --resource-group "${ARGS[0]:?resource group}" \
  --template-file azuredeploy.json --parameters @parameters.example.json "${ARGS[@]:1}"
```

(keep exactly the one scope line that applies and the comment block above it). Where the old entry had a richer script, the extra steps live beside it as `scripts/<name>.sh` and `deploy.sh` says when to run them.
7. `python -m tools.templates generate` (writes `azuredeploy.json`, `parameters.example.json`, `README.md`), then `validate`, `generate --check`, `lint` → clean. `git diff --stat` shows no edit to any generated file by hand.
8. Move the diagram: `git mv assets/diagrams/<old-diagram-stem>.{drawio,png,svg,spec.json} templates/azure/<new-id>/diagram.{drawio,png,svg,spec.json}` (column "Diagram"; where none exists, note it — 1E draws the missing ones).
9. Commit: `Port <old-id> to templates/azure/<new-id>`.

| New id | Old id | Files (`git mv` from `templates/azure/`) | Formats | depends_on | Scope / form | Path edits | deploy.sh | Diagram stem |
|---|---|---|---|---|---|---|---|---|
| `azure-foundation-event-hub` | azure.event-hub.source | `bicep/source/eventhub-source.bicep → main.bicep`; `...createUiDefinition.json → createUiDefinition.json`; `parameters/{abstract-recommended,hybrid,ip-allowlist,private-only,safe-mode}.parameters.json → examples/` | bicep, arm, portal-ui, script | — | resource-group / createUi | none | RG standard; add `--profile <name>` that swaps `@examples/<name>.parameters.json` in | `azure-eventhub-source` |
| `azure-source-activity-log-subscription` | azure.activity-log.subscription | `bicep/subscription/activitylog.bicep → main.bicep`; `activitylog.uiFormDefinition.json → uiFormDefinition.json` | bicep, arm, portal-ui, script | azure-foundation-event-hub | subscription / uiForm kind Subscription | none | subscription standard | `azure-activity-log-subscription` |
| `azure-source-entra-id-logs-tenant` | azure.entra.diagnostics | `bicep/tenant/entra-diagnostics.bicep → main.bicep`; `entra-diagnostics.uiFormDefinition.json → uiFormDefinition.json` | bicep, arm, portal-ui, script | azure-foundation-event-hub | tenant / uiForm kind Tenant (spec †: the form exists and is checked structurally here; the portal proof is a 1E canary) | the link to `docs/azure-log-streams.md` inside the Bicep metadata → the mirror path `docs/azure/azure-log-streams.md` (this is metadata text; the Prove step shows the ARM differs by exactly that string — record it, then update the baseline copy's same string so the proof is byte-exact again, and say so in the commit) | tenant standard | `azure-entra-diagnostics` |
| `azure-monitoring-event-hub-health-alerts` | azure.event-hub.health-alerts | `bicep/monitoring/pipeline-health-alerts.bicep → main.bicep`; `...createUiDefinition.json → createUiDefinition.json` | bicep, arm, portal-ui, script | azure-foundation-event-hub | resource-group / createUi | none | RG standard | `azure-eventhub-health-alerts` |

Event Hub extras: `examples/*.parameters.json` keys are checked ⊆ parameters (Task 1 Step 6); the old `Deploy-AbstractEventHub.ps1` is retired (Task 3) — its "modes" are the five profiles. `abstract: {integration: azure_eventhub}` from the corpus node; leave `parameters_from_outputs` out.

- [ ] Run `port` for the four templates in the order listed (the foundation first, so `depends_on` resolves).
- [ ] After the four: `python -m tools.templates validate && generate --check && lint` → `4 template(s) valid`, `0 stale`, `4 lint clean`. Suite green.

---

### Task 5: Port the policy pair and the Logic App

| New id | Old id | Files | Formats | depends_on | Scope / form | Path edits | deploy.sh | Diagram stem |
|---|---|---|---|---|---|---|---|---|
| `azure-source-all-logs-management-group-policy` | azure.policy.log-streams | `bicep/policy/abstract-logstreams-policy.bicep → main.bicep`; `...uiFormDefinition.json → uiFormDefinition.json`; `parameters/logstreams-policy.parameters.json → examples/default.parameters.json` **converted from JSONC to strict JSON** (strip `//` comments; keep every value); `scripts/Deploy-AbstractLogStreams.sh → scripts/deploy-log-streams.sh` | bicep, arm, portal-ui, script | azure-foundation-event-hub | management-group / uiForm kind ManagementGroup | the `docs/azure-log-streams.md` link in metadata → `docs/azure/azure-log-streams.md` (same baseline-string handling as entra) | MG standard; the README's deploy section says `scripts/deploy-log-streams.sh` does assign + remediate in one go | `azure-policy-at-scale` |
| `azure-access-app-registration-management-group-policy` | azure.policy.app-registration | `bicep/policy/abstract-appreg-policy.bicep → main.bicep`; `...uiFormDefinition.json → uiFormDefinition.json`; `bicep/policy/scripts/appreg-deploymentscript.sh → scripts/appreg-deploymentscript.sh` | bicep, arm, portal-ui, script | — | management-group / uiForm kind ManagementGroup | `loadTextContent('scripts/appreg-deploymentscript.sh')` stays valid (same relative path) — verify, no edit expected; the `docs/azure-app-registrations.md` link → `docs/azure/azure-app-registrations.md` | MG standard; `deploy.sh bootstrap|remediate|verify|grant|onboard` sub-commands call `../_modules/deploy-appreg.sh -a <Action>` | `azure.policy.app-registration` |
| `azure-access-app-registration-logic-app` | azure.automation.app-registration | `bicep/automation/abstract-appreg-automation.bicep → main.bicep`; `...createUiDefinition.json → createUiDefinition.json` | bicep, arm, portal-ui, script | — | resource-group / createUi | the `docs/azure-app-registrations.md` link → `docs/azure/...` | RG standard + the same sub-commands through `../_modules/deploy-appreg.sh` | `azure.automation.app-registration` |

`failureWebhookUrl` is `@secure()` → `securestring`, no example (the scaffold emits none; the contract rejects one). `_modules/deploy-appreg.sh` is shellchecked once by `lint.run`.

- [ ] `port` the three; `validate`/`generate --check`/`lint` clean; suite green; three commits.

---

### Task 6: Port the Key Vault reader and the Event Hub destination

| New id | Old id | Files | Formats | depends_on | Scope / form | Path edits | deploy.sh | Diagram stem |
|---|---|---|---|---|---|---|---|---|
| `azure-access-key-vault-secrets-reader` | azure.key-vault.role-assignment | `bicep/destinations/key-vault-role-assignment.bicep → main.bicep` | bicep, arm, portal-ui, script | — | resource-group / createUi — **author** `createUiDefinition.json` (none exists): a `basics` TextBox per parameter (4), `outputs` = the 4 parameters; `az bicep build` of the fixture-shaped form is not needed, `validate` checks it | none | RG standard | `azure.key-vault.role-assignment` |
| `azure-destination-event-hub` | azure.event-hub.destination | `bicep/destinations/eventhub-destination.bicep → main.bicep`; `...createUiDefinition.json → createUiDefinition.json`; `parameters/eventhub-destination.parameters.json → examples/default.parameters.json` | bicep, arm, portal-ui, script | — | resource-group / createUi | none | RG standard | `azure.event-hub.destination` |

- [ ] `port` both; checks clean; suite green; two commits.

---

### Task 7: Port the three Sentinel destinations

These share `_modules/sentinel-app-deploymentscript.sh` (Task 3) and `_modules/sentinel/*.json` (Task 2); two of them import the others as Bicep modules.

| New id | Old id | Files | Formats | depends_on | Scope / form | Path edits in `main.bicep` | deploy.sh | Diagram stem |
|---|---|---|---|---|---|---|---|---|
| `azure-destination-sentinel` | azure.sentinel.destination | `bicep/destinations/sentinel-destination.bicep → main.bicep`; `...createUiDefinition.json → createUiDefinition.json`; `parameters/sentinel-destination.parameters.json → examples/default.parameters.json`; `scripts/new-abstract-sentinel-app.sh → scripts/new-app-registration.sh` | bicep, arm, portal-ui, script | — | resource-group / createUi | `loadJsonContent('../../parameters/sentinel-destination.schema.json')` → `'../_modules/sentinel/sentinel-destination.schema.json'`; `loadJsonContent('../../parameters/sentinel-asim-routes.generated.json').routes` → `'../_modules/sentinel/sentinel-asim-routes.generated.json'`; the `docs/sentinel-destination-assurance.md` link → `docs/azure/...` | RG standard; README deploy section: run `scripts/new-app-registration.sh` first (it creates the Entra app and can call this template; edit its `@parameters/...` reference to `@examples/default.parameters.json`) | `azure.sentinel.destination` |
| `azure-destination-sentinel-app-by-script` | azure.sentinel.destination-with-app | `bicep/destinations/sentinel-destination-with-app.bicep → main.bicep`; `...createUiDefinition.json → createUiDefinition.json`; `parameters/sentinel-destination-with-app.parameters.json → examples/default.parameters.json` | bicep, arm, portal-ui, script | azure-access-key-vault-secrets-reader | resource-group / createUi | 4× `module ... 'key-vault-role-assignment.bicep'` → `'../azure-access-key-vault-secrets-reader/main.bicep'`; `loadTextContent('scripts/sentinel-app-deploymentscript.sh')` → `'../_modules/sentinel-app-deploymentscript.sh'`; the two `loadJsonContent` paths as above; docs link as above | RG standard | `azure.sentinel.destination-with-app` |
| `azure-destination-sentinel-app-by-graph` | azure.sentinel.destination-graph | `bicep/destinations/sentinel-destination-graph.bicep → main.bicep`; `bicep/destinations/bicepconfig.json → bicepconfig.json` | bicep, script (spec ‡: the Graph extension does not compile to plain ARM — `formats` omits `arm` and `portal-ui`; `summary` says "CLI only: needs the Microsoft Graph Bicep extension") | azure-destination-sentinel, azure-access-key-vault-secrets-reader | resource-group / no form | `module ... 'sentinel-destination.bicep'` → `'../azure-destination-sentinel/main.bicep'`; 2× key-vault module → `'../azure-access-key-vault-secrets-reader/main.bicep'`; `loadTextContent` → `'../_modules/sentinel-app-deploymentscript.sh'` | RG standard but `--template-file main.bicep` (there is no `azuredeploy.json` to deploy; `az` compiles with the extension from `bicepconfig.json`) — `params.check`'s "deploy.sh must read parameters.example.json" still holds | `azure.sentinel.destination-graph` |

Prove step for the graph template: `az bicep build` must still succeed (the compiled JSON is compared to the baseline even though it is not committed). Task 2's `asimSchemas` form check applies to the two forms here.

- [ ] `port` the three in the order listed (the module targets first). Checks clean; suite green; three commits.

---

### Task 8: Port the Sentinel content pack

| New id | Old id | Files | Formats | Scope / form |
|---|---|---|---|---|
| `azure-destination-sentinel-content-pack` | azure.managed-app | `managed-app/mainTemplate.json → mainTemplate.json` (authored ARM — no Bicep source exists; spec §2 lists `bicep` for this template and that is the exception this task names: a decompile would be a fiction, so `formats` is `[arm, portal-ui, script]` via Task 1 Step 4); `managed-app/createUiDefinition.json → createUiDefinition.json`; `managed-app/PACKAGING.md → PACKAGING.md`; `managed-app/abstract-logo.svg`, `abstract-mark.svg` → same names | arm, portal-ui, script | resource-group / createUi |

Content sources come from the upstream clone `$HOME/Documents/GitHub/Abstract-MS-Azure-/solution/` (read-only there; copy, never link): `analytics/`, `hunting/`, `workbooks/`, `playbooks/`, `connector/`, `parsers/`, `copilot/`, `SolutionMetadata.json`, `ReleaseNotes.md` → `templates/azure/azure-destination-sentinel-content-pack/content/<same layout>`; `scripts/abstract_api.py`, `scripts/seed_sentinel.py`, `mcp/`, `osint/` → `tools/sentinel-content-pack/` (tools, not template content; not published); `solution/schema/` is already `_modules/sentinel/` (Task 2 — diff to confirm identical, record any difference).

- [ ] **Step 1:** moves and copies as above; `git add`.
- [ ] **Step 2: Prove** `python -m tools.templates.armdiff internal/migration/azure-arm-baseline/azure-destination-sentinel-content-pack.json templates/azure/azure-destination-sentinel-content-pack/mainTemplate.json` → identical.
- [ ] **Step 3: Scaffold** with `--arm mainTemplate.json --catalog azure.managed-app --formats arm,portal-ui,script`; curate. The 8 `securestring`-typed parameters get no example.
- [ ] **Step 4: Fix the form.** Its outputs include `abstractApiKey`, which is not a template parameter (inventory): remove that output from `createUiDefinition.json` (the key goes to Key Vault; `keyVaultSecretUri` is the parameter), and add outputs for the required parameters `validate` names. Re-run `validate` until clean.
- [ ] **Step 5:** `deploy.sh` RG standard (`--template-file azuredeploy.json`, which `generate` copies from `mainTemplate.json`); `PACKAGING.md` keeps its text but its paths now say `content/`.
- [ ] **Step 6:** `generate`, `validate`, `generate --check`, `lint` clean; diagram `azure.managed-app` moved; commit `Port azure.managed-app to templates/azure/azure-destination-sentinel-content-pack with its content sources`.

---

### Task 9: Retire the old Azure layer, keep every check green, open the PR

**Files:**
- Modify: `app/catalog/entries.yml` (delete the 13 Azure entries, lines 654–1900 at `e2ee512`; confirm by `grep -c "^- id: azure" == 0`), `export/build-public.sh` (`--cloud azure` → print `azure is published from templates/azure by python -m tools.templates publish` and exit 0; drop `azure` from the clouds list at line 181), `export/gen_public_readmes.py` (drop `azure` from `NAMES`, `REPOS`, `PREFIX`, `START` and the `for cloud in` loops), `.github/workflows/gate.yml` (line 77: `for c in aws gcp`; line 78: drop `public-azure`; delete the step "az bicep build every azure template" lines 220–227 — `templates.yml` owns Azure now), `tools/templates/model.py` (`LEGACY_DIRS`: remove every `("azure", …)` entry), `generators/gen_site.py`/`gen_assets.py` only if they fail without Azure entries (then regenerate `dist/cloud-onboarding.html` and commit it — the gate diffs it)
- Delete: `export/public-README-azure.md`; `templates/azure/{asim,bicep,docs,eventhub-v2,managed-app,parameters,schema,scripts}` must now be EMPTY — `find templates/azure -mindepth 1 -maxdepth 1 -type d | sort` prints exactly `_modules` and the 13 ids
- Keep: `app/catalog/deploy.py` lines 61–66 (dead for Azure now; the frozen app is not rebuilt here)

- [ ] **Step 1:** `python -m tools.templates validate` → `13 template(s) valid`; `generate --check` → 0 stale; `lint` → 13 clean (ARM-TTK findings appear only in CI — if CI reports one, fix the template or add a `lint_skip` with a ≥10-char reason that says why that ARM-TTK rule does not apply; never weaken the rule set).
- [ ] **Step 2:** `python -m tools.templates publish --out "$TMPDIR/mirror"` → built, every link resolves; `find "$TMPDIR/mirror" -name '*.ps1' -o -name '*.py' | wc -l` → 0; `ls "$TMPDIR/mirror/templates/azure" | wc -l` → 14 (13 + `_modules`).
- [ ] **Step 3:** the old-layer edits above. `python ci/validate_corpus.py` still passes (aws/gcp nodes only). `python app/catalog/build_catalog.py --verify-public` passes with 19 entries. `python export/gen_public_readmes.py --check` passes after regenerating the aws/gcp READMEs it still owns. `python generators/gen_assets.py && python generators/gen_site.py && git diff --exit-code --stat dist/cloud-onboarding.html` → if it differs, commit the regenerated file (`Regenerate the single-page site without the Azure entries the new layout now owns`).
- [ ] **Step 4:** `pnpm install --frozen-lockfile && pnpm typecheck && pnpm test && pnpm build` locally (the gate's app job) → green. A failure here that depends on Azure entries is fixed in the app's tests, not by restoring entries.
- [ ] **Step 5:** `docs/TEMPLATES.md`: add a short "Azure specifics" section — form file by scope, `examples/`, `scripts/`, `_modules/sentinel` regenerated by `generate`, `armdiff` for proving a move. `README.md` at the repo root: the Azure line points at `templates/azure/`.
- [ ] **Step 6:** Full suite green. Push: `git push -u origin part1b/azure-port`. `gh pr create --base main --title "Part 1B: Azure port" --body "Implements docs/superpowers/plans/2026-10-03-part1b-azure-port.md. Every Azure template is a template.yml folder; compiled ARM proven byte-identical to the pre-move baseline; the Azure half of the old catalog/corpus/export layer is retired."`.
- [ ] **Step 7:** `gh pr checks --watch` until nothing is pending; read the `templates (dev container)` log for the counts (`13 template(s) valid`, `0 file(s) stale`, `13 template(s) lint clean`, `mirror built ... every link resolves`). Merge with `gh pr merge --merge --delete-branch` only when every line reads `pass`.

---

## Self-review notes

- Spec coverage for 1B: every row of the Azure table in spec §2 has a task (4: 4 templates; 5: 3; 6: 2; 7: 3; 8: 1 = 13). The two footnoted exceptions are handled as the spec says: † the tenant form is checked structurally (kind `Tenant`) and the portal proof is named as 1E work; ‡ the Graph variant is `[bicep, script]` and says so. `eventhub-v2` is decided (archived, with the reason and what is carried over). §5's "its CI checks come in" is Task 3 Step 4 (the deployment-script decision tests) and Step 2 (the two secret-literal gates); the upstream UI-contract validator's rules are Task 1 Step 3; json-lint is subsumed by strict JSON loading.
- Placeholder scan: the only intentionally open values are curation fields the scaffold marks `REVIEW:`, and `validate` rejects them until replaced — so an uncurated template cannot merge.
- Type consistency: `PORTAL_FORM`/`FORM_KIND` live in `model.py` and are imported by `params.py` and `links.py`; `SUBDIR_GLOBS` only in `publish.py`; `sentinel.expected_files` returns `{filename: text}` like `generate.expected_files`.
- Review Focus: each line names its test or step.
- Not in this plan, by design: deploying anything; creating the mirror repository; AWS/GCP; the app (part 2); `abstract.parameters_from_outputs` beyond what the corpus proves (part 3 grounds it against the integration manifest).
