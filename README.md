# Abstract Cloud Onboarding

The private source of every deployment template that sends AWS, Azure and Google Cloud logs to
Abstract Security, and of everything built from those templates:

| What | Where it goes | Who uses it |
|---|---|---|
| The templates (`templates/<cloud>/<id>/`) | Published to the public repo [`IamABS3C/abstract-cloud-templates`](https://github.com/IamABS3C/abstract-cloud-templates) | Customers deploy from it: Deploy to Azure, Launch Stack, Open in Cloud Shell |
| The onboarding app (`app/`) | [main.d3lmkfjwtkmxi3.amplifyapp.com](https://main.d3lmkfjwtkmxi3.amplifyapp.com) | Customers browse without signing in; Abstract staff sign in for internal notes |
| Launch Stack copies | Public S3 bucket `abstract-cloud-templates-launch` (us-east-1) | CloudFormation reads templates from S3, so the AWS buttons open these |

Edit only here. The public repo, the app and the bucket are rebuilt from this repo and are never
edited by hand.

## Start here

| I want to | Read |
|---|---|
| Add or change a template | [CONTRIBUTING.md](CONTRIBUTING.md) |
| Understand how the pieces fit | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Know every field of `template.yml` | [docs/TEMPLATES.md](docs/TEMPLATES.md) |
| Draw or fix a diagram | [docs/DIAGRAMS.md](docs/DIAGRAMS.md) |
| Publish the public repo and release the app | [docs/RELEASING.md](docs/RELEASING.md) |
| Work from a Claude Code cloud session | [docs/CLOUD.md](docs/CLOUD.md) |
| Sign in to the app, or invite someone | [app/README.md](app/README.md#staff-access) |
| See what is done and what is next | [docs/ROADMAP.md](docs/ROADMAP.md) |
| Work in this repo as an AI agent | [CLAUDE.md](CLAUDE.md) (`AGENTS.md` is generated estate-wide) |

## Set up

```bash
git clone https://github.com/IamABS3C/abstract-cloud-onboarding.git && cd abstract-cloud-onboarding
pnpm install                                   # the app, its API and its CDK stack
bash scripts/venv-python.sh -m pytest -q       # creates .venv from requirements.txt on first run
```

The template tools need Python 3.12+ with `requirements.txt` (the venv script handles it). The linters
(`cfn-lint`, `cfn-guard`, `bicep`, ARM-TTK, `terraform`, `tflint`, `shellcheck`) are pinned in the dev
container (`.devcontainer/`, versions in `.devcontainer/tools.lock`). Without them, the lint tests are
skipped locally and run in CI.

## The commands you will use

All template commands are `python -m tools.templates <command>`. Run them through
`bash scripts/venv-python.sh -m tools.templates <command>` if your Python lacks the requirements.

| Command | What it does |
|---|---|
| `validate` | Checks every `template.yml` against the schema and its parameters against the template code |
| `generate` | Writes the generated files: `README.md`, parameter examples, `azuredeploy.json`, assembled AWS `template.yaml` |
| `generate --check` | Fails if any generated file is stale (CI runs this) |
| `lint` | Runs the cloud linters on every template |
| `publish --out <dir>` | Builds the public mirror from git-tracked files and checks it for leaks and broken links |
| `catalog [--verify-public]` | Builds the app's data and the Launch Stack copies; with the flag, proves the public repo matches this commit |
| `python tools/diagrams/render.py [<id>…] [--check]` | Renders diagrams; `--check` verifies them without draw.io |
| `python tools/guides/check-references.py [<topic-id>…]` | Re-fetches every Google documentation page the GCP guide links (status, final URL, title, anchor). Needs the network: the `check-references` workflow runs it weekly and on every change to the list, and `pnpm release` runs it before publishing. Run it after adding an entry to `tools/guides/references/google.json` |

| pnpm script | What it does |
|---|---|
| `pnpm test`, `pnpm typecheck` | The app, API and infra tests |
| `pnpm dev` | Runs the app locally (after `pnpm catalog`) |
| `pnpm release` | Publishes the public repo, then releases the app, from `main`; see [docs/RELEASING.md](docs/RELEASING.md) |

## Layout

```
templates/<cloud>/<id>/     one folder per template: template.yml (the contract), the template code,
                            deploy.sh, diagram.*, and generated README.md and parameter examples
templates/<cloud>/_modules  shared Bicep (Azure) and Terraform modules (Google Cloud)
templates/aws/_snippets     shared CloudFormation, assembled into each per-source AWS template
tools/templates/            the template CLI and its tests (the gates live here)
tools/diagrams/             the diagram kit: generator, house frame, official icons and logos
tools/gcp-guided-setup/     the Google Cloud guided setup script and walkthrough (published)
tools/launchpad/            the AWS Launchpad, imported; becomes part of the app later
tools/aws-template-publisher/  discover.sh and publish.sh, for customers hosting their own copies
app/                        the onboarding app: web (React), api (Lambda), infra (CDK)
docs/public/                customer docs, published to the public repo as docs/
docs/                       this repo's own docs; docs/archive/ holds dated research and old designs
internal/                   never published: evidence corpus, Launchpad panel notes, migration records
scripts/                    release.sh, venv-python.sh and CI helpers
```

`export/` is not tracked: it only holds the local restricted-name list, `export/.public-deny-names`.

## Rules that keep this safe

- **Nothing customer-specific is published.** The publisher copies only git-tracked files on its
  allowlist, then fails on private keys, service-account JSON, access keys, local paths, Abstract
  account IDs and restricted customer names. The restricted-name list is never committed: CI reads it
  from the `LEAK_NAME_PATTERNS` secret, and locally from `export/.public-deny-names`.
- **Diagrams draw only what the code builds.** `render.py --check` fails a diagram that shows a
  resource the template does not create.
- **Terraform state and `*.tfvars` are never committed** (`.gitignore`). Live GCP state for the
  test organization sits in the template folders locally and is backed up outside the repo.
- **All repositories live under the personal `IamABS3C` account.**
