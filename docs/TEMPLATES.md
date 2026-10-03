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

## Where to work

Open the repository in the dev container (DevPod, Codespaces or a Claude cloud environment), or build and run
it locally: `docker build -f .devcontainer/Dockerfile -t abstract-cloud-onboarding-dev:local .` from the repo
root, then `docker run --rm -it -v "$PWD":/w -w /w -e REQUIRE_TOOLS=1 abstract-cloud-onboarding-dev:local bash`.
