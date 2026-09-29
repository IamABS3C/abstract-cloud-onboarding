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
         blurb="Abstract to Microsoft Sentinel, with the custom table and data collection rule wired up: "
               "one column per top-level field of the event Abstract sends.",
         params=["sentinel-destination"],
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
    dict(id="00-preflight", name="Assessment", icon="scan", tag="Start here",
         tagline="Read-only. Nothing is created.",
         blurb="Tells you what you hold, what is missing, and what already exists. Critically it answers "
               "whether the person running it has <code>roles/logging.configWriter</code> at organization "
               "scope &mdash; the single question that decides whether this takes thirty minutes or three weeks."),
    dict(id="02-audit-logs-organization", name="Organization sink", icon="sink", tag="The main event", first=True,
         tagline="One sink carries the whole estate",
         blurb="An aggregated sink with <code>--include-children</code> carries GKE audit, VPC flow, firewall, "
               "BigQuery and IAM across every project in the organization. Projects created later are included "
               "automatically, because the sink binds by containment rather than by enumeration &mdash; there "
               "is no list to go stale.",
         diagram="gcp-orgwide-audit-logs"),
    dict(id="02-audit-logs-folder", name="Folder sink", icon="sink",
         tagline="When org-level rights are not available",
         blurb="The same aggregated sink, scoped to one folder. The usual fallback when nobody will grant "
               "organization-level rights on the first engagement."),
    dict(id="02-audit-logs-project", name="Project pilot", icon="grid",
         tagline="Prove it on one project first",
         blurb="A single project, for demonstrating the path end to end before asking for wider rights."),
    dict(id="04-workspace", name="Workspace identity", icon="identity", tag="Separate pipeline",
         tagline="Not a sink &mdash; an API poll",
         blurb="A customer asking for &ldquo;GCP identity logs&rdquo; almost always means Workspace sign-ins. "
               "Those come from the Admin SDK Reports API with domain-wide delegation and never touch Cloud "
               "Logging. <strong>No sink filter at any scope will produce them.</strong> Settle which they mean "
               "on the first call."),
    dict(id="03-data-access", name="Data Access audit config", icon="policy",
         tagline="Two switches, and one alone does nothing",
         blurb="The IAM audit config makes the log <em>generated</em>. The sink filter makes it <em>routed</em>. "
               "Enable only the audit config and the logs are produced and billed but reach nothing; flip only "
               "the filter and it matches nothing, with no error either way. Keep the service lists identical."),
    dict(id="01-logging-project", name="Bootstrap", icon="grid",
         tagline="From nothing",
         blurb="Creates the logging project, the service accounts and the permissions, for a greenfield "
               "environment with no landing zone."),
    dict(id="06-scc-findings", name="Security Command Center", icon="shield",
         tagline="Needs Premium or Enterprise",
         blurb="SCC findings to Pub/Sub. It arrives through a NotificationConfig, not a log filter &mdash; no "
               "sink can produce findings."),
    dict(id="09-log-archive", name="GCS archive", icon="bucket",
         tagline="Long-term retention",
         blurb="A retention bucket, optionally WORM-locked with a real retention policy, versioning, public "
               "access prevention and CMEK."),
    dict(id="08-bucket-logs", name="GCS notifications", icon="bucket",
         tagline="Logs already in a bucket",
         blurb="For logs a third party already writes to Cloud Storage. A notification configuration is "
               "attached to one bucket, and the GCS service agent &mdash; not the caller &mdash; is what "
               "publishes, so it needs the publisher grant.",
         diagram="gcs-pubsub-notifications"),
    dict(id="05-health-alerts", name="Monitoring", icon="alert",
         tagline="Catch the silent failures",
         blurb="Alerts for the failures that raise nothing at all: the sink whose writer identity lost "
               "publisher, the subscription deleted after prolonged idleness, the backlog nobody is draining."),
    dict(id="07-asset-inventory", name="Asset inventory", icon="flow",
         tagline="A different signal, not a duplicate",
         blurb="Cloud Asset Inventory org feed. It emits IAM policy <em>diffs</em> rather than the API calls "
               "that caused them &mdash; complementary to audit logs, not a replacement."),
]

AWS = [
    dict(id="s3sqs", file="cloudformation/s3-log-source.yaml", name="S3 + SQS", icon="queue",
         tag="The workhorse", first=True,
         tagline="One template, eight sources",
         blurb="A <code>SourceType</code> switch selects the producer &mdash; CloudTrail, VPC Flow, Route 53 "
               "Resolver, WAFv2 and more. It builds the bucket, the notification wiring, the SQS queue Abstract "
               "polls, an optional SNS fan-out, KMS encryption and the cross-account role. Remember that "
               "<strong>one queue cannot serve two source types</strong>: Abstract selects the feed by queue "
               "URL alone."),
    dict(id="master", file="cloudformation/s3-log-sources-multi.yaml", name="Master (nested)", icon="flow",
         tagline="Several sources in one pass",
         blurb="Nested stacks. <strong>The children must be staged on S3 first</strong> &mdash; CloudFormation "
               "resolves a nested <code>TemplateURL</code> from an S3 URL and will not take a raw GitHub URL. "
               "<code>scripts/publish.sh</code> exists to stage them."),
    dict(id="cwl", file="cloudformation/cloudwatch-logs-source.yaml", name="CloudWatch Logs", icon="doc",
         tagline="Subscription filter to destination",
         blurb="For sources that only ever exist in CloudWatch Logs and never land in S3."),
    dict(id="kinesis", file="cloudformation/kinesis-source.yaml", name="Kinesis", icon="flow",
         tagline="Genuinely stream-only sources",
         blurb="For producers that emit to a stream and have no S3 delivery option."),
    dict(id="waf", file="cloudformation/security-lake-source.yaml", name="WAF / Security Lake",
         icon="shield", tagline="Parquet-aware",
         blurb="The Security Lake layout, including Parquet handling."),
    dict(id="role", file="cloudformation/read-role.yaml", name="IAM role only", icon="identity",
         tagline="Buckets and queues already exist",
         blurb="Just the cross-account role and its External ID condition, for accounts where the plumbing "
               "is already in place."),
    dict(id="helper", file="cloudformation/s3-log-sources-helper.yaml", name="Helper resources", icon="grid",
         tagline="Shared supporting resources",
         blurb="Supporting resources the other stacks reference."),
]


# ── the guided funnel ────────────────────────────────────────────────────────
# The console used to open on aggregate statistics, which answered a question
# nobody arrives with. It now opens on the only question that matters first —
# which cloud — and shows nothing belonging to the other three until that is
# answered. Everything below drives that narrowing.

CLOUDS = [
    {"id": "gcp", "name": "Google Cloud", "accent": "teal", "icon": "sink",
     "ready": True,
     "tagline": "One sink can carry the whole estate",
     "what": "Almost everything is a Cloud Logging entry, and every entry can be routed. "
             "One aggregated sink covers GKE audit, VPC flow, firewall, BigQuery and IAM "
             "across every project you have — and every project created later.",
     "count": "12 deployments", "future": "Included by containment"},
    {"id": "azure", "name": "Microsoft Azure", "accent": "blue", "icon": "hub",
     "ready": True,
     "tagline": "Event Hubs is the road in",
     "what": "Diagnostic settings stream to an Event Hub that Abstract reads. Policy at "
             "management-group scope applies it to current and future subscriptions, and "
             "re-applies itself if someone deletes a setting.",
     "count": "10 templates", "future": "Via management-group policy"},
    {"id": "aws", "name": "Amazon Web Services", "accent": "amber", "icon": "queue",
     "ready": True,
     "tagline": "S3 plus a queue Abstract polls",
     "what": "A bucket receives the logs, a notification puts a pointer on SQS, and Abstract "
             "polls that queue. An Organizations trail plus a StackSet covers every account, "
             "including ones opened later.",
     "count": "7 templates", "future": "Org trail + StackSet auto-deploy"},
    {"id": "oci", "name": "Oracle Cloud", "accent": "pink", "icon": "grid",
     "ready": False,
     "tagline": "Nothing built yet",
     "what": "Service Connector Hub is the path, and OCI Streaming is Kafka-compatible so the "
             "consumer is a Kafka client. S3-compatibility does NOT help: there is no "
             "PutBucketNotification, so an S3+SQS collector can never be repointed at OCI.",
     "count": "Greenfield", "future": "Audit only, per region"},
]

# Step 2. `gate` renders as a yes/no question that routes; `pick` as a choice grid.
JOURNEY = {
    "gcp": [
        {"kind": "gate", "title": "First — where will the pipeline live?",
         "q": "Do you already have a dedicated logging or security project?",
         "note": "Not a workload project. Pub/Sub publish quota is consumed in the destination "
                 "project, and a security pipeline inside a workload project can be read or "
                 "broken by that workload's owner.",
         "yes": ("Yes — I have one", "Good. Keep its project ID handy; every path below asks for it."),
         "no": ("No — create one", "01-logging-project")},
        {"kind": "pick", "title": "Then — how much do you want to cover?",
         "note": "This is the only structural decision. It sets which scope the sink binds to, "
                 "and therefore whether future projects are included automatically.",
         "items": [
             ("02-audit-logs-organization", "Everything, forever",
              "One aggregated sink at organization scope. Future projects included automatically. "
              "Needs roles/logging.configWriter at the ORG — the usual blocker, and rarely held "
              "by whoever owns a project."),
             ("02-audit-logs-folder", "One folder and below",
              "Same mechanism bound to a folder. Right when one business unit is in scope, or when "
              "nobody will grant org-level rights."),
             ("02-audit-logs-project", "A single project",
              "A pilot. Proves the pipeline end to end in an afternoon; does not scale by itself, "
              "because you would repeat it per project forever."),
         ]},
        {"kind": "pick", "title": "Optionally — add coverage",
         "note": "Each is independent. Skip them all and you still have a working pipeline.",
         "items": [
             ("00-preflight", "Assess first", "Read-only. What exists, what it would cost, what is missing."),
             ("03-data-access", "Data Access logs", "OFF by default in GCP, and the highest-volume source. Read the cost note."),
             ("06-scc-findings", "Security Command Center", "Findings as well as logs."),
             ("09-log-archive", "Long-term archive", "A second sink to GCS, for retention beyond the stream."),
             ("08-bucket-logs", "Bucket object events", "For logs that land in GCS from elsewhere."),
             ("05-health-alerts", "Alerting", "Catches the silent failures. Deploy this if you deploy nothing else optional."),
             ("07-asset-inventory", "Asset inventory", "Feeds the Asset Model rather than the log stream."),
             ("04-workspace", "Google Workspace", "Admin, login and Drive activity. A different API and a different identity model."),
         ]},
    ],
    "azure": [
        {"kind": "pick", "title": "First — deploy the hub everything else feeds",
         "note": "Azure Policy never creates Event Hubs. Any hub name you pass to another template "
                 "must already exist, so this one comes first.",
         "items": [("eventhub-source", "Event Hub (Source)",
                    "Namespace, one hub per source, consumer group, checkpoint storage, and SAS "
                    "and/or Entra RBAC auth. Everything Abstract needs to read from Azure.")]},
        {"kind": "pick", "title": "Then — how wide should it apply?",
         "note": "Scope is carried by the template itself, and decides who has to approve it.",
         "items": [
             ("logstreams", "Every subscription, current and future",
              "Policy at management-group scope with DeployIfNotExists. It re-applies itself if "
              "someone deletes a diagnostic setting. Needs Resource Policy Contributor at the MG."),
             ("activitylog", "One subscription",
              "Activity Log export for a single subscription. Owner or Contributor is enough."),
             ("appreg-policy", "App registration, every subscription",
              "The same app registration applied by policy at management-group scope, rather "
              "than deployed once per subscription by hand."),
             ("entra", "Tenant sign-in and audit logs",
              "Entra ID diagnostics. Needs Global Administrator — confirm who holds it before the call."),
         ]},
        {"kind": "pick", "title": "Optionally — send data back out, or watch the pipeline",
         "note": "Destinations are the reverse direction: Abstract writing to you.",
         "items": [
             ("health-alerts", "Pipeline health alerts",
              "Catches the stalled consumer Standard tier cannot see — a scheduled query rule, "
              "because a metric alert on sparse data may never fire."),
             ("appreg", "App registration", "The Entra app Abstract authenticates with."),
             ("eh-dest", "Event Hub (Destination)", "Abstract writing to your Event Hub."),
             ("sentinel", "Sentinel destination", "For customers keeping Sentinel as the SIEM."),
             ("sentinel-app", "Sentinel + app registration", "Both in one pass."),
         ]},
    ],
    "aws": [
        {"kind": "pick", "title": "First — the collector",
         "note": "One queue cannot serve two source types: Abstract selects the feed by queue URL "
                 "alone. Deploy one stack per source type.",
         "items": [("s3sqs", "S3 + SQS",
                    "A SourceType switch selects the producer — CloudTrail, VPC Flow, Route 53 "
                    "Resolver, WAFv2 and more. Builds the bucket, notification wiring, the queue "
                    "Abstract polls, optional SNS fan-out, KMS and the cross-account role.")]},
        {"kind": "pick", "title": "Then — one account or the whole organization?",
         "note": "The organization answer is what makes accounts opened later work with no action.",
         "items": [
             ("master", "Every account in the organization",
              "The nested master stack, driven by an Organizations trail and a StackSet with "
              "auto-deploy. New accounts are covered when they join the OU."),
             ("role", "I only need the cross-account role",
              "When the bucket and queue already exist and only Abstract's IAM role is missing."),
         ]},
        {"kind": "pick", "title": "Optionally — other producers",
         "note": "Each needs its own queue. Reusing one queue across source types fails.",
         "items": [
             ("cwl", "CloudWatch Logs", "For sources that only ever land in a log group."),
             ("kinesis", "Kinesis", "A stream rather than a bucket."),
             ("waf", "WAF / Security Lake", "WAFv2 logs, and the Security Lake path."),
             ("helper", "Helper resources", "Shared pieces the other stacks reference."),
         ]},
    ],
}
