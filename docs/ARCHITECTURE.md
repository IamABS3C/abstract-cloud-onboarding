# How the pieces fit

One source and three outputs. Everything customers touch is built from `templates/` by
`tools/templates`, and nothing downstream is edited by hand.

```text
templates/<cloud>/<id>/template.yml  +  template code  +  diagram.spec.json
        │
        ├── generate ──────────▶ README.md, parameter examples, azuredeploy.json, assembled AWS template.yaml
        ├── tools/diagrams/render.py ─▶ diagram.drawio / .svg / .png
        │
        ├── publish ───────────▶ public repo IamABS3C/abstract-cloud-templates      (scripts/publish-mirror.sh)
        │                          Deploy to Azure and Open in Cloud Shell open files here
        │
        └── catalog ───────────▶ app/web/public/catalog/   public.json, zips, diagrams   → Amplify site (public)
                                 app/.build/data/staff.json                              → private S3 → API /staff
                                 app/.build/launch/templates/aws/…                       → Launch Stack bucket (public)
```

## The template CLI (`tools/templates`)

| Module | Role |
|---|---|
| `model.py` | Loads and validates every `template.yml`: the schema plus cross-field rules |
| `params.py` | Checks that `template.yml` parameters match the template code; compiles Bicep |
| `assemble.py`, `cfn_specialize.py` | Builds each per-source AWS `template.yaml` from `templates/aws/_snippets` |
| `generate.py` | Writes the generated files, and with `--check` reports any that are stale |
| `lint.py` | Runs the cloud linters, honouring `lint_skip` waivers |
| `links.py` | The one rule for every public link: Deploy to Azure, Launch Stack, Cloud Shell, repo links |
| `publish.py` | Builds the mirror from git-tracked files on an allowlist, then runs the content and link gates |
| `catalog.py` | Builds the app's data and the Launch Stack copies from a gated mirror; verifies the public repo against `main` |
| `scaffold.py` | Drafts a `template.yml` from existing template code |
| `launch.json` | The Launch Stack bucket's name and Region, read by `links.py`, `catalog.py` and the CDK stack |

## The publish gates

`publish` copies only files that are tracked by git and match an allowlist for their place:

- the template folders;
- `_modules` and `_snippets`;
- `docs/public` (published as `docs/`);
- `tools/gcp-guided-setup`;
- `LICENSE` and `SECURITY.md`.

It refuses symlinks, `*.tfvars`, Terraform state, `internal/` and `backend.tf`. It then fails on any file
containing:

- a private key, service-account JSON, or a storage or Event Hubs key literal;
- an AWS access key ID, a Slack or bearer token, or a Notion object ID;
- a local `/Users/` path, an Abstract AWS account ID, or a restricted customer name;
- a template URL on raw.githubusercontent.com, or a broken relative or GitHub link.

`catalog` runs the same build and the same gates before it writes anything. So the app and the Launch
Stack bucket can never hold something the public repo would refuse.

## The app (`app/`)

```text
Amplify Hosting: app shell + public catalog (public.json, zips, diagrams), no sign-in
  → Cognito managed login (staff only, invite only, TOTP MFA) → HTTP API + JWT → one Lambda → private S3 (staff.json)
Launch Stack: a public-read S3 bucket holding only the AWS templates whose formats include launch-stack
```

One CDK stack, `CloudOnboardingStaging`, in us-east-1 of the SE AWS account. The API has three
routes: `/health`, `/me` and `/staff`. The app never deploys anything, stores nothing per user, and never
accepts a secret. Details: [app/README.md](../app/README.md).

## CI (`.github/workflows/`)

| Workflow | Jobs |
|---|---|
| `templates` | In the pinned dev container, with every linter: pytest, `validate`, `generate --check`, `lint`, `publish`, link check |
| `gate` | Corpus validation (legacy), the gate self-test (planted secrets and names must each be refused for their own reason), and the app: catalog, typecheck, test, build, single-page site (legacy) |
| `devcontainer` | Builds the dev container and checks it against `.devcontainer/tools.lock` |
| `check-references` | Weekly, and on any change to `tools/guides/references/google.json` or its checker: re-fetches every catalogued Google page (`tools/guides/check-references.py`). `pnpm release` runs the same check first |

`pnpm release` refuses unless both `gate` and `templates` are green for the exact commit being released.

## Diagrams (`tools/diagrams/`)

`render.py` wraps each `diagram.spec.json` in the house frame and renders it with the vendored draw.io
generator. Icons come from the official vendor packs in `tools/diagrams/assets/`. See [DIAGRAMS.md](DIAGRAMS.md).
