# GCP onboarding templates — actually deployable

Two ways to stand up the same thing. Both build: Pub/Sub topic + never-expiring subscription
→ aggregated sink at org/folder scope → publisher grant to the sink's writer identity →
service account with subscriber on one subscription.

| Path | Use when |
|---|---|
| [`deploy-abstract-gcp.sh`](deploy-abstract-gcp.sh) | Hand it to a customer's cloud engineer. Dry-run by default, prints the filter and explains every step so they can justify it to their security team afterwards. |
| [`terraform/`](terraform/) | The customer's platform team is Terraform-only and wants it in a PR. |

## Verification status — read this before quoting it

| What | Evidence |
|---|---|
| `terraform/` | **validated.** `tofu fmt -check` clean, `tofu init -backend=false` clean, `tofu validate` → *Success! The configuration is valid.* Run 2026-08-26 with OpenTofu v1.12.5. **Never applied** — no GCP credentials on the authoring machine. |
| `deploy-abstract-gcp.sh` | **validated.** `bash -n` clean; dry-run path, filter assembly and both input guards exercised against a stubbed `gcloud`. **Never run against a real project.** |

Neither has touched a live GCP project. Dry-run and `terraform plan` in a sandbox before a
customer sees either one, then raise the tier with the evidence.

## The two steps that fail silently

Both are encoded in both artifacts, because both have cost people days elsewhere.

**The writer-identity grant.** An aggregated sink runs as its own service identity, created
with the sink, holding **no permissions at all** until granted `roles/pubsub.publisher` on the
topic. Without it the sink reports healthy and publishes nothing. GCP is the only one of the
four clouds that actually tells you — `logging.googleapis.com/exports/error_count`, a
`sink_error` entry, and a daily `[ACTION REQUIRED]` email — but only if somebody is looking.

**`--expiration-period=never`.** A Pub/Sub subscription with the default expiry is **deleted
after 31 days of inactivity.** A quiet pilot over a holiday silently destroys the feed, and
nothing raises an error.

## The decision that sets the bill

`--data-access` / `audit_streams = [..., "data_access"]` is the cost and value fork for the
whole engagement. Admin Activity and System Event are always on, free to generate, and low
volume — they carry most control-plane detections. Data Access is **off by default** and
dominated by `DATA_READ`, but BigQuery query bytes and GCS object-level access — the
exfiltration signal — exist nowhere else. On a BigQuery-heavy estate it moves total volume by
**one to two orders of magnitude**.

Both artifacts default it **off**, and restrict it to BigQuery and Cloud Storage when enabled.

Neither artifact enables Data Access itself. That is an org-level IAM audit-config change —
read-modify-write, the one genuinely risky action in the build — so it is deliberately left to
a human. Until it is done, a filter clause referencing `data_access` matches **nothing**, which
reads exactly like a broken sink.

## And routing has no backfill

Cloud Logging evaluates sink filters at **write time**. Anything the filter misses is
permanently unrecoverable. Start broader than you think you need, measure for seven days, then
tighten — the reverse leaves a hole you cannot fill. That is why the script prints the assembled
filter and refuses to proceed without `--confirm`.
