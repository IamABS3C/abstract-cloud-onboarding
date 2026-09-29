# Cloud Onboarding app

A private web app over this repo's templates. It lists every AWS, Azure and Google Cloud
template with what it creates, what it never touches and how well it is proven. It builds a
bundle with the parameters filled in, has security review it, and hands DevOps a zip that
previews before it deploys. Standalone for now; it is meant to join the customer onboarding
platform later.

It never deploys anything and never accepts a secret. `deploy.sh` in a bundle runs in the
customer's own shell, with their own credentials, and asks for secrets at run time.

## How it fits together

```
Amplify Hosting (static SPA, no data)  →  Cognito managed login (invite only, TOTP MFA required)
        →  HTTP API + JWT authorizer  →  one Lambda  →  S3 (catalog + template files, private)
                                                     →  DynamoDB (bundles, review trail, verify results)
```

| Path | What it is |
| --- | --- |
| `catalog/entries.yml` | The curated catalog: 32 entries (AWS 8, Azure 13, Google Cloud 11). Every fact names its source files |
| `catalog/build_catalog.py` | Builds `.build/data/` from the entries, the corpus and the templates. It is also the gate on what can ship |
| `api/` | The Lambda: catalog, files, bundles, review actions, verify results. Rules are pure and unit-tested |
| `web/` | React + Vite SPA on the Parallax tokens (dark only) |
| `infra/` | CDK stack `CloudOnboardingStaging` (SE account, us-east-1) and the deploy, invite and e2e scripts |

## The gate

`python3 app/catalog/build_catalog.py` fails the build when:
- an entry breaks the schema: ids, per-cloud counts, one recommended format, paths that exist;
- a denied file would ship: `*.tfvars`, `*.tfstate*`, `*.orig`, `.terraform/`, `tests/`;
- any string from a tracked `*.tfvars` file appears in a shipped file. Those files hold real
  identifiers; the check compares values and never prints them.

The API also refuses any path that is not in the built catalog, so nothing else in the repo
is reachable through it.

## Review rules

`draft → review_pending → approved → deployed`, with `changes_requested` back to the author.
- Only the author sends a bundle for review.
- Only someone in the `security` (or `admin`) group reviews it, and never their own bundle.
- An edit sends it back to draft.
- Every step is kept in the review trail.

## Run it

```bash
pnpm install
pnpm catalog                                   # build and gate the data plane
pnpm test && pnpm typecheck
eval "$(aws configure export-credentials --format env)"   # SE account; `aws sso login` first if expired
pnpm deploy:infra                              # catalog + CDK stack
pnpm deploy:web                                # build the SPA and publish it to Amplify
pnpm --filter @onboarding/infra e2e            # PASS lines end to end, through MFA
pnpm --filter @onboarding/infra add-user <email> <admin|security|devops|se>
```

Local development: add `http://localhost:5180` (already an allowed origin), put a
`config.json` from the stack outputs in `web/public/`, and run `pnpm dev`.
