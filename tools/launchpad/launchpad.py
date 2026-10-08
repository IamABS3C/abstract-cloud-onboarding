#!/usr/bin/env python3
"""
Abstract AWS Launchpad — local, zero-dependency onboarding cockpit.

    python3 launchpad.py            # starts a local server, opens your browser
    python3 launchpad.py --port N   # fixed port
    python3 launchpad.py --no-open  # don't open a browser
    python3 launchpad.py --native   # native window if pywebview is installed
    python3 launchpad.py --light    # single-page Light flow (what the Windows package runs)

Two lanes, one handoff:
  DevOps lane   — pick a source, choose the event-routing architecture, generate
                  CloudFormation / Terraform / CLI, deploy (local aws CLI) or
                  export, capture stack outputs, export handoff.json.
  Security lane — import handoff.json, connect with an Abstract API key (or mint
                  one), search integration IDs, validate (real cross-account
                  AssumeRole performed by the platform), create, verify events.

Design constraints:
  * stdlib only (python3.8+) — no pip install on locked-down machines.
  * Binds 127.0.0.1 only. Every /api call requires the per-run session token
    that is injected into the served page (blocks cross-origin/drive-by calls).
  * The Abstract API key lives in the BROWSER TAB's memory and is passed per
    request; it is never written to disk and never logged. A hosted instance
    (LAUNCHPAD_EXPORT_ONLY, or any non-loopback bind) refuses the API proxy
    outright, so it never receives a key at all.
"""
import argparse
import base64
import gzip
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# A support conversation starts with "which build are you on?", so the answer has to
# be visible without asking the customer to run anything. Shown in the startup banner
# and in Settings; travels with the .pyz.
VERSION = "1.0.0"

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
DATA = os.path.join(HERE, "data")
DEFAULT_BASES = {
    "prod": "https://api.abstractsecurity.app",
    "dev1": "https://api.dev1.abstractsecurity.dev",
}
SESSION_TOKEN = secrets.token_urlsafe(24)

# ─────────────────────────────────────────────────────────────────────────────
# DEPLOYMENT SURFACE
#
# The Launchpad was written to bind loopback and to refuse every Host header but
# 127.0.0.1/localhost. That PAIR is the authentication: GET / hands SESSION_TOKEN
# to whoever asks for the page, so the Host check is the only thing stopping a
# drive-by page or a rebound DNS name from collecting it and driving the API.
#
# A container breaks both halves for different reasons, which is why both become
# configurable and why verifying one does not verify the other:
#   * docker run -p forwards to the container's eth0, NOT its loopback, so a
#     127.0.0.1 bind is simply unreachable from the published port.
#   * Codespaces/App Runner forward the ORIGINAL public Host header, so the Host
#     check 403s even though the bind was fine.
#
# Every default below reproduces the original behaviour exactly. Widening is
# opt-in, announced in the startup banner, and — off loopback — requires an
# access code, because the Host check alone no longer bounds who can reach it.
# ─────────────────────────────────────────────────────────────────────────────

def _env(name, default=""):
    return (os.environ.get(name) or "").strip() or default

def _env_flag(name):
    return _env(name).lower() in ("1", "true", "yes", "on")

def _is_loopback(addr):
    return addr in ("127.0.0.1", "::1", "localhost")

def parse_allowed_hosts(raw):
    """Comma/space separated Host values. A leading dot means 'this domain and any
    subdomain of it', matched on a LABEL boundary.

    Suffix matching has to be endswith() on a dot-prefixed value, never a
    substring test: `"app.github.dev" in host` would accept
    `app.github.dev.attacker.com`, which is the classic allowlist bypass."""
    out = []
    for part in re.split(r"[,\s]+", raw or ""):
        part = part.strip().lower().rstrip(".")
        if not part:
            continue
        out.append(part.split("://")[-1].split("/")[0])
    return out

def host_allowed(host, allowed):
    """One host decision for the whole server. There used to be two copies of this
    test — in _guard() and in the GET / branch — and they had already drifted
    (one knew about ::1, the other did not). Two copies of an auth check is how a
    third appears, so there is exactly one now."""
    host = (host or "").strip().lower()
    if host.startswith("["):                      # [::1]:8321 → ::1
        host = host[1:].split("]")[0]
    else:
        host = host.split(":")[0]                 # 127.0.0.1:8321 → 127.0.0.1
    host = host.rstrip(".")
    if not host:
        return True                               # HTTP/1.0 with no Host
    if host in ("127.0.0.1", "localhost", "::1"):
        return True
    for a in allowed:
        if a == "*":
            return True
        if a.startswith("."):
            if host == a[1:] or host.endswith(a):
                return True
        elif host == a:
            return True
    return False

BIND_HOST = _env("LAUNCHPAD_BIND", "127.0.0.1")
ALLOWED_HOSTS = parse_allowed_hosts(_env("LAUNCHPAD_ALLOWED_HOSTS"))
ACCESS_CODE = _env("LAUNCHPAD_ACCESS_CODE")
ALLOW_NO_AUTH = _env_flag("LAUNCHPAD_ALLOW_NO_AUTH")
FRAME_ANCESTORS = _env("LAUNCHPAD_FRAME_ANCESTORS", "'none'")
TRUST_FORWARDED_PROTO = _env_flag("LAUNCHPAD_TRUST_FORWARDED_PROTO")

# EXPORT-ONLY. A hosted instance generates templates for the visitor to download
# and run themselves; it must never touch an AWS account of its own. Removing the
# credentials alone is not that guarantee — it is a deployment detail that silently
# un-fixes itself the moment an instance role is attached — so the refusal lives in
# the code as well, and the image ships without the `aws` binary. Three independent
# layers, because any one of them can be undone by a config change.
#
# Refused: everything that shells out — cloudformation deploy/describe, the
# validator ladder (cfn-lint / terraform / aws validate-template / bash -n run over
# submitted content) and local profile discovery — AND the Abstract API proxy (below).
# NOT refused: template generation, which needs no credential of any kind and is the
# entire point of a hosted instance.
EXPORT_ONLY = _env_flag("LAUNCHPAD_EXPORT_ONLY")

# Every path that reaches a local binary. Kept as data so the refusal and the
# capability report cannot disagree about what is disabled.
LOCAL_EXEC_ROUTES = {
    "/api/aws/deploy":     "deploy CloudFormation stacks",
    "/api/aws/outputs":    "read CloudFormation stack outputs",
    "/api/validators/run": "run cfn-lint / terraform / shell validators",
}
# The Abstract API proxy. Every call carries the visitor's Abstract API key in the
# POST body. On the visitor's own laptop that is fine: the key goes from their browser
# tab to a process they started, and on to their tenant. On a hosted instance it means
# a server we run receives customers' API keys, which the onboarding app must never do
# (the hosted app holds no Abstract key, by rule). So the proxy only exists on a
# loopback-bound, non-export-only server — i.e. the local tool. This was "deliberately
# NOT refused" until 2026-10-07; the experience panel flagged it.
API_PROXY_ROUTE = "/api/abstract/request"

def api_proxy_allowed():
    """Read at call time, not import time, so a test can flip EXPORT_ONLY/BIND_HOST.
    Both halves are needed: EXPORT_ONLY is how both hosted deploys are configured, and
    a non-loopback bind is reachable by people who are not the person who started it,
    whatever the flags say."""
    return not EXPORT_ONLY and _is_loopback(BIND_HOST)

API_PROXY_MSG = ("This Launchpad is hosted, so it does not accept Abstract API keys. "
                 "Connecting, fetching the account, validating, creating and diagnosing "
                 "run only in the local tool (python3 launchpad.py). Here, download the "
                 "templates and create the integration in the Abstract console with the "
                 "values shown.")
# Deliberately NOT refused:
#   /api/sources/check — pure input validation (live prefix-overlap feedback while the
#     user types). Reads nothing, shells out to nothing. Refusing it would break the UI
#     for no security gain.
#   /api/templates/generate — string generation. The whole point of an export-only host.

EXPORT_ONLY_MSG = ("This is a hosted, export-only Launchpad: it has no AWS credentials "
                   "and cannot reach any AWS account. Download the generated template "
                   "and run it yourself with your own credentials. Template generation "
                   "works normally; the steps that need an Abstract API key run only in "
                   "the local tool.")

# Cookie signing key. Regenerated per run, so every restart invalidates every
# session — correct for a tool whose whole session model is already per-run.
_COOKIE_KEY = secrets.token_bytes(32)
AUTH_COOKIE = "lp_auth"
AUTH_TTL = int(_env("LAUNCHPAD_AUTH_TTL", "43200"))     # 12h

# Brute-force brake. The access code is the ONLY control in front of a public
# deployment, so an unthrottled guess loop is the whole attack. Per-IP, in
# memory, and deliberately coarse.
_AUTH_FAILS = {}
_AUTH_LOCK = threading.Lock()
AUTH_MAX_FAILS = 8
AUTH_LOCKOUT = 300      # seconds

def auth_required():
    """Is the access-code gate in force? Off on a pure loopback bind with no code
    set (the original desktop behaviour); on whenever a code is configured."""
    return bool(ACCESS_CODE)

def mint_auth_cookie():
    exp = int(time.time()) + AUTH_TTL
    msg = str(exp).encode()
    sig = hmac.new(_COOKIE_KEY, msg, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(msg + b"." + sig).decode().rstrip("=")

def valid_auth_cookie(raw):
    if not raw:
        return False
    try:
        pad = "=" * (-len(raw) % 4)
        blob = base64.urlsafe_b64decode(raw + pad)
        msg, sig = blob.rsplit(b".", 1)
        want = hmac.new(_COOKIE_KEY, msg, hashlib.sha256).digest()
        if not hmac.compare_digest(sig, want):
            return False
        return int(msg.decode()) > time.time()
    except Exception:
        return False

def auth_throttled(ip):
    with _AUTH_LOCK:
        n, until = _AUTH_FAILS.get(ip, (0, 0.0))
        if until > time.time():
            return int(until - time.time())
        if until:                      # lockout expired — start clean
            _AUTH_FAILS.pop(ip, None)
        return 0

def note_auth_fail(ip):
    with _AUTH_LOCK:
        n, _ = _AUTH_FAILS.get(ip, (0, 0.0))
        n += 1
        _AUTH_FAILS[ip] = (n, time.time() + AUTH_LOCKOUT if n >= AUTH_MAX_FAILS else 0.0)

def note_auth_ok(ip):
    with _AUTH_LOCK:
        _AUTH_FAILS.pop(ip, None)

# ─────────────────────────────────────────────────────────────────────────────
# Catalog + families (fallbacks; data/integration-truth.json and data/api-contract.json
# extend/verify these at runtime when present)
# ─────────────────────────────────────────────────────────────────────────────
TEMPLATE_FAMILIES = [
    "s3_sqs_role", "sqs_role", "kinesis_role",
    "cloudwatch_logs_api_role", "cloudwatch_metrics_api_role", "s3_export_role",
]
# ── The integration catalog ──────────────────────────────────────────────────
# Transcribed from "Abstract Security - AWS Integration Setup Instructions using API"
# (Notion, fetched 2026-07-29; catalog synced live 2026-08-03): 28 integrations across SIX role templates. The template
# is what decides which CloudFormation parameters exist and which stack output carries
# the role ARN — so the family, not the integration, drives the whole DevOps side.
#
#   abstract_integration_role    (s3_sqs_role)  S3 + SQS in one role  → 21 integrations
#   s3_export_role                              S3 only, no queue     → 2
#   sqs_role                                    SQS only              → 1
#   kinesis_role                                Kinesis stream        → 1
#   cloudwatch_logs_api_role                    log group             → 2
#   cloudwatch_metrics_api_role                 account-wide metrics  → 1
CATALOG = [
    # ── abstract_integration_role / s3_sqs_role — S3 objects announced on a queue ──
    {"integrationId": "default.aws_s3_sqs_source.1_2_0", "label": "S3 objects — generic (OTEL→S3, custom, Security Hub, AWS Config)",
     "family": "s3_sqs_role", "extraParams": {"dataformat": "json"}, "acceptsTemplateName": False},
    {"integrationId": "default.cloudtrail.1_0_7", "label": "CloudTrail", "family": "s3_sqs_role"},
    {"integrationId": "default.guardduty.1_0_3", "label": "GuardDuty", "family": "s3_sqs_role"},
    {"integrationId": "default.vpc_flow.1_1_0", "label": "VPC / Transit Gateway Flow Logs", "family": "s3_sqs_role"},
    {"integrationId": "default.aws_alb.1_0_2", "label": "Load Balancer (ALB/ELB)", "family": "s3_sqs_role"},
    {"integrationId": "default.awsroute53.1_0_2", "label": "Route 53 query logs", "family": "s3_sqs_role"},
    {"integrationId": "default.aws_waf.1_0_3", "label": "WAF", "family": "s3_sqs_role"},
    {"integrationId": "default.aws_security_lake_ocsf_s3_source_waf.1_0_4", "label": "WAF via Security Lake", "family": "s3_sqs_role"},
    {"integrationId": "default.aws_cloudfront.1_0_1", "label": "CloudFront", "family": "s3_sqs_role"},
    {"integrationId": "default.aws_s3_access.1_0_1", "label": "S3 server-access logs", "family": "s3_sqs_role"},
    {"integrationId": "default.anetac_s3.0_0_1", "label": "Anetac (S3 + SQS)",
     "family": "s3_sqs_role"},
    {"integrationId": "default.akamai_datastream_2_s3.0_0_1", "label": "Akamai DataStream 2", "family": "s3_sqs_role"},
    {"integrationId": "default.beyondtrust_s3.0_0_1", "label": "BeyondTrust", "family": "s3_sqs_role"},
    {"integrationId": "default.circleci.0_0_1", "label": "CircleCI", "family": "s3_sqs_role"},
    {"integrationId": "default.crowdstrike_fdr.1_0_15", "label": "CrowdStrike FDR", "family": "s3_sqs_role"},
    {"integrationId": "default.databricks_s3.1_0_1", "label": "Databricks", "family": "s3_sqs_role"},
    {"integrationId": "default.github_s3.0_0_1", "label": "GitHub", "family": "s3_sqs_role"},
    {"integrationId": "default.illumio_s3.1_0_2", "label": "Illumio", "family": "s3_sqs_role"},
    {"integrationId": "default.netskope_log_streaming_s3.0_0_1", "label": "Netskope Log Streaming", "family": "s3_sqs_role"},
    {"integrationId": "default.netskope_log_streaming_webtx_s3.0_0_1", "label": "Netskope Transactions (webtx)", "family": "s3_sqs_role"},
    {"integrationId": "default.tableau_s3.1_0_1", "label": "Tableau", "family": "s3_sqs_role"},
    # ── s3_export_role — S3 read, NO queue. Different template, different params. ──
    {"integrationId": "default.s3.1_0_1", "label": "S3 Export", "family": "s3_export_role"},
    {"integrationId": "default.devo_s3.1_0_1", "label": "Devo S3", "family": "s3_export_role"},
    # ── sqs_role — a queue that is already being fed ──
    {"integrationId": "default.aws_sqs_source.0_0_2", "label": "Existing SQS queue (incl. SNS→SQS)", "family": "sqs_role"},
    # ── kinesis_role ──
    {"integrationId": "default.aws_kinesis.1_0_1", "label": "Kinesis Data Stream", "family": "kinesis_role",
     "extraParams": {"stream_name": ""}},
    # ── cloudwatch_logs_api_role — Bedrock uses the SAME template as CloudWatch Logs ──
    {"integrationId": "default.cloudwatch_logs.1_0_2", "label": "CloudWatch Logs", "family": "cloudwatch_logs_api_role",
     "extraParams": {"log_group_name": "", "log_stream_name_match_pattern": ".*"}},
    {"integrationId": "default.aws_bedrock.0_0_2", "label": "Bedrock (model invocation logs)", "family": "cloudwatch_logs_api_role",
     "extraParams": {"log_group_name": "", "log_stream_name_match_pattern": ".*"}},
    # ── cloudwatch_metrics_api_role — no resource parameter at all ──
    {"integrationId": "default.cloudwatch_metrics.1_0_1", "label": "CloudWatch Metrics", "family": "cloudwatch_metrics_api_role"},
]

# What each role template asks for in CloudFormation, and which output carries the ARN.
# Straight from the doc's per-template parameter tables — these differ per family and
# getting one wrong means a stack that deploys and a role that grants the wrong thing.
FAMILY_SPEC = {
    "s3_sqs_role": {
        "template": "abstract_integration_role.yaml",
        "params": ["ExternalId", "AbstractAWSAccountId", "S3BucketName", "SQSQueueArn"],
        "optional": ["KMSKeyArn"], "output": "AbstractIntegrationRoleArn",
        "note": "S3 AND SQS in one role — S3 event notifications delivered via a queue."},
    "s3_export_role": {
        "template": "abstract_s3_export_role.yaml",
        "params": ["ExternalId", "AbstractAWSAccountId", "S3BucketName"],
        "optional": ["KMSKeyArn"], "output": "AbstractIntegrationRoleArn",
        "note": "S3 read only — NO queue. Abstract lists and polls the bucket itself."},
    "sqs_role": {
        "template": "abstract_sqs_role.yaml",
        "params": ["ExternalId", "AbstractAWSAccountId", "SQSQueueArn"],
        "optional": ["KMSKeyArn"], "output": "AbstractSQSIntegrationRoleArn",
        "note": "A queue someone else already feeds (e.g. SNS→SQS)."},
    "kinesis_role": {
        "template": "abstract_kinesis_role.yaml",
        "params": ["ExternalId", "AbstractAWSAccountId", "KinesisStreamName"],
        "optional": ["KMSKeyArn"], "output": "AbstractKinesisIntegrationRoleArn",
        "note": "Use * for all streams."},
    "cloudwatch_logs_api_role": {
        "template": "abstract_cloudwatch_logs_api_role.yaml",
        "params": ["ExternalId", "AbstractAWSAccountId", "LogGroupName"],
        "optional": [], "output": "AbstractCloudWatchLogsIntegrationRoleArn",
        "note": "Use * for all log groups. Bedrock uses this template too."},
    "cloudwatch_metrics_api_role": {
        "template": "abstract_cloudwatch_metrics_api_role.yaml",
        "params": ["ExternalId", "AbstractAWSAccountId"],
        "optional": [], "output": "AbstractCloudWatchMetricsIntegrationRoleArn",
        "note": "No resource parameter: account-wide metric reads + rds:DescribeDBInstances."},
}

CFN_OUTPUT_MAP = {
    "RoleArn": "role_arn", "AbstractIntegrationRoleArn": "role_arn",
    "AbstractCloudWatchLogsIntegrationRoleArn": "role_arn",
    "AbstractCloudWatchMetricsIntegrationRoleArn": "role_arn",
    "AbstractKinesisIntegrationRoleArn": "role_arn", "AbstractSQSIntegrationRoleArn": "role_arn",
    "ExternalId": "external_id", "ExternalIdOut": "external_id",
    "QueueUrl": "sqs_url", "QueueArn": "sqs_queue_arn",
    "BucketName": "s3_bucket", "Region": "region",
    # Both names map to the same thing: DeploymentRecord is current, HandoffJson
    # is what stacks deployed before 2026-07-31 emit. Keep accepting both.
    "DeploymentRecord": "_handoff_json", "HandoffJson": "_handoff_json",
}

def read_asset(rel):
    """Read a bundled file: from disk when running from the folder, from the
    archive when running as a zipapp (python3 abstract-launchpad.pyz)."""
    fp = os.path.normpath(os.path.join(HERE, rel))
    if fp.startswith(HERE) and os.path.isfile(fp):
        with open(fp, "rb") as f:
            return f.read()
    try:
        import pkgutil
        return pkgutil.get_data("launchpad_assets", rel.replace("/", "__"))
    except Exception:
        return None

def _bundled_data_files():
    """Which data/*.json the zipapp carries — from the generated manifest."""
    raw = read_asset("manifest.json")
    if raw:
        try:
            return [p[5:] for p in json.loads(raw.decode()).get("data", [])]
        except ValueError:
            pass
    return ["architecture-advisor.json", "api-contract.json", "resources.json",
            "scenarios.json", "runbooks/cloudtrail-sns-sqs-cmk.json",
            "runbooks/api-only-integration-setup.json"]

LIGHT = False   # set by --light; see the flag's help for what it removes

LOGIN_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Abstract AWS Launchpad</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  :root{--pink:#FF216B;--mid:#E8005D;--bg:#060608;--ink:#fff;--mute:#8b8b96;--line:#1e1e24}
  html,body{min-height:100%}
  body{background:var(--bg);color:var(--ink);display:grid;place-items:center;padding:20px;
       font-family:'Barlow','Helvetica Neue',Helvetica,Arial,system-ui,sans-serif;
       -webkit-font-smoothing:antialiased}
  /* One soft brand glow. Pure CSS - the CSP forbids any remote asset. */
  body::before{content:'';position:fixed;inset:0;pointer-events:none;
    background:radial-gradient(60rem 40rem at 50% -10%,rgba(255,33,107,.13),transparent 70%)}
  .card{position:relative;width:100%;max-width:392px;background:#0d0d11;
        border:1px solid var(--line);border-radius:16px;padding:26px 28px 22px;margin:auto}
  .logo{height:24px;margin-bottom:18px;display:block}
  h1{font-size:20px;font-weight:600;letter-spacing:-.01em;margin-bottom:6px}
  p.sub{font-size:13.5px;line-height:1.5;color:var(--mute);margin-bottom:18px}
  label{display:block;font-size:11px;font-weight:600;letter-spacing:.09em;
        text-transform:uppercase;color:var(--mute);margin-bottom:7px}
  input{width:100%;padding:11px 14px;font-size:15px;font-family:inherit;color:var(--ink);
        background:#08080b;border:1px solid #2a2a33;border-radius:9px;outline:none;
        transition:border-color .15s,box-shadow .15s}
  input:focus{border-color:var(--pink);box-shadow:0 0 0 3px rgba(255,33,107,.16)}
  button{width:100%;margin-top:14px;padding:12px;font-size:15px;font-weight:600;
         font-family:inherit;color:#fff;background:linear-gradient(180deg,var(--pink),var(--mid));
         border:0;border-radius:9px;cursor:pointer;transition:filter .15s,opacity .15s}
  button:hover:not(:disabled){filter:brightness(1.08)}
  button:disabled{opacity:.55;cursor:not-allowed}
  .err{display:none;margin-top:15px;padding:11px 13px;font-size:13px;line-height:1.5;
       color:#ffc9d8;background:rgba(255,33,107,.09);
       border:1px solid rgba(255,33,107,.3);border-radius:8px}
  .err.on{display:block}
  .foot{margin-top:18px;padding-top:14px;border-top:1px solid var(--line);
        font-size:11.5px;line-height:1.5;color:#5f5f6b}
</style></head><body>
  <main class="card">
    <img class="logo" src="/assets/abstract-logo-white.svg" alt="Abstract Security">
    <h1>AWS Launchpad</h1>
    <p class="sub">This is a hosted, export-only instance. Enter the access code you were given to continue.</p>
    <label for="c">Access code</label>
    <input id="c" type="password" autocomplete="current-password" autofocus
           spellcheck="false" placeholder="&#8226;&#8226;&#8226;&#8226;&#8226;&#8226;&#8226;&#8226;&#8226;&#8226;&#8226;&#8226;">
    <button id="b" type="button">Continue</button>
    <div class="err" id="e"></div>
    <p class="foot">Generates CloudFormation, Terraform and CLI for you to run yourself — it holds no AWS credentials.</p>
  </main>
<script>
// CSP sets form-action 'none', so this is a fetch, not a form submit. connect-src 'self'
// permits the same-origin call; the cookie comes back on the response.
var c=document.getElementById('c'),b=document.getElementById('b'),e=document.getElementById('e');
function fail(m){e.textContent=m;e.className='err on';b.disabled=false;b.textContent='Continue';c.select()}
async function go(){
  if(!c.value){c.focus();return}
  b.disabled=true;b.textContent='Checking...';e.className='err';
  try{
    var r=await fetch('/auth',{method:'POST',headers:{'Content-Type':'application/json'},
                              body:JSON.stringify({code:c.value})});
    if(r.ok){location.reload();return}
    var d={};try{d=await r.json()}catch(_){}
    fail(d.detail||('Rejected ('+r.status+').'));
  }catch(err){fail('Could not reach the server. '+err)}
}
b.addEventListener('click',go);
c.addEventListener('keydown',function(ev){if(ev.key==='Enter')go()});
</script></body></html>"""

def login_page():
    return LOGIN_HTML
# The light build offers CloudFormation and the AWS CLI script only. The other
# generators still exist and are still covered by the gate — they are not offered.
ALL_FORMATS = ["cfn", "tf", "cli", "ansible", "gha", "role", "all"]
LIGHT_FORMATS = ["cfn", "cli"]


def load_content():
    """Load content packs (advisor, contract, copy, runbooks/*) from data/ or the zipapp.

    In LIGHT mode only the integration matrix is read. Everything else in data/ is
    reference material for screens the light build does not have, and loading it would
    put ~550 KB into every bootstrap response for nothing.
    """
    out = {"runbooks": {}}
    if LIGHT:
        raw = read_asset("data/integration-matrix.json")
        if raw:
            try:
                out["integration-matrix"] = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                pass
        return out
    if os.path.isdir(DATA):
        names = []
        for root, _, files in os.walk(DATA):
            for f in files:
                names.append(os.path.relpath(os.path.join(root, f), DATA))
    else:
        names = _bundled_data_files()
    for fn in names:
        if not fn.endswith(".json"):
            continue
        raw = read_asset("data/" + fn.replace(os.sep, "/"))
        if raw is None:
            continue
        try:
            doc = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            doc = {"_error": f"failed to load: {e}"}
        rel = fn.replace(os.sep, "/")          # keys must not vary by OS separator
        if rel.startswith("runbooks/"):
            out["runbooks"][os.path.basename(fn)[:-5]] = doc
        else:
            out[rel[:-5]] = doc
    return out

# ─────────────────────────────────────────────────────────────────────────────
# Overlap guard (mirror of the validated Terraform rule): two sources collide
# only when BOTH prefix and suffix dimensions overlap.
# ─────────────────────────────────────────────────────────────────────────────
def overlap_findings(sources):
    finds = []
    for i, a in enumerate(sources):
        for b in sources[i + 1:]:
            pa, pb = a.get("prefix", ""), b.get("prefix", "")
            sa, sb = a.get("suffix", ""), b.get("suffix", "")
            pre = pa.startswith(pb) or pb.startswith(pa)
            suf = (sa == "" or sb == "" or sa.endswith(sb) or sb.endswith(sa))
            if pre and suf:
                finds.append({
                    "a": a.get("name"), "b": b.get("name"),
                    "detail": ("Both prefix AND suffix overlap. In direct mode S3 rejects the whole "
                               "notification configuration ('ambiguously defined'); in sns/eventbridge "
                               "mode the object is delivered to BOTH queues — ingested and paid for twice."),
                })
    empties = [s.get("name") for s in sources if not s.get("prefix")]
    for n in empties:
        finds.append({"a": n, "b": "*", "detail": "Empty prefix matches the whole bucket and collides with every other source."})
    return finds

# ─────────────────────────────────────────────────────────────────────────────
# CloudFormation generation
# All emitted YAML follows the validated patterns of the shipped toolkit
# (cfn-lint clean lineage). Options are resolved at generation time — the
# template a user downloads contains exactly what they chose, nothing latent.
# ─────────────────────────────────────────────────────────────────────────────
def _hdr(desc):
    return "AWSTemplateFormatVersion: '2010-09-09'\nDescription: >-\n  " + desc + "\n"

# C4, deploy-time half. A prefix must SAY whether it is a folder or a fragment, because
# `AWSLogs` silently grants `AWSLogs-secret/` too. Accepted: empty (whole bucket), ends
# with '/' (a folder), or ends with '*' (a deliberate fragment). normalize_prefix()
# applies the same rule when the Launchpad generates the default.
PREFIX_RULES = [
    "Default: ''",
    r"AllowedPattern: '^$|^.*/$|^.*\*$'",
    ("ConstraintDescription: >-\n"
     "      A prefix must end with '/' for a folder, or '*' for a deliberate fragment. "
     "Without one, 'AWSLogs' also grants 'AWSLogs-secret/' - S3 prefixes are string "
     "matches, not paths."),
]

# CFN parameter name -> the option key holding the value we already know. Every one of
# these was previously left blank for the operator to retype at deploy time, including
# the two they cannot guess (the per-tenant Abstract account and the External ID) — so a
# template generated by a tool that HAD both values still demanded them by hand.
PARAM_DEFAULTS = {
    "ExternalId": "external_id",
    "AbstractAWSAccountId": "abstract_account_id",
    "S3BucketName": "bucket",
    "NewBucketName": "bucket",
    "BucketName": "bucket",
    "SQSQueueArn": "sqs_queue_arn",
    "Prefix": "prefix",
    "KMSKeyArn": "kms_key_arn",
    "KinesisStreamName": "stream",
    "ExistingRoleName": "existing_role_name",
    "SnsTopicArn": "sns_topic_arn",
    "LogGroupName": "log_group",
    "BucketOwnerAccountId": "bucket_owner_account",
}


def _yaml_default(v):
    """Quote a default so YAML reads it back as the string it is.

    An unquoted 111122223333 is fine, but an unquoted bucket name that happens to be
    `true`, or a prefix containing a colon, is not — and the failure is a stack that
    deploys with the wrong value rather than one that refuses.
    """
    return "Default: '" + str(v).replace("'", "''") + "'"


def _params_block(items, o=None):
    """Render the Parameters block, pre-filling every value we already hold.

    `o` is the generate options. Anything already known becomes a `Default:`, so the
    template can be deployed as-is — the whole point of generating it from a tool that
    just fetched the account and minted the External ID.
    """
    o = o or {}
    out = "\nParameters:\n"
    for name, typ, desc, extra in items:
        out += f"  {name}:\n    Type: {typ}\n"
        have = str(o.get(PARAM_DEFAULTS.get(name, ""), "") or "").strip()
        # A real value REPLACES the placeholder default. Prefix ships `Default: ''`, and
        # skipping when one was present silently dropped the prefix that was typed in.
        if have:
            out += f"    {_yaml_default(have)}\n"
        for line in extra:
            if have and str(line).startswith("Default:"):
                continue
            out += f"    {line}\n"
        out += f"    Description: {desc}\n"
    return out

TRUST_YAML = """      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal:
              AWS: !Sub 'arn:${AWS::Partition}:iam::${AbstractAWSAccountId}:root'
            Action: sts:AssumeRole
            Condition:
              StringEquals:
                'sts:ExternalId': !Ref ExternalId
"""

STD_PARAMS = [
    # STS enforces 2–1224 chars of [\w+=,.@:/-]. Catching a bad value at stack-create
    # is far kinder than discovering it at AssumeRole time.
    ("ExternalId", "String", "UUID for the assume-role trust condition. Minted by the Security team; travels in the trust pack and comes back in the deployment record.",
     ["MinLength: 2", "MaxLength: 1224", "AllowedPattern: '^[\\w+=,.@:/-]+$'",
      "ConstraintDescription: 'STS allows 2-1224 characters of [a-zA-Z0-9+=,.@:/-] only.'"]),
    ("AbstractAWSAccountId", "String", "Your tenant's Abstract-managed AWS account ID (12 digits). PER-TENANT — fetch via the Launchpad's Security lane or launch-url API.", ["AllowedPattern: '^[0-9]{12}$'"]),
]


# ── SSE-KMS ─────────────────────────────────────────────────────────────────
# A customer-managed key has TWO sides and only one of them is IAM:
#   READ  side — the assumed role needs kms:Decrypt. Missing => AccessDenied on
#                GetObject, which at least surfaces as an error.
#   WRITE side — the PRODUCER (s3.amazonaws.com) needs kms:GenerateDataKey* in the
#                KEY POLICY, which CloudFormation cannot add to a pre-existing key.
#                Missing => S3 cannot encrypt the notification, the message never
#                reaches the queue, and NOTHING reports it: no error, no DLQ entry.
# So the template grants the read side and prints the write side as an explicit
# manual step, because a silently-empty queue is the worst failure this tool has.
KMS_PARAM = ("KMSKeyArn", "String",
             "ARN of the customer-managed KMS key encrypting the source objects. "
             "Leave empty if the bucket uses SSE-S3 or an AWS-managed key.",
             ["Default: ''"])

KMS_ROLE_STATEMENT = """              - Sid: DecryptSourceObjects
                Effect: Allow
                Action: [ kms:Decrypt, kms:DescribeKey ]
                Resource: !Ref KMSKeyArn
"""


# An SQS ARN carries everything the queue URL needs:
#   arn:aws:sqs:<region>:<account>:<name>  ->  https://sqs.<region>.amazonaws.com/<account>/<name>
# The role-only templates take the ARN as a parameter and never the URL, but the Abstract
# configuration requires BOTH — so derive it rather than asking for the same thing twice.
SQS_URL_FROM_ARN = ("https://sqs.${QRegion}.${AWS::URLSuffix}/${QAcct}/${QName}")
SQS_URL_SUBS = {
    "QRegion": "!Select [3, !Split [':', !Ref SQSQueueArn]]",
    "QAcct":   "!Select [4, !Split [':', !Ref SQSQueueArn]]",
    "QName":   "!Select [5, !Split [':', !Ref SQSQueueArn]]",
}

def _record_output(family, role_ref, extra=None, sub_map=None, tail=None):
    """A single copy-paste Output carrying the WHOLE deployment record.

    The AWS team can hand back one string instead of transcribing five values, and the
    Abstract side parses it directly. Only two templates had this; the other seven made
    someone read outputs off a console and retype them — which is where a mistyped ARN
    or a lost region comes from. The field set matches FAMILY_REQUIRED for the family,
    so what the record carries is exactly what the Security lane needs.
    """
    aws = ['"region":"${AWS::Region}"', f'"role_arn":"${{{role_ref}}}"',
           '"external_id":"${ExternalId}"', '"stack_name":"${AWS::StackName}"']
    aws += list(extra or [])
    body = ('{"handoff_version":"1.0","template_family":"%s","aws":{%s}%s}'
            % (family, ",".join(aws), ("," + tail) if tail else ""))
    y = "  DeploymentRecord:\n"
    y += ("    Description: >-\n"
          "      THE HANDOFF. Copy this ONE value back to whoever holds the Abstract API key -\n"
          "      it carries every field they need. No retyping.\n")
    if sub_map:
        y += "    Value: !Sub\n"
        y += f"      - '{body}'\n"
        y += "      - { " + ", ".join(f"{k}: {v}" for k, v in sub_map.items()) + " }\n"
    else:
        y += f"    Value: !Sub '{body}'\n"
    return y

def _kms_producer_note(producer="s3.amazonaws.com"):
    """The key-policy statement CFN cannot apply for you, emitted as an Output."""
    return f"""  KmsKeyPolicyStatementRequired:
    Description: >-
      MANUAL STEP - add this to the KMS KEY POLICY (not an IAM policy). Without it
      {producer} cannot encrypt the notification, the message never reaches the queue,
      and there is no error and no DLQ entry to find it by.
    Value: !Sub '{{"Sid":"AllowProducerToUseKey","Effect":"Allow","Principal":{{"Service":"{producer}"}},"Action":["kms:GenerateDataKey*","kms:Decrypt"],"Resource":"*","Condition":{{"StringEquals":{{"aws:SourceAccount":"${{AWS::AccountId}}"}}}}}}'
"""


def _dlq_resources(qref, name_suffix, alarm=True, alarm_topic=""):
    """DLQ + redrive live on the *source* queue resource; caller wires RedrivePolicy."""
    y = f"""
  DeadLetterQueue{name_suffix}:
    Type: AWS::SQS::Queue
    Properties:
      QueueName: !Sub '${{AWS::StackName}}-{qref}-dlq'
      MessageRetentionPeriod: 1209600
      SqsManagedSseEnabled: true
"""
    if alarm:
        y += f"""
  DlqAlarm{name_suffix}:
    Type: AWS::CloudWatch::Alarm
    Properties:
      AlarmName: !Sub '${{AWS::StackName}}-{qref}-dlq-not-empty'
      AlarmDescription: 'A message reached the dead-letter queue — a poison object or a consumer failure. Investigate before retention expires (14 days).'
      Namespace: AWS/SQS
      MetricName: ApproximateNumberOfMessagesVisible
      Dimensions:
        - Name: QueueName
          Value: !GetAtt DeadLetterQueue{name_suffix}.QueueName
      Statistic: Maximum
      Period: 300
      EvaluationPeriods: 1
      Threshold: 0
      ComparisonOperator: GreaterThanThreshold
      TreatMissingData: notBreaching
"""
        if alarm_topic:
            y += f"      AlarmActions:\n        - {alarm_topic}\n"
    return y

# ── Queue tuning, as PARAMETERS ──────────────────────────────────────────────
# These were hardcoded in the resource bodies, so changing a queue name or a
# visibility timeout meant editing generated YAML by hand — exactly the thing a
# generated template should stop you having to do. They are parameters now, pre-filled
# with the same values that used to be baked in, so the console shows them as editable
# text fields when the stack is created.
QUEUE_PARAMS = [
    ("QueueName", "String",
     "Name of the notification queue. Defaults to <stack>-abstract-notify.",
     ["Default: ''"]),
    ("VisibilityTimeout", "Number",
     "Seconds a received message stays hidden. Must exceed how long one batch takes to "
     "process, or the same object is delivered twice.",
     ["Default: 300", "MinValue: 0", "MaxValue: 43200"]),
    ("MessageRetentionPeriod", "Number",
     "Seconds an unconsumed message is kept. Ceiling is 14 days; anything not collected "
     "by then is discarded silently.",
     ["Default: 345600", "MinValue: 60", "MaxValue: 1209600"]),
    ("ReceiveMessageWaitTimeSeconds", "Number",
     "Long-poll wait. 20 is the maximum and the production default.",
     ["Default: 20", "MinValue: 0", "MaxValue: 20"]),
    ("MaxReceiveCount", "Number",
     "Deliveries attempted before a message goes to the dead-letter queue.",
     ["Default: 5", "MinValue: 1", "MaxValue: 1000"]),
]
NOTIFY_PARAMS = [
    ("NotificationSuffix", "String",
     "Optional object-key suffix filter, e.g. .json.gz. Blank matches every suffix.",
     ["Default: ''"]),
]


def _queue_conditions():
    return ("  UseGeneratedQueueName: !Equals [ !Ref QueueName, '' ]\n")


def _queue_name_ref():
    return ("!If [ UseGeneratedQueueName, !Sub '${AWS::StackName}-abstract-notify', "
            "!Ref QueueName ]")


# ── SNS fan-out for a single source ─────────────────────────────────────────
# Until now SNS existed only in the multisource generator, so the shipped runbook
# (data/runbooks/cloudtrail-sns-sqs-cmk.json) prescribed a path no template could build:
# CloudTrail -> S3 -> SNS -> a dedicated Abstract queue. That is the NORMAL shape when
# the bucket notification is owned by another team, because a bucket has ONE notification
# configuration and a topic lets several consumers share it without fighting over it.
#
# Two sub-shapes, and the runbook needs both:
#   the topic already exists  -> subscribe our queue to it, and say what its policy needs
#   no topic yet              -> create it, its policy, and the subscription
SNS_PARAMS = [
    ("SnsTopicArn", "String",
     "EXISTING SNS topic to subscribe this queue to. Leave blank to create a topic. Use "
     "this when another team already fans the bucket's events out.",
     ["Default: ''"]),
]


def _sns_resources(bucket_param, owner_ref, create_topic_condition="CreateTopic"):
    """Topic (conditional), topic policy, and the SQS subscription.

    RawMessageDelivery is NOT optional. With it false, SNS wraps the S3 event in its own
    envelope, the queue fills, every message is delivered — and the parser sees SNS
    metadata instead of `Records[]`, so zero events parse. It is the runbook's
    "messages arrive but 0 events" failure, and nothing upstream looks wrong.
    """
    return f"""
  FanoutTopic:
    Type: AWS::SNS::Topic
    Condition: {create_topic_condition}
    Properties:
      TopicName: !Sub '${{AWS::StackName}}-abstract-fanout'

  FanoutTopicPolicy:
    Type: AWS::SNS::TopicPolicy
    Condition: {create_topic_condition}
    Properties:
      Topics: [ !Ref FanoutTopic ]
      PolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Sid: AllowS3ToPublish
            Effect: Allow
            Principal:
              Service: s3.amazonaws.com
            Action: sns:Publish
            Resource: !Ref FanoutTopic
            Condition:
              ArnLike:
                'aws:SourceArn': !Sub 'arn:${{AWS::Partition}}:s3:::${{{bucket_param}}}'
              StringEquals:
                'aws:SourceAccount': {owner_ref}

  QueueSubscription:
    Type: AWS::SNS::Subscription
    Properties:
      TopicArn: !If [ {create_topic_condition}, !Ref FanoutTopic, !Ref SnsTopicArn ]
      Protocol: sqs
      Endpoint: !GetAtt NotificationQueue.Arn
      # See _sns_resources: false here means the queue fills and nothing parses.
      RawMessageDelivery: true
"""


def _cfn_infra_s3(o, dlq, kms=False, new_bucket=False):
    """INFRASTRUCTURE ONLY — the data plane, with no IAM role in it.

    Exists because the two halves are owned by different people as often as not: a
    platform team runs the queue and the bucket notification, while whoever holds the
    Abstract API key needs the role. Shipping one template that does both forces them
    into the same change window.

    Deliberately NOT included: the role. Its policy names the queue this stack creates,
    so the role template is applied second, with these outputs as its inputs.
    """
    what = "creates the bucket and" if new_bucket else "attaches to an EXISTING bucket and"
    y = _hdr(f"Abstract Security - INFRASTRUCTURE ONLY. {what.capitalize()} creates the "
             "notification queue, its queue policy"
             + (", a dead-letter queue and a depth alarm" if dlq else "")
             + ". No IAM role — deploy the role template second, using the outputs below.")
    bucket_param = ("NewBucketName", "String",
                    "Name of the NEW bucket to create (globally unique).", []) if new_bucket else \
                   ("S3BucketName", "String", "The EXISTING bucket to take events from.", [])
    params = [bucket_param,
              ("Prefix", "String",
               "Key prefix scoping the notification. Must end with '/' (folder) or '*' "
               "(fragment).", PREFIX_RULES)] + NOTIFY_PARAMS + QUEUE_PARAMS
    if not new_bucket:
        params.append(("BucketOwnerAccountId", "String",
                       "Account that OWNS the bucket. Leave blank if it is this account - "
                       "aws:SourceAccount must equal it or S3 cannot write to the queue.",
                       ["Default: ''", "AllowedPattern: '^([0-9]{12})?$'"]))
    use_sns = str(o.get("routing_mode") or "direct") == "sns"
    if use_sns:
        params += SNS_PARAMS
    y += _params_block(params, o)
    bname = "NewBucketName" if new_bucket else "S3BucketName"
    y += "\nConditions:\n" + _queue_conditions()
    y += "  UseSuffix: !Not [ !Equals [ !Ref NotificationSuffix, '' ] ]\n"
    if use_sns:
        y += "  CreateTopic: !Equals [ !Ref SnsTopicArn, '' ]\n"
    if not new_bucket:
        y += "  BucketIsInThisAccount: !Equals [ !Ref BucketOwnerAccountId, '' ]\n"
    owner = ("!Ref 'AWS::AccountId'" if new_bucket else
             "!If [ BucketIsInThisAccount, !Ref 'AWS::AccountId', !Ref BucketOwnerAccountId ]")
    redrive = ""
    if dlq:
        redrive = ("      RedrivePolicy:\n"
                   "        deadLetterTargetArn: !GetAtt DeadLetterQueueMain.Arn\n"
                   "        maxReceiveCount: !Ref MaxReceiveCount\n")
    y += f"""
Resources:
  NotificationQueue:
    Type: AWS::SQS::Queue
    Properties:
      QueueName: {_queue_name_ref()}
      VisibilityTimeout: !Ref VisibilityTimeout
      MessageRetentionPeriod: !Ref MessageRetentionPeriod
      ReceiveMessageWaitTimeSeconds: !Ref ReceiveMessageWaitTimeSeconds
      SqsManagedSseEnabled: true
{redrive}"""
    if dlq:
        y += _dlq_resources("main", "Main", alarm=True, alarm_topic=o.get("alarm_topic", ""))
    y += f"""
  NotificationQueuePolicy:
    Type: AWS::SQS::QueuePolicy
    Properties:
      Queues: [ !Ref NotificationQueue ]
      PolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Sid: AllowS3ToSend
            Effect: Allow
            Principal:
              Service: s3.amazonaws.com
            Action: sqs:SendMessage
            Resource: !GetAtt NotificationQueue.Arn
            Condition:
              ArnLike:
                'aws:SourceArn': !Sub 'arn:${{AWS::Partition}}:s3:::${{{bname}}}'
              StringEquals:
                'aws:SourceAccount': {owner}
"""
    if use_sns:
        # With a topic in front, the queue is written by SNS, not by S3 — so the queue
        # policy must name sns.amazonaws.com and pin the TOPIC arn. Leaving the S3
        # statement alone as well means the same queue keeps working if the bucket is
        # ever pointed straight at it.
        y += """          - Sid: AllowSnsToSend
            Effect: Allow
            Principal:
              Service: sns.amazonaws.com
            Action: sqs:SendMessage
            Resource: !GetAtt NotificationQueue.Arn
            Condition:
              ArnEquals:
                'aws:SourceArn': !If [ CreateTopic, !Ref FanoutTopic, !Ref SnsTopicArn ]
"""
        y += _sns_resources(bname, owner)
    if new_bucket:
        # CloudFormation can only set a notification on a bucket it manages, which is
        # why this branch exists at all. With a topic in front, the bucket publishes to
        # the TOPIC and the queue is fed by the subscription — a different destination
        # type, not just a different ARN.
        notif_kind = "TopicConfigurations" if use_sns else "QueueConfigurations"
        notif_target = ("Topic: !If [ CreateTopic, !Ref FanoutTopic, !Ref SnsTopicArn ]"
                        if use_sns else "Queue: !GetAtt NotificationQueue.Arn")
        y += f"""
  LogsBucket:
    Type: AWS::S3::Bucket
    DependsOn: NotificationQueuePolicy
    DeletionPolicy: Retain
    UpdateReplacePolicy: Retain
    Properties:
      BucketName: !Ref {bname}
      PublicAccessBlockConfiguration:
        BlockPublicAcls: true
        BlockPublicPolicy: true
        IgnorePublicAcls: true
        RestrictPublicBuckets: true
      NotificationConfiguration:
        {notif_kind}:
          - Event: 's3:ObjectCreated:*'
            {notif_target}
            Filter:
              S3Key:
                Rules: !If
                  - UseSuffix
                  - - Name: prefix
                      Value: !Ref Prefix
                    - Name: suffix
                      Value: !Ref NotificationSuffix
                  - - Name: prefix
                      Value: !Ref Prefix
"""
    y += "\nOutputs:\n"
    y += """  QueueUrl:
    Description: SQS queue URL -> Abstract field sqs_url, and an input to the ROLE template
    Value: !Ref NotificationQueue
  QueueArn:
    Description: SQS queue ARN -> Abstract field sqs_queue_arn, and an input to the ROLE template
    Value: !GetAtt NotificationQueue.Arn
"""
    y += f"""  BucketName:
    Description: Bucket -> Abstract field s3_bucket
    Value: !Ref {bname}
"""
    if kms:
        # With SNS in front, the principal that encrypts is sns.amazonaws.com for the
        # queue's key and s3.amazonaws.com for the topic's — a different grant, one hop
        # apart, and both silent when missing.
        y += _kms_producer_note("sns.amazonaws.com" if use_sns else "s3.amazonaws.com")
    if use_sns:
        # The destination the bucket must publish to is the TOPIC, not the queue — the
        # single most confusing part of this shape, and the reason a correct-looking
        # notification can point at the wrong thing.
        y += """  TopicArn:
    Description: >-
      The S3 notification destination for this source. With SNS in front the bucket
      publishes to this TOPIC; the queue is fed by the subscription, not by S3.
    Value: !If [ CreateTopic, !Ref FanoutTopic, !Ref SnsTopicArn ]
  RawMessageDeliveryNote:
    Description: >-
      The subscription sets RawMessageDelivery=true deliberately. With it false, SNS
      wraps the S3 event in its own envelope - the queue fills, every message is
      delivered, and ZERO events parse, because the parser needs Records[] at the top
      level. Do not turn it off.
    Value: 'RawMessageDelivery=true is required'
  KmsProducerGrantRequired:
    Description: >-
      If the QUEUE uses a customer-managed key, grant sns.amazonaws.com
      kms:GenerateDataKey* and kms:Decrypt in the KEY POLICY. If the TOPIC uses one,
      grant s3.amazonaws.com the same pair on that key. Both failures are silent: the
      message is dropped before the queue, so the DLQ stays empty too.
    Value: 'Check the key policy on any CMK used by the topic or the queue'
"""
    if not new_bucket:
        y += """  ManualStep:
    Description: >-
      REQUIRED. CloudFormation cannot modify the notification configuration of a bucket
      it does not manage, so attach it yourself - and MERGE, do not replace, or you wipe
      every rule another team already added. The Launchpad's CLI script does this
      correctly; this output states the exact filter to add.
    Value: !If
      - UseSuffix
      - !Sub 'Add a QueueConfiguration on ${S3BucketName}: queue=${NotificationQueue.Arn}, events=s3:ObjectCreated:*, prefix=${Prefix}, suffix=${NotificationSuffix} - MERGE into the existing notification document, do not replace it.'
      - !Sub 'Add a QueueConfiguration on ${S3BucketName}: queue=${NotificationQueue.Arn}, events=s3:ObjectCreated:*, prefix=${Prefix} - MERGE into the existing notification document, do not replace it.'
"""
    name = f"abstract-{'s3-new' if new_bucket else 's3-existing'}-infra.yaml"
    return name, y


# ── Create a role, or attach to one that already exists ─────────────────────
# Plenty of organisations do not let a stack mint IAM roles: a platform team creates
# them from a naming standard, and everyone else asks for permissions to be added. CFN
# can attach a managed policy to a role it does not own (AWS::IAM::Policy takes a Roles
# list), so the permissions half works fine.
#
# What it CANNOT do is edit that role's trust policy. So the existing-role path has to
# say, loudly, that someone must add the trust statement by hand — and hand them the
# exact JSON. Silently producing a role that Abstract cannot assume is the worst outcome
# here, because everything downstream validates green until the first collection.
ROLE_MODE_PARAM = (
    "ExistingRoleName", "String",
    "Leave BLANK to create a new role. To use a role you already have, put its NAME here "
    "(not its ARN) - the permissions below are attached to it, and you must add the trust "
    "statement yourself (see the TrustStatementToAdd output).",
    ["Default: ''"])


def _role_wrapper(o, policy_name, logical="AbstractIntegrationRole"):
    """(head, tail, uses_existing) for a role block that may or may not be created here."""
    existing = bool(str(o.get("existing_role_name") or "").strip())
    if not existing:
        return (f"\nResources:\n  {logical}:\n    Type: AWS::IAM::Role\n    Properties:\n"
                + TRUST_YAML + f"""      Policies:
        - PolicyName: {policy_name}
          PolicyDocument:
""", "", False)
    return (f"""\nResources:
  {logical}Policy:
    Type: AWS::IAM::Policy
    Properties:
      PolicyName: {policy_name}
      Roles: [ !Ref ExistingRoleName ]
      PolicyDocument:
""", "", True)


def _trust_statement_output(o):
    """The trust statement to paste onto an existing role. Not optional guidance: without
    it the role exists, carries the right permissions, and still cannot be assumed."""
    return """  TrustStatementToAdd:
    Description: >-
      REQUIRED for an existing role. CloudFormation cannot modify the trust policy of a
      role it did not create, so add this statement to that role's trust policy yourself.
      Until you do, the role has the right permissions and Abstract still cannot assume it.
    Value: !Sub '{"Effect":"Allow","Principal":{"AWS":"arn:${AWS::Partition}:iam::${AbstractAWSAccountId}:root"},"Action":"sts:AssumeRole","Condition":{"StringEquals":{"sts:ExternalId":"${ExternalId}"}}}'
"""


def _cfn_all_s3_existing(o, dlq, kms=False, new_bucket=False):
    """COMBINED — data plane and IAM role in one stack.

    Built by concatenating the two halves rather than by a third hand-written template,
    so the combined form cannot drift from the separate ones. That drift is the whole
    risk of offering both: a customer compares them, finds a difference, and no longer
    trusts either.
    """
    _, infra = _cfn_infra_s3(o, dlq, kms, new_bucket=new_bucket)
    _, role = _cfn_role_s3_existing(o, kms)

    def block(doc, name):
        if f"\n{name}:\n" not in doc:
            return ""
        seg = doc[doc.index(f"\n{name}:\n") + len(name) + 3:]
        for nxt in ("\nParameters:\n", "\nConditions:\n", "\nResources:\n", "\nOutputs:\n"):
            if nxt in seg:
                seg = seg[:seg.index(nxt)]
        return seg.rstrip("\n") + "\n"

    def dedupe(a, b):
        """Second copy of a parameter/condition/output wins nothing — keep the first."""
        seen = set(re.findall(r"^  ([A-Za-z0-9]+):", a, re.M))
        out, keep = [], True
        for ln in b.splitlines():
            m = re.match(r"^  ([A-Za-z0-9]+):", ln)
            if m:
                keep = m.group(1) not in seen
            if keep:
                out.append(ln)
        return a + "\n".join(out) + ("\n" if out else "")

    # The role half takes SQSQueueArn as an input. Here the queue is created in the same
    # stack, so that parameter must be REPLACED by a reference to the created queue —
    # otherwise the role is scoped to whatever ARN was defaulted in, and the collector
    # gets AccessDenied on a queue that looks correct in the console.
    if new_bucket:
        role = role.replace("${S3BucketName}", "${NewBucketName}")
        role = role.replace("!Ref S3BucketName", "!Ref NewBucketName")
    role = role.replace("!Ref SQSQueueArn", "!GetAtt NotificationQueue.Arn")
    # ...including inside !Sub bodies, where ${SQSQueueArn} is a parameter reference the
    # !Ref swap above does not touch. The deployment record carried the wrong queue ARN
    # until cfn-lint flagged the dangling reference (E6101).
    if "${SQSQueueArn}" in role:
        role = role.replace('"sqs_queue_arn":"${SQSQueueArn}"', '"sqs_queue_arn":"${QArn}"')
        role = role.replace("{ R: !GetAtt AbstractIntegrationRole.Arn,",
                            "{ R: !GetAtt AbstractIntegrationRole.Arn, "
                            "QArn: !GetAtt NotificationQueue.Arn,")
        role = role.replace("${SQSQueueArn}", "${QArn}")

    y = _hdr("Abstract Security - COMBINED. One stack: the notification queue and its "
             "policy" + (", a dead-letter queue and alarm" if dlq else "") + ", plus the "
             "cross-account IAM role Abstract assumes. Use this when one person owns both "
             "halves; use the separate infra/role templates when two teams do.")
    params = dedupe(block(infra, "Parameters"), block(role, "Parameters"))
    # ...and with nothing referencing it, the parameter itself must go, or the console
    # asks for a queue ARN that the stack ignores.
    params = re.sub(r"^  SQSQueueArn:\n(?:    .*\n)*", "", params, flags=re.M)
    if new_bucket:
        # The stack creates the bucket, so NewBucketName is the single source of its
        # name. Leaving the role half's S3BucketName in place would ask for the same
        # value twice and let the two disagree.
        params = re.sub(r"^  S3BucketName:\n(?:    .*\n)*", "", params, flags=re.M)
    y += "\nParameters:\n" + params
    conds = dedupe(block(infra, "Conditions"), block(role, "Conditions"))
    if conds.strip():
        y += "\nConditions:\n" + conds
    y += "\nResources:\n" + dedupe(block(infra, "Resources"), block(role, "Resources"))
    y += "\nOutputs:\n" + dedupe(block(infra, "Outputs"), block(role, "Outputs"))
    return (f"abstract-{'s3-new' if new_bucket else 's3-existing'}-combined.yaml", y)


def gen_cfn(scenario, o):
    """scenario: s3-new | s3-existing | multisource | cloudwatch-logs |
    cloudwatch-metrics | kinesis | sqs. Returns (filename, yaml)."""
    kms = bool(o.get("kms_key_arn_param", o.get("kms", False)))
    dlq = bool(o.get("dlq", True))
    # scope: which HALF of the onboarding this template is.
    #   "role"  — the IAM role and its policy, nothing else
    #   "infra" — the queue, its policy, DLQ/alarm and (for a new bucket) the bucket
    #   "all"   — both, in one stack
    # They are separate because they are often owned by different teams, and combined
    # because a single operator should not have to run two stacks.
    # Default is per-scenario and matches what each scenario has always produced:
    # s3-new is all-in-one, s3-existing is the role alone. Asking for a scope is opting
    # into a different cut, never a silent change to what a bare call returns.
    scope = o.get("scope") or ("all" if scenario == "s3-new" else "role")
    if scope not in ("all", "role", "infra"):
        raise ValueError(f"scope must be all, role or infra — got {scope!r}")
    if scenario in ("s3-new", "s3-existing") and scope == "infra":
        return _cfn_infra_s3(o, dlq, kms, new_bucket=(scenario == "s3-new"))
    if scenario == "s3-new":
        # The role-only cut of a new-bucket setup is the same role as the existing-bucket
        # case: the bucket name is a parameter either way.
        if scope == "role":
            return _cfn_role_s3_existing(o, kms)
        # One combined builder for both bucket modes, so a choice made here cannot be
        # honoured in one and dropped in the other.
        return _cfn_all_s3_existing(o, dlq, kms, new_bucket=True)
    if scenario == "s3-existing":
        if scope == "all":
            return _cfn_all_s3_existing(o, dlq, kms)
        return _cfn_role_s3_existing(o, kms)
    if scenario == "multisource":
        return _cfn_multisource(o, dlq, kms)
    if scenario == "crossaccount":
        return _cfn_crossaccount(o, kms)
    if scenario == "cloudwatch-logs":
        return _cfn_cwlogs(o)
    if scenario == "cloudwatch-metrics":
        return _cfn_cwmetrics(o)
    if scenario == "kinesis":
        return _cfn_kinesis(o, kms)
    if scenario == "sqs":
        return _cfn_sqs(o, kms)
    if scenario == "s3-export":
        return _cfn_s3_export(o, kms)
    raise ValueError(f"unknown scenario {scenario!r}")

def _cfn_s3_new(o, dlq, kms=False):
    y = _hdr("Abstract Security - all-in-one S3 + SQS source for a NEW bucket: bucket, "
             "notification queue (+ optional DLQ and alarm), queue policy, S3->SQS event "
             "notification, and the cross-account IAM role Abstract assumes.")
    y += _params_block(STD_PARAMS + [
        ("NewBucketName", "String", "Name of the NEW bucket to create (globally unique).", []),
        ("Prefix", "String", "Key prefix scoping the notification + read grant. Empty = whole "
                             "bucket. Must end with '/' (folder) or '*' (fragment).", PREFIX_RULES),
    ] + ([KMS_PARAM] if kms else []), o)
    redrive = ""
    if dlq:
        redrive = """      RedrivePolicy:
        deadLetterTargetArn: !GetAtt DeadLetterQueueMain.Arn
        maxReceiveCount: 5
"""
    y += f"""
Resources:
  NotificationQueue:
    Type: AWS::SQS::Queue
    Properties:
      QueueName: !Sub '${{AWS::StackName}}-abstract-notify'
      VisibilityTimeout: 300
      MessageRetentionPeriod: 345600
      ReceiveMessageWaitTimeSeconds: 20
      SqsManagedSseEnabled: true
{redrive}"""
    if dlq:
        y += _dlq_resources("main", "Main", alarm=True, alarm_topic=o.get("alarm_topic", ""))
    y += """
  NotificationQueuePolicy:
    Type: AWS::SQS::QueuePolicy
    Properties:
      Queues: [ !Ref NotificationQueue ]
      PolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Sid: AllowS3ToSend
            Effect: Allow
            Principal:
              Service: s3.amazonaws.com
            Action: sqs:SendMessage
            Resource: !GetAtt NotificationQueue.Arn
            Condition:
              ArnLike:
                'aws:SourceArn': !Sub 'arn:${AWS::Partition}:s3:::${NewBucketName}'
              StringEquals:
                'aws:SourceAccount': !Ref 'AWS::AccountId'

  LogsBucket:
    Type: AWS::S3::Bucket
    DependsOn: NotificationQueuePolicy
    DeletionPolicy: Retain
    UpdateReplacePolicy: Retain
    Properties:
      BucketName: !Ref NewBucketName
      PublicAccessBlockConfiguration:
        BlockPublicAcls: true
        BlockPublicPolicy: true
        IgnorePublicAcls: true
        RestrictPublicBuckets: true
      BucketEncryption:
        ServerSideEncryptionConfiguration:
          - ServerSideEncryptionByDefault:
              SSEAlgorithm: AES256
      NotificationConfiguration:
        QueueConfigurations:
          - Event: 's3:ObjectCreated:*'
            Queue: !GetAtt NotificationQueue.Arn
            Filter:
              S3Key:
                Rules:
                  - Name: prefix
                    Value: !Ref Prefix

  AbstractIntegrationRole:
    Type: AWS::IAM::Role
    Properties:
""" + TRUST_YAML + """      Policies:
        - PolicyName: AbstractIntegrationAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Effect: Allow
                Action: [ s3:ListBucket ]
                Resource: !Sub 'arn:${AWS::Partition}:s3:::${NewBucketName}'
                Condition:
                  StringLike:
                    's3:prefix': [ '', !Sub '${Prefix}*' ]
              - Sid: ReadOnlyTheIngestedPrefix
                Effect: Allow
                Action: [ s3:GetObject ]
                Resource: !Sub 'arn:${AWS::Partition}:s3:::${NewBucketName}/${Prefix}*'
              - Effect: Allow
                Action:
                  - sqs:ReceiveMessage
                  - sqs:DeleteMessage
                  - sqs:ChangeMessageVisibility
                  - sqs:GetQueueAttributes
                Resource: !GetAtt NotificationQueue.Arn
""" + (KMS_ROLE_STATEMENT if kms else "") + """
Outputs:
  RoleArn:
    Description: Role ARN -> Abstract field role_arn
    Value: !GetAtt AbstractIntegrationRole.Arn
  ExternalIdOut:
    Description: External ID -> Abstract field external_id
    Value: !Ref ExternalId
  QueueUrl:
    Description: SQS URL -> Abstract field sqs_url
    Value: !Ref NotificationQueue
  QueueArn:
    Description: SQS ARN -> Abstract field sqs_queue_arn
    Value: !GetAtt NotificationQueue.Arn
  BucketName:
    Description: Bucket -> Abstract field s3_bucket
    Value: !Ref NewBucketName
  DeploymentRecord:
    Description: >-
      THE HANDOFF. Copy this ONE value back to whoever holds the Abstract API key -
      it carries every field they need. No retyping.
    Value: !Sub
      - '{"handoff_version":"1.0","template_family":"s3_sqs_role","aws":{"region":"${AWS::Region}","role_arn":"${R}","external_id":"${ExternalId}","s3_bucket":"${NewBucketName}","prefix":"${Prefix}","sqs_url":"${Q}","sqs_queue_arn":"${QA}","stack_name":"${AWS::StackName}","notification_attached":true}}'
      - { R: !GetAtt AbstractIntegrationRole.Arn, Q: !Ref NotificationQueue, QA: !GetAtt NotificationQueue.Arn }
"""
    if kms:
        y += _kms_producer_note("s3.amazonaws.com")
    return ("abstract-s3-new-bucket.yaml", y)

def _cfn_role_s3_existing(o, kms):
    y = _hdr("Abstract Security - cross-account IAM role for an EXISTING S3 bucket + SQS queue "
             "(family s3_sqs_role). Creates ONLY the role. Attach the S3->SQS notification "
             "separately (CloudFormation cannot modify a pre-existing bucket's notifications) — "
             "use the Launchpad's generated CLI script, which read-merge-writes instead of replacing.")
    params = STD_PARAMS + [
        ("S3BucketName", "String", "Existing bucket to read.", []),
        ("SQSQueueArn", "String", "ARN of the existing SQS notification queue.", []),
        ("Prefix", "String", "Key prefix the read grant is scoped to. Empty = the whole bucket, "
                             "which a security reviewer will question on a shared log archive. "
                             "Must end with '/' (folder) or '*' (fragment).", PREFIX_RULES),
    ]
    if kms:
        params.append(("KMSKeyArn", "String", "KMS key ARN if bucket/queue use SSE-KMS.", []))
    head, _tail, uses_existing = _role_wrapper(o, "AbstractIntegrationAccess")
    # Only in the template that consumes it. The create/reuse choice is made HERE, when
    # generating, so offering an unused parameter in the create variant is a question
    # with no effect — and cfn-lint rightly calls that out (W2001).
    if uses_existing:
        params.append(ROLE_MODE_PARAM)
    y += _params_block(params, o)
    y += head
    y += """            Version: '2012-10-17'
            Statement:
              - Effect: Allow
                Action: [ s3:ListBucket ]
                Resource: !Sub 'arn:${AWS::Partition}:s3:::${S3BucketName}'
                Condition:
                  StringLike:
                    's3:prefix': [ '', !Sub '${Prefix}*' ]
              - Sid: ReadOnlyTheIngestedPrefix
                Effect: Allow
                Action: [ s3:GetObject ]
                Resource: !Sub 'arn:${AWS::Partition}:s3:::${S3BucketName}/${Prefix}*'
              - Effect: Allow
                Action:
                  - sqs:ReceiveMessage
                  - sqs:DeleteMessage
                  - sqs:ChangeMessageVisibility
                  - sqs:GetQueueAttributes
                Resource: !Ref SQSQueueArn
"""
    if kms:
        y += """              - Effect: Allow
                Action: [ kms:Decrypt, kms:DescribeKey ]
                Resource: !Ref KMSKeyArn
"""
    # With an existing role there is nothing here to !GetAtt, so the ARN is built from
    # the name that was supplied.
    role_arn = ("!Sub 'arn:${AWS::Partition}:iam::${AWS::AccountId}:role/${ExistingRoleName}'"
                if uses_existing else "!GetAtt AbstractIntegrationRole.Arn")
    y += f"""
Outputs:
  AbstractIntegrationRoleArn:
    Description: Role ARN -> Abstract field role_arn
    Value: {role_arn}
  ExternalIdOut:
    Description: External ID -> Abstract field external_id
    Value: !Ref ExternalId
"""
    if uses_existing:
        y += _trust_statement_output(o)
    y += _record_output("s3_sqs_role", "R",
        ['"s3_bucket":"${S3BucketName}"', '"prefix":"${Prefix}"',
         '"sqs_queue_arn":"${SQSQueueArn}"',
         '"sqs_url":"' + SQS_URL_FROM_ARN + '"'],
        dict({"R": role_arn}, **SQS_URL_SUBS))
    name = ("abstract-s3-existing-policy-for-existing-role.yaml" if uses_existing
            else "abstract-s3-existing-role.yaml")
    return (name, y)

def validate_bucket_name(name):
    """AWS's S3 bucket naming rules, enforced HERE rather than at terraform-apply.

    The shipped Terraform module validates this too, so an illegal name previously
    surfaced as a `tofu validate` failure in the customer's pipeline — long after the
    Launchpad could have said which character was wrong.
    """
    n = str(name or "")
    if not n:
        return "A bucket name is required."
    if not 3 <= len(n) <= 63:
        return (f"'{n}' is {len(n)} characters — S3 bucket names must be 3 to 63.")
    if n != n.lower():
        return f"'{n}' has uppercase letters — S3 bucket names must be lowercase."
    if not re.match(r"^[a-z0-9][a-z0-9.\-]*[a-z0-9]$", n):
        return (f"'{n}' is not a valid S3 bucket name: use lowercase letters, digits, "
                "hyphens and dots, starting and ending with a letter or digit.")
    if ".." in n:
        return f"'{n}' contains '..', which S3 rejects."
    if re.match(r"^\d{1,3}(\.\d{1,3}){3}$", n):
        return f"'{n}' looks like an IP address, which S3 rejects."
    if n.startswith("xn--") or n.endswith("-s3alias"):
        return f"'{n}' uses a prefix/suffix S3 reserves."
    return None


def validated_sources(o):
    """The usable source rows, or a ValueError explaining exactly what to fix.

    Shared by EVERY multisource generator. It used to live only in the CloudFormation
    path, so asking for Terraform alone accepted names CloudFormation rejects — and a
    name with a space is not merely unpretty there, it is an unquoted HCL map key and
    a hard parse error. One rule, one message, whichever format is asked for.
    """
    # Rows the user hasn't filled in yet are skipped, not fatal — the UI seeds a
    # blank row, and a half-typed row should never block generating the rest.
    bad = validate_bucket_name(o.get("bucket")) if o.get("bucket") else None
    if bad:
        raise ValueError(bad)
    all_rows = o.get("sources") or []
    sources = [s for s in all_rows if s.get("name") or s.get("prefix")]
    if not sources:
        raise ValueError("Add at least one source — each needs a short name (it becomes the "
                         "queue name) and a key prefix that isolates it in the bucket, "
                         "e.g. name 'cloudtrail', prefix 'AWSLogs/'.")
    seen = {}
    for s in sources:
        nm = s.get("name", "")
        if not nm:
            raise ValueError(f"The source with prefix '{s.get('prefix')}' needs a name — "
                             "it becomes the SQS queue name.")
        if not re.match(r"^[a-z0-9][a-z0-9_-]{0,38}$", nm):
            raise ValueError(f"Source name '{nm}' can't be used as an SQS queue name. Use 1-39 "
                             "lowercase letters, digits, hyphens or underscores, starting with a "
                             "letter or digit — e.g. 'cloudtrail' or 'vpc-flow'.")
        # Two names that differ only in punctuation collapse to ONE CloudFormation
        # logical id, so the second silently overwrites the first's queue.
        k = source_key(nm)
        if k in seen:
            raise ValueError(f"Sources '{seen[k]}' and '{nm}' would produce the same "
                             f"CloudFormation resource name ({k}), so one would overwrite the "
                             "other. Make the names differ by more than punctuation.")
        seen[k] = nm
        if not s.get("prefix"):
            raise ValueError(f"Source '{nm}' needs a key prefix (e.g. 'AWSLogs/'). An empty prefix "
                             "matches the whole bucket, so it would collide with every other source.")
    finds = overlap_findings(sources)
    if finds:
        f = finds[0]
        raise ValueError(f"Sources '{f['a']}' and '{f['b']}' overlap. {f['detail']} "
                         "Narrow one prefix, or give them non-overlapping suffixes.")
    return sources


def _cfn_multisource(o, dlq, kms=False):
    """N sources → queue-per-source; routing direct|sns|eventbridge."""
    sources = validated_sources(o)
    mode = o.get("routing_mode", "direct")
    bucket_new = bool(o.get("new_bucket", False))
    y = _hdr(f"Abstract Security - multi-source S3 event routing ({mode}). One SQS queue per "
             "source (an Abstract configuration is scoped by sqs_url and nothing else), "
             "dead-letter queue and alarm per source, one cross-account role scoped per prefix.")
    params = STD_PARAMS + [("BucketName", "String",
                            "The logs bucket (created here)" if bucket_new else "The EXISTING logs bucket (referenced only).", [])]
    # C5. aws:SourceAccount on the queue/topic policy must be the account that OWNS the
    # bucket, not the account deploying this stack. In the normal enterprise shape — org
    # bucket in a log-archive account, queues deployed from security tooling — those
    # differ, S3's SendMessage is denied, and because the direct hop has no DLQ the queue
    # sits at zero while every stack and alarm reports healthy. Defaulting to the current
    # account keeps the single-account case a no-op.
    # EventBridge mode does not use it: there, the queue is written by
    # events.amazonaws.com in THIS account, not by S3 in the bucket's account, so
    # aws:SourceAccount is the deploying account and a bucket-owner parameter would be
    # dead input that reads as though cross-account were handled. (Cross-account
    # EventBridge is a bus-permissions problem, not a queue-policy one.)
    wants_owner = not bucket_new and mode != "eventbridge"
    if wants_owner:
        params.append(("BucketOwnerAccountId", "String",
                       "The account that OWNS the bucket. Leave as the default unless the "
                       "bucket lives in a different account from this stack - "
                       "aws:SourceAccount must equal it or S3 cannot write to the queues.",
                       ["Default: ''", "AllowedPattern: '^([0-9]{12})?$'"]))
    if kms:
        params.append(KMS_PARAM)
    y += _params_block(params, o)
    # CFN Default: must be a literal, so "default to the deploying account" needs a
    # Condition rather than a parameter default.
    owner_ref = "!Ref 'AWS::AccountId'"
    if wants_owner:
        y += ("\nConditions:\n  BucketIsInThisAccount: !Equals [ !Ref BucketOwnerAccountId, '' ]\n")
        owner_ref = ("!If [ BucketIsInThisAccount, !Ref 'AWS::AccountId', "
                     "!Ref BucketOwnerAccountId ]")
    y += "\nResources:"
    role_stmts = []
    notif_rules = []
    for s in sources:
        n = s["name"]; cap = source_key(n)
        pfx, sfx = s.get("prefix", ""), s.get("suffix", "")
        redrive = ""
        if dlq:
            redrive = (f"      RedrivePolicy:\n        deadLetterTargetArn: !GetAtt DeadLetterQueue{cap}.Arn\n"
                       f"        maxReceiveCount: 5\n")
        y += f"""
  Queue{cap}:
    Type: AWS::SQS::Queue
    Properties:
      QueueName: !Sub '${{AWS::StackName}}-{n}'
      VisibilityTimeout: 300
      MessageRetentionPeriod: 345600
      ReceiveMessageWaitTimeSeconds: 20
      SqsManagedSseEnabled: true
{redrive}"""
        if dlq:
            y += _dlq_resources(n, cap, alarm=True, alarm_topic=o.get("alarm_topic", ""))
        role_stmts.append((cap, pfx))
        if mode == "direct":
            rules = f"""              Filter:
                S3Key:
                  Rules:
                    - Name: prefix
                      Value: '{pfx}'"""
            if sfx:
                rules += f"""
                    - Name: suffix
                      Value: '{sfx}'"""
            notif_rules.append((cap, rules))
            y += f"""
  QueuePolicy{cap}:
    Type: AWS::SQS::QueuePolicy
    Properties:
      Queues: [ !Ref Queue{cap} ]
      PolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Sid: AllowS3ToSend
            Effect: Allow
            Principal:
              Service: s3.amazonaws.com
            Action: sqs:SendMessage
            Resource: !GetAtt Queue{cap}.Arn
            Condition:
              ArnLike:
                'aws:SourceArn': !Sub 'arn:${{AWS::Partition}}:s3:::${{BucketName}}'
              StringEquals:
                'aws:SourceAccount': {owner_ref}
"""
        elif mode == "sns":
            # SNS MessageBody filter — matches the URL-ENCODED key inside the native S3 envelope.
            wild = f'"{pfx}*{sfx or ""}"' if sfx else f'"{pfx}*"'
            y += f"""
  QueuePolicy{cap}:
    Type: AWS::SQS::QueuePolicy
    Properties:
      Queues: [ !Ref Queue{cap} ]
      PolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Sid: AllowSnsToSend
            Effect: Allow
            Principal:
              Service: sns.amazonaws.com
            Action: sqs:SendMessage
            Resource: !GetAtt Queue{cap}.Arn
            Condition:
              ArnEquals:
                'aws:SourceArn': !Ref FanoutTopic

  Subscription{cap}:
    Type: AWS::SNS::Subscription
    Properties:
      TopicArn: !Ref FanoutTopic
      Protocol: sqs
      Endpoint: !GetAtt Queue{cap}.Arn
      RawMessageDelivery: true
      FilterPolicyScope: MessageBody
      FilterPolicy:
        Records:
          s3:
            object:
              key:
                - wildcard: {wild}
"""
        elif mode == "eventbridge":
            key_rule = f'{{"wildcard": "{pfx}*{sfx}"}}' if sfx else f'{{"prefix": "{pfx}"}}'
            y += f"""
  QueuePolicy{cap}:
    Type: AWS::SQS::QueuePolicy
    Properties:
      Queues: [ !Ref Queue{cap} ]
      PolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Sid: AllowEventBridgeToSend
            Effect: Allow
            Principal:
              Service: events.amazonaws.com
            Action: sqs:SendMessage
            Resource: !GetAtt Queue{cap}.Arn
            Condition:
              ArnEquals:
                'aws:SourceArn': !GetAtt Rule{cap}.Arn

  Rule{cap}:
    Type: AWS::Events::Rule
    Properties:
      Name: !Sub '${{AWS::StackName}}-{n}'
      Description: 'Route {n} objects to its queue, reshaped to the native S3 envelope (correct for every Abstract integration).'
      EventPattern: !Sub |
        {{
          "source": ["aws.s3"],
          "detail-type": ["Object Created"],
          "detail": {{
            "bucket": {{"name": ["${{BucketName}}"]}},
            "object": {{
              "key": [{key_rule}]
            }}
          }}
        }}
      State: ENABLED
      Targets:
        - Id: {n}
          Arn: !GetAtt Queue{cap}.Arn
          # InputTemplate is a literal string (no !Sub), so CFN intrinsics would be
          # emitted verbatim into the event. bucket.arn here is cosmetic — the parser
          # reads bucket.name and object.key — so a fixed partition is safe.
          InputTransformer:
            InputPathsMap:
              bucket: '$.detail.bucket.name'
              key: '$.detail.object.key'
              region: '$.region'
              time: '$.time'
            InputTemplate: |
              {{"Records":[{{"eventVersion":"2.1","eventSource":"aws:s3","awsRegion":"<region>","eventTime":"<time>","eventName":"ObjectCreated:Put","s3":{{"s3SchemaVersion":"1.0","bucket":{{"name":"<bucket>","arn":"arn:aws:s3:::<bucket>"}},"object":{{"key":"<key>"}}}}}}]}}
"""
            if dlq:
                y += f"""          DeadLetterConfig:
            Arn: !GetAtt DeadLetterQueue{cap}.Arn
"""
    if mode == "sns":
        y += """
  FanoutTopic:
    Type: AWS::SNS::Topic
    Properties:
      TopicName: !Sub '${AWS::StackName}-fanout'

  FanoutTopicPolicy:
    Type: AWS::SNS::TopicPolicy
    Properties:
      Topics: [ !Ref FanoutTopic ]
      PolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Sid: AllowS3ToPublish
            Effect: Allow
            Principal:
              Service: s3.amazonaws.com
            Action: sns:Publish
            Resource: !Ref FanoutTopic
            Condition:
              ArnLike:
                'aws:SourceArn': !Sub 'arn:${AWS::Partition}:s3:::${BucketName}'
              StringEquals:
                'aws:SourceAccount': """ + owner_ref + """
"""
    if dlq and mode == "eventbridge":
        # EventBridge target DLQ needs its own queue policy for events.amazonaws.com
        for s in sources:
            cap = source_key(s["name"])
            y += f"""
  DlqPolicy{cap}:
    Type: AWS::SQS::QueuePolicy
    Properties:
      Queues: [ !Ref DeadLetterQueue{cap} ]
      PolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Sid: AllowRuleToDeadLetter
            Effect: Allow
            Principal:
              Service: events.amazonaws.com
            Action: sqs:SendMessage
            Resource: !GetAtt DeadLetterQueue{cap}.Arn
            Condition:
              ArnEquals:
                'aws:SourceArn': !GetAtt Rule{cap}.Arn
"""
    # role: ListBucket on bucket, GetObject per prefix, SQS per queue
    y += "\n  AbstractIntegrationRole:\n    Type: AWS::IAM::Role\n    Properties:\n" + TRUST_YAML
    y += """      Policies:
        - PolicyName: AbstractIntegrationAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Effect: Allow
                Action: [ s3:ListBucket ]
                Resource: !Sub 'arn:${AWS::Partition}:s3:::${BucketName}'
"""
    # Scope the listing to the prefixes this stack actually ingests. This matters most
    # HERE: multisource exists because one bucket holds several log types, so an
    # unconditioned ListBucket lets the role enumerate every other source's keys —
    # the exact thing the prefix split was set up to prevent.
    _lp = [p for _, p in role_stmts if p]
    if _lp:
        y += "                Condition:\n                  StringLike:\n"
        y += ("                    's3:prefix': [ '', "
              + ", ".join(f"'{p}*'" for p in sorted(set(_lp))) + " ]\n")
    for cap, pfx in role_stmts:
        y += f"""              - Effect: Allow
                Action: [ s3:GetObject ]
                Resource: !Sub 'arn:${{AWS::Partition}}:s3:::${{BucketName}}/{pfx}*'
"""
    y += """              - Effect: Allow
                Action:
                  - sqs:ReceiveMessage
                  - sqs:DeleteMessage
                  - sqs:ChangeMessageVisibility
                  - sqs:GetQueueAttributes
                Resource:
"""
    for cap, _ in role_stmts:
        y += f"                  - !GetAtt Queue{cap}.Arn\n"
    if kms:
        y += KMS_ROLE_STATEMENT
    y += "\nOutputs:\n"
    y += """  AbstractIntegrationRoleArn:
    Description: Role ARN -> Abstract field role_arn (shared by all sources)
    Value: !GetAtt AbstractIntegrationRole.Arn
  ExternalIdOut:
    Description: External ID -> Abstract field external_id
    Value: !Ref ExternalId
"""
    for s in sources:
        cap = source_key(s["name"])
        y += f"""  QueueUrl{cap}:
    Description: '{s["name"]} -> Abstract field sqs_url'
    Value: !Ref Queue{cap}
  QueueArn{cap}:
    Description: '{s["name"]} -> Abstract field sqs_queue_arn'
    Value: !GetAtt Queue{cap}.Arn
"""
    if mode == "direct":
        note = ("Attach the QueueConfigurations to the bucket with the generated CLI script "
                "(read-merge-write; a raw put REPLACES every existing notification).")
        y += f"""  ManualStep:
    Description: REQUIRED next step
    Value: '{note}'
"""
    if kms:
        # The service that PUTS the message on the queue differs by routing mode, and it
        # is that principal — not the role — that needs GenerateDataKey* in the key policy.
        y += _kms_producer_note({"direct": "s3.amazonaws.com",
                                 "sns": "sns.amazonaws.com",
                                 "eventbridge": "events.amazonaws.com"}.get(mode, "s3.amazonaws.com"))
    if mode == "sns":
        # Without this the stack is complete and NOTHING flows: CloudFormation created
        # the topic, the subscriptions and the queues, but the BUCKET still has no
        # notification pointing at the topic — and CFN cannot add one to a pre-existing
        # bucket. Every other routing mode said so; sns silently did not.
        y += """  ManualStep:
    Description: REQUIRED next step
    Value: !Sub 'Attach the S3 -> SNS notification to the bucket: the topic (${FanoutTopic}) and all
      subscriptions exist, but the bucket still notifies nothing. Merge a TopicConfiguration into the
      bucket via get-bucket-notification-configuration -> edit -> put (a raw put REPLACES every
      existing rule; the Launchpad CLI script merges QueueConfigurations only, not topics), or use
      the S3 console (Properties -> Event notifications), which merges. Until this is done the
      queues stay empty and the configuration validates green with zero events.'
"""
    if mode == "eventbridge":
        y += """  ManualStep:
    Description: REQUIRED next step
    Value: 'Enable EventBridge on the bucket WITHOUT dropping existing rules: aws s3api get-bucket-notification-configuration > n.json, add "EventBridgeConfiguration": {} to it (jq: .EventBridgeConfiguration = {}), then put-bucket-notification-configuration --notification-configuration file://n.json. The shipped Terraform module prints this exact merge in its manual_bucket_steps output. Once on, S3 sends ALL event types to the bus.'
"""
    # Multisource has one queue PER SOURCE, so a single top-level sqs_url would be a
    # lie. The record instead carries the sources array — the same shape the DevOps lane
    # exports — with each source's queue resolved from its own stack outputs.
    src_json, src_subs = [], {"R": "!GetAtt AbstractIntegrationRole.Arn"}
    for s in sources:
        cap = source_key(s["name"])
        src_subs[f"U{cap}"] = f"!Ref Queue{cap}"
        src_subs[f"A{cap}"] = f"!GetAtt Queue{cap}.Arn"
        src_json.append(
            '{"name":"%s","prefix":"%s","suffix":"%s","dataformat":"%s",'
            '"sqs_url":"${U%s}","sqs_queue_arn":"${A%s}"}'
            % (s["name"], s.get("prefix", ""), s.get("suffix", ""),
               s.get("dataformat", "json"), cap, cap))
    y += _record_output("s3_sqs_role", "R",
                        ['"s3_bucket":"${BucketName}"'],
                        src_subs,
                        tail='"sources":[%s]' % ",".join(src_json))
    return (f"abstract-multisource-{mode}.yaml", y)

def _cfn_crossaccount(o, kms):
    """Bucket in account A, queue in account B, role assumed into C.

    Three separately-owned artifacts, because three different people deploy them.
    The trap this closes: aws:SourceAccount on the queue policy must be the BUCKET
    OWNER's account, not the deployer's — get it wrong and validate PASSES, then
    GetObject 403s and the DLQ fills after maxReceiveCount. Nothing in the loud
    path tells you.
    """
    y = _hdr("Abstract Security - CROSS-ACCOUNT S3 + SQS. Deploy the ROLE stack in the account "
             "that will assume (C). The bucket policy (account A) and queue policy (account B) "
             "are emitted as separate documents because different teams own them - all three "
             "legs must exist or the read fails at GetObject, AFTER validate has already passed.")
    params = STD_PARAMS + [
        ("S3BucketName", "String", "Bucket holding the logs (lives in the BUCKET OWNER account).", []),
        ("BucketOwnerAccountId", "String",
         "The account that OWNS the bucket. This is what aws:SourceAccount must equal on the "
         "queue policy - NOT the account you are deploying into. Getting this wrong is silent.",
         ["AllowedPattern: '^[0-9]{12}$'"]),
        ("SQSQueueArn", "String", "ARN of the notification queue (may live in a third account).", []),
        ("Prefix", "String", "Key prefix to scope the read grant. Must end with '/' (folder) "
                             "or '*' (fragment).", PREFIX_RULES),
    ]
    if kms:
        params.append(("KMSKeyArn", "String", "CMK ARN if the bucket or queue is SSE-KMS encrypted.", []))
    y += _params_block(params, o)
    y += "\nResources:\n  AbstractIntegrationRole:\n    Type: AWS::IAM::Role\n    Properties:\n" + TRUST_YAML
    y += """      Policies:
        - PolicyName: AbstractCrossAccountAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Sid: ListTheBucket
                Effect: Allow
                Action: [ s3:ListBucket ]
                Resource: !Sub 'arn:${AWS::Partition}:s3:::${S3BucketName}'
                Condition:
                  StringLike:
                    's3:prefix': [ '', !Sub '${Prefix}*' ]
                  StringEquals:
                    's3:ExpectedBucketOwner': !Ref BucketOwnerAccountId
              - Sid: ReadOnlyTheIngestedPrefix
                Effect: Allow
                Action: [ s3:GetObject ]
                Resource: !Sub 'arn:${AWS::Partition}:s3:::${S3BucketName}/${Prefix}*'
                Condition:
                  StringEquals:
                    's3:ExpectedBucketOwner': !Ref BucketOwnerAccountId
              - Sid: ConsumeTheNotificationQueue
                Effect: Allow
                Action:
                  - sqs:ReceiveMessage
                  - sqs:DeleteMessage
                  - sqs:ChangeMessageVisibility
                  - sqs:GetQueueAttributes
                Resource: !Ref SQSQueueArn
"""
    if kms:
        y += """              - Sid: DecryptTheObjects
                Effect: Allow
                Action: [ kms:Decrypt, kms:DescribeKey ]
                Resource: !Ref KMSKeyArn
"""
    y += """
Outputs:
  AbstractIntegrationRoleArn:
    Description: Role ARN -> deployment record field role_arn
    Value: !GetAtt AbstractIntegrationRole.Arn
  ExternalIdOut:
    Description: External ID -> deployment record field external_id
    Value: !Ref ExternalId
  BucketPolicyRequired:
    Description: REQUIRED - the bucket owner must add the companion bucket policy
    Value: !Sub
      - 'Account ${BucketOwnerAccountId} must allow ${R} to s3:GetObject and s3:ListBucket on ${S3BucketName}. Cross-account access needs an Allow in BOTH the role policy (this stack) and the bucket policy (theirs).'
      - { R: !GetAtt AbstractIntegrationRole.Arn }
""" + _record_output("s3_sqs_role", "R",
        ['"s3_bucket":"${S3BucketName}"', '"prefix":"${Prefix}"',
         '"sqs_queue_arn":"${SQSQueueArn}"',
         '"sqs_url":"' + SQS_URL_FROM_ARN + '"',
         '"bucket_owner_account":"${BucketOwnerAccountId}"'],
        dict({"R": "!GetAtt AbstractIntegrationRole.Arn"}, **SQS_URL_SUBS))
    return ("abstract-crossaccount-role.yaml", y)


def partition_for(o):
    """The AWS partition these documents belong in.

    Resource policies are static JSON handed to another account's owner — there is no
    `${AWS::Partition}` to lean on, so the value has to be resolved here. The role ARN
    is authoritative when present (it came from a real stack output); otherwise the
    region prefix decides. Getting this wrong in aws-us-gov/aws-cn is silent: the
    bucket policy is rejected outright, and an identity policy naming a non-existent
    partition simply matches nothing.
    """
    arn = str(o.get("role_arn") or "")
    m = re.match(r"arn:([a-z0-9\-]+):", arn)
    if m:
        return m.group(1)
    region = str(o.get("region") or "")
    if region.startswith("us-gov-"):
        return "aws-us-gov"
    if region.startswith("cn-"):
        return "aws-cn"
    return "aws"


def gen_crossaccount_policies(o):
    """The two companion documents the role stack cannot create — they belong to
    other accounts. Emitted as separate files so each can be handed to its owner."""
    b = o.get("bucket", "<BUCKET>")
    owner = o.get("bucket_owner_account", "<BUCKET_OWNER_ACCOUNT_ID>")
    role = o.get("role_arn", "<ABSTRACT_ROLE_ARN_FROM_STACK_OUTPUT>")
    prefix = o.get("prefix", "")
    queue_arn = o.get("sqs_queue_arn", "<SQS_QUEUE_ARN>")
    P = partition_for(o)
    bucket_policy = {
        "Version": "2012-10-17",
        "Statement": [
            {"Sid": "AbstractListBucket", "Effect": "Allow",
             "Principal": {"AWS": role}, "Action": "s3:ListBucket",
             "Resource": f"arn:{P}:s3:::{b}"},
            {"Sid": "AbstractReadIngestedPrefix", "Effect": "Allow",
             "Principal": {"AWS": role}, "Action": "s3:GetObject",
             "Resource": f"arn:{P}:s3:::{b}/{prefix}*"},
        ],
    }
    queue_policy = {
        "Version": "2012-10-17",
        "Statement": [{
            "Sid": "AllowThisBucketToNotify", "Effect": "Allow",
            "Principal": {"Service": "s3.amazonaws.com"},
            "Action": "sqs:SendMessage", "Resource": queue_arn,
            "Condition": {
                "ArnLike": {"aws:SourceArn": f"arn:{P}:s3:::{b}"},
                # THE trap: the bucket OWNER's account, not whoever runs this.
                "StringEquals": {"aws:SourceAccount": owner},
            },
        }],
    }
    doc = f"""# Cross-account companion policies — NOT deployable by the role stack
#
# Three accounts, three owners, three legs. AWS requires an Allow in BOTH the
# identity policy (the role stack) AND the resource policy (these) — a role policy
# alone is never sufficient cross-account.
#
#   A · bucket owner  ({owner})  -> applies bucket-policy.json
#   B · queue owner                -> applies queue-policy.json
#   C · role account               -> deploys abstract-crossaccount-role.yaml
#
# Partition: arn:{P}: — resolved from the role ARN/region, not assumed. In
# aws-us-gov / aws-cn a policy naming the wrong partition is REJECTED (bucket) or
# silently matches nothing (identity).
#
# If the bucket policy is missing, `validate` still PASSES (it only proves
# AssumeRole). The failure appears later as GetObject 403, and the messages
# dead-letter after maxReceiveCount. A DLQ alarm firing while validate is green
# is the signature of exactly this.

# ─── 1. bucket-policy.json — applied by the BUCKET OWNER, account {owner}
#     aws s3api get-bucket-policy --bucket {b} --query Policy --output text > existing.json
#       ^ do this FIRST: put-bucket-policy REPLACES the whole policy. Merge, don't clobber.
#     aws s3api put-bucket-policy --bucket {b} --policy file://bucket-policy.json
#
# ─── 2. queue-policy.json — applied by the QUEUE OWNER
#     The SQS Policy attribute is a JSON *string* inside an attributes map, so the
#     document has to be embedded as a string — not passed as raw JSON:
#
#       python3 -c "import json,sys; \\
#         json.dump({{'Policy': open('queue-policy.json').read()}}, sys.stdout)" > queue-attrs.json
#       aws sqs set-queue-attributes --queue-url <URL> --attributes file://queue-attrs.json
#
#     (`--attributes Policy=\"$(cat queue-policy.json)\"` looks equivalent and is not:
#      the shell splits on the commas inside the JSON.)
#
# ─── 3. Verify all three legs before declaring success
#   aws s3api get-bucket-policy --bucket {b}            # leg A present?
#   aws sqs get-queue-attributes --queue-url <URL> --attribute-names Policy
#   aws sts assume-role --role-arn {role} --external-id <ID> --role-session-name t
#
# The two policy documents are shipped as their own files alongside this one.
"""
    return [
        ("crossaccount-READ-ME-FIRST.txt", doc),
        ("bucket-policy.json", json.dumps(bucket_policy, indent=2) + "\n"),
        ("queue-policy.json", json.dumps(queue_policy, indent=2) + "\n"),
    ]


def _cfn_s3_export(o, kms):
    """s3_export_role — S3 read with NO queue (S3 Export, Devo S3).

    A distinct template in the platform docs, not a variant of the S3+SQS one: there is
    no SQSQueueArn parameter and no queue permissions, so reusing the s3_sqs_role
    template here would grant SQS rights that are never used and demand a queue that
    does not exist.
    """
    y = _hdr("Abstract Security - S3 EXPORT role (family s3_export_role). Grants read on a "
             "bucket/prefix with NO SQS queue - Abstract lists and polls the bucket itself. "
             "Used by 'S3 Export' and 'Devo S3'.")
    params = STD_PARAMS + [
        ("S3BucketName", "String",
         "Bucket to read. One bucket only - a wildcard is rejected, because '*' here would "
         "grant s3 GetObject on every bucket in the account. Deploy once per bucket instead.",
         ["AllowedPattern: '^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$'"]),
        ("Prefix", "String", "Key prefix to scope the read grant. Empty = the whole bucket. "
                             "Must end with '/' (folder) or '*' (fragment).", PREFIX_RULES),
    ]
    if kms:
        params.append(KMS_PARAM)
    y += _params_block(params, o)
    y += "\nResources:\n  AbstractIntegrationRole:\n    Type: AWS::IAM::Role\n    Properties:\n" + TRUST_YAML
    y += """      Policies:
        - PolicyName: AbstractS3ExportAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Sid: ListTheBucket
                Effect: Allow
                Action: [ s3:ListBucket ]
                Resource: !Sub 'arn:${AWS::Partition}:s3:::${S3BucketName}'
                Condition:
                  StringLike:
                    's3:prefix': [ '', !Sub '${Prefix}*' ]
              - Sid: ReadOnlyTheIngestedPrefix
                Effect: Allow
                Action: [ s3:GetObject ]
                Resource: !Sub 'arn:${AWS::Partition}:s3:::${S3BucketName}/${Prefix}*'
"""
    if kms:
        y += KMS_ROLE_STATEMENT
    y += """
Outputs:
  AbstractIntegrationRoleArn:
    Description: Role ARN -> Abstract field role_arn
    Value: !GetAtt AbstractIntegrationRole.Arn
  ExternalIdOut:
    Description: External ID -> Abstract field external_id
    Value: !Ref ExternalId
  BucketName:
    Description: Bucket -> Abstract field s3_bucket
    Value: !Ref S3BucketName
  DeploymentRecord:
    Description: >-
      THE HANDOFF. Copy this ONE value back to whoever holds the Abstract API key -
      it carries every field they need. No retyping.
    Value: !Sub
      - '{"handoff_version":"1.0","template_family":"s3_export_role","aws":{"region":"${AWS::Region}","role_arn":"${R}","external_id":"${ExternalId}","s3_bucket":"${S3BucketName}","prefix":"${Prefix}","stack_name":"${AWS::StackName}"}}'
      - { R: !GetAtt AbstractIntegrationRole.Arn }
"""
    if kms:
        y += _kms_producer_note("s3.amazonaws.com")
    return ("abstract-s3-export-role.yaml", y)


def _cfn_cwlogs(o):
    y = _hdr("Abstract Security - IAM role for the AWS CloudWatch Logs source (family "
             "cloudwatch_logs_api_role). Abstract assumes this role and pulls from the "
             "CloudWatch Logs API. No S3, no SQS.")
    y += _params_block(STD_PARAMS + [
        ("LogGroupName", "String", "Log group to grant read access to (use * for all - broad).", []),
    ], o)
    y += "\nResources:\n  AbstractCloudWatchLogsIntegrationRole:\n    Type: AWS::IAM::Role\n    Properties:\n" + TRUST_YAML
    y += """      Policies:
        - PolicyName: AbstractCloudWatchLogsIntegrationAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Effect: Allow
                Action:
                  - logs:DescribeLogStreams
                  - logs:GetLogEvents
                Resource:
                  - !Sub 'arn:${AWS::Partition}:logs:${AWS::Region}:${AWS::AccountId}:log-group:${LogGroupName}'
                  - !Sub 'arn:${AWS::Partition}:logs:${AWS::Region}:${AWS::AccountId}:log-group:${LogGroupName}:log-stream:*'
              - Effect: Allow
                Action: [ logs:DescribeLogGroups ]
                Resource: !Sub 'arn:${AWS::Partition}:logs:${AWS::Region}:${AWS::AccountId}:log-group:*'

Outputs:
  AbstractCloudWatchLogsIntegrationRoleArn:
    Description: Role ARN -> Abstract field role_arn
    Value: !GetAtt AbstractCloudWatchLogsIntegrationRole.Arn
  ExternalIdOut:
    Description: External ID -> Abstract field external_id
    Value: !Ref ExternalId
""" + _record_output("cloudwatch_logs_api_role", "R", ['"log_group_name":"${LogGroupName}"'],
                     {"R": "!GetAtt AbstractCloudWatchLogsIntegrationRole.Arn"})
    return ("abstract-cloudwatch-logs-role.yaml", y)

def _cfn_cwmetrics(o):
    y = _hdr("Abstract Security - IAM role for the AWS CloudWatch Metrics source (family "
             "cloudwatch_metrics_api_role). Read-only: CloudWatch metrics + RDS descriptions.")
    y += _params_block(STD_PARAMS, o)
    y += "\nResources:\n  AbstractCloudWatchMetricsIntegrationRole:\n    Type: AWS::IAM::Role\n    Properties:\n" + TRUST_YAML
    y += """      Policies:
        - PolicyName: AbstractCloudWatchMetricsAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Effect: Allow
                Action: [ cloudwatch:GetMetricStatistics, cloudwatch:ListMetrics ]
                Resource: '*'
              # CloudWatch metric reads cannot be resource-scoped, but the RDS
              # enumeration CAN — matching the TF/CLI/Ansible outputs.
              - Effect: Allow
                Action: [ rds:DescribeDBInstances ]
                Resource: !Sub 'arn:${AWS::Partition}:rds:${AWS::Region}:${AWS::AccountId}:db:*'

Outputs:
  AbstractCloudWatchMetricsIntegrationRoleArn:
    Description: Role ARN -> Abstract field role_arn
    Value: !GetAtt AbstractCloudWatchMetricsIntegrationRole.Arn
  ExternalIdOut:
    Description: External ID -> Abstract field external_id
    Value: !Ref ExternalId
""" + _record_output("cloudwatch_metrics_api_role", "R", [],
                     {"R": "!GetAtt AbstractCloudWatchMetricsIntegrationRole.Arn"})
    return ("abstract-cloudwatch-metrics-role.yaml", y)

def _cfn_kinesis(o, kms):
    y = _hdr("Abstract Security - IAM role for the AWS Kinesis source (family kinesis_role). "
             "Read-only access to one stream.")
    params = STD_PARAMS + [("KinesisStreamName", "String", "Stream to read.", [])]
    if kms:
        params.append(("KMSKeyArn", "String", "KMS key ARN if the stream is encrypted.", []))
    y += _params_block(params, o)
    y += "\nResources:\n  AbstractKinesisIntegrationRole:\n    Type: AWS::IAM::Role\n    Properties:\n" + TRUST_YAML
    y += """      Policies:
        - PolicyName: AbstractKinesisAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Effect: Allow
                Action: [ kinesis:DescribeStream, kinesis:GetRecords, kinesis:GetShardIterator, kinesis:ListShards ]
                Resource: !Sub 'arn:${AWS::Partition}:kinesis:${AWS::Region}:${AWS::AccountId}:stream/${KinesisStreamName}'
"""
    if kms:
        y += """              - Effect: Allow
                Action: [ kms:Decrypt, kms:DescribeKey ]
                Resource: !Ref KMSKeyArn
"""
    y += """
Outputs:
  AbstractKinesisIntegrationRoleArn:
    Description: Role ARN -> Abstract field role_arn
    Value: !GetAtt AbstractKinesisIntegrationRole.Arn
  ExternalIdOut:
    Description: External ID -> Abstract field external_id
    Value: !Ref ExternalId
""" + _record_output("kinesis_role", "R", ['"stream_name":"${KinesisStreamName}"'],
                     {"R": "!GetAtt AbstractKinesisIntegrationRole.Arn"})
    return ("abstract-kinesis-role.yaml", y)

def _cfn_sqs(o, kms):
    y = _hdr("Abstract Security - IAM role for the AWS SQS source (family sqs_role). Read-only "
             "consume of one existing queue (e.g. fed by SNS or an existing S3 notification).")
    params = STD_PARAMS + [("SQSQueueArn", "String", "ARN of the existing queue Abstract consumes.", [])]
    if kms:
        params.append(("KMSKeyArn", "String", "KMS key ARN if the queue is SSE-KMS encrypted.", []))
    y += _params_block(params, o)
    y += "\nResources:\n  AbstractSQSIntegrationRole:\n    Type: AWS::IAM::Role\n    Properties:\n" + TRUST_YAML
    y += """      Policies:
        - PolicyName: AbstractSQSAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Effect: Allow
                Action: [ sqs:ReceiveMessage, sqs:DeleteMessage, sqs:ChangeMessageVisibility, sqs:GetQueueAttributes, sqs:GetQueueUrl ]
                Resource: !Ref SQSQueueArn
"""
    if kms:
        y += """              - Effect: Allow
                Action: [ kms:Decrypt, kms:DescribeKey ]
                Resource: !Ref KMSKeyArn
"""
    y += """
Outputs:
  AbstractSQSIntegrationRoleArn:
    Description: Role ARN -> Abstract field role_arn
    Value: !GetAtt AbstractSQSIntegrationRole.Arn
  ExternalIdOut:
    Description: External ID -> Abstract field external_id
    Value: !Ref ExternalId
""" + _record_output("sqs_role", "R",
                     ['"sqs_queue_arn":"${SQSQueueArn}"',
                      '"sqs_url":"' + SQS_URL_FROM_ARN + '"'],
                     dict({"R": "!GetAtt AbstractSQSIntegrationRole.Arn"}, **SQS_URL_SUBS))
    return ("abstract-sqs-role.yaml", y)

# ─────────────────────────────────────────────────────────────────────────────
# Terraform + CLI generation
# ─────────────────────────────────────────────────────────────────────────────
def source_key(name):
    """The CloudFormation logical-name suffix for a source, e.g. "vpc flow logs" ->
    "VpcFlowLogs".

    ONE definition, used by every generator AND returned to the UI as `source_keys`
    so the browser never re-derives it. The two sides previously computed this
    independently (Python `.title()` vs a JS `cap()`), and they disagreed for any
    multi-word or mixed-case name — which silently produced a configuration with an
    EMPTY sqs_url, because the queue lookup missed.
    """
    return re.sub(r"[^A-Za-z0-9]", "", str(name or "").title()) or "Source"


def gen_tf(scenario, o):
    if scenario == "multisource":
        # Same validation CloudFormation applies — a name that is not a legal queue
        # name is also not a legal bare HCL key.
        srcs = validated_sources(o)
        # Quoted keys, and `=` aligned across the block: `terraform fmt -check` aligns
        # consecutive attributes, and the GitHub Actions workflow this app generates
        # runs exactly that check.
        width = max((len(json.dumps(str(s.get("name", "")))) for s in srcs), default=0)
        src_lines = ""
        for s in srcs:
            extra = f', suffix = "{s["suffix"]}"' if s.get("suffix") else ""
            integ = s.get("integration", "default.aws_s3_sqs_source.1_2_0")
            key = json.dumps(str(s.get("name", "")))
            src_lines += (f'    {key.ljust(width)} = {{ prefix = "{s["prefix"]}"{extra}, '
                          f'integration = "{integ}", dataformat = "{s.get("dataformat", "json")}" }}\n')
        tf = f'''# Abstract multi-source S3 event routing — instantiates the validated module
# from the Launchpad repository's templates_tf/ directory. Running from the portable
# .pyz? Ask whoever sent you the Launchpad for the templates_tf/ folder (it is not
# embedded in the .pyz) and place it next to this file before `terraform init`.
# routing_mode: direct | sns | eventbridge.
provider "aws" {{ region = "{o.get("region", "us-east-1")}" }}

module "abstract_routing" {{
  source                     = "./templates_tf"
  routing_mode               = "{o.get("routing_mode", "direct")}"
  bucket_name                = "{o.get("bucket", "")}"
  manage_bucket_notification = {str(bool(o.get("manage_notification", False))).lower()}
  abstract_aws_account_id    = var.abstract_aws_account_id
  external_id                = var.external_id
{"  kms_key_arn                = \"" + o["kms_key_arn"] + "\"\n" if o.get("kms_key_arn") else ""}
  sources = {{
{src_lines}  }}
}}

variable "abstract_aws_account_id" {{
  type        = string
  description = "Your tenant's Abstract-managed AWS account (12 digits). PER-TENANT."
}}

variable "external_id" {{
  type        = string
  sensitive   = true
  description = "sts:ExternalId for the trust condition. Minted by the Security team."
}}

output "deployment_record" {{
  value       = module.abstract_routing
  description = "Paste into the Launchpad's Security lane"
}}
'''
        return ("main.tf", tf)
    # single-source role-only HCL
    fam_map = {"s3-existing": "s3sqs", "cloudwatch-logs": "cwlogs", "cloudwatch-metrics": "cwmetrics",
               "kinesis": "kinesis", "sqs": "sqs", "s3-new": "s3sqs", "s3-export": "s3export"}
    fam = fam_map.get(scenario, "s3sqs")
    # ${data.aws_partition.cur.partition}, not a hardcoded "aws" — GovCloud and China
    # partitions otherwise fail at apply with no useful message.
    trust = hcl_value({"Version": "2012-10-17", "Statement": [{"Effect": "Allow",
             "Principal": {"AWS": "arn:${data.aws_partition.cur.partition}:iam::"
                                  "${var.abstract_aws_account_id}:root"},
             "Action": "sts:AssumeRole",
             "Condition": {"StringEquals": {"sts:ExternalId": "${var.external_id}"}}}]})
    perms = hcl_value(json.loads(_perms_json(fam, o)))
    # HCL single-line blocks take exactly ONE argument — `{ a = 1, b = 2 }` is a
    # parse error, not a style choice. Multi-line for anything with two attributes.
    tf = f'''# Abstract {fam} cross-account role — terraform apply, then `terraform output`
variable "abstract_aws_account_id" {{
  type        = string
  description = "Your tenant's Abstract-managed AWS account (12 digits). PER-TENANT."
}}

variable "external_id" {{
  type        = string
  sensitive   = true
  description = "sts:ExternalId for the trust condition. Minted by the Security team."
}}

data "aws_caller_identity" "me" {{}}
data "aws_region" "cur" {{}}
data "aws_partition" "cur" {{}}

resource "aws_iam_role" "abstract" {{
  name               = "{o.get("role_name", "AbstractIntegrationRole")}"
  assume_role_policy = jsonencode({trust})
}}

resource "aws_iam_role_policy" "abstract" {{
  name   = "AbstractAccess"
  role   = aws_iam_role.abstract.id
  policy = jsonencode({perms})
}}

output "role_arn" {{
  value       = aws_iam_role.abstract.arn
  description = "Paste into the deployment record as role_arn"
}}

output "external_id" {{
  value     = var.external_id
  sensitive = true
}}
'''
    return ("role.tf", tf)

def hcl_value(v):
    """Render a Python value as a `terraform fmt`-canonical inline HCL expression.

    `jsonencode(<json.dumps output>)` parses fine but is NOT canonically formatted:
    Terraform writes object attributes as `"k" : v` (spaces around the colon) and pads
    the braces. The GitHub Actions workflow this app generates runs `terraform fmt
    -check`, so emitting JSON spacing makes the customer's very first CI run fail on
    our own file. Producing canonical text here keeps that pipeline green without
    requiring terraform to be installed at generation time.
    """
    if isinstance(v, dict):
        if not v:
            return "{}"
        return "{ " + ", ".join(f"{json.dumps(str(k))} : {hcl_value(x)}"
                                for k, x in v.items()) + " }"
    if isinstance(v, (list, tuple)):
        if not v:
            return "[]"
        return "[" + ", ".join(hcl_value(x) for x in v) + "]"
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return "null"
    if isinstance(v, (int, float)):
        return json.dumps(v)
    return json.dumps(str(v))


# How the account/region/partition placeholders are written, per output format.
# _perms_json used to emit TERRAFORM interpolation unconditionally and each other
# generator string-replaced a subset back out — so `${data.aws_partition.cur.partition}`
# and literal <ACCOUNT_ID> reached the CLI's and Ansible's IAM policy documents, where
# `aws iam put-role-policy` rejects them outright (MalformedPolicyDocument) or the role
# silently matches nothing. The flavor is now an argument, so there is nothing to strip.
PERMS_FLAVORS = {
    # terraform: real HCL data-source references, resolved at apply time
    "tf":    {"partition": "${data.aws_partition.cur.partition}",
              "account":   "${data.aws_caller_identity.me.account_id}",
              "region":    "${data.aws_region.cur.name}"},
    # shell: variables the generated script assigns from `aws sts get-caller-identity`
    "shell": {"partition": "$PARTITION", "account": "$ACCT", "region": "$REGION"},
    # ansible: Jinja facts the playbook registers before writing the policy
    "jinja": {"partition": "{{ aws_partition }}", "account": "{{ aws_account_id }}",
              "region":    "{{ aws_region }}"},
}

def _kms_statement(o, flavor):
    """The role's read-side KMS grant, or None when no customer key is in play.

    Emitted from _perms_json so EVERY format gets it — the CFN path adds its own
    parameterised version. Without this, Terraform/CLI/Ansible produced a role that
    could assume and list but never decrypt, which fails only at GetObject time.
    """
    if not (o.get("kms") or o.get("kms_key_arn_param") or o.get("kms_key_arn")):
        return None
    key = o.get("kms_key_arn") or {
        "shell": "$KMS_KEY_ARN", "jinja": "{{ kms_key_arn }}",
    }.get(flavor, "<KMS_KEY_ARN>")
    return {"Sid": "DecryptSourceObjects", "Effect": "Allow",
            "Action": ["kms:Decrypt", "kms:DescribeKey"], "Resource": key}


def _perms_json(fam, o, flavor="tf"):
    """Least-privilege permission policy per family, partition-aware.

    Two things a security reviewer checks first, so get them right here:
    s3:GetObject is scoped to the PREFIX being ingested (not bucket/*), and no
    statement uses Resource:"*" where a real ARN exists.

    `flavor` selects how account/region/partition are written — see PERMS_FLAVORS.
    """
    b = o.get("bucket", "<BUCKET>")
    fl = PERMS_FLAVORS.get(flavor, PERMS_FLAVORS["tf"])
    P, acct, region = fl["partition"], fl["account"], fl["region"]
    _kms = _kms_statement(o, flavor)

    def _list_cond(prefixes):
        """Scope s3:ListBucket to the prefixes actually being ingested.

        Without this the role can enumerate the WHOLE bucket — every key, including
        prefixes it cannot read. Resource-scoping does not constrain ListBucket: the
        resource is the bucket itself, so the only lever is the s3:prefix condition
        key. This is the first thing a reviewer asks about a log-reader role, and a
        shared bucket is exactly where it matters.

        Omitted when no prefix is set, because the role genuinely must list the root.
        """
        pfx = [p for p in prefixes if p]
        if not pfx:
            return None
        # An empty string is required alongside the prefixes or a delimiter-style
        # listing of the bucket root fails, which is how the collector discovers them.
        vals = sorted({""} | {p for p in pfx} | {p.rstrip("/") + "/" for p in pfx})
        return {"StringLike": {"s3:prefix": [v + "*" if v else v for v in vals]}}

    def _owner_cond(o):
        """Pin the bucket owner on a cross-account read.

        Bucket names are global. If the partner's bucket is deleted and the name is
        re-registered by someone else, an unpinned role reads a stranger's data. AWS
        added s3:ExpectedBucketOwner for exactly this; it costs nothing to set.
        """
        own = str(o.get("bucket_owner_account") or "").strip()
        return {"StringEquals": {"s3:ExpectedBucketOwner": own}} if own else None

    def _merge_cond(*conds):
        out = {}
        for c in conds:
            for op, kv in (c or {}).items():
                out.setdefault(op, {}).update(kv)
        return out or None

    def _dump(doc):
        """Append the KMS read grant to whatever family policy was built."""
        if _kms:
            doc["Statement"].append(_kms)
        return json.dumps(doc)
    if fam == "s3sqs":
        # Prefix-scope the read. Multiple sources → one statement resource per prefix.
        prefixes = [s.get("prefix", "") for s in (o.get("sources") or []) if s.get("prefix")]
        if not prefixes:
            prefixes = [o.get("prefix", "")]
        get_res = [f"arn:{P}:s3:::{b}/{p}*" for p in prefixes]
        _list = _merge_cond(_list_cond(prefixes), _owner_cond(o))
        _get = _owner_cond(o)
        return _dump({"Version": "2012-10-17", "Statement": [
            dict({"Sid": "ListTheBucket", "Effect": "Allow", "Action": ["s3:ListBucket"],
                  "Resource": f"arn:{P}:s3:::{b}"},
                 **({"Condition": _list} if _list else {})),
            dict({"Sid": "ReadOnlyTheIngestedPrefixes", "Effect": "Allow",
                  "Action": ["s3:GetObject"], "Resource": get_res},
                 **({"Condition": _get} if _get else {})),
            {"Sid": "ConsumeTheNotificationQueue", "Effect": "Allow",
             "Action": ["sqs:ReceiveMessage", "sqs:DeleteMessage",
                        "sqs:ChangeMessageVisibility", "sqs:GetQueueAttributes"],
             "Resource": (o.get("sqs_queue_arn")
                          or ("$QUEUE_ARN" if flavor == "shell"
                              else "{{ queue_arn }}" if flavor == "jinja"
                              else "<SQS_QUEUE_ARN>"))}]})
    if fam == "s3export":
        # No SQS statement at all — this family has no queue. Including one would grant
        # rights to a resource that does not exist and fail a least-privilege review.
        prefix = o.get("prefix", "")
        _list = _merge_cond(_list_cond([prefix]), _owner_cond(o))
        _get = _owner_cond(o)
        return _dump({"Version": "2012-10-17", "Statement": [
            dict({"Sid": "ListTheBucket", "Effect": "Allow", "Action": ["s3:ListBucket"],
                  "Resource": f"arn:{P}:s3:::{b}"},
                 **({"Condition": _list} if _list else {})),
            dict({"Sid": "ReadOnlyTheIngestedPrefix", "Effect": "Allow",
                  "Action": ["s3:GetObject"], "Resource": f"arn:{P}:s3:::{b}/{prefix}*"},
                 **({"Condition": _get} if _get else {}))]})
    if fam == "cwlogs":
        lg = o.get("log_group", "<LOG_GROUP>")
        base = f"arn:{P}:logs:{region}:{acct}:log-group:{lg}"
        return _dump({"Version": "2012-10-17", "Statement": [
            {"Sid": "ReadTheLogGroup", "Effect": "Allow",
             "Action": ["logs:DescribeLogStreams", "logs:GetLogEvents"],
             "Resource": [base, base + ":log-stream:*"]},
            {"Sid": "DiscoverLogGroups", "Effect": "Allow",
             "Action": ["logs:DescribeLogGroups"],
             "Resource": f"arn:{P}:logs:{region}:{acct}:log-group:*"}]})
    if fam == "cwmetrics":
        # CloudWatch metric reads take no resource ARN (AWS-side limitation), so the
        # wildcard there is unavoidable — but rds:DescribeDBInstances CAN be scoped.
        return _dump({"Version": "2012-10-17", "Statement": [
            {"Sid": "ReadMetricsNoResourceLevelPermissionsExist", "Effect": "Allow",
             "Action": ["cloudwatch:GetMetricStatistics", "cloudwatch:ListMetrics"],
             "Resource": "*"},
            {"Sid": "DescribeRdsInstancesInThisAccount", "Effect": "Allow",
             "Action": ["rds:DescribeDBInstances"],
             "Resource": f"arn:{P}:rds:{region}:{acct}:db:*"}]})
    if fam == "kinesis":
        return _dump({"Version": "2012-10-17", "Statement": [
            {"Sid": "ReadTheStream", "Effect": "Allow",
             "Action": ["kinesis:DescribeStream", "kinesis:GetRecords",
                        "kinesis:GetShardIterator", "kinesis:ListShards"],
             "Resource": f"arn:{P}:kinesis:{region}:{acct}:stream/"
                         + o.get("stream", "<STREAM>")}]})
    return _dump({"Version": "2012-10-17", "Statement": [
        {"Sid": "ConsumeTheQueue", "Effect": "Allow",
         "Action": ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility",
                    "sqs:GetQueueAttributes", "sqs:GetQueueUrl"],
         "Resource": o.get("sqs_queue_arn", "<SQS_QUEUE_ARN>")}]})

# Read-merge-write, N rules at a time. argv: <bucket> then (queue_arn, prefix, suffix)*.
# ONE put per run: put-bucket-notification-configuration replaces the ENTIRE
# configuration, so writing each source separately would leave only the last one.
MERGE_NOTIF_PY = r'''
import json, subprocess, sys
bucket, rest = sys.argv[1], sys.argv[2:]
if not rest or len(rest) % 3:
    sys.exit("expected <bucket> then (queue_arn prefix suffix) per source")
triples = [tuple(rest[i:i+3]) for i in range(0, len(rest), 3)]
cur = json.loads(subprocess.run(["aws","s3api","get-bucket-notification-configuration",
    "--bucket",bucket,"--output","json"],capture_output=True,text=True,check=True).stdout or "{}")
cur.pop("ResponseMetadata", None)
qc = cur.setdefault("QueueConfigurations", [])

def rules_of(q):
    # S3 RETURNS "Prefix"/"Suffix" capitalised but ACCEPTS lowercase, so compare case-folded.
    out = {}
    for r in (q.get("Filter") or {}).get("Key", {}).get("FilterRules", []) or []:
        out[str(r.get("Name","")).lower()] = r.get("Value","")
    return out.get("prefix",""), out.get("suffix","")

def overlaps(p1, s1, p2, s2):
    # S3's actual rule: a conflict needs BOTH dimensions to overlap. Prefixes overlap when
    # one is a prefix of the other; an EMPTY suffix matches everything, so it overlaps any.
    pre = p1.startswith(p2) or p2.startswith(p1)
    suf = (not s1) or (not s2) or s1.endswith(s2) or s2.endswith(s1)
    return pre and suf

# Validate against what is ALREADY on the bucket before touching anything. S3 rejects the
# WHOLE document as "ambiguously defined" if any two rules collide, so appending blindly
# loses the entire merge — and the error names no rule, leaving you to guess which.
existing = [(q.get("QueueArn",""), *rules_of(q)) for q in qc]
planned, conflicts = [], []
for arn, pfx, sfx in triples:
    # Dedup on the WHOLE rule, not the queue ARN. S3 allows several prefixes to target
    # one queue (verified live), which is the right design when all of them carry the
    # same format — keying on the ARN alone silently dropped the second prefix.
    if any((q.get("QueueArn","") , *rules_of(q)) == (arn, pfx, sfx) for q in qc):
        continue
    for earn, epfx, esfx in existing:
        if overlaps(pfx, sfx, epfx, esfx):
            conflicts.append((arn, pfx, sfx, earn, epfx, esfx))
    for parn, ppfx, psfx in planned:
        if overlaps(pfx, sfx, ppfx, psfx):
            conflicts.append((arn, pfx, sfx, parn, ppfx, psfx))
    planned.append((arn, pfx, sfx))
if conflicts:
    print("REFUSING to write: S3 would reject the whole notification configuration.")
    print("A conflict needs BOTH prefix AND suffix to overlap; an empty suffix matches everything.")
    for arn, pfx, sfx, earn, epfx, esfx in conflicts:
        print("  new  %s  prefix=%r suffix=%r" % (arn.split(":")[-1], pfx, sfx))
        print("  vs   %s  prefix=%r suffix=%r" % (earn.split(":")[-1], epfx, esfx))
    print("Fix one of: narrow the new prefix, give BOTH rules distinct suffixes, or remove the")
    print("old rule if it is obsolete. Nothing was changed.")
    sys.exit(2)

added = skipped = 0
for queue_arn, prefix, suffix in triples:
    if any((q.get("QueueArn","") , *rules_of(q)) == (queue_arn, prefix, suffix) for q in qc):
        print("already present, left as is: %s prefix=%r" % (queue_arn, prefix))
        skipped += 1; continue
    rules = [{"Name":"prefix","Value":prefix}]
    if suffix: rules.append({"Name":"suffix","Value":suffix})
    qc.append({"QueueArn":queue_arn,"Events":["s3:ObjectCreated:*"],
        "Filter":{"Key":{"FilterRules":rules}}})
    added += 1
if not added:
    print("nothing to add (%d already present)" % skipped); sys.exit(0)
subprocess.run(["aws","s3api","put-bucket-notification-configuration","--bucket",bucket,
    "--notification-configuration",json.dumps(cur)],check=True)
print("notification MERGED: %d rule(s) added, %d already present, existing rules preserved"
      % (added, skipped))
'''

def gen_cli(scenario, o):
    """A commented bash script: role creation + (for S3) queue + MERGED notification."""
    b = o.get("bucket", "<BUCKET>"); region = o.get("region", "us-east-1")
    rn = o.get("role_name", "AbstractIntegrationRole")
    queue_vars = []                 # shell variable suffixes for the queues we create
    lines = [
        "#!/usr/bin/env bash",
        "# Abstract onboarding — CLI path. Review every command before running.",
        "# The notification step READ-MERGE-WRITES: it preserves rules already on the bucket",
        "# (a raw put-bucket-notification-configuration REPLACES everything, atomically).",
        "set -Eeuo pipefail",
        f'REGION="{region}"',
        # Use the real values when the Launchpad already has them — that is the entire
        # point of the trust pack. Only fall back to a placeholder when it genuinely
        # does not, and then refuse to run rather than creating a role whose trust
        # policy names a literal "<...>" principal.
        (f'ABSTRACT_ACCT="{o["abstract_account_id"]}"' if o.get("abstract_account_id")
         else 'ABSTRACT_ACCT="<ABSTRACT_AWS_ACCOUNT_ID>"   # <-- FILL IN: per-tenant, from the trust pack'),
        (f'EXTERNAL_ID="{o["external_id"]}"' if o.get("external_id")
         else 'EXTERNAL_ID="<EXTERNAL_ID>"                 # <-- FILL IN: minted by Security'),
        'case "$ABSTRACT_ACCT$EXTERNAL_ID" in',
        '  *"<"*) echo "Fill in ABSTRACT_ACCT and EXTERNAL_ID at the top of this script first."',
        '         echo "Both come from the Security team\'s trust pack; the External ID must be"',
        '         echo "the SAME value they minted — regenerating it is what breaks onboarding."',
        '         exit 1 ;;',
        'esac',
        "",
        "# 1) trust + permission policies",
        "cat > trust.json <<'EOF'",
        json.dumps({"Version": "2012-10-17", "Statement": [{"Effect": "Allow",
                    "Principal": {"AWS": "arn:PARTITION_PLACEHOLDER:iam::ABSTRACT_ACCT_PLACEHOLDER:root"},
                    "Action": "sts:AssumeRole",
                    "Condition": {"StringEquals": {"sts:ExternalId": "EXTERNAL_ID_PLACEHOLDER"}}}]}, indent=2),
        "EOF",
        '# Partition is aws | aws-us-gov | aws-cn — resolved from the caller, not assumed.',
        'PARTITION=$(aws sts get-caller-identity --query Arn --output text | cut -d: -f2)',
        '# Assigned for EVERY scenario: the permission policy below interpolates it, and',
        '# `set -u` turns a missing value into an abort rather than a silent empty string.',
        'ACCT=$(aws sts get-caller-identity --query Account --output text)',
        '# EXPORTED here, not later: the embedded python below reads these from the',
        '# environment, and a quoted heredoc does not inherit plain shell variables.',
        'export PARTITION ACCT REGION',
        'sed -i.bak "s/ABSTRACT_ACCT_PLACEHOLDER/$ABSTRACT_ACCT/; s/EXTERNAL_ID_PLACEHOLDER/$EXTERNAL_ID/; s/PARTITION_PLACEHOLDER/$PARTITION/" trust.json',
    ]
    if scenario in ("s3-existing", "s3-new", "multisource"):
        # multisource = ONE QUEUE PER SOURCE. Emitting a single queue here (and ignoring
        # the per-source prefixes) produced a script that silently onboarded one feed and
        # dropped the rest — the same shape the CloudFormation path gets right.
        if scenario == "multisource":
            srcs = validated_sources(o)
        else:
            srcs = [{"name": o.get("name", "source"), "prefix": o.get("prefix", ""),
                     "suffix": o.get("suffix", "")}]
        lines += ["", f'BUCKET="{b}"', 'export BUCKET']
        rules = []
        for i, s in enumerate(srcs, 1):
            var = re.sub(r"[^A-Za-z0-9]", "_", str(s["name"])).upper() or f"SRC{i}"
            qn = f'abstract-{s["name"]}-notify'
            lines += [
                "",
                f'# 2.{i}) SQS queue for source "{s["name"]}" (prefix {s.get("prefix") or "<whole bucket>"})',
                f'QUEUE_URL_{var}=$(aws sqs create-queue --queue-name {qn} '
                '--attributes \'{"VisibilityTimeout":"300","MessageRetentionPeriod":"345600","ReceiveMessageWaitTimeSeconds":"20"}\' '
                '--region "$REGION" --query QueueUrl --output text)',
                f'QUEUE_ARN_{var}=$(aws sqs get-queue-attributes --queue-url "$QUEUE_URL_{var}" '
                '--attribute-names QueueArn --query Attributes.QueueArn --output text --region "$REGION")',
                f'# 3.{i}) queue policy (confused-deputy guarded: SourceArn + SourceAccount)',
                f'aws sqs set-queue-attributes --queue-url "$QUEUE_URL_{var}" --region "$REGION" '
                f'--attributes "$(QARN="$QUEUE_ARN_{var}" python3 - <<\'PYEOF\'',
                "import json, os",
                'policy={"Version":"2012-10-17","Statement":[{"Sid":"AllowS3","Effect":"Allow",',
                '  "Principal":{"Service":"s3.amazonaws.com"},"Action":"sqs:SendMessage",',
                '  "Resource":os.environ["QARN"],',
                '  "Condition":{"ArnLike":{"aws:SourceArn":"arn:"+os.environ["PARTITION"]+":s3:::"+os.environ["BUCKET"]},',
                '               "StringEquals":{"aws:SourceAccount":os.environ["ACCT"]}}}]}',
                'print(json.dumps({"Policy": json.dumps(policy)}))',
                "PYEOF",
                ')"',
            ]
            rules.append((var, s.get("prefix", "") or "", s.get("suffix", "") or ""))
            queue_vars.append(var)
        # One read-merge-write for ALL rules: each call replaces the whole configuration,
        # so N sequential puts would leave only the last source attached.
        argv = " ".join(f'"$QUEUE_ARN_{v}" "{pfx}" "{sfx}"' for v, pfx, sfx in rules)
        lines += [
            "",
            f"# 4) MERGE {len(rules)} S3->SQS rule(s) into the bucket's EXISTING configuration",
            "#    (one call: put-bucket-notification-configuration REPLACES everything)",
            f'if python3 - "$BUCKET" {argv} <<\'PYEOF\'',
            MERGE_NOTIF_PY.strip(),
            "PYEOF",
            "then",
            "  NOTIF_ATTACHED=true",
            "else",
            "  # Report the truth downstream rather than aborting: the role and queues",
            "  # are already created and are still worth handing over.",
            '  echo "WARNING: the notification merge failed — events will NOT flow until it is attached." >&2',
            "  NOTIF_ATTACHED=false",
            "fi",
        ]
        # The single-queue variables the record refers to. For multisource the record's
        # per-source queues come from the Launchpad UI; these keep the shape valid.
        if queue_vars:
            lines += [f'QUEUE_URL="${{QUEUE_URL_{queue_vars[0]}}}"',
                      f'QUEUE_ARN="${{QUEUE_ARN_{queue_vars[0]}}}"']
    # The policy must name EVERY queue this script created, not a single "$QUEUE_ARN"
    # that multisource never assigns.
    perms_opts = dict(o)
    if queue_vars:
        refs = [f"$QUEUE_ARN_{v}" for v in queue_vars]
        perms_opts["sqs_queue_arn"] = refs if len(refs) > 1 else refs[0]
    lines += [
        "",
        "# 5) IAM role",
        f'aws iam create-role --role-name {rn} --assume-role-policy-document file://trust.json',
        f"# permission policy — generated for your selection; edit resources if needed",
        # UNQUOTED heredoc: the shell must expand $PARTITION/$ACCT/$REGION/$QUEUE_ARN,
        # all of which this script assigned above. A quoted <<'EOF' would ship the
        # variable names verbatim into the policy document and AWS would reject it.
        "cat > perms.json <<EOF",
        # s3-export MUST map to s3export: falling through to s3sqs granted SQS consume
        # on a $QUEUE_ARN this script never assigns for that family — `set -u` killed
        # the script mid-heredoc, after the role was already created.
        json.dumps(json.loads(_perms_json(
            {"s3-existing": "s3sqs", "s3-new": "s3sqs", "multisource": "s3sqs",
             "cloudwatch-logs": "cwlogs", "cloudwatch-metrics": "cwmetrics",
             "kinesis": "kinesis", "sqs": "sqs", "s3-export": "s3export"}.get(scenario, "s3sqs"),
            perms_opts, flavor="shell")), indent=2),
        "EOF",
        f'aws iam put-role-policy --role-name {rn} --policy-name AbstractAccess --policy-document file://perms.json',
        f'ROLE_ARN=$(aws iam get-role --role-name {rn} --query Role.Arn --output text)',
        "",
        "# 6) DEPLOYMENT RECORD — paste this JSON into the Launchpad's Security lane",
        # notification_attached is REPORTED, never asserted. The merge step sets
        # NOTIF_ATTACHED=true only when it actually wrote the configuration; on any
        # other path it stays false. Claiming true when it isn't suppresses the
        # "validated green, zero events" warning — the single check that catches a
        # silently empty onboarding — so a wrong `true` here converts a loud failure
        # into a silent one. Read from the environment: unset reads as false.
        'REGION="$REGION" ROLE_ARN="$ROLE_ARN" EXTERNAL_ID="$EXTERNAL_ID" \\',
        # Only bucket-reading scenarios have a bucket. Passing a "<BUCKET>" placeholder
        # for CloudWatch/Kinesis/SQS put a fake value in the record, which the Security
        # lane would then send to the API as a real parameter. Per-family source fields
        # ride along the same way — without them the record imports as the wrong family
        # and the Security lane demands S3 fields for a Kinesis onboarding.
        (f'  BUCKET="{b}" QUEUE_URL="${{QUEUE_URL:-}}" QUEUE_ARN="${{QUEUE_ARN:-}}" \\'
         if scenario in ("s3-existing", "s3-new", "multisource", "s3-export")
         else '  QUEUE_URL="${QUEUE_URL:-}" QUEUE_ARN="${QUEUE_ARN:-}" \\'),
        (f'  STREAM_NAME="{o.get("stream", "")}" \\' if scenario == "kinesis" else None),
        (f'  LOG_GROUP_NAME="{o.get("log_group", "")}" \\' if scenario == "cloudwatch-logs" else None),
        '  NOTIF_ATTACHED="${NOTIF_ATTACHED:-false}" \\',
        "  python3 - <<'PYEOF'",
        "import json, os",
        "g = os.environ.get",
        'rec = {"handoff_version": "1.0",',
        # The record must carry the FAMILY key, not the scenario name: validate_handoff
        # and the create path both fall back to s3_sqs_role for an unknown family, so a
        # record saying "kinesis" made the Security lane demand S3 fields.
        '       "template_family": "' +
        {"s3-existing": "s3_sqs_role", "s3-new": "s3_sqs_role", "multisource": "s3_sqs_role",
         "cloudwatch-logs": "cloudwatch_logs_api_role",
         "cloudwatch-metrics": "cloudwatch_metrics_api_role",
         "kinesis": "kinesis_role", "sqs": "sqs_role",
         "s3-export": "s3_export_role"}.get(scenario, "s3_sqs_role") + '",',
        '       "aws": {"region": g("REGION",""), "role_arn": g("ROLE_ARN",""),',
        '               "external_id": g("EXTERNAL_ID",""),',
        '               "sqs_url": g("QUEUE_URL",""), "sqs_queue_arn": g("QUEUE_ARN",""),',
        '               "notification_attached": g("NOTIF_ATTACHED","false") == "true"},',
        '       "created_at": "manual-cli"}',
        '# Drop empty keys: an empty string is a VALUE to the API, and a blank bucket',
        '# or queue would be sent as a real parameter rather than treated as absent.',
        'if g("BUCKET"): rec["aws"]["s3_bucket"] = g("BUCKET")',
        'if g("STREAM_NAME"): rec["aws"]["stream_name"] = g("STREAM_NAME")',
        'if g("LOG_GROUP_NAME"): rec["aws"]["log_group_name"] = g("LOG_GROUP_NAME")',
        'rec["aws"] = {k: v for k, v in rec["aws"].items() if v != ""}',
        'print(json.dumps(rec, indent=2))',
        'if not rec["aws"]["notification_attached"]:',
        '    print("\\n# NOTE: notification_attached is false. Attach the S3->SQS "',
        '          "notification before expecting events, or the configuration will "',
        '          "validate green and ingest nothing.")',
        "PYEOF",
    ]
    # Conditional entries above contribute None when their scenario doesn't apply —
    # filtered here rather than emitting "" lines, which would break a `\` continuation.
    return ("abstract-onboard.sh", "\n".join(l for l in lines if l is not None) + "\n")

def _cfn_run_hint(name, text):
    """Deploy command for a generated CFN template, derived from its ACTUAL parameters.

    Values the user typed are baked into the template as Defaults, so only parameters
    WITHOUT a Default belong in --parameter-overrides. The UI once showed a static
    command with literal `…` that omitted required parameters — it failed on the very
    template it captioned. Same derivation the GitHub Actions generator uses.
    """
    stack = re.sub(r"[^a-z0-9-]+", "-", os.path.splitext(name)[0].lower()).strip("-")
    required = cfn_required_params(text)
    cmd = ("aws cloudformation deploy --template-file %s --stack-name %s \\\n"
           "  --capabilities CAPABILITY_NAMED_IAM" % (name, stack))
    if required:
        cmd += " \\\n  --parameter-overrides " + " ".join("%s=<%s>" % (p, p) for p in required)
    return cmd


def gen_ansible(scenario, o):
    """Ansible playbook (amazon.aws + community.aws collections). Chef/Salt/Octopus
    users: wrap the CLI script or CFN template in your runbook — deliberately no
    bespoke generators for those (same resources, more moving parts)."""
    b = o.get("bucket", "<BUCKET>")
    if scenario == "multisource":
        # One queue per source is the whole point of multisource; a playbook that
        # collapses N sources into one queue silently drops all but one feed.
        raise ValueError("The Ansible path onboards a single source. For multisource "
                         "use CloudFormation or the Terraform module — both create "
                         "one queue per source with per-prefix policies.")
    fam = {"s3-existing": "s3sqs", "s3-new": "s3sqs",
           "cloudwatch-logs": "cwlogs", "cloudwatch-metrics": "cwmetrics",
           "kinesis": "kinesis", "sqs": "sqs", "s3-export": "s3export"}.get(scenario, "s3sqs")
    # jinja flavor: every placeholder is a playbook variable, so nothing Terraform-
    # shaped can survive into the policy document.
    perms = json.loads(_perms_json(fam, o, flavor="jinja"))
    trust = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow",
             "Principal": {"AWS": "arn:{{ aws_partition | default('aws') }}:iam::{{ abstract_aws_account_id }}:root"},
             "Action": "sts:AssumeRole",
             "Condition": {"StringEquals": {"sts:ExternalId": "{{ external_id }}"}}}]}
    play = {
        "name": "Abstract Security — cross-account integration role",
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        # Values the user already typed are baked in, exactly like the CLI script.
        # When absent, the literal SET_ME plus the guard task below stop the play
        # BEFORE it creates anything — an earlier version died on an undefined var
        # AFTER creating the role, leaving a half-built role with no policy. The
        # guidance lives in this comment, not inside the quoted value: a comment
        # inside the quotes becomes part of the value when someone edits in place.
        "vars": {
            "region": o.get("region", "us-east-1"),
            "abstract_aws_account_id": o.get("abstract_account_id") or "SET_ME",
            "external_id": o.get("external_id") or "SET_ME",
            "role_name": o.get("role_name", "AbstractIntegrationRole"),
        },
        "tasks": [
            {"name": "Guard — fill in the Security-lane values first",
             "ansible.builtin.assert": {
                 "that": ["abstract_aws_account_id != 'SET_ME'",
                          "external_id != 'SET_ME'"],
                 "fail_msg": ("Edit the vars block first: abstract_aws_account_id is "
                              "your tenant's Abstract-managed AWS account (Security "
                              "lane / trust pack provides it) and external_id is the "
                              "UUID Security minted. Nothing was created.")}},
            # The policy documents interpolate aws_partition/aws_account_id/aws_region —
            # gather_facts is off, so they must be registered here or the iam_policy
            # task dies on an undefined variable after the role already exists.
            {"name": "Resolve caller identity (partition + account for the policies)",
             "amazon.aws.aws_caller_info": {},
             "register": "abstract_caller"},
            {"name": "Set policy facts",
             "ansible.builtin.set_fact": {
                 "aws_partition": "{{ abstract_caller.arn.split(':')[1] }}",
                 "aws_account_id": "{{ abstract_caller.account }}",
                 "aws_region": "{{ region }}"}},
            {"name": "Cross-account role Abstract assumes",
             "amazon.aws.iam_role": {
                 "name": "{{ role_name }}",
                 "assume_role_policy_document": trust,
                 # Defaults true and silently creates an unused instance profile.
                 "create_instance_profile": False,
                 "state": "present"},
             "register": "abstract_role"},
            {"name": "Read-only permission policy",
             "amazon.aws.iam_policy": {
                 "iam_type": "role", "iam_name": "{{ role_name }}",
                 "policy_name": "AbstractAccess", "state": "present",
                 "policy_json": perms}},
            {"name": "Handoff values for the Launchpad's Security lane",
             "ansible.builtin.debug": {
                 "msg": {"role_arn": "{{ abstract_role.iam_role.arn }}",
                         "external_id": "{{ external_id }}", "region": "{{ region }}"}}},
        ],
    }
    if fam == "s3sqs":
        # After the guard + facts tasks (indexes 0-2), before the role.
        queue_policy = {"Version": "2012-10-17", "Statement": [{
            "Sid": "AllowS3", "Effect": "Allow",
            "Principal": {"Service": "s3.amazonaws.com"},
            "Action": "sqs:SendMessage",
            "Resource": "{{ abstract_queue.queue_arn | default('*') }}",
            "Condition": {"ArnLike": {"aws:SourceArn": "arn:{{ aws_partition }}:s3:::" + b},
                          "StringEquals": {"aws:SourceAccount": "{{ aws_account_id }}"}}}]}
        # sqs_queue and s3_bucket_notification live in community.aws, NOT amazon.aws —
        # the wrong namespace fails at module resolution before anything runs.
        play["tasks"].insert(3, {
            "name": "Notification queue (skip if it already exists)",
            "community.aws.sqs_queue": {
                "name": f"abstract-{o.get('name', 'source')}-notify",
                "region": "{{ region }}",
                "visibility_timeout": 300, "message_retention_period": 345600,
                "receive_message_wait_time": 20, "state": "present"},
            "register": "abstract_queue"})
        play["tasks"].insert(4, {
            # Without a queue policy S3 REFUSES the notification attach — the queue
            # exists but can never be delivered to.
            "name": "Queue policy — allow this bucket's S3 notifications in",
            "community.aws.sqs_queue": {
                "name": f"abstract-{o.get('name', 'source')}-notify",
                "region": "{{ region }}",
                "policy": queue_policy, "state": "present"}})
        play["tasks"].append({
            "name": "NOTE — S3→SQS notification",
            "ansible.builtin.debug": {
                "msg": ("Attach the S3 event notification with the Launchpad's CLI script "
                        "(read-merge-write), or with community.aws.s3_bucket_notification "
                        ">= 3.2.0 (queue_arn support; it manages ONE named rule and leaves "
                        "the rest alone). Never raw put-bucket-notification-configuration — "
                        "that REPLACES every existing rule on the bucket.")}})
    # Hand-rolled YAML emitter (stdlib has no writer). Quoting is not cosmetic here:
    # an unquoted "{{ x }}" is a YAML flow mapping, a bare "*" is an alias, and
    # "2012-10-17" silently becomes a date. All three produce a playbook that
    # ansible-playbook rejects or misreads.
    NEEDS_QUOTE = re.compile(r"""^\s*$|^[\{\[\*&!%@`>|'"]|^[-?:]\s|:\s|\s#|^(true|false|null|yes|no|on|off|~)$|^-?\d+(\.\d+)?$|^\d{4}-\d{2}-\d{2}""", re.I)

    def sc(v):
        """Emit a scalar, quoting whenever YAML would otherwise reinterpret it."""
        if isinstance(v, bool):
            return "true" if v else "false"
        if v is None:
            return "null"
        if isinstance(v, (int, float)):
            return str(v)
        s = str(v)
        if NEEDS_QUOTE.search(s) or "{{" in s:
            return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
        return s

    def yml(obj, ind=0):
        pad = "  " * ind
        out = ""
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, (dict, list)) and v:
                    out += f"{pad}{k}:\n" + yml(v, ind + 1)
                elif isinstance(v, (dict, list)):
                    out += f"{pad}{k}: {'{}' if isinstance(v, dict) else '[]'}\n"
                else:
                    out += f"{pad}{k}: {sc(v)}\n"
        elif isinstance(obj, list):
            for it in obj:
                if isinstance(it, (dict, list)):
                    body = yml(it, ind + 1)
                    lines = body.split("\n")
                    first = lines[0].lstrip()
                    rest = "\n".join(lines[1:]).rstrip("\n")
                    out += f"{pad}- {first}\n" + (rest + "\n" if rest.strip() else "")
                else:
                    out += f"{pad}- {sc(it)}\n"
        return out

    txt = ("# Abstract onboarding — Ansible path (amazon.aws >= 5.0 + community.aws >= 3.2)\n"
           "# ansible-galaxy collection install amazon.aws community.aws\n"
           "# ansible-playbook abstract-role.yml\n"
           "---\n" + yml([play]))
    return ("abstract-role.yml", txt)

def cfn_required_params(yaml_text):
    """Parameter names in a generated template that have NO Default.

    `aws cloudformation deploy` fails outright when one of these is unsupplied, so the
    generated workflow derives them FROM THE TEMPLATE rather than from a hardcoded
    list — which previously covered only ExternalId and AbstractAWSAccountId and left
    every scenario-specific parameter (LogGroupName, S3BucketName, …) missing.
    Regex, not a YAML parser: this app ships stdlib-only.
    """
    m = re.search(r"^Parameters:\n(.*?)(?=^\w|\Z)", yaml_text, re.S | re.M)
    if not m:
        return []
    out = []
    for pm in re.finditer(r"^  (\w+):\n((?:    .*\n|\n(?=    ))*)", m.group(1), re.M):
        if not re.search(r"^    Default:", pm.group(2), re.M):
            out.append(pm.group(1))
    return out


# Where each parameter's value comes from in a GitHub Actions run. Secrets for the
# sensitive one, repo vars for the rest, so nothing has to be committed.
GHA_PARAM_SOURCE = {
    "ExternalId": "${{ secrets.ABSTRACT_EXTERNAL_ID }}",
    "AbstractAWSAccountId": "${{ vars.ABSTRACT_AWS_ACCOUNT_ID }}",
}

def gha_param_value(name, o):
    """Prefer a value the user already entered; otherwise a repo variable to fill in."""
    if name in GHA_PARAM_SOURCE:
        return GHA_PARAM_SOURCE[name]
    known = {"S3BucketName": o.get("bucket"), "NewBucketName": o.get("bucket"),
             "BucketName": o.get("bucket"), "SQSQueueArn": o.get("sqs_queue_arn"),
             "LogGroupName": o.get("log_group"), "KinesisStreamName": o.get("stream"),
             "BucketOwnerAccountId": o.get("bucket_owner_account"),
             "KMSKeyArn": o.get("kms_key_arn"), "Prefix": o.get("prefix")}
    v = known.get(name)
    if v:
        return str(v)
    # Unknown or not yet entered: a repo variable, named after the parameter. Split on
    # word boundaries, not every capital — naive splitting turned SQSQueueArn into
    # S_Q_S_QUEUE_ARN, a name nobody would guess when creating the variable.
    words = re.findall(r"[A-Z]+(?=[A-Z][a-z0-9])|[A-Z][a-z0-9]+|[A-Z]+|[a-z0-9]+", name)
    return "${{ vars.ABSTRACT_" + "_".join(w.upper() for w in words) + " }}"



FAMILY_KEY = {"s3sqs": "s3_sqs_role", "s3export": "s3_export_role", "sqs": "sqs_role",
              "kinesis": "kinesis_role", "cwlogs": "cloudwatch_logs_api_role",
              "cwmetrics": "cloudwatch_metrics_api_role"}


def _return_fields(fam, o, ext):
    """The return path for a hand-applied role.

    Someone who runs `aws iam create-role` never creates a stack, so there is no
    DeploymentRecord to export — their only way back is manual entry. Telling them
    "send the ARN back" is not enough: the Security lane needs several values, and
    which ones depends on the family. So list them, pre-filled where we already know
    them, and mark the one value only they can produce.
    """
    # The queue URL is mechanically derivable from its ARN, and Abstract wants the URL
    # while AWS shows the ARN. Deriving it removes the single most common transcription
    # error in this handoff — a hand-built URL with the region or account wrong
    # validates fine and then receives nothing.
    qurl = o.get("sqs_url")
    qarn = str(o.get("sqs_queue_arn") or "")
    if not qurl and qarn.count(":") >= 5:
        _, _, _, qregion, qacct, qname = qarn.split(":", 5)
        suffix = ".cn" if qregion.startswith("cn-") else ""
        qurl = f"https://sqs.{qregion}.amazonaws.com{suffix}/{qacct}/{qname}"
    known = {"region": o.get("region"), "external_id": ext,
             "s3_bucket": o.get("bucket"), "sqs_url": qurl,
             "sqs_queue_arn": qarn, "stream_name": o.get("stream"),
             "log_group_name": o.get("log_group")}
    out = []
    for k in FAMILY_REQUIRED.get(FAMILY_KEY[fam], FAMILY_REQUIRED["s3_sqs_role"]):
        if k == "role_arn":
            out.append("#   role_arn         <- the ARN printed by get-role above")
            continue
        v = str(known.get(k) or "").strip()
        out.append(f"#   {k:<16} {v if v else '<you will need to supply this>'}")
    return "\n".join(out)


def normalize_prefix(pfx):
    """Make an S3 prefix unambiguous. Returns (value, note-or-None).

    C4, fourth part. S3 prefixes are plain string matches, not paths, so `AWSLogs`
    grants `AWSLogs*` — which also matches `AWSLogs-secret/` and `AWSLogs2/`. On a
    shared bucket that is a disclosure, and nothing in the console shows it.

    Warning about it was not enough: a warning is read once and the grant ships anyway.
    So the rule is now that a prefix must SAY which it is —

        ''            the whole bucket (already explicit)
        'AWSLogs/'    a folder            → used as-is
        'AWSLogs*'    a deliberate fragment → the '*' is stripped and honoured verbatim
        'AWSLogs'     ambiguous           → normalised to 'AWSLogs/', and reported

    Normalising rather than failing keeps the interactive flow usable, and it is
    reported every time so it is never silent. The templates enforce the same rule at
    deploy time via AllowedPattern, because nobody is watching the screen then.
    """
    pfx = str(pfx or "")
    if not pfx or pfx.endswith("/"):
        return pfx, None
    if pfx.endswith("*"):
        # Explicit fragment. Honour exactly what was asked for, and say what it means.
        base = pfx[:-1]
        return base, (
            f"Prefix '{pfx}' is treated as a deliberate FRAGMENT: the grant is '{base}*', "
            f"which also matches sibling keys such as '{base}-secret/'. That is what the "
            f"trailing '*' asks for — write '{base}/' if you meant the folder.")
    tail = pfx.rsplit("/", 1)[-1]
    if "." in tail:
        # Looks like a filename or an extension filter; leave it alone.
        return pfx, None
    if not pfx[-1:].isalnum():
        # Ends in a separator (`2026-07-`, `cloudtrail_`). Appending a slash there would
        # be nonsense — it is already an intentional fragment. Say how wide it is.
        return pfx, (
            f"Prefix '{pfx}' ends in a separator, so it is treated as a deliberate "
            f"FRAGMENT granting '{pfx}*'. That matches every key beginning with it, not "
            f"one folder.")
    return pfx + "/", (
        f"Prefix '{pfx}' had no trailing slash, so it would have granted '{pfx}*' — "
        f"matching sibling keys like '{pfx}-secret/' too. Using '{pfx}/'. "
        f"Write '{pfx}*' if you really did mean the wider match.")


def normalize_prefixes(o):
    """Normalise every prefix in an options dict IN PLACE; return the notes.

    Done once, at the request boundary, so CloudFormation, Terraform, the CLI script,
    Ansible and the raw role JSON cannot disagree about what was granted — which is
    exactly how the CMK (B2) and the ListBucket condition diverged before.
    """
    notes = []
    if o.get("prefix") is not None:
        o["prefix"], n = normalize_prefix(o["prefix"])
        if n:
            notes.append(n)
    for src in (o.get("sources") or []):
        if src.get("prefix") is not None:
            src["prefix"], n = normalize_prefix(src["prefix"])
            if n:
                notes.append(f"[{src.get('name', '?')}] {n}")
    return notes


def gen_role_json(scenario, o):
    """The role itself, as plain IAM JSON — trust policy + permission policy.

    Every other generator wraps the role in a deployment tool. A security reviewer does
    not want CloudFormation; they want the two documents they will actually approve. And
    a team that already has a role-creation process wants to apply them with their own
    tooling, or attach the permission policy to a role that already exists.

    Values are RESOLVED, not left as template placeholders, so these are applyable as-is.
    """
    fam = {"s3-existing": "s3sqs", "s3-new": "s3sqs", "multisource": "s3sqs",
           "crossaccount": "s3sqs", "s3-export": "s3export", "cloudwatch-logs": "cwlogs",
           "cloudwatch-metrics": "cwmetrics", "kinesis": "kinesis",
           "sqs": "sqs"}.get(scenario, "s3sqs")
    acct = str(o.get("abstract_account_id") or "").strip()
    ext = str(o.get("external_id") or "").strip()
    partition = partition_for(o)
    role_name = o.get("role_name", "AbstractIntegrationRole")

    trust = {"Version": "2012-10-17", "Statement": [{
        "Sid": "AbstractAssumeRole", "Effect": "Allow",
        "Principal": {"AWS": f"arn:{partition}:iam::{acct or '<ABSTRACT_AWS_ACCOUNT_ID>'}:root"},
        "Action": "sts:AssumeRole",
        "Condition": {"StringEquals": {
            "sts:ExternalId": ext or "<EXTERNAL_ID>"}}}]}

    # The permission policy in its resolved form — same least-privilege shape every
    # other generator emits, with the account/region/partition already substituted.
    perms = json.loads(_perms_json(fam, dict(o, kms_key_arn=o.get("kms_key_arn")),
                                   flavor="tf"))
    blob = json.dumps(perms)
    blob = (blob.replace("${data.aws_partition.cur.partition}", partition)
                .replace("${data.aws_caller_identity.me.account_id}",
                         str(o.get("aws_account_id") or "<YOUR_ACCOUNT_ID>"))
                .replace("${data.aws_region.cur.name}", str(o.get("region") or "<REGION>")))
    perms = json.loads(blob)

    missing = []
    if not acct:
        missing.append("AbstractAWSAccountId (the per-tenant Abstract account)")
    if not ext:
        missing.append("ExternalId")
    # Anything the resolver could not fill is left as a visible <PLACEHOLDER>. It must be
    # named in the warning, because `aws iam put-role-policy` accepts a literal
    # "<SQS_QUEUE_ARN>" as an ARN without complaint — the role is created, looks correct
    # in the console, and denies every call at collect time. That is the worst failure
    # shape this app can produce, so it is caught here rather than in AWS.
    # `s3-new` reaches this legitimately: its queue does not exist until the stack runs.
    # Say what each hole IS and where the value comes from. CloudFormation and Terraform
    # resolve the deploying account at apply time; raw JSON has no such mechanism, so it
    # is genuinely the reader's to supply — which is fine, as long as we say so.
    HOLE = {
        "<YOUR_ACCOUNT_ID>":
            "the 12-digit AWS account you are deploying INTO — run "
            "`aws sts get-caller-identity --query Account --output text`",
        "<SQS_QUEUE_ARN>":
            "the notification queue's ARN — this stack creates it, so deploy the "
            "CloudFormation/Terraform first, or paste the ARN of a queue you already have",
        "<REGION>": "the region the source lives in — must match the queue's region",
        "<BUCKET>": "the S3 bucket holding the logs",
        "<LOG_GROUP>": "the CloudWatch log group to read",
    }
    for tok in sorted(set(re.findall(r"<[A-Z][A-Z0-9_]+>", json.dumps(perms)))):
        missing.append(f"{tok} — " + HOLE.get(
            tok, "not resolved; supply it before applying"))
    # The prefix is normalised at the request boundary, but gen_role_json is also called
    # directly (tests, and any future non-HTTP caller), so normalise here too and put the
    # explanation in front of whoever reviews these two documents.
    for w in normalize_prefixes(o):
        missing.append("REVIEW - " + w)
    warn = ""
    if missing:
        warn = ("# INCOMPLETE — fill these in before applying:\n#   "
                + "\n#   ".join(missing) + "\n#\n")

    readme = f"""{warn}# Abstract integration role — {scenario} ({FAMILY_SPEC.get(
        {"s3sqs": "s3_sqs_role", "s3export": "s3_export_role", "sqs": "sqs_role",
         "kinesis": "kinesis_role", "cwlogs": "cloudwatch_logs_api_role",
         "cwmetrics": "cloudwatch_metrics_api_role"}[fam], {}).get("template", "")})
#
# Two documents, applyable as they are — no CloudFormation, no Terraform.
# Hand them to a security reviewer, or apply them with your own tooling.
#
#   trust-policy.json       WHO may assume this role, and under what condition
#   permission-policy.json  WHAT the role may then do
#
# Apply with the CLI:
#
#   aws iam create-role --role-name {role_name} \\
#     --assume-role-policy-document file://trust-policy.json
#
#   aws iam put-role-policy --role-name {role_name} \\
#     --policy-name AbstractAccess \\
#     --policy-document file://permission-policy.json
#
#   aws iam get-role --role-name {role_name} --query Role.Arn --output text
#     ^ this is the value the Abstract side needs back
#
# SENDING IT BACK
#
# Applying these by hand creates no CloudFormation stack, so there is no deployment
# record to export. The return path is the Launchpad's manual entry instead:
#
#   Security screen → the "No JSON? Enter the values" button
#   → "Which role template did they deploy?" → {FAMILY_KEY[fam]}
#
# and fill in exactly these, which is everything the Abstract side cannot discover:
#
{_return_fields(fam, o, ext)}
#
# Those go through the same validation as an exported record — nothing is skipped
# because it was typed rather than imported.
#
# To attach ONLY the permissions to a role you already have, skip create-role and
# run put-role-policy against it — but its trust policy must still name Abstract's
# account and this exact External ID, or AssumeRole is denied.
#
# The External ID is NOT a secret. It is an anti-confused-deputy nonce: it only has
# meaning combined with this account's trust policy, and it is deliberately visible in
# the app, the templates, the stack outputs and the exports so both teams can confirm
# the two sides match. Nothing here needs a secure channel.
#
# What it MUST be is stable. Changing it invalidates a role that is already deployed,
# and AssumeRole then fails with an error that does not mention the External ID.
"""
    return [("abstract-role-README.txt", readme),
            ("trust-policy.json", json.dumps(trust, indent=2) + "\n"),
            ("permission-policy.json", json.dumps(perms, indent=2) + "\n")]

def gen_gha(scenario, o):
    """GitHub Actions workflow: OIDC role assumption (no stored keys), lint, deploy.
    CFN scenarios get cfn-lint + cloudformation deploy; the tf path gets fmt/validate/plan/apply."""
    region = o.get("region", "us-east-1")
    stack = o.get("stack_name") or f"abstract-{scenario}"
    if o.get("iac") == "tf":
        body = f"""name: abstract-onboarding-terraform
# OIDC role assumption — no long-lived AWS keys in secrets.
# Prereq: an IAM role trusting GitHub's OIDC provider (token.actions.githubusercontent.com),
# scoped to this repo. Set its ARN as the AWS_DEPLOY_ROLE_ARN repository variable.
on:
  workflow_dispatch:
  pull_request:
    paths: ['infra/abstract/**']

permissions:
  id-token: write
  contents: read

jobs:
  validate:
    runs-on: ubuntu-latest
    defaults: {{ run: {{ working-directory: infra/abstract }} }}
    steps:
      - uses: actions/checkout@v4
      - uses: hashicorp/setup-terraform@v3
      - run: terraform fmt -check -recursive
      - run: terraform init -backend=false
      - run: terraform validate

  plan-and-apply:
    needs: validate
    if: github.event_name == 'workflow_dispatch'
    runs-on: ubuntu-latest
    environment: production   # require reviewer approval before apply
    defaults: {{ run: {{ working-directory: infra/abstract }} }}
    steps:
      - uses: actions/checkout@v4
      - uses: hashicorp/setup-terraform@v3
      - uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{{{ vars.AWS_DEPLOY_ROLE_ARN }}}}
          aws-region: {region}
      - run: terraform init
      - run: terraform plan -out=tfplan -var "abstract_aws_account_id=${{{{ vars.ABSTRACT_AWS_ACCOUNT_ID }}}}" -var "external_id=${{{{ secrets.ABSTRACT_EXTERNAL_ID }}}}"
      - run: terraform apply tfplan
      - name: Emit handoff values
        run: terraform output -json | tee handoff-outputs.json
      - uses: actions/upload-artifact@v4
        with: {{ name: abstract-handoff-outputs, path: infra/abstract/handoff-outputs.json }}
"""
    else:
        # ALWAYS ask the generator for the filename. Hardcoding it for multisource meant
        # the workflow referenced abstract-multisource.yaml while the generator emits
        # abstract-multisource-<mode>.yaml — the deploy step failed on a missing file.
        cfn_name, cfn_body = gen_cfn(scenario, o)
        tpl = f"infra/abstract/{cfn_name}"
        # Derive the overrides from the template that will actually be deployed, so a
        # scenario-specific parameter can never be silently left out. When every value
        # is baked in as a Default the list is EMPTY — and a dangling
        # `--parameter-overrides \` makes `aws cloudformation deploy` exit with
        # "expected at least one argument", so the whole flag must disappear with it.
        required = cfn_required_params(cfn_body)
        overrides = " \\\n".join(
            f"              {n}={gha_param_value(n, o)}" for n in required)
        override_block = (" \\\n            --parameter-overrides \\\n" + overrides) if required else ""
        # Name every repo setting the workflow will read, so nobody has to reverse-
        # engineer them from the run: an unset secret interpolates as EMPTY and the
        # deploy proceeds with a blank ExternalId instead of failing.
        refs = sorted({m.group(0) for n in required
                       for m in [re.search(r"(secrets|vars)\.[A-Z_]+", gha_param_value(n, o))]
                       if m})
        prereqs = "\n".join(f"#   {r}" for r in ["vars.AWS_DEPLOY_ROLE_ARN  (IAM role trusting GitHub's OIDC provider)"] + refs)
        body = f"""name: abstract-onboarding-cloudformation
# OIDC role assumption — no long-lived AWS keys in secrets.
# Repository settings this workflow reads (Settings → Secrets and variables → Actions):
{prereqs}
on:
  workflow_dispatch:
  pull_request:
    paths: ['infra/abstract/**']

permissions:
  id-token: write
  contents: read

jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {{ python-version: '3.12' }}
      - run: pip install cfn-lint
      - run: cfn-lint infra/abstract/*.yaml

  deploy:
    needs: lint
    if: github.event_name == 'workflow_dispatch'
    runs-on: ubuntu-latest
    environment: production   # require reviewer approval before deploy
    steps:
      - uses: actions/checkout@v4
      - uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{{{ vars.AWS_DEPLOY_ROLE_ARN }}}}
          aws-region: {region}
      - name: Deploy
        run: |
          aws cloudformation deploy \\
            --template-file {tpl} \\
            --stack-name {stack} \\
            --capabilities CAPABILITY_NAMED_IAM \\
            --no-fail-on-empty-changeset{override_block}
      - name: Capture outputs for the handoff
        run: |
          aws cloudformation describe-stacks --stack-name {stack} \\
            --query 'Stacks[0].Outputs' --output json | tee handoff-outputs.json
      - uses: actions/upload-artifact@v4
        with: {{ name: abstract-handoff-outputs, path: handoff-outputs.json }}
"""
    return (".github/workflows/abstract-onboarding.yml", body)

# ─────────────────────────────────────────────────────────────────────────────
# Validator ladder — run whatever local tools exist against generated IaC
# ─────────────────────────────────────────────────────────────────────────────
# `terraform init` DOWNLOADS AND EXECUTES provider plugins named by the file it is
# pointed at, so running it on whatever HCL arrives in a request would let that
# request choose code to fetch and run. Every provider the Launchpad itself emits is
# in this list; anything else means the HCL did not come from us, and init is skipped
# rather than trusted. Registry-qualified and bare short names are both accepted
# because `required_providers` permits either spelling.
TF_PROVIDER_ALLOW = {
    "hashicorp/aws", "aws",
    "hashicorp/random", "random",
    "hashicorp/null", "null",
    "hashicorp/time", "time",
    "hashicorp/local", "local",
    "opentofu/aws",
}

def tf_providers_declared(hcl):
    """Every provider source/short-name a `required_providers` block names.

    Returns (names, saw_block). A file with no required_providers block still gets
    an implicit `hashicorp/aws` from a bare `provider "aws"`, which the allowlist
    covers — but an unparseable block is treated as untrusted, never as empty.
    """
    names = set()
    saw = False
    for m in re.finditer(r"required_providers\s*\{(.*?)\n\s*\}", hcl, re.S):
        saw = True
        for s in re.finditer(r'source\s*=\s*"([^"]+)"', m.group(1)):
            names.add(s.group(1).strip().lower().lstrip("./"))
        for k in re.finditer(r'^\s*([A-Za-z0-9_-]+)\s*=\s*\{', m.group(1), re.M):
            names.add(k.group(1).strip().lower())
    for m in re.finditer(r'^\s*provider\s+"([^"]+)"', hcl, re.M):
        names.add(m.group(1).strip().lower())
    return names, saw

def run_validators(content, lang):
    results = []
    def add(tool, ok, output):
        # A SKIP is not a PASS. Both are "not a failure", but rendering them identically
        # tells the user a check succeeded when it never ran — so the distinction is in
        # the data, not left to the UI to infer from wording.
        text = (output or "").strip()[:2000]
        results.append({"tool": tool, "ok": ok, "output": text,
                        "skipped": ok and "skipped" in text.lower()})
    if len(content) > 512000:
        add("validators", False, "candidate is larger than 500 KB — refusing to shell out to a "
                                "validator on it. Split the file or validate it locally.")
        return results
    with tempfile.TemporaryDirectory() as td:
        ext = {"yaml": ".yaml", "hcl": ".tf", "bash": ".sh"}.get(lang, ".txt")
        fp = os.path.join(td, "candidate" + ext)
        # utf-8 + LF explicitly: every generated artifact contains an em dash (and the
        # Ansible ones an arrow), which a Windows ANSI code page cannot encode. Without
        # this the validate button raises UnicodeEncodeError on a stock cp1252/cp932 box.
        with open(fp, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        if lang == "yaml":
            if shutil.which("cfn-lint") and "AWSTemplateFormatVersion" in content:
                p = subprocess.run(["cfn-lint", fp], capture_output=True, text=True, timeout=60)
                add("cfn-lint", p.returncode == 0, p.stdout + p.stderr or "0 findings")
            try:
                import yaml  # type: ignore
                class L(yaml.SafeLoader):
                    pass
                for t in ("!Sub", "!Ref", "!GetAtt", "!If", "!Not", "!Equals", "!Join"):
                    L.add_constructor(t, lambda l, n: None)
                yaml.load(content, Loader=L)
                add("yaml-parse", True, "parses clean (CFN tags shimmed)")
            except ImportError:
                add("yaml-parse", True, "pyyaml not installed — skipped (structure not deep-checked)")
            except Exception as e:
                add("yaml-parse", False, str(e))
            # Only meaningful with credentials — otherwise it fails on auth, not on the template
            if (shutil.which("aws") and preflight().get("aws_account")
                    and "AWSTemplateFormatVersion" in content and len(content) < 51200):
                p = subprocess.run(["aws", "cloudformation", "validate-template",
                                    "--template-body", "file://" + fp],
                                   capture_output=True, text=True, timeout=45)
                add("aws validate-template", p.returncode == 0,
                    p.stderr or "accepted by the CloudFormation API")
            elif shutil.which("aws"):
                add("aws validate-template", True,
                    "skipped — no AWS credentials in this shell (auth failure would be a false negative)")
        elif lang == "hcl":
            tf = shutil.which("terraform") or shutil.which("tofu")
            if tf:
                # fmt is pure parsing — always safe, so it runs first and unconditionally.
                p2 = subprocess.run([tf, "fmt", "-check"], cwd=td, capture_output=True,
                                    text=True, timeout=30)
                add("terraform fmt", p2.returncode == 0, p2.stdout or "formatted")
                names, saw = tf_providers_declared(content)
                unknown = sorted(n for n in names if n not in TF_PROVIDER_ALLOW)
                # Fail CLOSED. If the file mentions required_providers but nothing could be
                # parsed out of it, the answer is "unknown", not "none" — otherwise malformed
                # or deliberately-obfuscated HCL is the way to get init to run.
                if not unknown and "required_providers" in content and not names:
                    unknown = ["<unparseable required_providers block>"]
                if unknown:
                    add("terraform validate", True,
                        "skipped — this HCL declares provider(s) the Launchpad never emits "
                        f"({', '.join(unknown)}). `init` would download and run their plugins, "
                        "so it is not run on unrecognised input. Validate it in your own "
                        "Terraform workspace instead.")
                else:
                    subprocess.run([tf, "init", "-backend=false", "-input=false"],
                                   cwd=td, capture_output=True, text=True, timeout=120)
                    p = subprocess.run([tf, "validate", "-no-color"],
                                       cwd=td, capture_output=True, text=True, timeout=60)
                    add("terraform validate", p.returncode == 0, p.stdout + p.stderr)
            else:
                add("terraform", True, "terraform/tofu not installed — skipped")
        elif lang == "bash":
            # No `bash` on a stock Windows box; an unguarded call raises FileNotFoundError.
            if shutil.which("bash"):
                p = subprocess.run(["bash", "-n", fp], capture_output=True, text=True, timeout=30)
                add("bash -n", p.returncode == 0, p.stderr or "syntax ok")
            else:
                add("bash -n", True, "bash not found on this machine — skipped. The script is "
                                     "meant to run in bash (Git Bash / WSL on Windows).")
        if not results:
            add("basic", bool(content.strip()), "non-empty content")
    return results

# ─────────────────────────────────────────────────────────────────────────────
# Copilot — optional BYO-key Anthropic proxy (key lives in the browser tab,
# passed per request; never logged, never persisted)
# ─────────────────────────────────────────────────────────────────────────────
AI_SYSTEM = (
    "You are the copilot inside Abstract AWS Launchpad, a tool that wires AWS log "
    "sources into the Abstract Security platform. Ground every answer in these verified facts: "
    "the Abstract-managed AWS account ID is PER-TENANT (fetched via the launch-url API, never a constant); "
    "configuration create/validate are multipart form calls and validate performs a real cross-account "
    "sts:AssumeRole (it does NOT prove the S3 event notification is wired); one Abstract configuration "
    "== one SQS queue (sqs_url is the only selector — never two configs on one queue); dataformat is "
    "json|nd|parquet|conj with NO csv; S3 prefix overlap is rejected only when both prefix AND suffix "
    "dimensions collide; a raw put-bucket-notification-configuration REPLACES all existing rules; with a "
    "customer CMK the PRODUCER service principal (s3/sns/events.amazonaws.com) needs kms:GenerateDataKey* "
    "and kms:Decrypt in the KEY POLICY and that failure is silent (before the queue, invisible to DLQs); "
    "EventBridge event-shape support is per-integration, so an input transformer emitting the native S3 "
    "envelope is the safe pattern. Be precise and concise; never invent AWS limits, Abstract endpoints, "
    "or parameters — say 'verify' when unsure. Format answers as short markdown."
)
AI_TASKS = {
    "explain": "Explain this template/config to a security reviewer: what it creates, what the role can do, and any risks. End with a 3-line plain-English permissions summary.",
    "review": "Review this architecture/config critically: correctness, least-privilege, failure modes, cost shape. List concrete improvements ranked by impact.",
    "troubleshoot": "Diagnose this error/output. Give the most likely cause first, the exact check or command to confirm it, and the fix. Use the grounded gotchas (KMS-producer silence, notification replace, AssumeRole trust, dataformat).",
    "gha": "Improve or adapt this GitHub Actions workflow for the user's stated need. Keep OIDC (no stored keys), keep environment-gated applies.",
    "ask": "Answer the question using the grounded facts.",
}

# ── AI providers ────────────────────────────────────────────────────────────
# Most vendors expose an OpenAI-compatible /chat/completions, so one adapter covers
# the majority; Anthropic and Google get their own. `local` providers need no key.
AI_PROVIDERS = {
    "anthropic": {
        "label": "Anthropic (Claude)", "api": "anthropic", "local": False,
        "base": "https://api.anthropic.com/v1/messages",
        "models": ["claude-opus-5", "claude-fable-5", "claude-sonnet-5", "claude-haiku-4-5"],
        "default_model": "claude-opus-5",
        "keys_url": "https://console.anthropic.com/settings/keys",
        "free": "", "note": "Strongest reasoning; paid.",
    },
    "openai": {
        "label": "OpenAI", "api": "openai", "local": False,
        "base": "https://api.openai.com/v1/chat/completions",
        "models": ["gpt-4o", "gpt-4o-mini", "o4-mini"], "default_model": "gpt-4o",
        "keys_url": "https://platform.openai.com/api-keys", "free": "", "note": "Paid.",
    },
    "google": {
        "label": "Google Gemini", "api": "google", "local": False,
        "base": "https://generativelanguage.googleapis.com/v1beta/models",
        "models": ["gemini-2.0-flash", "gemini-2.0-flash-lite", "gemini-1.5-pro"],
        "default_model": "gemini-2.0-flash",
        "keys_url": "https://aistudio.google.com/apikey",
        "free": "Free tier — generous rate limits, no card required.",
        "note": "Best free option for this workload.",
    },
    "groq": {
        "label": "Groq", "api": "openai", "local": False,
        "base": "https://api.groq.com/openai/v1/chat/completions",
        "models": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "qwen-2.5-32b"],
        "default_model": "llama-3.3-70b-versatile",
        "keys_url": "https://console.groq.com/keys",
        "free": "Free tier — no card required.", "note": "Very fast; open-weight models.",
    },
    "cerebras": {
        "label": "Cerebras", "api": "openai", "local": False,
        "base": "https://api.cerebras.ai/v1/chat/completions",
        "models": ["llama-3.3-70b", "llama3.1-8b"], "default_model": "llama-3.3-70b",
        "keys_url": "https://cloud.cerebras.ai/", "free": "Free tier available.",
        "note": "Fastest tokens/sec of the free tiers.",
    },
    "openrouter": {
        "label": "OpenRouter", "api": "openai", "local": False,
        "base": "https://openrouter.ai/api/v1/chat/completions",
        "models": ["meta-llama/llama-3.3-70b-instruct:free", "google/gemini-2.0-flash-exp:free",
                   "anthropic/claude-sonnet-5", "qwen/qwen-2.5-coder-32b-instruct:free"],
        "default_model": "meta-llama/llama-3.3-70b-instruct:free",
        "keys_url": "https://openrouter.ai/keys",
        "free": "Models suffixed ':free' cost nothing.",
        "note": "One key, many vendors — handy for comparing.",
    },
    "mistral": {
        "label": "Mistral", "api": "openai", "local": False,
        "base": "https://api.mistral.ai/v1/chat/completions",
        "models": ["mistral-large-latest", "mistral-small-latest", "codestral-latest"],
        "default_model": "mistral-small-latest",
        "keys_url": "https://console.mistral.ai/api-keys/",
        "free": "Free experiment tier.", "note": "EU-hosted.",
    },
    "together": {
        "label": "Together AI", "api": "openai", "local": False,
        "base": "https://api.together.xyz/v1/chat/completions",
        "models": ["meta-llama/Llama-3.3-70B-Instruct-Turbo", "Qwen/Qwen2.5-Coder-32B-Instruct"],
        "default_model": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
        "keys_url": "https://api.together.xyz/settings/api-keys",
        "free": "Trial credit.", "note": "Wide open-weight catalogue.",
    },
    "ollama": {
        "label": "Ollama (local)", "api": "openai", "local": True,
        "base": "http://localhost:11434/v1/chat/completions",
        "probe": "http://localhost:11434/api/tags",
        "models": [], "default_model": "llama3.1",
        "keys_url": "https://ollama.com/download",
        "free": "Free — runs on your machine, nothing leaves it.",
        "note": "Best choice when the tenant's data must not leave the laptop. "
                "Install, then: ollama pull qwen2.5-coder:7b",
    },
    "lmstudio": {
        "label": "LM Studio (local)", "api": "openai", "local": True,
        "base": "http://localhost:1234/v1/chat/completions",
        "probe": "http://localhost:1234/v1/models",
        "models": [], "default_model": "local-model",
        "keys_url": "https://lmstudio.ai/",
        "free": "Free — runs on your machine.",
        "note": "Start its local server, then pick the loaded model here.",
    },
    "llamacpp": {
        "label": "llama.cpp server (local)", "api": "openai", "local": True,
        "base": "http://localhost:8080/v1/chat/completions",
        "probe": "http://localhost:8080/v1/models",
        "models": [], "default_model": "local-model",
        "keys_url": "https://github.com/ggml-org/llama.cpp",
        "free": "Free — runs on your machine.",
        "note": "llama-server -m <model.gguf> --port 8080",
    },
}


def _probe_local(url, timeout=1.2):
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}")
    except Exception:
        return None


def ai_detect_local():
    """Which local model servers are actually up right now, and what they have loaded."""
    out = {}
    for pid, p in AI_PROVIDERS.items():
        if not p.get("local"):
            continue
        info = _probe_local(p["probe"])
        if info is None:
            out[pid] = {"up": False, "models": []}
            continue
        models = []
        for m in (info.get("models") or info.get("data") or []):
            name = m.get("name") or m.get("id") or m.get("model")
            if name:
                models.append(name)
        out[pid] = {"up": True, "models": models[:40]}
    return out


def _resolve_ai_base(p, base_override):
    """A caller-supplied base is an exfiltration primitive: the provider key travels
    in a header and the whole copilot context (including the deployment record) in the
    body. Hosted providers are therefore pinned to the registry; local providers may
    only be pointed at loopback, so a custom Ollama port still works."""
    if not base_override:
        return p["base"], None
    if not p.get("local"):
        return p["base"], ("Ignoring the supplied base — hosted providers are pinned to "
                           f"{p['base']} so a key cannot be sent to an arbitrary host.")
    try:
        u = urllib.parse.urlparse(base_override)
    except ValueError:
        return p["base"], "Unparseable base; using the provider default."
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https") or host not in ("127.0.0.1", "localhost", "::1", "[::1]"):
        return p["base"], ("A local provider's base must be http(s) on loopback "
                           "(127.0.0.1 / localhost). Using the default.")
    return base_override, None


def ai_ask(key, task, context, model=None, provider="anthropic", base_override=None):
    p = AI_PROVIDERS.get(provider)
    if not p:
        return {"ok": False, "error": f"Unknown provider {provider!r}"}
    if not key and not p.get("local"):
        return {"ok": False, "error": f"{p['label']} needs an API key. Get one at {p['keys_url']}"}
    model = model or p["default_model"]
    prompt = AI_TASKS.get(task, AI_TASKS["ask"]) + "\n\n---\n" + str(context)[:60000]
    base, base_note = _resolve_ai_base(p, base_override)
    t0 = time.time()

    if p["api"] == "anthropic":
        url, headers = base, {"x-api-key": key, "anthropic-version": "2023-06-01",
                              "content-type": "application/json"}
        body = {"model": model, "max_tokens": 4096, "system": AI_SYSTEM,
                "messages": [{"role": "user", "content": prompt}]}
    elif p["api"] == "google":
        url = f"{base}/{model}:generateContent?key={urllib.parse.quote(key)}"
        headers = {"content-type": "application/json"}
        body = {"systemInstruction": {"parts": [{"text": AI_SYSTEM}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"maxOutputTokens": 4096}}
    else:  # OpenAI-compatible
        url, headers = base, {"content-type": "application/json"}
        if key:
            headers["Authorization"] = "Bearer " + key
        if provider == "openrouter":
            headers["HTTP-Referer"] = "https://abstract.security"
            headers["X-Title"] = "Abstract AWS Launchpad"
        body = {"model": model, "max_tokens": 4096,
                "messages": [{"role": "system", "content": AI_SYSTEM},
                             {"role": "user", "content": prompt}]}

    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=240) as r:
            raw = r.read().decode(errors="replace")
        try:
            resp = json.loads(raw)
        except ValueError:
            # An HTML error page, a proxy interstitial, or a wrong base — surface it
            # instead of letting json.loads take down the handler with no HTTP reply.
            err = (f"{p['label']} returned a non-JSON response "
                   f"({len(raw)} bytes). Usually a captive portal, a corporate proxy, "
                   f"or a base URL that isn't an API endpoint. First 200 chars: "
                   f"{raw[:200]!r}")
            record_error("ai", err, {"provider": provider, "model": model,
                                     "base": base.split("?")[0]})
            return {"ok": False, "error": err}
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            d = json.loads(raw)
            msg = (d.get("error", {}).get("message")
                   or d.get("message") or d.get("detail") or raw)
        except ValueError:
            msg = raw
        hint = ""
        if e.code in (401, 403):
            hint = f" — check the key, or create one at {p['keys_url']}"
        elif e.code == 429:
            hint = " — rate limited; wait, or switch provider in Settings"
        elif e.code == 404 and p["api"] != "anthropic":
            hint = f" — model {model!r} may not exist on {p['label']}"
        err = f"{p['label']} {e.code}: {str(msg)[:400]}{hint}"
        record_error("ai", err, {"provider": provider, "model": model,
                                 "status": e.code, "url": url.split("?")[0]})
        return {"ok": False, "error": err, "status": e.code}
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        err = (f"Can't reach {p['label']} at {base}. "
               + ("Is the local server running? " + p["note"] if p.get("local")
                  else f"Network error: {e}"))
        record_error("ai", err, {"provider": provider, "model": model})
        return {"ok": False, "error": err}

    if p["api"] == "anthropic":
        if resp.get("stop_reason") == "refusal":
            return {"ok": False, "error": "The model declined this request (safety classifiers). "
                                          "Rephrase, or switch provider in Settings."}
        text = "".join(b.get("text", "") for b in resp.get("content", [])
                       if b.get("type") == "text")
        usage = resp.get("usage", {})
    elif p["api"] == "google":
        cands = resp.get("candidates") or []
        text = "".join(pt.get("text", "") for pt in
                       (cands[0].get("content", {}).get("parts", []) if cands else []))
        usage = resp.get("usageMetadata", {})
    else:
        ch = resp.get("choices") or []
        text = (ch[0].get("message", {}).get("content", "") if ch else "")
        usage = resp.get("usage", {})

    if not text.strip():
        return {"ok": False, "error": f"{p['label']} returned an empty response "
                                      f"(model {model}). Try another model in Settings."}
    out = {"ok": True, "text": text, "provider": provider,
           "model": resp.get("model") or model, "usage": usage,
           "ms": int((time.time() - t0) * 1000)}
    if base_note:
        out["note"] = base_note
    return out

# ─────────────────────────────────────────────────────────────────────────────
# Abstract API client (server-side; key passed per request from the browser)
# ─────────────────────────────────────────────────────────────────────────────
# ─────────────────────────────────────────────────────────────────────────────
# Error journal — every failure captured with enough context to act on, and
# nothing that could leak a credential. Surfaced in Settings → Diagnostics.
# ─────────────────────────────────────────────────────────────────────────────
ERRORS = []
ERRORS_MAX = 200
# Key formats seen across every provider the app can talk to, plus AWS. Ordered
# longest-prefix-first so a specific vendor pattern wins over the generic one.
SECRET_RE = re.compile(
    r"""(
      sk-ant-[A-Za-z0-9_\-]{8,}                  # Anthropic
    | sk-proj-[A-Za-z0-9_\-]{8,}                 # OpenAI project
    | sk-[A-Za-z0-9]{16,}                        # OpenAI / generic
    | gsk_[A-Za-z0-9]{16,}                       # Groq
    | csk-[A-Za-z0-9\-]{16,}                     # Cerebras
    | sk-or-v1-[A-Za-z0-9]{16,}                  # OpenRouter
    | AIza[0-9A-Za-z_\-]{20,}                    # Google AI Studio
    | r8_[A-Za-z0-9]{16,}                        # Replicate
    | hf_[A-Za-z0-9]{16,}                        # HuggingFace
    | xox[baprs]-[A-Za-z0-9\-]{10,}              # Slack
    | gh[pousr]_[A-Za-z0-9]{16,}                 # GitHub
    | AKIA[0-9A-Z]{16}                           # AWS long-term
    | ASIA[0-9A-Z]{16}                           # AWS session
    | eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]*   # JWT
    | Bearer\s+[\w.\-~+/]{12,}=*                 # any bearer token
    | (?:x-api-key|api[_\-]?key|authorization|password|secret|token)
      \s*[:=]\s*["\']?[\w.\-~+/]{12,}=*          # key: value forms
    | aws_secret_access_key\s*[:=]\s*\S+
    | [?&](?:Signature|X-Amz-Signature|x-amz-security-token|X-Amz-Credential)=[^&\s"\']+
    )""", re.I | re.X)


def redact(s):
    """Never let a key reach the journal, the UI, or an exported bundle."""
    return SECRET_RE.sub("«redacted»", str(s))


def record_error(kind, message, detail=None):
    ERRORS.append({
        "id": uuid.uuid4().hex[:8],
        "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "kind": kind,
        "message": redact(message)[:4000],
        "detail": json.loads(redact(json.dumps(detail or {})))
        if detail is not None else {},
    })
    del ERRORS[:-ERRORS_MAX]
    return ERRORS[-1]


def _multipart(fields):
    # A field NAME goes into a header, where a quote or a CRLF would let the value
    # forge headers or a part boundary. Names here are all internal constants today,
    # so this is a guard against a future caller rather than a live hole — but it is
    # cheap and the failure mode (a smuggled part) is silent. Values are unrestricted:
    # they live in the body, and `parameters` legitimately carries JSON with newlines.
    boundary = "----launchpad" + os.urandom(12).hex()
    out = []
    for k, v in fields.items():
        name = str(k)
        if re.search(r'[\r\n"\\]', name):
            raise ValueError(f"illegal multipart field name: {name!r}")
        body = "" if v is None else str(v)
        if boundary in body:                       # astronomically unlikely; still checked
            raise ValueError("multipart boundary collided with a field value")
        out.append(f"--{boundary}\r\n".encode())
        out.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        out.append(body.encode("utf-8") + b"\r\n")
    out.append(f"--{boundary}--\r\n".encode())
    return boundary, b"".join(out)

def abs_api(method, base, path, key, tenant, body=None, form=None, timeout=45, raw_ok=False):
    url = base.rstrip("/") + path
    headers = {"Authorization": f"Bearer {key}"}
    if tenant:
        headers["X-AS-Vendor-Account-ID"] = tenant
    data = None
    if form is not None:
        boundary, data = _multipart(form)
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    t0 = time.time()
    sent = {k: (v[:300] if k != "parameters" else v[:2000]) for k, v in (form or {}).items()}
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode(errors="replace")
            if raw_ok:
                try:
                    return r.status, json.loads(raw)
                except json.JSONDecodeError:
                    return r.status, {"_raw": raw}
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            body_out = json.loads(raw)
        except json.JSONDecodeError:
            body_out = {"detail": raw[:2000]}
        record_error("abstract-api", f"{method} {path} → HTTP {e.code}", {
            "status": e.code, "method": method, "path": path,
            "tenant": tenant, "base": base,
            "response": body_out, "sent_fields": sent,
            "ms": int((time.time() - t0) * 1000),
            "interpretation": interpret_api_error(body_out),
        })
        return e.code, body_out
    except (urllib.error.URLError, TimeoutError) as e:
        record_error("network", f"{method} {path} unreachable: {e}", {
            "method": method, "path": path, "base": base,
            "hint": "Check the base URL (Prod vs Dev1), your network, and any corporate proxy or "
                    "TLS interception. The Launchpad talks straight to the Abstract API over HTTPS.",
        })
        return 0, {"detail": _classify_network_error(e, base)}


def _classify_network_error(e, base):
    """Name the cause and the fix, in the error the user actually sees.

    The browser page never talks to Abstract — THIS process does — so 'could not
    reach the API' really means 'this Python, on this network, could not get out'.
    On a corporate network that is almost always one of three things, each with a
    different one-line fix. A live customer test surfaced exactly this: the app said
    only 'network error' and the customer had no move to make.
    """
    txt = str(e)
    proxies = urllib.request.getproxies()
    via = (f" (using the system proxy {list(proxies.values())[0]})" if proxies
           else " (no proxy configured)")
    if "CERTIFICATE_VERIFY_FAILED" in txt:
        return (f"Could not reach {base}: your network re-signs HTTPS with a corporate "
                "certificate this Python does not trust (TLS interception). Fix: get the "
                "corporate root CA as a .pem from IT, set SSL_CERT_FILE=<path-to-pem> in the "
                "same console, then start the Launchpad from that console. "
                "The package's Check Connectivity tool confirms this.")
    if "getaddrinfo" in txt or "Name or service not known" in txt or "11001" in txt:
        return (f"Could not reach {base}: DNS cannot resolve the host{via}. On networks "
                "where all traffic must go through a proxy, set "
                "HTTPS_PROXY=http://proxy-host:port in the console and start the Launchpad "
                "from there — Python cannot read PAC/auto-config scripts, only that "
                "variable or a static Windows proxy setting.")
    if any(k in txt for k in ("timed out", "10060", "10013", "Connection refused", "104")):
        return (f"Could not reach {base}: the connection is blocked{via} — typically a "
                "firewall, an egress rule, or a proxy-only network. If a proxy is required, "
                "set HTTPS_PROXY=http://proxy-host:port and restart; otherwise ask IT to "
                "allow this host on port 443. The troubleshooting folder's Check "
                "Connectivity tool pins down which.")
    return (f"Could not reach {base}{via}: {txt}. Run Check Connectivity from the "
            "troubleshooting folder — it walks proxy, DNS, TCP and TLS separately and "
            "names the fix.")


def interpret_api_error(body):
    """Turn an Abstract API error body into an actionable next step.

    Accepts whatever the caller has: the dict the API returns, a bare message string,
    bytes, or a nested {"body": {...}}. It previously matched ONLY on a dict and
    returned "" for anything else — so a caller holding just the message string got
    the generic "the request was rejected" instead of the AssumeRole guidance, which
    is the most important explanation this tool gives. Silently degrading the best
    error message in the product is not an acceptable failure mode for a wrong type.
    """
    msg = ""
    if isinstance(body, bytes):
        body = body.decode("utf-8", "replace")
    if isinstance(body, str):
        msg = body
    elif isinstance(body, dict):
        inner = body.get("body")
        if isinstance(inner, (dict, str, bytes)) and not (
                body.get("message") or body.get("detail")):
            return interpret_api_error(inner)          # unwrap {"status":…, "body":…}
        msg = str(body.get("message") or body.get("detail") or json.dumps(body))
    elif body is not None:
        msg = str(body)
    low = msg.lower()
    for e in ERROR_PLAYBOOK:
        if any(m in low for m in e["match"]):
            return {"headline": e["headline"], "fix": e["fix"], "raw": msg[:1200]}
    return {"headline": "The request was rejected.",
            "fix": "See the raw response below; the field named in it is the one to change.",
            "raw": msg[:1200]}

ABS_ACTIONS = {}  # name -> handler(base, key, tenant, payload) → (status, body)

def action(name):
    def deco(fn):
        ABS_ACTIONS[name] = fn
        return fn
    return deco

@action("verify")
def _a_verify(base, key, tenant, p):
    return abs_api("GET", base, "/v2/auth/", key, tenant)

@action("mint_key")
def _a_mint(base, key, tenant, p):
    body = {"name": p.get("name", "launchpad-onboarding"),
            "days_to_expire": int(p.get("days_to_expire", 7))}
    return abs_api("POST", base, "/v1/api-keys/", key, tenant, body=body)

@action("revoke_key")
def _a_revoke_key(base, key, tenant, p):
    # The doctrine is mint-short-expiry, revoke-after-onboarding — so revoking has
    # to be one click, not a docs pointer. Keys have no scopes; an idle one is a
    # standing credential with the minter's full permissions.
    key_id = str(p.get("key_id") or "").strip()
    if not key_id:
        raise ValueError("key_id is required — list your keys in the platform "
                         "(Settings → API keys) if you don't have it.")
    return abs_api("DELETE", base, "/v1/api-keys/%s" % urllib.parse.quote(key_id, safe=""),
                   key, tenant)

@action("integrations")
def _a_integrations(base, key, tenant, p):
    # search == GET /v1/integrations/ with query filters (no separate /search path)
    path = f"/v1/integrations/?page_size={int(p.get('page_size', 100))}"
    if p.get("search"):
        path += "&name=" + urllib.parse.quote(p["search"])
    if p.get("type"):
        path += "&type=" + urllib.parse.quote(json.dumps([p["type"]]))
    return abs_api("GET", base, path, key, tenant)

@action("versions")
def _a_versions(base, key, tenant, p):
    # resolve the LATEST integration version at runtime instead of trusting pinned ids
    prefixes = urllib.parse.quote(p.get("prefixes", ""))
    return abs_api("GET", base, f"/v2/integrations/versions/?prefixes={prefixes}", key, tenant)

@action("config_get")
def _a_config_get(base, key, tenant, p):
    cid = urllib.parse.quote(str(p.get("config_id", "")))
    return abs_api("GET", base, f"/v2/configurations/{cid}", key, tenant)

@action("config_update")
def _a_config_update(base, key, tenant, p):
    # PATCH is multipart; 'active' is ALWAYS required on PATCH
    cid = urllib.parse.quote(str(p.get("config_id", "")))
    fields = p.get("fields") or {}
    if "active" not in fields:
        return 400, {"detail": "PATCH requires 'active' (true/false) every time"}
    return abs_api("PATCH", base, f"/v2/configurations/{cid}", key, tenant, form=fields)

@action("config_delete")
def _a_config_delete(base, key, tenant, p):
    """Delete a configuration.

    v1-only, AND it needs `vendor_account_id` as a QUERY parameter — the
    X-AS-Vendor-Account-ID header is not enough, unlike every other endpoint. Without it
    the API returns 422 {"detail":[{"loc":["query","vendor_account_id"]}]} and the
    configuration survives. Found the hard way: a live end-to-end test created a config
    and then could not remove it.
    """
    cid = urllib.parse.quote(str(p.get("config_id", "")))
    vid = urllib.parse.quote(str(p.get("vendor_account_id") or tenant or ""))
    if not vid:
        raise ValueError("A tenant (vendor account id) is required to delete a configuration.")
    return abs_api("DELETE", base, f"/v1/configurations/{cid}?vendor_account_id={vid}",
                   key, tenant)

@action("launch_url")
def _a_launch(base, key, tenant, p):
    """mode 'account'  → download official template, extract per-tenant account id.
       mode 'link'     → official CloudFormation console quick-create URL.
       mode 'template' → the full official CFN YAML."""
    mode = p.get("mode", "account")
    body = {"region": p.get("region", "us-east-1"),
            "template_name": p.get("template_name", "s3_sqs_role")}
    for k in ("s3_bucket", "sqs_queue_arn", "stack_name", "external_id",
              "kms_key_arn", "stream_name", "log_group_name"):
        if p.get(k):
            body[k] = p[k]
    if mode == "link":
        # A quick-create link is a REAL console URL — probe placeholders must never be
        # baked into one. Everything the link needs has to be supplied explicitly.
        need = [k for k in ("s3_bucket", "sqs_queue_arn", "stack_name", "external_id")
                if not body.get(k)]
        if need:
            raise ValueError("link mode needs real values for: %s — probe defaults are "
                             "only for account/template extraction." % ", ".join(need))
        return abs_api("POST", base, "/v1/integrations/permissions/aws/launch-url",
                       key, tenant, body=body)
    # account/template modes only READ the returned YAML; placeholder values are fine
    # and keep the endpoint happy without inventing user state.
    body.setdefault("s3_bucket", "launchpad-probe")
    body.setdefault("sqs_queue_arn", "arn:aws:sqs:us-east-1:000000000000:launchpad-probe")
    body.setdefault("stack_name", "launchpad-probe")
    body.setdefault("external_id", p.get("external_id") or "00000000-0000-0000-0000-000000000000")
    st, resp = abs_api("POST", base, "/v1/integrations/permissions/aws/launch-url?download_template=true",
                       key, tenant, body=body, raw_ok=True)
    raw = resp.get("_raw", "") if isinstance(resp, dict) else ""
    acct, how = extract_abstract_account(raw, resp)
    if mode == "template":
        return st, {"template_yaml": raw, "abstract_account_id": acct, "found_via": how}
    # When it is NOT found, say what actually came back. "Not in the response" with no
    # sight of the response is the least actionable error this app can produce.
    sample = raw or json.dumps(resp)[:900] if resp else ""
    return st, {"abstract_account_id": acct, "found_via": how,
                "template_excerpt": sample[:900],
                "response": resp if not raw else None}

def _all_strings(obj, out=None, depth=0):
    """Every string anywhere in a JSON structure. The launch-url endpoint has returned
    the template as raw YAML, as a JSON string field, and as a URL, depending on the
    tenant and the flag — so search all of it rather than one expected shape."""
    if out is None:
        out = []
    if depth > 6:
        return out
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            _all_strings(v, out, depth + 1)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _all_strings(v, out, depth + 1)
    return out


def extract_abstract_account(raw, resp=None):
    """The per-tenant Abstract AWS account, however the API chose to express it.

    Returns (account, how). Tried in order of how much the source PROVES:

      1. the trust policy's Principal — `arn:aws:iam::<12>:root` is the account that
         will actually assume the role, so it cannot be a coincidence;
      2. the AbstractAWSAccountId parameter default;
      3. an explicit account field in a JSON response.

    The old version did (2) only, against `_raw` only — and abs_api(raw_ok=True) returns
    PARSED JSON when the body is JSON, so `_raw` was empty and nothing was ever found.
    """
    blobs = [raw or ""]
    if resp is not None:
        blobs += _all_strings(resp)
    text = "\n".join(b for b in blobs if b)
    if not text:
        return "", "empty response"

    m = re.search(r"arn:aws[a-z-]*:iam::([0-9]{12}):root", text)
    if m:
        return m.group(1), "trust policy principal"

    lines = text.splitlines()
    for i, ln in enumerate(lines):
        if "AbstractAWSAccountId" not in ln:
            continue
        for nxt in lines[i:i + 8]:          # Type/Description can sit between them
            if "Default" in nxt:
                m = re.search(r"([0-9]{12})", nxt)
                if m:
                    return m.group(1), "AbstractAWSAccountId default"
        break

    if isinstance(resp, dict):
        for k in ("abstract_account_id", "aws_account_id", "account_id",
                  "abstract_aws_account_id"):
            v = str(resp.get(k) or "")
            if re.fullmatch(r"[0-9]{12}", v):
                return v, f"response field {k}"
    return "", "not present in the response"


def _blank_source_fields(fields):
    """Fields that must not be empty strings in a configuration's `parameters`.

    The API ACCEPTS an empty sqs_url — it is a well-formed string — and the resulting
    configuration then polls nothing forever, with no error anywhere to find it by.
    Whatever produced the value (a queue lookup that missed, a hand-edited record, a
    stack whose outputs were never pasted), sending it is never the intent.
    """
    try:
        params = json.loads(fields.get("parameters") or "{}")
    except (ValueError, TypeError):
        return []
    if not isinstance(params, dict):
        return []
    watch = ("sqs_url", "sqs_queue_arn", "role_arn", "external_id", "region")
    return [k for k in watch if k in params and str(params[k]).strip() == ""]

def _require_fields(p):
    """`fields` is the multipart body for validate/create. Missing or wrong-typed it is
    a caller bug, but it must still read as an answer rather than a stack trace."""
    f = p.get("fields")
    if not isinstance(f, dict) or not f:
        raise ValueError("This request needs a `fields` object holding the configuration "
                         "form (name, integration_id, parameters, …). None was sent — "
                         "go back to the Security lane and rebuild it from the deployment record.")
    return f

@action("validate")
def _a_validate(base, key, tenant, p):
    return abs_api("POST", base, "/v2/configurations/validate", key, tenant,
                   form=_require_fields(p))

@action("create")
def _a_create(base, key, tenant, p):
    blank = _blank_source_fields(_require_fields(p))
    if blank:
        return 422, {"detail": f"Refusing to create: {', '.join(blank)} "
                               f"{'is' if len(blank) == 1 else 'are'} empty. The platform would "
                               "accept this and the configuration would silently ingest nothing. "
                               "Go back to the deployment record and fill in the value(s) — for "
                               "sqs_url that usually means the CloudFormation outputs were never "
                               "captured for this source.",
                     "kind": "input", "blank_fields": blank}
    return abs_api("POST", base, "/v2/configurations/", key, tenant, form=p["fields"])

@action("queue_users")
def _a_queue_users(base, key, tenant, p):
    """Which existing configurations already consume a given SQS queue.

    THE most damaging misconfiguration in this product, and the one the platform will
    happily accept: SQS is a COMPETING-CONSUMER queue. Two configurations polling one
    queue do not each see every message — each receive() takes messages away from the
    other. You get a random split, silently, forever. There is no server-side filter on
    receive and no way to peek-and-leave, so this cannot be configured around: it is
    what an SQS queue IS.

    The list endpoint does not return `parameters`, so the queue can only be discovered
    by fetching each configuration (verified against a live tenant). That is N calls, so
    the scan is bounded and reports honestly when it was truncated rather than implying
    a clean result.
    """
    want = (p.get("sqs_url") or "").strip()
    if not want:
        raise ValueError("sqs_url is required to check for a queue collision.")
    limit = int(p.get("limit", 60))
    st, body = abs_api("GET", base, f"/v2/configurations/?page_size={limit}", key, tenant)
    if st >= 300:
        return st, {"detail": "Could not list configurations to check the queue.", "body": body}
    items = (body or {}).get("items") or []
    truncated = len(items) >= limit
    users, checked, unreadable = [], 0, 0
    for it in items:
        cid = it.get("nanoid") or it.get("id") or it.get("configuration_id")
        if not cid:
            unreadable += 1
            continue
        s2, g = abs_api("GET", base, f"/v2/configurations/{urllib.parse.quote(str(cid))}",
                        key, tenant)
        if s2 >= 300:
            unreadable += 1
            continue
        checked += 1
        params = g.get("parameters")
        if isinstance(params, str):
            try:
                params = json.loads(params)
            except ValueError:
                params = {}
        if isinstance(params, dict) and (params.get("sqs_url") or "").strip() == want:
            users.append({"id": cid, "name": g.get("name"), "active": g.get("active"),
                          "integration_id": g.get("integration_id")})
    return 200, {"sqs_url": want, "users": users, "checked": checked,
                 "unreadable": unreadable, "truncated": truncated,
                 "note": ("Scanned the first %d configurations%s. %d could not be read."
                          % (checked, " (MORE EXIST — result is not exhaustive)" if truncated else "",
                             unreadable))}

@action("diagnose")
def _a_diagnose(base, key, tenant, p):
    """Walk the collection chain for ONE existing configuration and say where it breaks.

    Works with nothing but an Abstract API key — no AWS access, no new role, no create.
    That matters: every other path through this app needs AWS rights, so this is the
    one thing anybody can run against a tenant today.

    The decisive evidence is the collector's own execution log. `download_url` on an
    execution-log entry is a presigned URL, so it is fetched HERE and not in the browser
    (the page's CSP allows connect-src 'self' only, deliberately).
    """
    cid = (p.get("config_id") or "").strip()
    if not cid:
        raise ValueError("config_id is required — pick a configuration to diagnose.")
    steps, facts = [], {}
    def step(name, state, detail, where="abstract", fix=""):
        steps.append({"name": name, "state": state, "detail": detail, "where": where, "fix": fix})

    # 1 · does it exist, and is it switched on
    st, cfg = abs_api("GET", base, f"/v2/configurations/{urllib.parse.quote(cid)}", key, tenant)
    if st >= 300:
        step("Configuration exists", "fail", f"HTTP {st} fetching the configuration.", "abstract",
             "Check the id, and that your key is for this tenant.")
        return 200, {"steps": steps, "facts": facts}
    facts["name"] = cfg.get("name")
    facts["integration_id"] = cfg.get("integration_id")
    params = cfg.get("parameters")
    if isinstance(params, str):
        try:
            params = json.loads(params)
        except ValueError:
            params = {}
    params = params if isinstance(params, dict) else {}
    facts["sqs_url"] = params.get("sqs_url", "")
    facts["s3_bucket"] = params.get("s3_bucket", "")
    facts["role_arn"] = params.get("role_arn", "")
    facts["dataformat"] = params.get("dataformat", "")
    active = bool(cfg.get("active"))
    step("Configuration is active", "ok" if active else "fail",
         "active=true — it is scheduled to poll." if active else
         "active=false — it will never poll, whatever AWS is doing.", "abstract",
         "" if active else "Enable it, or this diagnosis stops here.")

    # 2 · has it EVER collected anything (statistics are LIFETIME, not per-day)
    stats = cfg.get("statistics") or {}
    ev = stats.get("event_collected") or 0
    facts["event_collected_lifetime"] = ev
    step("Has ever collected events", "ok" if ev else "warn",
         f"{ev:,} events collected in the lifetime of this configuration."
         if ev else "Zero events, ever. Nothing has ever arrived — treat this as a "
                    "first-time setup problem, not a regression.", "abstract")

    # 3 · is it actually running
    st, el = abs_api("GET", base,
                     f"/v2/configurations/{urllib.parse.quote(cid)}/execution-logs?page_size=10",
                     key, tenant)
    runs = (el or {}).get("items") or []
    facts["runs_seen"] = len(runs)
    if runs:
        facts["last_run"] = runs[0].get("start_time")
        step("Collector is running", "ok",
             f"{len(runs)} recent run(s); latest started {runs[0].get('start_time')}.", "abstract")
    else:
        step("Collector is running", "fail",
             "No execution logs at all. The collector has not run — so nothing downstream "
             "can be diagnosed yet.", "abstract",
             "If the configuration is active and this is empty, raise it with support: the "
             "scheduler is not picking it up.")

    # 4 · READ the log — this is the branch point between an AWS problem and ours
    log_text = ""
    if runs and runs[0].get("download_url"):
        try:
            raw = urllib.request.urlopen(runs[0]["download_url"], timeout=25).read()
            log_text = (gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).decode("utf-8", "replace")
        except Exception as e:                                    # noqa: BLE001
            step("Read the collector log", "warn",
                 f"Could not download the execution log ({type(e).__name__}). The presigned "
                 "URL may have expired — reload and try again.", "abstract")
    if log_text:
        low = log_text.lower()
        facts["log_chars"] = len(log_text)
        errs = [l for l in log_text.splitlines()
                if '"level": "error"' in l.lower() or '"level": "critical"' in l.lower()]
        facts["log_errors"] = errs[:6]
        # The two signatures that decide who owns the problem.
        empty_q = any(s in low for s in ("0 messages", "no messages", "empty queue",
                                         "received 0", "messages: 0"))
        parsed_none = any(s in low for s in ("0 events", "no events", "events: 0"))
        if "accessdenied" in low or "access denied" in low:
            step("Collector could read the source", "fail",
                 "The log contains AccessDenied. The role exists and was assumed, but it is not "
                 "allowed to read the object or the queue.", "aws",
                 "Check the role's S3 GetObject scope against the PREFIX being written, and — if "
                 "the bucket is SSE-KMS — that the role has kms:Decrypt on the key.")
        elif empty_q and not parsed_none:
            step("Messages are arriving on the queue", "fail",
                 "The collector polled and found an EMPTY queue. This is an AWS-side problem: "
                 "nothing is being published to it.", "aws",
                 "In order: is the producer writing objects at all; is the bucket notification "
                 "attached and does its prefix/suffix match the keys; is the producer allowed to "
                 "send to the queue (queue policy); and if the queue is encrypted, does the "
                 "producer have kms:GenerateDataKey* in the KEY POLICY — that last one fails "
                 "silently and never reaches the DLQ.")
        elif parsed_none:
            step("Objects are being parsed", "fail",
                 "Messages arrived but produced no events. The objects are reaching the collector "
                 "and failing to decode — this is a format problem, not a permissions problem.",
                 "abstract",
                 f"Check dataformat (currently {facts['dataformat'] or 'unset'!r}) against what the "
                 "feed actually writes. There is no csv decoder: convert to NDJSON upstream and use "
                 "'nd'. Also check json_key if the events are wrapped in a key.")
        elif errs:
            step("Collector log is clean", "warn",
                 f"{len(errs)} error line(s) in the last run.", "abstract",
                 "See the log lines below — they name the failing step.")
        else:
            step("Collector log is clean", "ok",
                 "No errors, no empty-queue and no zero-event signature in the last run.", "abstract")

    # 5 · the silent killer: another configuration on the same queue
    if facts["sqs_url"]:
        st2, q = _a_queue_users(base, key, tenant, {"sqs_url": facts["sqs_url"], "limit": 60})
        others = [u for u in ((q or {}).get("users") or []) if str(u.get("id")) != str(cid)]
        step("This queue has exactly one consumer", "ok" if not others else "fail",
             "No other configuration polls this queue."
             if not others else
             f"{len(others)} other configuration(s) also poll this queue: "
             + ", ".join(str(u.get('name') or u.get('id')) for u in others)
             + ". SQS delivers each message to exactly ONE reader, so these are stealing each "
               "other's data at random. Every config looks healthy and all of them are missing "
               "events.", "abstract",
             "" if others == [] else "Give each source its own queue. This is the single worst "
                                     "failure mode in the product and it never reports an error.")
        facts["queue_scan"] = (q or {}).get("note", "")
    return 200, {"steps": steps, "facts": facts,
                 "log_tail": log_text.splitlines()[-40:] if log_text else []}

@action("configs")
def _a_configs(base, key, tenant, p):
    path = f"/v2/configurations/?page_size={int(p.get('page_size', 100))}"
    if p.get("name"):
        path += "&name=" + urllib.parse.quote(p["name"])
    return abs_api("GET", base, path, key, tenant)

@action("execution_logs")
def _a_execlogs(base, key, tenant, p):
    cid = urllib.parse.quote(str(p.get("config_id", "")))
    return abs_api("GET", base, f"/v2/configurations/{cid}/execution-logs?page_size=10", key, tenant)

# error interpreter — shared by validate/create/troubleshoot in the UI
ERROR_PLAYBOOK = [
    {"match": ["assumerole", "sts"], "headline": "Abstract could not assume the IAM role.",
     "fix": "If the role was deployed in the last minute this is usually IAM propagation — wait ~60s "
            "and validate again before anything else. Still failing: the trust policy must name YOUR "
            "tenant's Abstract account AND the exact External ID from the handoff. Any mismatch (wrong "
            "tenant's account, regenerated External ID) fails here. Send the handoff back to DevOps with "
            "both values to re-deploy — do not regenerate the External ID on this side."},
    {"match": ["kms", "decrypt"], "headline": "The source is SSE-KMS encrypted and decryption failed.",
     "fix": "Two sides: the ROLE needs kms:Decrypt on the key, and (for delivery) the PRODUCER service "
            "(s3/sns/events.amazonaws.com) needs kms:GenerateDataKey*+Decrypt in the KEY POLICY — IAM alone "
            "is not enough, and that failure is silent (never reaches the queue or its DLQ)."},
    {"match": ["extra field"], "headline": "A parameter this connector doesn't accept was sent.",
     "fix": "Remove the flagged field (e.g. dataformat/json_key belong ONLY to the generic S3 source; "
            "template_name is never a configuration parameter)."},
    {"match": ["field required", "missing"], "headline": "A required parameter is missing.",
     "fix": "Add the missing field named in the message — usually a handoff field that wasn't filled."},
    {"match": ["accessdenied"], "headline": "Access denied reading the source.",
     "fix": "Check bucket/log-group/stream names, region, and the prefix scoping in the role's permission policy."},
]

# ─────────────────────────────────────────────────────────────────────────────
# AWS deploy jobs (background threads; log streamed to the UI by polling)
# ─────────────────────────────────────────────────────────────────────────────
JOBS = {}
JOBS_MAX = 50          # a long session must not grow this without bound
JOBS_LOCK = threading.Lock()

def _job_log(jid, line):
    with JOBS_LOCK:
        JOBS[jid]["log"].append(line)

def run_deploy_job(jid, template, stack, region, params):
    # Bound before the try: if the write raises (a non-UTF-8 Windows code page cannot
    # encode the em dash every template carries) the finally clause must not itself
    # raise UnboundLocalError and mask the real error.
    tpl = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False,
                                         encoding="utf-8", newline="\n") as f:
            tpl = f.name
            f.write(template)
        cmd = ["aws", "cloudformation", "deploy", "--template-file", tpl,
               "--stack-name", stack, "--capabilities", "CAPABILITY_IAM",
               "--region", region, "--no-cli-pager"]
        if params:
            cmd += ["--parameter-overrides"] + [f"{k}={v}" for k, v in params.items()]
        _job_log(jid, "$ " + " ".join(cmd[:6]) + " …")
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in p.stdout:
            _job_log(jid, line.rstrip())
        rc = p.wait()
        if rc != 0:
            # surface the real failure reasons, not the cascade
            ev = subprocess.run(["aws", "cloudformation", "describe-stack-events", "--stack-name", stack,
                                 "--region", region, "--max-items", "30", "--output", "json"],
                                capture_output=True, text=True)
            if ev.returncode == 0:
                try:
                    events = json.loads(ev.stdout).get("StackEvents", [])
                    for e in events:
                        rs = e.get("ResourceStatus", "")
                        if rs.endswith("FAILED") and "cancelled" not in (e.get("ResourceStatusReason") or "").lower():
                            _job_log(jid, f"FAILED {e.get('LogicalResourceId')}: {e.get('ResourceStatusReason')}")
                except json.JSONDecodeError:
                    pass
            with JOBS_LOCK:
                JOBS[jid]["status"] = "failed"
            return
        d = subprocess.run(["aws", "cloudformation", "describe-stacks", "--stack-name", stack,
                            "--region", region, "--query", "Stacks[0].Outputs", "--output", "json"],
                           capture_output=True, text=True)
        outputs, mapped = [], {}
        if d.returncode == 0 and d.stdout.strip():
            outputs = json.loads(d.stdout) or []
            for out in outputs:
                k = CFN_OUTPUT_MAP.get(out.get("OutputKey"))
                if k and k != "_handoff_json":
                    mapped[k] = out.get("OutputValue")
                # multi-source per-queue outputs
                m = re.match(r"Queue(Url|Arn)(.+)", out.get("OutputKey", ""))
                if m:
                    mapped.setdefault("queues", {}).setdefault(m.group(2), {})[
                        "sqs_url" if m.group(1) == "Url" else "sqs_queue_arn"] = out.get("OutputValue")
        mapped.setdefault("region", region)
        mapped["stack_name"] = stack
        with JOBS_LOCK:
            JOBS[jid].update({"status": "done", "outputs_raw": outputs, "outputs": mapped})
        _job_log(jid, "✓ deploy complete — outputs captured")
    except FileNotFoundError:
        _job_log(jid, "aws CLI not found")
        with JOBS_LOCK:
            JOBS[jid]["status"] = "failed"
    except Exception as e:  # surfaced to UI; never crash the server thread
        _job_log(jid, f"error: {e}")
        with JOBS_LOCK:
            JOBS[jid]["status"] = "failed"
    finally:
        if tpl:
            try:
                os.unlink(tpl)
            except OSError:
                pass

# ─────────────────────────────────────────────────────────────────────────────
# Handoff schema
# ─────────────────────────────────────────────────────────────────────────────
FAMILY_REQUIRED = {
    "s3_sqs_role": ["region", "role_arn", "external_id", "s3_bucket", "sqs_url", "sqs_queue_arn"],
    # S3 EXPORT has no queue at all — Abstract lists and polls the bucket. Demanding an
    # sqs_url here would make two real integrations (S3 Export, Devo S3) unonboardable.
    "s3_export_role": ["region", "role_arn", "external_id", "s3_bucket"],
    "sqs_role": ["region", "role_arn", "external_id", "sqs_url", "sqs_queue_arn"],
    "kinesis_role": ["region", "role_arn", "external_id", "stream_name"],
    "cloudwatch_logs_api_role": ["region", "role_arn", "external_id", "log_group_name"],
    "cloudwatch_metrics_api_role": ["region", "role_arn", "external_id"],
}


# ── Configuration parameters per family — DISCOVERED FROM THE LIVE API ────────
# The setup doc lists the CloudFormation parameters but NOT the configuration
# parameters, and three families demand fields it never mentions. Each entry below was
# established by validating against a real tenant and reading back what the API said
# was missing, until every family reached its AssumeRole attempt (ACME, 2026-07-29):
#
#   sqs_role                     batch_size, visibility_timeout, wait_time   ← undocumented
#   cloudwatch_metrics_api_role  namespace                                   ← undocumented
#   s3_export_role               s3_bucket AND s3_bucket_name (both)         ← undocumented
#   cloudwatch_logs_api_role     log_stream_name_match_pattern
#   kinesis_role                 stream_name
#   s3_sqs_role                  s3_bucket, sqs_url, sqs_queue_arn
#
# Sending a family's payload without these returns
# "Missing mandatory fields for configuration: <name> and those fields are …" — so
# omitting them is not a soft failure, it blocks onboarding outright.
#
# `template_name` is NOT a configuration parameter for ANY integration: the doc's
# example payload includes it, and the API rejects it with "Extra fields …" on the
# generic S3 source, CloudTrail and GuardDuty alike (all three re-tested live). Do not
# add it back on the strength of the document.
FAMILY_PARAMS = {
    "s3_sqs_role": {
        "from_record": ["s3_bucket", "sqs_url", "sqs_queue_arn"],
        "defaults": {},
        "asks": {}},
    "s3_export_role": {
        # Yes, both spellings. The API demands s3_bucket_name as well as s3_bucket.
        "from_record": ["s3_bucket"],
        "defaults": {},
        "asks": {},
        "mirror": {"s3_bucket_name": "s3_bucket"}},
    "sqs_role": {
        "from_record": ["sqs_url", "sqs_queue_arn"],
        "defaults": {"batch_size": "10", "visibility_timeout": "300", "wait_time": "20"},
        "asks": {"batch_size": "Messages per receive call (1-10)",
                 "visibility_timeout": "Seconds a received message stays hidden",
                 "wait_time": "Long-poll seconds (0-20; 20 costs least)"}},
    "kinesis_role": {
        "from_record": ["stream_name"],
        "defaults": {}, "asks": {}},
    "cloudwatch_logs_api_role": {
        "from_record": ["log_group_name"],
        "defaults": {"log_stream_name_match_pattern": ".*"},
        "asks": {"log_stream_name_match_pattern": "Regex selecting log streams ('.*' = all)"}},
    "cloudwatch_metrics_api_role": {
        "from_record": [],
        "defaults": {"namespace": "AWS/EC2"},
        "asks": {"namespace": "CloudWatch namespace, e.g. AWS/EC2 or AWS/RDS"}},
}

def family_params(family, record_aws, answers=None):
    """The exact `parameters` payload for a family: record fields + required extras."""
    spec = FAMILY_PARAMS.get(family) or FAMILY_PARAMS["s3_sqs_role"]
    a = record_aws or {}
    out = {}
    for k in spec["from_record"]:
        if a.get(k) not in (None, ""):
            out[k] = a[k]
    for k, v in spec["defaults"].items():
        out[k] = (answers or {}).get(k) or v
    for k, src in (spec.get("mirror") or {}).items():
        if out.get(src) not in (None, ""):
            out[k] = out[src]
    return out


def integration_capabilities(integration_id):
    """What is ACTUALLY possible for one integration — the gate on the DevOps options.

    Three axes get conflated constantly: what the source is, how Abstract reaches it
    (the role family), and the S3 event-routing design. The third only exists where the
    family HAS a queue and the CUSTOMER owns the bucket. Offering EventBridge for a
    Kinesis stream, or asking someone to build notifications on a CrowdStrike-owned
    bucket, is not a harmless extra option — it sends them to configure something that
    cannot work. So the matrix decides, not the UI.
    """
    m = load_content().get("integration-matrix") or {}
    rows = {i["id"]: i for i in (m.get("integrations") or [])}
    fams = m.get("families") or {}
    row = rows.get(integration_id)
    if not row:
        return {"known": False, "routing": [], "filtersApply": False,
                "why": f"{integration_id} is not in the matrix — treat as generic S3+SQS and verify."}
    fam = fams.get(row["family"], {})
    vendor_owned = row.get("bucketOwner") == "vendor"
    return {
        "known": True, "family": row["family"], "label": row["label"],
        "kind": row.get("kind"), "vendor": row.get("vendor"),
        "bucketOwner": row.get("bucketOwner"),
        # Routing is the INTERSECTION of what the family supports and what this
        # integration allows — a vendor-owned bucket has no routing for us to build.
        "routing": [] if (vendor_owned or not fam.get("routingApplies")) else row.get("routing") or [],
        "filtersApply": bool(fam.get("filtersApply")) and not vendor_owned,
        "hasQueue": bool(fam.get("hasQueue")), "hasBucket": bool(fam.get("hasBucket")),
        "needsConfirmation": bool(row.get("needsConfirmation")),
        "note": row.get("note", ""), "familyWhy": fam.get("why", ""),
    }


# ── Build order: what must exist BEFORE the role, and who makes it ────────────
# The single most confusing thing about this onboarding, and the app was silent on it.
#
# Abstract's official templates are ROLE-ONLY. `abstract_integration_role.yaml` takes
# S3BucketName and SQSQueueArn as PARAMETERS — so the bucket, the queue, the queue
# policy and the S3 notification must already exist before it is deployed. It creates
# no data plane at all, and there is no official template that creates an SNS topic or
# an SQS queue. That is the gap this app fills: our s3-new and multisource templates DO
# build the data plane (queues, DLQs, alarms, SNS topic + subscriptions, EventBridge
# rules) and then the role, in one stack.
#
# So the real order is always: DATA PLANE → ROLE → (role ARN) → API create. The External
# ID and the Abstract account are inputs to the ROLE step, minted by SecOps beforehand;
# the role ARN is the OUTPUT that SecOps needs back. A template alone never resolves
# this, which is exactly the confusion worth naming out loud.
BUILD_ORDER = {
    "s3-existing": {
        "dataPlane": "must already exist",
        "prereqs": ["S3 bucket (yours)", "SQS queue + queue policy allowing s3.amazonaws.com",
                    "S3 -> SQS notification on the bucket, scoped by prefix/suffix"],
        "creates": ["IAM role Abstract assumes"],
        "needs": ["S3BucketName", "SQSQueueArn", "ExternalId", "AbstractAWSAccountId"],
        "outputs": ["AbstractIntegrationRoleArn"],
        "weBuildIt": "The generated CLI script creates the queue, applies the queue policy and "
                     "READ-MERGE-WRITES the notification. Or pick 'new bucket' / 'multi-source' "
                     "to get the whole data plane as CloudFormation instead.",
        "gotcha": "This template alone does NOT make events flow — with no queue and no "
                  "notification the configuration validates green and ingests nothing."},
    "s3-new": {
        "dataPlane": "created here",
        "prereqs": ["Nothing — the bucket is created by this stack"],
        "creates": ["S3 bucket", "SQS queue (+ DLQ + alarm)", "queue policy",
                    "S3 -> SQS notification", "IAM role"],
        "needs": ["NewBucketName", "ExternalId", "AbstractAWSAccountId"],
        "outputs": ["RoleArn", "QueueUrl", "QueueArn", "BucketName"],
        "weBuildIt": "One stack, nothing to pre-create. The simplest path when the bucket is new.",
        "gotcha": "The bucket name must be globally unique."},
    "multisource": {
        "dataPlane": "created here (except the bucket notification)",
        "prereqs": ["The S3 bucket (existing, yours)"],
        "creates": ["one SQS queue per source (+ DLQ + alarm each)", "queue policies",
                    "SNS topic + subscriptions (sns mode)", "EventBridge rules (eventbridge mode)",
                    "IAM role covering every queue"],
        "needs": ["BucketName", "ExternalId", "AbstractAWSAccountId"],
        "outputs": ["AbstractIntegrationRoleArn", "QueueUrl<Source>", "QueueArn<Source>"],
        "weBuildIt": "This is the template Abstract does not ship — queues, routing and the role "
                     "together. The CLI script then attaches the bucket notification.",
        "gotcha": "CloudFormation cannot modify an existing bucket's notification config, so the "
                  "final S3 -> SQS/SNS/EventBridge attachment is a separate step in EVERY mode."},
    "crossaccount": {
        "dataPlane": "partly owned by other accounts",
        "prereqs": ["S3 bucket in the OWNER's account", "SQS queue (may be a third account)"],
        "creates": ["IAM role", "plus the bucket policy and queue policy their owners must apply"],
        "needs": ["S3BucketName", "BucketOwnerAccountId", "SQSQueueArn", "ExternalId",
                  "AbstractAWSAccountId"],
        "outputs": ["AbstractIntegrationRoleArn"],
        "weBuildIt": "Three files: the role stack, plus bucket-policy.json and queue-policy.json "
                     "for the accounts that own those resources.",
        "gotcha": "AWS needs an Allow in BOTH the identity policy and the resource policy. If the "
                  "bucket policy is missing, validate STILL PASSES (it only proves AssumeRole) and "
                  "the failure appears later as GetObject 403 with messages dead-lettering."},
    "s3-export": {
        "dataPlane": "must already exist",
        "prereqs": ["S3 bucket (yours or the vendor's)"],
        "creates": ["IAM role (S3 read only)"],
        "needs": ["S3BucketName", "ExternalId", "AbstractAWSAccountId"],
        "outputs": ["AbstractIntegrationRoleArn"],
        "weBuildIt": "Nothing to build — no queue, no notification. Abstract lists and polls.",
        "gotcha": "The payload needs BOTH s3_bucket and s3_bucket_name (live-verified)."},
    "sqs": {
        "dataPlane": "must already exist, and is fed by someone else",
        "prereqs": ["SQS queue", "whatever produces its messages (SNS, another app, a vendor)"],
        "creates": ["IAM role (SQS consume only)"],
        "needs": ["SQSQueueArn", "ExternalId", "AbstractAWSAccountId"],
        "outputs": ["AbstractSQSIntegrationRoleArn"],
        "weBuildIt": "Nothing — the producer side is upstream of this onboarding.",
        "gotcha": "Requires batch_size, visibility_timeout and wait_time in the API payload "
                  "(live-verified, undocumented). Never point two configurations at one queue."},
    "kinesis": {
        "dataPlane": "must already exist",
        "prereqs": ["Kinesis data stream (and whatever writes to it)"],
        "creates": ["IAM role (stream read)"],
        "needs": ["KinesisStreamName", "ExternalId", "AbstractAWSAccountId"],
        "outputs": ["AbstractKinesisIntegrationRoleArn"],
        "weBuildIt": "Nothing.",
        "gotcha": "If the stream is encrypted, add the KMS key ARN."},
    "cloudwatch-logs": {
        "dataPlane": "must already exist",
        "prereqs": ["CloudWatch log group (for Bedrock: enable model-invocation logging first)"],
        "creates": ["IAM role (logs read)"],
        "needs": ["LogGroupName", "ExternalId", "AbstractAWSAccountId"],
        "outputs": ["AbstractCloudWatchLogsIntegrationRoleArn"],
        "weBuildIt": "Nothing.",
        "gotcha": "Requires log_stream_name_match_pattern in the API payload."},
    "cloudwatch-metrics": {
        "dataPlane": "nothing to build",
        "prereqs": ["None — metrics already exist"],
        "creates": ["IAM role (metrics + rds:DescribeDBInstances, account-wide)"],
        "needs": ["ExternalId", "AbstractAWSAccountId"],
        "outputs": ["AbstractCloudWatchMetricsIntegrationRoleArn"],
        "weBuildIt": "Nothing.",
        "gotcha": "Requires namespace in the API payload (live-verified, undocumented)."},
}

# ─────────────────────────────────────────────────────────────────────────────
# Unstructured paste. The AWS side rarely sends a clean JSON record — it is a
# console screenshot retyped, a Slack message, `aws cloudformation describe-stacks`
# output, or a wall of `Key  Value` rows. Asking them to reformat it is how the
# handoff stalls, so take ANY text and pull the values out of it.
#
# Everything here is anchored on ARN and URL grammar, which is unambiguous — there is
# no guessing from field labels, because labels are exactly what varies between a
# console, a CLI table and a person typing from memory.
# ─────────────────────────────────────────────────────────────────────────────
PARSE_PATTERNS = [
    ("role_arn",       r"arn:aws[a-z-]*:iam::\d{12}:role/[A-Za-z0-9+=,.@_/-]+"),
    ("sqs_queue_arn",  r"arn:aws[a-z-]*:sqs:[a-z0-9-]+:\d{12}:[A-Za-z0-9_-]+"),
    ("sqs_url",        r"https://sqs\.[a-z0-9-]+\.amazonaws\.com(?:\.cn)?/\d{12}/[A-Za-z0-9_-]+"),
    ("stream_name",    r"arn:aws[a-z-]*:kinesis:[a-z0-9-]+:\d{12}:stream/([A-Za-z0-9_.-]+)"),
    ("log_group_name", r"arn:aws[a-z-]*:logs:[a-z0-9-]+:\d{12}:log-group:([A-Za-z0-9_./-]+)"),
    ("s3_bucket",      r"arn:aws[a-z-]*:s3:::([a-z0-9][a-z0-9.-]{1,61}[a-z0-9])"),
    ("s3_bucket",      r"s3://([a-z0-9][a-z0-9.-]{1,61}[a-z0-9])"),
    ("external_id",    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"),
]


def parse_unstructured(text, family="s3_sqs_role"):
    """Pull the handoff values out of arbitrary pasted text.

    Returns {fields, found, missing, notes}. Never raises on junk input: an empty
    result with everything listed as missing is a useful answer, a traceback is not.
    """
    text = str(text or "")
    fields, notes = {}, []
    for key, pat in PARSE_PATTERNS:
        if key in fields:
            continue                      # first pattern for a key wins
        m = re.search(pat, text)
        if not m:
            continue
        fields[key] = m.group(1) if m.groups() else m.group(0)

    # Region comes free with any ARN, and is the value people most often forget to send.
    m = re.search(r"arn:aws[a-z-]*:(?:sqs|kinesis|logs|iam)::?([a-z]{2}-[a-z]+-\d)", text)
    if not m:
        m = re.search(r"\b([a-z]{2}-(?:gov-)?[a-z]+-\d)\b", text)
    if m:
        fields["region"] = m.group(1)

    # The queue URL is derivable from its ARN, and AWS shows the ARN while Abstract wants
    # the URL — so this is the single most common transcription error in the handoff.
    if fields.get("sqs_queue_arn") and not fields.get("sqs_url"):
        parts = fields["sqs_queue_arn"].split(":")
        if len(parts) >= 6:
            suffix = ".cn" if parts[3].startswith("cn-") else ""
            fields["sqs_url"] = f"https://sqs.{parts[3]}.amazonaws.com{suffix}/{parts[4]}/{parts[5]}"
            notes.append("Queue URL derived from the queue ARN.")
    if fields.get("sqs_url") and not fields.get("region"):
        m = re.search(r"sqs\.([a-z0-9-]+)\.amazonaws", fields["sqs_url"])
        if m:
            fields["region"] = m.group(1)

    req = FAMILY_REQUIRED.get(family, FAMILY_REQUIRED["s3_sqs_role"])
    missing = [k for k in req if not fields.get(k)]
    # An External ID that is not a UUID is legal to STS but will not be found by the
    # pattern above, so say what happened rather than silently reporting it missing.
    if "external_id" in missing and "external" in text.lower():
        notes.append("Text mentions an External ID but no UUID was found — if yours is "
                     "not a UUID, type it in below.")
    return {"fields": fields, "found": sorted(fields), "missing": missing, "notes": notes}


# ─────────────────────────────────────────────────────────────────────────────
# Attaching the S3 -> SQS notification on a bucket CloudFormation does not manage.
#
# This is the step that silently loses data if it is done casually.
# PutBucketNotificationConfiguration REPLACES the bucket's entire notification
# document — there is no "add one rule" API. So anyone who writes their rule without
# reading the existing one first deletes every other team's rules, and nothing errors:
# their own feed works, and somebody else's Lambda or queue quietly stops.
#
# The generated CLI script read-merge-writes. These steps exist for the people who
# cannot run it — a console-only operator, or someone whose change process needs the
# commands written down.
# ─────────────────────────────────────────────────────────────────────────────
def notification_steps(o):
    """Ordered, copy-pasteable steps to attach the notification. Returns a dict."""
    bucket = str(o.get("bucket") or "<BUCKET>")
    prefix, _ = normalize_prefix(o.get("prefix") or "")
    suffix = str(o.get("suffix") or "")
    qarn = str(o.get("sqs_queue_arn") or "<QUEUE_ARN>")
    region = str(o.get("region") or "<REGION>")
    owner = str(o.get("bucket_owner_account") or "")

    rules = [{"Name": "prefix", "Value": prefix}] if prefix else []
    if suffix:
        rules.append({"Name": "suffix", "Value": suffix})
    entry = {"Id": "abstract-" + (prefix.strip("/").replace("/", "-") or "all"),
             "QueueArn": qarn,
             "Events": ["s3:ObjectCreated:*"]}
    if rules:
        entry["Filter"] = {"Key": {"FilterRules": rules}}

    return {
        "bucket": bucket, "queue_arn": qarn, "prefix": prefix, "suffix": suffix,
        "entry": entry,
        "warning": (
            "PutBucketNotificationConfiguration REPLACES the bucket's whole notification "
            "document. There is no add-one-rule API. Write yours without merging and every "
            "other rule on this bucket is deleted - silently: your feed works, somebody "
            "else's stops."),
        "steps": [
            {"n": 1, "title": "Read what is already there",
             "why": "You are about to overwrite this document, so keep a copy.",
             "cmd": (f"aws s3api get-bucket-notification-configuration \\\n"
                     f"  --bucket {bucket} --region {region}"
                     + (f" \\\n  --expected-bucket-owner {owner}" if owner else "")
                     + " \\\n  --output json > notification-before.json")},
            {"n": 2, "title": "Add your entry to the copy",
             "why": ("Append to the QueueConfigurations list. Do not remove anything. If "
                     "the bucket had no notifications, the file is {} and you create the "
                     "list."),
             "cmd": "# add this object to .QueueConfigurations in notification-before.json\n"
                    + json.dumps(entry, indent=2)},
            {"n": 3, "title": "Check for an overlap before writing",
             "why": ("S3 rejects the WHOLE document if two entries overlap. Its actual rule: "
                     "a conflict needs BOTH prefix and suffix to overlap, and an empty suffix "
                     "matches everything. A rejected write leaves the bucket unchanged, so "
                     "this fails loudly rather than quietly - but it fails."),
             "cmd": ("jq '.QueueConfigurations[] | {Id, QueueArn, "
                     "rules: .Filter.Key.FilterRules}' notification-before.json")},
            {"n": 4, "title": "Write the merged document back",
             "why": "This replaces the document with your merged version.",
             "cmd": (f"aws s3api put-bucket-notification-configuration \\\n"
                     f"  --bucket {bucket} --region {region}"
                     + (f" \\\n  --expected-bucket-owner {owner}" if owner else "")
                     + " \\\n  --notification-configuration file://notification-before.json")},
            {"n": 5, "title": "Prove it works",
             "why": ("S3 notifications are NOT retroactive - objects already in the bucket "
                     "send nothing. Upload a new one. Note that enabling a notification also "
                     "sends an s3:TestEvent, which has no Records array; the collector ignores "
                     "it, so seeing only that means the wiring is right and no object has "
                     "landed yet."),
             "cmd": (f"echo test | aws s3 cp - s3://{bucket}/{prefix}launchpad-probe.json\n"
                     f"aws sqs get-queue-attributes --region {region} \\\n"
                     f"  --queue-url $(aws sqs get-queue-url --region {region} "
                     f"--queue-name $(echo {qarn} | awk -F: '{{print $NF}}') "
                     f"--query QueueUrl --output text) \\\n"
                     "  --attribute-names ApproximateNumberOfMessages")},
        ],
        "console": [
            f"S3 console -> the {bucket} bucket -> Properties",
            "Scroll to Event notifications -> Create event notification",
            f"Name it something identifiable, e.g. {entry['Id']}",
            (f"Prefix: {prefix or '(leave blank for the whole bucket)'}"
             + (f"   Suffix: {suffix}" if suffix else "")),
            "Event types: tick All object create events",
            f"Destination: SQS queue -> {qarn}",
            ("Save. The console merges for you - it adds a rule rather than replacing the "
             "document - which is why it is the safer route if you are unsure."),
        ],
    }


def validate_handoff(h):
    missing, warnings = [], []
    if not isinstance(h, dict):
        return {"ok": False, "missing": ["<not an object>"], "warnings": []}
    # Two producers grew two names for the same field (UI: record_version, CFN/CLI:
    # handoff_version). Accept both, and say something about a version we've never
    # seen instead of importing it silently.
    ver = h.get("handoff_version") or h.get("record_version") or ""
    if not ver:
        warnings.append("no handoff_version/record_version — accepted, but a future "
                        "record format may not import cleanly.")
    elif str(ver) not in ("1.0",):
        warnings.append(f"record version {ver!r} is newer than this Launchpad knows "
                        "(expected 1.0) — fields may be missed; prefer a matching build.")
    fam = h.get("template_family", "")
    aws = h.get("aws", {}) or {}
    srcs = h.get("sources") or []
    req = FAMILY_REQUIRED.get(fam, FAMILY_REQUIRED["s3_sqs_role"])
    if srcs:
        for s in srcs:
            for k in ("name", "sqs_url", "sqs_queue_arn"):
                if not s.get(k):
                    missing.append(f"sources[{s.get('name', '?')}].{k}")
        for k in ("region", "role_arn", "external_id", "s3_bucket"):
            if not aws.get(k):
                missing.append(f"aws.{k}")
    else:
        for k in req:
            if not aws.get(k):
                missing.append(f"aws.{k}")
    if not aws.get("notification_attached") and fam == "s3_sqs_role":
        warnings.append("notification_attached is not true — validate will pass (role check only) "
                        "but NO events will flow until the S3→SQS notification is wired.")
    if not h.get("abstract", {}).get("abstract_account_id"):
        warnings.append("abstract_account_id not recorded — role trust cannot be double-checked against the tenant.")
    return {"ok": not missing, "missing": missing, "warnings": warnings, "family": fam}

# ─────────────────────────────────────────────────────────────────────────────
# HTTP server
# ─────────────────────────────────────────────────────────────────────────────
class Handler(BaseHTTPRequestHandler):
    server_version = "AbstractLaunchpad/1.0"

    def log_message(self, fmt, *args):  # quiet; no header/key logging ever
        pass

    # The page embeds a session token and the user pastes an API key into it, so it is
    # worth spending a header to make sure nothing else can load, frame or exfiltrate
    # from it. 'unsafe-inline' is unavoidable — the whole app is one inline <script>
    # and <style> by design (zero build step, single file) — but everything that could
    # reach OUTSIDE is denied: no remote script, no remote fetch, no framing. The AI
    # proxy is server-side, so the browser never needs an off-box connection.
    CSP = ("default-src 'none'; "
           "script-src 'self' 'unsafe-inline'; "
           "style-src 'self' 'unsafe-inline'; "
           "img-src 'self' data:; "
           "font-src 'self' data:; "
           "connect-src 'self'; "
           "form-action 'none'; "
           "base-uri 'none'; "
           "frame-ancestors " + FRAME_ANCESTORS + "; "
           "object-src 'none'")

    def _send(self, code, body, ctype="application/json", cookie=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", self.CSP)
        # X-Frame-Options has no 'allow this origin' form, so it must follow the CSP
        # rather than contradict it — a DENY here would silently win over a relaxed
        # frame-ancestors and the in-editor preview would stay blank with no clue why.
        if FRAME_ANCESTORS == "'none'":
            self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(data)

    def _client_ip(self):
        return self.client_address[0] if self.client_address else "?"

    def _cookies(self):
        out = {}
        for part in (self.headers.get("Cookie") or "").split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                out[k.strip()] = v.strip()
        return out

    def _secure_cookie(self):
        """Secure flag when the browser's leg of the connection is HTTPS. Behind a
        terminating proxy (App Runner, Codespaces) the socket here is plain HTTP,
        so the only evidence is X-Forwarded-Proto — trusted ONLY when the operator
        says a proxy is in front, because a client can otherwise forge it."""
        if TRUST_FORWARDED_PROTO:
            return (self.headers.get("X-Forwarded-Proto") or "").lower() == "https"
        return False

    def _authed(self):
        return not auth_required() or valid_auth_cookie(self._cookies().get(AUTH_COOKIE))

    def _host_ok(self):
        if host_allowed(self.headers.get("Host"), ALLOWED_HOSTS):
            return True
        self._send(403, {"detail": "This page is not served to that hostname. Open it on "
                                   "127.0.0.1 directly, or set LAUNCHPAD_ALLOWED_HOSTS."})
        return False

    def _guard(self):
        if not self._host_ok():
            return False
        if not self._authed():
            self._send(401, {"detail": "session expired — reload the page and re-enter "
                                       "the access code"})
            return False
        if not hmac.compare_digest(self.headers.get("X-Launchpad-Token") or "", SESSION_TOKEN):
            self._send(403, {"detail": "missing/invalid session token"})
            return False
        return True

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 8_000_000:
            raise ValueError("body too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            # This page EMBEDS the session token, so serving it is handing out the
            # credential. Everything that gates /api has to gate this too, in the same
            # order — that is why both paths now call the same two helpers.
            if not self._host_ok():
                return
            if not self._authed():
                return self._send(200, login_page().encode(), "text/html; charset=utf-8")
            page = "static/index-light.html" if LIGHT else "static/index.html"
            raw = read_asset(page)
            if raw is None:
                return self._send(500, {"detail": f"{page} missing — run from the launchpad directory"})
            html = raw.decode("utf-8").replace("__LAUNCHPAD_TOKEN__", SESSION_TOKEN)
            return self._send(200, html.encode(), "text/html; charset=utf-8")
        if path == "/favicon.ico":
            # Every browser asks for this. Answering 403 from the host guard put a
            # scary-looking failure in the console next to real ones.
            return self._send(204, b"", "image/x-icon")
        if path.startswith("/assets/"):
            rel = "static/" + path.lstrip("/")
            if ".." in rel:
                return self._send(404, {"detail": "not found"})
            raw = read_asset(rel)
            if raw is None:
                return self._send(404, {"detail": "not found"})
            ctype = "image/svg+xml" if rel.endswith(".svg") else "application/octet-stream"
            return self._send(200, raw, ctype)
        if not self._guard():
            return
        if path == "/api/bootstrap":
            return self._send(200, {
                "content": load_content(), "catalog": CATALOG,
                # One source of truth for per-family params — the browser must not
                # re-derive a contract that was established against the live API.
                "familyParams": FAMILY_PARAMS, "familySpec": FAMILY_SPEC,
                # The manual-entry form renders its fields from this.
                "familyRequired": FAMILY_REQUIRED,
                "matrix": (load_content().get("integration-matrix") or {}),
                "buildOrder": BUILD_ORDER,
                "templateFamilies": TEMPLATE_FAMILIES, "bases": DEFAULT_BASES,
                "preflight": preflight(), "errorPlaybook": ERROR_PLAYBOOK,
                "aiProviders": {k: {kk: vv for kk, vv in v.items() if kk != "probe"}
                                for k, v in AI_PROVIDERS.items()},
                "light": LIGHT, "formats": LIGHT_FORMATS if LIGHT else ALL_FORMATS,
                # The pages hide every API-key step when this is false, so the UI and
                # the router answer the same question from the same function.
                "apiProxy": api_proxy_allowed(), "apiProxyReason": API_PROXY_MSG,
            })
        if path == "/api/ai/local":
            return self._send(200, {"local": ai_detect_local()})
        if path == "/api/errors":
            return self._send(200, {"errors": list(reversed(ERRORS))})
        if path.startswith("/api/jobs/"):
            jid = path.rsplit("/", 1)[1]
            with JOBS_LOCK:
                job = JOBS.get(jid)
                return self._send(200 if job else 404,
                                  dict(job) if job else {"detail": "unknown job"})
        return self._send(404, {"detail": "not found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        # /auth runs BEFORE _guard on purpose: the caller has neither a session token
        # nor a cookie yet — obtaining one is the entire point of the call. It still
        # gets the Host check, and it is the only unauthenticated POST on the server.
        if path == "/auth":
            if not self._host_ok():
                return
            return self._do_auth()
        if not self._guard():
            return
        # Before the body is read or a single field is validated: a refused route must
        # never reach code that builds an argv.
        if EXPORT_ONLY and path in LOCAL_EXEC_ROUTES:
            return self._send(403, {"detail": EXPORT_ONLY_MSG, "kind": "export_only",
                                    "capability": LOCAL_EXEC_ROUTES[path]})
        # Same position, same reason: refuse before the body (which holds the key) is
        # even read, let alone parsed or forwarded.
        if path == API_PROXY_ROUTE and not api_proxy_allowed():
            return self._send(403, {"detail": API_PROXY_MSG, "kind": "api_proxy_refused"})
        try:
            p = self._body()
        except (ValueError, json.JSONDecodeError) as e:
            return self._send(400, {"detail": str(e)})
        try:
            return self._route_post(path, p)
        except Exception as e:                     # noqa: BLE001 — see below
            # Never leave the browser waiting: an unhandled error must still be an
            # HTTP response, and must reach the journal so Diagnostics can show it.
            record_error("internal", f"POST {path} raised {type(e).__name__}: {e}",
                         {"path": path, "keys": sorted(p.keys()) if isinstance(p, dict) else None})
            return self._send(500, {"detail": f"Internal error handling {path}: "
                                              f"{type(e).__name__}: {e}",
                                    "kind": "internal"})

    def _do_auth(self):
        ip = self._client_ip()
        wait = auth_throttled(ip)
        if wait:
            # Deliberately says how long. A silent rejection reads as a wrong code and
            # the honest user keeps guessing a code that was right all along.
            return self._send(429, {"detail": f"Too many failed attempts. Try again in "
                                              f"{wait}s."})
        try:
            code = (self._body() or {}).get("code", "")
        except (ValueError, json.JSONDecodeError):
            code = ""
        # compare_digest on both sides so a wrong code costs the same time as a right
        # one; a plain == leaks the prefix length through timing.
        if not ACCESS_CODE or not hmac.compare_digest(str(code), ACCESS_CODE):
            note_auth_fail(ip)
            return self._send(403, {"detail": "That access code was not accepted."})
        note_auth_ok(ip)
        flags = f"{AUTH_COOKIE}={mint_auth_cookie()}; Path=/; HttpOnly; SameSite=Strict; Max-Age={AUTH_TTL}"
        if self._secure_cookie():
            flags += "; Secure"
        return self._send(200, {"ok": True}, cookie=flags)

    def _route_post(self, path, p):
        if path == "/api/abstract/request":
            act = p.get("action", "")
            fn = ABS_ACTIONS.get(act)
            if not fn:
                return self._send(400, {"detail": f"unknown action {act!r}"})
            base = p.get("base") or DEFAULT_BASES["prod"]
            if not base.startswith("https://"):
                return self._send(400, {"detail": "base must be https"})
            key, tenant = p.get("key", ""), p.get("tenant", "")
            if not key:
                return self._send(400, {"detail": "API key required (held in your browser tab only)"})
            try:
                status, body = fn(base, key, tenant, p.get("payload") or {})
            except ValueError as e:
                # A malformed payload is the caller's mistake, not a server fault —
                # say what is missing instead of leaking a KeyError as a 500.
                return self._send(422, {"detail": str(e), "kind": "input"})
            return self._send(200, {"status": status, "body": body})
        if path == "/api/sources/check":
            # Live feedback while the sources are being typed, using the SAME rules the
            # generators enforce. Overlap findings were computed and returned on generate
            # but never shown anywhere, so the first sign of a collision was a template
            # that refused to build — or worse, duplicate ingestion.
            rows = [s for s in (p.get("sources") or []) if s.get("name") or s.get("prefix")]
            try:
                validated_sources({"sources": rows})
                err = None
            except ValueError as e:
                err = str(e)
            return self._send(200, {"error": err, "overlap": overlap_findings(rows),
                                    "keys": {str(s.get("name", "")): source_key(s.get("name"))
                                             for s in rows}})
        if path == "/api/templates/generate":
            try:
                kind, scen, opts = p.get("kind"), p.get("scenario"), p.get("options") or {}
                # Validate ONCE, here, for every format. The rule used to live inside the
                # CloudFormation and Terraform generators, so asking for CLI/Ansible/GHA
                # alone produced artifacts from input the other two reject — same button,
                # different answer depending on the dropdown.
                # The UI sends kms as a boolean; a direct API caller may send the
                # documented "none"/"cmk" strings — and "none" is TRUTHY, which
                # switched CMK statements on with placeholder key ARNs.
                opts["kms"] = opts.get("kms") in (True, "cmk", "true", "True")
                prefix_notes = normalize_prefixes(opts)
                # The CLI script builds a DIRECT S3->SQS pipeline and its notification
                # merge writes QueueConfigurations only. For sns/eventbridge routing it
                # would create a parallel second pipeline (double ingest) or queues no
                # configuration consumes — refuse with the working path instead.
                if (opts.get("routing_mode") in ("sns", "eventbridge")
                        and kind in ("cli", "ansible")):
                    raise ValueError(
                        "The %s path only supports direct S3->SQS routing. For %s "
                        "routing use CloudFormation (the template includes the exact "
                        "manual bucket step) or the Terraform module (its "
                        "manual_bucket_steps output prints the merge commands)."
                        % ({"cli": "CLI script", "ansible": "Ansible"}[kind],
                           opts["routing_mode"]))
                if scen == "multisource":
                    validated_sources(opts)
                elif opts.get("bucket"):
                    # C4b. validate_bucket_name existed but only multisource ever called
                    # it, so every single-bucket scenario accepted '*' and generated a
                    # role granting s3:GetObject on EVERY bucket in the account. The CFN
                    # AllowedPattern catches it at deploy time; the CLI, Terraform,
                    # Ansible and raw-JSON paths had no check at all.
                    bad = validate_bucket_name(opts["bucket"])
                    if bad:
                        raise ValueError(
                            bad + (" Wildcards are not accepted here — deploy this stack "
                                   "once per bucket instead."
                                   if "*" in str(opts["bucket"]) else ""))
                files = []
                if kind in ("cfn", "all"):
                    nm, txt = gen_cfn(scen, opts)
                    files.append({"name": nm, "content": txt, "lang": "yaml",
                                  "run": _cfn_run_hint(nm, txt)})
                    if scen == "crossaccount":
                        # Three files: the instructions plus the two resource policies as
                        # real .json, because the instructions tell you to `file://` them.
                        for nm, content in gen_crossaccount_policies(opts):
                            files.append({"name": nm, "content": content,
                                          "lang": "json" if nm.endswith(".json") else "text"})
                if kind in ("tf", "all"):
                    files.append(dict(zip(("name", "content"), gen_tf(scen, opts)), lang="hcl"))
                # cli/ansible only exist for direct routing (guard above rejects the
                # explicit ask; "all" quietly drops them so the CFN path still ships).
                direct_only = opts.get("routing_mode") not in ("sns", "eventbridge")
                if kind in ("cli", "all") and direct_only:
                    files.append(dict(zip(("name", "content"), gen_cli(scen, opts)), lang="bash"))
                # ansible/gha are NOT lang="yaml": the UI keys its "how to run this"
                # caption off lang, and yaml means CloudFormation there — an Ansible
                # playbook captioned with `aws cloudformation deploy` fails uselessly.
                # ...and ansible is additionally single-source-only (one queue per
                # source is the multisource contract). Explicit kind=ansible gets the
                # generator's own 422; "all" just omits the playbook.
                if kind in ("ansible", "all") and direct_only and not (
                        kind == "all" and scen == "multisource"):
                    files.append(dict(zip(("name", "content"), gen_ansible(scen, opts)), lang="ansible"))
                if kind in ("gha", "all"):
                    files.append(dict(zip(("name", "content"), gen_gha(scen, opts)), lang="gha"))
                if kind in ("role", "all"):
                    # The role as plain IAM JSON — what a security reviewer approves and
                    # what a team with its own role process actually applies.
                    for nm, content in gen_role_json(scen, opts):
                        files.append({"name": nm, "content": content,
                                      "lang": "json" if nm.endswith(".json") else "text"})
                if not files:
                    # 200 with an empty list reads as success and renders an empty pane.
                    raise ValueError(
                        f"Nothing to generate for kind={kind!r}, scenario={scen!r}. "
                        "Pick a format (cfn / tf / cli / ansible / gha / role / all) and a scenario "
                        "from the Scenarios screen.")
                rows = [s for s in (opts.get("sources") or []) if s.get("name") or s.get("prefix")]
                # The authoritative source-name -> CFN-output-suffix map. The UI stores this
                # and looks queues up by it instead of re-deriving the rule in JavaScript.
                keys = {str(s.get("name", "")): source_key(s.get("name")) for s in rows}
                return self._send(200, {"files": files, "overlap": overlap_findings(rows),
                                        "warnings": prefix_notes,
                                        "source_keys": keys})
            except ValueError as e:
                return self._send(422, {"detail": str(e), "kind": "input"})
            except Exception as e:  # never leave the user staring at a dead pane
                return self._send(500, {"detail": f"Template generation failed: {e}",
                                        "kind": "internal"})
        if path == "/api/aws/deploy":
            missing = [k for k in ("template", "stack_name") if not p.get(k)]
            if missing:
                return self._send(400, {"detail": f"Missing required field(s): {', '.join(missing)}. "
                                                  "Generate a CloudFormation template in step 3 first."})
            jid = uuid.uuid4().hex[:12]
            with JOBS_LOCK:
                # drop the oldest finished jobs first; never evict a running one
                if len(JOBS) >= JOBS_MAX:
                    for k in [k for k, v in list(JOBS.items())
                              if v.get("status") != "running"][:len(JOBS) - JOBS_MAX + 1]:
                        JOBS.pop(k, None)
                JOBS[jid] = {"status": "running", "log": [], "outputs": None}
            t = threading.Thread(target=run_deploy_job, args=(
                jid, p["template"], p["stack_name"], p.get("region", "us-east-1"),
                p.get("params") or {}), daemon=True)
            t.start()
            return self._send(200, {"job_id": jid})
        if path == "/api/aws/outputs":
            if not p.get("stack_name"):
                return self._send(400, {"detail": "stack_name is required."})
            try:
                d = subprocess.run(["aws", "cloudformation", "describe-stacks", "--stack-name",
                                    p["stack_name"], "--region", p.get("region", "us-east-1"),
                                    "--query", "Stacks[0].Outputs", "--output", "json"],
                                   capture_output=True, text=True, timeout=30)
            except FileNotFoundError:
                return self._send(200, {"error": "aws CLI not found"})
            if d.returncode != 0:
                return self._send(200, {"error": d.stderr.strip()[:400]})
            mapped = {}
            for out in json.loads(d.stdout or "[]") or []:
                k = CFN_OUTPUT_MAP.get(out.get("OutputKey"))
                if k and k != "_handoff_json":
                    mapped[k] = out.get("OutputValue")
                m = re.match(r"Queue(Url|Arn)(.+)", out.get("OutputKey", ""))
                if m:
                    mapped.setdefault("queues", {}).setdefault(m.group(2), {})[
                        "sqs_url" if m.group(1) == "Url" else "sqs_queue_arn"] = out.get("OutputValue")
            mapped.setdefault("region", p.get("region", "us-east-1"))
            return self._send(200, {"outputs": mapped})
        if path == "/api/notification/steps":
            return self._send(200, notification_steps(p.get("options") or {}))
        if path == "/api/handoff/parse":
            return self._send(200, parse_unstructured(p.get("text", ""),
                                                      p.get("family", "s3_sqs_role")))
        if path == "/api/handoff/validate":
            return self._send(200, validate_handoff(p.get("handoff")))
        if path == "/api/validators/run":
            try:
                return self._send(200, {"results": run_validators(p.get("content", ""),
                                                                  p.get("lang", "yaml"))})
            except subprocess.TimeoutExpired:
                return self._send(200, {"results": [{"tool": "validators", "ok": False,
                                                     "output": "validator timed out"}]})
        if path == "/api/ai/ask":
            prov = p.get("provider", "anthropic")
            key = p.get("key") or p.get("anthropic_key") or ""
            if not key and not AI_PROVIDERS.get(prov, {}).get("local"):
                return self._send(400, {"detail": f"{AI_PROVIDERS.get(prov, {}).get('label', prov)} "
                                                  "needs an API key (held in your browser tab only). "
                                                  "Settings → Copilot to add one, or pick a local provider."})
            return self._send(200, ai_ask(key, p.get("task", "ask"), p.get("context", ""),
                                          p.get("model"), prov, p.get("base")))
        if path == "/api/errors/clear":
            del ERRORS[:]
            return self._send(200, {"ok": True})
        return self._send(404, {"detail": "not found"})


def aws_profiles():
    """Configured AWS profiles and whether each currently has a WORKING session.

    "Not logged in" is a useless thing to tell someone who has two SSO profiles whose
    tokens merely expired — the app was reporting a dead end where the fix is one
    command. Only profile NAMES are read from ~/.aws/config; credentials are never read,
    parsed or returned.
    """
    cfg = os.path.expanduser("~/.aws/config")
    names = []
    if os.path.isfile(cfg):
        try:
            with open(cfg, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if line.startswith("[") and line.endswith("]"):
                        sec = line[1:-1].strip()
                        if sec.startswith("profile "):
                            names.append(sec[len("profile "):].strip().strip("'\""))
                        elif sec and not sec.startswith("sso-session"):
                            names.append(sec.strip().strip("'\""))
        except OSError:
            pass
    creds = os.path.expanduser("~/.aws/credentials")
    if os.path.isfile(creds):
        try:
            with open(creds, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if line.startswith("[") and line.endswith("]"):
                        n = line[1:-1].strip()
                        if n not in names:
                            names.append(n)
        except OSError:
            pass
    if not shutil.which("aws"):
        return {"cli": False, "profiles": [], "usable": None, "hint":
                "The AWS CLI is not installed — export-only mode. Install it if you want the "
                "in-app checks; nothing else needs it."}
    out, usable = [], None
    for n in dict.fromkeys(names):
        row = {"name": n, "state": "unknown", "account": "", "fix": ""}
        try:
            r = subprocess.run(["aws", "sts", "get-caller-identity", "--profile", n,
                                "--query", "Account", "--output", "text"],
                               capture_output=True, text=True, timeout=20)
            err = (r.stderr or "").lower()
            if r.returncode == 0 and r.stdout.strip():
                row.update(state="ok", account=r.stdout.strip())
                usable = usable or n
            elif "token has expired" in err or "sso" in err and "expired" in err:
                row.update(state="expired", fix=f"aws sso login --profile {n}")
            elif "sso" in err:
                row.update(state="sso-not-logged-in", fix=f"aws sso login --profile {n}")
            else:
                row.update(state="failed",
                           fix=(r.stderr or "").strip().splitlines()[0][:140] if r.stderr else "")
        except subprocess.TimeoutExpired:
            row.update(state="timeout", fix="The CLI hung — check your network or VPN.")
        except OSError as e:
            row.update(state="failed", fix=str(e)[:120])
        out.append(row)
    expired = [r for r in out if r["state"] in ("expired", "sso-not-logged-in")]
    if usable:
        hint = f"Profile '{usable}' has a live session."
    elif expired:
        hint = ("You HAVE AWS access configured — the session just expired. Run: "
                + expired[0]["fix"])
    elif out:
        hint = "Profiles are configured but none could authenticate; see each row."
    else:
        hint = "No AWS profiles configured. Export-only mode, which is a supported way to work."
    return {"cli": True, "profiles": out, "usable": usable, "hint": hint}

def _install_cmds(platform):
    """(os_key, os_label, cmd) for a given sys.platform value.

    An install command is only useful if it can run on the machine reading it — a
    Windows or Linux customer copying `brew install` gets "command not found". Taking
    the platform as an argument (rather than reading the global) is what lets the
    tests check all three branches instead of only the one this machine takes.
    """
    if platform == "darwin":
        os_key, os_label = "mac", "macOS (Homebrew)"
    elif platform.startswith("win"):
        os_key, os_label = "win", "Windows (winget)"
    else:
        os_key, os_label = "linux", "Linux"

    def cmd(mac=None, win=None, linux=None, any_=None):
        if any_:                       # pip works everywhere; no need to branch
            return any_
        return {"mac": mac, "win": win, "linux": linux}[os_key] or ""

    return os_key, os_label, cmd


def preflight():
    aws = shutil.which("aws")
    acct = ""
    if aws:
        try:
            r = subprocess.run(["aws", "sts", "get-caller-identity", "--query", "Account",
                                "--output", "text"], capture_output=True, text=True, timeout=12)
            acct = r.stdout.strip() if r.returncode == 0 else ""
        except Exception:
            acct = ""
    os_key, os_label, cmd = _install_cmds(sys.platform)
    tools = {
        "aws":       {"found": bool(aws), "install": "https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html",
                      "cmd": cmd(mac="brew install awscli", win="winget install -e --id Amazon.AWSCLI",
                                 linux="sudo snap install aws-cli --classic   # or: pip install awscli"),
                      "why": "In-app deploy and the generated CLI script. Optional."},
        "terraform": {"found": bool(shutil.which("terraform") or shutil.which("tofu")),
                      "install": "https://developer.hashicorp.com/terraform/install",
                      "cmd": cmd(mac="brew install terraform", win="winget install -e --id Hashicorp.Terraform",
                                 linux="sudo snap install terraform --classic"),
                      "why": "Validates generated HCL locally."},
        "cfn-lint":  {"found": bool(shutil.which("cfn-lint")), "install": "https://github.com/aws-cloudformation/cfn-lint",
                      "cmd": cmd(any_="pip install cfn-lint"),
                      "why": "Catches CloudFormation errors AWS would only reject at deploy time."},
        "cfn-guard": {"found": bool(shutil.which("cfn-guard")), "install": "https://github.com/aws-cloudformation/cloudformation-guard",
                      "cmd": cmd(mac="brew install cloudformation-guard",
                                 win="cargo install cfn-guard   # or download the release binary",
                                 linux="cargo install cfn-guard   # or download the release binary"),
                      "why": "Policy-as-code checks against a template."},
        "checkov":   {"found": bool(shutil.which("checkov")), "install": "https://www.checkov.io/",
                      "cmd": cmd(any_="pip install checkov"),
                      "why": "Security scanning for CFN and Terraform."},
        "tflint":    {"found": bool(shutil.which("tflint")), "install": "https://github.com/terraform-linters/tflint",
                      "cmd": cmd(mac="brew install tflint", win="winget install -e --id terraform-linters.tflint",
                                 linux="curl -s https://raw.githubusercontent.com/terraform-linters/tflint/master/install_linux.sh | bash"),
                      "why": "Provider-specific Terraform linting."},
    }
    if EXPORT_ONLY:
        # MEASURED, not assumed: the Light page calls only /api/bootstrap,
        # /api/templates/generate, /api/handoff/parse, /api/notification/steps and
        # /api/abstract/request. Light never had in-app deploy; it prints the
        # `aws cloudformation deploy` command for the user to run themselves. Since
        # 2026-10-07 /api/abstract/request IS refused here (see api_proxy_allowed), and
        # the Light page reads bootstrap.apiProxy to swap its key steps for a notice.
        #
        # The FULL page does expose deploy and the validator ladder, and it already
        # degrades gracefully when the AWS CLI is absent. Reporting the tools as absent
        # reuses that path, so the affordances disappear rather than rendering a button
        # that 403s when clicked — a capability report that disagrees with the router is
        # a bug report waiting to happen.
        for t in tools.values():
            t["found"] = False
        return {"version": VERSION, "python": sys.version.split()[0], "platform": sys.platform,
                "os_label": os_label, "bash": False, "aws_profiles": [],
                "aws_cli": False, "aws_account": None,
                "terraform": False, "cfn_lint": False, "tools": tools,
                "export_only": True, "export_only_reason": EXPORT_ONLY_MSG}
    return {"version": VERSION, "python": sys.version.split()[0], "platform": sys.platform,
            "os_label": os_label, "bash": bool(shutil.which("bash")),
            "aws_profiles": aws_profiles(),
            "aws_cli": bool(aws), "aws_account": acct,
            "terraform": tools["terraform"]["found"], "cfn_lint": tools["cfn-lint"]["found"],
            "tools": tools, "export_only": False}

def free_port(preferred, bind="127.0.0.1", strict=False):
    """Desktop behaviour: if the preferred port is taken, quietly move. That is wrong
    in a container — `-p 8321:8321` publishes ONE port, so drifting to a random one
    yields a service nothing can reach and no error to explain it. When the port was
    pinned deliberately (container, or an explicit --port) we fail loudly instead.

    Probes the address it will actually serve on; probing 127.0.0.1 while binding
    0.0.0.0 tests the wrong thing."""
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind((bind, preferred))
        return preferred
    except OSError as e:
        if strict:
            raise SystemExit(
                f"\n  Cannot bind {bind}:{preferred} — {e}.\n"
                f"  The port was set explicitly, so the Launchpad will not move to a\n"
                f"  different one: a published container port would then point at nothing.\n"
                f"  Free the port, or set LAUNCHPAD_PORT / --port to another.\n")
        s.close()
        s = socket.socket()
        s.bind((bind, 0))
        return s.getsockname()[1]
    finally:
        s.close()

def main():
    ap = argparse.ArgumentParser(description="Abstract AWS Launchpad")
    ap.add_argument("--port", type=int, default=8321)
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--native", action="store_true", help="native window via pywebview if installed")
    ap.add_argument("--light", action="store_true",
                    help="Light build: one linear flow, CloudFormation and AWS CLI only. "
                         "Drops the reference library (scenarios, architecture advisor, "
                         "runbooks, API contract), the diagrams, the AI copilot and the "
                         "validator ladder. Server-side generators and input guards are "
                         "identical; create keeps the tenant confirm, duplicate-name and "
                         "shared-queue checks in simplified (confirm-dialog) form.")
    a = ap.parse_args()
    global LIGHT, ALLOWED_HOSTS
    # argv beats env beats default: compose and devcontainer pass env, launchers pass argv.
    LIGHT = bool(a.light) or _env_flag("LAUNCHPAD_LIGHT")

    port_env = _env("LAUNCHPAD_PORT")
    pinned = a.port != ap.get_default("port") or bool(port_env)
    want_port = a.port if a.port != ap.get_default("port") else int(port_env or a.port)

    bind = BIND_HOST
    # A non-loopback bind is reachable by anything that can route to this box, and
    # GET / hands out the session token. Refusing to start is the only honest
    # response to that combination; --allow-no-auth is the deliberate override.
    if not _is_loopback(bind) and not auth_required() and not ALLOW_NO_AUTH:
        raise SystemExit(
            f"\n  Refusing to start.\n"
            f"  LAUNCHPAD_BIND={bind} exposes this server beyond loopback, but no\n"
            f"  LAUNCHPAD_ACCESS_CODE is set. Loading the page hands out the session\n"
            f"  token, so an unauthenticated non-loopback bind is an open API.\n\n"
            f"  Set LAUNCHPAD_ACCESS_CODE=<a long random string>, or set\n"
            f"  LAUNCHPAD_ALLOW_NO_AUTH=1 if this port is genuinely private.\n")

    port = free_port(want_port, bind, strict=pinned or not _is_loopback(bind))

    # Codespaces terminates TLS on a GitHub-authenticated proxy and forwards the
    # ORIGINAL public Host, so the Host check 403s unless that exact name is allowed.
    # The specific host is used, never the whole *.app.github.dev domain.
    cs_url = None
    if _env("CODESPACE_NAME") and _env("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN"):
        h = f"{_env('CODESPACE_NAME')}-{port}.{_env('GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN')}"
        if h.lower() not in ALLOWED_HOSTS:
            ALLOWED_HOSTS = ALLOWED_HOSTS + [h.lower()]
        cs_url = f"https://{h}/"

    srv = ThreadingHTTPServer((bind, port), Handler)
    url = cs_url or f"http://{'127.0.0.1' if _is_loopback(bind) else bind}:{port}/"

    # The old banner hardcoded "127.0.0.1" and "local only". Both become false the
    # moment this is containerised, and a reassuring line that is no longer true is
    # worse than no line — so every claim here is read from what was actually applied.
    scope = ("local only" if _is_loopback(bind)
             else f"REACHABLE OFF-HOST (bound {bind})")
    guard = "access code + session token" if auth_required() else "session token"
    print(f"\n  Abstract AWS Launchpad v{VERSION} -> {url}")
    print(f"  {scope} · {guard} · no secrets touch disk")
    if LIGHT:
        print("  Light flow")
    if EXPORT_ONLY:
        print("  EXPORT-ONLY: no AWS credentials, no deploy, no local validators")
    if ALLOWED_HOSTS:
        print(f"  Also answering to: {', '.join(ALLOWED_HOSTS)}")
    if not _is_loopback(bind) and not auth_required():
        print("  *** WARNING: no access code. Anyone who can reach this port gets the")
        print("      session token and full API access. LAUNCHPAD_ALLOW_NO_AUTH is set.")
    print()
    if a.native:
        try:
            import webview  # type: ignore
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            webview.create_window("Abstract AWS Launchpad", url,
                                  width=1480, height=940, background_color="#060608")
            webview.start()
            return 0
        except ImportError:
            print("  pywebview not installed - opening browser instead")
    # No browser in a container, and none wanted on a server. Any of: --no-open,
    # LAUNCHPAD_NO_OPEN, a non-loopback bind, or no DISPLAY-bearing desktop session.
    if not (a.no_open or _env_flag("LAUNCHPAD_NO_OPEN") or not _is_loopback(bind)):
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n  bye")
    return 0

if __name__ == "__main__":
    sys.exit(main())
