# Adding, changing or removing a template

A template is one folder: `templates/<cloud>/<template-id>/`, recognised by its `template.yml`.
The id is `<cloud>-<role>-<what>[-<scope>]` and equals the folder name.

## Add

1. Create the folder and write `template.yml` (see `tools/templates/schema/template.schema.json`).
2. Write the authored files for each format:
   - Azure: `main.bicep`, `createUiDefinition.json`, `deploy.sh` (plus `terraform/main.tf` and
     `terraform/variables.tf` if the template also offers the terraform format)
   - AWS: `template.yaml`, `deploy.sh` (plus `terraform/main.tf` and `terraform/variables.tf` if
     the template also offers the terraform format)
   - Google Cloud: `main.tf`, `variables.tf`, `deploy.sh`, `TUTORIAL.md`
3. Generate the rest: `python -m tools.templates generate`
4. Check: `python -m tools.templates validate && python -m tools.templates generate --check && python -m tools.templates lint && python -m tools.templates publish`
5. Open a PR. CI runs the same commands in the dev container.

## Change

Edit `template.yml` and the authored files, then repeat steps 3–5. Never edit `azuredeploy.json`,
`parameters.example.json`, `terraform.tfvars.example` or `README.md`: they are generated.

## Remove

Delete the folder and open a PR. It disappears from the app, the public mirror and the READMEs.

## Azure specifics

- **Portal form, chosen by scope.** A `portal-ui` template carries exactly one form file, and `validate`
  rejects the wrong one: `resource-group` uses `createUiDefinition.json`; `subscription`,
  `management-group` and `tenant` use `uiFormDefinition.json` (its `kind` must be `Subscription`,
  `ManagementGroup` or `Tenant`).
- **Authored files.** `main.bicep` (or `mainTemplate.json` where there is no Bicep source), the form,
  `deploy.sh`, an optional `examples/` folder of ready-made parameter files and an optional `scripts/`
  folder for helpers that ship with the template. Everything else is generated: `azuredeploy.json`
  (compiled from `main.bicep`), `parameters.example.json`, `README.md`.
- **Shared code lives in `templates/azure/_modules/`.** Bicep modules and scripts used by more than one
  template are referenced from there. `_modules/sentinel/*.generated.json` is written by `generate`
  from the schema and the ASIM sources beside it; edit the sources and regenerate.
- **Proving a move or a refactor.** Compile before and after and compare:
  `python -m tools.templates.armdiff <before>/azuredeploy.json <after>/azuredeploy.json` prints
  `identical ignoring metadata._generator` or the exact delta. Put a behaviour-preserving move and any
  real fix in separate commits so the delta of the fix is the only thing the second diff shows.

### ARM-TTK

`lint` runs ARM-TTK against every template that has an `azuredeploy.json`, and prints
`<template>: arm-ttk N tests, M failed` for each one. Twelve such lines in a log prove it ran. It fails
closed: a missing module exits 2 with `ARM-TTK module not found at <path>`, and a run that returns no
results exits 2 with `ARM-TTK produced no results`. Neither is ever reported as clean.

- **Skip per template, per test, with a reason.** Add `lint_skip: [{check: "arm-ttk:<exact test name>",
  reason: "<why this rule does not apply, at least 10 characters>"}]` to that template's `template.yml`.
  Never skip ARM-TTK as a whole; a skip names one test and says why it is a false positive or a deliberate
  choice. `validate` enforces this. A `check` must be one exact check name: `arm-ttk:<test>`,
  `shellcheck:<script>`, `bicep-lint`, `cfn-lint`, `cfn-guard`, `terraform-fmt|init|validate` or `tflint`.
  A bare `arm-ttk` or `shellcheck` is refused. An `arm-ttk:<test>` must be a real test name of the pinned
  module (`model.ARM_TTK_TESTS`), and a `shellcheck:<script>` must name a script that exists. A
  misspelled skip therefore fails instead of skipping nothing.
- **`apiVersions Should Be Recent` is skipped for every template, by the tooling.** The rule is
  time-relative: it compares each apiVersion with the age of the newest one Microsoft publishes, so a
  template that passes today fails in a few months with no change to it, which makes a PR gate
  non-deterministic. Reviewing apiVersion currency is a deliberate, dated task, not a gate.
- **Local runs.** ARM-TTK is installed in the dev container. Elsewhere, clone
  `https://github.com/Azure/arm-ttk` and point `ARM_TTK_PSD1` at its `arm-ttk/arm-ttk.psd1`; it needs
  `pwsh`. Example: `ARM_TTK_PSD1=/path/to/arm-ttk/arm-ttk/arm-ttk.psd1 python -m tools.templates lint`.

## Where to work

Open the repository in the dev container (DevPod, Codespaces or a Claude cloud environment), or build and run
it locally: `docker build -f .devcontainer/Dockerfile -t abstract-cloud-onboarding-dev:local .` from the repo
root, then `docker run --rm -it -v "$PWD":/w -w /w -e REQUIRE_TOOLS=1 abstract-cloud-onboarding-dev:local bash`.
