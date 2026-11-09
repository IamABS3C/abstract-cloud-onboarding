# Working in abstract-cloud-onboarding (for AI agents)

`AGENTS.md` and `.github/copilot-instructions.md` are generated across every repo by `$HOME/.claude/dist/vscode-sync`
and are overwritten on each sync. The rules specific to this repo live here.

## What this repo is

The private source of the AWS, Azure and Google Cloud deployment templates. From it come:

- the public repo `IamABS3C/abstract-cloud-templates`;
- the onboarding app (`app/`);
- the public Launch Stack bucket `abstract-cloud-templates-launch`.

Start with [README.md](README.md), then [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Hard rules

- **Edit only here.** Never edit the public repo, the app's deployed files or the bucket directly.
- **Never edit a generated file:** `README.md`, `parameters.example.json` and `terraform.tfvars.example`
  in a template folder; `azuredeploy.json`; an assembled AWS `template.yaml`; the `diagram.drawio`, `.svg`
  or `.png`. Change the source and run `generate`, or `tools/diagrams/render.py`.
- **Diagrams draw only what the code builds.** Every node inside the customer's cloud carries `builds`
  (strings found in the template's code) or `"existing": true`. Open the rendered PNG and look at it
  before calling a diagram done.
- **A template id is permanent once published.** It is in every public link.
- **Never change a Terraform state key:** the `backend.tf.example` prefix, or a `remote_state_prefix` default.
- **Never commit or publish** `*.tfvars`, Terraform state, keys, customer names or local paths.
  The publisher's gates catch these. Do not route around a gate; fix the content.
- **Publish only with `scripts/publish-mirror.sh`** (which `pnpm release` runs first). Never push to the public repo from a local folder:
  an old clone of the renamed private repo, whose history holds customer names, resolves to the
  public URL.
- **Releases and deploys run only when the repo owner asks:** `pnpm release`, `cdk deploy`. `terraform apply`
  against a customer organization is always the owner's. Otherwise prepare and verify.
- **Cloud sessions** (claude.ai/code) can edit, test and open PRs; live tests, QA1 and releases stay local. See `docs/CLOUD.md`.
- **GitHub is the personal `IamABS3C` account only.** Never push to an organization.
- **Commits:** an imperative one-sentence subject, and no co-author footer.

## How to verify a change

```bash
bash scripts/venv-python.sh -m tools.templates generate --check
bash scripts/venv-python.sh -m tools.templates validate
bash scripts/venv-python.sh -m pytest -q
bash scripts/venv-python.sh tools/diagrams/render.py --check
pnpm typecheck && pnpm test
```

Lint tests skip when the cloud linters are not installed. CI runs them in the dev container, so a
local pass is not the whole answer.

## Sandboxed sessions

The Claude Code sandbox does not allow writes to this repo from the shell. Use the file tools for
edits. Git, the draw.io renderer and the publish build need the sandbox off, and the user approves
each such command.
