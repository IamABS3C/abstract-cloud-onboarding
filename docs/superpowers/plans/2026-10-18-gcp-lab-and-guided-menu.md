# GCP lab, three deployment methods, and the guided-setup menu

**Approved by Matt 2026-10-18.** Covers: the guided-setup menu and multi-select design (approved in chat), a
persistent lab in the freemrherb organization for reference and demos, validation of all three deployment
methods, synthetic activity, and a small set of Abstract Pub/Sub integrations on QA1.

The ledger (every ID created, every result) is local and unpublished:
`report-output/gcp-lab-2026-10-18/LEDGER.md`. Billing and lab IDs never go into `docs/public`, `templates/` or
tracked tfvars.

## Ground rules

- Leave `gcp-logging-av-se`, `abstract-org-audit-sink` and the organization's audit config alone: Terraform
  state from 2026-10-10 owns them and acme's GCP config pulls from that subscription.
- Data Access logs (all services, all three types) are turned on for the lab folder only.
- No logging project sits under the folder whose Data Access logs are routed: readers pulling from a topic must
  never generate entries that route back into it.
- `iam.disableCrossProjectServiceAccountUsage` is enforced: every service account lives in the project that uses it.
- A budget with alerts exists on the lab billing account before any project is linked.
- Abstract side: QA1 only. New integration bundles go in `abstract-customer-os` through a worktree (its main
  checkout belongs to another session), YAML parsing only, never a config-layer parser.

## Topology

```
organization freemrherb.com
├── folder abstract-lab                 Data Access: allServices ADMIN_READ, DATA_READ, DATA_WRITE
│   ├── folder lab-team-a  → project abs-lab-app-1   (synthetic activity runs here; small VPC + e2-micro)
│   └── folder lab-team-b  → project abs-lab-app-2
└── folder abstract-lab-logging         (no Data Access routing)
    ├── project abs-lab-script-logs     guided script's logging project
    ├── project abs-lab-tf-logs         local Terraform's logging project
    └── project abs-lab-im-logs         Infrastructure Manager's logging project and its service account
```

Project IDs get a short suffix if the name is taken; the ledger records the real ones.

## Method × scope coverage

| Method | Scope tested | Sink |
|---|---|---|
| Guided script | multi-project, option A | organization sink filtered to abs-lab-app-1 and abs-lab-app-2 |
| Guided script | multi-project, option B | one project sink on each app project |
| Local Terraform | folder | aggregated sink on lab-team-a |
| Infrastructure Manager | folder above its own project | aggregated sink on abstract-lab (the case that fails mid-apply without the folder grant) |

## Sources

- Admin Activity, System Event, Policy Denied: always on.
- Data Access, all services, all types: on at abstract-lab (folder audit config, by the Terraform data-access template).
- Network: VPC Flow Logs on the lab subnet, firewall rule logging, Cloud DNS query logging, from a small VPC in abs-lab-app-1.
- Optional, costed, not by default: load balancer with Cloud Armor (forwarding rule charge), Cloud IDS.

## Synthetic activity

Real API calls, not `gcloud logging write` (those are not Cloud Audit Logs and the managed parser drops them).
A Cloud Workflows workflow on a Cloud Scheduler trigger every 30 minutes, as its own service account in
abs-lab-app-1: create and delete a Pub/Sub topic, read IAM policies, list buckets, access a secret, a denied
generateAccessToken, a BigQuery `SELECT 1`. The e2-micro VM makes outbound HTTPS and DNS requests on a timer for
the network logs.

## Abstract (QA1)

- One `google_cloud_pub_sub` configuration per method's subscription (audit logs).
- Small custom Pub/Sub integrations with minimal YAML pipelines for feeds the managed parser drops: network
  (flow, firewall, DNS) first; Security Command Center findings and Cloud Asset changes after.
- Arrival proven by raw-search with the window sized from the events' own timestamps, retried before any zero.

## Order

1. Integrations inventory (background) and this plan.
2. Lab foundation: budget, folders, projects, billing links, APIs.
3. Data Access on the lab folder; network sources; synthetic activity.
4. The guided-setup build (menu, multi-select, pickers, support matrix, policy review, saved-setup screen, step
   6 and 7 defaults, push removed from the module), tests first, one PR.
5. Methods one at a time, each verified before the next: script (A then B), local Terraform, Infrastructure
   Manager (gcloud path as the test; Matt watches the console in the browser).
6. QA1 configurations and the custom integrations.
