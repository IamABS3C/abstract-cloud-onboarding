# Publishing and releasing

A merge to `main` changes nothing customers see. One command ships it:

```bash
cd abstract-cloud-onboarding && git checkout main && git pull
aws sso login                      # the SE account that holds the CloudOnboardingStaging stack
pnpm release
```

`pnpm release` publishes the public repo first (step 1 below, so GitHub, the Deploy and Cloud Shell
buttons and the READMEs match `main`), waits until GitHub serves the new files, then releases the
app and refreshes the Launch Stack bucket (step 2). You can still publish on its own, as below.

## 1. Publish the public repo

```bash
cd abstract-cloud-onboarding && git checkout main && git pull
bash scripts/publish-mirror.sh           # dry run: builds, compares, commits in a temp clone, pushes nothing
bash scripts/publish-mirror.sh --push    # publish
```

The script:

- refuses unless you are on a clean `main` equal to `origin/main`;
- builds the mirror with `python -m tools.templates publish`, which runs every publish gate: the
  allowlist, secrets, local paths, Abstract account IDs, restricted customer names and broken links;
- clones the public repo into a **fresh temporary folder**, and refuses unless its history starts at the
  first clean publish (`ccbbb22`);
- copies the build in, commits `Publish from abstract-cloud-onboarding <sha>`, and pushes only with `--push`.

> **Warning.** Never publish by hand from an existing local folder named `abstract-cloud-templates`.
> The original private repo of that name was renamed `abstract-cloud-templates-archive`. Its history
> holds customer names. An old clone of it still resolves to the public repo, because the name was
> reused. The script exists so no one needs to.

The restricted-name list must be available: `LEAK_NAME_PATTERNS` in the environment, or
`export/.public-deny-names` (never committed). Without it, the publisher refuses.

## 2. Release the app

`pnpm release` runs this after publishing.

`scripts/release.sh` stops before deploying anything unless:

- you are on a clean `main` equal to `origin/main`;
- every CI workflow for that exact commit is green (`gate` and `templates`);
- there is an AWS session;
- the catalog builds, **and** every file in the public repo, plus every Deploy and Cloud Shell target,
  is byte-identical to the build from `main`. GitHub's raw cache lags about five minutes after a push,
  so mismatches are retried for up to ten;
- the account allows a public bucket policy. The Launch Stack bucket needs one. If the setting cannot be
  read (for example `AccessDenied` on `s3control:GetPublicAccessBlock`), the release stops rather than
  assume it is allowed (`scripts/public-bucket-preflight.sh`).

Then it deploys the CDK stack and the web app, and runs `app/infra/scripts/e2e.ts`. The release passes
only if every end-to-end check passes. The e2e checks:

- **Hosting:** the site, its config, its security headers, and a deep link to a template page;
- **Public catalog, signed out:** every template's zip downloads and matches its checksum, and every
  diagram loads;
- **Launch Stack bucket:** each template opens anonymously and matches the build; the bucket holds
  nothing else, and it cannot be listed;
- **Staff API:** it refuses a caller without a token, and answers a signed-in user who passed MFA.

Every check that covers a list of items also requires at least one item, so an empty catalog or bucket
cannot pass. A test (`app/infra/test/e2e-floor.test.ts`) keeps the release's pass count equal to the
number of checks in e2e.

## What each step changes

| Step | Changes |
|---|---|
| Publish | The public repo: template files, READMEs, diagrams, `docs/` |
| Release | The app's pages and downloads, the staff data, and the Launch Stack bucket (`abstract-cloud-templates-launch`, us-east-1) |

## Rolling back

- **The public repo:** revert the publish commit there (`git revert`), or publish an older `main`.
  Archived old repos still serve their own frozen files.
- **The app:** check out the commit you want on `main` (revert through a pull request) and run
  `pnpm release` again.
- **The app before Part 2** is tagged `archive/app-pre-part2`.

## Pausing releases

Create a file named `RELEASE_PAUSED` at the repo root, with the reason in it, through a pull request.
`pnpm release` and every `pnpm deploy:*` script refuse while it exists. Remove it through a pull request
to resume.
