# Guided setup: what to run, in what order, where

Status: draft for review, 2026-10-07. It follows Part 2 (`2026-10-05-part2-onboarding-app-design.md`).

## The problem

The templates are correct, but nothing leads anyone through them. The current state:

- The app and the public repo list templates by cloud and role.
- Several templates say "deploy this first", but nothing shows the order across templates.
- Titles are short to the point of vague ("Generic S3 source", "Multiple sources").
- The real AWS choices are scattered across template parameters and docs: direct S3 → SQS, SNS fan-out,
  EventBridge, an existing bucket, a central archive, Firehose.
- The Abstract-side steps that must interleave with the cloud steps are written nowhere: what to copy out
  of Abstract before deploying, and what to paste back after.

Azure and Google Cloud have the same gap, with different choices.

The decision logic for AWS already exists in the Launchpad (`tools/launchpad/data/architecture-advisor.json`):
an eight-question decision tree, ten routing patterns with when, pros and cons, and 38 gotchas. It
reaches no customer.

## Decisions (2026-10-07)

| Topic | Decision |
|---|---|
| Shape | A few plain questions per cloud, then **one ordered plan**. Each step uses an existing template, or happens in the Abstract console |
| Names | Every template title says the outcome and the method, up to about ten words. Ids do not change, because they are in every public link |
| Audience | A customer's cloud admin following it alone. Abstract SEs use the same guide and share plan links |

History: on 2026-09-29 the first app's guided setup, bundles and builder were removed as "way too much and
way too confusing". This design deliberately avoids what made that fail:

- **Not used:** generated code, bundles, a multi-page wizard, accounts or saved state.
- **Used instead:** questions, then a single page of numbered steps that link to tested templates.

## 1. Guide data: `tools/guides/<cloud>.yml`

One file per cloud is the single source for the app's guide pages and for the public repo's guide.

```yaml
cloud: aws
title: Set up AWS
intro: One paragraph on what you will end up with.
questions:
  - id: where-logs
    ask: Where are your logs today?
    help: Optional one-line explanation shown under the question.
    options:
      - label: Already landing in an S3 bucket
        next: bucket-sources          # another question id, or plan:<plan id>
plans:
  - id: one-source-new-bucket
    title: Send one AWS log source to Abstract, with a new bucket and queue
    fits: You want CloudTrail, VPC Flow Logs, WAF, … and nothing writes them to S3 yet.
    why: The fewest moving parts. One bucket, one queue and one read-only role per source.
    ruled_out:
      - SNS fan-out: nothing else needs these notifications.
    steps:
      - who: Abstract admin            # Abstract admin | Cloud admin | Workspace super admin
        where: Abstract console
        do: Add the source's integration and copy its Abstract account ID and External ID. Keep the page open.
        gives: [AbstractPrincipalArn, ExternalId]
      - who: Cloud admin
        where: AWS console
        do: Launch the stack for your source.
        template: aws-source-cloudtrail-s3-sqs   # renders the template's own button and link
        choose_template: [aws-source-cloudtrail-s3-sqs, aws-source-vpc-flow-logs-s3-sqs, …]   # when the step is "one of"
        needs: [AbstractPrincipalArn, ExternalId]
        set: {NotificationPath: S3ToSQS}          # parameter values this plan fixes
        gives: [RoleArn, QueueUrl, QueueArn, BucketName]
      - who: Abstract admin
        where: Abstract console
        do: Paste the stack outputs into the same integration page and save.
        needs: [RoleArn, QueueUrl, QueueArn, BucketName]
        verify: Events appear within 15 minutes.
gaps:
  - Firehose aggregation for high-rate CloudWatch Logs has no template yet. Use the API template for low volume.
```

## 2. The decision trees

**AWS.** The Launchpad tree, reworded for a customer, with every outcome mapped to templates that exist:

| Answer path | Plan | Templates |
|---|---|---|
| New source, nothing in S3 yet, one source | One source, new bucket and queue | The per-source template, with `NotificationPath=S3ToSQS` |
| New source, other systems also need the notifications | One source with SNS fan-out | The per-source template, with `NotificationPath=S3ToSNSToSQS` |
| Several sources, one account | Several sources, one deploy | The multi-source master |
| Logs already in one bucket, one source | Existing logs, read-only role | The read role |
| Logs already in one bucket, several sources under prefixes | One queue per source, existing bucket | The existing-bucket template, `routing_mode=direct`, `sns` or `eventbridge` (Terraform) |
| Organization, CloudTrail | Organization trail | The CloudTrail template, as an organization trail, in the management account |
| Organization, the same source in every account | Every account in an OU | The StackSet |
| CloudWatch Logs, low volume | API read | The CloudWatch Logs template |
| Kinesis stream | Stream read | The Kinesis template |
| Security Lake | Subscriber | The Security Lake template |

Gaps, shown in the guide rather than hidden:

- EventBridge routing exists only in Terraform; there is no Launch Stack version.
- Firehose aggregation has no template.
- A single-queue discriminator is parser work, not a template.

**Azure.**
1. The Event Hub foundation always comes first.
2. Then it asks which logs: subscription Activity Logs, resource logs, Entra ID.
3. Then the scope: every subscription in a management group by Policy, or one subscription.
4. Then how Abstract signs in: an app registration per subscription (by Policy or Logic App), or the hub's
   listen key.
5. Health alerts are an optional last step.
6. A second tree covers sending Abstract data on to Sentinel or an Event Hub: the destination templates
   and the content pack.

**Google Cloud.**
1. A logging project comes first.
2. Then the scope: organization, folder or one project.
3. Then whether Data Access logs are needed, with their cost warning.
4. Then the optional sources: Workspace, Security Command Center, asset and IAM changes, bucket logs,
   network threat logs, billing.
5. Then optional health alerts and an archive bucket.

The Azure and Google Cloud trees are written from the templates' own `when_to_use`, `depends_on` and the
public guides. They are checked against the templates in review, not invented.

## 2a. Every guide is a full lifecycle (added 2026-10-07)

Every cloud's guide runs in the same five stages, in this order. A plan always includes stages 1, 2,
4 and 5. Stage 3 is the part the questions choose.

| Stage | AWS | Azure | Google Cloud |
|---|---|---|---|
| 1. Check what you have (read-only) | `tools/aws-template-publisher/discover.sh`: buckets, queues, trails, keys, streams | A read-only `az` check listed in the guide: subscriptions, management groups, existing diagnostic settings and Event Hubs | `tools/gcp-guided-setup/audit-gcp-estate.sh` (the whole estate), then `preflight.sh` (your permissions) |
| 2. Lay the foundation | Nothing shared; each stack is self-contained | The Event Hub foundation template | **The logging project first**: create one or choose an existing one. Then choose the scope: organization, folder or project |
| 3. Add sources | The plan's templates | The plan's templates | The plan's guided-setup steps |
| 4. Verify and connect Abstract | The template's `verify` steps, then paste the outputs into Abstract | Same | Same; the probe subscription, never Abstract's |
| 5. Clean up or remove | Delete the stack (the log bucket is retained by design, and the guide says how to empty and remove it) | Delete the deployment's resources and Policy assignments, in a stated order | **A new clean-up mode of the guided script**: dry-run by default, lists exactly what it would remove by name, and removes nothing it did not create. It never deletes the logging project |

## 2b. Google Cloud: one path (decided 2026-10-07)

**The guided setup script** (`tools/gcp-guided-setup/abstract-gcp-setup.sh`) is the one recommended way:

- it runs in Cloud Shell;
- it has no state files to lose;
- it checks each step;
- it can assess with `--check`, and gains a clean-up mode.

**Terraform is a complete add-on section** in each tutorial, for teams that require infrastructure as
code. It creates a state bucket first, then runs `init`, `plan`, `apply`, and `destroy` to clean up.
Today's tutorials stop at `terraform plan` after writing a partial `terraform.tfvars` through a heredoc,
and that dead end is removed.

**`deploy-abstract-gcp.sh` is no longer offered to customers.** Its work is covered by the guided
script.

Every GCP `TUTORIAL.md` follows one shape:

1. Sign in.
2. Check first: assessment and permissions.
3. Deploy: the guided script's step for this template.
4. Wait, then verify.
5. Connect Abstract.
6. Clean up.
7. Appendix: Terraform, complete.

A test enforces the shape. It fails a tutorial that is missing a section, that runs `terraform plan`
with no `apply` after it, or that writes `terraform.tfvars` with a heredoc.

## 3. Where it shows

- **App, public: `/setup/aws`, `/setup/azure`, `/setup/gcp`.**
  - One question at a time, with Back, then the plan. The answers live in the URL, so the plan is a
    shareable link.
  - The Home page leads with "Set up AWS / Azure / Google Cloud". "Browse all templates" stays,
    second.
- **Each plan step shows** the template's diagram thumbnail, its Deploy / Launch Stack / Cloud Shell
  button, the values to bring, the values it gives, and how to check.
- **Template pages** gain "Used in these plans", with links.
- **Public repo:** `docs/<cloud>/GUIDE.md`, generated from the same file. It lists every question path
  and every plan as plain markdown. It replaces `docs/aws/CHOOSE.md`; the links from the index and
  READMEs move with it.
- **"The options explained", one page per cloud:**
  - AWS: S3 → SQS, SNS fan-out, EventBridge, central archive and Firehose, with when, pros and cons, from
    the Launchpad patterns.
  - Azure: Policy versus per-subscription versus tenant settings, and app registration versus key.
  - Google Cloud: organization versus folder versus project sinks, and Data Access costs.

## 4. Names

The new title rule:
- say what reaches Abstract (or what the step sets up) and the method;
- at most ten words;
- "Abstract" is allowed.

Foundation templates say "first". Examples:

| Today | New |
|---|---|
| CloudTrail logs | CloudTrail to Abstract: new trail, S3 and SQS |
| Generic S3 source | Any S3 logs to Abstract: new bucket and queue |
| Read role for an existing bucket and queue | Existing S3 logs to Abstract: read-only role |
| Multiple sources | Several AWS sources to Abstract in one deploy |
| Event Hub source | Azure first step: Event Hub that receives all logs |
| Audit logs, whole organization | All Google Cloud audit logs: organization sink |

The full list of 42 is in the implementation plan, for review before anything changes.

## 5. Gates

`tools/templates/tests/test_guides.py` fails when:

- a `next` names no question or plan, or a question or plan cannot be reached;
- a step names a template that does not exist;
- a `set` names a parameter the template lacks, or a value outside its `allowed`;
- a `needs` value is given by no earlier step, or a `gives` value is not a template output (or, for an
  Abstract step, a known integration field);
- **any template appears in no plan.** Every template must be reachable from a guide, or be named in
  `gaps` or an explicit "advanced" list.

## Out of scope

- Generating IaC.
- The Launchpad's two-team handoff and minting the External ID by API. That is Part 3.
- Building the gap templates: EventBridge in CloudFormation, and Firehose.

## Done

- Each cloud has a guide in the app and in the public repo.
- Every template is reachable from a plan, and the gate enforces it.
- All 42 titles are rewritten to the new rule.
- A customer who answers the questions gets numbered steps naming who, where, what to copy in and out,
  and how to check.
