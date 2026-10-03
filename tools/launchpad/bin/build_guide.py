#!/usr/bin/env python3
"""Assemble the illustrated user guide from the captured screenshots.

    python3 bin/capture_screenshots.py     # first — produces dist/guide/shots/*.png
    python3 bin/build_guide.py             # then  — writes the HTML and the PDF

The screenshots are embedded as data: URIs so the HTML is one self-contained file that
survives being emailed, and the PDF is rendered from that same HTML by headless Chrome —
so the document and the printable version can never disagree.

Design: the guide is the DARK brand surface — #060608 canvas, Barlow, the pink system —
matching the app it documents. The root element's background paints the whole printed
sheet (margins included), so the pages are dark edge to edge. Screenshots are captured
at a fixed 1200x1500 window and mostly empty below the fold; they are bottom-trimmed
here (threshold against the app's own background) so figures take the space of their
content, not their viewport.

The reference appendix is GENERATED from launchpad.py's own catalog and family tables,
so it cannot drift from what the app actually offers.

Every value shown is invented. Tenant "Northwind Trading", AWS account 123456789012,
bucket northwind-security-logs. Nothing here belongs to a real customer.
"""
import base64
import io
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
GUIDE = HERE / "dist" / "guide"
SHOTS = GUIDE / "shots"
CHROME = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
          "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")

sys.path.insert(0, str(HERE))
import launchpad as L  # noqa: E402  — the catalog the appendix is generated from

try:
    from PIL import Image, ImageChops
except ImportError:
    Image = None


def _trimmed_png(p):
    """Bottom-trim a screenshot to its content.

    The capture window is 1200x1500; most screens end well above the fold, leaving a
    tall empty run of the app's #060608 background, with the fixed footer bar pinned
    to the very bottom. Both are dropped: scan above the footer strip for the last
    row that differs from the background, keep a small breath of padding.
    """
    raw = p.read_bytes()
    if Image is None:
        return raw
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    w, h = im.size
    body = im.crop((0, 0, w, max(1, h - 116)))          # drop the fixed footer strip
    diff = ImageChops.difference(body, Image.new("RGB", body.size, (6, 6, 8)))
    bbox = diff.convert("L").point(lambda v: 255 if v > 12 else 0).getbbox()
    bottom = (bbox[3] + 44) if bbox else h
    if bottom < h - 60:
        im = im.crop((0, 0, w, bottom))
    out = io.BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue()


def img(stem, caption):
    p = SHOTS / f"{stem}.png"
    if not p.exists():
        return f'<div class="missing">screenshot {stem}.png not captured</div>'
    b64 = base64.b64encode(_trimmed_png(p)).decode()
    return (f'<figure><img src="data:image/png;base64,{b64}" alt="{caption}">'
            f'<figcaption>{caption}</figcaption></figure>')


def logo():
    p = HERE / "static/assets/abstract-logo-white.svg"
    return ("data:image/svg+xml;base64,"
            + base64.b64encode(p.read_bytes()).decode()) if p.exists() else ""


CSS = """
@page { size: A4; margin: 0; }
:root{ --bg:#060608; --s1:#0C0C11; --s2:#111118; --s3:#17171F;
       --border:rgba(255,255,255,.10); --border2:rgba(255,255,255,.18);
       --ink:#FFFFFF; --ink2:rgba(255,255,255,.76); --ink3:rgba(255,255,255,.48);
       --brand:#FF216B; --mid:#E8005D; --deep:#C2004C;
       --teal:#01e69d; --amber:#f5c61e; --blue:#2e9bf0;
       --tint-pink:rgba(255,33,107,.09); --tint-teal:rgba(1,230,157,.08);
       --tint-amber:rgba(245,198,30,.08); }
*{box-sizing:border-box;-webkit-print-color-adjust:exact;print-color-adjust:exact}
html{background:var(--bg)}   /* the root background paints the whole sheet, margins included */
body{margin:0;padding:11mm 13mm 12mm;color:var(--ink2);background:var(--bg);
     font:10pt/1.5 Barlow,-apple-system,"Segoe UI",sans-serif}
.mono{font-family:"JetBrains Mono",ui-monospace,Menlo,monospace;font-size:.92em}
.page{max-width:186mm;margin:0 auto}

/* ── cover ─────────────────────────────────────────────────────────── */
.cover{padding:6mm 0 7mm;border-bottom:1px solid var(--border);position:relative;margin-bottom:7mm}
.cover::after{content:"";position:absolute;left:0;bottom:-1px;width:64px;height:2px;
  background:linear-gradient(90deg,var(--brand),var(--deep))}
.cover .row{display:flex;align-items:center;gap:12px;margin-bottom:9mm}
.cover img{height:22px}
.chip{font-size:7.5pt;letter-spacing:.8px;text-transform:uppercase;color:var(--brand);
      border:1px solid var(--brand);border-radius:99px;padding:2px 10px;margin-left:auto}
h1{font:600 26pt/1.1 "Barlow Semi Condensed",Barlow,sans-serif;text-transform:uppercase;
   letter-spacing:.02em;color:var(--ink);margin:0 0 4px}
.lede{color:var(--ink3);margin:0;font-size:11pt;max-width:150mm}

/* ── structure ─────────────────────────────────────────────────────── */
h2{font:600 13pt/1.25 "Barlow Semi Condensed",Barlow,sans-serif;text-transform:uppercase;
   letter-spacing:.04em;color:var(--ink);margin:9mm 0 3mm;display:flex;align-items:center;
   gap:9px;break-after:avoid;padding-top:3mm;border-top:1px solid var(--border)}
h2:first-of-type{border-top:0;padding-top:0}
h3{font-size:10.5pt;margin:5mm 0 2mm;font-weight:600;color:var(--ink);break-after:avoid}
.n{display:inline-flex;align-items:center;justify-content:center;width:21px;height:21px;
   border-radius:50%;background:var(--brand);color:#fff;font:600 9.5pt Barlow;flex:0 0 21px}
.who{margin-left:auto;font:500 7pt Barlow;letter-spacing:.6px;text-transform:uppercase;
     color:var(--ink3);border:1px solid var(--border2);border-radius:99px;padding:1px 8px}
.who.aws{color:var(--amber);border-color:rgba(245,198,30,.4);background:var(--tint-amber)}
p{margin:0 0 6px}
ul,ol{margin:0 0 6px;padding-left:16px} li{margin-bottom:2.5px}
b{color:var(--ink)}

/* ── figures: trimmed, framed, never split ─────────────────────────── */
figure{margin:9px 0 12px;break-inside:avoid;padding-top:2mm}
figure img{max-width:100%;max-height:118mm;width:auto;margin:0 auto;
           border:1px solid var(--border2);border-radius:8px;display:block;
           background:var(--bg)}
figcaption{font-size:8pt;color:var(--ink3);margin-top:4px}

pre{background:var(--s2);border:1px solid var(--border);border-radius:6px;color:var(--ink2);
    padding:7px 10px;font-size:8pt;line-height:1.45;margin:6px 0;
    white-space:pre-wrap;word-break:break-word;break-inside:avoid;
    font-family:"JetBrains Mono",ui-monospace,Menlo,monospace}
.box{border-left:3px solid var(--border2);background:var(--s1);border-radius:0 7px 7px 0;
     padding:7px 11px;margin:7px 0;color:var(--ink2);font-size:9.5pt;break-inside:avoid}
.box b{color:var(--ink)}
.box.warn{border-color:var(--amber);background:var(--tint-amber)}
.box.bad{border-color:var(--brand);background:var(--tint-pink)}
.box.good{border-color:var(--teal);background:var(--tint-teal)}

table{width:100%;border-collapse:collapse;margin:7px 0 10px;font-size:9pt;break-inside:avoid}
th,td{text-align:left;padding:4.5px 7px;border-bottom:1px solid var(--border);vertical-align:top}
th{font-size:7.5pt;letter-spacing:.5px;text-transform:uppercase;color:var(--ink3);font-weight:600}
td b{color:var(--ink)}
tr{break-inside:avoid}
table.wide{font-size:8.5pt}

.toc{background:var(--s1);border:1px solid var(--border);border-radius:8px;padding:10px 14px;
     font-size:9.5pt;margin-bottom:5mm}
.toc b{color:var(--ink)}
.toc ol{columns:2;column-gap:22px;margin:4px 0 0;padding-left:16px}
.appendix{break-before:page}
.famhead{color:var(--ink);font-weight:600}
.famnote{color:var(--ink3);font-size:8.5pt}
.foot{margin-top:9mm;padding-top:4mm;border-top:1px solid var(--border);
      color:var(--ink3);font-size:8pt}
.missing{border:1px dashed var(--brand);color:var(--brand);padding:8px;border-radius:6px}
"""

# Concise, grounded notes per integration id (fallback: none). Kept beside the catalog
# rather than in it so the app payload stays lean.
SOURCE_NOTES = {
    "default.aws_s3_sqs_source.1_2_0": "The generic S3 collector — any feed that writes objects to a bucket. Needs a dataformat (json / nd / parquet / conj) and, when events are wrapped in a key, json_key.",
    "default.cloudtrail.1_0_7": "AWS API audit trail. Managed parser resolves SAML-federated logins to the human, not the assumed role.",
    "default.guardduty.1_0_3": "AWS threat-detection findings, exported to S3.",
    "default.vpc_flow.1_1_0": "VPC and Transit Gateway network flow logs.",
    "default.aws_alb.1_0_2": "Application / Classic Load Balancer access logs.",
    "default.awsroute53.1_0_2": "DNS resolver query logs.",
    "default.aws_waf.1_0_3": "Web application firewall traffic logs.",
    "default.aws_security_lake_ocsf_s3_source_waf.1_0_4": "WAF logs via Amazon Security Lake (OCSF-normalised export).",
    "default.aws_cloudfront.1_0_1": "CDN access logs.",
    "default.aws_s3_access.1_0_1": "S3 server-access logs — who read or wrote which object.",
    "default.anetac_s3.0_0_1": "Anetac identity-security events exported to S3.",
    "default.akamai_datastream_2_s3.0_0_1": "Akamai edge delivery logs via DataStream 2.",
    "default.beyondtrust_s3.0_0_1": "BeyondTrust privileged-access events exported to S3.",
    "default.circleci.0_0_1": "CircleCI audit / job events exported to S3.",
    "default.crowdstrike_fdr.1_0_15": "CrowdStrike Falcon Data Replicator — full endpoint telemetry stream.",
    "default.databricks_s3.1_0_1": "Databricks workspace audit logs delivered to S3.",
    "default.github_s3.0_0_1": "GitHub enterprise audit-log exports.",
    "default.illumio_s3.1_0_2": "Illumio segmentation / traffic events exported to S3.",
    "default.netskope_log_streaming_s3.0_0_1": "Netskope SSE alerts and events via Log Streaming to S3.",
    "default.netskope_log_streaming_webtx_s3.0_0_1": "Netskope web-transaction (webtx) stream via Log Streaming.",
    "default.tableau_s3.1_0_1": "Tableau activity and audit logs exported to S3.",
    "default.s3.1_0_1": "Plain bucket polling — for feeds that write objects but cannot emit notifications.",
    "default.devo_s3.1_0_1": "Devo log archives polled from the bucket.",
    "default.aws_sqs_source.0_0_2": "Any existing queue — including one an SNS topic already feeds.",
    "default.aws_kinesis.1_0_1": "Records read straight off a Kinesis data stream.",
    "default.cloudwatch_logs.1_0_2": "Any CloudWatch Logs log group, pulled via the API.",
    "default.aws_bedrock.0_0_2": "Amazon Bedrock model-invocation logs from their log group.",
    "default.cloudwatch_metrics.1_0_1": "Account-wide metric statistics — baselines and utilisation detections.",
}


def _catalog_by_family():
    fams = {}
    for c in L.CATALOG:
        fams.setdefault(c["family"], []).append(c)
    return fams


FAMILY_BLURBS = {
    "s3_sqs_role": ("S3 objects announced on an SQS queue",
                    "The workhorse. The feed writes objects into a bucket; S3 announces each new "
                    "object on an SQS queue; Abstract assumes the role, reads the announcement and "
                    "fetches the object. One configuration per queue, always."),
    "s3_export_role": ("S3 bucket, no queue",
                       "Abstract lists and polls the bucket directly on the poll interval. For "
                       "feeds that cannot emit notifications."),
    "sqs_role": ("SQS queue as the source",
                 "The messages on the queue are themselves the events — no bucket involved."),
    "kinesis_role": ("Kinesis stream",
                     "Reads records straight off a Kinesis data stream."),
    "cloudwatch_logs_api_role": ("CloudWatch Logs",
                                 "Pulls a log group's events via the CloudWatch Logs API."),
    "cloudwatch_metrics_api_role": ("CloudWatch Metrics",
                                    "Account-wide metric statistics via the CloudWatch API."),
}


def appendix():
    fams = _catalog_by_family()
    parts = ['<h2 class="appendix">Reference · every source, template and option</h2>',
             '<p class="lede" style="font-size:9.5pt;margin-bottom:4mm">Generated from the same '
             'catalog the app ships, so this list and the app cannot disagree. '
             f'{len(L.CATALOG)} integrations across {len(fams)} IAM role families.</p>']

    # ── sources by family ──────────────────────────────────────────────
    order = ["s3_sqs_role", "s3_export_role", "sqs_role", "kinesis_role",
             "cloudwatch_logs_api_role", "cloudwatch_metrics_api_role"]
    for fam in order:
        items = fams.get(fam, [])
        if not items:
            continue
        title, blurb = FAMILY_BLURBS.get(fam, (fam, ""))
        parts.append(f'<h3>{title} <span class="mono" style="color:var(--ink3);'
                     f'font-weight:400"> · {fam} · {len(items)} source'
                     f'{"s" if len(items) != 1 else ""}</span></h3>')
        parts.append(f'<p class="famnote">{blurb}</p>')
        rows = "".join(
            f"<tr><td class='famhead'>{c['label']}</td>"
            f"<td class='mono'>{c['integrationId']}</td>"
            f"<td>{SOURCE_NOTES.get(c['integrationId'], '')}</td></tr>"
            for c in items)
        parts.append(f'<table class="wide"><tr><th>Source</th><th>Integration id</th>'
                     f'<th>Notes</th></tr>{rows}</table>')

    # ── templates ──────────────────────────────────────────────────────
    parts += ['<h3>Template scopes — three cuts of the same onboarding</h3>',
              "<table><tr><th>Scope</th><th>Creates</th><th>Use when</th></tr>"
              "<tr><td><b>Combined</b></td><td>Queue, queue policy, dead-letter queue, alarm, "
              "IAM role — plus the SNS topic if fan-out was chosen</td>"
              "<td>One person owns both halves</td></tr>"
              "<tr><td><b>Infrastructure only</b></td><td>The same data plane, no role</td>"
              "<td>A platform team owns the queue but not IAM</td></tr>"
              "<tr><td><b>IAM role only</b></td><td>The role and its least-privilege policy</td>"
              "<td>The bucket and queue already exist</td></tr></table>",

              '<h3>Event routing</h3>',
              "<table><tr><th>Mode</th><th>Path</th><th>Take it when</th></tr>"
              "<tr><td><b>Direct</b></td><td class='mono'>S3 → SQS</td>"
              "<td>You own the bucket's notification. Simplest, fewest moving parts. The only "
              "mode the CLI script supports.</td></tr>"
              "<tr><td><b>SNS fan-out</b></td><td class='mono'>S3 → SNS → SQS</td>"
              "<td>Another team owns the notification, or a second consumer needs the same "
              "events. A bucket has ONE notification document; a topic is how several "
              "consumers share it. Subscriptions must keep RawMessageDelivery=true.</td></tr>"
              "<tr><td><b>EventBridge</b></td><td class='mono'>S3 → EventBridge → SQS</td>"
              "<td>Rule-based routing for a growing source list (multi-source templates, full "
              "app). Enabling it is bucket-wide and sends ALL event types to the bus.</td></tr>"
              "</table>",

              '<h3>Options</h3>',
              "<table class='wide'><tr><th>Option</th><th>What it does</th></tr>"
              "<tr><td><b>Bucket — existing / create</b></td><td>An existing bucket needs the "
              "notification attached separately (step 6); a created bucket gets it in the "
              "stack and step 6 disappears.</td></tr>"
              "<tr><td><b>Key prefix / suffix</b></td><td>Scopes both the notification and the "
              "role's read grant. Prefixes are string matches, not paths: "
              "<span class='mono'>AWSLogs</span> also matches "
              "<span class='mono'>AWSLogs-secret/</span>, so folders are normalised to a "
              "trailing <span class='mono'>/</span> and a deliberate fragment is written "
              "<span class='mono'>AWSLogs*</span>.</td></tr>"
              "<tr><td><b>Role — create / reuse</b></td><td>Reuse attaches permissions to a "
              "role your organisation minted — but CloudFormation cannot edit that role's "
              "trust policy; the template prints the exact statement to add by hand.</td></tr>"
              "<tr><td><b>Existing SNS topic</b></td><td>Fan-out can subscribe the new queue to "
              "a topic another team already publishes, instead of creating one.</td></tr>"
              "<tr><td><b>dataformat</b></td><td class='mono'>json · nd · parquet · conj</td></tr>"
              "<tr><td></td><td>Generic S3 source only. How the objects are parsed — whole-file "
              "JSON, newline-delimited, Parquet, or concatenated JSON. There is <b>no csv</b>: "
              "convert to NDJSON upstream and use nd.</td></tr>"
              "<tr><td><b>json_key</b></td><td>Generic S3 source only — dot-path to the records "
              "array when objects wrap their events in a key "
              "(e.g. <span class='mono'>Records</span>).</td></tr>"
              "<tr><td><b>Poll interval</b></td><td>Seconds between collector runs. 300 is the "
              "usual starting point.</td></tr>"
              "<tr><td><b>Store raw / parsed event</b></td><td>Raw keeps the original payload "
              "(usually on — it is what re-parsing and forensics need); parsed keeps the "
              "normalised copy too (off by default; it multiplies storage).</td></tr>"
              "<tr><td><b>Dead-letter queue + alarm</b></td><td>On templates that create the "
              "queue: a poison object that loops forever is parked on the DLQ after 5 "
              "receives, and the alarm fires on the DLQ — the main queue staying busy is "
              "normal.</td></tr>"
              "<tr><td><b>Customer-managed KMS key</b></td><td>Two grants, and only one is "
              "IAM: the role needs <span class='mono'>kms:Decrypt</span> (loud failure "
              "without), and the producer service needs "
              "<span class='mono'>kms:GenerateDataKey*</span> in the <b>key policy</b> — that "
              "failure is silent, before the queue, invisible to the DLQ.</td></tr>"
              "</table>"]
    return parts


def build():
    parts = [f"<title>Abstract AWS Launchpad — illustrated user guide</title>",
             f"<style>{CSS}</style>", '<div class="page">',

             '<div class="cover">'
             f'<div class="row"><img src="{logo()}" alt="Abstract Security">'
             '<span class="chip">AWS Launchpad · Illustrated Guide</span></div>'
             "<h1>Getting an AWS log source<br>into Abstract</h1>"
             '<p class="lede">Every screen you will see, in the order you will see it. '
             'Eight steps; only steps 3–6 need AWS access. The screenshots are of the '
             'real application — the values in them are invented.</p></div>',

             '<div class="toc"><b>What is in here</b><ol>'
             "<li>Install and run</li><li>Connect to Abstract</li>"
             "<li>Get the two values AWS needs</li><li>Choose the integration</li>"
             "<li>Configure it</li><li>Get the templates</li>"
             "<li>Attach the bucket notification</li><li>Send the values back</li>"
             "<li>Create the integration</li><li>When no data arrives</li>"
             "<li>What can go wrong</li>"
             "<li>Reference — every source, template and option</li></ol></div>",

             '<div class="box"><b>Before you start.</b> You need an Abstract API key, and '
             'someone needs rights to deploy CloudFormation and edit an S3 bucket\'s '
             'notification settings in the AWS account holding the logs. Those can be two '
             'different people — the guide says which steps belong to whom.</div>',

             '<div class="box good"><b>The example used throughout.</b> Tenant '
             '<span class="mono">Northwind Trading</span>, onboarding CloudTrail from an '
             'existing bucket <span class="mono">northwind-security-logs</span>. Every '
             'account id, ARN and External ID shown is fabricated for the guide.</div>',
             ]

    # ── Install ────────────────────────────────────────────────────────────
    parts += ['<h2><span class="n">0</span>Install and run</h2>',
              "<h3>Windows — nothing to install</h3>",
              "<ol>"
              "<li>Right-click the ZIP you were sent, choose <b>Properties</b>, tick "
              "<b>Unblock</b>, click OK. This clears Windows' download mark for "
              "everything inside and saves you a warning later.</li>"
              "<li>Extract the whole ZIP somewhere you can write — Desktop or Documents. "
              "Keep the folders together.</li>"
              "<li>Double-click <b>Start Launchpad</b>.</li></ol>",
              '<div class="box"><b>Python is not required.</b> The package carries the '
              'official python.org runtime in its <span class="mono">runtime</span> '
              'folder. Nothing is installed, nothing is written to the registry, and '
              'nothing outside the extracted folder is touched. Because the program that '
              'runs is python.org\'s own signed <span class="mono">python.exe</span>, '
              'there is no "unknown publisher" warning to click through.</div>',
              "<h3>macOS or Linux</h3>",
              "<pre>python3 abstract-launchpad.pyz --light</pre>",
              '<p>A browser tab opens at <span class="mono">http://127.0.0.1:8321</span>. '
              'A console window stays open alongside it — leave it while you work; '
              'closing it stops the app.</p>',
              '<div class="box"><b>Your API key never leaves the tab.</b> It is not '
              'written to disk, not logged, and sent nowhere except your own Abstract '
              'tenant. The app answers only on 127.0.0.1 and refuses any other hostname. '
              'Close the tab and the key is gone.</div>']

    # ── Step 1 ─────────────────────────────────────────────────────────────
    parts += ['<h2><span class="n">1</span>Connect to Abstract'
              '<span class="who">You</span></h2>',
              "<p>Choose the environment, paste your API key, press <b>Connect</b>. The "
              "vendor account id is optional — leave it blank to use the tenant the key "
              "itself belongs to.</p>",
              img("01-connect", "Step 1 as it appears before connecting."),
              "<p>Once connected, the step turns green and names the tenant. <b>Check it "
              "is the right one before going further</b> — everything that follows acts "
              "on this tenant.</p>"]

    # ── Step 2 ─────────────────────────────────────────────────────────────
    parts += ['<h2><span class="n">2</span>Get the two values AWS needs'
              '<span class="who">You</span></h2>',
              "<p>Press <b>Fetch the account</b>. Two values come back, and they are all "
              "the AWS side needs from you.</p>",
              img("02-values", "Steps 1 and 2 complete. Both values are editable — paste "
                               "an existing External ID here if a role is already deployed."),
              "<table><tr><th>Value</th><th>What it is</th></tr>"
              "<tr><td class='mono'>AbstractAWSAccountId</td><td>The AWS account Abstract "
              "assumes your role <i>from</i>. It is <b>per-tenant</b> — never a constant, "
              "and never the same as another customer's.</td></tr>"
              "<tr><td class='mono'>ExternalId</td><td>A UUID tying your role to your "
              "tenant. <b>Not a secret</b>: it is meant to be visible in templates, stack "
              "outputs and exports so both sides can confirm they match.</td></tr></table>",
              '<div class="box bad"><b>Do not change the External ID once a role is '
              'deployed with it.</b> A new value makes that role unassumable, and the '
              'failure message does not mention the External ID — you will spend an hour '
              'looking in the wrong place. Mint it once, then leave it alone.</div>',
              "<p>Both values are baked into every template the app generates, so nobody "
              "retypes them. Use <b>Copy both</b> or <b>Download</b> to hand them over.</p>"]

    # ── Step 3 ─────────────────────────────────────────────────────────────
    parts += ['<h2><span class="n">3</span>Choose the integration'
              '<span class="who aws">AWS</span></h2>',
              "<p>Pick the actual source — CloudTrail, VPC Flow Logs, GuardDuty, Route 53, "
              "ALB/ELB, CloudWatch Logs, Kinesis, and the rest. The list ships with the "
              "app, synced from Abstract's AWS integration catalog — "
              f"{len(L.CATALOG)} integrations across six IAM role families; the full list "
              "is in the reference at the back.</p>",
              img("03-integration", "The integration id and role family appear once you "
                                    "choose, so you can confirm the right one."),
              '<div class="box warn"><b>This is not cosmetic.</b> Most of the '
              f'{len(L.CATALOG)} integrations share one IAM role family, so the templates '
              'look alike — but each has its own parser and its own required fields. '
              'Choosing the wrong one produces a configuration that collects data and then '
              'fails to parse it, which looks like success until somebody searches for a '
              'field that was never populated.</div>']

    # ── Step 4 ─────────────────────────────────────────────────────────────
    parts += ['<h2><span class="n">4</span>Configure it'
              '<span class="who aws">AWS</span></h2>',
              "<p>Fill in the region and whatever the chosen source needs — bucket, key "
              "prefix, queue ARN. Then three choices that shape the templates.</p>",
              img("04-configure", "Configuration for CloudTrail from an existing bucket, "
                                  "direct routing, creating a new role."),
              "<table><tr><th>Choice</th><th>Take it when</th></tr>"
              "<tr><td><b>The bucket</b> — already exists</td><td>Normal. CloudFormation "
              "cannot attach a notification to a bucket it does not manage, so step 6 "
              "handles that separately.</td></tr>"
              "<tr><td><b>The bucket</b> — create it</td><td>Nothing exists yet. The stack "
              "creates the bucket and attaches the notification itself, and step 6 "
              "disappears.</td></tr>"
              "<tr><td><b>Routing</b> — S3 → SQS direct</td><td>You own the bucket's "
              "notification. Simplest, fewest moving parts.</td></tr>"
              "<tr><td><b>Routing</b> — S3 → SNS → SQS</td><td>Another team owns the "
              "notification, or a second consumer needs the same events. A bucket has only "
              "ONE notification configuration; a topic is how several consumers share "
              "it.</td></tr>"
              "<tr><td><b>Role</b> — create new</td><td>Normal. A role is created with a "
              "least-privilege policy scoped to the resources above.</td></tr>"
              "<tr><td><b>Role</b> — use existing</td><td>Your organisation mints roles "
              "centrally. The template attaches permissions to the role you name.</td></tr>"
              "</table>",
              img("05-sns-and-existing-role",
                  "The same step with SNS fan-out and an existing role. Both warnings are "
                  "shown at the point the choice is made, not buried in a document."),
              '<div class="box bad"><b>Reusing a role has one trap.</b> CloudFormation can '
              'attach permissions to a role it did not create, but it <b>cannot edit that '
              'role\'s trust policy</b>. The template prints the exact statement to add. '
              'Until someone adds it, the role has the right permissions and Abstract still '
              'cannot assume it.</div>',
              '<div class="box"><b>Prefixes are string matches, not paths.</b> '
              '<span class="mono">AWSLogs</span> also grants '
              '<span class="mono">AWSLogs-secret/</span>. The app normalises a '
              'folder-looking prefix to <span class="mono">AWSLogs/</span> and tells you it '
              'did. Write <span class="mono">AWSLogs*</span> if you genuinely mean the '
              'wider match.</div>']

    # ── Step 5 ─────────────────────────────────────────────────────────────
    parts += ['<h2><span class="n">5</span>Get the templates'
              '<span class="who aws">AWS</span></h2>',
              "<p>Three cuts of the same onboarding. Take whichever matches who owns "
              "what.</p>",
              img("06-templates", "The three templates, each stating what it creates and "
                                  "what it outputs."),
              "<table><tr><th>Template</th><th>Creates</th><th>Use when</th></tr>"
              "<tr><td><b>Combined</b></td><td>Queue, queue policy, dead-letter queue, "
              "alarm, IAM role — and the SNS topic if you chose fan-out</td>"
              "<td>One person owns both halves</td></tr>"
              "<tr><td><b>Infrastructure only</b></td><td>The same data plane, "
              "<b>no role</b></td><td>A platform team owns the queue but not IAM</td></tr>"
              "<tr><td><b>IAM role only</b></td><td>The role and its policy</td>"
              "<td>The bucket and queue already exist</td></tr></table>",
              '<div class="box warn"><b>If you take the two separate templates, deploy '
              'infrastructure first.</b> The role\'s policy names the queue that stack '
              'creates. The other way round, the role is scoped to something that does not '
              'exist yet.</div>',
              img("07-templates-ready", "After Generate: download or copy, with the exact "
                                        "command to deploy it."),
              "<pre>aws cloudformation deploy --template-file &lt;file&gt; \\\n"
              "  --stack-name abstract-onboarding --capabilities CAPABILITY_NAMED_IAM</pre>",
              '<div class="box good"><b>Every value is a CloudFormation parameter, '
              'pre-filled.</b> The console shows editable text fields — the Abstract '
              'account, External ID, bucket, prefix, queue ARN, plus the queue name, '
              'visibility timeout, retention, long-poll wait and DLQ threshold. Names and '
              'options can still be changed at deploy time without editing YAML.</div>']

    # ── Step 6 ─────────────────────────────────────────────────────────────
    parts += ['<h2><span class="n">6</span>Attach the bucket notification'
              '<span class="who aws">AWS</span></h2>',
              "<p>Only when the bucket already existed. CloudFormation cannot modify the "
              "notification configuration of a bucket it does not manage, so this is a "
              "separate action.</p>",
              '<div class="box bad"><b>This is the step that quietly breaks other '
              'teams.</b> <span class="mono">PutBucketNotificationConfiguration</span> '
              '<b>replaces the bucket\'s entire notification document</b> — there is no '
              'add-one-rule API. Write yours without reading the existing one first and '
              'every other rule on that bucket is deleted. Nothing errors: your feed works, '
              'and somebody else\'s Lambda or queue silently stops.</div>',
              img("08-notification", "Three ways to do it. The script is the safe default "
                                     "because it read-merge-writes."),
              "<ol><li><b>Run the generated script.</b> It reads the existing "
              "configuration, merges your rule in, checks for an overlap and writes it "
              "back. It cannot wipe anyone's rules.</li>"
              "<li><b>Use the S3 console.</b> Properties → Event notifications → Create "
              "event notification. The console adds a rule rather than replacing the "
              "document, so it is safe if you are unsure.</li>"
              "<li><b>By hand.</b> Read, merge, write — in that order.</li></ol>",
              img("09-notification-cli", "The by-hand commands, with your values already "
                                         "filled in."),
              '<div class="box warn"><b>Overlap rejects the whole document.</b> S3\'s real '
              'rule is that a conflict needs <i>both</i> prefix and suffix to overlap — and '
              'an empty suffix matches everything. A rejected write leaves the bucket '
              'unchanged, so this fails loudly. It still fails.</div>',
              '<div class="box"><b>Two things that look like failure and are not.</b> '
              'Notifications are <b>not retroactive</b> — objects already in the bucket '
              'send nothing, so upload a new one to test. And enabling a notification sends '
              'an <span class="mono">s3:TestEvent</span>, which has no '
              '<span class="mono">Records</span> array; the collector ignores it. Seeing '
              'only that means the wiring is right and no object has landed yet.</div>',
              '<div class="box bad"><b>If you chose SNS fan-out:</b> the S3 notification '
              'destination is the <b>topic</b>, not the queue. And the subscription must '
              'keep <span class="mono">RawMessageDelivery=true</span> — with it off, SNS '
              'wraps the S3 event in its own envelope, the queue fills, every message is '
              'delivered, and <b>zero events parse</b>.</div>']

    # ── Step 7 ─────────────────────────────────────────────────────────────
    parts += ['<h2><span class="n">7</span>Send the values back'
              '<span class="who">You</span></h2>',
              "<p>Paste whatever AWS produced — stack outputs, a console table retyped, a "
              "Slack message. Any format, no tidying up.</p>",
              img("10-paste", "The parser found six values and derived the queue URL from "
                              "the queue ARN. Everything it finds is editable."),
              "<p>It reads by ARN and URL grammar rather than by field labels, because "
              "labels are exactly what vary between a console, a CLI table and someone "
              "typing from memory. It pulls out the role ARN, queue URL and ARN, bucket, "
              "region and External ID; derives the queue URL when only the ARN is present; "
              "and lists anything still missing.</p>",
              '<div class="box good"><b>A wrong value never needs a re-paste.</b> Every '
              'field is editable, and a second paste merges rather than discarding what the '
              'first one found.</div>']

    # ── Step 8 ─────────────────────────────────────────────────────────────
    parts += ['<h2><span class="n">8</span>Create the integration'
              '<span class="who">You</span></h2>',
              "<p>Name it, set the poll interval, choose what to store, then "
              "<b>Validate</b> and <b>Create</b>.</p>",
              img("11-create", "Step 8 with everything present."),
              "<table><tr><th>Setting</th><th>Guidance</th></tr>"
              "<tr><td><b>Poll interval</b></td><td>Seconds. 300 is the usual starting "
              "point.</td></tr>"
              "<tr><td><b>Raw event</b></td><td>Keeps the original payload. Usually on — it "
              "is what you need to re-parse later or to prove what arrived.</td></tr>"
              "<tr><td><b>Parsed event</b></td><td>Keeps the normalised copy too. Off by "
              "default; it multiplies storage.</td></tr></table>",
              img("12-payload", "“Show what will be sent” — the exact request, before you "
                                "send it."),
              '<div class="box"><b>Validate performs a real AssumeRole.</b> So does Create, '
              'which means the role must already exist when you press it. If it fails, the '
              'message you see is AWS\'s own, naming the exact principal and resource.</div>']

    # ── Diagnose ───────────────────────────────────────────────────────────
    parts += ['<h2>When no data arrives</h2>',
              "<p>Use the <b>Data isn't arriving</b> tab. It walks the collection chain for "
              "a configuration that already exists and says which link is broken. It needs "
              "only an Abstract API key, changes nothing, and needs no AWS access.</p>",
              img("13-diagnose", "The diagnostic tab. Read-only throughout."),
              "<ol><li>Is the configuration active, and has it ever collected anything?</li>"
              "<li>Has the collector run at all? No execution logs means it never "
              "started.</li>"
              "<li>Anything in the queue? Empty queue = an AWS-side problem (notification "
              "or permissions). Messages arriving but no events = the objects are empty, "
              "unparseable, or wrapped in an SNS envelope.</li>"
              "<li>Did you upload a <i>new</i> object since attaching the "
              "notification?</li></ol>"]

    # ── Failure modes ──────────────────────────────────────────────────────
    parts += ['<h2>What can go wrong</h2>',
              "<table><tr><th>Symptom</th><th>Cause</th><th>Fix</th></tr>"
              "<tr><td>Validate fails, AssumeRole AccessDenied</td>"
              "<td>Wrong per-tenant Abstract account in the trust policy, External ID "
              "mismatch, or IAM still propagating (~1 min)</td>"
              "<td>Compare the trust policy against step 2. If you reused a role, confirm "
              "the trust statement was added.</td></tr>"
              "<tr><td>Validate passes, queue always empty</td>"
              "<td>The notification was never attached, or a KMS producer grant is "
              "missing — that one fails before the queue, so the DLQ stays empty too</td>"
              "<td>Re-check step 6. For a CMK, grant the producer "
              "<span class='mono'>kms:GenerateDataKey*</span> in the KEY policy.</td></tr>"
              "<tr><td>Messages arrive, zero events parse</td>"
              "<td><span class='mono'>RawMessageDelivery=false</span> wrapped the event in "
              "an SNS envelope, or the wrong integration was chosen</td>"
              "<td>Set it true. Confirm the integration matches the log type.</td></tr>"
              "<tr><td>Another team's pipeline broke right after onboarding</td>"
              "<td>A blind <span class='mono'>put-bucket-notification-configuration</span> "
              "replaced their rules</td>"
              "<td>Restore from their copy and re-do step 6 with the merging script.</td></tr>"
              "<tr><td>Duplicate or missing events</td>"
              "<td>Two configurations on one SQS queue</td>"
              "<td>One queue, one configuration — always. SQS is a competing-consumer "
              "queue: each read takes messages away from the other, giving a random split "
              "with no error anywhere.</td></tr></table>"]

    # ── Reference appendix (generated) ─────────────────────────────────────
    parts += appendix()

    parts += ['<div class="foot">Abstract Security · AWS Launchpad. Screenshots are '
              'of the real application, captured automatically from a running instance, so '
              'this guide is regenerated rather than redrawn when the app changes. The '
              'reference section is generated from the app\'s own catalog. All account '
              'ids, ARNs and identifiers shown are fabricated.</div>',
              "</div>"]

    html = "\n".join(parts)
    GUIDE.mkdir(parents=True, exist_ok=True)
    out_html = GUIDE / "Abstract-AWS-Launchpad-Illustrated-Guide.html"
    out_html.write_text(html, encoding="utf-8")

    exe = next((c for c in CHROME if pathlib.Path(c).exists()), None)
    pdf = GUIDE / "Abstract-AWS-Launchpad-Illustrated-Guide.pdf"
    if exe:
        subprocess.run([exe, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                        f"--print-to-pdf={pdf}", out_html.as_uri()],
                       capture_output=True, timeout=300)
    ok = pdf.exists() and pdf.stat().st_size > 200_000
    print(f"  html {out_html.stat().st_size/1048576:.1f} MB")
    print(f"  pdf  {'%.1f MB' % (pdf.stat().st_size/1048576) if pdf.exists() else 'NOT PRODUCED'}"
          f"{'' if ok else '   <-- check'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(build())
