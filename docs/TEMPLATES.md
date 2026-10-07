# The template contract: `template.yml`

Every template is one folder, `templates/<cloud>/<id>/`. A folder is a template because it holds a
`template.yml`. That file is the contract: `validate` checks it against
[`tools/templates/schema/template.schema.json`](../tools/templates/schema/template.schema.json) and
against the template code, and everything customers read is generated from it. That covers the README,
the parameter examples, the app's template pages and the Launch Stack catalog.

## What a folder holds

| Cloud | You write | `generate` writes |
|---|---|---|
| Azure | `template.yml`, `main.bicep` (or an authored `mainTemplate.json`), `deploy.sh`, the portal form (`createUiDefinition.json` for resource-group scope, `uiFormDefinition.json` for wider scopes) | `azuredeploy.json` (compiled from Bicep), `parameters.example.json`, `README.md` |
| AWS | `template.yml`, `template.yaml` (unless it is assembled), `deploy.sh` | `template.yaml` when `template.yml` has `assemble:`, `parameters.example.json`, `README.md` |
| Google Cloud | `template.yml`, `main.tf`, `variables.tf`, `outputs.tf`, `deploy.sh`, `TUTORIAL.md` (with the `cloud-shell` format), `backend.tf.example` | `terraform.tfvars.example`, `README.md` |

Every folder also has `diagram.spec.json`, plus `diagram.drawio`, `diagram.svg` and `diagram.png` rendered
from it ([DIAGRAMS.md](DIAGRAMS.md)). Shared code lives in `templates/azure/_modules`, `templates/gcp/_modules`
and `templates/aws/_snippets`. These are published too, so relative references resolve in the public repo.

## Fields

Required fields are marked ●.

| Field | Meaning |
|---|---|
| `id` ● | Must equal the folder name: `<cloud>-<role>-<what>`. Permanent once published |
| `title` ● | Sentence case, at most six words, never containing "Abstract" |
| `cloud` ● | `aws`, `azure` or `gcp`; must match the parent folder and the id |
| `role` ● | `foundation`, `source`, `access`, `destination`, `monitoring` or `archive`; must match the id |
| `scope` ● | `tenant`, `management-group`, `subscription`, `resource-group`, `organization`, `account`, `region`, `folder`, `project` or `billing-account` |
| `summary` ● | One paragraph: what it builds and why. It opens the README and the app page |
| `formats` ● | What the folder ships. Azure: `bicep`, `arm`, `portal-ui`, `script`, `terraform`. AWS: `cloudformation`, `launch-stack`, `script`, `terraform`. Google Cloud: `terraform`, `script`, `cloud-shell` |
| `permissions` ● | List of `{role, where, why}`: what the deployer and Abstract need, and why |
| `creates` ● | List of what it builds, in plain words |
| `never_touches` ● | List of what it leaves alone. Customers read this first |
| `parameters` ● | List of `{name, type, required, description}`, plus optional `example`, `default`, `allowed`, `find_it`, `secret`. `type` is `string`, `int`, `bool`, `array`, `object` or `securestring`. A `secret` or `securestring` parameter may not carry an `example` or `default` |
| `outputs` ● | The names of the template's outputs |
| `live_test` ● | `canary` (deployed and torn down in a test account) or `static` (checked, never deployed by CI) |
| `when_to_use`, `when_not_to_use` | The decision text on the README and the app page |
| `prerequisites` | What must be true before deploying |
| `cost` | What drives the cost |
| `verify` | Steps to confirm it worked: plain strings, or `{check, command, healthy}` |
| `depends_on` | Template ids that must be deployed first, or that a master stack nests |
| `abstract` | `{integration, parameters_from_outputs, parser}`: the Abstract integration this feeds, and which outputs fill its fields |
| `assemble` | AWS only: `{from: _snippets/<file>, set: {Param: value}}` builds `template.yaml` from a shared snippet |
| `lint_skip` | List of `{check, reason}` waivers: `arm-ttk:<exact test name>`, `cfn-lint`, `cfn-guard`, `bicep-lint`, `terraform-fmt`, `terraform-init`, `terraform-validate`, `tflint` or `shellcheck:<script>`. A waiver without a real target fails `validate` |

## Rules `validate` enforces beyond the schema

- The id, cloud and role agree with each other and with the folder.
- Each format has its authored files. `launch-stack` needs `cloudformation`. `arm` needs Bicep or an
  authored `mainTemplate.json`.
- An Azure portal form matches the scope: `createUiDefinition.json` for resource group,
  `uiFormDefinition.json` otherwise.
- Parameters are unique, and `abstract.parameters_from_outputs` names real outputs.
- No `REVIEW:` placeholder from `scaffold` is left.
- `depends_on` names real templates.

## How the buttons are decided

The README buttons and the app's buttons come from one place, `tools/templates/links.py`:

| Button | Shown when |
|---|---|
| Deploy to Azure | An Azure template has `portal-ui`, or has `arm` at a scope other than tenant (a tenant-scope portal deployment is unproven) |
| Launch Stack | An AWS template has `launch-stack`. It opens the copy in `abstract-cloud-templates-launch` (named in `tools/templates/launch.json`) |
| Open in Cloud Shell | A Google Cloud template has `cloud-shell`. It clones the public repo and opens the folder with its `TUTORIAL.md` |

Every link points at the public repo `IamABS3C/abstract-cloud-templates` on `main`, or at the Launch Stack
bucket.

## Terraform state

The Google Cloud templates are Terraform roots. Each `backend.tf.example` prefix and each
`remote_state_prefix` default addresses existing state, so never change them when renaming or moving
a template. Local `*.tfstate` and `*.tfvars` are ignored by git and refused by the publisher.
