#!/usr/bin/env python3
"""Build the Abstract Cloud Onboarding console: one self-contained HTML app.

An app shell, not a document. A fixed rail selects a path; the panel swaps to that
path alone. Nobody scrolls past twenty-nine cards to reach the one they want.

The Azure deploy route that matters: templates carrying a complete
createUiDefinition get the BRANDED portal wizard via

  portal.azure.com/#blade/Microsoft_Azure_CreateUIDef/CustomDeploymentBlade
    /uri/<enc-template>/createUIDefinitionUri/<enc-uidef>

Verified against Azure/Enterprise-Scale, which ships exactly this shape. Templates
whose UI file is a uiFormDefinition (a template-spec schema, not a CreateUIDefinition)
get the plain button instead -- three of them do not supply every required parameter,
so wiring them to the branded blade would fail at submit.

    python3 generators/gen_site.py     # -> dist/cloud-onboarding.html
"""
import json
import pathlib
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
ASSETS = json.loads((ROOT / "generators/_assets.json").read_text())
DIAG = ASSETS["diagrams"]

AZ_REPO_RAW = "https://raw.githubusercontent.com/IamABS3C/abstract-azure-templates/main/"
AZ_REPO = "https://github.com/IamABS3C/abstract-azure-templates/blob/main/"
GCP_REPO = "https://github.com/IamABS3C/abstract-gcp-templates/blob/main/"
AWS_REPO = "https://github.com/IamABS3C/abstract-aws-templates/blob/main/"
PLAIN = "https://portal.azure.com/#create/Microsoft.Template/uri/"
BRANDED = "https://portal.azure.com/#blade/Microsoft_Azure_CreateUIDef/CustomDeploymentBlade/uri/"
GCP_SHELL = ("https://shell.cloud.google.com/cloudshell/editor"
             "?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates"
             "&cloudshell_workspace=deployments/")


def enc(u):
    return urllib.parse.quote(u, safe="")


# Typographic characters become HTML entities. The published page had "â€"" instead
# of an em dash because the wrapper's <head> carries the charset and ours did not --
# entities are immune to that regardless of how the file is served.
_ENT = {
    "\u2014": "&mdash;", "\u2013": "&ndash;", "\u2026": "&hellip;",
    "\u00b7": "&middot;", "\u2192": "&rarr;", "\u2018": "&lsquo;",
    "\u2019": "&rsquo;", "\u201c": "&ldquo;", "\u201d": "&rdquo;",
    "\u00d7": "&times;", "\u2713": "&check;", "\u25b6": "&#9654;",
    "\u25c9": "&#9673;", "\u2b50": "&#11088;", "\u00a0": "&nbsp;",
}


def ent(text):
    for k, v in _ENT.items():
        text = text.replace(k, v)
    return text


def azure_buttons(arm, ui=None, branded=False):
    """Branded wizard where the createUiDefinition is complete; plain otherwise."""
    t = AZ_REPO_RAW + arm
    out = []
    if branded and ui:
        out.append(("Deploy with branded wizard", BRANDED + enc(t) + "/createUIDefinitionUri/" + enc(AZ_REPO_RAW + ui), "primary",
                    "Opens the Abstract-branded multi-step wizard, not the auto-generated pane"))
        out.append(("Plain portal deploy", PLAIN + enc(t), "ghost",
                    "The portal's own parameter pane, generated from the template"))
    else:
        out.append(("Deploy to Azure", PLAIN + enc(t), "primary",
                    "The portal generates the parameter pane from the template"))
    return out


AZURE = [
    dict(id="eventhub-source", name="Event Hub (Source)", scope="resource-group", first=True,
         tagline="The destination everything else feeds",
         blurb="Everything Abstract needs to read from Azure: Event Hubs namespace, one hub per log "
               "source, consumer group, checkpoint storage account, and SAS and/or Entra RBAC auth.",
         arm="bicep/source/eventhub-source.azuredeploy.json",
         ui="bicep/source/eventhub-source.createUiDefinition.json", branded=True,
         bicep="bicep/source/eventhub-source.bicep", diagram="azure-eventhub-source",
         params=["abstract-recommended", "safe-mode", "private-only", "hybrid", "ip-allowlist"],
         scripts=[("PowerShell", "scripts/Deploy-AbstractEventHub.ps1")],
         cli="az deployment group create -g &lt;rg&gt; \\\n  --template-file bicep/source/eventhub-source.bicep \\\n  --parameters @parameters/abstract-recommended.parameters.json"),
    dict(id="health-alerts", name="Pipeline health alerts", scope="resource-group",
         tagline="Not optional — deploy it with the hub",
         blurb="Catches the stalled consumer that Standard tier cannot see. A scheduled query rule, "
               "because a metric alert over sparse data may never evaluate at all.",
         arm="bicep/monitoring/pipeline-health-alerts.azuredeploy.json",
         ui="bicep/monitoring/pipeline-health-alerts.createUiDefinition.json", branded=True,
         bicep="bicep/monitoring/pipeline-health-alerts.bicep", diagram="azure-eventhub-health-alerts",
         cli="az deployment group create -g &lt;rg&gt; \\\n  --template-file bicep/monitoring/pipeline-health-alerts.bicep"),
    dict(id="appreg", name="App registration", scope="resource-group",
         tagline="The identity Abstract authenticates with",
         blurb="Creates the Entra app registration via a deployment script, so nobody has to click "
               "through the Entra portal and hand-copy three GUIDs.",
         arm="bicep/automation/abstract-appreg-automation.azuredeploy.json",
         ui="bicep/automation/abstract-appreg-automation.createUiDefinition.json", branded=True,
         bicep="bicep/automation/abstract-appreg-automation.bicep",
         scripts=[("Bash", "scripts/Deploy-AbstractAppReg.sh")],
         cli="az deployment group create -g &lt;rg&gt; \\\n  --template-file bicep/automation/abstract-appreg-automation.bicep"),
    dict(id="eh-dest", name="Event Hub (Destination)", scope="resource-group",
         tagline="Abstract writing out",
         blurb="The reverse direction — Abstract publishing to a customer-owned Event Hub.",
         arm="bicep/destinations/eventhub-destination.azuredeploy.json",
         ui="bicep/destinations/eventhub-destination.createUiDefinition.json", branded=True,
         bicep="bicep/destinations/eventhub-destination.bicep",
         params=["eventhub-destination"],
         cli="az deployment group create -g &lt;rg&gt; \\\n  --template-file bicep/destinations/eventhub-destination.bicep"),
    dict(id="sentinel", name="Sentinel destination", scope="resource-group",
         tagline="For customers keeping Sentinel",
         blurb="Abstract → Microsoft Sentinel, with the custom table and data collection wired up.",
         arm="bicep/destinations/sentinel-destination.azuredeploy.json",
         ui="bicep/destinations/sentinel-destination.createUiDefinition.json", branded=True,
         bicep="bicep/destinations/sentinel-destination.bicep",
         params=["sentinel-destination", "sentinel-destination.full-schema"],
         scripts=[("PowerShell", "scripts/New-AbstractSentinelApp.ps1"),
                  ("Bash", "scripts/new-abstract-sentinel-app.sh")],
         cli="az deployment group create -g &lt;rg&gt; \\\n  --template-file bicep/destinations/sentinel-destination.bicep"),
    dict(id="sentinel-app", name="Sentinel destination + app", scope="resource-group",
         tagline="One pass instead of two",
         blurb="The Sentinel destination bundled with its app registration.",
         arm="bicep/destinations/sentinel-destination-with-app.azuredeploy.json",
         ui="bicep/destinations/sentinel-destination-with-app.createUiDefinition.json", branded=True,
         bicep="bicep/destinations/sentinel-destination-with-app.bicep",
         params=["sentinel-destination-with-app"],
         cli="az deployment group create -g &lt;rg&gt; \\\n  --template-file bicep/destinations/sentinel-destination-with-app.bicep"),
    dict(id="activitylog", name="Activity Log export", scope="subscription",
         tagline="One subscription — the pilot path",
         blurb="One subscription's Activity Log to the Event Hub. Use the management-group policy "
               "for the whole estate instead of running this N times.",
         arm="bicep/subscription/activitylog.azuredeploy.json",
         ui="bicep/subscription/activitylog.uiFormDefinition.json", branded=False,
         bicep="bicep/subscription/activitylog.bicep", diagram="azure-activity-log-subscription",
         cli="az deployment sub create -l &lt;region&gt; \\\n  --template-file bicep/subscription/activitylog.bicep"),
    dict(id="logstreams", name="Log streams policy", scope="management-group",
         tagline="Every subscription, current and future",
         blurb="DeployIfNotExists across the management group. It also puts back a diagnostic setting "
               "that somebody deletes — which doubles as detection for a blinding attack.",
         arm="bicep/policy/abstract-logstreams-policy.azuredeploy.json",
         ui="bicep/policy/abstract-logstreams-policy.uiFormDefinition.json", branded=False,
         bicep="bicep/policy/abstract-logstreams-policy.bicep", diagram="azure-policy-at-scale",
         params=["logstreams-policy"],
         scripts=[("Bash", "scripts/Deploy-AbstractLogStreams.sh")],
         cli="az deployment mg create -m &lt;mg-id&gt; -l &lt;region&gt; \\\n  --template-file bicep/policy/abstract-logstreams-policy.bicep"),
    dict(id="appreg-policy", name="App registration policy", scope="management-group",
         tagline="The same shape, for identity",
         blurb="DeployIfNotExists for the app registration across the management group.",
         arm="bicep/policy/abstract-appreg-policy.azuredeploy.json",
         ui="bicep/policy/abstract-appreg-policy.uiFormDefinition.json", branded=False,
         bicep="bicep/policy/abstract-appreg-policy.bicep",
         cli="az deployment mg create -m &lt;mg-id&gt; -l &lt;region&gt; \\\n  --template-file bicep/policy/abstract-appreg-policy.bicep"),
    dict(id="entra", name="Entra ID diagnostics", scope="tenant",
         tagline="Identity logs — set once for the tenant",
         blurb="Tenant-wide identity logs to the Event Hub. First data takes 24 hours to 3 days, so "
               "do not declare it broken on day one.",
         arm="bicep/tenant/entra-diagnostics.azuredeploy.json",
         ui="bicep/tenant/entra-diagnostics.uiFormDefinition.json", branded=False,
         bicep="bicep/tenant/entra-diagnostics.bicep", diagram="azure-entra-diagnostics",
         cli="az deployment tenant create -l &lt;region&gt; \\\n  --template-file bicep/tenant/entra-diagnostics.bicep"),
]

GCP = [
    ("00-assessment", "Assessment", "Read-only. Start here.",
     "Tells you what you hold, what is missing and what already exists — including whether you have "
     "<code>roles/logging.configWriter</code> at organization scope. That single answer decides whether "
     "this takes thirty minutes or three weeks.", None),
    ("01-organization", "Organization sink", "The main event",
     "One aggregated sink with <code>--include-children</code> carries GKE audit, VPC flow, firewall, "
     "BigQuery and IAM for the entire org. Projects created later are included automatically, because "
     "the sink binds by containment rather than enumeration.", "gcp-orgwide-audit-logs"),
    ("02-folder", "Folder sink", "When org rights are unavailable",
     "The same aggregated sink, scoped to one folder.", None),
    ("03-project-pilot", "Project pilot", "Prove it on one project",
     "A single project, for proving the path before going wide.", None),
    ("04-workspace", "Workspace identity", "A separate pipeline",
     "Google Workspace sign-ins come from the Admin SDK Reports API with domain-wide delegation. They "
     "never touch Cloud Logging — <strong>no sink filter at any scope will produce them</strong>.", None),
    ("05-audit-config", "Data Access audit config", "Two switches, not one",
     "The IAM audit config makes the log <em>generated</em>. The sink filter makes it <em>routed</em>. "
     "Flip only one and you get nothing, with no error anywhere.", None),
    ("06-bootstrap", "Bootstrap", "From nothing",
     "Creates the logging project, service accounts and permissions.", None),
    ("07-scc-findings", "Security Command Center", "Needs Premium or Enterprise",
     "SCC findings to Pub/Sub. Arrives via a NotificationConfig — it cannot come through a log filter.", None),
    ("08-gcs-archive", "GCS archive", "Long-term retention",
     "Retention bucket, optionally WORM-locked with a real retention policy and public-access "
     "prevention.", None),
    ("09-gcs-notifications", "GCS notifications", "Logs already in a bucket",
     "Pub/Sub object notifications for logs a third party already writes to Cloud Storage.",
     "gcs-pubsub-notifications"),
    ("10-monitoring", "Monitoring", "Catch the silent failures",
     "Alerts for the failure modes that otherwise raise nothing at all.", None),
    ("11-asset-inventory", "Asset inventory", "A different signal",
     "Cloud Asset Inventory org feed — IAM policy <em>diffs</em> rather than API calls.", None),
]

AWS = [
    ("s3sqs", "S3 + SQS", "The workhorse",
     "One template, a <code>SourceType</code> switch: CloudTrail, VPC Flow, Route 53 Resolver, WAFv2. "
     "Builds the bucket, notification, queue, optional SNS fan-out, KMS and the cross-account role.",
     "cloudformation/abstract-aws-s3sqs.yaml"),
    ("master", "Master (nested)", "Several sources at once",
     "<strong>Children must be staged on S3 first.</strong> CloudFormation resolves a nested "
     "<code>TemplateURL</code> from an S3 URL — a raw GitHub URL will not work. Use "
     "<code>scripts/publish.sh</code>.", "cloudformation/abstract-aws-master.yaml"),
    ("stackset", "Org-wide StackSet", "Every account, including new ones",
     "Bind to an Organizational Unit and accounts created later enrol automatically.",
     "scripts/stackset.sh"),
    ("cwl", "CloudWatch Logs", "Subscription filter",
     "For sources that only exist in CloudWatch Logs.", "cloudformation/abstract-aws-cloudwatch-logs.yaml"),
    ("kinesis", "Kinesis", "Stream-only sources",
     "For sources that are genuinely a stream and never land in S3.",
     "cloudformation/abstract-aws-kinesis.yaml"),
    ("waf", "WAF / Security Lake", "Parquet-aware",
     "The Security Lake layout, with Parquet handling.",
     "cloudformation/abstract-aws-waf-security-lake.yaml"),
    ("role", "IAM role only", "Buckets already exist",
     "Just the cross-account role, when the buckets and queues are already in place.",
     "cloudformation/abstract-iam-role-s3-sqs.yaml"),
]

SCOPES = {
    "resource-group": ("Resource group", "Contributor on one resource group"),
    "subscription": ("Subscription", "Owner or Contributor on that subscription"),
    "management-group": ("Management group", "Resource Policy Contributor at the MG"),
    "tenant": ("Tenant", "Global Administrator — very few people hold it"),
}


def route(label, href, kind, note=""):
    n = f'<span class="rnote">{note}</span>' if note else ""
    return (f'<a class="route route-{kind}" href="{href}" target="_blank" rel="noopener">'
            f'<span class="rlabel">{label}</span>{n}</a>')


def az_panel(t):
    btns = "".join(route(l, h, k, n) for l, h, k, n in
                   azure_buttons(t["arm"], t.get("ui"), t.get("branded")))
    files = [route("ARM template", AZ_REPO_RAW + t["arm"], "file", "Raw JSON — download or curl"),
             route("Bicep source", AZ_REPO + t["bicep"], "file", "Review before you deploy")]
    if t.get("ui"):
        kind = "createUiDefinition" if t.get("branded") else "uiFormDefinition (template spec)"
        files.append(route("UI definition", AZ_REPO + t["ui"], "file", kind))
    for label, path in t.get("scripts", []):
        files.append(route(label + " script", AZ_REPO + path, "file", path.split("/")[-1]))

    params = ""
    if t.get("params"):
        rows = "".join(
            f'<li><a href="{AZ_REPO}parameters/{p}.parameters.json" target="_blank" rel="noopener">'
            f'<code>{p}.parameters.json</code></a></li>' for p in t["params"])
        params = f'''<div class="sub"><h4>Parameter files</h4>
          <p class="fine">Pre-built parameter sets. Pass one with <code>--parameters @file</code>, or
             load it in the wizard.</p><ul class="plist">{rows}</ul></div>'''

    diagram = ""
    if t.get("diagram") and t["diagram"] in DIAG:
        diagram = f'''<div class="sub"><h4>Architecture</h4>
          <img class="diagram" loading="lazy" src="{DIAG[t['diagram']]}" alt="Architecture for {t['name']}"></div>'''

    scope_name, scope_who = SCOPES[t["scope"]]
    brand_note = ""
    if not t.get("branded"):
        brand_note = ('<p class="fine warn">This template ships a <code>uiFormDefinition</code>, which is a '
                      '<strong>template-spec</strong> schema — it is not rendered by a portal deploy button. '
                      'The portal generates the pane from the template\'s own parameter descriptions.</p>')

    return f'''<section class="panel" id="p-{t['id']}" hidden>
  <header class="phead">
    <p class="ptag">Azure · {scope_name}</p>
    <h2>{t['name']}</h2>
    <p class="ptagline">{t['tagline']}</p>
    <p class="pblurb">{t['blurb']}</p>
    <p class="pwho"><b>Needs</b> {scope_who}</p>
  </header>
  <div class="sub"><h4>Deploy</h4><div class="routes">{btns}</div>{brand_note}</div>
  <div class="sub"><h4>Files</h4><div class="routes">{''.join(files)}</div></div>
  {params}
  <div class="sub"><h4>Command line &amp; Cloud Shell</h4>
    <pre><code>{t['cli']}</code></pre>
    <p class="fine">Preview first by swapping <code>create</code> for <code>what-if</code>. In
      <strong>Azure Cloud Shell</strong> nothing needs installing — <code>az</code> is already signed in:</p>
    <pre><code>git clone https://github.com/IamABS3C/abstract-azure-templates
cd abstract-azure-templates
{t['cli']}</code></pre>
  </div>
  {diagram}
</section>'''


def gcp_panel(gid, name, tagline, blurb, diagram):
    d = ""
    if diagram and diagram in DIAG:
        d = f'''<div class="sub"><h4>Architecture</h4>
          <img class="diagram" loading="lazy" src="{DIAG[diagram]}" alt="Architecture for {name}"></div>'''
    return f'''<section class="panel" id="p-{gid}" hidden>
  <header class="phead">
    <p class="ptag">Google Cloud · deployment {gid.split('-')[0]}</p>
    <h2>{name}</h2>
    <p class="ptagline">{tagline}</p>
    <p class="pblurb">{blurb}</p>
  </header>
  <div class="sub"><h4>Deploy</h4><div class="routes">
    {route("Open in Cloud Shell", GCP_SHELL + gid + "&cloudshell_tutorial=TUTORIAL.md", "primary",
           "Real terminal, signed in as you, tutorial in a side pane")}
    {route("Tutorial", GCP_REPO + "deployments/" + gid + "/TUTORIAL.md", "file", "Read it first")}
    {route("README", GCP_REPO + "deployments/" + gid + "/README.md", "file", "Variables and outputs")}
  </div></div>
  <div class="sub"><h4>Terraform, locally</h4>
    <pre><code>git clone https://github.com/IamABS3C/abstract-gcp-templates
cd abstract-gcp-templates/deployments/{gid}
cp terraform.tfvars.example terraform.tfvars   # edit it
terraform init &amp;&amp; terraform plan</code></pre></div>
  <div class="sub"><h4>Infrastructure Manager</h4>
    <p class="fine warn">There is <strong>no one-click button</strong> for Infra Manager. It runs Terraform
      on Cloud Build, so it <strong>requires an open billing account</strong> — the Cloud Shell path above
      does not. This is the real invocation:</p>
    <pre><code>gcloud infra-manager previews create \\
  "projects/$LOG_PROJECT/locations/$LOCATION/previews/abstract-preview" \\
  --service-account="projects/$LOG_PROJECT/serviceAccounts/$SA_EMAIL" \\
  --local-source="./deployments/{gid}" \\
  --input-values="org_id=$ORG_ID,log_project=$LOG_PROJECT"

gcloud infra-manager deployments apply \\
  "projects/$LOG_PROJECT/locations/$LOCATION/deployments/abstract-log-export" \\
  --service-account="projects/$LOG_PROJECT/serviceAccounts/$SA_EMAIL" \\
  --local-source="./deployments/{gid}" \\
  --input-values="org_id=$ORG_ID,log_project=$LOG_PROJECT"</code></pre>
    <p class="fine">The preview is <code>terraform plan</code>. Read it before applying.</p></div>
  <div class="sub"><h4>One guided command</h4>
    <p class="fine"><code>scripts/deploy-abstract-gcp.sh</code> is <strong>dry-run by default</strong> and
      prints each step before taking it. Nothing is created until you pass <code>--confirm</code>.</p>
    <pre><code>./scripts/deploy-abstract-gcp.sh --org &lt;org-id&gt; --project &lt;log-project&gt;
./scripts/deploy-abstract-gcp.sh --org &lt;org-id&gt; --project &lt;log-project&gt; --confirm</code></pre></div>
  {d}
</section>'''


def aws_panel(aid, name, tagline, blurb, f):
    return f'''<section class="panel" id="p-{aid}" hidden>
  <header class="phead">
    <p class="ptag">AWS</p><h2>{name}</h2>
    <p class="ptagline">{tagline}</p><p class="pblurb">{blurb}</p>
  </header>
  <div class="sub"><h4>Files</h4><div class="routes">
    {route("View template", AWS_REPO + f, "primary", f.split('/')[-1])}
    {route("Deployment guide", AWS_REPO + "docs/DEPLOYMENT.md", "file", "Four deploy methods")}
  </div></div>
  <div class="sub"><h4>Deploy</h4>
    <pre><code>aws cloudformation deploy \\
  --template-file {f} \\
  --stack-name abstract-&lt;source&gt; \\
  --capabilities CAPABILITY_NAMED_IAM \\
  --parameter-overrides AbstractPrincipalArn=&lt;arn&gt; ExternalId=&lt;id&gt;</code></pre>
    <p class="fine">Inventory the account first with <code>scripts/discover.sh</code>.</p></div>
</section>'''


def nav_item(pid, label, meta, cloud):
    return (f'<li><button class="nitem" data-p="{pid}" data-cloud="{cloud}" data-t="{label.lower()} {meta.lower()}">'
            f'<span class="nlabel">{label}</span><span class="nmeta">{meta}</span></button></li>')


az_nav = "".join(nav_item(t["id"], t["name"], SCOPES[t["scope"]][0], "azure") for t in AZURE)
gcp_nav = "".join(nav_item(g[0], g[1], g[0].split("-")[0], "gcp") for g in GCP)
aws_nav = "".join(nav_item(a[0], a[1], a[2], "aws") for a in AWS)
panels = ("".join(az_panel(t) for t in AZURE)
          + "".join(gcp_panel(*g) for g in GCP)
          + "".join(aws_panel(*a) for a in AWS))

HTML = f"""<meta charset="utf-8">
<title>Cloud Onboarding Console</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Barlow+Semi+Condensed:wght@500;600;700&family=Barlow:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap">
<style>
:root{{
 --bg:#060608;--bg-1:#0c0c11;--bg-2:#13131a;--bg-3:#1b1b24;
 --line:rgba(255,255,255,.085);--line-2:rgba(255,255,255,.045);--line-pink:rgba(255,33,107,.42);
 --ink:#ffffff;--ink-2:#c9c2cb;--ink-3:#8b8390;--ink-4:#5f5a66;
 --pink:#FF216B;--pink-2:#E8005D;--pink-3:#C2004C;
 --teal:#01e69d;--amber:#f5c61e;--blue:#2e9bf0;
 --disp:"Barlow Semi Condensed",-apple-system,system-ui,sans-serif;
 --body:"Barlow",-apple-system,system-ui,"Segoe UI",sans-serif;
 --mono:"JetBrains Mono",ui-monospace,"SF Mono",Menlo,Consolas,monospace;
 --r:14px;--r-sm:9px;--grad:linear-gradient(135deg,#FF216B 0%,#E8005D 55%,#C2004C 100%);
}}
*,*::before,*::after{{box-sizing:border-box}}
html{{scroll-behavior:smooth}}
body{{margin:0;background:var(--bg);color:var(--ink);font:400 15.5px/1.62 var(--body);
 -webkit-font-smoothing:antialiased}}
h1,h2,h3,h4{{font-family:var(--disp);margin:0;text-wrap:balance}}
code,pre{{font-family:var(--mono)}}
a{{color:inherit}}
:focus-visible{{outline:2px solid var(--pink);outline-offset:3px;border-radius:5px}}
.mono{{font-family:var(--mono);font-size:11.5px;letter-spacing:.17em;text-transform:uppercase}}

/* top bar */
.top{{position:sticky;top:0;z-index:40;background:rgba(6,6,8,.82);backdrop-filter:blur(16px);
 border-bottom:1px solid var(--line)}}
.top-in{{max-width:1320px;margin:0 auto;padding:0 26px;height:62px;display:flex;align-items:center;gap:22px}}
.wm{{display:flex;align-items:center;gap:11px;flex:0 0 auto}}
.wm svg{{width:26px;height:auto}}
.wm b{{font-family:var(--disp);font-weight:700;font-size:17px;letter-spacing:-.01em}}
.wm span{{color:var(--pink)}}
.wm i{{font-style:normal;color:var(--ink-4);margin:0 4px}}
.secnav{{display:flex;gap:4px;margin-left:14px;overflow-x:auto;scrollbar-width:none}}
.secnav::-webkit-scrollbar{{display:none}}
.snav{{appearance:none;background:none;border:0;cursor:pointer;color:var(--ink-3);
 font-family:var(--mono);font-size:11.5px;letter-spacing:.15em;text-transform:uppercase;
 padding:9px 12px;border-bottom:2px solid transparent;white-space:nowrap;transition:.15s}}
.snav:hover{{color:var(--ink-2)}}
.snav[aria-current="true"]{{color:var(--ink);border-bottom-color:var(--pink)}}
.snav em{{font-style:normal;color:var(--pink);margin-right:6px}}
.topq{{margin-left:auto;flex:0 1 250px;min-width:130px}}
.topq input{{width:100%;padding:8px 12px;border-radius:999px;border:1px solid var(--line);
 background:var(--bg-2);color:var(--ink);font:400 13px var(--body)}}
.topq input::placeholder{{color:var(--ink-4)}}

/* shell */
.shell{{max-width:1320px;margin:0 auto;padding:0 26px;display:grid;
 grid-template-columns:266px minmax(0,1fr);gap:34px;align-items:start}}
.rail{{position:sticky;top:62px;max-height:calc(100vh - 62px);overflow-y:auto;
 padding:26px 0 40px;scrollbar-width:thin}}
.railq{{display:none}}
.group{{margin-bottom:8px}}
.group>summary{{list-style:none;cursor:pointer;display:flex;align-items:center;gap:9px;
 padding:9px 11px;border-radius:var(--r-sm);font-family:var(--mono);font-size:11px;
 letter-spacing:.16em;text-transform:uppercase;color:var(--ink-3)}}
.group>summary::-webkit-details-marker{{display:none}}
.group>summary:hover{{background:var(--bg-2);color:var(--ink)}}
.chev{{margin-left:auto;font-size:9px;transition:transform .18s}}
.group[open] .chev{{transform:rotate(90deg)}}
.dot{{width:7px;height:7px;border-radius:50%;flex:0 0 auto}}
.group ul{{list-style:none;margin:2px 0 4px;padding:0}}
.nitem{{width:100%;text-align:left;border:0;background:none;cursor:pointer;color:var(--ink-3);
 padding:8px 12px 8px 26px;border-radius:var(--r-sm);display:flex;flex-direction:column;gap:1px;
 font:inherit;border-left:2px solid transparent;transition:.14s}}
.nitem:hover{{background:var(--bg-2);color:var(--ink-2)}}
.nitem[aria-current="true"]{{background:var(--bg-2);color:var(--ink);border-left-color:var(--pink)}}
.nlabel{{font-size:14px;font-weight:500;font-family:var(--body)}}
.nmeta{{font-family:var(--mono);font-size:10.5px;letter-spacing:.09em;color:var(--ink-4)}}

main{{padding:34px 0 110px;min-width:0}}
.panel[hidden]{{display:none}}

/* hero / panel head */
.phead{{position:relative;border:1px solid var(--line);border-radius:var(--r);overflow:hidden;
 background:radial-gradient(120% 150% at 88% -30%,rgba(255,33,107,.20),transparent 60%),var(--bg-1);
 padding:34px 34px 30px;margin-bottom:26px}}
.ptag{{color:var(--pink);margin:0 0 14px}}
.phead h2{{font-size:clamp(30px,4.4vw,46px);font-weight:700;letter-spacing:-.022em;line-height:1.02}}
.ptagline{{font-family:var(--disp);font-size:19.5px;font-weight:500;color:var(--ink-2);margin:9px 0 0}}
.pblurb{{margin:16px 0 0;color:var(--ink-2);max-width:66ch}}
.pwho{{margin:18px 0 0;display:inline-flex;align-items:center;gap:10px;font-size:14px;color:var(--ink-2);
 border:1px solid var(--line-pink);border-radius:999px;padding:6px 14px 6px 6px;background:rgba(255,33,107,.07)}}
.pwho b{{font-family:var(--mono);font-size:10px;letter-spacing:.14em;text-transform:uppercase;
 background:var(--grad);color:#fff;padding:5px 9px;border-radius:999px}}

.sub{{margin:0 0 30px}}
.sub>h4{{font-family:var(--mono);font-size:11px;letter-spacing:.17em;text-transform:uppercase;
 color:var(--ink-4);margin-bottom:13px;display:flex;align-items:center;gap:10px}}
.sub>h4::after{{content:"";flex:1;height:1px;background:var(--line-2)}}

/* deploy routes */
.routes{{display:grid;grid-template-columns:repeat(auto-fill,minmax(238px,1fr));gap:11px}}
.route{{text-decoration:none;border:1px solid var(--line);border-radius:var(--r);padding:15px 17px;
 background:var(--bg-1);display:flex;flex-direction:column;gap:4px;transition:.16s;position:relative}}
.route:hover{{border-color:var(--ink-4);transform:translateY(-2px);background:var(--bg-2)}}
.rlabel{{font-family:var(--disp);font-weight:600;font-size:16px;letter-spacing:.01em}}
.rnote{{font-size:12.5px;color:var(--ink-4);line-height:1.42}}
.route-primary{{border-color:var(--line-pink);
 background:linear-gradient(160deg,rgba(255,33,107,.16),rgba(255,33,107,.04) 62%),var(--bg-1);
 box-shadow:0 0 0 1px rgba(255,33,107,.10),0 18px 46px -22px rgba(255,33,107,.55)}}
.route-primary .rlabel{{color:#fff}}
.route-primary .rnote{{color:var(--ink-2)}}
.route-primary:hover{{border-color:var(--pink);box-shadow:0 0 0 1px rgba(255,33,107,.24),0 22px 56px -20px rgba(255,33,107,.7)}}
.route-primary::after{{content:"\\2192";position:absolute;right:15px;top:14px;color:var(--pink);font-size:15px}}

pre{{background:var(--bg-1);border:1px solid var(--line);border-radius:var(--r-sm);padding:15px;
 overflow-x:auto;font-size:12.5px;line-height:1.62;margin:11px 0;color:var(--ink-2)}}
pre code{{color:inherit}}
.fine{{font-size:13.5px;color:var(--ink-3);margin:13px 0 0;max-width:68ch}}
.fine.warn{{border-left:2px solid var(--amber);padding-left:13px;color:var(--ink-2)}}
.plist{{list-style:none;margin:11px 0 0;padding:0;display:flex;flex-wrap:wrap;gap:8px}}
.plist a{{text-decoration:none;border:1px solid var(--line);border-radius:999px;padding:7px 13px;
 background:var(--bg-1);font-family:var(--mono);font-size:11.5px;color:var(--ink-3)}}
.plist a:hover{{border-color:var(--pink);color:var(--ink)}}
.diagram{{width:100%;height:auto;border:1px solid var(--line);border-radius:var(--r);background:#fff}}

/* home */
.stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(132px,1fr));gap:11px;margin:26px 0 0}}
.stat{{border:1px solid var(--line);border-radius:var(--r);padding:16px 18px;background:var(--bg-1)}}
.stat b{{display:block;font-family:var(--disp);font-size:34px;font-weight:700;line-height:1;
 font-variant-numeric:tabular-nums}}
.stat span{{font-family:var(--mono);font-size:10.5px;letter-spacing:.13em;text-transform:uppercase;
 color:var(--ink-4)}}
.stat.hot b{{color:var(--pink)}}
.ladder{{list-style:none;margin:0;padding:0;display:grid;gap:9px}}
.rung{{display:grid;grid-template-columns:auto 1fr;gap:15px;padding:15px 18px;border:1px solid var(--line);
 border-radius:var(--r);background:var(--bg-1);margin-left:calc(var(--i)*22px);position:relative}}
.rung::before{{content:"";position:absolute;left:0;top:0;bottom:0;width:2px;border-radius:2px;
 background:var(--grad);opacity:calc(.3 + var(--i)*.23)}}
.rung b{{font-family:var(--mono);font-size:12px;width:25px;height:25px;display:grid;place-items:center;
 border-radius:7px;background:var(--bg-3);color:var(--pink);font-variant-numeric:tabular-nums}}
.rung h4{{font-size:17px;font-weight:600;color:var(--ink)}}
.rung p{{margin:3px 0 0;font-size:13.5px;color:var(--ink-3)}}

@media (max-width:980px){{
 .shell{{grid-template-columns:1fr;gap:0}}
 .rail{{position:static;max-height:none;padding:16px 0 6px;
   border-bottom:1px solid var(--line);margin-bottom:22px}}
 .railq{{display:block;margin-bottom:10px}}
 .railq input{{width:100%;padding:9px 13px;border-radius:999px;border:1px solid var(--line);
   background:var(--bg-2);color:var(--ink);font:400 13.5px var(--body)}}
 .topq{{display:none}}
 .secnav{{margin-left:6px}}
 .rung{{margin-left:0}}
 main{{padding-top:0}}
}}
@media (prefers-reduced-motion:reduce){{*{{transition:none!important;scroll-behavior:auto}}}}
</style>

<header class="top"><div class="top-in">
  <span class="wm">{ASSETS['mark']}<b>Cloud<span>Onboarding</span></b></span>
  <nav class="secnav">
    <button class="snav" data-g="home" aria-current="true"><em>00</em>Start</button>
    <button class="snav" data-g="azure"><em>01</em>Azure</button>
    <button class="snav" data-g="gcp"><em>02</em>Google Cloud</button>
    <button class="snav" data-g="aws"><em>03</em>AWS</button>
  </nav>
  <div class="topq"><input type="search" id="q" placeholder="Filter paths&hellip;" aria-label="Filter paths"></div>
</div></header>

<div class="shell">
  <aside class="rail">
    <div class="railq"><input type="search" id="q2" placeholder="Filter paths&hellip;" aria-label="Filter paths"></div>
    <details class="group" data-g="azure" open><summary><span class="dot" style="background:var(--blue)"></span>Azure<span class="chev">&#9654;</span></summary><ul>{az_nav}</ul></details>
    <details class="group" data-g="gcp" open><summary><span class="dot" style="background:var(--teal)"></span>Google Cloud<span class="chev">&#9654;</span></summary><ul>{gcp_nav}</ul></details>
    <details class="group" data-g="aws"><summary><span class="dot" style="background:var(--amber)"></span>AWS<span class="chev">&#9654;</span></summary><ul>{aws_nav}</ul></details>
  </aside>

  <main>
    <section class="panel" id="p-home">
      <div class="phead">
        <p class="ptag mono">Abstract Security &middot; Field Engineering</p>
        <h2>Every path into Abstract.</h2>
        <p class="ptagline">Pick a cloud on the left. Deploy in one click.</p>
        <p class="pblurb">Templates are commodity. What decides an onboarding is knowing which question
          to ask before anyone opens a console &mdash; and which person holds the answer.</p>
        <div class="stats">
          <div class="stat hot"><b>6</b><span>Branded wizards</span></div>
          <div class="stat"><b>10</b><span>Azure templates</span></div>
          <div class="stat"><b>12</b><span>GCP deployments</span></div>
          <div class="stat"><b>7</b><span>AWS templates</span></div>
        </div>
      </div>
      <div class="sub"><h4>Choose the scope first</h4>
        <ol class="ladder">
          <li class="rung" style="--i:0"><b>1</b><div><h4>Resource group</h4><p>Contributor on one resource group. The hub itself lives here &mdash; narrowest rights, quickest yes.</p></div></li>
          <li class="rung" style="--i:1"><b>2</b><div><h4>Subscription</h4><p>Owner or Contributor on that subscription. Right for a pilot, wrong for an estate.</p></div></li>
          <li class="rung" style="--i:2"><b>3</b><div><h4>Management group</h4><p>Resource Policy Contributor at the MG. Current <em>and future</em> subscriptions &mdash; and it self-heals a deleted setting.</p></div></li>
          <li class="rung" style="--i:3"><b>4</b><div><h4>Tenant</h4><p>Global Administrator. Held by very few people &mdash; confirm who <em>before</em> the call. This is where Azure onboardings stall.</p></div></li>
        </ol>
      </div>
      <div class="sub"><h4>What you get on every path</h4>
        <div class="routes">
          <span class="route"><span class="rlabel">Branded wizard</span><span class="rnote">Six Azure templates open the Abstract multi-step portal wizard, not the generated pane</span></span>
          <span class="route"><span class="rlabel">Raw ARM &amp; Bicep</span><span class="rnote">Download or review the source before anything runs</span></span>
          <span class="route"><span class="rlabel">Parameter files</span><span class="rnote">Pre-built sets &mdash; recommended, safe-mode, private-only, hybrid</span></span>
          <span class="route"><span class="rlabel">Cloud Shell</span><span class="rnote">No local tooling. Already signed in, on both clouds</span></span>
        </div>
      </div>
    </section>
    {panels}
  </main>
</div>

<script>
(function(){{
  var items=[].slice.call(document.querySelectorAll('.nitem'));
  var panels=[].slice.call(document.querySelectorAll('.panel'));
  var snavs=[].slice.call(document.querySelectorAll('.snav'));
  var groups=[].slice.call(document.querySelectorAll('.group'));
  var qs=[document.getElementById('q'),document.getElementById('q2')].filter(Boolean);

  function cloudOf(id){{
    var n=items.filter(function(x){{return x.dataset.p===id;}})[0];
    return n?n.dataset.cloud:'home';
  }}
  function show(id){{
    panels.forEach(function(p){{p.hidden=p.id!=='p-'+id;}});
    items.forEach(function(n){{n.setAttribute('aria-current',String(n.dataset.p===id));}});
    var c=cloudOf(id);
    snavs.forEach(function(s){{s.setAttribute('aria-current',String(s.dataset.g===c));}});
    groups.forEach(function(g){{if(g.dataset.g===c) g.open=true;}});
    window.scrollTo({{top:0,behavior:'auto'}});
    if(history.replaceState) history.replaceState(null,'','#'+id);
  }}
  items.forEach(function(n){{n.addEventListener('click',function(){{show(n.dataset.p);}});}});
  snavs.forEach(function(s){{s.addEventListener('click',function(){{
    var g=s.dataset.g;
    if(g==='home'){{show('home');return;}}
    groups.forEach(function(x){{x.open = x.dataset.g===g;}});
    var first=items.filter(function(n){{return n.dataset.cloud===g;}})[0];
    if(first) show(first.dataset.p);
  }});}});

  function filter(v){{
    var t=(v||'').trim().toLowerCase();
    qs.forEach(function(el){{if(el.value!==v) el.value=v;}});
    items.forEach(function(n){{
      n.parentNode.style.display=(!t||n.dataset.t.indexOf(t)!==-1)?'':'none';
    }});
    groups.forEach(function(g){{
      var any=[].slice.call(g.querySelectorAll('li')).some(function(li){{return li.style.display!=='none';}});
      g.style.display=any?'':'none';
      if(t&&any) g.open=true;
    }});
  }}
  qs.forEach(function(el){{el.addEventListener('input',function(){{filter(el.value);}});}});

  // On a narrow viewport the rail sits above the content, so twelve open items push
  // the panel off-screen and the page reads as empty. Start collapsed there.
  if (window.matchMedia('(max-width:980px)').matches) {{
    groups.forEach(function(g){{ g.open = false; }});
  }}

  var h=(location.hash||'').replace('#','');
  show(h&&document.getElementById('p-'+h)?h:'home');
}})();
</script>
"""

dist = ROOT / "dist"
dist.mkdir(exist_ok=True)
target = dist / "cloud-onboarding.html"
target.write_text(ent(HTML))
print(f"  wrote {target}  ({target.stat().st_size/1024/1024:.2f} MB)")
