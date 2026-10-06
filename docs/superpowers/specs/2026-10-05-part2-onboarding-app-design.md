# Part 2 — the onboarding app on `template.yml`

Status: approved in conversation 2026-10-05. Parent spec:
`2026-10-02-consolidation-and-template-standard-design.md` (Part 1, done: 42 templates on `main`,
public mirror `IamABS3C/abstract-cloud-templates` at `ccbbb22`, seven old repos archived).

## Why

The live app is frozen on release `fbe01ae`. It serves the old 32-entry catalog, and its buttons point
at repositories that are now archived. On `main`, `app/catalog/entries.yml` is empty, so deploying
`main` today would show nothing. Customers can only find the new templates through a direct link to
the public repo.

## Decisions

| Topic | Decision |
|---|---|
| Approach | Evolve the existing app (Amplify, Cognito, one API Lambda, private S3, CDK). No rewrite |
| Catalog source | `template.yml`, through `tools/templates`. `entries.yml` and the old builder are deleted |
| Customers | No sign-in. Public pages, read-only |
| Staff | The existing Cognito sign-in (invite only, TOTP MFA) |
| Hosting | The same Amplify app and URL (`main.d3lmkfjwtkmxi3.amplifyapp.com`), replaced in place |
| AWS Launch Stack | A dedicated public-read S3 bucket holding only the published AWS templates |
| Out of scope | Customer accounts, custom domain, builder or wizard, anything that runs in a customer cloud, Part 3 |

## 1. Data

`python -m tools.templates catalog --out <dir>` writes two files from the same templates and the same
build that the public mirror comes from:

- `public.json`: per template, the customer-facing fields of `template.yml` (id, title, cloud, role,
  scope, summary, when_to_use, when_not_to_use, cost, formats, depends_on, creates, never_touches,
  permissions, prerequisites, parameters, outputs, verify, and the `abstract:` integration block), its
  diagram path, and its links from `links.py`. `live_test` and `lint_skip` are staff-only. Bundled into the static site at build time.
- `staff.json`: per template, the notes under `internal/` that name it, the Launchpad scenarios and
  runbooks (`tools/launchpad/data/`), its `live_test` record and `lint_skip` waivers, and which checks
  the template passes. Uploaded to the private
  bucket and served only by the API after sign-in.

The command refuses to run unless the mirror's content gates pass on the same tree, so nothing reaches
`public.json` that the public repo would refuse. Nothing from `internal/` can appear in `public.json`;
a test plants a marker in `internal/` and fails if it reaches the public file.

## 2. Pages

Public, no sign-in:
- Home: choose a cloud.
- Templates: every template, filtered by cloud and role (source, access, destination, monitoring,
  foundation, archive).
- Template page: when to use it (and when not), what it creates, what it never touches, cost,
  permissions, prerequisites, parameters, outputs, diagram, Deploy, Download, and Verify (the
  template's own `verify` steps, shown to copy).

Staff, after sign-in: everything public, plus
- an Internal tab on each template (`staff.json`);
- Use cases: Launchpad scenarios as read-only pages;
- Assurance: per template, which checks pass.

The web app stays React + Vite on the existing Parallax tokens, dark only. Public routes never call
the API.

## 3. Deploy and download

- Deploy to Azure and Open in Cloud Shell link to the public mirror, using `links.py`, the same code
  that writes the mirror's READMEs.
- Launch Stack (AWS templates whose `formats` include `launch-stack`): the publisher syncs each
  published AWS template to a dedicated bucket. The bucket is created by the CDK stack, with Block
  Public Access relaxed only for a bucket policy granting `s3:GetObject` on `templates/*`. The bucket
  holds nothing else, and versioning is on. The button opens the CloudFormation console with that
  object's URL.
- Download: one zip per template, built at publish time with the files a deploy needs (the template
  folder plus the `_modules` / `_snippets` it uses), served as a public static file with a sha256.
- The presigned `/links` and `/files` routes are removed. The API keeps `/health`, `/me` and a new
  `/staff`.

## 4. Release and checks

`RELEASE_PAUSED` is removed. `pnpm release` keeps its existing refusals (HEAD == origin/main, clean
tree, CI green for that commit, AWS session) and runs:

1. build the catalog and the zips from `main`;
2. fetch every Deploy, Cloud Shell and Launch Stack target anonymously and fail unless it is
   byte-identical to the file built from `main`;
3. deploy the stack, sync the Launch Stack bucket, publish the web build;
4. e2e: every public page loads signed out and every Deploy link resolves; staff pages refuse when
   signed out and load when signed in; every zip downloads and matches its sha256.

CI runs steps 1 and 2 against the mirror on every PR that touches `templates/`, `tools/templates/`
or `app/`.

## 5. Removed

`app/catalog/entries.yml`, `build_catalog.py`, `deploy.py`, `guides.yml` and `gen_walkthrough.py` (the
GCP walkthrough ships with the templates now), the API's `/catalog`, `/files` and `/links`, and the
orphaned bundles table if it still exists.

## Risks

- A public-read bucket can drift into holding something it should not. Mitigation: only the publisher
  writes it, from the gated mirror build; a release check lists the bucket and fails on any object not
  in the mirror.
- raw.githubusercontent.com caches for about five minutes after a push, so step 2 can fail just after a
  mirror publish. It retries for up to ten minutes before failing.
- Replacing the app in place loses the frozen version. Mitigation: tag `fbe01ae` as
  `archive/app-pre-part2` before the first release.

## Done

- Every template on `main` has a public page, signed out, with working Deploy (where its formats
  allow), Download and Verify.
- Staff pages are refused signed out and work signed in.
- `pnpm release` passes end to end, and the live app is on the new build.
