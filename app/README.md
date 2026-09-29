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

Each template page has a diagram and one Deploy panel:
- **Deploy to Azure** opens the portal on the public copy in `Abstract-MS-Azure-`. The build
  (`--verify-public`, also in CI) fetches every public file behind a button and fails unless it
  is byte-identical to the file here, so a button can never deploy something else.
- **Launch Stack** opens the CloudFormation console with a presigned template URL (1 hour).
  Not offered for the multi-source master stack (its children need one base URL) or StackSets.
- **Open … Cloud Shell** copies a one-line `curl … && unzip … && cd …` command for a presigned
  zip (15 minutes) and opens that cloud's shell.
- **Download** is the same zip: the format's files at their repo paths (so child templates and
  Terraform modules resolve), the files it depends on, any script its steps name, and a README.

Nothing in the data bucket is public; every link is presigned by the API after sign-in.

| Path | What it is |
| --- | --- |
| `catalog/entries.yml` | The curated catalog: 32 entries (AWS 8, Azure 13, Google Cloud 11). Every fact names its source files |
| `catalog/deploy.py` | Deploy buttons, diagrams and zips; `verify_public()` is the Azure button gate |
| `catalog/build_catalog.py` | Builds `.build/data/` from the entries, the corpus and the templates. It is also the gate on what can ship |
| `api/` | The Lambda: `/catalog`, `/files` and `/links` (presigned download, shell command, Launch Stack). Rules are pure and unit-tested |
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

## The template repos

`export/gen_public_readmes.py` writes the READMEs of `abstract-{aws,azure,gcp}-templates` and
`abstract-cloud-templates` from this catalog (a diagram, the title, scope and a deploy button per
template). `export/build-public.sh --cloud <cloud>` refuses to ship a stale one.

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
