# Cloud Onboarding app

A web app over this repo's deployment templates. Customers browse every AWS, Azure and Google
Cloud template without signing in: what it creates, what it never touches, the permissions it
needs, its parameters and how to verify it, with Deploy to Azure, Launch Stack, Open in Cloud
Shell and Download. Staff sign in for internal notes, Launchpad use cases and assurance.

It never deploys anything, stores nothing per user and never accepts a secret. You deploy a
template in your own cloud, with your own credentials.

## How it fits together

```
Amplify Hosting: app shell + public catalog (public.json, zips, diagrams), no sign-in
  → Cognito managed login (staff only, invite only, TOTP MFA) → HTTP API + JWT → one Lambda → private S3 (staff.json)
Launch Stack: a public-read S3 bucket holding only the AWS templates whose formats include launch-stack
```

Each template page has a diagram (where one is drawn) and one Deploy panel:
- **Deploy to Azure** and **Open in Cloud Shell** open the public mirror
  `IamABS3C/abstract-cloud-templates`, through the same links its READMEs use (`tools/templates/links.py`).
- **Launch Stack** opens the CloudFormation console on the template's copy in the Launch Stack
  bucket. Anyone can read `templates/*` there; no one can list it.
- **Download** is a zip of the template folder plus its cloud's shared `_modules` / `_snippets`,
  laid out so relative references resolve. Built with fixed timestamps: same input, same bytes.

| Path | What it is |
| --- | --- |
| `tools/templates/catalog.py` | Builds every app file from the gated public mirror: `python -m tools.templates catalog` |
| `api/` | The Lambda: `/health`, `/me` and `/staff`. Rules are pure and unit-tested |
| `web/` | React + Vite SPA on the Parallax tokens (dark only): Home, Templates and template pages (public); Use cases, Notes and Assurance (staff) |
| `infra/` | CDK stack `CloudOnboardingStaging` (SE account, us-east-1), its tests, and the deploy, invite, e2e and screenshot scripts |

The catalog is built only from a mirror that passed the publisher's content gates; `pnpm release`
also fetches every public button target anonymously and stops unless each equals the file built
from `main`.

## Staff access

Customers never sign in: every template page is public. Abstract staff sign in for the Internal tab on
each template, Use cases (the Launchpad scenarios), Notes (`internal/`) and Assurance.

**Sign in.** Open the app and choose **Staff sign-in**, top right, or go straight to `/notes`.
- Cognito's sign-in page asks for your email, your password and a code from your authenticator app.
  Multi-factor sign-in is required for every account.
- If you have forgotten your password, use **Forgot your password?** on that page. The reset code goes
  to your email.

**Accounts are invite only.** There is no sign-up. Someone with access to the SE AWS account invites you:

```bash
aws sso login
pnpm --filter @onboarding/infra add-user <email> <admin|security|devops|se>
```

Cognito emails a temporary password. At first sign-in you set your own password and add an authenticator
app (scan the QR code). The groups are labels only; every staff account sees the same pages.

**Lost your authenticator?** There is no self-service reset. An admin deletes the user in the Cognito
console and invites them again:
- the pool is `cloud-onboarding-staging`, in us-east-1;
- its id is the `UserPoolId` output of the `CloudOnboardingStaging` stack.

## Run it

```bash
pnpm install
pnpm catalog                                   # web/public/catalog, .build/data/staff.json, .build/launch
pnpm test && pnpm typecheck
pnpm release                                   # main only: verify the mirror, deploy, prove it end to end
pnpm --filter @onboarding/infra add-user <email> <admin|security|devops|se>
```

Local development: `pnpm catalog`, then `pnpm dev`. Public pages work without a `config.json`;
for staff sign-in put one from the stack outputs in `web/public/` (`http://localhost:5180` is
already an allowed origin).
