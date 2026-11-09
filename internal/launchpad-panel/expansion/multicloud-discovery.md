# Multi-cloud live discovery — 2026-08-03

Pulled from the LIVE prod catalog (`GET /v1/integrations/?name=…` + `GET
/v1/integrations/{id}`, acme profile, read-only). Raw parameter schemas in
`multicloud-schemas/*.json`. This resolves every "unknown" in
`$HOME/.claude/docs/superpowers/specs/2026-08-03-launchpad-multicloud-design.md`.

## Azure sources — schemas grounded

**`default.azure_eventhub.0_7_1`** (Activity/resource logs)
- `ingestion_mode`: `kafka` (Standard+ tier — offsets committed to Event Hubs,
  **no storage account**) | `amqp` (Basic tier — needs blob checkpoint store).
- `auth_method`: `connection_string` (eventhub_name, consumer_group [$Default],
  connection_str [Listen SAS]; Basic adds blob_container_name +
  storage_connection_str) | **`service_principal`** (eventhub_namespace FQDN,
  tenant_id, client_id, client_secret; Basic adds storage_account_url +
  blob_container_name).
- Advanced: max_wait_time 30, max_batch_size 1000, num_consumers (kafka),
  num_threads/prefetch (amqp), backfill_hours 24.
- **Template implication:** service-principal auth converges with the
  ms-provisioner Entra app — grant it *Azure Event Hubs Data Receiver* at
  namespace scope (an ARM role assignment → pure Bicep), and no SAS string ever
  travels in a handoff. Standard-tier default = no storage account resource.

**`default.microsoft_defender_xdr_eventhub.1_0_1`** — identical Event Hub
connection family; hub is fed by the Defender portal's Streaming API (portal
step, not IaC).

**`default.azure_blob_source.0_0_1`** — the Azure analogue of S3+SQS:
storage_account_connection_string + container_name + queue_name (Storage Queue
receiving blob-created notifications → template creates container + queue +
Event Grid subscription).

## GCP sources — they EXIST (local grounding was blind)

**`default.google_cloud_pub_sub.0_0_10`** — project_id + subscription_id +
**credentials file (SA key JSON, <1MB)**. Auth model = service-account key.

**`default.gcp_cloud_storage_pubsub_notifications.0_1_3`** — the GCS analogue
of S3+SQS: credentials file + project_id + subscription_id +
`format` (`json_array | newline_delimited | csv_with_header` — note: the GCS
path DOES support CSV, unlike aws_s3_sqs_source) + `compression`
(infer_from_extension | disable | .gz).
- **Template implication (Terraform google):** log sink / GCS bucket
  notification → Pub/Sub topic → subscription + SA + key + IAM
  (`roles/pubsub.subscriber` on the subscription; storage notification config).
  Old `google_cloud_storage_source.0_0_9` is deprecated — never offer it.

## Google Workspace — the managed integration exists

**`default.google_workspace.0_0_6`** — admin_email + SA credentials file =
the DWD model (service account + admin impersonation). This is auth model B/C
from INT-2393; the custom `NJ5DOAUGq6.google-workspace-oauth.1_1_0` (3-legged
OAuth, no DWD) is still tenant-scoped on acme. Decision stands: managed = DWD
path today; the OAuth path is the differentiator if productized.

## Microsoft identity sources — schemas grounded

**`default.microsoft_graph_api.1_5_2`** — tenant_id + client_id +
client_secret + event_delay, then per-stream toggles: directory_audits,
signins, alerts, incidents, provisioning, device_management, risk_detections,
risky_users, service_health_issues, identity_health_issues, secure_scores,
**copilot_interactions** (+ copilot_period D7–D180), plus Identity-Model
toggles (directory roles, app role assignments, group memberships, OAuth2
grants, identity_refresh_hours). The ms-provisioner's 16-permission set maps
onto these streams; the Launchpad Azure lane should surface the toggles next
to the permissions they require.

**`default.microsoft_365_api.0_0_28`** — tenant_domain + tenant_id +
client_id + client_secret + event_delay (3–5 min index lag guidance).

## Catalog inventory (sources relevant to lanes)

Azure/Microsoft: azure_eventhub 0.7.1 · azure_blob_source 0.0.1 ·
microsoft_defender_xdr_eventhub 1.0.1 · microsoft_graph_api 1.5.2 ·
microsoft_365_api 0.0.28 · microsoft_dns/dhcp/sql_server_audit (forwarder
lane) · microsoft_entra_id 1.0.0 DEPRECATED.
GCP/Google: google_cloud_pub_sub 0.0.10 · gcp_cloud_storage_pubsub_notifications
0.1.3 · google_workspace 0.0.6 · google_cloud_storage_source 0.0.9 DEPRECATED.
Destinations (route step context): azure_sentinel 0.1.1, azure_eventhub_dest
0.0.2, azure_blob_container_dest 0.0.1, gcp_pub_sub_dest 0.1.0,
google_cloud_storage 0.1.1, google_secops ×3, teams_notifications 0.0.5.
