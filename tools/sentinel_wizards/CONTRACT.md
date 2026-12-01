# sentinel_wizards: the shared definition behind the Sentinel portal forms and the playbook's builder

Spec: `docs/superpowers/specs/2026-11-11-sentinel-wizards-design.md`.

One Python package defines every Sentinel deployment route, the fields each route shows, and the help text of every
field. Two consumers read it and must never retype what it holds:

1. `tools/sentinel_wizards/forms.py` generates the Azure portal forms (createUiDefinition.json) of the standalone
   Sentinel templates.
2. `tools/sentinel_playbook/views/wizard.py` renders the playbook's "Build your deployment" view from
   `sentinel_wizards.export.dashboard_data()`.

The solution's own form (`tools/sentinel-solution/form/build_forms.py`) keeps its measured live-lookup controls. It
reads the menu choices (`MENU`) and the advanced flags from this package.

## Package layout

| File | Holds |
|---|---|
| `fields.py` | `HELP`: help per parameter name, shared across templates, with per-template overrides. `CONTROLS`: label and help of the form-only controls the portal forms use to pick a parameter's value (never in `dashboard_data()`). |
| `routes.py` | `ROUTES` (every route, in menu order), `MENU` (the solution's menu choices and the switches each sets). |
| `model.py` | Loads each template's compiled `azuredeploy.json` (or the CCF `mainTemplate.json`) and `template.yml`, merges `HELP`, and returns `Route` / `Field` objects. Type, default, allowed values, min and max come from the template, never from `HELP`. |
| `forms.py` | Generates the standalone forms. `python3 -m tools.sentinel_wizards.forms [--check]`. `PICKERS` names the parameters offered as new-or-existing, live lists or selectors (each with a typed fallback); they send the same template parameter the builder shows as a plain input. |
| `export.py` | `dashboard_data() -> dict`, the JSON below. Deterministic: sorted keys and no timestamps. |
| `tests/` | The tests. |

## HELP entry (fields.py)

```python
HELP = {
  "workspaceName": {
    "label": "Workspace name",                      # short, sentence case
    "help": "What it does. When to change it. What happens if it is wrong.",   # 2-4 plain sentences
    "find_it": "Azure portal > Log Analytics workspaces > Name",           # portal path, or None
    "example": "sentinel-prod",                     # a realistic, non-secret value, or None
    "advanced": False,                              # True: hidden until "Show every setting"
  },
  ...
}
# Per-template override: HELP_BY_TEMPLATE["azure-destination-sentinel-discovery"]["workspaceName"] = {...partial...}
```

A tooltip is rendered as `help`, then "Find it: <find_it>.", then "Example: <example>.", then "Default: <default>." when
the template has a non-empty default. Tooltips use plain sentences in the playbook's voice: no slogans, no marketing
superlatives, no percentages or savings claims.

## dashboard_data() JSON

```json
{
  "schema": "abstract-sentinel-wizards/1",
  "mirror": {"repo": "https://github.com/IamABS3C/abstract-cloud-templates"},   // for git clone; never a raw root
  "groups": [
    {"id": "solution", "label": "One-deploy solution", "intro": "..."},
    {"id": "standalone", "label": "Standalone templates", "intro": "..."}
  ],
  "routes": [
    {
      "id": "dataplane-content",
      "group": "solution",
      "label": "Data plane + content",
      "pitch": "One sentence: what you get.",
      "recommended": true,
      "kind": "arm",                       // "arm" | "cli" (app-by-graph) | "steps" (Logs Ingestion API by hand)
      "template": "azure-destination-sentinel-solution",
      "templateUri": "<raw url of azuredeploy.json or the CCF package>",
      "portalUrl": "<Deploy to Azure link that opens this route's preset form>",
      "scope": "resource-group",
      "terraform": true,                   // true when the template ships terraform/
      "fixed": {"deployDataPlane": true, "deployContent": true, "deployDiscovery": false},   // set by the route, never shown
      "creates": ["..."], "neverTouches": ["..."],
      "permissions": [{"role": "...", "where": "...", "why": "..."}],
      "steps": [{"id": "workspace", "label": "Workspace", "intro": "...", "fields": ["createWorkspace", "workspaceName"]}],
      "fields": {
        "workspaceName": {
          "label": "...", "type": "string|int|bool|array|object|securestring",
          "default": "...", "allowed": [{"value": "x", "label": "X"}], "min": 0, "max": 1,
          "help": "...", "findIt": "...", "example": "...",
          "advanced": false, "required": false, "secret": false,
          "showIf": {"createWorkspace": false}      // shown only when every listed field equals the value; a list
                                                    // value means any of its values ({"keyVaultMode": ["Create", "Existing"]})
          "requiredIf": {"deployDataPlane": false}  // only on a field required some of the time: required while every
                                                    // listed field equals the value ("required" is then false)
        }
      },
      "next": [{"label": "Connect Abstract", "href": "#build-connect"}]
    }
  ]
}
```

Rules every consumer relies on:
- `routes` lists only public routes. A route marked `"public": False` in `routes.py` (today `content-pack`, the build
  input of the solution's content and not for customers) is still built, generated and tested, but never exported.
- Every field a route shows is a real parameter of its template. `fixed` parameters are real too.
- A field whose value equals the template default is left out of generated commands and parameter files.
- `secret` fields are never written into a generated command; the command prompts for them instead.
- A route can give a field its own `help` (what it means on that route) and `advanced` flag; the generated forms and the
  builder both read the route's field, so they still agree.
