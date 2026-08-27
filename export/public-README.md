# Abstract Cloud Templates

Every way to get cloud telemetry into Abstract Security — **AWS, Azure, GCP** — as one
repository: the deployable infrastructure-as-code, and the structured corpus that
describes when and why to use each path.

---

## Why this exists

The same CloudFormation templates existed in three places. The same Event Hub Bicep existed
in two, and the older copy was missing a resource that made it silently broken. Customers
asked the same six questions on every engagement and got answers of varying quality
depending on who was on the call.

This repository consolidates all of it, and makes the *content* a structured artifact that
can be validated, diffed and reviewed — instead of prose that rots.

## Layout

```text
corpus/                     Structured description of each deployable path
  _schema/                  What a node must contain
  aws/ azure/ gcp/
templates/                  Deployable IaC, in each cloud's native language
  aws/cloudformation/       Stack templates
  aws/examples/             Worked per-source examples
  aws/terraform/            Role and routing module
  azure/bicep/              Bicep, organised by deployment scope
  azure/eventhub-v2/        Standalone Event Hub stack with portal wizard
  azure/scripts/            PowerShell and bash drivers
  gcp/terraform/            Modules and deployment roots
ci/validate_corpus.py       Schema, provenance and citation gate
```

A **node** is one deployable path: *this cloud, this service, over this transport, at this
scope.* `azure.event-hub.source` is a node. So is `gcp.pubsub.audit-logs`. Each carries its
prerequisites, decision tree, console walkthrough, every IaC flavour, verification steps,
troubleshooting, cost drivers, and its references.

## Why three languages, deliberately

| Cloud | Language | Why |
|---|---|---|
| AWS | CloudFormation | What StackSets and the console deploy consume |
| Azure | Bicep + ARM | ARM is required for the portal *Deploy to Azure* flow |
| GCP | Terraform | No first-class GCP equivalent; Terraform is what customers run |

Normalising these onto one tool would make every artifact worse and serve no customer.
Each subtree keeps its native toolchain.

## Provenance — read this before lifting anything

Every artifact declares how well it is evidenced. The tiers are not interchangeable:

| Tier | Means |
|---|---|
| `deployed` | Executed against a live cloud organization |
| `planned` | `terraform plan` / `what-if` / changeset run against real credentials |
| `validated` | Compiler or linter passed — `az bicep build`, `cfn-lint`, `terraform validate` |
| `schema-reviewed` | Written to the current provider schema, never executed |
| `cited` | Reproduced from named vendor documentation |

A node never advertises a tier higher than its weakest artifact, and the gate fails the
build if an artifact claims `validated` or better without recording the command that was
actually run. Run it before every commit:

```bash
python3 -m pip install -r requirements.txt
python3 ci/validate_corpus.py
```

## The part that is actually valuable

Templates are commodity. What makes an onboarding succeed or stall is the discriminating
question asked *before* anyone opens a console:

> *Who holds `roles/logging.configWriter` at organization scope — and is that the same
> person who owns the project?*

That question, asked early, is the difference between a 30-minute onboarding and a
three-week email thread. Every node's `decision` block carries questions of that class,
each tagged with which person holds the answer.

## Silent failures get top billing

Troubleshooting entries are flagged when the failure produces *no error at all* — just zero
events. A GCP sink whose writer identity lacks `pubsub.publisher`. A Pub/Sub subscription
deleted after prolonged idleness. An Azure consumer stalling with no consumer-lag metric in
existence. These cost days, because everyone assumes the pipeline is fine. They render
first.

## Per-cloud entry points

- **GCP** — [templates/gcp/terraform/README.md](templates/gcp/terraform/README.md).
  Deployment roots from assessment through org-wide export, Workspace and monitoring.
  Verification status in
  [VERIFIED.md](templates/gcp/terraform/docs/VERIFIED.md).
- **Azure** — `templates/azure/bicep/`, organised by deployment scope: `tenant/` for Entra
  ID, `subscription/` for Activity Log, `policy/` for at-scale rollout, `source/` for the
  hub itself. `templates/azure/eventhub-v2/` is a standalone stack with a portal wizard.
- **AWS** — `templates/aws/cloudformation/`, starting from `abstract-aws-master.yaml`, with
  per-source examples in `templates/aws/examples/`.

## Contributing

See `CONTRIBUTING.md`. The rule that matters most: label provenance honestly. An unproven
claim marked `deployed` is worse than no claim at all.
