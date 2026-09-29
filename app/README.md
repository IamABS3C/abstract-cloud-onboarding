# Cloud Onboarding app

A private web app over this repo's deployment templates. It lists every AWS, Azure and
Google Cloud template with what it creates, what it never touches, the permissions it needs
and how well it is proven, and lets you download it. Standalone for now; it is meant to
join the customer onboarding platform later.

It never deploys anything, stores nothing per user and never accepts a secret. You deploy
a downloaded template in your own cloud, with your own credentials.

## How it fits together

```
Amplify Hosting (static SPA, no data)  →  Cognito managed login (invite only, TOTP MFA required)
        →  HTTP API + JWT authorizer  →  one Lambda  →  S3 (catalog + template files, private)
```

A download is a zip of the chosen format's files at their repo paths, so relative references
(child templates, Terraform modules) keep working. The recommended format also brings the
files it depends on and any file its deploy steps name. Every file is checked against the
catalog's sha256 before the zip is saved, and a README carries what the template page says.

| Path | What it is |
| --- | --- |
| `catalog/entries.yml` | The curated catalog: 32 entries (AWS 8, Azure 13, Google Cloud 11). Every fact names its source files |
| `catalog/build_catalog.py` | Builds `.build/data/` from the entries, the corpus and the templates. It is also the gate on what can ship |
| `api/` | The Lambda: `/catalog` and `/files`. The path rule is pure and unit-tested |
| `web/` | React + Vite SPA on the Parallax tokens (dark only): Home, Templates, template pages, Assurance |
| `infra/` | CDK stack `CloudOnboardingStaging` (SE account, us-east-1) and the deploy, invite, e2e and screenshot scripts |

## The gate

`python3 app/catalog/build_catalog.py` fails the build when:
- an entry breaks the schema: ids, per-cloud counts, one recommended format, paths that exist;
- a denied file would ship: `*.tfvars`, `*.tfstate*`, `*.orig`, `.terraform/`, `tests/`;
- any string from a tracked `*.tfvars` file appears in a shipped file. Those files hold real
  identifiers; the check compares values and never prints them.

The API also refuses any path that is not in the built catalog, so nothing else in the repo
is reachable through it.

## Run it

```bash
pnpm install
pnpm catalog                                   # build and gate the data plane
pnpm test && pnpm typecheck
eval "$(aws configure export-credentials --format env)"   # SE account; `aws sso login` first if expired
pnpm deploy:infra                              # catalog + CDK stack
pnpm deploy:web                                # build the SPA and publish it to Amplify
pnpm --filter @onboarding/infra e2e            # PASS lines end to end, through MFA: every template downloads whole
pnpm --filter @onboarding/infra add-user <email> <admin|security|devops|se>
```

Local development: add `http://localhost:5180` (already an allowed origin), put a
`config.json` from the stack outputs in `web/public/`, and run `pnpm dev`.
