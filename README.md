# Abstract Cloud Onboarding

Every way to get cloud telemetry into Abstract Security — AWS, Azure, GCP, OCI — as
one corpus that generates everything else: the Notion knowledge base, an interactive
builder, the FAQ, and the troubleshooting database.

**One source of truth. Many generated surfaces. Nothing hand-edited downstream.**

---

## Why this exists

Cloud onboarding knowledge is currently scattered across five repos, ~30 Notion pages of
varying age and accuracy, several engagement write-ups, and a lot of people's heads. The
same CloudFormation templates exist in three places. The same Event Hub Bicep exists in
two, and the older copy is missing a resource that makes it silently broken. Customers ask
the same six questions on every engagement and get answers of varying quality depending on
who is on the call.

This repo fixes that by making the *content* a structured artifact that can be validated,
diffed, reviewed and regenerated — instead of prose that rots.

## The shape

```
corpus/                       ← THE SOURCE OF TRUTH. Hand-authored YAML.
  _schema/node.schema.json    ← what a node must contain
  azure/ aws/ gcp/ oci/       ← one .yml per deployable path
generators/
  gen_notion.py               ← corpus → Notion sync plan (+ notion-registry.json)
  notion-registry.json        ← node id → Notion page id. NEVER DELETE THIS.
ci/
  validate_corpus.py          ← schema + provenance + link + citation gate
dist/                         ← generated. Never hand-edit.
templates/azure/<id>/         ← Azure templates: one folder each (template.yml, main.bicep, portal form, deploy.sh);
                                see docs/TEMPLATES.md
```

A **node** is one deployable path: *this cloud, this service, over this transport, at this
scope.* `azure.event-hub.source` is a node. So is `aws.s3-sqs.cloudtrail-org`. Each node
carries its prerequisites, its decision tree, its console walkthrough, every IaC flavour,
verification steps, troubleshooting, cost drivers, the detections it unlocks, and its
references.

## The two rules that make this trustworthy

### 1. Provenance tiers — on every artifact, no exceptions

We are documenting four clouds and a dozen tools, and we do not hold credentials for most
of them. Writing plausible-looking Terraform from recall is the single fastest way to
destroy a knowledgebase's credibility. So every artifact declares how well it is evidenced:

| Tier | Means |
|---|---|
| 🟢 `deployed` | Executed against a real account |
| 🔵 `planned` | `terraform plan` / `az deployment what-if` / CFN changeset run against real credentials |
| 🟡 `validated` | Compiler or linter passed locally — `az bicep build`, `cfn-lint`, `terraform validate` |
| 🟠 `schema-reviewed` | Written to the current provider schema, never executed |
| ⚪ `cited` | Reproduced from named vendor documentation |

`ci/validate_corpus.py` **fails the build** if an artifact claims `validated` or better
without recording the command that was actually run and its output. A node can never
advertise a tier higher than its weakest artifact. The tier is rendered on every generated
page, so a reader always knows what they are trusting.

### 2. The Notion registry — build it before the first sync, not after

This Notion workspace forbids API integrations *and* personal tokens; the MCP connector is
the only write path. That makes sync a semi-manual, rate-limited operation, which makes
idempotency essential.

`generators/notion-registry.json` maps `node id → page id → content hash`. `gen_notion.py
--plan` diffs against it and emits create/update/**skip** actions. Without it, the second
sync run creates a duplicate of every page and there is no way to untangle them.

**Never delete the registry. Never sync without planning first.**

## The axes (they are not what people assume)

The request that started this repo conflated several categories. Keeping them separate is
what makes the guided flow coherent:

| Axis | Values |
|---|---|
| **Cloud** | aws · azure · gcp · oci |
| **Service** | the log source in the vendor's own words |
| **Transport** | how bytes move — `s3-sqs`, `event-hub`, `pubsub`, `eventbridge`, `kinesis`, `http-collector` … |
| **Authoring tool** | how IaC is written — Bicep, ARM, CloudFormation, Terraform, Pulumi, CDK, Ansible, CLI, PowerShell |
| **Delivery surface** | how it is shipped — console, CLI, GitHub Actions, Azure DevOps, **Octopus**, Harness, StackSet, Azure Policy |
| **Scope** | resource-group · subscription · management-group · tenant · account · OU · organization · project · folder · compartment |

Two corrections baked into the schema:

- **Octopus and Harness are not IaC languages.** They orchestrate Terraform/ARM/CFN steps.
  They belong on the delivery axis.
- **StackSets and changesets are CloudFormation features**, not alternatives to it.

## The part that is actually valuable

Templates are commodity — every vendor has them, and an LLM can emit one. What makes an
onboarding succeed or stall is the **discriminating question asked before anyone opens a
console**:

> *Who holds `roles/logging.configWriter` at organization scope — and is that the same
> person who owns the project?*

That question, asked early, is the difference between a 30-minute onboarding and a
three-week email thread. Every node's `decision` block carries questions of that class,
each tagged with **which human holds the answer**. That block is the IP. The YAML around
it is packaging.

## Silent failures get top billing — with a caveat worth knowing

Troubleshooting entries carry `silent: true` when the failure produces *no error at all* —
just zero events. A GCP sink whose writer identity lacks `pubsub.publisher`. A Pub/Sub
subscription deleted after 31 days idle. An Azure consumer stalling with no consumer-lag
metric in existence. These cost days because everyone assumes the pipeline is fine, so they
render first on every page and the validator warns when a node declares none.

**The flag is currently over-applied and the sort is therefore weaker than the promise.**
Measured 2026-08-26: silent entries are the *majority* on five of seven nodes — 67% on
`azure.event-hub.source`, 75% on `azure.event-hub.health-alerts`. When most entries are
flagged, sorting them first no longer discriminates.

The likely cause is conflating two different things: a failure that yields **zero events with
no error** (genuinely silent) and one that yields a **wrong or partial result** (bad, but
discoverable). Only the first deserves the flag. **A per-entry audit is outstanding** — it is
in `docs/ROADMAP.md` rather than quietly fixed, because re-classifying 52 entries is a
judgement call per entry and pretending otherwise would just move the inaccuracy.

## Using it

```bash
pip3 install pyyaml jsonschema

python3 ci/validate_corpus.py              # gate — run before every commit
python3 ci/validate_corpus.py --strict     # warnings become failures

python3 generators/gen_notion.py --plan    # → dist/notion-plan.json
python3 generators/gen_notion.py --status  # what is synced where
```

Sync is executed through the Notion MCP connector against `dist/notion-plan.json`, then
page IDs are recorded back:

```bash
python3 generators/gen_notion.py --record azure.event-hub.source <page-id> --url <url>
```

## Adding a node

1. Copy an existing `corpus/<cloud>/*.yml`.
2. Fill in `decision` **first** — if you cannot name the forks and who answers them, you do
   not understand the path well enough to document it yet.
3. Add artifacts. Run the real validator for each and paste the actual command and output
   into `validation`. If you did not run it, the tier is `schema-reviewed`. Be honest; the
   gate is there to protect you.
4. `python3 ci/validate_corpus.py` until clean.
5. `--plan`, sync, `--record`.

## Status

Phase 1. Schema, gate and Notion planner are in place. See [docs/ROADMAP.md](docs/ROADMAP.md)
for what is built and what is next, and [docs/CONSOLIDATION.md](docs/CONSOLIDATION.md) for
the audit of existing repo and Notion assets this corpus replaces.
