#!/usr/bin/env python3
"""Content model for the console. Kept separate from rendering so the copy is
reviewable on its own and the builder stays legible.

Every fact here is grounded in the repos or in a verified behaviour recorded in
docs/VERIFIED.md. Where something is NOT possible (no Infra Manager button, no
download from inside an artifact, uiFormDefinition not rendering from a deploy
button) it is stated rather than glossed.
"""

# ── icon sprite ──────────────────────────────────────────────────────────────
# Drawn rather than borrowed: Microsoft and AWS marks are trademark-restricted and
# were pulled from the open icon sets, so a coherent concept set beats a mismatched
# pile of vendor logos. Vendor identity is carried by the accent colours instead.
ICONS = {
    "hub": '<circle cx="12" cy="12" r="3"/><path d="M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.8 2.8M15.6 15.6l2.8 2.8M18.4 5.6l-2.8 2.8M8.4 15.6l-2.8 2.8"/>',
    "policy": '<path d="M12 3l7 3v6c0 4.4-3 7.5-7 9-4-1.5-7-4.6-7-9V6z"/><path d="M9 12l2.2 2.2L15.5 10"/>',
    "tenant": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.6 2.8 3.9 6 3.9 9s-1.3 6.2-3.9 9c-2.6-2.8-3.9-6-3.9-9S9.4 5.8 12 3z"/>',
    "identity": '<circle cx="9" cy="9" r="4"/><path d="M2.5 20c.9-3.4 3.5-5.2 6.5-5.2M15 11h7M19.5 11v3M17 11v2"/>',
    "alert": '<path d="M12 4a6 6 0 0 0-6 6c0 4-2 5-2 5h16s-2-1-2-5a6 6 0 0 0-6-6z"/><path d="M10.5 19a2 2 0 0 0 3 0"/>',
    "out": '<path d="M4 5h9M4 12h9M4 19h9"/><path d="M15 12h5M17.5 9l2.8 3-2.8 3"/>',
    "sink": '<path d="M3 5h18l-7 8v6l-4 2v-8z"/>',
    "bucket": '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6"/>',
    "shell": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9l3 3-3 3M13 15h4"/>',
    "doc": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>',
    "scan": '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><path d="M8 12h8"/>',
    "grid": '<rect x="4" y="4" width="7" height="7" rx="1"/><rect x="13" y="4" width="7" height="7" rx="1"/><rect x="4" y="13" width="7" height="7" rx="1"/><rect x="13" y="13" width="7" height="7" rx="1"/>',
    "shield": '<path d="M12 3l7 3v6c0 4.4-3 7.5-7 9-4-1.5-7-4.6-7-9V6z"/>',
    "flow": '<rect x="3" y="9" width="6" height="6" rx="1"/><rect x="15" y="4" width="6" height="6" rx="1"/><rect x="15" y="14" width="6" height="6" rx="1"/><path d="M9 12h3v-5h3M12 12h3v5h0"/>',
    "queue": '<rect x="3" y="6" width="18" height="4" rx="1"/><rect x="3" y="14" width="18" height="4" rx="1"/>',
}

SCOPES = {
    "resource-group":   ("Resource group",   "Contributor on one resource group"),
    "subscription":     ("Subscription",     "Owner or Contributor on that subscription"),
    "management-group": ("Management group", "Resource Policy Contributor at the management group"),
    "tenant":           ("Tenant",           "Global Administrator"),
}

AZURE = [
    dict(id="eventhub-source", stem="eventhub-source", name="Event Hub (Source)", icon="hub",
         scope="resource-group", branded=True, first=True,
         tagline="The destination everything else feeds",
         blurb="Everything Abstract needs to read from Azure: an Event Hubs namespace, one hub per log "
               "source, a consumer group, the checkpoint storage account, and SAS and/or Entra RBAC auth. "
               "Deploy this before anything else &mdash; every other template consumes its outputs, and "
               "Azure Policy never creates hubs.",
         diagram="azure-eventhub-source",
         params=["abstract-recommended", "safe-mode", "private-only", "hybrid", "ip-allowlist"],
         scripts=[("PowerShell", "scripts/Deploy-AbstractEventHub.ps1")]),
    dict(id="health-alerts", stem="pipeline-health-alerts", name="Pipeline health alerts", icon="alert",
         scope="resource-group", branded=True,
         tagline="Deploy it with the hub, not later",
         blurb="Event Hubs publishes no consumer-lag metric on Standard tier, so a stalled consumer looks "
               "perfectly healthy while retention quietly expires the backlog. These five rules infer the "
               "failure from outgoing traffic collapsing while incoming continues. A scheduled query rule, "
               "because a metric alert over sparse data may never evaluate at all.",
         diagram="azure-eventhub-health-alerts"),
    dict(id="appreg", stem="abstract-appreg-automation", name="App registration", icon="identity",
         scope="resource-group", branded=True,
         tagline="The identity Abstract authenticates with",
         blurb="Creates the Entra app registration through a deployment script, so nobody has to click "
               "through the Entra portal and hand-copy three GUIDs into a form.",
         scripts=[("Bash", "scripts/Deploy-AbstractAppReg.sh")]),
    dict(id="eh-dest", stem="eventhub-destination", name="Event Hub (Destination)", icon="out",
         scope="resource-group", branded=True,
         tagline="Abstract writing out",
         blurb="The reverse direction &mdash; Abstract publishing processed events to a customer-owned "
               "Event Hub, for teams that want the data back in their own estate.",
         params=["eventhub-destination"]),
    dict(id="sentinel", stem="sentinel-destination", name="Sentinel destination", icon="shield",
         scope="resource-group", branded=True,
         tagline="For customers keeping Sentinel",
         blurb="Abstract to Microsoft Sentinel, with the custom table and data collection rule wired up.",
         params=["sentinel-destination", "sentinel-destination.full-schema"],
         scripts=[("PowerShell", "scripts/New-AbstractSentinelApp.ps1"),
                  ("Bash", "scripts/new-abstract-sentinel-app.sh")]),
    dict(id="sentinel-app", stem="sentinel-destination-with-app", name="Sentinel + app registration",
         icon="shield", scope="resource-group", branded=True,
         tagline="One pass instead of two",
         blurb="The Sentinel destination bundled with its app registration, for teams who would rather "
               "run one deployment than sequence two.",
         params=["sentinel-destination-with-app"]),
    dict(id="activitylog", stem="activitylog", name="Activity Log export", icon="doc",
         scope="subscription", branded=False,
         tagline="One subscription &mdash; the pilot path",
         blurb="One subscription's Activity Log to the Event Hub. Right for proving the path; wrong for an "
               "estate, where the management-group policy does the same job once instead of N times.",
         diagram="azure-activity-log-subscription"),
    dict(id="logstreams", stem="abstract-logstreams-policy", name="Log streams policy", icon="policy",
         scope="management-group", branded=False,
         tagline="Every subscription, current and future",
         blurb="DeployIfNotExists across the whole management group. It also puts back a diagnostic setting "
               "that somebody deletes, which doubles as detection for a blinding attack &mdash; deleting the "
               "setting produces exactly the signature the ingestion-stopped rule watches for.",
         diagram="azure-policy-at-scale", params=["logstreams-policy"],
         scripts=[("Bash", "scripts/Deploy-AbstractLogStreams.sh")]),
    dict(id="appreg-policy", stem="abstract-appreg-policy", name="App registration policy", icon="policy",
         scope="management-group", branded=False,
         tagline="The same shape, for identity",
         blurb="DeployIfNotExists for the app registration, applied across the management group."),
    dict(id="entra", stem="entra-diagnostics", name="Entra ID diagnostics", icon="tenant",
         scope="tenant", branded=False,
         tagline="Identity logs &mdash; set once for the tenant",
         blurb="Tenant-wide identity logs to the Event Hub. Needs Global Administrator, a role very few "
               "people hold &mdash; confirm who before the call, because this is where Azure onboardings "
               "stall. First data takes 24 hours to 3 days; do not declare it broken on day one.",
         diagram="azure-entra-diagnostics"),
]

GCP = [
    dict(id="00-assessment", name="Assessment", icon="scan", tag="Start here",
         tagline="Read-only. Nothing is created.",
         blurb="Tells you what you hold, what is missing, and what already exists. Critically it answers "
               "whether the person running it has <code>roles/logging.configWriter</code> at organization "
               "scope &mdash; the single question that decides whether this takes thirty minutes or three weeks."),
    dict(id="01-organization", name="Organization sink", icon="sink", tag="The main event", first=True,
         tagline="One sink carries the whole estate",
         blurb="An aggregated sink with <code>--include-children</code> carries GKE audit, VPC flow, firewall, "
               "BigQuery and IAM across every project in the organization. Projects created later are included "
               "automatically, because the sink binds by containment rather than by enumeration &mdash; there "
               "is no list to go stale.",
         diagram="gcp-orgwide-audit-logs"),
    dict(id="02-folder", name="Folder sink", icon="sink",
         tagline="When org-level rights are not available",
         blurb="The same aggregated sink, scoped to one folder. The usual fallback when nobody will grant "
               "organization-level rights on the first engagement."),
    dict(id="03-project-pilot", name="Project pilot", icon="grid",
         tagline="Prove it on one project first",
         blurb="A single project, for demonstrating the path end to end before asking for wider rights."),
    dict(id="04-workspace", name="Workspace identity", icon="identity", tag="Separate pipeline",
         tagline="Not a sink &mdash; an API poll",
         blurb="A customer asking for &ldquo;GCP identity logs&rdquo; almost always means Workspace sign-ins. "
               "Those come from the Admin SDK Reports API with domain-wide delegation and never touch Cloud "
               "Logging. <strong>No sink filter at any scope will produce them.</strong> Settle which they mean "
               "on the first call."),
    dict(id="05-audit-config", name="Data Access audit config", icon="policy",
         tagline="Two switches, and one alone does nothing",
         blurb="The IAM audit config makes the log <em>generated</em>. The sink filter makes it <em>routed</em>. "
               "Enable only the audit config and the logs are produced and billed but reach nothing; flip only "
               "the filter and it matches nothing, with no error either way. Keep the service lists identical."),
    dict(id="06-bootstrap", name="Bootstrap", icon="grid",
         tagline="From nothing",
         blurb="Creates the logging project, the service accounts and the permissions, for a greenfield "
               "environment with no landing zone."),
    dict(id="07-scc-findings", name="Security Command Center", icon="shield",
         tagline="Needs Premium or Enterprise",
         blurb="SCC findings to Pub/Sub. It arrives through a NotificationConfig, not a log filter &mdash; no "
               "sink can produce findings."),
    dict(id="08-gcs-archive", name="GCS archive", icon="bucket",
         tagline="Long-term retention",
         blurb="A retention bucket, optionally WORM-locked with a real retention policy, versioning, public "
               "access prevention and CMEK."),
    dict(id="09-gcs-notifications", name="GCS notifications", icon="bucket",
         tagline="Logs already in a bucket",
         blurb="For logs a third party already writes to Cloud Storage. A notification configuration is "
               "attached to one bucket, and the GCS service agent &mdash; not the caller &mdash; is what "
               "publishes, so it needs the publisher grant.",
         diagram="gcs-pubsub-notifications"),
    dict(id="10-monitoring", name="Monitoring", icon="alert",
         tagline="Catch the silent failures",
         blurb="Alerts for the failures that raise nothing at all: the sink whose writer identity lost "
               "publisher, the subscription deleted after prolonged idleness, the backlog nobody is draining."),
    dict(id="11-asset-inventory", name="Asset inventory", icon="flow",
         tagline="A different signal, not a duplicate",
         blurb="Cloud Asset Inventory org feed. It emits IAM policy <em>diffs</em> rather than the API calls "
               "that caused them &mdash; complementary to audit logs, not a replacement."),
]

AWS = [
    dict(id="s3sqs", file="cloudformation/abstract-aws-s3sqs.yaml", name="S3 + SQS", icon="queue",
         tag="The workhorse", first=True,
         tagline="One template, eight sources",
         blurb="A <code>SourceType</code> switch selects the producer &mdash; CloudTrail, VPC Flow, Route 53 "
               "Resolver, WAFv2 and more. It builds the bucket, the notification wiring, the SQS queue Abstract "
               "polls, an optional SNS fan-out, KMS encryption and the cross-account role. Remember that "
               "<strong>one queue cannot serve two source types</strong>: Abstract selects the feed by queue "
               "URL alone."),
    dict(id="master", file="cloudformation/abstract-aws-master.yaml", name="Master (nested)", icon="flow",
         tagline="Several sources in one pass",
         blurb="Nested stacks. <strong>The children must be staged on S3 first</strong> &mdash; CloudFormation "
               "resolves a nested <code>TemplateURL</code> from an S3 URL and will not take a raw GitHub URL. "
               "<code>scripts/publish.sh</code> exists to stage them."),
    dict(id="cwl", file="cloudformation/abstract-aws-cloudwatch-logs.yaml", name="CloudWatch Logs", icon="doc",
         tagline="Subscription filter to destination",
         blurb="For sources that only ever exist in CloudWatch Logs and never land in S3."),
    dict(id="kinesis", file="cloudformation/abstract-aws-kinesis.yaml", name="Kinesis", icon="flow",
         tagline="Genuinely stream-only sources",
         blurb="For producers that emit to a stream and have no S3 delivery option."),
    dict(id="waf", file="cloudformation/abstract-aws-waf-security-lake.yaml", name="WAF / Security Lake",
         icon="shield", tagline="Parquet-aware",
         blurb="The Security Lake layout, including Parquet handling."),
    dict(id="role", file="cloudformation/abstract-iam-role-s3-sqs.yaml", name="IAM role only", icon="identity",
         tagline="Buckets and queues already exist",
         blurb="Just the cross-account role and its External ID condition, for accounts where the plumbing "
               "is already in place."),
    dict(id="helper", file="cloudformation/abstract-helper.yaml", name="Helper resources", icon="grid",
         tagline="Shared supporting resources",
         blurb="Supporting resources the other stacks reference."),
]
