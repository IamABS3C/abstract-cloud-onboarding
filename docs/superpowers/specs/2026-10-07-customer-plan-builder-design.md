# Customer plan builder

Status: decisions made 2026-10-07 (below); ready for an implementation plan. Driven by the experience panel of the same day
(`report-output/experience-panel-2026-10-07/LEDGER.md`, seven reviewers).

## The problem

The most an Abstract engineer can send a customer today is a handful of anonymous plan links, one
per cloud and per account. Each link opens a generic plan with placeholders (`<mg-id>`,
`<subscription-id>`, `<your-stack-name>`). There is no customer name and no way to combine AWS, Azure
and Google Cloud into one plan. The same source cannot repeat (VPC Flow Logs in two accounts), and
neither side can see what is done. The panel's field engineer could not build an "Acme Corp" plan in
any amount of time.

## What it does

An engineer builds one named plan for one customer in under ten minutes. The customer opens one link,
with no sign-in, and works through it.

**Building (staff, signed in, `/plans/new`):**

1. Customer name, and an optional note shown at the top of the plan.
2. Add sections. Each section is one cloud plus the answers to that cloud's questions, the same guide
   data the public `/setup` pages use. A section can repeat with different values, for example VPC Flow
   Logs for account 111111111111 and for account 222222222222.
3. Fill in the customer's non-secret values for each section:
   - AWS: account, Region, a stack name prefix, and the Abstract principal account for their tenant.
   - Azure: tenant, management group, subscription, Region, and the resource group names.
   - Google Cloud: organization, folder or project, and the logging project.

   Only the fields a section's steps actually use are asked for.
4. A preview of exactly what the customer will see. Then "Copy customer link".

**Following (customer, no sign-in, `/plan`):**

- One page: the customer's name, then each section in order. Each section has its own "Check first"
  and its own "Clean up", because they differ per cloud.
- Every command and every Check has the customer's values filled in instead of placeholders.
- AWS Launch Stack buttons open CloudFormation with the non-secret parameters already filled in
  (`param_NamePrefix`, `param_AbstractPrincipalArn`) and in the customer's Region. The External ID is
  never prefilled; see Secrets below.
- Every step has a tick box. Progress is kept in the customer's browser. "Print or save as PDF" uses a
  print stylesheet.
- Steps carry the same `warning` ("This changes:") and `abstract` (which Abstract integration to add,
  and which value goes in which field) as the public plans.

## Where the plan lives

**Recommended for v1: in the link itself, after `#`.** The plan is a small JSON document holding
names, answers and non-secret identifiers. It is compressed and base64url-encoded into the URL
fragment. A browser never sends the fragment to the server, so nothing is stored or logged, there is
no database, and no new API.

What that costs: a link cannot be revoked or edited after it is sent; send a new one instead. Account
IDs are visible to anyone who has the link. Both are acceptable for identifiers, and they are why
secrets are excluded.

**Alternative (v2, only if you want it):** plans stored server-side behind an unguessable id. That
gives you revocable, editable links and lets staff see which steps a customer has ticked. It needs a
table and two API routes, plus a decision on retention.

## Secrets: never in the link

The External ID, connection strings, key files and API keys never enter a plan, a link, `?a=`, local
storage or `param_`. The plan says where each one comes from. For example: "The Abstract admin copies
the External ID from the Abstract console and gives it to the person deploying." The app never holds an
Abstract API key.

## How the values reach the commands

Guide steps use a fixed set of placeholders, for example `<aws-account>`, `<aws-region>`,
`<name-prefix>`, `<mg-id>`, `<subscription-id>`, `<azure-region>`, `<gcp-org-id>` and
`<logging-project-id>`. Each one is defined once, with its label and how to find it, in
`tools/guides/vocabulary/placeholders.yml`. The builder asks only for the placeholders its sections use. A gate
fails any guide command that uses a placeholder the vocabulary does not define, so the builder and the
guides cannot drift apart.

## What it does not do in v1

- No live status from Abstract (whether events are arriving). That needs an API key, so it stays with
  the local Launchpad or the engineer's own session.
- No Azure portal prefill. The Deploy to Azure button cannot take parameter values without changing
  every template.
- No editing a sent plan (see v2).

## Testing

- Unit tests: encode and decode round-trip; an old or broken link opens an explanation instead of a
  blank page; every placeholder resolves; Launch Stack URLs carry exactly the expected `param_` keys
  and never `ExternalId`.
- End-to-end: one acme-shaped plan (AWS org trail plus VPC Flow ×2, Azure Entra, a GCP folder) is
  built, opened signed out, and every command on it has no `<placeholder>` left.
- Live: a plan built for QA1 is used to run the Google Cloud and Azure steps on QA1, and the AWS
  steps against acme, as the guides already do.

## Decisions (2026-10-07)

1. **Where plans live: in the link** (v1). No server, no database. A sent link is not revocable; send a
   new one. Stored plans (v2) stay out of scope.
2. **Who builds: staff only.** `/plans/new` sits behind the staff sign-in. Customers only open `/plan`.
3. **"Preview" label.** Customer plans, and the app's public pages, say "Preview" while the templates
   live in the personal `IamABS3C` account, until they move to an Abstract-owned account.
