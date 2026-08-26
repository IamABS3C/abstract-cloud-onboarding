# GCP source catalogue — everything collectable, ranked, with the cost fork named

**Compiled 2026-08-26.** Read this before authoring or deploying any GCP node. Claims marked
`unverified:` need a doc check before they reach a customer.

---

## The architectural fact that makes GCP the easiest of the four clouds

**Almost everything in GCP is a Cloud Logging entry, and every Cloud Logging entry can be
routed by the Log Router.** One aggregated sink at organisation scope, one Pub/Sub topic, one
Abstract integration, and you have GKE audit, VPC flow, firewall, Cloud SQL, BigQuery, IAM,
Cloud Run and the rest — all through the same pipe.

Contrast Azure, where **NSG and VNet flow logs cannot reach an Event Hub at all** (the
`flowLogs` resource has a required `storageId` and no Event Hub property), so Azure's
highest-volume source is structurally unreachable by the streaming path. GCP has no equivalent
eligibility problem. Compare AWS, where CloudTrail, VPC Flow, ALB logs and GuardDuty each land
in a different place and mixing source types on one SQS queue fails on three separate walls.

**In GCP the question is never "can we get it." It is only "which filter, and what does it
cost."** That reframes the whole engagement, and it is the single most useful thing to tell a
GCP customer on a first call.

Two exceptions worth knowing up front, because they are the only things that do *not* come
through the Log Router:

| Exception | Path |
|---|---|
| **Security Command Center findings** | SCC has its own **NotificationConfig** that publishes findings directly to a Pub/Sub topic. Not a log sink, not a Log Router filter. `unverified:` whether Abstract's parser handles the SCC finding shape — check before promising it. |
| **Logs already sitting in GCS objects** | A third-party product exporting to a bucket. Use the GCS + Pub/Sub Notifications source, not the Log Router. |

---

## What Abstract actually supports for GCP

Verified against the live integration catalogue, 2026-08-25/26.

| Integration | ID | Role |
|---|---|---|
| **GCP Pub/Sub Source** | `default.google_cloud_pub_sub.0_0_11` | **The main one.** Everything from the Log Router arrives here. Actively maintained — four feature releases since May 2026. |
| GCS + Pub/Sub Notifications | `default.gcp_cloud_storage_pubsub_notifications.0_1_3` | Logs already landing as objects in a bucket. |
| Google Workspace Audit | `default.google_workspace.0_1_0` | Separate API-pull integration. Not GCP infrastructure — Workspace. Per-application selection added 2026-08-14. |
| ~~Google Cloud Storage Source~~ | `default.google_cloud_storage_source.0_0_9` | **DEPRECATED in its own description.** Do not deploy. Use the Pub/Sub Notifications variant. |

**Destinations** (Abstract → GCP): `gcp_pub_sub_destination`, `google_cloud_storage`, and three
Google SecOps variants (Cloud Storage, API, webhook).

**There is no GKE-specific, BigQuery-specific or Kubernetes-specific integration, and none is
needed** — those are Cloud Logging entries and arrive through the Pub/Sub source. Confirmed by
querying the catalogue for `kubernetes` (zero results).

### What the parser already extracts

From the published changelog for `0.0.9` → `0.0.11`. This is the difference between "we
receive GCP logs" and "we understand them", and it is worth quoting to a customer:

| Capability | Since |
|---|---|
| IAM policy changes with the **exact roles and members added or removed**, plus audit-logging config changes (disabled log types, exempted principals) | 0.0.9 |
| Caller IP **geo-enrichment** (country, city, location) | 0.0.9 |
| Firewall source ranges, Cloud SQL public-IP/SSL settings, Shielded-VM and IP-forwarding changes, Cloud Storage public-access controls | 0.0.9 |
| **BigQuery query bytes**; service, target resource, project, region/zone; GCS object path and name | 0.0.10 |
| Unmapped content retained in `labels` under original Google field names | 0.0.10 |
| **GKE pod exec commands** → `process.command_line` | 0.0.11 |
| Service-account **delegation chain** → `related.user` | 0.0.11 |
| GCP login audit events correctly categorised as authentication | 0.0.11 |
| Cross-project KMS key usage; external-user ownership invites | 0.0.10 |

---

## THE decision: Cloud Audit Logs, and the four streams

This is the cost and value fork for the entire engagement. Get it decided before quoting
anything.

| Stream | Log ID suffix | Default | Charged to generate? | Volume | Contains |
|---|---|---|---|---|---|
| **Admin Activity** | `activity` | **Always on, cannot be disabled** | No | Low | Every IAM change, every resource create/delete/modify, GKE control-plane admin ops |
| **System Event** | `system_event` | **Always on, cannot be disabled** | No | Low | Google-initiated actions — live migration, automatic restarts |
| **Policy Denied** | `policy` | Always on | **Yes, charged** | Varies | A service denied access due to a security-policy violation. `unverified:` exact billing treatment — check before quoting |
| **Data Access** | `data_access` | **OFF by default** (except BigQuery, historically) | No, but routing and storage are | **Very high — dominated by `DATA_READ`** | BigQuery query and job detail, GCS object reads/writes, Secret Manager and KMS access, per-row and per-object access |

**Admin Activity alone delivers the IAM, GKE-admin and configuration-change detections.**
BigQuery query bytes and GCS object-level access require **Data Access**, and on a
BigQuery-heavy estate that is where essentially all the volume lives.

**Recommended opening position:** `ADMIN_READ` + `DATA_WRITE` everywhere; `DATA_READ` only on
BigQuery and on the buckets holding regulated data. That captures the exfiltration-shaped
signal without ingesting every routine read.

**Two traps, both silent:**

1. A sink filter referencing `data_access` matches nothing until Data Access logging is
   enabled in the IAM audit config. Zero events reads exactly like a broken sink.
2. **Routing is evaluated at write time. There is no backfill.** Start broader than you think
   you need for a 7-day baseline, then tighten — the reverse leaves a hole you cannot fill.

**Access Transparency** (`access_transparency`) is a fifth, separate stream recording *Google
personnel* access to your content. `unverified:` requires Assured Workloads or a premium
support tier. Worth raising with regulated customers unprompted — most do not know it exists.

---

## Platform logs, ranked by security value per GB

Everything below arrives through the same Log Router sink. Volume shapes are directional;
measure before quoting.

### Tier 1 — collect always

| Source | Log ID / filter | Volume | Why |
|---|---|---|---|
| **Cloud Audit — Admin Activity** | `logName:"cloudaudit.googleapis.com%2Factivity"` | Low | The single highest-value stream in GCP. Every IAM and resource change. |
| **GKE control-plane audit** | `protoPayload.serviceName="k8s.io"` / `container.googleapis.com` | Medium | Pod exec, RBAC changes, privileged workload creation. The parser extracts pod-exec to `process.command_line`. |
| **IAM / Resource Manager** | Part of Admin Activity | Low | Role grants, service-account key creation, org-policy changes. |
| **Firewall Rules Logging** | `logName:"compute.googleapis.com%2Ffirewall"` | Medium–high | Denied and allowed connections against specific rules. Must be enabled **per firewall rule**. |
| **Cloud DNS query logs** | `logName:"dns.googleapis.com%2Fdns_queries"` | High | Best C2 and exfil signal in GCP. Off by default; enabled per VPC network policy. |

### Tier 2 — collect with a filter

| Source | Log ID / filter | Volume | Note |
|---|---|---|---|
| **VPC Flow Logs** | `logName:"compute.googleapis.com%2Fvpc_flows"` | **Very high** | Enabled per subnet, with a configurable **sampling rate** — the sampling knob is the cost control, and unlike Azure these genuinely can reach the streaming path. |
| **Cloud Load Balancing / Cloud Armor** | `resource.type="http_load_balancer"` | High | Cloud Armor WAF decisions ride in the LB request logs. |
| **Cloud NAT** | `logName:"compute.googleapis.com%2Fnat_flows"` | High | Egress attribution. Log translations only, or errors only. |
| **Cloud Run / Cloud Functions** | `resource.type="cloud_run_revision"` / `cloud_function` | Varies | Request logs plus stdout/stderr. Application signal, not control plane. |
| **Cloud SQL** | `cloudsql.googleapis.com%2F*` | Varies | Engine logs. Auth and admin events are in Admin Activity; the engine logs add query-level detail. |
| **Secret Manager / Cloud KMS** | Data Access audit | Low–medium | **The only place secret READS are visible.** High value per GB, and needs `DATA_READ`. |

### Tier 3 — deliberate opt-in only

| Source | Volume | Note |
|---|---|---|
| **GKE container stdout/stderr** | **Enormous** | Application logs. Usually a platform-observability concern, not a SOC one. Exclude unless a specific detection needs it. |
| **BigQuery `DATA_READ`** | **Enormous on a BQ-heavy estate** | The exfiltration signal *and* the single biggest cost driver. This is the decision, not a detail. |
| **GCS `DATA_READ`** | Very high | Scope to buckets holding regulated data, never estate-wide. |
| **Compute serial-port / guest logs** | High | Requires the Ops Agent. Host-level, better served by a forwarder. |

---

## Identity and authentication — the split people miss

| What | Where it lives | How to collect |
|---|---|---|
| GCP console and gcloud logins | Cloud Audit **Admin Activity** | Log Router sink. Parser categorises these as authentication since 0.0.11. |
| Service-account key creation and use | Admin Activity + Data Access | Log Router sink. Delegation chains land in `related.user` since 0.0.11. |
| **Google Workspace / Cloud Identity user auth** | **Workspace Reports API — NOT Cloud Logging** | Separate `google_workspace` integration with its own OAuth model. |
| Workforce / Workload Identity Federation | Admin Activity | Log Router sink. |

**The trap:** a customer asking for "GCP identity logs" often means Workspace sign-ins, which
do not flow through the Log Router at all. Establish which they mean on the first call —
otherwise you deploy a perfect Pub/Sub pipeline and they still cannot see who logged in.

There is a Workspace-to-GCP sharing option that surfaces some Workspace audit data in Cloud
Logging. `unverified:` its coverage versus the Reports API — do not rely on it to replace the
Workspace integration without checking.

---

## Data warehouses and databases

| Store | Control plane | Data plane |
|---|---|---|
| **BigQuery** | Admin Activity — dataset/table create, IAM, exfil-relevant config | **Data Access** — query text, job detail, and **bytes billed**, which the parser extracts. Volume monster. |
| Cloud SQL | Admin Activity — instance config, public IP, SSL | Engine logs plus Data Access |
| Spanner / Bigtable / Firestore | Admin Activity | Data Access |
| Cloud Storage | Admin Activity — bucket IAM, public-access changes | **Data Access** — object reads/writes, with object path extracted since 0.0.10 |

`unverified:` BigQuery `INFORMATION_SCHEMA.JOBS` as an alternative to Data Access logs for
query attribution — cheaper in principle, but it is a table to query rather than a stream to
route, so it would need a different integration entirely. Worth investigating; do not offer it
yet.

---

## Single project, many projects, many organisations

| Shape | Mechanism | Future projects |
|---|---|---|
| One project | Project-level sink | n/a |
| Many projects, one org | **Aggregated sink at org scope with `--include-children`** | **Automatic.** Scope is containment, not an enumerated list, so there is nothing to go stale. |
| A subset | Aggregated sink at **folder** scope with `--include-children` | Automatic within that folder |
| Multiple organisations | One aggregated sink per org | Not shared — one sink, one topic, one Abstract config per org |

**GCP is the easiest of the four clouds on this axis and it is architectural, not incidental.**
The Log Router already sits above the project, so an aggregated sink deploys nothing into any
project, needs no per-project identity, and has no remediation concept because there is nothing
to remediate. "Projects we create later" is a non-question rather than a feature.

It is also the only one of the four with a **first-class health signal** for its main silent
failure: a sink whose writer identity lacks `roles/pubsub.publisher` produces
`logging.googleapis.com/exports/error_count`, a `sink_error` log entry, **and a daily
`[ACTION REQUIRED]` email**. Detectable in minutes rather than discovered in an incident.

Quotas that matter: **200 sinks** per project/folder/org (raisable to 4,000 on request, and
**not hierarchical**), 50 exclusion filters per sink, 20,000-character filters, and Pub/Sub
publish quota in the destination project.

---

## Cost control, cheapest lever first

1. **Decide Data Access per service.** Everything else is rounding error next to BigQuery
   `DATA_READ`.
2. **Exclude at the sink, not downstream.** Sink filters cost nothing to evaluate; ingestion
   and Pub/Sub throughput are billed.
3. **Sample VPC Flow Logs.** A native sampling rate exists — use it rather than filtering
   after the fact.
4. **Do not route GKE container stdout/stderr** unless a named detection needs it.
5. **Consider excluding logs from the `_Default` bucket** when they are only being routed out.
   Routing to Pub/Sub does not itself require bucket storage, so paying to store what you are
   also exporting is avoidable — a real saving, and one that has to be designed in deliberately.
6. **Exclusion filters on the sink** for known-noise service accounts and health checks.

---

## Verification order — cloud first, Abstract last

Each step isolates one layer, so a failure localises instead of becoming a debate.

1. **Are logs reaching the topic?** Pub/Sub → topic → Metrics → `topic/send_request_count`.
   Zero means the sink or the publisher binding, not Abstract.
2. **Is a backlog building?** Subscription → `num_undelivered_messages`. Rising steadily means
   Abstract is not consuming. Near zero with traffic means healthy.
3. **Any sink errors?** `logging.googleapis.com/exports/error_count` in the logging project.
   This is the one that names a permission problem outright.
4. **Are events in Abstract?** Search for `vendor: GCP` over the last 15 minutes.
5. **Are the promised fields populated?** Spot-check `user_name`, `related.user`,
   `cloud.project_id`, and BigQuery query bytes on a real job. This proves the *value*, not
   just the plumbing — do it on the call.

---

## Known live documentation defect

The existing internal GCP Pub/Sub page (`268d880f-e2a2-8038-95d1-c5b8225b0c42`) states twice
that the service account needs **Pub/Sub Publisher**, and describes the key as authorising
Abstract "to publish messages to your specified topic." **Abstract pulls. It needs
`roles/pubsub.subscriber`.** A customer following that page gets `PERMISSION_DENIED` with no
obvious cause.

That page's sink filter also captures only Pub/Sub's *own* audit logs
(`resource.type=(pubsub_topic OR ...)`), not GCP audit logs generally — far narrower than its
own introduction implies.

**Fix the page.** It is a documentation bug harming customers now, independent of this corpus.

---

## The one architectural gap

The GCP Pub/Sub source accepts a **service-account JSON key** and nothing else — three fields:
`project_id`, `subscription_id`, `credentials`. There is **no Workload Identity Federation
option**.

Panther, Microsoft Sentinel and Datadog all support GCP WIF, and **Datadog has deprecated
service-account-key auth outright**. Three competitors ahead of us on the same control, and any
privacy-focused or regulated customer will raise it. Today's answer is documented key rotation.
The right answer is WIF support in the integration — a well-scoped feature request with
competitive evidence behind it.
