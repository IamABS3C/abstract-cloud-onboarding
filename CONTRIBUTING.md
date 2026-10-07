# Contributing

Every change goes through a pull request on a branch. `main` is what customers get the next time
someone publishes and releases. CI must be green before a merge.

## Change an existing template

1. Edit the template code (`main.bicep`, `template.yaml`, `main.tf`, `deploy.sh`), its `template.yml`,
   or both. Never edit a generated file: `README.md`, `parameters.example.json`, `terraform.tfvars.example`,
   `azuredeploy.json`, or an assembled AWS `template.yaml` (one whose `template.yml` has `assemble:`).
2. Regenerate and check:
   ```bash
   bash scripts/venv-python.sh -m tools.templates generate
   bash scripts/venv-python.sh -m tools.templates validate
   bash scripts/venv-python.sh -m pytest -q
   ```
3. If what the template builds changed, update its diagram (see [docs/DIAGRAMS.md](docs/DIAGRAMS.md)):
   ```bash
   bash scripts/venv-python.sh tools/diagrams/render.py <id>
   ```
   Then open `templates/<cloud>/<id>/diagram.png` and look at it.
4. Open a pull request. CI runs the full suite in the dev container, with every linter.

## Add a template

1. Pick the id. It is the folder name and it is permanent once published, because it is in every
   public link.
   - The pattern is `<cloud>-<role>-<what>`, lowercase, hyphenated.
   - The cloud is `aws`, `azure` or `gcp`.
   - The role is `foundation`, `source`, `access`, `destination`, `monitoring` or `archive`.
   - Examples: `aws-source-vpc-flow-logs-s3-sqs`, `gcp-monitoring-pipeline-health-alerts`.
2. Create `templates/<cloud>/<id>/` with the template code and a `template.yml`. Copy a neighbour of the
   same cloud and role as the starting point. Every field is described in
   [docs/TEMPLATES.md](docs/TEMPLATES.md).
   - The title is sentence case, at most six words, and never contains "Abstract".
   - `formats` lists only what the folder really ships.
3. For an AWS per-source template that shares the S3 and SQS stack, use `assemble:` and let `generate`
   write `template.yaml` from `templates/aws/_snippets/`.
4. Write `diagram.spec.json` and render it ([docs/DIAGRAMS.md](docs/DIAGRAMS.md)).
5. Run `generate`, `validate` and the tests, as above, and open a pull request.

`python -m tools.templates scaffold` can draft a `template.yml` from a compiled ARM file, a Terraform
folder or a CloudFormation template. Everything it cannot infer is marked `REVIEW:`, and `validate`
fails until each one is replaced.

## Checks a pull request must pass

| Check | Where | Fails when |
|---|---|---|
| Schema and parameters | `validate` | A `template.yml` breaks the schema, or its parameters disagree with the template code |
| Generated files | `generate --check` | A generated file is stale or missing |
| Cloud linters | `lint` | `cfn-lint`, `cfn-guard`, `bicep lint`, ARM-TTK, `terraform validate`, `tflint` or `shellcheck` reports a finding that is not waived in `lint_skip` with a reason |
| Publish gates | `publish` | A file outside the allowlist, a symlink, a secret, a local path, an Abstract account ID, a restricted customer name, or a broken link would reach the public repo |
| Diagrams | `tools/templates/tests/test_diagrams.py` | A template has no diagram, or its diagram shows something the code does not build |
| Gate self-test | CI `gate` workflow | A planted secret or customer name is not refused, each for its own reason |
| App | CI `gate` workflow | The catalog does not build, or the app's tests, typecheck or build fail |

## Commits

- Imperative subject, one sentence: "Add the WAF source template", not "Added …" or "WAF changes".
- No co-author footers.
- Never commit `*.tfvars`, Terraform state, keys, or anything copied from a customer environment.
- Never add a customer name anywhere: the publish gate fails on any name in the restricted list, in
  any published file.

## After the merge

Merging does not reach customers on its own. Someone publishes the public repo and then releases the
app: [docs/RELEASING.md](docs/RELEASING.md).
