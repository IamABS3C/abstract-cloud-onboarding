<img src="../../../docs/brand/abstract-logo-white.svg" alt="Abstract Security" width="150">

# Cloud Asset Inventory — resource and IAM-policy changes

<walkthrough-tutorial-duration duration="10"></walkthrough-tutorial-duration>

> [!WARNING]
> **Abstract does not keep these logs today. Deploying this template costs money in Google Cloud and adds nothing in Abstract until Abstract's Google Cloud integration supports these records.** Abstract's Google Cloud integration keeps only Cloud Audit Logs, which asset and IAM-policy change records are not.

<walkthrough-info-message>**The third thing a log sink cannot carry.** Cloud Asset
Inventory publishes to Pub/Sub through its own feed. Not a sink, not a filter — no
widening of `log_categories` reaches it.</walkthrough-info-message>

Deploy this **alongside** `gcp-source-audit-logs-organization`, not instead of it. They answer different
questions:

| | Answers |
|---|---|
| `admin_activity` | **who called which API** |
| CAI `IAM_POLICY` | **what the policy now IS**, and what it was before |

Three different API paths to the same IAM binding produce three different audit entries and
**one identical policy diff**. The diff is what a detection actually wants — and it is also
the natural feed for an asset and identity model, because it carries inventory rather than
only events.

## Before you start

You need `roles/cloudasset.owner` at the organization.

<!-- abstract:signin -->
## Sign in first

Cloud Shell opened the public templates repository in a **temporary** session. Google gives a repository it does not own none of your credentials, and deletes the session's files when it ends. Sign in; `--update-adc` gives the scripts and Terraform the same sign-in:

```bash
gcloud auth login --update-adc
```
<!-- /abstract:signin -->

<!-- abstract:check -->
## Check first

Read-only: nothing changes. The estate audit lists your organization, folders, projects, and the log sinks and topics you already have. Script steps 1 and 2 of the guided setup record your scope and check the rights the sink needs; script step 3 checks the logging project, and the organization policy that can block the service-account key.

Go to the top folder of the templates repository; the guided-setup commands run from there:

```bash
cd "$(git rev-parse --show-toplevel)"
```

List what you already have (read-only):

```bash
./tools/gcp-guided-setup/audit-gcp-estate.sh
```

Script step 1: your organization and scope.

```bash
./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 1
```

Script step 2: the rights each step needs, asked of Google.

```bash
./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 2
```

If a permission row shows ✗, find the person who holds that role before you go on. Someone who can set IAM policy at your scope can grant exactly the roles the setup needs with `./tools/gcp-guided-setup/abstract-gcp-setup.sh --grant` and your email address.

The guided setup saves your answers (organization, scope, logging project, topic, subscription). Load them for the commands on this page:

```bash
source ~/.abstract-gcp-setup.env
```
<!-- /abstract:check -->

## Reuse Abstract's identity

If `gcp-source-audit-logs-organization` used a GCS backend, read it rather than retyping it.
Set these in terraform.tfvars:

```hcl
remote_state_bucket = "acme-abstract-tfstate"
remote_state_prefix = "01-organization"  # its state key keeps the original folder name
```

No shared backend? Paste it instead — and know you now own keeping it in sync. Print it from that template's
Terraform outputs (read-only):

```bash
terraform -chdir="$(git rev-parse --show-toplevel)/templates/gcp/gcp-source-audit-logs-organization" output -json abstract_onboarding | jq -r .service_account_email
```

## Choose the content type

`IAM_POLICY` is the default and the highest security value.

| Type | What it gives you |
|---|---|
| `IAM_POLICY` | Policy changes **with the prior state** |
| `RESOURCE` | Full resource metadata on change — inventory for an asset model |
| `ORG_POLICY` | Organization policy constraint changes |
| `ACCESS_POLICY` | **VPC Service Controls and Access Context Manager changes** |
| `OS_INVENTORY` | Installed packages and patches, where the Ops Agent runs |

## Scope the asset types

The default is a security-first set: projects, folders, service accounts, **service-account
keys**, buckets and firewalls.

<walkthrough-info-message>An **empty** `asset_types` feeds every asset type in the
organization. On a large estate that is a very large stream with a low signal ratio — the
module refuses it without `acknowledge_all_asset_types`.</walkthrough-info-message>

<!-- abstract:deploy -->
## Deploy

This piece is not part of the guided setup script. Deploy it with Terraform: follow [Deploy with Terraform](#deploy-with-terraform) at the end of this page, then come back here to verify.
<!-- /abstract:deploy -->

## Verify

If nothing arrives, print the Cloud Asset service agent from this template's Terraform outputs:

```bash
terraform output cai_service_agent
```

CAI publishes as its **own service agent**, not as you — the same shape as the Log Router
writer identity and the GCS service agent. Without `roles/pubsub.publisher` on the topic
the feed is created successfully and delivers nothing. Terraform grants it here; that
output is where to look if it ever gets removed.

<walkthrough-conclusion-trophy></walkthrough-conclusion-trophy>

Asset changes arrive on their **own** topic and subscription. Abstract does not keep them today: its Google Cloud
integration keeps only Cloud Audit Logs. Remove the template (below) if you deployed it only for Abstract.

<!-- abstract:cleanup -->
## Clean up

Delete the integration in Abstract first, if this piece feeds one. Then follow **To remove it later** at the end of [Deploy with Terraform](#deploy-with-terraform), with the same `backend.tf`.
<!-- /abstract:cleanup -->

<!-- abstract:terraform -->
## Deploy with Terraform

Run every command in this template's folder.

**1. Keep the state outside this session.** Cloud Shell deletes its files when the session ends, state included. Create a versioned bucket in your logging project once, and point `backend.tf` at it. The state key in `backend.tf.example` is fixed: do not change it. The bucket goes in the logging project by default, and Google's Cloud Storage guides ask for billing on a project before you create a bucket in it (this repo has not tested a project without). If the logging project has no billing (the guided setup allows that), first run `export STATE_PROJECT=PROJECT_ID_WITH_BILLING`, with your own project ID, to put the bucket in a project that has it.

Go to this template's folder:

```bash
cd "$(git rev-parse --show-toplevel)/templates/gcp/gcp-source-asset-and-iam-changes"
```

Load the guided setup's answers, if you ran it (it sets LOG_PROJECT):

```bash
source ~/.abstract-gcp-setup.env
```

Check the logging project is set. If it says not set, run `export LOG_PROJECT=` and your logging project ID first:

```bash
echo "Logging project: ${LOG_PROJECT:?not set}"
```

Name the state bucket, in the logging project unless STATE_PROJECT is set:

```bash
export STATE_PROJECT="${STATE_PROJECT:-$LOG_PROJECT}" STATE_BUCKET="$LOG_PROJECT-abstract-tfstate"
```

Create the bucket, in STATE_PROJECT (to undo it once nothing uses the state, delete the bucket). If you made it before, Google answers that it already exists; go on:

```bash
gcloud storage buckets create "gs://$STATE_BUCKET" --project="$STATE_PROJECT" --location=US --uniform-bucket-level-access
```

Keep every version of the state:

```bash
gcloud storage buckets update "gs://$STATE_BUCKET" --versioning
```

Point `backend.tf` at the bucket:

```bash
sed "s/acme-abstract-tfstate/$STATE_BUCKET/" backend.tf.example > backend.tf
```

**2. Fill in your values.** Every value is explained in the file and in this template's README.

Copy the example:

```bash
cp terraform.tfvars.example terraform.tfvars
```

Edit it in Cloud Shell's editor:

```bash
cloudshell edit terraform.tfvars
```

**3. Preview, then apply exactly what you previewed.**

Download the providers and connect to the state bucket:

```bash
terraform init
```

Preview, and save the plan:

```bash
terraform plan -out=abstract.tfplan
```

Apply exactly that plan. It creates what the plan listed; **To remove it later**, below, undoes it:

```bash
terraform apply abstract.tfplan
```

**To remove it later**, delete the integration in Abstract first. The topic and the subscription carry `prevent_destroy`, so a stray `terraform destroy`, or a rename that would replace them, cannot drop security logs Abstract has not read yet; `terraform destroy` on its own is refused. Take them out of the state, destroy the rest, then delete them with gcloud, the subscription first, then the topic. Use your own names if you changed them in terraform.tfvars.

The commands below use the guided setup's answers (LOG_PROJECT, ORG_ID, SCOPE_ID), saved in `~/.abstract-gcp-setup.env`. Load them in this terminal; without the guided setup, `export` each one instead:

```bash
source ~/.abstract-gcp-setup.env
```

In this template's folder:

```bash
cd "$(git rev-parse --show-toplevel)/templates/gcp/gcp-source-asset-and-iam-changes"
```

Take them out of the state (this deletes nothing):

```bash
terraform state rm 'module.asset_inventory.google_pubsub_topic.assets' 'module.asset_inventory.google_pubsub_subscription.assets'
```

Destroy the rest of what this template built (Terraform lists it and asks first):

```bash
terraform destroy
```

Delete the subscription abstract-asset-changes-sub, and every event in it not yet read:

```bash
gcloud pubsub subscriptions delete abstract-asset-changes-sub --project="$LOG_PROJECT" --quiet
```

Delete the topic abstract-asset-changes:

```bash
gcloud pubsub topics delete abstract-asset-changes --project="$LOG_PROJECT" --quiet
```
<!-- /abstract:terraform -->

<!-- abstract:references -->
## Google documentation

Google's own pages on what this template sets up, and the Terraform provider's pages for the resources it creates:

- [Monitor asset changes with Pub/Sub](https://docs.cloud.google.com/asset-inventory/docs/monitor-asset-changes#create_feeds)
- [Create pull subscriptions](https://docs.cloud.google.com/pubsub/docs/create-subscription#create_a_pull_subscription)
- [Access control with Identity and Access Management](https://docs.cloud.google.com/pubsub/docs/access-control#roles)
- [pubsub_subscription](https://registry.terraform.io/providers/hashicorp/google/latest/docs/resources/pubsub_subscription)
<!-- /abstract:references -->

---

<sub>**Abstract Security · GCP log export** — [all scenarios](../../../README.md) · [architecture](../../../docs/gcp/ARCHITECTURE.md) · [permissions](../../../docs/gcp/PERMISSIONS.md) · [filters](../../../docs/gcp/FILTERS.md)</sub>
