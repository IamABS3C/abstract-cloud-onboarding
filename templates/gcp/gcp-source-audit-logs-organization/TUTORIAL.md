<img src="../../../docs/brand/abstract-logo-white.svg" alt="Abstract Security" width="150">

# Export GCP audit logs to Abstract Security

<walkthrough-tutorial-duration duration="15"></walkthrough-tutorial-duration>

This sets up **one aggregated log sink at organization scope**. It covers every project
you have today and every project created in future, automatically — because the sink's
scope is defined by *containment*, not by a list of projects.

There is nothing to repeat per project, and nothing to re-run when a project is added.

**What gets created:**

* A Pub/Sub topic and a pull subscription in a logging project you choose
* An aggregated Cloud Logging sink at organization scope with `--include-children`
* The `roles/pubsub.publisher` binding for the sink's writer identity — **the step
  that is skipped most often, and the number-one cause of a healthy-looking sink that
  delivers nothing**
* A service account for Abstract with `roles/pubsub.subscriber` on the subscription only

## Before you start

<walkthrough-project-setup></walkthrough-project-setup>

You need three things. **The first is usually the blocker, and it is rarely technical:**

1. **`roles/logging.configWriter` at ORGANIZATION scope.** Whoever owns a project
   almost never holds this. Find that person before you go further.
2. `roles/pubsub.admin` on the logging project.
3. Your organization ID: `gcloud organizations list`

If you are not in an organization, an aggregated sink is not available. Stop here and talk
to whoever owns the GCP hierarchy.

<walkthrough-info-message>Use a **dedicated logging or security project**, not a workload
project. Pub/Sub publish quota is consumed in the destination project, and a security
pipeline living inside a workload project can be read or broken by that workload's
owner.</walkthrough-info-message>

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

## Decide the filter

Read the filter the deploy assembles. That filter decides both your coverage and your bill.

<walkthrough-info-message>**Routing is evaluated at write time and there is no backfill.**
A filter that was too narrow leaves a permanent hole you cannot fill later. One that was
too wide costs money you can stop spending. Start broad, measure for 7 days, then
tighten.</walkthrough-info-message>

<!-- abstract:deploy -->
## Deploy

Run script steps 3, 4 and 5 of the guided setup: the logging project, then the pipeline, then the account Abstract reads with. Script step 9 then sends a test event and checks it reaches the topic from the sink, and script step 10 prints the values to enter in Abstract and the commands that download the key from this temporary session. Delete every copy of the key once Abstract has it. Each step prints its commands, asks before it changes anything, and checks the result. Run it again at any time: it only adds what is missing.

Go to the top folder of the templates repository; the guided-setup commands run from there:

```bash
cd "$(git rev-parse --show-toplevel)"
```

Script step 3: the logging project, its billing and APIs.

```bash
./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 3
```

Script step 4: the topic, the subscription and the sink.

```bash
./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 4
```

Script step 5: the account Abstract reads with, and its key.

```bash
./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 5
```

Script step 9: a test event, from the sink to the topic.

```bash
./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 9
```

Script step 10: the values to enter in Abstract.

```bash
./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 10
```

Your team requires infrastructure as code? Use [Terraform instead](#terraform-instead) at the end of this page. Use one or the other, not both.
<!-- /abstract:deploy -->

## Verify

<walkthrough-info-message>**A sink is not live the instant the deploy finishes.** Routing is
evaluated at WRITE TIME, so events written during the first couple of minutes after the
sink is created are simply never routed — and no later change recovers
them.</walkthrough-info-message>

Measured against a live organization on 2026-08-26:

| Event written | Result |
|---|---|
| ~30 s after `CreateSink` | **never delivered** |
| ~2 min after | **never delivered** |
| ~3 min after | delivered, ~60 s end to end |

**This is the single most likely reason you conclude a working pipeline is broken.** You
apply, immediately generate a test event, see nothing, and start pulling the deployment
apart. Give it **five minutes**, then generate a *fresh* event — do not keep re-checking
for the one you fired at t+0, because it was never routed and never will be.

In steady state, delivery here took around a minute.

### Verify, cloud side first

Check the cloud before you check Abstract. Each step isolates one layer, so a failure
localises instead of becoming a debate.

```bash
# 1. The sink exists and is AGGREGATED. includeChildren MUST be True — without it
#    you have a plain org sink that carries only the org's own logs, not the
#    projects', which looks almost identical until you notice what is missing.
gcloud logging sinks describe abstract-org-audit-sink --organization="$ORG_ID" \
  --format="value(name,includeChildren,destination)"

# 2. The writer identity actually holds publisher on the topic. THE most-skipped
#    step, and the sink reports healthy without it.
gcloud pubsub topics get-iam-policy abstract-audit-logs --project="$LOG_PROJECT"

# 3. GCP tells you about this failure directly — most people never look.
gcloud logging read 'logName:"logging.googleapis.com%2Fsink_error"' \
  --limit=20 --project="$LOG_PROJECT"
```

### The test that actually proves it

Everything above can pass while nothing flows. This is the only check that does not.

```bash
# Subscribe a throwaway probe to the same topic first, so Abstract's own
# subscription is never touched. Then fire a fresh event: creating and deleting a
# topic is guaranteed Admin Activity and leaves nothing behind.
PROBE=abstract-probe-$(date +%s)
gcloud pubsub subscriptions create "$PROBE" --topic=abstract-audit-logs \
  --project="$LOG_PROJECT" --expiration-period=1d
gcloud pubsub topics create abstract-probe-topic --project="$LOG_PROJECT" --quiet
gcloud pubsub topics delete abstract-probe-topic --project="$LOG_PROJECT" --quiet
END=$(( $(date +%s) + 330 )); FOUND=
for i in $(seq 1 20); do
  sleep 15
  while [ -z "$FOUND" ] && [ "$(date +%s)" -lt "$END" ]; do
    N=$(gcloud pubsub subscriptions pull "$PROBE" --project="$LOG_PROJECT" --limit=1000 --auto-ack --format=json 2>/dev/null \
      | python3 -c 'import base64, json, sys; m = json.load(sys.stdin) or []; print("FOUND" if any(sys.argv[1].encode() in base64.b64decode(x.get("message", {}).get("data", "")) for x in m) else len(m))' abstract-probe-topic 2>/dev/null)
    case "$N" in FOUND) FOUND=1 ;; ""|0) break ;; esac
  done
  [ -n "$FOUND" ] && { echo "FOUND: the sink routes and the topic delivers"; break; }
done
gcloud pubsub subscriptions delete "$PROBE" --project="$LOG_PROJECT" --quiet
```

Never pull from `abstract-audit-logs-sub`: Abstract reads that subscription, and `--auto-ack` there deletes events before Abstract sees them. The probe subscription above is yours and expires in a day.

`FOUND` within five minutes means your own `CreateTopic` and `DeleteTopic` reached the probe
subscription. The loop reads up to 1,000 messages a pull, and keeps pulling within each round until
a pull comes back empty, as script step 9 does, because the probe subscription sees the whole audit
stream and Pub/Sub may return short batches while a backlog remains. That proves the sink routes and the topic delivers. It does not
prove Abstract stores the events: check that in Abstract once the integration is connected.

<walkthrough-info-message>GCP is the only major cloud with a **first-class health signal
for its own main failure mode**. A sink whose writer identity lacks `pubsub.publisher`
produces `exports/error_count`, a `sink_error` log entry, **and a daily `[ACTION
REQUIRED]` email**.</walkthrough-info-message>

## Connect Abstract

You need two values, plus a key:

```bash
gcloud pubsub subscriptions list --project="$LOG_PROJECT" --format='value(name.basename())'
```

* **Project ID** — the project holding the **subscription**, not the projects generating
  logs. With an org-level sink the logs come from dozens of projects while the
  subscription lives in one. This is the field filled in wrong most often.
* **Subscription ID** — the short name only, not the `projects/.../subscriptions/...` path.
* **Service-account key** — create it, upload it to Abstract, then delete the local copy.

## Done

<walkthrough-conclusion-trophy></walkthrough-conclusion-trophy>

Your whole organization now exports audit logs to Abstract, and **any project created
from now on is covered the moment it exists**.

**One thing this did not do:** Data Access audit logs are off by default for every service except
BigQuery, which writes its Data Access logs by default; the others must be enabled separately in
**IAM & Admin → Audit Logs** at the organization. Until then, a filter referencing `data_access`
matches nothing for them — which looks exactly like a broken sink.

<!-- abstract:cleanup -->
## Clean up

Delete the integration in Abstract first, so it stops reading. The clean-up needs the answers file the guided setup saved, `~/.abstract-gcp-setup.env`; in a new Cloud Shell session, upload the copy you downloaded at the end of the setup to your home folder.

Go to the top folder of the templates repository; the guided-setup commands run from there:

```bash
cd "$(git rev-parse --show-toplevel)"
```

List what the clean-up would remove. This deletes nothing:

```bash
./tools/gcp-guided-setup/abstract-gcp-setup.sh --state ~/.abstract-gcp-setup.env --remove
```

When the list is right, remove it:

```bash
./tools/gcp-guided-setup/abstract-gcp-setup.sh --state ~/.abstract-gcp-setup.env --remove --confirm
```

It removes only what the guided setup recorded creating, and never the logging project. Lost the answers file? `--remove --project LOGGING_PROJECT_ID` lists everything that carries the setup's names, with the command to remove each, and deletes nothing itself. To start again from scratch, `--teardown` lists everything the setup and the templates make across the organization, and deletes it only with `--teardown --confirm`. If you deployed with Terraform instead, follow **To remove it later** at the end of [Terraform instead](#terraform-instead).
<!-- /abstract:cleanup -->

<!-- abstract:terraform -->
## Terraform instead

Run every command in this template's folder.

**1. Keep the state outside this session.** Cloud Shell deletes its files when the session ends, state included. Create a versioned bucket in your logging project once, and point `backend.tf` at it. The state key in `backend.tf.example` is fixed: do not change it. The bucket goes in the logging project by default, and Google's Cloud Storage guides ask for billing on a project before you create a bucket in it (this repo has not tested a project without). If the logging project has no billing (the guided setup allows that), first run `export STATE_PROJECT=PROJECT_ID_WITH_BILLING`, with your own project ID, to put the bucket in a project that has it.

Go to this template's folder:

```bash
cd "$(git rev-parse --show-toplevel)/templates/gcp/gcp-source-audit-logs-organization"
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

Create the bucket. If you made it before, Google answers that it already exists; go on:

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

Apply exactly that plan:

```bash
terraform apply abstract.tfplan
```

**To remove it later**, delete the integration in Abstract first. The topic, the subscription and the sink carry `prevent_destroy`, so a stray `terraform destroy`, or a rename that would replace them, cannot drop security logs Abstract has not read yet; `terraform destroy` on its own is refused. Take them out of the state, destroy the rest, then delete them with gcloud, the sink first so nothing is written to a topic that is about to go, then the subscription, then the topic. Use your own names if you changed them in terraform.tfvars.

The commands below use the guided setup's answers (LOG_PROJECT, ORG_ID, SCOPE_ID), saved in `~/.abstract-gcp-setup.env`. Load them in this terminal; without the guided setup, `export` each one instead:

```bash
source ~/.abstract-gcp-setup.env
```

In this template's folder:

```bash
cd "$(git rev-parse --show-toplevel)/templates/gcp/gcp-source-audit-logs-organization"
```

Take them out of the state (this deletes nothing):

```bash
terraform state rm 'module.log_export.google_pubsub_topic.abstract' 'module.log_export.google_pubsub_subscription.abstract' 'module.log_export.google_logging_organization_sink.abstract[0]'
```

Destroy the rest of what this template built (Terraform lists it and asks first):

```bash
terraform destroy
```

Delete the sink abstract-org-audit-sink, so nothing more is written to the topic:

```bash
gcloud logging sinks delete abstract-org-audit-sink --organization="$ORG_ID" --quiet
```

Delete the subscription abstract-audit-logs-sub, and every event in it not yet read:

```bash
gcloud pubsub subscriptions delete abstract-audit-logs-sub --project="$LOG_PROJECT" --quiet
```

Delete the topic abstract-audit-logs:

```bash
gcloud pubsub topics delete abstract-audit-logs --project="$LOG_PROJECT" --quiet
```
<!-- /abstract:terraform -->

<!-- abstract:references -->
## Google documentation

Google's own pages on what this template sets up, and the Terraform provider's pages for the resources it creates:

- [Cloud Audit Logs overview](https://docs.cloud.google.com/logging/docs/audit#types)
- [Collate and route organization- and folder-level logs to supported destinations](https://docs.cloud.google.com/logging/docs/export/aggregated_sinks#aggregated-sinks)
- [Route logs to supported destinations](https://docs.cloud.google.com/logging/docs/export/configure_export_v2#dest-auth)
- [Logging query language](https://docs.cloud.google.com/logging/docs/view/logging-query-language)
- [Subscription properties](https://docs.cloud.google.com/pubsub/docs/subscription-properties)
- [logging_organization_sink](https://registry.terraform.io/providers/hashicorp/google/latest/docs/resources/logging_organization_sink)
- [pubsub_topic_iam](https://registry.terraform.io/providers/hashicorp/google/latest/docs/resources/pubsub_topic_iam)
- [google_service_account_key](https://registry.terraform.io/providers/hashicorp/google/latest/docs/resources/google_service_account_key)
<!-- /abstract:references -->

---

<sub>**Abstract Security · GCP log export** — [all scenarios](../../../README.md) · [architecture](../../../docs/gcp/ARCHITECTURE.md) · [permissions](../../../docs/gcp/PERMISSIONS.md) · [filters](../../../docs/gcp/FILTERS.md)</sub>
