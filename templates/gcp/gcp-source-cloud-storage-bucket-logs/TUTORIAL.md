<img src="../../../docs/brand/abstract-logo-white.svg" alt="Abstract Security" width="150">

# Logs already sitting in a bucket

<walkthrough-tutorial-duration duration="15"></walkthrough-tutorial-duration>

For vendor exports, third-party appliances, or an existing pipeline that already writes
objects into Cloud Storage.

```text
bucket → OBJECT_FINALIZE notification → Pub/Sub → Abstract fetches the object
```

<walkthrough-info-message>**If the logs are Google's own, use `gcp-source-audit-logs-organization` instead.**
An aggregated sink is strictly better than watching buckets: one deployment, no
per-bucket wiring, and it covers resources created later.</walkthrough-info-message>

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

## Get a real sample object first

Replace YOUR_BUCKET with the bucket's name. List a few of its objects, with sizes (read-only):

```bash
gsutil ls -l gs://YOUR_BUCKET/** | head
```

Copy one of them here; replace some/object.gz with a path the list showed:

```bash
gsutil cp gs://YOUR_BUCKET/some/object.gz /tmp/
```

Ask what kind of file it is (compressed, JSON, CSV…):

```bash
file /tmp/object.gz
```

Do this **first**. Every failure on this path traces back to a format assumption —
compression and wrapper shapes have broken it before. *"It's JSON"* is not a sample.

## List existing notification configs

List the notifications the bucket already has (read-only):

```bash
gsutil notification list gs://YOUR_BUCKET
```

Adding a config **adds** to what is there; it does not replace. But you still want to know
whether something else is already consuming this bucket.

## Set the bucket variables

Set these in terraform.tfvars:

```hcl
buckets            = ["YOUR_BUCKET"]
bucket_project     = "PROJECT_OWNING_THE_BUCKET"
object_name_prefix = "logs/"
```

Scope `object_name_prefix` — an unscoped config notifies on every object written, and you
pay to fetch each one.

If the bucket is CMEK-encrypted, set `cmek_crypto_key_id` — otherwise every fetch fails
with an error that blames Storage rather than KMS, and sends you down the wrong path.

<!-- abstract:deploy -->
## Deploy

This piece is not part of the guided setup script. Deploy it with Terraform: follow [Deploy with Terraform](#deploy-with-terraform) at the end of this page, then come back here to verify.
<!-- /abstract:deploy -->

## Verify

### The two permissions people miss

In this template's folder, print the Cloud Storage service agent of each project that owns a bucket:

```bash
terraform output gcs_service_agents
```

**The GCS service agent publishes, not you** — and there is one PER OWNING PROJECT, which is why this output is a map. Without `roles/pubsub.publisher` the config
is created successfully and delivers nothing. Terraform grants it here.

**The notification is a POINTER, not the data.** Abstract needs `pubsub.subscriber` on the
subscription *and* `storage.objectViewer` on the bucket. Missing the second gives you
notifications with no content — which reads like a parser bug and is not one. Both are
granted here.

### Test end to end

Write one real file from the producer into the watched prefix. This adds one object to YOUR_BUCKET (delete it
with `gsutil rm` afterwards if it should not stay); replace /tmp/real-sample.gz with that file:

```bash
gsutil cp /tmp/real-sample.gz gs://YOUR_BUCKET/logs/
```

Use a **real** file from the producer. A hand-made one is always the well-formed case,
which is exactly why it proves nothing.

<walkthrough-conclusion-trophy></walkthrough-conclusion-trophy>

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
cd "$(git rev-parse --show-toplevel)/templates/gcp/gcp-source-cloud-storage-bucket-logs"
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

**To remove it later**, run `terraform destroy` in this folder with the same `backend.tf`.
<!-- /abstract:terraform -->

<!-- abstract:references -->
## Google documentation

Google's own pages on what this template sets up, and the Terraform provider's pages for the resources it creates:

- [Pub/Sub notifications for Cloud Storage](https://docs.cloud.google.com/storage/docs/pubsub-notifications)
- [Create a topic](https://docs.cloud.google.com/pubsub/docs/create-topic)
- [Create pull subscriptions](https://docs.cloud.google.com/pubsub/docs/create-subscription#create_a_pull_subscription)
- [Access control with Identity and Access Management](https://docs.cloud.google.com/pubsub/docs/access-control#roles)
- [pubsub_subscription](https://registry.terraform.io/providers/hashicorp/google/latest/docs/resources/pubsub_subscription)
<!-- /abstract:references -->

---

<sub>**Abstract Security · GCP log export** — [all scenarios](../../../README.md) · [architecture](../../../docs/gcp/ARCHITECTURE.md) · [permissions](../../../docs/gcp/PERMISSIONS.md) · [filters](../../../docs/gcp/FILTERS.md)</sub>
