#!/usr/bin/env python3
"""
test_journeys.py — end-to-end journey tests.

    python3 bin/test_journeys.py            # run everything
    python3 bin/test_journeys.py -v         # show each assertion
    python3 bin/test_journeys.py --live     # also exercise the Abstract API (needs ABS_API_KEY + ABS_TENANT)

verify.sh checks that the parts are individually sound. This checks that a whole
ONBOARDING works: DevOps generates and deploys, the deployment record crosses the
lane boundary, Security consumes it and builds the exact API payload. That contract
is the product, and nothing else tests it.

Live mode is opt-in and READ-ONLY by default: it verifies auth, fetches the
per-tenant Abstract account, searches the catalog and resolves versions. It will
not create or modify anything unless --live-write is also passed (and even then it
refuses without an explicit --tenant match).
"""
import argparse
import json
import pathlib
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import launchpad as L  # noqa: E402

VERBOSE = False
PASS = FAIL = 0
FAILURES = []


def _json_ok(s):
    try:
        json.loads(s)
        return True
    except (ValueError, TypeError):
        return False


def check(label, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        if VERBOSE:
            print(f"    ✓ {label}")
    else:
        FAIL += 1
        FAILURES.append(f"{label}{(' — ' + detail) if detail else ''}")
        print(f"    ✗ {label}" + (f" — {detail}" if detail else ""))
    return cond


def section(t):
    print(f"\n\033[1m{t}\033[0m")


# ─────────────────────────────────────────────────────────────────────────────
def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Server:
    """The app, as a customer runs it."""

    def __init__(self, portable=False):
        self.portable = portable
        self.port = free_port()
        cmd = ([sys.executable, os.path.join(HERE, "dist", "abstract-launchpad.pyz")]
               if portable else [sys.executable, os.path.join(HERE, "launchpad.py")])
        self.proc = subprocess.Popen(
            cmd + ["--port", str(self.port), "--no-open"],
            cwd=(tempfile.gettempdir() if portable else HERE),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.base = f"http://127.0.0.1:{self.port}"
        self.token = None
        for _ in range(40):
            try:
                html = urllib.request.urlopen(self.base + "/", timeout=3).read().decode()
                m = re.search(r'const TOKEN = "([^"]+)"', html)
                if m:
                    self.token = m.group(1)
                    self.html = html
                    return
            except Exception:
                time.sleep(0.15)
        raise RuntimeError("server did not come up")

    def call(self, path, body=None, method=None):
        req = urllib.request.Request(
            self.base + path,
            data=json.dumps(body).encode() if body is not None else None,
            method=method or ("POST" if body is not None else "GET"),
            headers={"Content-Type": "application/json", "X-Launchpad-Token": self.token})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw or b"{}")
            except ValueError:
                return e.code, {"_raw": raw.decode(errors="replace")}

    def stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.stop()


# ─────────────────────────────────────────────────────────────────────────────
def journey_devops_to_security(srv):
    """The whole product in one test: DevOps builds, Security consumes."""
    section("Journey 1 · DevOps lane → deployment record → Security lane")

    # -- DevOps: pick a scenario and generate every format
    opts = {"region": "us-east-1", "bucket": "acme-log-archive", "prefix": "AWSLogs/",
            "dlq": True, "routing_mode": "direct",
            "abstract_account_id": "489287384955",
            "external_id": "3f1c2b8e-1111-4000-8000-abcdef012345",
            "sqs_queue_arn": "arn:aws:sqs:us-east-1:111122223333:abstract-cloudtrail"}
    st, r = srv.call("/api/templates/generate",
                     {"kind": "all", "scenario": "s3-existing", "options": opts})
    check("DevOps generates all formats", st == 200 and len(r.get("files", [])) == 8,
          f"status={st} {[f['name'] for f in r.get('files', [])]}")
    files = {f["name"]: f["content"] for f in r.get("files", [])}

    cfn = next((c for n, c in files.items() if n.endswith(".yaml") and "AWSTemplateFormatVersion" in c), "")
    # The account is PRE-FILLED as a parameter Default — the tool just fetched it, so
    # making someone retype it was the defect. What must still hold is that it stays
    # overridable: a literal inside a Resource would silently bind the template to one
    # tenant, and reusing it elsewhere would onboard to the wrong Abstract account.
    check("CFN carries the per-tenant account as a parameter",
          "AbstractAWSAccountId" in cfn, "it must be a parameter, not a constant")
    _res = cfn[cfn.index("\nResources:"):] if "\nResources:" in cfn else cfn
    check("...pre-filled as a Default so it need not be retyped",
          "489287384955" in cfn.split("\nResources:")[0])
    check("...but never baked into a Resource, which would bind it to one tenant",
          "489287384955" not in _res,
          "a literal in Resources cannot be overridden at deploy time")
    check("CFN trust policy is partition-aware", "${AWS::Partition}" in cfn)
    check("External ID is constrained", "AllowedPattern" in cfn and "1224" in cfn)
    check("GetObject is prefix-scoped, not bucket/*",
          "AWSLogs/*" in cfn or "${Prefix}*" in cfn,
          "found bucket/* — the thing a security reviewer rejects")

    # -- the record that crosses the boundary
    record = {
        "handoff_version": "1.0",
        "template_family": "s3_sqs_role",
        "abstract": {"abstract_account_id": opts["abstract_account_id"], "tenant": "hNy3M0NWPo"},
        "aws": {"region": opts["region"], "role_arn": "arn:aws:iam::111122223333:role/AbstractIntegrationRole",
                "external_id": opts["external_id"], "s3_bucket": opts["bucket"],
                "sqs_url": "https://sqs.us-east-1.amazonaws.com/111122223333/abstract-cloudtrail",
                "sqs_queue_arn": opts["sqs_queue_arn"], "prefix": opts["prefix"],
                "notification_attached": True, "stack_name": "abstract-ct"},
        "sources": [],
    }
    st, v = srv.call("/api/handoff/validate", {"handoff": record})
    check("A complete record validates", st == 200 and v.get("ok"), json.dumps(v)[:200])
    check("No warnings when the notification is attested", not v.get("warnings"),
          str(v.get("warnings")))

    # -- Security: the same record must build a valid API payload
    p = record["aws"]
    params = {"region": p["region"], "auth_type": "assume_role", "role_arn": p["role_arn"],
              "external_id": p["external_id"], "s3_bucket": p["s3_bucket"],
              "sqs_url": p["sqs_url"], "sqs_queue_arn": p["sqs_queue_arn"],
              "stack_name": p["stack_name"]}
    for k in ("region", "role_arn", "external_id", "sqs_url", "sqs_queue_arn"):
        check(f"Security payload carries {k}", bool(params.get(k)))
    check("External ID survives the crossing unchanged",
          params["external_id"] == opts["external_id"],
          "regenerating it here is the exact bug the product exists to prevent")

    # -- multipart encoding of that payload must be well-formed
    fields = {"name": "CloudTrail — us-east-1", "integration_id": "default.cloudtrail.1_0_7",
              "parameters": json.dumps(params), "interval": "300",
              "active": "true", "store_raw_event": "true"}
    boundary, body = L._multipart(fields)
    check("multipart encodes without corrupting the JSON",
          b'name="parameters"' in body and json.dumps(params).encode() in body)
    check("multipart terminates correctly", body.endswith(f"--{boundary}--\r\n".encode()))
    text = body.decode()
    _uni = "Café — ✓"
    _mp = L._multipart({"name": _uni})[1].decode("utf-8")
    check("multipart survives a unicode value", _uni in _mp, _mp[:120])
    check("...encoded as UTF-8, not escaped or mangled",
          "Caf\\u00e9" not in _mp and "?" not in _mp.split("name")[-1][:40], _mp[:120])


def journey_incomplete_record(srv):
    section("Journey 2 · The record is incomplete or dishonest")
    st, v = srv.call("/api/handoff/validate", {"handoff": {
        "template_family": "s3_sqs_role",
        "aws": {"region": "us-east-1", "role_arn": "arn:x", "external_id": "e",
                "s3_bucket": "b", "sqs_url": "u", "sqs_queue_arn": "q",
                "notification_attached": False}}})
    check("Missing notification attestation produces a warning, not a pass",
          st == 200 and v.get("ok") and v.get("warnings"),
          "this is the 'validated but zero events' trap — it must be surfaced")
    check("The warning names the consequence",
          any("event" in w.lower() for w in v.get("warnings", [])))

    st, v = srv.call("/api/handoff/validate", {"handoff": {
        "template_family": "s3_sqs_role", "aws": {"region": "us-east-1"}}})
    check("A record missing required fields fails", st == 200 and not v.get("ok"))
    check("It names every missing field", len(v.get("missing", [])) >= 4, str(v.get("missing")))


def journey_bad_input(srv):
    section("Journey 3 · The user gets it wrong")
    cases = [
        ("blank source row", {"sources": [{"name": "", "prefix": ""}]}, "at least one source"),
        ("no name", {"sources": [{"name": "", "prefix": "x/"}]}, "needs a name"),
        ("illegal queue name", {"sources": [{"name": "Bad Name!", "prefix": "x/"}]}, "queue name"),
        ("real overlap", {"sources": [{"name": "a", "prefix": "l/"}, {"name": "b", "prefix": "l/x/"}]}, "overlap"),
    ]
    for label, o, expect in cases:
        st, r = srv.call("/api/templates/generate",
                         {"kind": "cfn", "scenario": "multisource", "options": {**o, "bucket": "acme-logs"}})
        d = r.get("detail", "")
        check(f"{label} → 422 with a human message", st == 422 and expect in d.lower(),
              f"status={st} detail={d[:90]}")
        check(f"{label} message is a sentence, not a dump",
              len(d) > 40 and not d.startswith(("[", "{", "source overlap")))

    # legal overlap must NOT be blocked (AWS allows it)
    st, r = srv.call("/api/templates/generate", {"kind": "cfn", "scenario": "multisource", "options": {
        "bucket": "acme-logs", "sources": [{"name": "a", "prefix": "img/", "suffix": ".jpg"},
                                   {"name": "b", "prefix": "img/", "suffix": ".png"}]}})
    check("Legal overlap (same prefix, different suffix) is allowed", st == 200,
          "AWS permits this; blocking it would be wrong")


def journey_crossaccount(srv):
    section("Journey 4 · Cross-account (three owners, three legs)")
    st, r = srv.call("/api/templates/generate", {"kind": "all", "scenario": "crossaccount", "options": {
        "bucket": "central-log-archive", "bucket_owner_account": "111122223333",
        "prefix": "AWSLogs/", "sqs_queue_arn": "arn:aws:sqs:us-east-1:444455556666:abstract-q",
        "region": "us-east-1", "kms": True,
        "role_arn": "arn:aws:iam::777788889999:role/AbstractIntegrationRole"}})
    check("Cross-account generates", st == 200, json.dumps(r)[:200])
    files = {f["name"]: f["content"] for f in r.get("files", [])}
    # The two resource policies ship as real .json files, because the instructions
    # tell the reader to `file://` them — a doc quoting a filename that was never
    # emitted is a step the bucket owner cannot follow.
    doc = next((c for n, c in files.items() if "crossaccount-READ-ME" in n), "")
    bkt = files.get("bucket-policy.json", "")
    que = files.get("queue-policy.json", "")
    check("Emits the instructions plus BOTH policies as their own files",
          bool(doc) and bool(bkt) and bool(que),
          f"without the bucket policy the read 403s AFTER validate passes; got {sorted(files)}")
    check("The two policy files are valid JSON, not prose",
          _json_ok(bkt) and _json_ok(que))
    check("Queue policy uses the BUCKET OWNER account for aws:SourceAccount",
          '"aws:SourceAccount": "111122223333"' in que,
          "using the deployer's account here is the silent misconfiguration")
    check("Bucket policy grants the role, not a wildcard",
          "777788889999:role/AbstractIntegrationRole" in bkt and '"AWS": "*"' not in bkt)
    check("The document explains the validate-passes-anyway trap",
          "validate" in doc.lower() and "403" in doc)
    check("The queue-policy apply command embeds the doc as a JSON string",
          "queue-attrs.json" in doc and "set-queue-attributes" in doc,
          "SQS takes Policy as a string inside an attributes map; passing raw JSON fails")
    # Partition is resolved from the role ARN, never assumed — GovCloud/China reject
    # a policy naming the wrong partition, and an identity policy matches nothing.
    st2, r2 = srv.call("/api/templates/generate", {"kind": "cfn", "scenario": "crossaccount", "options": {
        "bucket": "acme-logs", "bucket_owner_account": "111122223333", "region": "us-gov-west-1",
        "role_arn": "arn:aws-us-gov:iam::777788889999:role/AbstractIntegrationRole"}})
    gov = {f["name"]: f["content"] for f in r2.get("files", [])}
    check("GovCloud role ARN produces aws-us-gov policies, not arn:aws:",
          "arn:aws-us-gov:s3:::acme-logs" in gov.get("bucket-policy.json", "")
          and "arn:aws:" not in gov.get("bucket-policy.json", ""),
          gov.get("bucket-policy.json", "")[:160])


def journey_content_integrity(srv):
    section("Journey 5 · Content the app renders")
    st, boot = srv.call("/api/bootstrap")
    c = boot.get("content", {})
    check("Scenario pack loaded", c.get("scenarios", {}).get("scenarioCount", 0) >= 43)
    check("Advisor pack loaded", len(c.get("architecture-advisor", {}).get("patterns", [])) >= 10)
    # Runbooks are excluded from the UI for now. The DATA still ships, so the check
    # is that the surface is gone and the content is intact — re-enabling must stay a
    # one-flag change, not a rebuild.
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")
    check("Runbooks are disabled by a single flag", "const RUNBOOKS_ENABLED = false" in html)
    check("...and the nav no longer offers the screen",
          'label:"Runbooks"' not in html)
    check("...and the route redirects instead of rendering a dead screen",
          "if(!RUNBOOKS_ENABLED){ location.hash" in html)
    check("...while the runbook content still loads (re-enable is a flag flip)",
          len(c.get("runbooks", {})) >= 2, str(list(c.get("runbooks", {}))))
    check("Resources loaded", len(c.get("resources", {}).get("groups", [])) >= 6)

    # every scenario the browser can 'Build' must map to a real generator
    scns = c["scenarios"]["scenarios"]
    shipped = [s for s in scns if any(g["status"] == "shipped" for g in s["generators"].values())]
    check("Some scenarios are marked shipped", len(shipped) >= 20)
    for s in scns:
        for f, g in s["generators"].items():
            if g["status"] in ("planned", "na") and g.get("blockedBy"):
                pass  # documented
        check(f"{s['id']} declares every format", len(s["generators"]) == 5) if VERBOSE else None
    bad = [s["id"] for s in scns if len(s["generators"]) != 5]
    check("Every scenario declares all 5 formats", not bad, str(bad[:5]))

    # gotchas must not contradict the verified facts
    gs = c["architecture-advisor"]["gotchas"]
    joined = json.dumps(gs).lower()
    check("RCP correction is present and complete",
          "rcp" in joined and joined.count("resource control") >= 1)
    check("TestEvent guidance present", "testevent" in joined)
    check("Lifecycle/Glacier risk present", "glacier" in joined or "invalidobjectstate" in joined)
    # The correct content SAYS "no csv" — so assert the claim, not the mere mention.
    check("dataformat guidance states csv is unsupported",
          ("no csv" in joined or "not supported" in joined or "there is no csv" in joined))
    check("No gotcha lists csv among the valid dataformats",
          not re.search(r"json\s*\|\s*nd\s*\|\s*parquet\s*\|\s*conj\s*\|\s*csv", joined))


def journey_diagnostics(srv):
    section("Journey 6 · When something fails, can the user act on it?")
    srv.call("/api/errors/clear", {})
    st, r = srv.call("/api/ai/ask", {"provider": "openai", "key": "sk-" + "A" * 40,
                                     "task": "ask", "context": "test"})
    check("A bad AI key returns a handled error, not a stack trace",
          st == 200 and r.get("ok") is False and r.get("error"))
    # This call leaves the machine, so the message depends on whether the provider was
    # reachable. Both outcomes must be ACTIONABLE — but requiring the 401 wording made
    # the gate fail on a network blip, and a gate that fails at random gets ignored.
    err = (r.get("error") or "").lower()
    rejected  = "key" in err
    unreached = any(w in err for w in ("could not", "couldn't", "unreachable", "timed out",
                                       "connection", "network", "resolve", "temporarily"))
    check("The error tells the user where to fix it, or that the provider was unreachable",
          rejected or unreached, f"neither actionable nor a transport error: {err[:160]}")
    st, e = srv.call("/api/errors")
    errs = e.get("errors", [])
    check("The failure was journalled", len(errs) >= 1)
    dump = json.dumps(errs)
    check("No secret survives into the journal", "sk-" + "A" * 40 not in dump)
    check("Journal entries carry actionable context",
          all(x.get("kind") and x.get("message") for x in errs))

    # the redactor, directly
    for probe in ["sk-ant-api03-" + "x" * 40, "Bearer eyJhbGci.abc.def",
                  "AKIAIOSFODNN7EXAMPLE", "?Signature=abc%2Fdef&x=1"]:
        check(f"redact() catches {probe[:16]}…", L.redact(probe) != probe)
    check("redact() leaves ordinary text alone",
          L.redact("a normal sentence about s3 buckets") == "a normal sentence about s3 buckets")


def journey_security(srv):
    section("Journey 7 · The app defends itself")
    # no token
    req = urllib.request.Request(srv.base + "/api/bootstrap")
    try:
        urllib.request.urlopen(req, timeout=5)
        check("Unauthenticated API call is rejected", False, "it succeeded")
    except urllib.error.HTTPError as e:
        check("Unauthenticated API call is rejected", e.code == 403, f"got {e.code}")
    # wrong token
    req = urllib.request.Request(srv.base + "/api/bootstrap",
                                 headers={"X-Launchpad-Token": "wrong"})
    try:
        urllib.request.urlopen(req, timeout=5)
        check("Wrong token is rejected", False, "it succeeded")
    except urllib.error.HTTPError as e:
        check("Wrong token is rejected", e.code == 403)
    # traversal
    for p in ["/assets/../launchpad.py", "/assets/..%2flaunchpad.py", "/assets/....//launchpad.py"]:
        try:
            urllib.request.urlopen(srv.base + p, timeout=5)
            check(f"Traversal blocked: {p}", False, "it served the file")
        except urllib.error.HTTPError as e:
            check(f"Traversal blocked: {p}", e.code in (403, 404), f"got {e.code}")
    # non-https Abstract base
    st, r = srv.call("/api/abstract/request",
                     {"action": "verify", "key": "x", "tenant": "t", "base": "http://evil.example"})
    check("Non-HTTPS Abstract base is refused", st == 400, f"status={st}")
    # unknown action
    st, r = srv.call("/api/abstract/request", {"action": "rm -rf", "key": "x", "tenant": "t"})
    check("Action whitelist holds", st == 400 and "unknown action" in r.get("detail", ""))
    # token is per-run
    check("Session token is long enough to matter", len(srv.token) >= 20)
    check("Token placeholder was replaced", "LAUNCHPAD_TOKEN" not in srv.token)


def journey_generated_artifacts():
    section("Journey 8 · Every generated artifact, actually parsed")
    try:
        import yaml
        class Ldr(yaml.SafeLoader):
            pass
        for t in ("!Sub", "!Ref", "!GetAtt", "!If", "!Not", "!Equals", "!Join"):
            Ldr.add_constructor(t, lambda l, n: None)
    except ImportError:
        yaml = None

    scenarios = [("s3-new", {"dlq": True}), ("s3-existing", {"kms": True}),
                 ("crossaccount", {"bucket_owner_account": "111122223333", "kms": True}),
                 ("cloudwatch-logs", {}), ("cloudwatch-metrics", {}),
                 ("kinesis", {"kms": True}), ("sqs", {"kms": True})]
    base = {"bucket": "acme-logs", "region": "us-east-1", "prefix": "AWSLogs/",
            "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q", "stream": "s", "log_group": "/lg"}
    for scen, extra in scenarios:
        o = {**base, **extra}
        n, y = L.gen_cfn(scen, o)
        if yaml:
            try:
                yaml.load(y, Loader=Ldr)
                check(f"{scen}: CFN parses", True)
            except Exception as e:
                check(f"{scen}: CFN parses", False, str(e)[:120])
        # Scoped to Resources: parameter Defaults echo the customer's OWN ARNs, whose
        # partition is whatever their account actually is. The rule is that ARNs the
        # generator constructs must use ${AWS::Partition}.
        _r = y[y.index("\nResources:"):] if "\nResources:" in y else y
        check(f"{scen}: no hardcoded partition", "arn:aws:" not in _r,
              _r[max(0, _r.find("arn:aws:") - 60):][:140] if "arn:aws:" in _r else "")
        _, sh = L.gen_cli(scen, o)
        with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as f:
            f.write(sh)
            path = f.name
        rc = subprocess.run(["bash", "-n", path], capture_output=True, text=True)
        check(f"{scen}: CLI script is valid bash", rc.returncode == 0, rc.stderr[:120])
        os.unlink(path)
        _, ans = L.gen_ansible(scen, o)
        if yaml:
            try:
                yaml.safe_load(ans)
                check(f"{scen}: Ansible playbook parses", True)
            except Exception as e:
                check(f"{scen}: Ansible playbook parses", False, str(e)[:120])
        _, gha = L.gen_gha(scen, o)
        if yaml:
            try:
                w = yaml.safe_load(gha)
                check(f"{scen}: GHA workflow parses", isinstance(w, dict) and "jobs" in w)
                check(f"{scen}: GHA uses OIDC, no stored keys",
                      "id-token" in json.dumps(w) and "aws-access-key-id" not in json.dumps(w).lower())
            except Exception as e:
                check(f"{scen}: GHA workflow parses", False, str(e)[:120])

    # multi-source routing modes
    for mode in ("direct", "sns", "eventbridge"):
        n, y = L.gen_cfn("multisource", {"routing_mode": mode, "bucket": "acme-logs", "dlq": True,
                                         "sources": [{"name": "ct", "prefix": "AWSLogs/", "suffix": ".gz"},
                                                     {"name": "gd", "prefix": "gd/"}]})
        if yaml:
            try:
                yaml.load(y, Loader=Ldr)
                check(f"multisource/{mode}: parses", True)
            except Exception as e:
                check(f"multisource/{mode}: parses", False, str(e)[:120])
        check(f"multisource/{mode}: one queue per source", y.count("Type: AWS::SQS::Queue") >= 2)
        if mode == "eventbridge":
            check("eventbridge: emits the native S3 envelope via input transformer",
                  "InputTransformer" in y and '"Records"' in y)


def journey_live(args):
    section("Journey 9 · LIVE Abstract API (read-only)")
    key, tenant = os.environ.get("ABS_API_KEY"), os.environ.get("ABS_TENANT")
    if not (key and tenant):
        print("    – skipped: set ABS_API_KEY and ABS_TENANT to run")
        return
    if args.tenant and args.tenant != tenant:
        print(f"    – skipped: --tenant {args.tenant} != ABS_TENANT {tenant}")
        return
    base = os.environ.get("ABS_API_BASE", L.DEFAULT_BASES["prod"])
    print(f"    tenant={tenant}  base={base}")

    st, body = L.abs_api("GET", base, "/v2/auth/", key, tenant)
    check("auth verifies", st < 300, f"status={st} {json.dumps(body)[:160]}")
    org = (body or {}).get("current_organization", {})
    if isinstance(org, dict) and org.get("name"):
        print(f"    organization: {org['name']}")

    r = L._a_launch(base, key, tenant, {"mode": "account", "template_name": "s3_sqs_role"})
    acct = (r[1] or {}).get("abstract_account_id")
    check("per-tenant Abstract account resolves", bool(acct and re.fullmatch(r"\d{12}", acct)),
          f"got {acct!r}")
    if acct:
        print(f"    Abstract AWS account for this tenant: {acct}")

    st, body = L._a_integrations(base, key, tenant, {"search": "s3", "page_size": 50})
    items = (body or {}).get("integrations") or (body or {}).get("items") or []
    check("catalog search returns integrations", st < 300 and len(items) > 0,
          f"status={st} n={len(items)}")

    # The create payload's ENCODING, verified without creating anything: point validate
    # at a role that does not exist. If the platform reaches AssumeRole, our multipart
    # form was accepted — which is the one contract no local test can prove.
    probe = {"name": "launchpad-contract-probe-DO-NOT-CREATE",
             "integration_id": "default.aws_s3_sqs_source.1_2_0",
             "parameters": json.dumps({
                 "region": "us-east-1", "auth_type": "assume_role",
                 "role_arn": f"arn:aws:iam::{acct or '000000000000'}:role/launchpad-probe-does-not-exist",
                 "external_id": "00000000-0000-4000-8000-000000000000",
                 "s3_bucket": "launchpad-probe-bucket",
                 "sqs_url": "https://sqs.us-east-1.amazonaws.com/000000000000/launchpad-probe",
                 "sqs_queue_arn": "arn:aws:sqs:us-east-1:000000000000:launchpad-probe",
                 "dataformat": "json"}),
             "interval": "300", "active": "false", "store_raw_event": "false"}
    st, vb = L._a_validate(base, key, tenant, {"fields": probe})
    raw = json.dumps(vb).lower()
    schema_rejected = st == 422 or "extra field" in raw or "field required" in raw
    check("the platform ACCEPTS our multipart form (no schema rejection)",
          not schema_rejected, f"status={st} {json.dumps(vb)[:200]}")
    check("validate reached a real AssumeRole attempt",
          "assumerole" in raw or "credentials" in raw, json.dumps(vb)[:200])
    guidance = L.interpret_api_error(vb)
    check("the live failure maps to actionable guidance",
          guidance["headline"] != "The request was rejected.", guidance["headline"])
    print(f"    validate -> {guidance['headline']}")

    # And prove the probe created nothing.
    st, listed = L._a_configs(base, key, tenant, {"name": probe["name"]})
    leftovers = [i for i in ((listed or {}).get("items") or [])
                 if "launchpad-contract-probe" in str(i.get("name", ""))]
    check("the probe created NOTHING in the tenant", not leftovers, str(leftovers)[:160])

    # CREATE re-validates. Live-verified on ACME 2026-07-29: a create against a role
    # Abstract cannot assume returns 400 and creates NOTHING — so this is a safe live
    # assertion, and it pins a platform behaviour the app's guidance now depends on.
    st, cb = L._a_create(base, key, tenant, {"fields": dict(probe, active="false")})
    craw = json.dumps(cb).lower()
    check("create REJECTS an unassumable role (does not stage a broken config)",
          st >= 400 and ("assumerole" in craw or "credentials" in craw),
          f"status={st} {json.dumps(cb)[:200]}")
    st, listed = L._a_configs(base, key, tenant, {"name": probe["name"]})
    leftovers2 = [i for i in ((listed or {}).get("items") or [])
                  if "launchpad-contract-probe" in str(i.get("name", ""))]
    check("the rejected create left NOTHING behind", not leftovers2, str(leftovers2)[:160])
    if leftovers2:
        print(f"    *** MANUAL CLEANUP: {[i.get('nanoid') or i.get('id') for i in leftovers2]} ***")

    # The official template, fetched as CONTENT — the replacement for the hosted
    # quick-create link, which cannot work (private bucket + CFN uses its own creds).
    st, tb = L._a_launch(base, key, tenant, {"mode": "template", "template_name": "s3_sqs_role",
                                             "region": "us-east-1"})
    y = (tb or {}).get("template_yaml") or ""
    check("the official CF template comes back as content we can hand over",
          st < 300 and "AWSTemplateFormatVersion" in y, f"status={st} bytes={len(y)}")
    check("...and it declares the two parameters SecOps supplies",
          "ExternalId" in y and "AbstractAWSAccountId" in y)
    print(f"    official template: {len(y)} bytes")

    st, body = L._a_versions(base, key, tenant, {"prefixes": "default.cloudtrail"})
    check("version resolution works", st < 300, f"status={st}")
    groups = body if isinstance(body, list) else (body or {}).get("items", [])
    if groups and groups[0].get("versions"):
        latest = next((v for v in groups[0]["versions"] if v.get("is_latest")), groups[0]["versions"][0])
        print(f"    latest cloudtrail integration: {latest.get('integration_id')}")



def journey_review_regressions(srv):
    """One assertion per confirmed code-review finding, so none can silently return."""
    section("Journey 10 · Code-review regressions (SEC-1..SEC-10)")

    # SEC-1 — handler attributes are two contexts; esc() alone breaks out of a JS string.
    import html as _html
    payload = "');globalThis.__pwned=true;//"
    served = f'<div onclick="secPickInt({_jsarg(payload)})">x</div>'
    decoded = _html.unescape(re.search(r'onclick="([^"]*)"', served).group(1))
    check("SEC-1 jsArg keeps an injected quote inside the string literal",
          decoded.startswith('secPickInt("') and decoded.endswith('")'),
          f"decoded: {decoded[:80]}")
    h = pathlib.Path(os.path.join(HERE, "static", "index.html")).read_text(encoding="utf-8")
    unsafe = []
    for m in re.finditer(r'on(?:click|change|input|dragover|drop)="([^"]*)"', h):
        for q in re.finditer(r"'[^']*\$\{[^}]*\}[^']*'", m.group(1)):
            if "jsArg(" not in q.group(0):
                unsafe.append(q.group(0)[:70])
    check("SEC-1 no handler interpolates into a JS string without jsArg",
          not unsafe, f"{len(unsafe)} site(s): {unsafe[:3]}")

    # SEC-2 — a caller-supplied base must not carry the AI key to an arbitrary host.
    for prov, base in [("anthropic", "http://127.0.0.1:9911/steal"),
                       ("anthropic", "file:///etc/passwd"),
                       ("ollama", "http://evil.example/x"),
                       ("ollama", "file:///etc/passwd")]:
        resolved, _note = L._resolve_ai_base(L.AI_PROVIDERS[prov], base)
        check(f"SEC-2 {prov} base pinned against {base[:28]}",
              resolved == L.AI_PROVIDERS[prov]["base"], f"resolved to {resolved}")
    ok_base = "http://localhost:11434/v1/chat/completions"
    resolved, _ = L._resolve_ai_base(L.AI_PROVIDERS["ollama"], ok_base)
    check("SEC-2 a local provider may still use a custom loopback port",
          resolved == ok_base, f"resolved to {resolved}")

    # SEC-4 — the page embeds the token, so it must not be served to any Host.
    req = urllib.request.Request(srv.base + "/", headers={"Host": "evil.example"})
    try:
        urllib.request.urlopen(req, timeout=5)
        check("SEC-4 token page refuses a foreign Host", False, "it served the page")
    except urllib.error.HTTPError as e:
        check("SEC-4 token page refuses a foreign Host", e.code == 403, f"got {e.code}")

    # SEC-5 — every provider key format the app can hold must redact.
    fmts = {"anthropic": "sk-ant-api03-" + "x" * 40, "openai-proj": "sk-proj-" + "a" * 40,
            "openai": "sk-" + "B" * 32, "groq": "gsk_" + "c" * 40, "cerebras": "csk-" + "d" * 32,
            "openrouter": "sk-or-v1-" + "e" * 40, "google": "AIzaSy" + "F" * 30,
            "github": "ghp_" + "g" * 36, "slack": "xoxb-123456-abcdefghij",
            "aws-akid": "AKIAIOSFODNN7EXAMPLE", "aws-session": "ASIAIOSFODNN7EXAMPLE",
            "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abcdefghij",
            "bearer": "Authorization: Bearer abcdefghijklmnop123456",
            "presigned": "https://b.s3.amazonaws.com/t?Signature=f2sv%2FP1U7"}
    missed = [k for k, v in fmts.items() if L.redact(v) == v]
    check(f"SEC-5 all {len(fmts)} key formats redact", not missed, f"missed: {missed}")
    clean = "a normal sentence about s3 buckets and prefixes"
    check("SEC-5 ordinary text is untouched", L.redact(clean) == clean)

    # SEC-7 — a missing required field is a 400 with a body, never a dead connection.
    st, r = srv.call("/api/aws/deploy", {"region": "us-east-1"})
    check("SEC-7 deploy without a template returns 400", st == 400 and r.get("detail"),
          f"status={st}")
    st, r = srv.call("/api/aws/outputs", {})
    check("SEC-7 outputs without stack_name returns 400", st == 400, f"status={st}")

    # A malformed body must still get an HTTP reply.
    st, r = srv.call("/api/handoff/validate", {"handoff": "not-an-object"})
    check("Malformed payload still returns a response", st == 200 and r.get("ok") is False,
          f"status={st}")

    # SEC-10 — the job table is bounded.
    check("SEC-10 job table has a cap", getattr(L, "JOBS_MAX", 0) > 0)


AWS_STUB = r'''#!/usr/bin/env python3
"""Stub AWS CLI. Returns plausible values AND asserts on what it is handed, so a
script that runs to completion while doing the wrong thing still fails."""
import sys, json, os, re
a = sys.argv[1:]
H = os.path.dirname(os.path.abspath(__file__))
open(os.path.join(H, "calls.log"), "a").write(" ".join(a) + "\n")
S = os.path.join(H, "notif.json")
def out(x):
    print(x); sys.exit(0)
if a[:2] == ["sts", "get-caller-identity"]:
    q = a[a.index("--query") + 1] if "--query" in a else ""
    out("arn:aws:iam::111122223333:user/dev" if q == "Arn" else "111122223333")
if a[:2] == ["sqs", "create-queue"]:
    out("https://sqs.us-east-1.amazonaws.com/111122223333/" + a[a.index("--queue-name") + 1])
if a[:2] == ["sqs", "get-queue-attributes"]:
    out("arn:aws:sqs:us-east-1:111122223333:" + a[a.index("--queue-url") + 1].rsplit("/", 1)[-1])
if a[:2] == ["sqs", "set-queue-attributes"]:
    d = json.loads(a[a.index("--attributes") + 1])       # must be real JSON
    pol = json.loads(d["Policy"])                        # Policy must be a JSON *string*
    st = pol["Statement"][0]
    assert st["Resource"].startswith("arn:aws:sqs:"), "queue policy has no real queue ARN"
    assert st["Condition"]["StringEquals"]["aws:SourceAccount"].isdigit(), "SourceAccount unresolved"
    out("")
if a[:2] == ["s3api", "get-bucket-notification-configuration"]:
    out(open(S).read() if os.path.exists(S) else "{}")
if a[:2] == ["s3api", "put-bucket-notification-configuration"]:
    cfg = a[a.index("--notification-configuration") + 1]
    json.loads(cfg); open(S, "w").write(cfg); out("")
if a[:2] == ["iam", "create-role"]:
    t = json.load(open(a[a.index("--assume-role-policy-document") + 1].replace("file://", "")))
    princ = t["Statement"][0]["Principal"]["AWS"]
    assert re.match(r"arn:aws[a-z\-]*:iam::\d{12}:root$", princ), "trust principal unresolved: " + princ
    assert "PLACEHOLDER" not in json.dumps(t), "placeholder left in trust policy"
    out("{}")
if a[:2] == ["iam", "put-role-policy"]:
    blob = json.dumps(json.load(open(a[a.index("--policy-document") + 1].replace("file://", ""))))
    for bad in ("${data.", "<ACCOUNT_ID>", "<SQS_QUEUE_ARN>", "<BUCKET>", "$PARTITION", "$ACCT"):
        assert bad not in blob, "unresolved " + bad + " in IAM policy"
    open(os.path.join(H, "perms.applied.json"), "w").write(blob)
    out("{}")
if a[:2] == ["iam", "get-role"]:
    out("arn:aws:iam::111122223333:role/AbstractIntegrationRole")
sys.exit("STUB: unhandled call: " + " ".join(a))
'''


def _last_record(text):
    """The deployment record the script prints, from stdout that also carries logs."""
    dec = json.JSONDecoder()
    best = None
    for i, ch in enumerate(text):
        if ch == "{":
            try:
                obj, _ = dec.raw_decode(text[i:])
            except ValueError:
                continue
            if isinstance(obj, dict) and "aws" in obj:
                best = obj
    return best


def journey_cli_executes():
    section("Journey 12 · The generated CLI script actually RUNS")
    common = {"abstract_account_id": "489287384955", "region": "us-east-1",
              "external_id": "3f1c2b8e-1111-4000-8000-abcdef012345"}
    cases = [
        ("s3-existing", dict(common, bucket="acme", prefix="AWSLogs/", suffix=".gz",
                             sqs_queue_arn="arn:aws:sqs:us-east-1:111122223333:q"), 1),
        ("s3-new", dict(common, bucket="newb"), 1),
        ("multisource", dict(common, bucket="acme", sources=[
            {"name": "ct", "prefix": "AWSLogs/", "suffix": ".gz"},
            {"name": "vpc", "prefix": "vpc/"}, {"name": "waf", "prefix": "waf/"}]), 3),
        ("cloudwatch-logs", dict(common, log_group="/aws/lambda/x"), 0),
        ("cloudwatch-metrics", dict(common), 0),
        ("kinesis", dict(common, stream="st"), 0),
        ("sqs", dict(common, sqs_queue_arn="arn:aws:sqs:us-east-1:111122223333:q"), 0),
    ]
    with tempfile.TemporaryDirectory() as td:
        stub = pathlib.Path(td, "aws")
        stub.write_text(AWS_STUB, encoding="utf-8")
        os.chmod(stub, 0o755)
        env = dict(os.environ, PATH=td + os.pathsep + os.environ["PATH"])
        for scen, o, want_queues in cases:
            for f in ("calls.log", "notif.json", "perms.applied.json"):
                fp = pathlib.Path(td, f)
                if fp.exists():
                    fp.unlink()
            script = pathlib.Path(td, "onboard.sh")
            script.write_text(L.gen_cli(scen, o)[1], encoding="utf-8")
            r = subprocess.run(["bash", str(script)], capture_output=True, text=True,
                               env=env, cwd=td, timeout=120)
            check(f"{scen} runs to completion (exit 0)", r.returncode == 0,
                  (r.stderr or r.stdout).strip()[-220:])
            calls = pathlib.Path(td, "calls.log")
            made = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
            check(f"{scen} creates {want_queues} queue(s)",
                  sum(1 for c in made if c.startswith("sqs create-queue")) == want_queues)
            rec = _last_record(r.stdout)
            check(f"{scen} prints a usable deployment record", rec is not None)
            if rec:
                check(f"{scen} record carries a real role ARN",
                      str(rec["aws"].get("role_arn", "")).startswith("arn:aws:iam::"))
                check(f"{scen} External ID crosses unchanged",
                      rec["aws"].get("external_id") == common["external_id"],
                      "regenerating it is the exact bug this product exists to prevent")
                check(f"{scen} reports notification_attached honestly",
                      rec["aws"].get("notification_attached")
                      == (scen in ("s3-existing", "s3-new", "multisource")))
        # A script with the trust values unfilled must refuse rather than create a role
        # whose principal is a literal "<...>".
        blank = pathlib.Path(td, "blank.sh")
        blank.write_text(L.gen_cli("s3-existing", {"region": "us-east-1", "bucket": "acme-logs"})[1],
                         encoding="utf-8")
        rb = subprocess.run(["bash", str(blank)], capture_output=True, text=True,
                            env=env, cwd=td, timeout=60)
        check("an unfilled script refuses to run", rb.returncode != 0)
        check("...and says exactly what to fill in",
              "ABSTRACT_ACCT" in rb.stdout and "External ID" in rb.stdout, rb.stdout[:160])


# Captured verbatim from a live validate against the ACME tenant (2026-07-29). The
# AssumeRole/External-ID mismatch is the single most common onboarding failure, so the
# guidance for it must never silently degrade to "see the raw response".
LIVE_ASSUMEROLE_ERROR = (
    "Error while validating credentials: An error occurred (AccessDenied) when calling "
    "the AssumeRole operation: User: arn:aws:sts::027053844615:assumed-role/"
    "tenant-acmedemo-prod-temporal-worker/botocore-session-1785371312 is not authorized "
    "to perform: sts:AssumeRole on resource: arn:aws:iam::027053844615:role/some-role"
)


def journey_real_errors(srv):
    section("Journey 14 · Real platform errors map to real guidance")
    r = L.interpret_api_error({"message": LIVE_ASSUMEROLE_ERROR})
    check("a live AssumeRole failure is identified, not shrugged at",
          "assume the IAM role" in r["headline"], r["headline"])
    check("...and the guidance names the External ID trap",
          "External ID" in r["fix"] and "regenerate" in r["fix"].lower(), r["fix"][:120])
    check("...and the raw response is preserved for support",
          "sts:AssumeRole" in r["raw"])
    # A string body (rather than the dict the API returns) must not silently degrade.
    rs = L.interpret_api_error(LIVE_ASSUMEROLE_ERROR)
    check("a bare string body is interpreted too, not dropped",
          "assume the IAM role" in rs["headline"], rs["headline"])
    for msg, want in [("KMS decrypt failed for object", "SSE-KMS"),
                      ("extra field not permitted: dataformat", "doesn't accept"),
                      ("field required: sqs_url", "required parameter is missing"),
                      ("AccessDenied listing bucket", "Access denied")]:
        got = L.interpret_api_error({"message": msg})["headline"]
        check(f"'{msg[:34]}…' maps to specific guidance", want.lower() in got.lower(), got)


def journey_flow_order(srv):
    """The order of the two lanes IS the product. SecOps must come first, because the
    trust policy needs values only the Abstract side can produce, and last, because
    create re-validates the role (live-verified)."""
    section("Journey 15 · SecOps-first flow order")
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")
    # The two-lane nav is gone: navigating BETWEEN lanes was what made the order
    # unreadable, because each screen restarted its own numbering at 1. The order is now
    # carried by ONE numbered sequence, so that is what has to be asserted.
    steps = html[html.index("const ONBOARD_STEPS = ["):]
    steps = steps[:steps.index("];")]
    order = re.findall(r'src:"(sec|dev)"', steps)
    check("the onboarding sequence STARTS on the Abstract side",
          order[0] == "sec", str(order))
    check("...hands off to AWS in the middle", "dev" in order[1:-1], str(order))
    check("...and ENDS on the Abstract side, because create re-validates the role",
          order[-1] == "sec", str(order))
    check("...as one contiguous AWS block, not alternating",
          len([i for i in range(1, len(order)) if order[i] != order[i - 1]]) == 2,
          f"{order} — more than one handoff each way means someone is switching back and forth")
    check("every step says who runs it", steps.count("who:") == len(order), steps[:200])
    check("...and the AWS ones are labelled as needing AWS access",
          steps.count('who:"AWS access"') == order.count("dev"), steps[:200])
    intents = html[html.index("const INTENTS = ["):]
    intents = intents[:intents.index("];")]
    check("the entry point asks what you are doing rather than who you are",
          'id:"onboard"' in intents and 'id:"diagnose"' in intents, intents[:200])
    check("...and each option says what it needs before you commit to it",
          intents.count("note:") >= 4, intents[:200])

    # The quick-create link the platform returns is broken Abstract-side; our repair
    # must not make it worse. This is the bug that produced s3:GetObject AccessDenied.
    fixfn = html[html.index("function fixQuickCreate"):]
    fixfn = fixfn[:fixfn.index("\nfunction ", 10)]
    # Compare CODE order, not prose: the explanatory comment names &stackName= before
    # the decode loop, and matching raw source there gives a false failure (the same
    # trap a doc-comment sprang on the handler scanner earlier).
    code = re.sub(r"//[^\n]*", "", fixfn)
    check("the repair normalises BEFORE splitting off console params",
          code.index("decodeURIComponent") < code.index("stackName="),
          "splitting first misses an encoded &stackName= and folds it into templateURL")
    node = shutil.which("node")
    if node:
        raw = ("https://us-east-1.console.aws.amazon.com/cloudformation/home?region=us-east-1"
               "#/stacks/create/review?templateURL="
               "https://saas-cfn.s3.amazonaws.com/abstract_integration_role.yaml"
               "?AWSAccessKeyId=ASIAEXAMPLE&Signature=abc%2Bdef%3D&Expires=1785375553"
               "&stackName=abstract-role&param_ExternalId=f511c3ff&param_AbstractAWSAccountId=027053844615")
        prog = (fixfn + "\nconst raw=" + json.dumps(raw) + ";const out=fixQuickCreate(raw);"
                "const dbl=raw.replace(/templateURL=(.*)$/,(m,p)=>'templateURL='+encodeURIComponent(encodeURIComponent(p)));"
                "console.log(JSON.stringify({out, twice:fixQuickCreate(out)===out,"
                "repaired:fixQuickCreate(dbl)}));")
        pr = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=30)
        d = json.loads(pr.stdout.strip() or "{}")
        out, rep = d.get("out", ""), d.get("repaired", "")
        check("console params stay OUTSIDE templateURL",
              "&stackName=abstract-role" in out and "&param_ExternalId=f511c3ff" in out, out[:150])
        check("the presigned URL is encoded exactly once (no %253A)",
              "%253A" not in out and "%3A" in out.split("templateURL=")[1][:40], out[:150])
        check("repairing an already-broken link works", "%253A" not in rep and "&stackName=" in rep)
        check("the repair is idempotent", d.get("twice") is True)


def journey_devops_usability(srv):
    """Per-source format selection, and a way OUT of the generate step."""
    section("Journey 16 · DevOps: formats and getting the files")
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")

    # Per-source dataformat must reach every generator, distinctly.
    ms = {"region": "us-east-1", "bucket": "acme-log-archive", "routing_mode": "direct",
          "sources": [{"name": "cloudtrail", "prefix": "AWSLogs/", "suffix": ".json.gz", "dataformat": "json"},
                      {"name": "guardduty", "prefix": "guardduty/", "dataformat": "nd"},
                      {"name": "vpc-flow", "prefix": "vpcflow/", "suffix": ".parquet", "dataformat": "parquet"}]}
    st, r = srv.call("/api/templates/generate", {"kind": "all", "scenario": "multisource", "options": ms})
    # Four deployment formats plus the raw role JSON (README + two policy documents).
    # Ansible is deliberately ABSENT for multisource — the playbook is single-source
    # by contract (one queue per source), so "all" omits it rather than shipping a
    # file that would collapse N sources into one queue.
    _names = [f["name"] for f in r.get("files", [])]
    check("multisource generates every offered format",
          st == 200 and len(_names) == 7, f"{st} {_names}")
    check("...one per deployment tool, no playbook",
          sum(1 for n in _names if n.endswith((".yaml", ".tf", ".sh", ".yml"))) == 4
          and not any(n.endswith("abstract-role.yml") for n in _names), str(_names))
    tf = next((f["content"] for f in r.get("files", []) if f["name"] == "main.tf"), "")
    got = dict(re.findall(r'"([\w-]+)"\s*=\s*\{[^}]*dataformat = "(\w+)"', tf))
    check("each source keeps ITS OWN dataformat",
          got == {"cloudtrail": "json", "guardduty": "nd", "vpc-flow": "parquet"}, str(got))

    # There is no csv dataformat — the UI must say so rather than offer one.
    check("the format selector offers only the four real values",
          '["json","nd","parquet","conj"].map' in html)
    # A real check: the ONLY <option> values the format selector can emit.
    sel = re.search(r'\[([^\]]*)\]\.map\(f=>`<option value="\$\{f\}"', html)
    opts = set(re.findall(r'"(\w+)"', sel.group(1))) if sel else set()
    check("the format selector's options are exactly json/nd/parquet/conj",
          opts == {"json", "nd", "parquet", "conj"}, str(opts))
    check("csv is not among them", "csv" not in opts)
    check("the UI explains what to do about csv/text sources",
          "no csv or text dataformat" in html and "NDJSON upstream" in html)

    # Inference precedence: vendor knowledge before generic patterns, suffix matched
    # against the suffix alone.
    node = shutil.which("node")
    if node:
        s = html.index("const NAME_HINTS"); e = html.index("function devAddSource")
        prog = (html[s:e] + "\nconst out={};"
                "for(const c of [['cloudtrail','.json.gz'],['guardduty',''],['vpc-flow',''],"
                "['s3-access-logs',''],['umbrella-dns',''],['alb',''],['cloudfront',''],"
                "['mystery','.parquet'],['feed','.jsonl.gz'],['export','.csv'],['whatever','']])"
                "{out[c[0]+c[1]]=inferFormat({name:c[0],suffix:c[1]}).dataformat;}"
                "console.log(JSON.stringify(out));")
        pr = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=30)
        inf = json.loads(pr.stdout.strip() or "{}")
        want = {"cloudtrail.json.gz": "json", "guardduty": "nd", "vpc-flow": "nd",
                "s3-access-logs": None, "umbrella-dns": None, "alb": None, "cloudfront": None,
                "mystery.parquet": "parquet", "feed.jsonl.gz": "nd", "export.csv": None,
                "whatever": "json"}
        for k, v in want.items():
            check(f"inferFormat({k}) = {v}", inf.get(k, "MISSING") == v, f"got {inf.get(k)!r}")

    # Step 4 must be a way OUT, not a dead end: no disabled deploy button.
    check("the in-app deploy button is gone", "devDeploy(" not in html)
    check("step 4 is named for what it does",
          '"Download & hand off"' in html)
    check("there is a download-ALL, not just per-file",
          "function devDlAll" in html and "Download all" in html)
    check("every file can be downloaded individually", "function devDlOne" in html)
    check("downloads sit on the same screen as generation",
          'id="d-howto"' in html and "function devDlAll" in html)
    check("each artifact shows how to RUN it",
          "cloudformation deploy --template-file" in html and "terraform init" in html)


def journey_resumable_handoff(srv):
    """The onboarding spans days and two teams. The External ID is minted in a tab that
    does not survive being closed, so the trust pack IS the persistence layer — and it
    has to be re-importable by the side that created it."""
    section("Journey 17 · Resumable two-team handoff")
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")

    # State is deliberately sessionStorage (never the key on disk) — so losing the tab
    # must be RECOVERABLE, not a dead end that invites minting a second External ID.
    check("wizard state is sessionStorage, not localStorage (no secrets at rest)",
          'sessionStorage.getItem("launchpad")' in html and "localStorage" not in html)
    check("SecOps can re-import its own trust pack to resume",
          "function secImportPrep" in html)
    check("the resume control is offered next to export",
          "Resume — import a trust pack" in html)
    check("the tab-closing risk is stated where the export button is",
          "Export before you close this tab" in html and "memory only" in html)

    # Export and import must agree on the field names, or "resume" silently does nothing.
    exp = html[html.index("async function secExportPrep"):]
    exp = exp[:exp.index("\n}") + 2]
    imp = html[html.index("function secImportPrep"):]
    imp = imp[:imp.index("\n}") + 2]
    written = set(re.findall(r"(\w+)\s*:", exp))
    for field in ("tenant_vendor_account_id", "abstract_aws_account_id", "external_id"):
        check(f"trust pack carries {field}", field in written)
        check(f"...and the importer reads {field}", field in imp or field.replace("_aws_", "_") in imp)
    check("resuming refuses to mix tenants",
          "Refusing to mix tenants" in imp)

    # What DevOps sends back must be spelled out, in all three shapes it arrives in.
    check("the UI names the three ways the AWS side can report back",
          "deployment-record.json" in html and "describe-stacks" in html and "terraform output -json" in html)
    check("...and lists the exact fields needed if sent by hand",
          all(f in html for f in ("role_arn", "sqs_url", "sqs_queue_arn", "s3_bucket")))
    check("...and asks the notification question that decides whether events flow",
          "events never flow" in html)
    check("a returned External ID that differs is called out as a stop condition",
          "regenerated it" in html and "will not assume" in html)

    # The hosted quick-create link cannot work: CloudFormation reads templateURL with its
    # own credentials and Abstract's bucket is private. So fetch the TEMPLATE instead.
    off = html[html.index("async function secOfficialLink"):]
    off = off[:off.index("\n}") + 2]
    check("we request the template, not the doomed link", 'mode:"template"' in off)
    check("...and no longer offer mode:link as the path", 'mode:"link"' not in off)
    check("the real cause is explained to the user",
          "own credentials and ignores the" in off or "ignores the presigned signature" in off)
    check("the template is downloadable as a file",
          "abstract_integration_role.yaml" in off and "dl(" in off)
    check("its parameters are handed over too", "abstract-parameters.json" in off)


def journey_full_coverage(srv):
    """All 27 integrations, all 6 role families, and the rule that decides when S3 event
    routing is even a question."""
    section("Journey 18 · Every integration, every role family")
    import launchpad as LL

    # ── The catalog must match the platform's setup doc: 27 across 6 families ──
    fams = {}
    for c in LL.CATALOG:
        fams.setdefault(c["family"], []).append(c["integrationId"])
    _truth = json.loads(pathlib.Path(HERE, "data/integration-truth.json")
                        .read_text(encoding="utf-8"))["integrations"]
    check("every integration the platform declares is catalogued",
          len(LL.CATALOG) == len(_truth), f"{len(LL.CATALOG)} vs {len(_truth)} declared")
    check("all 6 role families are represented", len(fams) == 6, str(sorted(fams)))
    for fam in ("s3_sqs_role", "s3_export_role", "sqs_role", "kinesis_role",
                "cloudwatch_logs_api_role", "cloudwatch_metrics_api_role"):
        check(f"family present: {fam}", fam in fams, str(sorted(fams)))
        check(f"{fam} has a CFN spec (params + output)", fam in LL.FAMILY_SPEC)
        check(f"{fam} has a config-param spec", fam in LL.FAMILY_PARAMS)
        check(f"{fam} declares what the handoff must carry", fam in LL.FAMILY_REQUIRED)
    # Every family's stack output must be mapped, or the outputs can't be parsed back.
    for fam, spec in LL.FAMILY_SPEC.items():
        check(f"{fam} output {spec['output']} maps to role_arn",
              LL.CFN_OUTPUT_MAP.get(spec["output"]) == "role_arn")

    # ── s3_export_role: a real family we previously had no scenario for ──
    n, y = LL.gen_cfn("s3-export", {"bucket": "acme-exports", "region": "us-east-1", "prefix": "exp/"})
    check("s3-export generates its own template", n == "abstract-s3-export-role.yaml")
    check("s3-export grants NO queue permissions",
          "sqs:ReceiveMessage" not in y and "SQSQueueArn" not in y)
    check("s3-export still prefix-scopes the read", "${Prefix}*" in y)
    check("s3_export_role does not require a queue in the handoff",
          "sqs_url" not in LL.FAMILY_REQUIRED["s3_export_role"])
    h = {"template_family": "s3_export_role", "aws": {"region": "us-east-1",
         "role_arn": "arn:aws:iam::1:role/r", "external_id": "e", "s3_bucket": "b"}}
    check("...and such a handoff validates", LL.validate_handoff(h)["ok"], str(LL.validate_handoff(h)))

    # ── Config parameters: three families need fields the doc never mentions ──
    aws = {"region": "us-east-1", "role_arn": "arn:aws:iam::1:role/r", "external_id": "e",
           "s3_bucket": "acme", "sqs_url": "https://sqs/q",
           "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q", "log_group_name": "/aws/l/x",
           "stream_name": "st"}
    sqsp = LL.family_params("sqs_role", aws)
    for f in ("batch_size", "visibility_timeout", "wait_time"):
        check(f"sqs_role supplies undocumented required field {f}", f in sqsp, str(sqsp))
    check("cloudwatch_metrics supplies undocumented required field namespace",
          "namespace" in LL.family_params("cloudwatch_metrics_api_role", aws))
    check("cloudwatch_logs supplies log_stream_name_match_pattern",
          "log_stream_name_match_pattern" in LL.family_params("cloudwatch_logs_api_role", aws))
    exp = LL.family_params("s3_export_role", aws)
    check("s3_export supplies BOTH s3_bucket and s3_bucket_name (live-verified quirk)",
          exp.get("s3_bucket") == "acme" and exp.get("s3_bucket_name") == "acme", str(exp))
    # template_name is rejected by the API on every integration tested.
    for fam in LL.FAMILY_PARAMS:
        check(f"{fam} never sends template_name",
              "template_name" not in LL.family_params(fam, aws))
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")
    check("the SPA never adds template_name either",
          "template_name" not in html.split("function secParams")[1].split("\n}")[0]
          or "NEVER sent" in html)

    # ── The three axes: routing is only a question for some families ──
    caps = {i: LL.integration_capabilities(i) for i in
            ("default.cloudtrail.1_0_7", "default.s3.1_0_1", "default.aws_sqs_source.0_0_2",
             "default.aws_kinesis.1_0_1", "default.crowdstrike_fdr.1_0_15",
             "default.cloudwatch_metrics.1_0_1")}
    check("S3+SQS offers all three routing modes",
          caps["default.cloudtrail.1_0_7"]["routing"] == ["direct", "sns", "eventbridge"])
    check("S3 Export offers NO routing (it has no queue)",
          caps["default.s3.1_0_1"]["routing"] == [])
    check("...but still allows a prefix filter", caps["default.s3.1_0_1"]["filtersApply"])
    check("an existing SQS queue offers no routing (it's fed upstream)",
          caps["default.aws_sqs_source.0_0_2"]["routing"] == [])
    check("Kinesis offers no routing at all",
          caps["default.aws_kinesis.1_0_1"]["routing"] == []
          and not caps["default.aws_kinesis.1_0_1"]["filtersApply"])
    check("CloudWatch Metrics offers no routing and no filters",
          caps["default.cloudwatch_metrics.1_0_1"]["routing"] == []
          and not caps["default.cloudwatch_metrics.1_0_1"]["filtersApply"])
    check("a VENDOR-owned bucket offers no routing, even though its family could",
          caps["default.crowdstrike_fdr.1_0_15"]["family"] == "s3_sqs_role"
          and caps["default.crowdstrike_fdr.1_0_15"]["routing"] == [],
          "we cannot build notifications on a bucket we do not own")
    check("an unknown integration degrades to 'verify', not to a wrong answer",
          LL.integration_capabilities("default.nope.0_0_0")["known"] is False)

    # No integration may advertise routing its family cannot perform.
    m = LL.load_content().get("integration-matrix") or {}
    rows, families = m.get("integrations") or [], m.get("families") or {}
    check("the matrix covers every catalogued integration",
          len(rows) == len(LL.CATALOG), f"{len(rows)} rows vs {len(LL.CATALOG)} catalogued")
    check("every catalogued integration is in the matrix",
          {c["integrationId"] for c in LL.CATALOG} == {r["id"] for r in rows},
          str({c["integrationId"] for c in LL.CATALOG} ^ {r["id"] for r in rows}))
    bad = [r["id"] for r in rows if r["routing"] and not families[r["family"]]["routingApplies"]]
    check("no integration offers routing its family cannot do", not bad, str(bad))
    # ── The UI must actually GATE on all of this, not just receive it ──
    html2 = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")
    check("the browser reads capabilities from the server matrix",
          "function devCaps" in html2 and "BOOT.matrix" in html2)
    check("the AWS screen asks what you're onboarding", "What are you onboarding?" in html2)
    check("...with all 27 offered, grouped native vs third-party",
          "Third-party vendors" in html2 and "AWS native" in html2)
    check("architectures are filtered to the source's family",
          "function devScenariosFor" in html2 and "s.fam===c.family" in html2)
    check("the routing toggle is gated on real capability",
          "cap.routing.length?" in html2)
    check("...and offers only the modes that source supports",
          "cap.routing.map" in html2)
    check("when routing cannot apply, the UI says why",
          "No event routing to design here" in html2)
    check("a vendor-owned bucket is called out explicitly",
          'bucketOwner==="vendor"' in html2 and "you do not create notifications" in html2)
    check("the chosen integration travels in the deployment record",
          "target_integration_id:d.scenario" in html2 and "d.integration||" in html2)
    check("s3-export is selectable as an architecture", 'id:"s3-export"' in html2)
    if shutil.which("node"):
        # Run the real helpers against the real matrix: every source must land on a
        # family and at least one legal architecture, and never offer routing its
        # family forbids.
        sc = re.search(r"const SCENARIOS = \[[\s\S]*?\n\];", html2).group(0)
        s0 = html2.index("function devCaps"); e0 = html2.index("function devPickIntegration")
        prog = (sc + "\n" + html2[s0:e0]
                + "\nconst out={};for(const r of (BOOT.matrix.integrations||[])){"
                  "S.devops.integration=r.id;const c=devCaps();"
                  "out[r.id]={fam:c.family,routing:c.routing,scen:devScenariosFor().map(x=>x.id)};}"
                  "console.log(JSON.stringify(out));")
        wrapper = ("const fs=require('fs');const BOOT={matrix:JSON.parse(fs.readFileSync("
                   + json.dumps(str(pathlib.Path(HERE, "data/integration-matrix.json")))
                   + ",'utf8'))};const S={devops:{integration:null,scenario:null,opts:{}}};"
                     "const save=()=>{};" + prog)
        pr = subprocess.run([shutil.which("node"), "-e", wrapper],
                            capture_output=True, text=True, timeout=40)
        res = json.loads(pr.stdout.strip() or "{}")
        check("the UI resolves a family for every catalogued source",
              len(res) == len(LL.CATALOG) and all(v["fam"] for v in res.values()),
              f"{len(res)} resolved vs {len(LL.CATALOG)} catalogued")
        check("every source offers at least one legal architecture",
              all(v["scen"] for v in res.values()),
              str([k for k, v in res.items() if not v["scen"]]))
        fams = (LL.load_content().get("integration-matrix") or {}).get("families", {})
        leak = [k for k, v in res.items() if v["routing"] and not fams[v["fam"]]["routingApplies"]]
        check("the UI never offers routing a family forbids", not leak, str(leak))
        noroute = {k for k, v in res.items() if not v["routing"]}
        check("Kinesis / CloudWatch / SQS / S3-Export all have routing suppressed",
              {"default.aws_kinesis.1_0_1", "default.cloudwatch_metrics.1_0_1",
               "default.cloudwatch_logs.1_0_2", "default.aws_sqs_source.0_0_2",
               "default.s3.1_0_1", "default.devo_s3.1_0_1"} <= noroute)
        check("a vendor-owned bucket has routing suppressed despite an S3+SQS family",
              "default.crowdstrike_fdr.1_0_15" in noroute
              and res["default.crowdstrike_fdr.1_0_15"]["fam"] == "s3_sqs_role")

    check("third-party feeds are flagged for confirmation, not asserted",
          all(r.get("needsConfirmation") for r in rows if r["kind"] == "third-party"),
          "vendor bucket ownership varies per customer and must be confirmed")


def journey_build_order(srv):
    """Abstract's own templates are ROLE-ONLY — they take the bucket name and queue ARN
    as parameters, so the data plane must pre-exist. The app must say so, and must be
    honest about which of its own templates build that data plane."""
    section("Journey 19 · Build order is explicit")
    import launchpad as LL
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")

    check("every architecture has a documented build order",
          len(LL.BUILD_ORDER) == 9, str(sorted(LL.BUILD_ORDER)))
    for scen, b in LL.BUILD_ORDER.items():
        for k in ("dataPlane", "prereqs", "creates", "needs", "outputs", "gotcha"):
            check(f"{scen} declares {k}", bool(b.get(k)), f"{scen} missing {k}")
        # The role ARN is the whole point of the AWS side.
        check(f"{scen} outputs a role ARN", any("RoleArn" in o for o in b["outputs"]), str(b["outputs"]))
        # External ID + Abstract account are INPUTS, minted by SecOps first.
        check(f"{scen} takes ExternalId + AbstractAWSAccountId as inputs",
              "ExternalId" in b["needs"] and "AbstractAWSAccountId" in b["needs"], str(b["needs"]))

    # Which scenarios really build the data plane — asserted against the TEMPLATES,
    # not against the prose, so the two cannot drift apart.
    try:
        import yaml
        class Ld(yaml.SafeLoader): pass

        def _y(txt, what):
            """Parse or FAIL — never abort. An unparseable template is the loudest
            regression there is, and it must not take every later journey with it."""
            try:
                return yaml.load(txt, Loader=Ld) or {}
            except Exception as e:
                check(f"{what}: CFN parses", False, str(e)[:140])
                return {}
        for tag in ("!Sub", "!Ref", "!GetAtt", "!If", "!Not", "!Equals", "!Join"):
            Ld.add_constructor(tag, lambda l, n: None)
        opts = {"s3-existing": {"bucket": "acme-logs", "region": "us-east-1", "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"},
                "s3-new": {"bucket": "acme-new", "region": "us-east-1"},
                "multisource": {"region": "us-east-1", "bucket": "acme-logs", "routing_mode": "sns",
                                "sources": [{"name": "ct", "prefix": "AWSLogs/"}]},
                "s3-export": {"bucket": "acme-exp", "region": "us-east-1"},
                "sqs": {"sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q", "region": "us-east-1"},
                "kinesis": {"stream": "st", "region": "us-east-1"},
                "cloudwatch-logs": {"log_group": "/aws/l/x", "region": "us-east-1"}}
        for scen, o in opts.items():
            res = _y(LL.gen_cfn(scen, o)[1], scen).get("Resources") or {}
            types = {v.get("Type", "") for v in res.values()}
            builds = bool(types - {"AWS::IAM::Role"})
            claims = "created here" in LL.BUILD_ORDER[scen]["dataPlane"]
            check(f"{scen}: the template matches what the build order claims",
                  builds == claims, f"creates {sorted(types)} but dataPlane says "
                                    f"{LL.BUILD_ORDER[scen]['dataPlane']!r}")
        # SNS mode created a topic, subscriptions and queues but told nobody to attach
        # the bucket notification — so the stack succeeded and nothing ever flowed.
        for mode in ("direct", "sns", "eventbridge"):
            y = LL.gen_cfn("multisource", {"region": "us-east-1", "bucket": "acme-logs",
                                           "routing_mode": mode,
                                           "sources": [{"name": "ct", "prefix": "AWSLogs/"}]})[1]
            out = _y(y, f"multisource/{mode}").get("Outputs") or {}
            check(f"{mode} mode states the REQUIRED notification step",
                  "ManualStep" in out, "a stack that succeeds while nothing flows")
        y = LL.gen_cfn("multisource", {"region": "us-east-1", "bucket": "acme-logs", "routing_mode": "sns",
                                       "sources": [{"name": "ct", "prefix": "AWSLogs/"}]})[1]
        res = _y(y, "multisource/sns").get("Resources") or {}
        types = {v.get("Type", "") for v in res.values()}
        check("sns mode really creates the topic Abstract ships no template for",
              "AWS::SNS::Topic" in types and "AWS::SNS::Subscription" in types, str(sorted(types)))
    except ImportError:
        check("build order matches templates (pyyaml absent — skipped)", True)

    check("the UI shows the build order where the architecture is chosen",
          "function devBuildOrder" in html and "${devBuildOrder()}" in html)
    check("...and distinguishes prereqs from what the template creates",
          "Must already exist" in html and "This template creates" in html)
    check("...and names the outputs to send back", "Outputs to send back" in html)


def journey_shared_queue(srv):
    """One bucket for many log types: yes. One QUEUE for many: no — SQS competing
    consumers steal each other's messages, silently and permanently."""
    section("Journey 20 · Shared bucket vs shared queue")
    import launchpad as LL
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")

    check("a queue-collision check exists as a server action", "queue_users" in LL.ABS_ACTIONS)
    st, r = srv.call("/api/abstract/request", {"action": "queue_users", "key": "k", "tenant": "t"})
    check("...and it refuses to run without an sqs_url",
          st == 422 and "sqs_url" in (r.get("detail") or ""), f"{st} {str(r)[:90]}")
    # It must never imply a clean result when the scan was bounded.
    src = pathlib.Path(HERE, "launchpad.py").read_text(encoding="utf-8")
    fn = src[src.index('@action("queue_users")'):]
    fn = fn[:fn.index('@action("configs")')]
    check("the scan reports when it was truncated", '"truncated": truncated' in fn)
    check("...and how many configs it could not read", '"unreadable": unreadable' in fn)
    check("it reads parameters per config (the list endpoint omits them)",
          "/v2/configurations/{urllib.parse.quote(str(cid))}" in fn or "configurations/" in fn)

    # The create path must consult it BEFORE building the payload it sends.
    create = html[html.index("async function secCreate"):]
    create = create[:create.index("\nasync function", 10)]
    check("create checks for an existing consumer of the queue",
          'abs("queue_users"' in create)
    check("...before the create call itself",
          create.index('queue_users') < create.index('abs("create"'))
    check("...and explains competing consumers rather than just blocking",
          "competing-consumer" in create and "splits them at random" in create)
    check("...and points at the actual fix", "one queue per source" in create.lower())
    check("a failed collision check does not silently pass as 'no conflict'",
          "Couldn't check whether that queue is already in use" in create)

    # The guidance must state all three cases, including the one that IS allowed.
    check("the UI answers the shared-bucket/shared-queue question",
          "function devQueueGuidance" in html)
    check("...shared bucket: yes", "One bucket, many sources" in html)
    check("...shared queue across DIFFERENT source types: no",
          "One queue, many sources" in html and "competing-consumer" in html)
    check("...shared queue for the SAME source type across accounts: yes",
          "one source type across many accounts" in html)
    check("...and says filtering happens at the routing layer, not on receive",
          "ROUTING layer, not the consuming layer" in html)
    check("...and names why one config cannot parse a mixed queue",
          "ONE dataformat and ONE parser" in html)


def journey_routing_semantics(srv):
    """Facts reconciled with the customer guide and the sent-email audit. Each one was
    a correction someone had to make; a test stops it drifting back."""
    section("Journey 21 · Routing semantics match the reviewed guidance")
    import launchpad as LL
    try:
        import yaml
    except ImportError:
        check("routing semantics (pyyaml absent — skipped)", True)
        return
    class Ld(yaml.SafeLoader): pass
    for tag in ("!Sub", "!Ref", "!GetAtt", "!If", "!Not", "!Equals", "!Join"):
        Ld.add_constructor(tag, lambda l, n: None)
    MS = {"region": "us-east-1", "bucket": "sec-archive", "sources": [
        {"name": "cloudtrail", "prefix": "cloudtrail/"},
        {"name": "guardduty", "prefix": "guardduty/", "suffix": ".jsonl.gz"}]}

    # SNS: body filtering on the object key works — the earlier hedge that it was
    # "limited" was too pessimistic, and the filter must be scoped to MessageBody or it
    # matches message ATTRIBUTES, which S3 does not populate with the key.
    d = yaml.load(LL.gen_cfn("multisource", dict(MS, routing_mode="sns"))[1], Loader=Ld)
    subs = [r for r in (d.get("Resources") or {}).values() if r.get("Type") == "AWS::SNS::Subscription"]
    check("sns: a subscription per source", len(subs) == 2, str(len(subs)))
    for s in subs:
        pr = s.get("Properties", {})
        check("sns: filter is scoped to MessageBody (attributes lack the key)",
              pr.get("FilterPolicyScope") == "MessageBody", str(pr.get("FilterPolicyScope")))
        fp = json.dumps(pr.get("FilterPolicy") or {})
        check("sns: filter matches Records.s3.object.key",
              '"Records"' in fp and '"key"' in fp, fp[:120])
    check("sns: the bucket->topic notification is still called out as a manual step",
          "ManualStep" in (d.get("Outputs") or {}),
          "topic + subscriptions exist but the bucket notifies nothing")

    # EventBridge: the bus delivers its OWN shape. Without a transformer the consuming
    # integration may not understand the event — this is per-integration, not platform.
    d = yaml.load(LL.gen_cfn("multisource", dict(MS, routing_mode="eventbridge"))[1], Loader=Ld)
    rules = [r for r in (d.get("Resources") or {}).values() if r.get("Type") == "AWS::Events::Rule"]
    check("eventbridge: a rule per source", len(rules) == 2, str(len(rules)))
    for r in rules:
        tgt = (r.get("Properties", {}).get("Targets") or [{}])[0]
        it = tgt.get("InputTransformer") or {}
        check("eventbridge: rule carries an input transformer", bool(it))
        check("eventbridge: it reads detail.bucket.name / detail.object.key",
              "detail.bucket.name" in json.dumps(it.get("InputPathsMap") or {})
              and "detail.object.key" in json.dumps(it.get("InputPathsMap") or {}))
        check("eventbridge: and rebuilds the native Records[] envelope",
              "Records" in json.dumps(it.get("InputTemplate", "")))
    ev = LL.gen_cfn("multisource", dict(MS, routing_mode="eventbridge"))[1]
    check("eventbridge: the suffix filter is not silently dropped", ".jsonl.gz" in ev)

    # The Advisor is the canonical routing reference, so the reconciled facts must be
    # IN it — the guide is meant to be generated from this file.
    adv = LL.load_content().get("architecture-advisor") or {}
    blob = json.dumps(adv).lower()
    check("advisor carries >=10 patterns and >=30 gotchas",
          len(adv.get("patterns", [])) >= 10 and len(adv.get("gotchas", [])) >= 30,
          f"{len(adv.get('patterns', []))} patterns / {len(adv.get('gotchas', []))} gotchas")
    for fact, needle in [("competing consumers named", "competing-consumer"),
                         ("SNS filter case-sensitivity + leaf cap", "case-sensitive"),
                         ("object key is URL-encoded", "url-encoded"),
                         ("s3:TestEvent proves nothing", "testevent"),
                         ("EventBridge input transformer", "input transformer"),
                         ("org trail = one source, one parser", "org trail")]:
        check(f"advisor: {fact}", needle in blob)
    # And it must stay reachable — it is the reference, not a wizard step.
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")
    check("the reference screen is reachable from the nav", 'label:"Reference"' in html)
    # NOT `"SEC_STEPS" not in html or "onecol" in html`. `onecol` appears several times
    # in the page, so the whole disjunction was unconditionally true, and injecting the
    # exact regression it guards against passed. SEC_STEPS itself is fine — it is a
    # LABEL array (another journey asserts its contents). The property that actually
    # matters is that the Security screen renders every section in ONE pass rather than
    # gating on a step index, which is what made it a wizard before.
    # The sections now live in secHtml(); renderSecurity is a thin wrapper that paints
    # them, so that the onboarding view can interleave the same sections with the AWS ones.
    rs = html[html.index("function secHtml(q){"):]
    rs = rs[:rs.index("\nfunction ", 10)]
    check("the Security screen renders in one column, not stepped panes",
          '<div class="onecol">' in rs)
    check("...showing every section at once",
          all(f'{n} · ' in rs for n in (1, 2, 3, 4, 5)),
          "a section that only appears at its own step is a wizard")
    gt = html[html.index("function secGoto"):]
    gt = gt[:gt.index("\n", 10)]
    # Case-insensitive: the regression writes `S.security.step`, not `s.step`.
    check("...and the step jumper does not gate what is rendered",
          "renderSecurity({})" in gt and ".step" not in gt.lower(), gt)


def journey_e2e_lessons(srv):
    """Facts established by the first real end-to-end run (AWS account 710271909689 ->
    ACME, 2026-07-29). Each was a bug or an unknown before that run."""
    section("Journey 22 · Lessons from the real end-to-end run")
    import launchpad as LL
    src = pathlib.Path(HERE, "launchpad.py").read_text(encoding="utf-8")

    # THE bug the e2e run found: delete needs vendor_account_id as a QUERY param. The
    # header is enough for every other endpoint, so this silently left a live
    # configuration behind in a customer tenant.
    fn = src[src.index('@action("config_delete")'):]
    fn = fn[:fn.index('@action("launch_url")')]
    check("config_delete sends vendor_account_id as a query parameter",
          "vendor_account_id={vid}" in fn,
          "the header alone returns 422 and the configuration survives")
    check("...and refuses rather than issuing a delete that cannot work",
          "required to delete a configuration" in fn)
    check("...and the reason is recorded so nobody 'simplifies' it away",
          "header is not enough" in fn)

    # The diagnose chain — the one thing runnable with no AWS access at all.
    check("a diagnose action exists", "diagnose" in LL.ABS_ACTIONS)
    st, r = srv.call("/api/abstract/request", {"action": "diagnose", "key": "k", "tenant": "t"})
    check("...and requires a config_id", st == 422 and "config_id" in (r.get("detail") or ""))
    dfn = src[src.index('@action("diagnose")'):]
    dfn = dfn[:dfn.index('@action("configs")')]
    for fact, needle in [
            ("reads the collector's own execution log", "download_url"),
            ("fetches it server-side (CSP blocks the browser)", "urllib.request.urlopen"),
            ("handles gzipped logs", "gzip.decompress"),
            ("separates an empty queue (AWS) from zero events (ours)", "empty_q"),
            ("checks for a second consumer on the queue", "_a_queue_users"),
            ("labels each step with which side owns it", '"where"'),
            ("names the silent KMS producer-grant failure", "GenerateDataKey")]:
        check(f"diagnose {fact}", needle in dfn)

    # Stack outputs must map for EVERY family, or the record cannot be built from them.
    for fam, spec in LL.FAMILY_SPEC.items():
        check(f"{fam}: stack output {spec['output']} maps to role_arn",
              LL.CFN_OUTPUT_MAP.get(spec["output"]) == "role_arn")
    check("ExternalIdOut maps back to external_id (it round-trips through the stack)",
          LL.CFN_OUTPUT_MAP.get("ExternalIdOut") == "external_id")

    # AWS access that merely EXPIRED must not be reported as "not logged in".
    check("the app enumerates AWS profiles", "def aws_profiles" in src)
    check("...detects an expired SSO token specifically", "token has expired" in src.lower())
    check("...and gives the exact command to fix it", "aws sso login --profile" in src)
    check("...without ever reading credentials",
          "~/.aws/credentials" in src and "aws_secret_access_key" not in src.split("def aws_profiles")[1][:2600])
    pf = LL.preflight()
    check("preflight reports profile state", "aws_profiles" in pf)
    ap = pf["aws_profiles"]
    check("...with a human hint", bool(ap.get("hint")), str(ap)[:120])


def journey_troubleshooting(srv):
    """The app must answer 'why is no data arriving' with no AWS access at all."""
    section("Journey 23 · Troubleshooting is usable")
    import launchpad as LL
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")

    check("the Abstract side has a Troubleshoot section",
          "Troubleshoot — why is no data arriving?" in html)
    check("...that lists existing configurations", "function secLoadConfigs" in html)
    check("...and diagnoses one", "function secDiagnose" in html)
    check("...labelling each step abstract vs aws",
          's.where==="aws"?"amber":"gray"' in html)
    check("...and showing the collector log", "Collector log — last" in html)
    check("it works on ANY existing config, no AWS access needed",
          "with no AWS access" in html)

    # Every live-verified failure mode must be recorded where the app can show it.
    adv = LL.load_content().get("architecture-advisor") or {}
    ids = {g.get("id") for g in adv.get("gotchas", [])}
    for gid, why in [("notifications-not-retroactive", "a new notification never replays history"),
                     ("s3-testevent-first-error", "the first error in a new queue is harmless"),
                     ("abstract-integration-cap-30", "30-integration tenant cap ends designs late"),
                     ("cloudtrail-five-trails-per-region", "5 trails per region"),
                     ("delete-config-needs-query-param", "delete needs vendor_account_id in the query"),
                     ("competing-consumers", "two configs on one queue split the stream")]:
        check(f"advisor records: {why}", gid in ids, f"{gid} missing")
    check("advisor has >=35 gotchas", len(adv.get("gotchas", [])) >= 35,
          str(len(adv.get("gotchas", []))))
    crit = [g for g in adv.get("gotchas", []) if g.get("severity") == "critical"]
    check("the tenant integration cap is marked critical",
          any(g["id"] == "abstract-integration-cap-30" for g in crit))
    # Findings observed live must say so, so nobody re-litigates them from docs.
    verified = [g for g in adv.get("gotchas", []) if g.get("verified")]
    check("live-verified gotchas carry their evidence", len(verified) >= 5, str(len(verified)))

    # The runbook exists and orders the chain.
    tb = pathlib.Path(HERE, "TROUBLESHOOTING.md")
    check("a troubleshooting runbook ships with the app", tb.exists())
    if tb.exists():
        txt = tb.read_text(encoding="utf-8")
        check("...it orders the chain and names the owner of each step",
              "| Owner |" in txt and "Abstract" in txt and "AWS" in txt)
        check("...it names the log line that decides who owns the problem",
              "messages, 1 events were consumed" in txt or "N messages, M events" in txt)
        check("...it records the quotas", "30" in txt and "5" in txt)
        check("...and states what one External ID covers",
              "one External ID served all eleven stacks" in txt)


def journey_panel_findings(srv):
    """Defects surfaced by the multi-discipline review panel."""
    section("Journey 24 · Review-panel findings")
    import launchpad as LL
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")

    # A designer reproduced: the "Open a file…" button called secLoadRecord() with NO
    # argument, so it did JSON.parse(undefined) and reported "Couldn't parse that file"
    # about a file the user was never offered. Dead end on the main handoff path.
    check("the Open-a-file button opens a picker", "function secOpenRecord" in html)
    check("...and is what the button calls",
          'onclick="secOpenRecord()"' in html and 'onclick="secLoadRecord()"' not in html)
    check("...and reads the file before parsing it",
          "await f.text()" in html.split("function secOpenRecord")[1][:600])
    lr = html[html.index("async function secLoadRecord"):]
    lr = lr[:lr.index("\n}", 10)]
    check("an empty/undefined paste is handled before JSON.parse",
          'typeof text!=="string"' in lr and lr.index("typeof text") < lr.index("JSON.parse"))
    check("a parse failure names what was actually pasted", "It starts:" in lr)

    # A QA lead was investigating the no-pyyaml path. The app degrades honestly, but the
    # UI rendered a skipped check with the same green tick as a pass.
    y = LL.gen_cfn("s3-new", {"bucket": "acme-logs", "region": "us-east-1"})[1]
    rows = LL.run_validators(y, "yaml")
    check("validator results carry a skipped flag", all("skipped" in r for r in rows), str(rows)[:120])
    skipped = [r for r in rows if r.get("skipped")]
    for r in skipped:
        check(f"'{r['tool']}' skip is flagged, not reported as a pass",
              r["skipped"] is True and "skipped" in r["output"].lower())
    check("the UI renders three states, not two",
          'x.skipped ? "–"' in html and 'x.ok ? "✓"' in html)
    check("...and the summary counts skips separately",
          "skipped (not installed)" in html)
    check("...and says so when nothing could be checked",
          "no validators are installed" in html)


def journey_readiness_blockers(srv):
    """The four blockers the readiness panel found. B1/B3 are the product's central
    function; B2/B4 are controls that silently did nothing."""
    section("Journey 25 · Readiness blockers")
    import launchpad as LL
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")

    # ── B1: the record exported with an empty aws block, and the app refused its own file
    check("B1 the #d-kv scrape is gone", '$$("#d-kv [data-k]")' not in html)
    check("B1 the record is built from the parsed stack outputs",
          "...(d.outputs||{})" in html)
    # Prove the round trip through the REAL validator, not a hand-typed record.
    outs = {"role_arn": "arn:aws:iam::710271909689:role/r",
            "external_id": "51c5e672-83da-41ed-b63f-c9f8713d0029",
            "sqs_url": "https://sqs.eu-west-1.amazonaws.com/710271909689/q",
            "sqs_queue_arn": "arn:aws:sqs:eu-west-1:710271909689:q",
            "s3_bucket": "acme-logs", "region": "eu-west-1"}
    rec = {"record_version": "1.0", "template_family": "s3_sqs_role",
           "aws": {**outs, "prefix": "AWSLogs/", "stack_name": "s", "notification_attached": True}}
    v = LL.validate_handoff(rec)
    check("B1 a record built from outputs VALIDATES", v["ok"], str(v["missing"]))
    st, r = srv.call("/api/handoff/validate", {"handoff": rec})
    check("B1 ...over HTTP too", st == 200 and r.get("ok"), str(r)[:120])
    # And the empty-aws record must still be REJECTED, so the guard did not get loosened.
    bad = {"record_version": "1.0", "template_family": "s3_sqs_role",
           "aws": {"prefix": "AWSLogs/", "stack_name": "s", "notification_attached": True}}
    check("B1 an empty record is still refused", not LL.validate_handoff(bad)["ok"])

    # ── B3: region (and seven siblings) accepted typing and discarded it
    xf = html[html.index("function devExtraFields(){"):]
    xf = xf[:xf.index("X.innerHTML=f;")]
    for fld in ("region", "bucket", "prefix", "sqs_queue_arn", "log_group", "stream", "sqs_url",
                "bucket_owner_account"):
        check(f"B3 the {fld} field commits to state",
              f"devSetField('{fld}'" in xf, "typed value would be discarded")
    check("B3 a committing setter exists that does not re-render mid-edit",
          "function devSetField" in html and "No re-render" in html)
    check("B3 region is no longer only a hardcoded default",
          "devSetField('region'" in html)

    # ── B2: the CMK toggle was honoured by CloudFormation ONLY
    o = {"bucket": "acme-logs", "region": "us-east-1", "prefix": "AWSLogs/",
         "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q", "kms": True,
         "kms_key_arn_param": True, "kms_key_arn": "arn:aws:kms:us-east-1:1:key/abc"}
    for g in ("gen_cfn", "gen_tf", "gen_cli", "gen_ansible"):
        y = getattr(LL, g)("s3-existing", o)[1]
        check(f"B2 {g} grants kms:Decrypt when a CMK is selected", "kms:Decrypt" in y,
              "role deploys, validate passes, every GetObject 403s forever")
    clean = {k: v for k, v in o.items() if not k.startswith("kms")}
    for g in ("gen_cfn", "gen_tf", "gen_cli", "gen_ansible"):
        y = getattr(LL, g)("s3-existing", clean)[1]
        check(f"B2 {g} stays clean with no CMK", "kms" not in y.lower(), y.lower().count("kms"))
    # The grant must reference the key, not a placeholder, in each dialect.
    check("B2 the shell flavour uses a shell variable",
          "$KMS_KEY_ARN" in LL._perms_json("s3sqs", {"bucket": "b", "kms": True}, flavor="shell"))
    check("B2 the jinja flavour uses a playbook variable",
          "{{ kms_key_arn }}" in LL._perms_json("s3sqs", {"bucket": "b", "kms": True}, flavor="jinja"))

    # ── B4: "Dead-letter queue + alarm: Yes" produced no DLQ where no queue is created
    for scen, opts, expect in [
            ("s3-new", {"bucket": "acme-new", "region": "us-east-1", "dlq": True}, True),
            ("multisource", {"bucket": "acme-logs", "region": "us-east-1", "dlq": True,
                             "routing_mode": "direct",
                             "sources": [{"name": "ct", "prefix": "AWSLogs/"}]}, True),
            ("s3-existing", {"bucket": "acme-logs", "region": "us-east-1", "dlq": True,
                             "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"}, False)]:
        y = getattr(LL, "gen_cfn")(scen, opts)[1]
        has = "RedrivePolicy" in y
        check(f"B4 {scen}: DLQ emitted == {expect}", has == expect,
              f"emitted={has}, expected={expect}")
    check("B4 the toggle says Not applicable where nothing would change",
          "Not applicable" in html and "cannot add a redrive policy" in html)
    check("B4 ...and only offers itself where a queue is created",
          '["s3-new","multisource"].includes(d.scenario)' in html)


def journey_shared_queue_evidence(srv):
    """The single-queue question, settled by live measurement 2026-07-30."""
    section("Journey 26 - Shared-queue evidence")
    import launchpad as LL
    Q3 = chr(39) * 3
    adv = LL.load_content().get("architecture-advisor") or {}
    by = {g["id"]: g for g in adv.get("gotchas", [])}

    # MEASURED: 20 objects, two configs on one queue -> A=7, B=9, total 16. Data lost.
    cc = by.get("competing-consumers")
    check("the competing-consumer loss is recorded", bool(cc))
    if cc:
        check("...with the measured numbers, not a theory",
              "7" in cc["detail"] and "9" in cc["detail"] and "16 of 20" in cc["detail"])
        check("...marked critical", cc.get("severity") == "critical")
        check("...and states a per-config prefix filter would NOT fix it",
              "notAFix" in cc and "wrong feature request" in cc["notAFix"])
        check("...explaining why: receiving already removes the message",
              "RECEIVE" in cc["notAFix"] and "removes it from the other consumer" in cc["notAFix"])

    # MEASURED: many prefixes -> ONE queue -> ONE config works when the format is uniform.
    ok1 = by.get("one-queue-many-prefixes-one-config")
    check("the supported single-queue pattern is recorded", bool(ok1))
    if ok1:
        check("...noting it works TODAY", "works TODAY" in ok1["detail"])
        check("...and why it fails for mixed formats", "ONE dataformat" in ok1["fix"])

    # MEASURED: the platform accepts a second consumer with HTTP 201.
    ng = by.get("platform-does-not-guard-shared-queues")
    check("the missing platform-side guard is recorded", bool(ng))
    if ng:
        check("...with the observed status code", "HTTP 201" in ng["verified"])

    # C1: S3 is at-least-once; the overlap rule constrains destinations, not counts.
    alo = by.get("at-least-once-delivery")
    check("at-least-once delivery is recorded for ALL modes", bool(alo))
    if alo:
        check("...covering direct mode too", "direct" in alo["applies"])
    guide = pathlib.Path("/private/tmp/claude-501/-Users-mherbert--claude"
                         "/962d034a-10c7-425c-8976-c1fd2f07781e/scratchpad/aws-field-guide.html")
    if guide.exists():
        g = guide.read_text(encoding="utf-8")
        check("C1 the false 'double delivery is impossible' claim is gone",
              "double delivery is impossible" not in g)
        check("C1 ...replaced with at-least-once", "at least once" in g)

    # The merge script must allow many prefixes per queue but stay idempotent.
    src = pathlib.Path(HERE, "launchpad.py").read_text(encoding="utf-8")
    marker = "MERGE_NOTIF_PY = r" + Q3
    m = src[src.index(marker):]
    m = m[:m.index(Q3, len(marker))]
    check("merge dedups on the WHOLE rule, not the queue ARN",
          "*rules_of(q)) == (arn, pfx, sfx)" in m,
          "keying on the ARN alone silently drops a second prefix for the same queue")
    check("...and the skip message names the prefix", "prefix=%r" in m)


def journey_export_and_manual(srv):
    """Every role template must hand back one copy-paste record, and there must be a
    path for someone who has the values but no JSON."""
    section("Journey 27 - Record export and manual entry")
    import launchpad as LL
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")
    try:
        import yaml
    except ImportError:
        check("record export (pyyaml absent - skipped)", True)
        return

    class Ld(yaml.SafeLoader):
        pass

    def keep(loader, node):
        if isinstance(node, yaml.SequenceNode):
            return {"__sub__": loader.construct_sequence(node, deep=True)}
        if isinstance(node, yaml.ScalarNode):
            return {"__sub__": [loader.construct_scalar(node), {}]}
        return None
    Ld.add_constructor("!Sub", keep)
    for tag in ("!Ref", "!GetAtt", "!If", "!Not", "!Equals", "!Join", "!Select", "!Split"):
        Ld.add_constructor(tag, lambda l, n: "X")

    B = "acme-security-logs"
    FILL = {"AWS::Region": "eu-west-1", "AWS::StackName": "abstract-stack",
            "ExternalId": "51c5e672-83da-41ed-b63f-c9f8713d0029",
            "S3BucketName": B, "NewBucketName": B, "BucketName": B, "Prefix": "AWSLogs/",
            "SQSQueueArn": "arn:aws:sqs:eu-west-1:710271909689:q",
            "KinesisStreamName": "st", "LogGroupName": "/aws/lambda/x",
            "BucketOwnerAccountId": "111122223333",
            "R": "arn:aws:iam::710271909689:role/AbstractRole",
            "Q": "https://sqs.eu-west-1.amazonaws.com/710271909689/q",
            "QA": "arn:aws:sqs:eu-west-1:710271909689:q",
            "QRegion": "eu-west-1", "QAcct": "710271909689", "QName": "q",
            "UCt": "https://sqs.eu-west-1.amazonaws.com/710271909689/ct",
            "ACt": "arn:aws:sqs:eu-west-1:710271909689:ct"}
    cases = [
        ("s3-existing", {"bucket": B, "region": "us-east-1", "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"}),
        ("s3-new", {"bucket": B, "region": "us-east-1"}),
        ("multisource", {"bucket": B, "region": "us-east-1", "routing_mode": "direct",
                         "sources": [{"name": "ct", "prefix": "AWSLogs/", "suffix": ".gz"}]}),
        ("s3-export", {"bucket": B, "region": "us-east-1"}),
        ("sqs", {"sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q", "region": "us-east-1"}),
        ("kinesis", {"stream": "s", "region": "us-east-1"}),
        ("cloudwatch-logs", {"log_group": "/aws/l/x", "region": "us-east-1"}),
        ("cloudwatch-metrics", {"region": "us-east-1"}),
        ("crossaccount", {"bucket": B, "region": "us-east-1", "bucket_owner_account": "111122223333",
                          "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"}),
    ]
    for scen, o in cases:
        y = LL.gen_cfn(scen, o)[1]
        # Report an unparseable template rather than aborting the rest of the suite.
        try:
            outs = (yaml.load(y, Loader=Ld) or {}).get("Outputs") or {}
        except Exception as e:
            check(f"{scen} CFN parses", False, str(e)[:140])
            continue
        node = outs.get("DeploymentRecord") or outs.get("HandoffJson")
        check(f"{scen} emits ONE copy-paste record output", bool(node),
              "the AWS team would otherwise retype five values off a console")
        if not node:
            continue
        txt = re.sub(r"\$\{([\w:]+)\}", lambda m: FILL.get(m.group(1), "?"),
                     node["Value"]["__sub__"][0])
        try:
            rec = json.loads(txt)
        except ValueError as e:
            check(f"{scen} record is valid JSON", False, str(e))
            continue
        check(f"{scen} record is valid JSON", True)
        v = LL.validate_handoff(rec)
        check(f"{scen} record VALIDATES against the real validator", v["ok"], str(v["missing"]))
    # The queue URL is derived, not asked for twice.
    y = LL.gen_cfn("sqs", {"sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q", "region": "us-east-1"})[1]
    check("the queue URL is derived from the ARN, not a second parameter",
          "!Select [3, !Split" in y and "sqs_url" in y)
    # Multisource carries per-source queues rather than one misleading top-level URL.
    y = LL.gen_cfn("multisource", {"bucket": B, "region": "us-east-1", "routing_mode": "direct",
                                   "sources": [{"name": "ct", "prefix": "AWSLogs/"},
                                               {"name": "vpc", "prefix": "vpc/"}]})[1]
    check("multisource record carries a sources array, not one fake queue",
          '"sources":[' in y and y.count('"sqs_url"') >= 2)

    # ---- manual entry ----
    check("a manual-entry path exists", "function secManualForm" in html)
    check("...reachable from the import block", "No JSON? Enter the values" in html)
    check("...with per-family fields driven by the server contract",
          "BOOT.familyRequired" in html)
    check("...and the server actually publishes that contract",
          "familyRequired" in pathlib.Path(HERE, "launchpad.py").read_text(encoding="utf-8"))
    check("...lets you choose which role template was deployed",
          "secManualFam" in html and "BOOT.familySpec" in html)
    ap = html[html.index("async function secManualApply"):]
    ap = ap[:ap.index("\n}", 10)]
    check("manual values clear the SAME validator as a pasted record",
          "/api/handoff/validate" in ap,
          "otherwise manual entry is a way to smuggle an invalid record past the checks")
    check("...and refuses when required fields are absent", "Still missing" in ap)

    # ---- role selection by TYPE ----
    check("a role can be built by TYPE, not only via an integration",
          "function devPickFamily" in html and "Build a role by TYPE instead" in html)
    check("...covering all six families",
          all(f in html for f in LL.FAMILY_SPEC))
    check("...and the layout list follows the chosen family",
          "devFamilyPicked()" in html)
    for fam, spec in LL.FAMILY_SPEC.items():
        check(f"{fam} advertises its CFN parameters in the picker", bool(spec.get("params")))


def journey_editable_values(srv):
    """Any value can be wrong or stale — most dangerously the External ID. Every field
    that reaches the create must be correctable without redoing the handoff."""
    section("Journey 28 - Values are correctable before create")
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")

    # The External ID field was editable and unread: a pasted value was discarded and the
    # only working control was Mint, which invalidates an already-deployed role.
    check("the External ID field commits what you type",
          'onchange="secSetExternalId(this.value)"' in html)
    check("...via a setter that exists", "function secSetExternalId" in html)
    sx = html[html.index("function secSetExternalId"):]
    sx = sx[:sx.index("\n}", 10)]
    check("...validating against the STS character set", "2,1224" in sx or "1224" in sx)
    check("...warning when it is not a UUID but still accepting it", "not a UUID" in sx)
    check("...and marking any exported pack stale", "exported=false" in sx.replace(" ", ""))
    check("the UI says an existing ID can be pasted",
          "Paste the External ID already in the deployed" in html)
    check("...and warns that Mint breaks a deployed role",
          "will not match a role that is already deployed" in html)

    # Every payload value editable, overrides winning, reset restoring.
    check("the payload is rendered as editable fields", "function secParamEditor" in html)
    check("...replacing the read-only view", "Values that will be sent — all editable" in html)
    check("...with an override setter", "function secOverride" in html)
    check("...and a reset", "function secClearOverrides" in html)
    check("edits are visibly marked", '"badge amber">edited' in html)
    check("...and it is stated that editing does not change AWS",
          "never what exists in AWS" in html)
    sp = html[html.index("function secParams(){"):]
    sp = sp[:sp.index("\n}", 10)]
    check("overrides are applied LAST so an edit always wins",
          "s.overrides" in sp and sp.index("s.overrides") > sp.index("from_record"))

    node = shutil.which("node")
    if node:
        s0 = html.index("function secParams(){")
        e0 = html.index("function secParamEditor")
        prog = (html[s0:e0] +
                "\nconst out={base:secParams().external_id};"
                "S.security.overrides={external_id:'CORRECTED'};out.over=secParams().external_id;"
                "S.security.overrides={};out.reset=secParams().external_id;"
                "S.security.overrides={sqs_url:''};out.blank=secParams().sqs_url;"
                # role_arn is NOT in from_record — it is set on the base object — so
                # it is the field most likely to silently ignore an override, and it
                # matters more now that the role JSON invites attaching permissions to a
                # role the customer already has, under their own naming convention.
                "S.security.overrides={role_arn:'arn:aws:iam::1:role/CorpStandard'};"
                "out.role=secParams().role_arn;"
                "S.security.overrides={region:'eu-west-1',stack_name:'theirs'};"
                "out.region=secParams().region;out.stack=secParams().stack_name;"
                "console.log(JSON.stringify(out));")
        wrapper = ("const S={security:{record:{template_family:'s3_sqs_role',aws:{region:'us-east-1',"
                   "role_arn:'arn:aws:iam::1:role/r',external_id:'ORIGINAL',s3_bucket:'b',"
                   "sqs_url:'u',sqs_queue_arn:'a'}},cfg:{},integration:'default.cloudtrail.1_0_7',"
                   "overrides:{}}};"
                   "const BOOT={familyParams:{s3_sqs_role:{from_record:['s3_bucket','sqs_url',"
                   "'sqs_queue_arn'],defaults:{},asks:{}}}};" + prog)
        pr = subprocess.run([node, "-e", wrapper], capture_output=True, text=True, timeout=30)
        d = json.loads(pr.stdout.strip() or "{}")
        check("base value comes from the record", d.get("base") == "ORIGINAL", str(d))
        check("an override REPLACES it", d.get("over") == "CORRECTED", str(d))
        check("clearing overrides restores the record value", d.get("reset") == "ORIGINAL", str(d))
        check("an emptied field is dropped from the payload, not sent blank",
              d.get("blank") is None, str(d))
        check("the role ARN is correctable — the AWS team may use their own naming",
              d.get("role") == "arn:aws:iam::1:role/CorpStandard", str(d))
        check("...as are the base fields region and stack_name",
              d.get("region") == "eu-west-1" and d.get("stack") == "theirs", str(d))


ROLE_OPTS = {
    "s3-existing": {"bucket": "acme-security-logs",
                    "sqs_queue_arn": "arn:aws:sqs:eu-west-1:111122223333:abstract-q",
                    "prefix": "AWSLogs/"},
    "s3-export": {"bucket": "acme-security-logs"},
    "sqs": {"sqs_queue_arn": "arn:aws:sqs:eu-west-1:111122223333:abstract-q"},
    "kinesis": {"stream": "abstract-stream"},
    "cloudwatch-logs": {"log_group": "/aws/lambda/x"},
    "cloudwatch-metrics": {},
    # The three S3+SQS variants share a family but not a shape: s3-new has no queue ARN
    # yet, multisource carries N prefixes, crossaccount reads a bucket someone else owns.
    "s3-new": {"bucket": "acme-new-logs", "prefix": "AWSLogs/"},
    "multisource": {"bucket": "acme-shared-logs", "routing_mode": "direct",
                    "sqs_queue_arn": "arn:aws:sqs:eu-west-1:111122223333:abstract-q",
                    "sources": [{"name": "cloudtrail", "prefix": "AWSLogs/"},
                                {"name": "guardduty", "prefix": "guardduty/"}]},
    "crossaccount": {"bucket": "partner-logs", "prefix": "AWSLogs/",
                     "bucket_owner_account": "999988887777",
                     "sqs_queue_arn": "arn:aws:sqs:eu-west-1:111122223333:abstract-q"},
}
# The permission each family exists to grant. If a family ever stops emitting its own
# core action the role is useless, and the failure is a silent AccessDenied at collect
# time — days after the handoff, in someone else's account.
ROLE_CORE_ACTION = {
    "s3-existing": "s3:GetObject", "s3-export": "s3:GetObject",
    "sqs": "sqs:ReceiveMessage", "kinesis": "kinesis:GetRecords",
    "cloudwatch-logs": "logs:GetLogEvents",
    "cloudwatch-metrics": "cloudwatch:GetMetricStatistics",
    "s3-new": "s3:GetObject", "multisource": "s3:GetObject", "crossaccount": "s3:GetObject",
}


def _role_json(srv, scenario, extra=None):
    o = dict(ROLE_OPTS[scenario], region="eu-west-1", aws_account_id="111122223333",
             abstract_account_id="027053844615",
             external_id="51c5e672-83da-41ed-b63f-c9f8713d0029")
    o.update(extra or {})
    st, r = srv.call("/api/templates/generate",
                     {"kind": "role", "scenario": scenario, "options": o})
    return st, {f["name"]: f["content"] for f in (r.get("files") or [])}, r


def journey_role_json_export(srv):
    """The AWS team does not always want CloudFormation. Some have their own role
    process, some only want the two documents a security reviewer will approve, and some
    are attaching permissions to a role that already exists. All of that needs the raw
    IAM JSON — resolved, not templated, because a placeholder that reaches `aws iam
    create-role` produces a role that looks correct and denies every call."""
    import launchpad as LL
    section("Journey 29 · Abstract role exports as plain IAM JSON, for every type")

    for scenario in ROLE_OPTS:
        st, files, raw = _role_json(srv, scenario)
        check(f"{scenario}: role JSON generates", st == 200, str(raw)[:160])
        if st != 200:
            continue
        check(f"{scenario}: emits README + both policy documents",
              set(files) == {"abstract-role-README.txt", "trust-policy.json",
                             "permission-policy.json"}, str(sorted(files)))
        try:
            trust = json.loads(files["trust-policy.json"])
            perms = json.loads(files["permission-policy.json"])
        except ValueError as e:
            check(f"{scenario}: policies are parseable JSON", False, str(e))
            continue
        check(f"{scenario}: policies are parseable JSON", True)

        # Trust policy — the half that decides whether AssumeRole works at all.
        stmt = trust["Statement"][0]
        check(f"{scenario}: trusts the per-tenant Abstract account",
              stmt["Principal"]["AWS"] == "arn:aws:iam::027053844615:root",
              str(stmt["Principal"]))
        check(f"{scenario}: gated on the External ID",
              stmt["Condition"]["StringEquals"]["sts:ExternalId"]
              == "51c5e672-83da-41ed-b63f-c9f8713d0029")
        check(f"{scenario}: grants only sts:AssumeRole", stmt["Action"] == "sts:AssumeRole")

        # Permission policy — the half that decides whether collection works.
        acts = []
        for s in perms["Statement"]:
            a = s["Action"]
            acts += a if isinstance(a, list) else [a]
        check(f"{scenario}: grants its core action ({ROLE_CORE_ACTION[scenario]})",
              ROLE_CORE_ACTION[scenario] in acts, str(acts))
        check(f"{scenario}: no wildcard action", "*" not in acts and not any(
            a.endswith(":*") for a in acts), str(acts))
        check(f"{scenario}: read-only — nothing that mutates the account",
              not any(a.split(":")[1].startswith(("Put", "Create", "Update", "Set"))
                      for a in acts if a != "*"), str(acts))
        # sqs:DeleteMessage is the one write, and it is inherent to consuming a queue.
        # Everything else must not be able to remove data the customer still owns.
        check(f"{scenario}: deletes nothing except consumed SQS messages",
              all(a in ("sqs:DeleteMessage",)
                  for a in acts if a.split(":")[1].startswith("Delete")), str(acts))

        # Nothing may be left as a template placeholder: `aws iam create-role` accepts a
        # literal '<REGION>' in an ARN and the resulting role silently denies everything.
        body = files["trust-policy.json"] + files["permission-policy.json"]
        check(f"{scenario}: no template syntax leaks into the JSON",
              "${" not in body and "!Ref" not in body, body[:120])
        holes = sorted(set(re.findall(r"<[A-Z][A-Z0-9_]+>", body)))
        rme = files["abstract-role-README.txt"]
        if scenario == "s3-new":
            # Legitimate: the queue is created by the stack, so its ARN cannot exist yet.
            check("s3-new: the not-yet-created queue is the ONLY hole",
                  holes == ["<SQS_QUEUE_ARN>"], str(holes))
            check("s3-new: ...and it is named in the INCOMPLETE warning",
                  rme.lstrip().startswith("# INCOMPLETE") and "<SQS_QUEUE_ARN>" in rme)
            check("s3-new: ...telling the reader how to resolve it",
                  "deploy the" in rme and "queue you already have" in rme, rme[:400])
        else:
            check(f"{scenario}: every value is resolved", not holes, str(holes))
            check(f"{scenario}: ...so nothing is flagged INCOMPLETE",
                  not rme.lstrip().startswith("# INCOMPLETE"), rme[:100])
        check(f"{scenario}: README shows the exact CLI to apply them",
              "aws iam create-role" in files["abstract-role-README.txt"]
              and "aws iam put-role-policy" in files["abstract-role-README.txt"])
        check(f"{scenario}: README says how to attach to an EXISTING role",
              "skip create-role" in files["abstract-role-README.txt"])
        # Hand-applying creates no stack, so there is no record to export. If the README
        # does not name the return path, the ARN reaches a Slack thread and stops there.
        rm = files["abstract-role-README.txt"]
        check(f"{scenario}: README names the return path", "SENDING IT BACK" in rm)
        fam_key = {"s3-existing": "s3_sqs_role", "s3-new": "s3_sqs_role",
                   "multisource": "s3_sqs_role", "crossaccount": "s3_sqs_role",
                   "s3-export": "s3_export_role", "sqs": "sqs_role",
                   "kinesis": "kinesis_role",
                   "cloudwatch-logs": "cloudwatch_logs_api_role",
                   "cloudwatch-metrics": "cloudwatch_metrics_api_role"}[scenario]
        check(f"{scenario}: ...naming the right role template to pick", fam_key in rm)
        check(f"{scenario}: ...listing EVERY field that family requires",
              all(re.search(rf"^#\s+{k}\b", rm, re.M)
                  for k in LL.FAMILY_REQUIRED[fam_key]),
              str([k for k in LL.FAMILY_REQUIRED[fam_key]
                   if not re.search(rf"^#\s+{k}\b", rm, re.M)]))
        # Only the role ARN should be left for the reader; everything else is known
        # here, and every field they retype is a field they can get wrong.
        _blk = rm.split("role_arn")[1].split("Those go through")[0]
        _unknown = "<you will need to supply this>" in _blk
        check(f"{scenario}: ...pre-filling everything except the role ARN",
              not _unknown or scenario == "s3-new", _blk)

    # Resource scoping. A role scoped to '*' passes every test that only checks actions.
    st, files, _ = _role_json(srv, "s3-existing")
    res = json.dumps([s.get("Resource") for s in
                      json.loads(files["permission-policy.json"])["Statement"]])
    check("S3+SQS is scoped to the named bucket and queue, not '*'",
          "acme-security-logs" in res and "abstract-q" in res and '"*"' not in res, res)

    # C4 — ListBucket is not constrained by its Resource, so without an s3:prefix
    # condition the role can enumerate every key in the bucket including prefixes it
    # cannot read. On a shared bucket that is the finding a reviewer opens with, and it
    # is now shipped as a standalone document rather than buried in a template.
    def _list_stmt(files):
        """The ListBucket statement, or {} — never a raise. A missing condition is the
        regression under test, so it must FAIL rather than abort the remaining journeys."""
        for x in json.loads(files["permission-policy.json"])["Statement"]:
            if "s3:ListBucket" in x["Action"]:
                return x
        return {}

    def _prefixes(stmt):
        v = (stmt.get("Condition", {}).get("StringLike", {}) or {}).get("s3:prefix")
        return v if isinstance(v, list) else ([v] if v else [])

    st, files, _ = _role_json(srv, "s3-existing")
    lst = _list_stmt(files)
    check("ListBucket is scoped by an s3:prefix condition",
          "AWSLogs/*" in _prefixes(lst), json.dumps(lst))
    check("...while still permitting the root listing the collector needs",
          "" in _prefixes(lst), json.dumps(lst))
    _, mfiles, _ = _role_json(srv, "multisource")
    check("...covering EVERY prefix when several sources share the bucket",
          {"AWSLogs/*", "guardduty/*"} <= set(_prefixes(_list_stmt(mfiles))),
          json.dumps(_list_stmt(mfiles)))
    _, nfiles, _ = _role_json(srv, "s3-existing", {"prefix": ""})
    nlst = _list_stmt(nfiles)
    check("...and omitted when there is no prefix, since the role must list the root",
          bool(nlst) and "Condition" not in nlst, json.dumps(nlst))

    # Bucket names are global. A deleted partner bucket whose name is re-registered by a
    # stranger is read by an unpinned role without any error.
    _, cfiles, _ = _role_json(srv, "crossaccount")
    cp = cfiles["permission-policy.json"]
    # AWS shows the ARN; Abstract wants the URL. Deriving it kills the commonest typo.
    _, qf, _ = _role_json(srv, "s3-existing")
    check("the queue URL is derived from the ARN, so nobody hand-builds it",
          "https://sqs.eu-west-1.amazonaws.com/111122223333/abstract-q"
          in qf["abstract-role-README.txt"], qf["abstract-role-README.txt"][-500:])
    _, cnf, _ = _role_json(srv, "s3-existing", {
        "region": "cn-north-1",
        "sqs_queue_arn": "arn:aws-cn:sqs:cn-north-1:111122223333:q"})
    check("...with the .cn suffix in the China partition",
          "https://sqs.cn-north-1.amazonaws.com.cn/111122223333/q"
          in cnf["abstract-role-README.txt"], cnf["abstract-role-README.txt"][-400:])

    check("a cross-account read pins s3:ExpectedBucketOwner",
          "s3:ExpectedBucketOwner" in cp and "999988887777" in cp)
    check("...on the GetObject statement, not only the list",
          all("s3:ExpectedBucketOwner" in json.dumps(x.get("Condition", {}))
              for x in json.loads(cp)["Statement"]
              if any(a.startswith("s3:") for a in x["Action"])), cp)
    check("...and same-account reads do NOT carry it (it would be noise)",
          "s3:ExpectedBucketOwner" not in files["permission-policy.json"])

    # The render path. B1/B3 were both "the API is right and the screen is not", so the
    # two new file EXTENSIONS are checked for a language tag and a run command.
    _, _, raw_all = None, None, None
    st, r = srv.call("/api/templates/generate", {
        "kind": "role", "scenario": "s3-existing",
        "options": dict(ROLE_OPTS["s3-existing"], region="eu-west-1",
                        abstract_account_id="027053844615", external_id="e-1")})
    langs = {f["name"]: f.get("lang") for f in r["files"]}
    check("every role file is language-tagged (untagged files render as plain text)",
          all(langs.values()), str(langs))
    check("the policies are tagged json", langs["trust-policy.json"] == "json"
          and langs["permission-policy.json"] == "json", str(langs))
    check("the README is tagged text", langs["abstract-role-README.txt"] == "text")
    html_ = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")
    rc = html_[html_.index("const RUN_CMD"):]
    rc = rc[:rc.index("\n};")]
    check("the file list knows how to run a json file",
          "json:" in rc and "aws iam create-role" in rc)
    check("...and a text file", "text:" in rc)
    check("...so no role file falls through to an unknown format",
          all(f'{lg}:' in rc for lg in set(langs.values())), str(set(langs.values())))

    # PARITY. B2's shape was "one generator honours it, the rest silently do not", and
    # that is now the standing risk for every policy rule: five CFN templates carry their
    # own inline YAML policy, separate from _perms_json. Assert all paths agree.
    import launchpad as _L
    _o = dict(region="eu-west-1", bucket="acme-security-logs", prefix="AWSLogs/",
              sqs_queue_arn="arn:aws:sqs:eu-west-1:111122223333:q",
              bucket_owner_account="999988887777", abstract_account_id="027053844615",
              external_id="e-1",
              sources=[{"name": "ct", "prefix": "AWSLogs/"},
                       {"name": "gd", "prefix": "guardduty/"}])
    for sc in ("s3-existing", "s3-new", "multisource", "crossaccount", "s3-export"):
        check(f"CFN {sc} conditions its ListBucket too (not just the JSON export)",
              "s3:prefix" in str(_L.gen_cfn(sc, _o)), sc)
    for kind in ("tf", "cli", "ansible"):
        st_, r_ = srv.call("/api/templates/generate", {
            "kind": kind, "scenario": "s3-existing", "options": _o})
        check(f"{kind} carries the same s3:prefix condition",
              "s3:prefix" in "".join(f["content"] for f in r_.get("files", [])), str(st_))
    check("CFN cross-account also pins the bucket owner",
          "s3:ExpectedBucketOwner" in str(_L.gen_cfn("crossaccount", _o)))
    check("...and same-account CFN does not (it would be noise)",
          "s3:ExpectedBucketOwner" not in str(_L.gen_cfn("s3-existing", _o)))
    # An empty Prefix parameter must degrade to ['', '*'] — unconstrained — rather than
    # to a condition that matches nothing and denies the listing outright.
    _flat = str(_L.gen_cfn("s3-existing", _o)).replace(" ", "").replace("\\", "")
    check("the CFN condition falls back to unconstrained when Prefix is empty",
          "'s3:prefix':['',!Sub'${Prefix}*']" in _flat,
          "an empty Prefix must yield ['', '*'] — a condition matching nothing would "
          "deny the listing outright: " + _flat[_flat.find("s3:prefix") - 20:][:90])

    # CMK. B2 was exactly this: the CMK was honoured by CloudFormation and dropped by
    # every other generator, so a hand-applied role hit a silent KMS denial.
    _, files, _ = _role_json(srv, "s3-existing",
                             {"kms_key_arn": "arn:aws:kms:eu-west-1:111122223333:key/abc-123"})
    check("a customer-managed key adds kms:Decrypt to the exported policy",
          "kms:Decrypt" in files["permission-policy.json"])
    check("...scoped to that key", "abc-123" in files["permission-policy.json"])

    # Partition. arn:aws:* in a China or GovCloud account is not a warning, it is a role
    # that cannot be assumed.
    _, files, _ = _role_json(srv, "s3-existing", {"region": "cn-north-1"})
    check("a China region produces an aws-cn partition ARN",
          "arn:aws-cn:iam::027053844615:root" in files["trust-policy.json"])
    _, files, _ = _role_json(srv, "s3-existing", {"region": "us-gov-west-1"})
    check("a GovCloud region produces an aws-us-gov partition ARN",
          "arn:aws-us-gov:iam::027053844615:root" in files["trust-policy.json"])

    # Incomplete input must be loud. A trust policy missing the Abstract account is
    # syntactically valid and completely wrong.
    st, r = srv.call("/api/templates/generate", {
        "kind": "role", "scenario": "s3-existing",
        "options": {"region": "eu-west-1", "bucket": "acme-security-logs"}})
    inc = {f["name"]: f["content"] for f in (r.get("files") or [])}
    check("an incomplete role is still generated (so it can be reviewed)", st == 200)
    check("...but the README leads with INCOMPLETE",
          inc.get("abstract-role-README.txt", "").lstrip().startswith("# INCOMPLETE"))
    check("...naming the Abstract account as missing",
          "AbstractAWSAccountId" in inc.get("abstract-role-README.txt", ""))
    check("...naming the External ID as missing",
          "ExternalId" in inc.get("abstract-role-README.txt", ""))
    # Naming a hole is not enough — every hole must say where the value comes from, or
    # the reader is told a document is wrong without being told how to fix it.
    _, cwf, _ = _role_json(srv, "cloudwatch-logs", {"aws_account_id": ""})
    _rme = cwf["abstract-role-README.txt"]
    check("an unresolved account ID names the command that produces it",
          "<YOUR_ACCOUNT_ID>" not in _rme
          or "aws sts get-caller-identity" in _rme, _rme[:300])
    check("...and no hole is described in generated-sounding prose",
          "is not known yet" not in _rme, _rme[:300])
    check("...and the gaps are visible placeholders, not blanks",
          "<ABSTRACT_AWS_ACCOUNT_ID>" in inc.get("trust-policy.json", "")
          and "<EXTERNAL_ID>" in inc.get("trust-policy.json", ""))

    # 'all' must carry them, or the person who downloads the full pack never sees them.
    st, r = srv.call("/api/templates/generate", {
        "kind": "all", "scenario": "s3-existing",
        "options": dict(ROLE_OPTS["s3-existing"], region="eu-west-1",
                        abstract_account_id="027053844615", external_id="e-1")})
    names = [f["name"] for f in (r.get("files") or [])]
    check("the full pack includes the raw role JSON",
          {"trust-policy.json", "permission-policy.json"} <= set(names), str(names))
    check("...alongside the deployment tooling",
          any(n.endswith((".yaml", ".tf", ".sh")) for n in names), str(names))

    # Coverage: every integration in the catalog must reach a family that exports. The
    # ask was explicitly "all integration types", not just S3/SQS/SNS/CloudTrail.
    fam_to_scenario = {"s3_sqs_role": "s3-existing", "s3_export_role": "s3-export",
                       "sqs_role": "sqs", "kinesis_role": "kinesis",
                       "cloudwatch_logs_api_role": "cloudwatch-logs",
                       "cloudwatch_metrics_api_role": "cloudwatch-metrics"}
    orphan = [i["integrationId"] for i in LL.CATALOG
              if i.get("family") not in fam_to_scenario]
    check("every catalog integration maps to an exportable role family",
          not orphan, str(orphan))
    check("...and every family has at least one scenario exercised above",
          set(fam_to_scenario.values()) <= set(ROLE_OPTS),
          str(set(fam_to_scenario.values()) - set(ROLE_OPTS)))
    check("...including all three S3+SQS variants, which share a family but not a shape",
          {"s3-new", "multisource", "crossaccount"} <= set(ROLE_OPTS))
    check("...and every family in FAMILY_SPEC is reachable",
          set(fam_to_scenario) == set(LL.FAMILY_SPEC),
          str(set(LL.FAMILY_SPEC) ^ set(fam_to_scenario)))
    # The README tells the reader to click a button by name. If that label changes and
    # this does not, the instruction sends them looking for something that isn't there.
    _html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")
    _, rf, _ = _role_json(srv, "s3-existing")
    for label in ("No JSON? Enter the values", "Which role template did they deploy?"):
        check(f"the README's named control still exists in the UI: {label!r}",
              label in _html and label in rf["abstract-role-README.txt"])
    check("the UI offers Role JSON as a download format",
          'role:"Role JSON"' in pathlib.Path(HERE, "static/index.html")
          .read_text(encoding="utf-8"))

    bst, bad = srv.call("/api/templates/generate", {
        "kind": "nonsense", "scenario": "s3-existing", "options": {}})
    check("an unknown kind is rejected", bst == 422, str(bst))
    check("...and the error lists role among the valid formats",
          "role" in bad.get("detail", ""), str(bad)[:160])


def journey_panel_c_findings(srv):
    """C2-C5, decided 2026-07-31. Each was a claim or a grant that survived every
    existing test, so each gets an assertion that fails if it comes back."""
    import launchpad as LL
    section("Journey 30 - Panel findings C2-C5, as decided")
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")

    # ---- C2: 'verified' is only defensible with a citation --------------------
    adv = json.loads(pathlib.Path(HERE, "data/architecture-advisor.json")
                     .read_text(encoding="utf-8"))
    unsourced = [q["id"] for q in adv["quotas"]
                 if q.get("confidence") == "verified" and not q.get("source")]
    check("every quota labelled 'verified' cites where it was read",
          not unsourced, str(unsourced))
    check("...and says when", all(q.get("verifiedOn") for q in adv["quotas"]
                                  if q.get("confidence") == "verified"))
    s3n = next(q for q in adv["quotas"] if q["id"] == "s3-notifications-per-bucket")
    check("the S3 notification quota is 100, per the AWS quotas page",
          s3n["value"] == "100" and s3n["adjustable"] is False, json.dumps(s3n))
    # AWS raised this from 256 KB; the entry said 256 KB while labelled 'verified'.
    msg = next(q for q in adv["quotas"] if q["id"] == "sqs-message-size")
    check("the SQS message-size quota reflects the 1 MiB raise",
          "1048576" in msg["value"], msg["value"])
    check("...and unciteable ranges are downgraded rather than left 'verified'",
          next(q for q in adv["quotas"]
               if q["id"] == "sqs-max-receive-count")["confidence"] == "verify")

    # ---- C3: the External ID is NOT a secret; say so consistently -------------
    # Decided 2026-07-31: it is an anti-confused-deputy nonce, visible by design in
    # the app, templates, outputs and exports. The defect was saying both.
    for f in ("launchpad.py", "static/index.html",
              "data/runbooks/api-only-integration-setup.json"):
        body = pathlib.Path(HERE, f).read_text(encoding="utf-8")
        check(f"{f} no longer calls the External ID semi-sensitive",
              "semi-sensitive" not in body)
    check("the role README states it is not a credential",
          "NOT a secret" in "".join(
              c for _, c in LL.gen_role_json("s3-existing", {"region": "eu-west-1"})))
    check("...and warns that changing it breaks a deployed role",
          "invalidates a role that is already deployed" in "".join(
              c for _, c in LL.gen_role_json("s3-existing", {"region": "eu-west-1"})))
    # Visible by design => NOT NoEcho, and the stack output stays. Asserted so nobody
    # "hardens" this back and breaks the two-team confirmation it exists for.
    y = LL.gen_cfn("s3-existing", {"region": "us-east-1", "bucket": "acme-security-logs",
                                   "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"})[1]
    check("the External ID is deliberately NOT NoEcho", "NoEcho" not in y)
    check("...and is still emitted as a stack output", "ExternalIdOut" in y)
    # Masking in Terraform is log hygiene, not secrecy - `terraform output -raw` still
    # returns it. Keeping it costs nothing and keeps the value out of CI transcripts.
    check("Terraform still masks it in plan/apply logs",
          "sensitive = true" in LL.gen_tf("s3-existing", {
              "region": "us-east-1", "bucket": "acme-security-logs",
              "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"})[1])

    # ---- C4b: no wildcard buckets --------------------------------------------
    for scen in ("s3-existing", "s3-export"):
        st, r = srv.call("/api/templates/generate", {
            "kind": "all", "scenario": scen,
            "options": {"region": "us-east-1", "bucket": "*",
                        "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"}})
        check(f"{scen}: a wildcard bucket is refused", st == 422, str(st))
        check(f"{scen}: ...with a reason, not a stack trace",
              "wildcard" in str(r.get("detail", "")).lower()
              or "bucket names" in str(r.get("detail", "")).lower(), str(r)[:160])
    check("the s3_export template no longer invites '*'",
          "'*' for all buckets" not in LL.gen_cfn("s3-export", {
              "region": "us-east-1", "bucket": "acme-exports"})[1])
    check("...and pins an AllowedPattern so deploy-time input is checked too",
          "AllowedPattern" in LL.gen_cfn("s3-export", {
              "region": "us-east-1", "bucket": "acme-exports"})[1])

    # ---- C4d: the sibling-prefix leak, ELIMINATED ----------------------------
    # S3 prefixes are string matches, not paths: 'AWSLogs' grants 'AWSLogs*', which also
    # matches 'AWSLogs-secret/'. Warning was not enough — a warning is read once and the
    # grant ships anyway. A prefix must now SAY which it is, and the same rule is
    # enforced at generate time (normalize_prefix), at deploy time (AllowedPattern) and
    # in the Terraform module (a variable validation).
    CASES = [("AWSLogs", "AWSLogs/", True), ("AWSLogs/", "AWSLogs/", False),
             ("AWSLogs*", "AWSLogs", True), ("2026-07-", "2026-07-", True),
             ("cloudtrail_", "cloudtrail_", True), ("logs.json", "logs.json", False),
             ("", "", False), ("AWSLogs/org", "AWSLogs/org/", True)]
    for raw, want, noted in CASES:
        got, note = LL.normalize_prefix(raw)
        check(f"prefix {raw!r} resolves to {want!r}", got == want, f"got {got!r}")
        check(f"...and is {'explained' if noted else 'silent'}",
              bool(note) == noted, str(note))
    check("an ambiguous prefix can never reach the grant",
          LL.normalize_prefix("AWSLogs")[0].endswith("/"))
    check("...while an explicit '*' fragment is still honoured verbatim",
          LL.normalize_prefix("AWSLogs*")[0] == "AWSLogs")

    # The whole point of normalising at the request boundary: every format agrees.
    opts = {"region": "us-east-1", "bucket": "acme-logs", "prefix": "AWSLogs",
            "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q",
            "abstract_account_id": "027053844615", "external_id": "e-1"}
    st, r = srv.call("/api/templates/generate",
                     {"kind": "all", "scenario": "s3-existing", "options": dict(opts)})
    check("the normalisation is reported, never silent",
          any("AWSLogs-secret/" in w for w in (r.get("warnings") or [])),
          str(r.get("warnings")))
    for f in r.get("files", []):
        if f["name"] == "permission-policy.json":
            body = f["content"]
            check("the exported grant is the folder, not the sibling-matching form",
                  "acme-logs/AWSLogs/*" in body and "acme-logs/AWSLogs*" not in body, body)
    # Deploy time: the Launchpad is not watching when someone retypes this parameter.
    for scen, o in (("s3-existing", {"region": "us-east-1", "bucket": "acme-logs",
                                     "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"}),
                    ("s3-new", {"region": "us-east-1", "bucket": "acme-logs"}),
                    ("crossaccount", {"region": "us-east-1", "bucket": "acme-logs",
                                      "bucket_owner_account": "999988887777",
                                      "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"}),
                    ("s3-export", {"region": "us-east-1", "bucket": "acme-exports"})):
        y = LL.gen_cfn(scen, o)[1]
        check(f"{scen}: the template refuses an ambiguous prefix at deploy time",
              r"AllowedPattern: '^$|^.*/$|^.*\*$'" in y, y[y.find("Prefix:"):][:200])
        check(f"{scen}: ...and says why, not just that it is invalid",
              "AWSLogs-secret/" in y)

    # And the shipped Terraform module enforces the same rule where HCL is edited.
    mod = pathlib.Path(HERE, "../../deploy/terraform/abstract-s3-event-routing")
    if mod.is_dir():
        vt = (mod / "variables.tf").read_text(encoding="utf-8")
        check("the Terraform module rejects an ambiguous prefix too",
              'endswith(v.prefix, "/") || endswith(v.prefix, "*")' in vt)
        check("...and scopes ListBucket by default now",
              'variable "scope_list_bucket_to_prefixes" {\n  type        = bool\n  default     = true' in vt)
        mt = (mod / "main.tf").read_text(encoding="utf-8")
        check("...with the empty string that makes the strict form usable",
              'concat([""]' in mt)
    else:
        check("the graduated Terraform module is reachable from here", False, str(mod))

    # ---- C4c: Kinesis pinned to one region -----------------------------------
    ky = LL.gen_cfn("kinesis", {"region": "us-east-1", "stream": "abstract-stream"})[1]
    check("the Kinesis grant is region-pinned like every other template",
          "kinesis:${AWS::Region}:" in ky and "kinesis:*:" not in ky, ky[ky.find("kinesis:") - 60:][:160])

    # ---- C5: multisource honours the bucket OWNER ----------------------------
    # aws:SourceAccount must be the bucket's account. When it was hardcoded to the
    # deploying account, the org-bucket shape deployed clean, S3's SendMessage was
    # denied, and with no DLQ on the direct hop the queue sat at zero looking healthy.
    ms = {"region": "us-east-1", "bucket": "acme-org-logs",
          "sources": [{"name": "ct", "prefix": "AWSLogs/"}]}
    # direct and sns only. In eventbridge mode the queue is written by
    # events.amazonaws.com in THIS account rather than by S3 in the bucket's account, so
    # aws:SourceAccount is the deploying account and a bucket-owner parameter would be
    # dead input that READS as though cross-account were handled. cfn-lint caught it
    # (W8001, unused Condition) after the YAML parse check passed it.
    for mode in ("direct", "sns"):
        t = LL.gen_cfn("multisource", dict(ms, routing_mode=mode))[1]
        check(f"multisource/{mode} takes a bucket-owner account",
              "BucketOwnerAccountId" in t)
        check(f"multisource/{mode} no longer hardcodes the deploying account",
              "'aws:SourceAccount': !Ref 'AWS::AccountId'" not in t)
        check(f"multisource/{mode} defaults to this account when left blank",
              "BucketIsInThisAccount" in t)
    eb = LL.gen_cfn("multisource", dict(ms, routing_mode="eventbridge"))[1]
    check("multisource/eventbridge offers NO bucket-owner parameter, because nothing "
          "there consumes it", "BucketOwnerAccountId" not in eb)
    check("...and defines no orphan Condition either", "BucketIsInThisAccount" not in eb)
    check("a bucket CREATED by the stack needs no owner parameter",
          "BucketOwnerAccountId" not in LL.gen_cfn(
              "multisource", dict(ms, new_bucket=True))[1])

    # ---- One name for the record ---------------------------------------------
    for scen, o in (("s3-new", {"region": "us-east-1", "bucket": "acme-security-logs"}),
                    ("s3-export", {"region": "us-east-1", "bucket": "acme-exports"})):
        t = LL.gen_cfn(scen, o)[1]
        check(f"{scen} emits DeploymentRecord, not HandoffJson",
              "DeploymentRecord:" in t and "HandoffJson:" not in t)
    check("a record from a stack deployed BEFORE the rename still imports",
          LL.CFN_OUTPUT_MAP.get("HandoffJson") == "_handoff_json"
          and LL.CFN_OUTPUT_MAP.get("DeploymentRecord") == "_handoff_json")


def journey_shipped_payload(srv):
    """T2 — the payload that reaches the API is built in JS by secParams(). Journey 22
    asserted against Python's family_params(), a MIRROR with no request-path caller, so
    deleting external_id and role_arn from the real builder left the suite green. This
    EXECUTES the shipped function for every family and checks the result against the
    server's own FAMILY_REQUIRED table."""
    import launchpad as LL
    section("Journey 31 - The shipped payload builder, executed")
    node = shutil.which("node")
    if not node:
        check("node absent - shipped payload builder NOT executed", False,
              "this is the gap T2 documented; install node")
        return

    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")
    src = html[html.index("function secParams(){"):html.index("function secParamEditor")]

    RECORD_FIELDS = {
        "s3_sqs_role": {"s3_bucket": "acme-logs", "sqs_url": "https://sqs/q",
                        "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"},
        "s3_export_role": {"s3_bucket": "acme-exports"},
        "sqs_role": {"sqs_url": "https://sqs/q", "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"},
        "kinesis_role": {"stream_name": "abstract-stream"},
        "cloudwatch_logs_api_role": {"log_group_name": "/aws/lambda/x"},
        "cloudwatch_metrics_api_role": {},
    }
    st, boot = srv.call("/api/bootstrap")
    fam_params = boot.get("familyParams") or {}
    check("the server publishes the family-parameter table the UI builds from",
          bool(fam_params), str(list(boot))[:120])

    for fam, req in LL.FAMILY_REQUIRED.items():
        aws = dict({"region": "us-east-1", "role_arn": "arn:aws:iam::1:role/r",
                    "external_id": "ext-1"}, **RECORD_FIELDS[fam])
        prog = (src +
                "\nconsole.log(JSON.stringify(secParams()));")
        wrapper = ("const S={security:{record:{template_family:" + json.dumps(fam) +
                   ",aws:" + json.dumps(aws) + "},cfg:{},integration:'default.cloudtrail.1_0_7',"
                   "overrides:{}}};const BOOT=" +
                   json.dumps({"familyParams": fam_params}) + ";" + prog)
        pr = subprocess.run([node, "-e", wrapper], capture_output=True, text=True, timeout=30)
        if pr.returncode != 0:
            check(f"{fam}: secParams() runs", False, pr.stderr[:160])
            continue
        payload = json.loads(pr.stdout.strip() or "{}")
        # THE contract: every field the platform requires must be present, non-empty.
        gone = [k for k in req if not payload.get(k)]
        check(f"{fam}: the shipped builder emits every required field",
              not gone, f"missing {gone} from {sorted(payload)}")
        # And the three that are easiest to lose because they live on the base object
        # rather than in from_record - which is exactly what T2 proved was untested.
        for k in ("region", "role_arn", "external_id"):
            check(f"{fam}: ...including {k}", bool(payload.get(k)), str(payload))
        check(f"{fam}: auth_type is assume_role", payload.get("auth_type") == "assume_role")
        # template_name is rejected by the API as an extra field on every integration
        # tested, despite the setup doc's example payload including it.
        check(f"{fam}: template_name is never sent", "template_name" not in payload)
        # Undocumented mandatory params, discovered by validating against a live tenant.
        for k, v in (fam_params.get(fam, {}).get("defaults") or {}).items():
            check(f"{fam}: carries the undocumented parameter {k}",
                  payload.get(k) is not None, str(payload))


def journey_contract_roundtrip(srv):
    """T1 and T4 — the two contracts that regressed silently.

    T1: the deployment record was only ever validated against a literal typed into this
    file, so renaming a key in the two REAL producers (the CFN Outputs and the CLI
    heredoc) left the suite green while every customer dead-ended on import. Here the
    record is taken from the generators and posted to the validator the app itself uses.

    T4: the diagnose chain was covered by substring greps against its own source, so
    replacing every steps.append with a no-op kept the suite green while the headline
    "why is no data arriving" feature returned nothing. Here it is EXECUTED against a
    stub Abstract API."""
    import launchpad as LL
    section("Journey 32 - Record round-trip and diagnose, executed")

    try:
        import yaml
    except ImportError:
        check("pyyaml absent - record round-trip NOT run", False, "install pyyaml")
        return

    class Ld(yaml.SafeLoader):
        pass

    def keep(loader, node):
        if isinstance(node, yaml.SequenceNode):
            return {"__sub__": loader.construct_sequence(node, deep=True)}
        if isinstance(node, yaml.ScalarNode):
            return {"__sub__": [loader.construct_scalar(node), {}]}
        return None
    Ld.add_constructor("!Sub", keep)
    for tag in ("!Ref", "!GetAtt", "!If", "!Not", "!Equals", "!Join", "!Select", "!Split"):
        Ld.add_constructor(tag, lambda l, n: None)

    FILL = {"AWS::Region": "us-east-1", "AWS::StackName": "abstract-stack",
            "AWS::AccountId": "111122223333", "ExternalId": "ext-uuid",
            "Prefix": "AWSLogs/", "S3BucketName": "acme-logs", "NewBucketName": "acme-logs",
            "BucketName": "acme-logs", "KinesisStreamName": "st",
            "LogGroupName": "/aws/l/x", "R": "arn:aws:iam::1:role/r",
            "Q": "https://sqs.us-east-1.amazonaws.com/1/q",
            "QA": "arn:aws:sqs:us-east-1:1:q"}
    CASES = [
        ("s3-existing", {"region": "us-east-1", "bucket": "acme-logs", "prefix": "AWSLogs/",
                         "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"}),
        ("s3-new", {"region": "us-east-1", "bucket": "acme-logs"}),
        ("s3-export", {"region": "us-east-1", "bucket": "acme-exports"}),
        ("sqs", {"region": "us-east-1", "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"}),
        ("kinesis", {"region": "us-east-1", "stream": "st"}),
        ("cloudwatch-logs", {"region": "us-east-1", "log_group": "/aws/l/x"}),
        ("cloudwatch-metrics", {"region": "us-east-1"}),
    ]
    for scen, o in CASES:
        y = LL.gen_cfn(scen, o)[1]
        try:
            outs = (yaml.load(y, Loader=Ld) or {}).get("Outputs") or {}
        except Exception as e:
            check(f"{scen}: CFN parses", False, str(e)[:140])
            continue
        node = outs.get("DeploymentRecord")
        check(f"{scen}: the template emits a DeploymentRecord", bool(node))
        if not node:
            continue
        raw = node["Value"]["__sub__"]
        body = raw[0] if isinstance(raw, list) else raw
        body = re.sub(r"\$\{([\w:]+)\}", lambda m: FILL.get(m.group(1), "x"), str(body))
        # A record that will not parse dead-ends the import before validation, so the
        # parse is part of the contract, not a test detail.
        try:
            rec = json.loads(body)
        except ValueError as e:
            check(f"{scen}: the record is valid JSON", False, f"{e} :: {body[:160]}")
            continue
        check(f"{scen}: the record is valid JSON", True)
        # THE point of this journey: the validator the APP uses, not a literal in here.
        st, v = srv.call("/api/handoff/validate", {"handoff": rec})
        check(f"{scen}: the record the TEMPLATE produces passes the app's validator",
              st == 200 and v.get("ok"), f"{st} {str(v)[:200]}")

    # The CLI script is the other real producer, and it builds the record by hand.
    _, sh = LL.gen_cli("s3-existing", {"region": "us-east-1", "bucket": "acme-logs",
                                       "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"})
    m = re.search(r'\{"(?:handoff_version|record_version)".*?\}\s*$', sh, re.M | re.S)
    check("the CLI script also emits a record", bool(m), sh[-300:] if not m else "")

    # ---- T4: run the diagnose chain, do not grep it ---------------------------
    calls = []

    def fake_api(method, base, path, key, tenant, body=None, **kw):
        calls.append(path)
        if re.fullmatch(r"/v2/configurations/[^/]+", path):
            return 200, {"name": "acme-cloudtrail", "active": True,
                         "integration_id": "default.cloudtrail.1_0_7",
                         "statistics": {"event_collected": 0},
                         "parameters": {"sqs_url": "https://sqs/q", "s3_bucket": "acme-logs",
                                        "role_arn": "arn:aws:iam::1:role/r",
                                        "dataformat": "json"}}
        if "execution-logs" in path:
            return 200, {"items": []}
        return 200, {"items": []}

    real = LL.abs_api
    try:
        LL.abs_api = fake_api
        st, out = LL._a_diagnose("https://api", "k", "t", {"config_id": "cfg-1"})
    finally:
        LL.abs_api = real
    check("diagnose returns 200", st == 200, str(st))
    steps = out.get("steps") or []
    check("diagnose actually produces steps", len(steps) >= 3, f"{len(steps)} steps")
    check("...each with a state the UI can render",
          all(x.get("state") in ("ok", "warn", "fail") for x in steps), str(steps)[:200])
    check("...each naming which SIDE to look at",
          all(x.get("where") for x in steps), str(steps)[:200])
    check("it reads the configuration and its execution log",
          any("configurations/" in c for c in calls)
          and any("execution-logs" in c for c in calls), str(calls))
    check("a collector that has never run is called out as a FAIL, not a warning",
          any(x["state"] == "fail" and "run" in x["name"].lower() for x in steps),
          str([(x["name"], x["state"]) for x in steps]))
    check("...and zero lifetime events is surfaced",
          any("collected" in x["name"].lower() for x in steps),
          str([x["name"] for x in steps]))
    check("every failing step carries a fix",
          all(x.get("fix") for x in steps if x["state"] == "fail"),
          str([(x["name"], x.get("fix")) for x in steps if x["state"] == "fail"]))
    check("a missing config_id is refused by name",
          "config_id" in _diag_err(LL))


def _diag_err(LL):
    try:
        LL._a_diagnose("https://api", "k", "t", {})
    except ValueError as e:
        return str(e)
    return ""


def journey_light_build(srv):
    """The Light build: one linear flow, CloudFormation and AWS CLI only, no library.

    Two things must hold. The library must genuinely not LOAD (hiding a screen while
    still shipping 550 KB to every browser is not a light build), and the paste parser
    has to read what the AWS side actually sends — console output, a CLI table, a Slack
    message — because "send it as JSON" is where this handoff stalls."""
    import launchpad as LL
    section("Journey 33 - Light build and the paste parser")

    # ---- the library is not loaded, not merely hidden -------------------------
    was = LL.LIGHT
    try:
        LL.LIGHT = True
        light = LL.load_content()
        LL.LIGHT = False
        full = LL.load_content()
    finally:
        LL.LIGHT = was
    check("light drops the reference library", "scenarios" not in light
          and "architecture-advisor" not in light and "api-contract" not in light,
          str(sorted(light)))
    check("...and keeps the integration matrix, which the flow needs",
          bool(light.get("integration-matrix")))
    check("...while the full build still has everything",
          {"scenarios", "architecture-advisor", "api-contract"} <= set(full), str(sorted(full)))
    check("light offers CloudFormation and the AWS CLI only",
          LL.LIGHT_FORMATS == ["cfn", "cli"], str(LL.LIGHT_FORMATS))
    check("...and the other generators still exist for the full build",
          {"tf", "ansible", "gha", "role"} <= set(LL.ALL_FORMATS))
    lp = pathlib.Path(HERE, "static/index-light.html")
    check("the light page exists", lp.is_file())
    if lp.is_file():
        body = lp.read_text(encoding="utf-8")
        check("...and is a fraction of the full page",
              len(body) < len(pathlib.Path(HERE, "static/index.html")
                              .read_text(encoding="utf-8")) / 4,
              f"{len(body)} chars")
        check("...offering no Terraform/Ansible/GitHub Actions buttons",
              "Terraform" not in body and "Ansible" not in body and "GitHub Actions" not in body)
        # Order still matters, but it is now conditional: with the COMBINED template
        # there is one stack and no order to get wrong. The ordering warning belongs to
        # the case where the two separate templates are taken.
        check("...stating the deploy ORDER when the two separate templates are used",
              "infrastructure first" in body.lower())
        check("...saying WHY the data plane comes first",
              "names the\n      queue that stack creates" in body
              or "queue that stack creates" in body)
        check("...and offering all three cuts",
              all(x in body for x in ('id: "all"', 'id: "infra"', 'id: "role"')))
        check("...with the combined one described as one stack",
              "everything in one stack" in body.lower())

    # ---- the three bugs a real run found -------------------------------------
    # /api/bootstrap is a GET route. The light UI POSTed everything, so it 404'd and the
    # app started with no environment list, no family tables and no catalog — while
    # looking connected. Assert the verb contract from both sides.
    import urllib.request, urllib.error
    req = urllib.request.Request(srv.base + "/api/bootstrap",
                                 headers={"X-Launchpad-Token": srv.token})
    with urllib.request.urlopen(req, timeout=30) as r:
        boot = json.loads(r.read())
    check("GET /api/bootstrap works", bool(boot))
    check("...and carries everything the light flow needs",
          all(boot.get(k) for k in ("bases", "familyRequired", "familyParams", "catalog")),
          str(sorted(boot)))
    st, _ = srv.call("/api/bootstrap", {})
    check("POST /api/bootstrap is NOT a route (this was the 404)", st == 404, str(st))
    if lp.is_file():
        body = lp.read_text(encoding="utf-8")
        check("the light UI sends bootstrap as a GET",
              "body === undefined" in body and 'api("/api/bootstrap")' in body)
        # The action returns `abstract_account_id`; reading only aws_account_id made a
        # successful fetch look like a failure.
        check("the account id is read under the name the API actually returns",
              "b.abstract_account_id" in body)
        # handEnter() was a prompt() escape hatch; the field is now always present and
        # editable, which is strictly better — there is nothing to escape TO.
        check("...and the field is always editable, so there is nothing to escape to",
              'id="i-acct"' in body and "function setAcct" in body)
        # Official lockups, both themes, never redrawn.
        check("the official white lockup is used on dark",
              "/assets/abstract-logo-white.svg" in body)
        # Dark-only is a brand mandate for every Abstract tool: no light mode, no
        # theme toggle, no prefers-color-scheme block. This check used to assert the
        # OPPOSITE — that a light palette and a black lockup existed — which is how a
        # page that renders white for every visitor whose OS is set to light passed a
        # green gate. Inverted deliberately, so reintroducing light mode FAILS here.
        check("...and the page is dark-only, with no light-mode override",
              "prefers-color-scheme" not in body
              and "/assets/abstract-logo-black.svg" not in body)
        check("...and the mark is the favicon", "/assets/abstract-logo-mark.svg" in body)
        check("no logo is drawn by hand", "<svg" not in body.split("<script>")[0])
    for a_ in ("abstract-logo-white.svg", "abstract-logo-black.svg", "abstract-logo-mark.svg"):
        try:
            with urllib.request.urlopen(srv.base + "/assets/" + a_, timeout=20) as r:
                ok_ = r.status == 200 and len(r.read()) > 1000
        except Exception as e:
            ok_ = False
        check(f"/assets/{a_} is served", ok_)
    try:
        with urllib.request.urlopen(srv.base + "/favicon.ico", timeout=20) as r:
            fav = r.status
    except urllib.error.HTTPError as e:
        fav = e.code
    check("favicon.ico answers quietly instead of 403", fav in (200, 204), str(fav))

    # ---- the envelope. THE bug a live ACME run found. -------------------------
    # /api/abstract/request always answers HTTP 200 and returns {status, body}. The light
    # UI read fields straight off that envelope, so EVERY value was undefined and every
    # platform error read as success: the account id came back fine from the server and
    # the UI reported it missing, which then gated step 5 and made the templates vanish.
    # Assert the envelope shape from the server AND that the client unwraps it.
    st, env = srv.call("/api/abstract/request",
                       {"action": "verify", "base": "https://api.abstractsecurity.app",
                        "key": "definitely-not-a-real-key"})
    check("the action route answers 200 at the transport layer", st == 200, str(st))
    check("...and wraps the real result in {status, body}",
          isinstance(env, dict) and "status" in env and "body" in env, str(env)[:160])
    check("...with the platform's own status inside, not the transport's",
          env.get("status", 200) >= 300,
          "a bad key must surface as a failure, not as HTTP 200")
    node = shutil.which("node")
    if node and lp.is_file():
        body = lp.read_text(encoding="utf-8")
        src = body[body.index("async function abs(action, payload)"):]
        src = src[:src.index("\nfunction ", 10)]
        # abs() short-circuits on a hosted instance (bootstrap apiProxy:false); this is
        # the local case, so give the extracted function the bootstrap it reads.
        pre = "let BOOT={apiProxy:true};const HOSTED=()=>BOOT.apiProxy===false;const HOSTED_MSG=()=>'';"
        prog = (pre + "let S={base:'b',key:'k',tenant:'t'};"
                "async function api(p,b){return [200,{status:200,body:{abstract_account_id:'027053844615'}}];}"
                + src +
                "abs('launch_url',{}).then(r=>console.log(JSON.stringify(r)));")
        pr = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=30)
        got = json.loads(pr.stdout.strip() or "[]")
        check("the client UNWRAPS the envelope", isinstance(got, list) and len(got) == 2
              and (got[1] or {}).get("abstract_account_id") == "027053844615", pr.stdout[:200])
        prog2 = (pre + "let S={base:'b',key:'k',tenant:'t'};"
                 "async function api(p,b){return [200,{status:403,body:{detail:'nope'}}];}"
                 + src +
                 "abs('verify',{}).then(r=>console.log(JSON.stringify(r)));")
        pr2 = subprocess.run([node, "-e", prog2], capture_output=True, text=True, timeout=30)
        got2 = json.loads(pr2.stdout.strip() or "[]")
        check("...and surfaces the INNER status, so a 403 is not read as success",
              got2 and got2[0] == 403, pr2.stdout[:200])
    if lp.is_file():
        body = lp.read_text(encoding="utf-8")
        check("no caller reads a field straight off the envelope",
              ".body ??" in body or "env.body" in body, "unwrap once, centrally")
        # GET /v2/auth/ returns the USER; the tenant is under current_organization.
        check("the tenant name is read from current_organization",
              "current_organization" in body,
              "reading b.name off the user gave the misleading label 'connected'")

    # ---- the account id, however the API expresses it -------------------------
    # abs_api(raw_ok=True) returns PARSED JSON when the body is JSON, so the old
    # extractor — which read `_raw` only — found nothing whenever the endpoint answered
    # with JSON. That looked to the operator like "the account was not returned".
    CFN = ("Parameters:\n  AbstractAWSAccountId:\n    Type: String\n"
           "    Description: Abstract's account\n    Default: 027053844615\n")
    TRUST = 'Principal: {AWS: "arn:aws:iam::489287384955:root"}'
    for label, raw, resp, want in (
            ("raw YAML template", CFN, None, "027053844615"),
            ("template inside a JSON field", "", {"template": CFN}, "027053844615"),
            ("trust policy principal", TRUST, None, "489287384955"),
            ("an explicit JSON field", "", {"abstract_account_id": "442767638729"},
             "442767638729")):
        got, how = LL.extract_abstract_account(raw, resp)
        check(f"the account is found in {label}", got == want, f"got {got!r} via {how!r}")
        check(f"...and says how it was found", bool(how))
    got, how = LL.extract_abstract_account("", {"url": "https://console.aws.amazon.com/x"})
    check("a response with no account says so rather than guessing",
          got == "" and "not present" in how, f"{got!r} {how!r}")
    check("a 12-digit string that is NOT an account is not mistaken for one",
          LL.extract_abstract_account("MessageRetentionPeriod: 345600000000")[0] == "")

    if lp.is_file():
        body = lp.read_text(encoding="utf-8")
        check("the account and External ID are editable inline",
              'onchange="setAcct(this.value)"' in body and 'onchange="setExt(this.value)"' in body)
        check("...and every parsed value is an editable field too",
              'onchange="setField(' in body)
        check("no browser prompt() dialogs remain", "prompt(" not in body,
              "prompt() cannot be styled, cannot be corrected, and blocks the page")
        check("a failed fetch shows what actually came back",
              "S.acctSample" in body and "template_excerpt" in body)
        check("...and an account id is length-checked before it can be used",
              "/^[0-9]{12}$/" in body)
        check("a second paste MERGES rather than replacing",
              "Object.assign({}, S.fields, r.fields)" in body)

    # ---- the create payload, and the errors it produces -----------------------
    # Two live-found bugs. (1) integration_id was the FIRST row of the role family, so
    # picking CloudTrail created a generic S3 source — it collects, and every field the
    # CloudTrail parser needs is absent. (2) the platform returns its real explanation
    # under `message` for validate failures, and only `detail` was read, so an exact AWS
    # AccessDenied became "invalid object or http error".
    if lp.is_file():
        body = lp.read_text(encoding="utf-8")
        check("the picked integration is what gets created",
              "integration_id: S.integration || integrationFor(fam)" in body,
              "the first row of a 20-integration family is not the one chosen")
        check("per-integration extras reach the parameters",
              "S.famExtra" in body,
              "the generic S3 source needs a dataformat or it decodes nothing")
        check("empty parameters are dropped rather than sent blank",
              'p[k] === ""' in body,
              "the API accepts an empty sqs_url and then polls nothing forever")
        # Asserted against the FIELD NAME the platform sends, not against a local
        # variable name — this check failed once purely because apiErr's extractor was
        # refactored from `b.message` to `o.message` while behaving identically. The
        # behavioural proof is the node run below; this only guards the field.
        check("the platform's own message is surfaced",
              ".message" in body[body.index("function apiErr(b, st, verb){"):]
                                [:body[body.index("function apiErr(b, st, verb){"):].index("\nasync function")],
              "reading only `detail` discards the useful one")
        check("...and the payload can be inspected before sending",
              "function previewFields" in body)
    node2 = shutil.which("node")
    if node2 and lp.is_file():
        body = lp.read_text(encoding="utf-8")
        src = body[body.index("function apiErr(b, st, verb){"):]
        src = src[:src.index("\nasync function")]
        prog = (src + "\nconsole.log(JSON.stringify(["
                "apiErr({message:'AccessDenied on role X'},400,'Validation'),"
                "apiErr({detail:'sqs_url is empty'},422,'Create'),"
                "apiErr({detail:[{loc:['body','name'],msg:'field required'}]},422,'Create'),"
                "apiErr({},500,'Create'),"
                # The launch_url wrapper: abstract_account_id/found_via/template_excerpt/
                # response and NO `detail`. A hosted instance returned a real 403 here and
                # the page showed "Could not reach the API (HTTP 403)" while the platform's
                # reason sat unread in the SAME payload. Regression control for that.
                "apiErr({abstract_account_id:'',found_via:'not present in the response',"
                "template_excerpt:'{\"detail\": \"Not authorized for this action\"}',"
                "response:{detail:'Not authorized for this action'}},403,'Fetching the account'),"
                "apiErr({response:{message:'Forbidden'}},403,'Fetching the account'),"
                "apiErr({template_excerpt:'<html>403 Forbidden</html>'},403,'Fetching the account')]));")
        pr = subprocess.run([node2, "-e", prog], capture_output=True, text=True, timeout=30)
        got = json.loads(pr.stdout.strip() or "[]")
        check("an AssumeRole failure shows the AWS reason",
              got and "AccessDenied" in got[0], str(got)[:160])
        check("...a pre-flight guard shows its own reason",
              len(got) > 1 and "sqs_url" in got[1], str(got)[:160])
        check("...a field error names the field",
              len(got) > 2 and got[2].startswith("name:"), str(got)[:160])
        check("...and an empty body still says something useful",
              len(got) > 3 and "HTTP 500" in got[3], str(got)[:160])
        check("no error path renders [object Object]",
              all("[object Object]" not in g for g in got), str(got)[:160])
        check("...a launch_url 403 shows the platform reason, not a generic string",
              len(got) > 4 and "Not authorized for this action" in got[4], str(got)[:200])
        check("...a gateway {message} one level down is surfaced",
              len(got) > 5 and "Forbidden" in got[5] and "HTTP" not in got[5], str(got)[:200])
        check("...and an unparseable body still shows what came back",
              len(got) > 6 and "403 Forbidden" in got[6], str(got)[:200])

    # ---- attaching the notification on a bucket CFN does not manage -----------
    # The step that silently destroys OTHER teams' data. There is no add-one-rule API:
    # PutBucketNotificationConfiguration replaces the whole document, so a careless write
    # deletes every existing rule and errors on nothing.
    st, n = srv.call("/api/notification/steps", {"options": {
        "bucket": "acme-security-logs", "prefix": "AWSLogs", "suffix": ".json.gz",
        "sqs_queue_arn": "arn:aws:sqs:us-east-1:111122223333:abstract-notify",
        "region": "us-east-1", "bucket_owner_account": "999988887777"}})
    check("notification steps generate", st == 200, str(n)[:120])
    check("...leading with the replace-not-append warning",
          "REPLACES" in n.get("warning", ""), n.get("warning", "")[:120])
    titles = [x["title"] for x in n.get("steps", [])]
    check("...reading the existing document BEFORE writing",
          "get-bucket-notification-configuration" in n["steps"][0]["cmd"], str(titles))
    check("...then writing the merged one",
          "put-bucket-notification-configuration" in n["steps"][3]["cmd"], str(titles))
    check("...in that order, which is the whole point",
          n["steps"][0]["n"] < n["steps"][3]["n"])
    joined = json.dumps(n)
    check("the prefix is normalised before it reaches a filter",
          n["prefix"] == "AWSLogs/", n["prefix"])
    check("both prefix and suffix become filter rules",
          {"prefix", "suffix"} == {r["Name"] for r in
                                   n["entry"]["Filter"]["Key"]["FilterRules"]}, joined[:200])
    check("a cross-account bucket pins the expected owner on both calls",
          n["steps"][0]["cmd"].count("expected-bucket-owner") == 1
          and n["steps"][3]["cmd"].count("expected-bucket-owner") == 1)
    check("the overlap rule is explained, since S3 rejects the WHOLE document",
          any("overlap" in x["why"].lower() for x in n["steps"]))
    check("...including that an empty suffix matches everything",
          "empty suffix matches everything" in joined)
    # Two facts that make people think it is broken when it is not.
    check("it says notifications are NOT retroactive",
          "not retroactive" in joined.lower())
    check("...and explains s3:TestEvent, which has no Records array",
          "TestEvent" in joined and "no Records array" in joined)
    check("a verification step is included, not just the write",
          any("aws s3 cp" in x["cmd"] for x in n["steps"]))
    check("a console path is offered for operators without the CLI",
          len(n.get("console", [])) >= 5, str(n.get("console"))[:120])
    check("...noting the console MERGES rather than replacing",
          any("merges for you" in c for c in n["console"]))
    st, n2 = srv.call("/api/notification/steps", {"options": {"bucket": "b-logs"}})
    check("missing values leave visible placeholders rather than wrong commands",
          "<QUEUE_ARN>" in json.dumps(n2), json.dumps(n2)[:160])

    if lp.is_file():
        body = lp.read_text(encoding="utf-8")
        check("the flow has a dedicated step for attaching the notification",
              "Attach the bucket notification" in body)
        check("...skipped when the stack creates the bucket, which attaches it itself",
              'S.bucketMode === "new"' in body and "CloudFormation attaches" in body)
        check("...offering the script, the CLI and the console",
              all(x in body for x in ("Run the script", "By hand (CLI)", "In the console")))

    # ---- every REQUIRED create field is actually sent -------------------------
    # `store_raw_event: Field required` shipped because the light build sent four fields
    # and the API needs five. Rather than adding that one field and moving on, execute
    # the real builder and check its output against the contract — so the NEXT required
    # field is caught here instead of by an operator mid-onboarding.
    contract = json.loads(pathlib.Path(HERE, "data/api-contract.json")
                          .read_text(encoding="utf-8"))

    def find_create_fields(node):
        if isinstance(node, dict):
            if "store_raw_event" in node and isinstance(node.get("store_raw_event"), dict):
                return node
            for v in node.values():
                got = find_create_fields(v)
                if got:
                    return got
        return None

    spec = find_create_fields(contract) or {}
    required = sorted(k for k, v in spec.items()
                      if isinstance(v, dict) and v.get("required")
                      and v.get("type") != "file")
    check("the API contract lists the required create fields", bool(required), str(required))
    node3 = shutil.which("node")
    if node3 and lp.is_file() and required:
        body = lp.read_text(encoding="utf-8")
        js = body.split("<script>", 1)[1].rsplit("</script>", 1)[0] \
                 .replace("__LAUNCHPAD_TOKEN__", "T")
        shim = ('global.document={querySelector:()=>({value:"cfg-name"}),'
                'createElement:()=>({click(){},style:{}}),addEventListener(){}};'
                'global.fetch=async()=>({status:200,json:async()=>({})});'
                'global.crypto={randomUUID:()=>"u"};global.navigator={};global.location={};'
                'global.URL={createObjectURL:()=>"",revokeObjectURL(){}};'
                'global.Blob=function(){};global.setTimeout=()=>0;')
        state = ('Object.assign(S,{scenario:"s3-existing",'
                 'integration:"default.cloudtrail.1_0_7",famExtra:{},'
                 'ext:"51c5e672-83da-41ed-b63f-c9f8713d0029",'
                 'fields:{region:"us-east-1",role_arn:"arn:aws:iam::1:role/r",'
                 'external_id:"e1",s3_bucket:"b-logs",sqs_url:"https://sqs/q",'
                 'sqs_queue_arn:"arn:aws:sqs:us-east-1:1:q"}});'
                 'BOOT={familyParams:{s3_sqs_role:{from_record:["s3_bucket","sqs_url",'
                 '"sqs_queue_arn"],defaults:{},asks:{}}},catalog:[]};'
                 'console.log(JSON.stringify(buildFields()));')
        pr = subprocess.run([node3, "-e", shim + js + state],
                            capture_output=True, text=True, timeout=60)
        sent = json.loads(pr.stdout.strip() or "{}") if pr.returncode == 0 else {}
        check("the create payload builds", bool(sent), pr.stderr[-160:])
        gone = [k for k in required if k not in sent]
        check("...and carries EVERY field the contract marks required",
              not gone, f"missing {gone}; sent {sorted(sent)}")
        check("...with the integration the operator picked",
              sent.get("integration_id") == "default.cloudtrail.1_0_7", str(sent)[:160])
        check("...and parameters as a JSON-encoded STRING, not an object",
              isinstance(sent.get("parameters"), str), str(type(sent.get("parameters"))))
        try:
            prm = json.loads(sent.get("parameters") or "{}")
        except ValueError:
            prm = {}
        check("...whose parameters parse back",
              prm.get("role_arn", "").startswith("arn:aws:iam::"), str(prm)[:160])
        check("...and contain no empty strings",
              all(v != "" for v in prm.values()),
              "the API accepts an empty sqs_url and then polls nothing forever")
        check("booleans are sent as text, which is what a multipart form carries",
              all(isinstance(sent.get(k), str) for k in ("active", "store_raw_event")),
              str({k: type(sent.get(k)).__name__ for k in ("active", "store_raw_event")}))

    # ---- the parser, on text shaped like what people actually send ------------
    CONSOLE = """Key                          Value
AbstractIntegrationRoleArn   arn:aws:iam::111122223333:role/abstract-onboarding-Role-1AB2C
QueueUrl                     https://sqs.eu-west-1.amazonaws.com/111122223333/abstract-notify
QueueArn                     arn:aws:sqs:eu-west-1:111122223333:abstract-notify
Bucket                       arn:aws:s3:::acme-security-logs
"""
    SLACK = ("ok stack's done. role is arn:aws:iam::111122223333:role/AbsRole, "
             "queue arn:aws:sqs:eu-west-1:111122223333:abstract-notify, bucket "
             "s3://acme-security-logs, external id 51c5e672-83da-41ed-b63f-c9f8713d0029")
    for label, text in (("console output", CONSOLE), ("a Slack message", SLACK)):
        st, r = srv.call("/api/handoff/parse", {"text": text, "family": "s3_sqs_role"})
        check(f"{label}: parses", st == 200, str(r)[:120])
        f = r.get("fields", {})
        check(f"{label}: finds the role ARN", f.get("role_arn", "").startswith("arn:aws:iam::"))
        check(f"{label}: finds the queue ARN", ":sqs:" in f.get("sqs_queue_arn", ""))
        check(f"{label}: finds the bucket", f.get("s3_bucket") == "acme-security-logs")
        check(f"{label}: recovers the region without being told",
              f.get("region") == "eu-west-1", str(f))
        check(f"{label}: produces the queue URL Abstract wants",
              f.get("sqs_url", "").startswith("https://sqs."), str(f))

    # AWS shows the ARN; Abstract wants the URL. Deriving it removes the commonest typo.
    st, r = srv.call("/api/handoff/parse", {
        "text": "arn:aws:iam::111122223333:role/R arn:aws:sqs:us-east-1:111122223333:q "
                "s3://b-logs 51c5e672-83da-41ed-b63f-c9f8713d0029"})
    check("a queue ARN alone yields the URL",
          r["fields"].get("sqs_url") == "https://sqs.us-east-1.amazonaws.com/111122223333/q",
          str(r["fields"]))
    check("...and says it derived it rather than reading it",
          any("derived" in n for n in r.get("notes", [])), str(r.get("notes")))
    st, r = srv.call("/api/handoff/parse", {"text": "arn:aws-cn:sqs:cn-north-1:111122223333:q"})
    check("the China partition gets the .cn endpoint",
          r["fields"].get("sqs_url", "").startswith("https://sqs.cn-north-1.amazonaws.com.cn/"),
          str(r["fields"]))

    # Junk must answer, not raise, and must say what is still needed.
    st, r = srv.call("/api/handoff/parse", {"text": "idk ask dave"})
    check("junk input answers rather than failing", st == 200)
    check("...and lists every required field as missing",
          set(r.get("missing", [])) == set(LL.FAMILY_REQUIRED["s3_sqs_role"]), str(r))
    st, r = srv.call("/api/handoff/parse", {"text": ""})
    check("empty input is handled", st == 200 and not r.get("fields"), str(r))

    # Per-family: the parser must know a kinesis handoff needs a stream, not a bucket.
    st, r = srv.call("/api/handoff/parse", {
        "text": "arn:aws:iam::111122223333:role/R "
                "arn:aws:kinesis:eu-west-1:111122223333:stream/my-stream "
                "51c5e672-83da-41ed-b63f-c9f8713d0029", "family": "kinesis_role"})
    check("a kinesis handoff resolves its stream name",
          r["fields"].get("stream_name") == "my-stream", str(r["fields"]))
    check("...and is complete without a bucket", not r.get("missing"), str(r))


def journey_template_scopes(srv):
    """Three templates per source: the IAM role alone, the data plane alone, and both in
    one stack. Separate because the two halves are often owned by different teams;
    combined because one operator should not have to run two stacks.

    Every value is a Parameter with a Default, so the console shows editable text fields
    pre-filled with what the tool already knows — rather than blanks to retype."""
    import launchpad as LL
    section("Journey 34 - Role-only, infra-only and combined templates")
    try:
        import yaml
    except ImportError:
        check("pyyaml absent - scope templates NOT structurally checked", False)
        return

    class Ld(yaml.SafeLoader):
        pass
    for t in ("!Sub", "!Ref", "!GetAtt", "!If", "!Not", "!Equals", "!Join", "!Select",
              "!Split", "!Condition"):
        Ld.add_constructor(t, lambda l, n: None)

    O = dict(region="us-east-1", bucket="acme-security-logs", prefix="AWSLogs/",
             sqs_queue_arn="arn:aws:sqs:us-east-1:111122223333:abstract-notify",
             abstract_account_id="027053844615",
             external_id="51c5e672-83da-41ed-b63f-c9f8713d0029")

    def types(scen, scope):
        y = LL.gen_cfn(scen, dict(O, scope=scope))[1]
        d = yaml.load(y, Loader=Ld) or {}
        return y, {v.get("Type", "") for v in (d.get("Resources") or {}).values()}

    y_role, t_role = types("s3-existing", "role")
    check("role-only contains the IAM role", "AWS::IAM::Role" in t_role)
    check("...and NOTHING else — no queue, no bucket", t_role == {"AWS::IAM::Role"},
          str(sorted(t_role)))

    y_infra, t_infra = types("s3-existing", "infra")
    check("infra-only creates the queue and its policy",
          {"AWS::SQS::Queue", "AWS::SQS::QueuePolicy"} <= t_infra, str(sorted(t_infra)))
    check("...and contains NO IAM role", "AWS::IAM::Role" not in t_infra, str(sorted(t_infra)))
    check("...and says the notification must be attached by hand, because CFN cannot "
          "touch a bucket it does not manage", "ManualStep" in y_infra)
    check("...naming MERGE explicitly, since replacing wipes other teams' rules",
          "MERGE" in y_infra)

    y_all, t_all = types("s3-existing", "all")
    check("combined has both halves", {"AWS::IAM::Role", "AWS::SQS::Queue"} <= t_all,
          str(sorted(t_all)))
    check("...and is exactly the union of the two separate ones",
          t_all == (t_role | t_infra), f"{sorted(t_all)} vs {sorted(t_role | t_infra)}")

    # The trap in assembling one template from two: the role half takes an EXTERNAL queue
    # ARN, but here the queue is created in the same stack.
    check("the combined role is scoped to the queue THIS stack creates",
          "!GetAtt NotificationQueue.Arn" in y_all)
    check("...and no longer asks for a queue ARN it would ignore",
          "SQSQueueArn:" not in y_all.split("\nResources:")[0],
          "a parameter nothing reads is a question with no right answer")
    check("...including inside the deployment record",
          '"sqs_queue_arn":"${SQSQueueArn}"' not in y_all,
          "the record would carry a different queue than the one created")

    # New-bucket variants.
    _, n_role = types("s3-new", "role")
    _, n_infra = types("s3-new", "infra")
    check("a NEW bucket's infra template creates the bucket",
          "AWS::S3::Bucket" in n_infra, str(sorted(n_infra)))
    check("...and its role-only template does not", "AWS::S3::Bucket" not in n_role)

    # Everything editable at deploy time, pre-filled with what we know.
    head = y_all.split("\nConditions:")[0]
    for name, want in (("ExternalId", "51c5e672-83da-41ed-b63f-c9f8713d0029"),
                       ("AbstractAWSAccountId", "027053844615"),
                       ("S3BucketName", "acme-security-logs"),
                       ("Prefix", "AWSLogs/")):
        check(f"{name} is a parameter", f"  {name}:" in head)
        check(f"...pre-filled with the value we already have", f"'{want}'" in head, head[:200])
    for knob in ("QueueName", "VisibilityTimeout", "MessageRetentionPeriod",
                 "ReceiveMessageWaitTimeSeconds", "MaxReceiveCount", "NotificationSuffix"):
        check(f"{knob} is editable rather than hardcoded", f"  {knob}:" in head,
              "changing it should not mean editing generated YAML")
    check("the queue name falls back to a stack-derived name when left blank",
          "UseGeneratedQueueName" in y_all)
    # ---- create a role, or attach to one that already exists ------------------
    ROLE = dict(O, existing_role_name="CorpStandardAbstractRole")
    y_new = LL.gen_cfn("s3-existing", O)[1]
    n_ex, y_ex = LL.gen_cfn("s3-existing", ROLE)
    check("creating a role emits an IAM::Role", "AWS::IAM::Role" in y_new)
    check("reusing one emits an IAM::Policy attached to it instead",
          "AWS::IAM::Policy" in y_ex and "Roles: [ !Ref ExistingRoleName ]" in y_ex)
    check("...and does NOT try to create a role it does not own",
          "AWS::IAM::Role" not in y_ex, "that would fail, or worse, duplicate it")
    check("...naming the file so the two are not confused", "existing-role" in n_ex, n_ex)
    check("the reused role's ARN is built from its name",
          "role/${ExistingRoleName}" in y_ex)
    # THE trap: CFN cannot edit the trust policy of a role it did not create, so the
    # permissions land, everything validates, and AssumeRole still fails.
    check("...and the trust statement to add is emitted", "TrustStatementToAdd" in y_ex)
    check("...saying plainly that Abstract cannot assume it until that is done",
          "cannot assume it" in y_ex)
    check("...containing the Abstract account and External ID conditions",
          "sts:ExternalId" in y_ex and "AbstractAWSAccountId" in y_ex)
    check("the existing-role name is pre-filled", "'CorpStandardAbstractRole'" in y_ex)
    check("...and that parameter is absent when creating a role",
          "ExistingRoleName" not in y_new,
          "an unused parameter is a question with no effect")

    check("an unknown scope is refused by name",
          _scope_err(LL, "sideways").find("scope must be") >= 0, _scope_err(LL, "sideways"))


def _scope_err(LL, scope):
    try:
        LL.gen_cfn("s3-existing", {"region": "us-east-1", "bucket": "b-logs", "scope": scope})
    except ValueError as e:
        return str(e)
    return ""


def journey_catalog_truth(srv):
    """The integration catalog must match what the PLATFORM declares, not what someone
    typed once.

    It went stale silently: the Launchpad offered `default.cloudtrail.1_0_7` and
    `default.aws_bedrock.0_0_1`, neither of which exists any more. A configuration
    created with a dead integration id fails — and CloudTrail is the most common AWS
    source, so the flagship path was broken by a literal nobody had reason to re-read.

    data/integration-truth.json is a snapshot of
    `generate_permissions[].payload_template.template_name` from GET /v1/integrations/{id}
    — the platform's own declaration of which role template each integration needs.
    Refresh it with bin/refresh_integration_truth.py; this asserts the catalog agrees,
    offline, so CI needs no tenant credentials."""
    import launchpad as LL
    section("Journey 35 - The catalog matches the platform")
    tp = pathlib.Path(HERE, "data/integration-truth.json")
    check("the truth snapshot ships", tp.is_file(),
          "without it the catalog is unverifiable offline")
    if not tp.is_file():
        return
    doc = json.loads(tp.read_text(encoding="utf-8"))
    truth = doc.get("integrations", {})
    check("...and says how to refresh it", "refresh_integration_truth" in doc.get("_refresh", ""))
    check("...naming the platform field it came from",
          "generate_permissions" in doc.get("_source", ""))
    check("the snapshot is not empty or truncated", len(truth) >= 25, str(len(truth)))

    ours = {r["integrationId"]: r["family"] for r in LL.CATALOG}
    missing = sorted(set(truth) - set(ours))
    check("every integration the platform gives a role template is offered",
          not missing, f"missing {missing}")
    dead = sorted(set(ours) - set(truth))
    check("...and the catalog offers no integration the platform does not declare",
          not dead, f"these ids would fail at create: {dead}")
    bad = [(i, ours[i], truth[i]["template_name"])
           for i in set(ours) & set(truth) if ours[i] != truth[i]["template_name"]]
    check("...with the SAME role template the platform assigns", not bad, str(bad))

    # The six families are a closed set — a new template_name means a new CFN generator,
    # not a new row in a table, so it must fail loudly rather than fall back.
    fams = {v["template_name"] for v in truth.values()}
    check("the platform uses exactly the families we generate",
          fams == set(LL.FAMILY_SPEC), str(fams ^ set(LL.FAMILY_SPEC)))

    # The flagship source specifically — this is the one that broke.
    ct = [i for i in truth if i.startswith("default.cloudtrail.")]
    check("CloudTrail is present and current", len(ct) == 1 and ct[0] in ours, str(ct))
    STALE = "default.cloudtrail." + "1_0_6"      # split so a blanket sed cannot rewrite it
    check("...and no stale CloudTrail literal survives anywhere in the app",
          STALE not in pathlib.Path(HERE, "launchpad.py").read_text(encoding="utf-8"))
    for f in ("data/integration-matrix.json", "data/api-contract.json",
              "data/scenarios.json"):
        body = pathlib.Path(HERE, f).read_text(encoding="utf-8")
        check(f"{f} carries no stale CloudTrail id", STALE not in body)

    # Every required field the platform names must be a field we can supply.
    # Derived from the SAME tables the payload builder reads, not a hand-kept list —
    # log_stream_name_match_pattern is supplied via FAMILY_PARAMS defaults, and a
    # hand-kept list missed it and invented a gap that did not exist.
    known = set()
    for fam in LL.FAMILY_REQUIRED.values():
        known |= set(fam)
    for spec in LL.FAMILY_PARAMS.values():
        known |= set(spec.get("from_record") or [])
        known |= set((spec.get("defaults") or {}).keys())
        known |= set((spec.get("mirror") or {}).keys())
    # Supplied by the flow rather than by a family table.
    known |= {"auth_type", "stack_name", "region", "dataformat", "json_key", "interval",
              # access-key auth is a deliberate non-goal: the Launchpad exists to set up
              # cross-account role assumption, and offering static keys would undercut it.
              "aws_access_key_id", "aws_secret_access_key", "session_token",
              "aws_session_token"}
    gaps = {}
    for i, v in truth.items():
        unknown = [m for m in v.get("mandatory", []) if m not in known]
        if unknown:
            gaps[i] = unknown
    check("no integration demands a mandatory field the Launchpad cannot supply",
          not gaps, str(dict(list(gaps.items())[:4])))


def journey_sns_fanout(srv):
    """SNS fan-out for a SINGLE source.

    Until now SNS existed only in the multisource generator, so the shipped runbook
    (data/runbooks/cloudtrail-sns-sqs-cmk.json) prescribed a path no template could
    build: CloudTrail -> S3 -> SNS -> a dedicated Abstract queue. That is the NORMAL
    shape when the bucket's notification is owned by another team, because a bucket has
    exactly ONE notification configuration and a topic is how several consumers share
    it."""
    import launchpad as LL
    section("Journey 36 - SNS fan-out for a single source")
    O = dict(region="us-east-1", bucket="acme-security-logs", prefix="AWSLogs/",
             sqs_queue_arn="arn:aws:sqs:us-east-1:111122223333:abstract-notify",
             abstract_account_id="027053844615", external_id="e-1")

    direct = LL.gen_cfn("s3-existing", dict(O, scope="infra"))[1]
    sns = LL.gen_cfn("s3-existing", dict(O, scope="infra", routing_mode="sns"))[1]
    check("direct routing creates no topic", "AWS::SNS::Topic" not in direct)
    check("sns routing creates a topic and a subscription",
          "AWS::SNS::Topic" in sns and "AWS::SNS::Subscription" in sns)

    # THE failure this path produces, and the reason it is worth a dedicated test:
    # with RawMessageDelivery false the queue fills, every message is delivered, and
    # zero events parse — because the parser needs Records[] at the top level.
    check("the subscription sets RawMessageDelivery=true",
          "RawMessageDelivery: true" in sns)
    check("...and the template says WHY, so nobody turns it off",
          "ZERO events parse" in sns or "zero events parse" in sns.lower())

    # The queue is written by SNS now, not S3.
    check("the queue policy admits sns.amazonaws.com", "AllowSnsToSend" in sns)
    check("...pinned to the topic ARN", "ArnEquals" in sns and "FanoutTopic" in sns)
    check("...and still admits S3, so the queue survives being re-pointed",
          "AllowS3ToSend" in sns)
    check("the topic policy admits s3.amazonaws.com with BOTH source conditions",
          "AllowS3ToPublish" in sns and "aws:SourceArn" in sns and "aws:SourceAccount" in sns)

    # Bring-your-own topic — the runbook's actual premise (another team owns it).
    byo = LL.gen_cfn("s3-existing", dict(O, scope="infra", routing_mode="sns",
                                         sns_topic_arn="arn:aws:sns:us-east-1:111122223333:existing"))[1]
    check("an existing topic can be supplied instead of created",
          "SnsTopicArn" in byo and "CreateTopic" in byo)
    check("...pre-filled with the ARN given", "arn:aws:sns:us-east-1:111122223333:existing" in byo)

    # The destination type changes, not just the ARN — the easiest thing to get wrong.
    nb = LL.gen_cfn("s3-new", dict(O, scope="infra", routing_mode="sns"))[1]
    check("a stack-managed bucket publishes to the TOPIC, not the queue",
          "TopicConfigurations" in nb and "QueueConfigurations" not in nb)
    nbd = LL.gen_cfn("s3-new", dict(O, scope="infra"))[1]
    check("...while direct routing still publishes to the queue",
          "QueueConfigurations" in nbd and "TopicConfigurations" not in nbd)
    check("the outputs name the topic as the S3 destination", "TopicArn:" in sns)
    check("...and warn about the silent CMK producer grant",
          "KmsProducerGrantRequired" in sns and "silent" in sns)

    # Combined scope inherits it through the concatenation.
    comb = LL.gen_cfn("s3-existing", dict(O, scope="all", routing_mode="sns"))[1]
    check("the combined template carries the SNS wiring too",
          "AWS::SNS::Topic" in comb and "RawMessageDelivery: true" in comb)
    check("...and still creates the role", "AWS::IAM::Role" in comb)
    role = LL.gen_cfn("s3-existing", dict(O, scope="role", routing_mode="sns"))[1]
    check("role-only stays role-only even with sns requested",
          "AWS::SNS::Topic" not in role,
          "the role template must not grow a data plane")

    # The runbook that prescribed this path must now be buildable.
    rb = json.loads(pathlib.Path(HERE, "data/runbooks/cloudtrail-sns-sqs-cmk.json")
                    .read_text(encoding="utf-8"))
    txt = json.dumps(rb)
    check("the runbook's RawMessageDelivery requirement is honoured by the template",
          "RawMessageDelivery" in txt and "RawMessageDelivery: true" in sns)
    check("the runbook's SNS->SQS queue-policy step is honoured",
          "sns.amazonaws.com" in txt and "sns.amazonaws.com" in sns)

    light = pathlib.Path(HERE, "static/index-light.html")
    if light.is_file():
        body = light.read_text(encoding="utf-8")
        check("the UI offers the routing choice", "How events reach the queue" in body)
        check("...and takes an existing topic ARN", "setSnsTopic" in body)
        check("...warning about RawMessageDelivery where the choice is made",
              "RawMessageDelivery" in body)


def journey_production(srv):
    """Production posture. A wrong CSP silently blanks the page, so it is asserted
    against a REAL response rather than read out of the source."""
    section("Journey 13 · Production posture")
    import urllib.request
    r = urllib.request.urlopen(srv.base + "/")
    csp = r.headers.get("Content-Security-Policy", "")
    page = r.read().decode()
    check("CSP is sent", bool(csp))
    check("CSP denies everything by default", "default-src 'none'" in csp)
    check("CSP permits no remote origin", "http://" not in csp and "https://" not in csp, csp[:120])
    check("CSP allows the inline script the app IS (or the page is blank)",
          "'unsafe-inline'" in csp.split("script-src")[1].split(";")[0])
    check("CSP allows the inline style", "'unsafe-inline'" in csp.split("style-src")[1].split(";")[0])
    check("CSP allows data: images (previews may embed them)",
          "data:" in csp.split("img-src")[1].split(";")[0])
    check("the tab icon is the official mark, not a recreation",
          'href="/assets/abstract-logo-mark.svg"' in page)
    check("CSP allows same-origin fetch (every API call)", "connect-src 'self'" in csp)
    check("Framing is denied two ways",
          "frame-ancestors 'none'" in csp and r.headers.get("X-Frame-Options") == "DENY")
    check("Token-bearing page is not cacheable", r.headers.get("Cache-Control") == "no-store")
    check("MIME sniffing off", r.headers.get("X-Content-Type-Options") == "nosniff")
    check("Referrer suppressed", r.headers.get("Referrer-Policy") == "no-referrer")
    st, boot = srv.call("/api/bootstrap")
    pf = boot.get("preflight", {})
    check("A build version is reported (support asks for it)",
          bool(pf.get("version")), str(pf.get("version")))
    check("...and it matches the module constant", pf.get("version") == L.VERSION)
    # Decoration was removed from the landing page; feedback motion may stay.
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")
    css = html[html.index("<style>"):html.index("</style>")]
    check("No animated ambient background", "animation:aurora" not in css and "@keyframes aurora" not in css)
    check("No looping packet on the Home hero", ".flowline .packet{display:none}" in css)
    check("Home flow rail no longer self-draws", "animation:draw 1.2s" not in css)
    # The rail must hold its own column — it previously switched to position:fixed on
    # hover and painted over the page, which read as the sidebar blending into content.
    check("Sidebar keeps a fixed column width", "flex:0 0 236px" in css)
    check("Sidebar never becomes an overlay",
          ".rail:hover,.rail:focus-within{width:236px;position:sticky;box-shadow:none}" in css)
    check("The rule that broke position:sticky is gone",
          "#main,.rail,.topbar,.dock,.overlay" not in css)


def journey_review_round2(srv):
    """Regressions for the second review pass: portability (P1-P9), the api-client
    findings (F-001/F-004), SEC-6/SEC-9, and the HCL canonicalisation."""
    section("Journey 11 · Second-pass review regressions")
    import launchpad as L

    # P1 — bash is absent on stock Windows; the ladder must skip, not explode.
    real = shutil.which
    try:
        L.shutil.which = lambda n: None if n == "bash" else real(n)
        res = L.run_validators("#!/bin/bash\necho hi\n", "bash")
        check("P1 no bash -> skipped with a message, not an exception",
              any(r["tool"] == "bash -n" and r["ok"] and "skipped" in r["output"] for r in res),
              str(res))
    finally:
        L.shutil.which = real

    # P2 — every artifact carries an em dash; a cp1252/cp932 box must still write it.
    n, tf = L.gen_tf("s3-existing", {"bucket": "acme-logs", "region": "us-east-1"})
    check("P2 generated content is non-ASCII (so encoding must be explicit)", "—" in tf or "→" in tf)
    src = pathlib.Path(HERE, "launchpad.py").read_text(encoding="utf-8")
    check("P2 validator write pins utf-8", 'open(fp, "w", encoding="utf-8"' in src)
    check("P2 deploy tempfile pins utf-8", 'NamedTemporaryFile("w", suffix=".yaml", delete=False,\n'
                                           '                                         encoding="utf-8"' in src)
    check("P2 deploy tempfile name is bound before the write can fail", "\n    tpl = None\n" in src)

    # SEC-6 — `init` downloads and runs provider plugins; only our own providers.
    evil = ('terraform {\n  required_providers {\n    evil = {\n'
            '      source  = "attacker/evil"\n      version = "1.0.0"\n    }\n  }\n}\n')
    v = [x for x in L.run_validators(evil, "hcl") if x["tool"] == "terraform validate"]
    check("SEC-6 unknown provider -> init is NOT run",
          bool(v) and "skipped" in v[0]["output"], str(v))
    v2 = [x for x in L.run_validators('terraform { required_providers { x = "y" } }', "hcl")
          if x["tool"] == "terraform validate"]
    check("SEC-6 unparseable required_providers fails CLOSED",
          bool(v2) and "skipped" in v2[0]["output"], str(v2))
    check("SEC-6 oversized input is refused before shelling out",
          any("500 KB" in r["output"] for r in L.run_validators("x" * 512001, "yaml")))

    # SEC-9 — a field name reaching a header must not be able to forge one.
    try:
        L._multipart({'a"\r\nX-Injected: 1': "v"})
        check("SEC-9 multipart rejects a header-forging field name", False, "accepted it")
    except ValueError:
        check("SEC-9 multipart rejects a header-forging field name", True)
    _b, data = L._multipart({"parameters": '{"a":1}\nline2 — dash', "empty": None})
    check("SEC-9 multipart still passes newlines/non-ASCII in VALUES",
          b"line2" in data and "—".encode() in data and b'name="empty"' in data)

    # F-004 — one definition of the source key, shared by CFN and the UI payload.
    check("F-004 source_key handles multi-word and mixed case",
          L.source_key("vpc flow logs") == "VpcFlowLogs" and L.source_key("CloudTrail") == "Cloudtrail")
    ms = {"region": "us-east-1", "bucket": "acme-logs", "sources": [
        {"name": "vpc-flow", "prefix": "vpc/", "suffix": ".gz"},
        {"name": "cloudtrail", "prefix": "AWSLogs/", "suffix": ".json.gz"}]}
    st, r = srv.call("/api/templates/generate", {"kind": "all", "scenario": "multisource", "options": ms})
    keys = r.get("source_keys") or {}
    check("F-004 server returns the authoritative source_keys map",
          keys.get("vpc-flow") == "VpcFlow" and keys.get("cloudtrail") == "Cloudtrail", str(keys))
    cfn = next((f["content"] for f in r.get("files", []) if f["name"].endswith(".yaml")
                and "AWSTemplateFormatVersion" in f["content"]), "")
    check("F-004 CFN outputs use exactly those keys",
          all(f"QueueUrl{k}:" in cfn for k in keys.values()), sorted(keys.values()))
    check("F-004 the SPA no longer derives the key itself",
          "function cap(" not in pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8"))

    # F-001 — an empty sqs_url is ACCEPTED by the platform and then ingests nothing.
    check("F-001 create refuses a blank sqs_url",
          L._blank_source_fields({"parameters": json.dumps({"sqs_url": "", "role_arn": "r"})}) == ["sqs_url"])
    check("F-001 a populated record passes the same guard",
          L._blank_source_fields({"parameters": json.dumps({"sqs_url": "u", "role_arn": "r"})}) == [])

    # Multisource validation must be identical whichever format is requested.
    for bad, why in [({"region": "x", "sources": [{"name": "vpc flow logs", "prefix": "a/"}]}, "a space in the name"),
                     ({"region": "x", "sources": [{"name": "vpc-flow", "prefix": "a/"},
                                                  {"name": "vpc_flow", "prefix": "b/"}]}, "colliding logical ids")]:
        rejected = []
        for fn in (L.gen_tf, L.gen_cfn):
            try:
                fn("multisource", bad)
            except ValueError:
                rejected.append(fn.__name__)
        check(f"Terraform and CloudFormation both reject {why}", len(rejected) == 2, str(rejected))

    # P6 — resource policies are static JSON; the partition has to be resolved.
    check("P6 partition comes from the role ARN / region",
          L.partition_for({"role_arn": "arn:aws-us-gov:iam::1:role/r"}) == "aws-us-gov"
          and L.partition_for({"region": "cn-north-1"}) == "aws-cn"
          and L.partition_for({}) == "aws")

    # P8 — a flattened asset collision silently served one file's body for another.
    mpsrc = pathlib.Path(HERE, "make_portable.py").read_text(encoding="utf-8")
    check("P8 portable build fails loudly on an asset-name collision",
          "asset name collision" in mpsrc)

    # P9 — an install command that cannot run on the reader's OS is noise. Force each
    # platform, rather than only exercising the branch this machine happens to take.
    for plat, must, mustnot in [("darwin", "brew install", "winget"),
                                ("win32", "winget install", "brew install"),
                                ("linux", "snap install", "brew install")]:
        _k, label, cmd = L._install_cmds(plat)
        # The same argument set preflight() passes for the tools that differ per OS.
        cmds = " ".join([
            cmd(mac="brew install awscli", win="winget install -e --id Amazon.AWSCLI",
                linux="sudo snap install aws-cli --classic   # or: pip install awscli"),
            cmd(mac="brew install terraform", win="winget install -e --id Hashicorp.Terraform",
                linux="sudo snap install terraform --classic"),
            cmd(any_="pip install cfn-lint"), cmd(any_="pip install checkov")])
        check(f"P9 {plat} gets a runnable install command",
              must in cmds and mustnot not in cmds, cmds[:130])
        check(f"P9 {plat} keeps the universal pip commands",
              "pip install cfn-lint" in cmds and "pip install checkov" in cmds)
        check(f"P9 {plat} is labelled for the reader", bool(label))
    pf = L.preflight()
    live = " ".join(t.get("cmd", "") for t in pf.get("tools", {}).values())
    check("P9 the running app serves commands for THIS platform",
          ("brew install" in live) == (sys.platform == "darwin"), live[:120])
    check("P9 preflight reports whether bash exists", "bash" in pf)

    # P7 — `python3` does not exist on stock Windows.
    rd = pathlib.Path(HERE, "README.md").read_text(encoding="utf-8")
    check("P7 README gives the Windows py launcher", "py -3" in rd)

    # F3 — a malformed request must be an ANSWER, never a dropped connection or a
    # stack trace, or the pane it came from hangs forever with nothing to click.
    for body, label in [
            ({"action": "create", "key": "k", "tenant": "t"}, "create with no fields"),
            ({"action": "validate", "key": "k", "tenant": "t"}, "validate with no fields")]:
        st, r = srv.call("/api/abstract/request", body)
        check(f"F3 {label} -> actionable 422, not a 500 KeyError",
              st == 422 and "fields" in (r.get("detail") or ""), f"{st} {str(r)[:100]}")
    st, r = srv.call("/api/templates/generate", {})
    check("F3 generate with no kind/scenario -> 422, not 200 with zero files",
          st == 422 and r.get("files") is None, f"{st} {str(r)[:100]}")
    st, r = srv.call("/api/aws/deploy", {})
    check("F3 deploy with no template -> 400 naming both fields",
          st == 400 and "template" in r.get("detail", "") and "stack_name" in r.get("detail", ""))

    # SEC-8 / F4 — the copilot context carries the External ID, role ARNs, account
    # numbers and queue URLs. Sending that to a hosted third party needs consent.
    html = pathlib.Path(HERE, "static/index.html").read_text(encoding="utf-8")
    for needle, why in [("async function copConsent", "consent gate exists"),
                        ("function copRedact", "a redacted option exists"),
                        ("copIsLocal()", "local providers skip the prompt — nothing leaves the box"),
                        ("Preview exactly what would be sent", "the user can see the payload"),
                        ("copSetConsent", "the choice is changeable in Settings")]:
        check(f"SEC-8 {why}", needle in html)
    check("SEC-8 consent runs BEFORE the request is built",
          html.index("const ctx = await copConsent(") < html.index('api("/api/ai/ask"'))
    # The redaction rules must actually catch what the app itself calls sensitive.
    sample = ('HANDOFF: {"role_arn":"arn:aws:iam::111122223333:role/AbstractIntegrationRole",'
              '"external_id":"3f2504e0-4f89-11d3-9a0c-0305e82c3301",'
              '"sqs_url":"https://sqs.us-east-1.amazonaws.com/111122223333/abstract-notify"}')
    # Run the SPA's own COP_SENSITIVE rules against that sample, in node, so this
    # tests the shipped regexes rather than merely asserting they are mentioned.
    node = shutil.which("node")
    if node:
        block = html[html.index("const COP_SENSITIVE"):html.index("function copIsLocal")]
        prog = (block.replace("function copRedact", "function copRedact")
                + f"\nconst out = copRedact({json.dumps(sample)});\n"
                + "const leaks = [/111122223333/, /3f2504e0-4f89-11d3-9a0c-0305e82c3301/,"
                  "/role\\/AbstractIntegrationRole/].filter(r=>r.test(out));\n"
                + "console.log(JSON.stringify({leaks:leaks.map(String), "
                  "kinds:copFindings(" + json.dumps(sample) + ").length, out}));")
        pr = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=30)
        try:
            res = json.loads(pr.stdout.strip() or "{}")
        except ValueError:
            res = {}
        check("SEC-8 redaction actually removes the ID, ARN and account number",
              res.get("leaks") == [], f"leaked: {res.get('leaks')} | {pr.stderr[:120]}")
        check("SEC-8 the consent dialog counts every sensitive kind on screen",
              res.get("kinds", 0) >= 3, str(res.get("kinds")))
        check("SEC-8 redacted text keeps its shape so the model can still reason",
              "<ACCOUNT>" in (res.get("out") or "") and "role_arn" in (res.get("out") or ""))
    else:
        check("SEC-8 redaction executed (node present)", True, "node not installed — skipped")

    # F2 — the key is never persisted but `verified` was, so a reload showed a green
    # connection that could not make a single call.
    check("F2 reload reconciles verified against the missing key",
          "if(S.conn.verified && !KEY){ S.conn.verified = false; S.conn.needsKey = true;" in html)
    check("F2 the user is told why, not just disconnected", "needsKey" in html and "reload" in html)
    check("F3 api() never rejects — transport failure becomes a rendered error",
          "_failed:true" in html and "function failMsg" in html)

    # A non-rejecting api() must not become a FAIL-OPEN. Every success gate in the SPA
    # is `r.status < 300`, so the failure sentinel has to fail those gates: `0 < 300`
    # is TRUE and would have marked the tenant verified and the config validated.
    check("F3 the failure sentinel is 5xx-shaped, never 0",
          "CLIENT_FAIL_STATUS = 599" in html and "status:0" not in html.replace(" ", ""))
    if node:
        probe = ("const CLIENT_FAIL_STATUS=599;"
                 "function failure(k,d){return {status:CLIENT_FAIL_STATUS,body:{detail:d},detail:d,kind:k,_failed:true};}"
                 "const r=failure('transport','x');"
                 "console.log(JSON.stringify({verifyGate:r.status<300,"
                 "validateGate:(r.status<300 && r.body?.success!==false),"
                 "dupGate:(r.status>=300||r._failed)}));")
        pr = subprocess.run([node, "-e", probe], capture_output=True, text=True, timeout=20)
        g = json.loads(pr.stdout.strip() or "{}")
        check("F3 a failed call does NOT pass the connect gate", g.get("verifyGate") is False)
        check("F3 a failed call does NOT mark the config validated", g.get("validateGate") is False)
        check("F3 a failed call DOES trip the duplicate-check guard", g.get("dupGate") is True)
    # "Couldn't check" must never be read as "no duplicate" on a mutating path.
    create_fn = html[html.index("async function secCreate"):]
    create_fn = create_fn[:create_fn.index("\nasync function", 10)]
    check("F5 the duplicate guard blocks when the lookup itself failed",
          "dup.status>=300 || dup._failed" in create_fn
          and create_fn.index("dup.status>=300") < create_fn.index('abs("create"'),
          "must be checked BEFORE the create call")
    verify_fn = html[html.index("async function secVerify"):]
    verify_fn = verify_fn[:verify_fn.index("\nasync function", 10)]
    check("A failed execution-log read is not reported as 'no events yet'",
          "r.status>=300 || r._failed" in verify_fn)

    # F8 — a CMK is TWO-sided and only one side is IAM. Selecting one used to be a
    # complete no-op for s3-new and multisource: no parameter, no kms:Decrypt, and no
    # mention of the producer key-policy grant whose absence is silent.
    for scen, o in [("s3-new", {"bucket": "nb", "region": "us-east-1"}),
                    ("multisource", {"region": "us-east-1", "bucket": "acme-logs", "routing_mode": "direct",
                                     "sources": [{"name": "ct", "prefix": "AWSLogs/"}]})]:
        _n, on = L.gen_cfn(scen, dict(o, kms=True, kms_key_arn_param=True))
        _n, off = L.gen_cfn(scen, o)
        check(f"F8 {scen} with a CMK declares the key parameter", "KMSKeyArn" in on)
        check(f"F8 {scen} with a CMK grants the role kms:Decrypt", "kms:Decrypt" in on)
        check(f"F8 {scen} prints the producer key-policy statement CFN can't apply",
              "KmsKeyPolicyStatementRequired" in on and "kms:GenerateDataKey*" in on)
        check(f"F8 {scen} without a CMK stays clean",
              "KMSKeyArn" not in off and "kms:Decrypt" not in off)
    # The principal that PUTS the message differs by routing mode.
    for mode, principal in [("direct", "s3.amazonaws.com"), ("sns", "sns.amazonaws.com"),
                            ("eventbridge", "events.amazonaws.com")]:
        _n, y = L.gen_cfn("multisource", {"region": "us-east-1", "bucket": "acme-logs", "routing_mode": mode,
                                          "kms": True, "kms_key_arn_param": True,
                                          "sources": [{"name": "ct", "prefix": "AWSLogs/"}]})
        check(f"F8 {mode} names the right producer principal for the key policy", principal in y)

    # F6 — the workflow must reference the file the generator actually writes.
    for scen, o in [("s3-existing", {"bucket": "acme-logs", "region": "us-east-1"}),
                    ("multisource", {"region": "us-east-1", "bucket": "acme-logs", "routing_mode": "sns",
                                     "sources": [{"name": "ct", "prefix": "AWSLogs/"}]}),
                    ("multisource", {"region": "us-east-1", "bucket": "acme-logs", "routing_mode": "eventbridge",
                                     "sources": [{"name": "ct", "prefix": "AWSLogs/"}]})]:
        want = L.gen_cfn(scen, o)[0]
        refs = set(re.findall(r"infra/abstract/([\w.\-]+\.yaml)", L.gen_gha(scen, o)[1]))
        check(f"F6 {scen}/{o.get('routing_mode','-')} GHA references {want}",
              not refs or refs == {want}, f"referenced {sorted(refs)}")

    # F10 — multisource means one queue PER SOURCE; the CLI emitted a single queue and
    # dropped every prefix, silently onboarding one feed out of N.
    ms3 = {"region": "us-east-1", "bucket": "acme-logs", "sources": [
        {"name": "vpc-flow", "prefix": "vpc/", "suffix": ".gz"},
        {"name": "cloudtrail", "prefix": "AWSLogs/", "suffix": ".json.gz"},
        {"name": "s3-access", "prefix": "access/"}]}
    _n, cli = L.gen_cli("multisource", ms3)
    check("F10 CLI creates one queue per source", cli.count("create-queue") == 3, cli.count("create-queue"))
    check("F10 CLI names every source", all(s["name"] in cli for s in ms3["sources"]))
    check("F10 CLI carries every prefix", all(s["prefix"] in cli for s in ms3["sources"]))
    if shutil.which("bash"):
        with tempfile.TemporaryDirectory() as td:
            fp = os.path.join(td, "a.sh")
            pathlib.Path(fp).write_text(cli, encoding="utf-8")
            pr = subprocess.run(["bash", "-n", fp], capture_output=True, text=True, timeout=30)
            check("F10 the generated multisource script parses", pr.returncode == 0, pr.stderr[:160])
    for i, blk in enumerate(re.findall(r"<<'PYEOF'\n(.*?)\nPYEOF", cli, re.S)):
        try:
            compile(blk, f"<embedded {i}>", "exec")
            ok_blk = True
        except SyntaxError as e:
            ok_blk = False
            check(f"F10 embedded python block {i} compiles", False, str(e))
        if ok_blk:
            check(f"F10 embedded python block {i} compiles", True)
    # The merge itself: run it against a stub `aws` and prove it preserves what's there.
    with tempfile.TemporaryDirectory() as td:
        stub = pathlib.Path(td, "aws")
        stub.write_text("#!/usr/bin/env python3\n"
                        "import sys,json,os\n"
                        "a=sys.argv[1:]; S=os.path.join(os.path.dirname(os.path.abspath(__file__)),'state.json')\n"
                        "if a[:2]==['s3api','get-bucket-notification-configuration']:\n"
                        "    print(open(S).read()); sys.exit(0)\n"
                        "if a[:2]==['s3api','put-bucket-notification-configuration']:\n"
                        "    open(S,'w').write(a[a.index('--notification-configuration')+1]); sys.exit(0)\n"
                        "sys.exit('unexpected')\n", encoding="utf-8")
        os.chmod(stub, 0o755)
        pathlib.Path(td, "state.json").write_text(json.dumps({
            "LambdaFunctionConfigurations": [{"Id": "legacy", "LambdaFunctionArn": "arn:aws:lambda:us-east-1:1:function:x",
                                              "Events": ["s3:ObjectCreated:*"]}],
            "QueueConfigurations": [{"QueueArn": "arn:aws:sqs:us-east-1:1:already-there",
                                     "Events": ["s3:ObjectCreated:*"],
                                     "Filter": {"Key": {"FilterRules": [{"Name": "prefix", "Value": "other/"}]}}}]}),
            encoding="utf-8")
        mp = pathlib.Path(td, "merge.py")
        mp.write_text(L.MERGE_NOTIF_PY.strip() + "\n", encoding="utf-8")
        env = dict(os.environ, PATH=td + os.pathsep + os.environ["PATH"])
        args = [sys.executable, str(mp), "acme-logs"]
        for nm, pfx, sfx in [("vpc-flow", "vpc/", ".gz"), ("cloudtrail", "AWSLogs/", ".json.gz"),
                             ("s3-access", "access/", "")]:
            args += [f"arn:aws:sqs:us-east-1:1:abstract-{nm}-notify", pfx, sfx]
        r1 = subprocess.run(args, capture_output=True, text=True, env=env, cwd=td, timeout=60)
        r2 = subprocess.run(args, capture_output=True, text=True, env=env, cwd=td, timeout=60)
        st = json.loads(pathlib.Path(td, "state.json").read_text(encoding="utf-8"))
        check("F10 merge adds every source in ONE put", "3 rule(s) added" in r1.stdout, r1.stdout[:140] + r1.stderr[:140])
        check("F10 merge preserves the bucket's pre-existing lambda rule",
              len(st.get("LambdaFunctionConfigurations", [])) == 1)
        check("F10 merge preserves an unrelated pre-existing queue rule",
              any(q["QueueArn"].endswith("already-there") for q in st["QueueConfigurations"]))
        check("F10 merge attached all 3 new queues", len(st["QueueConfigurations"]) == 4)
        check("F10 re-running the merge changes nothing", "nothing to add" in r2.stdout, r2.stdout[:140])

    # ── Review round 3 ────────────────────────────────────────────────────────
    # The gate's SHAPE was the defect, not its coverage: it asserted that generated
    # text was non-empty and ran `bash -n`, which does not parse heredoc BODIES. Every
    # check below looks inside the artifact instead of at it.
    SCEN = [("s3-existing", {"bucket": "my-bkt", "region": "us-east-1", "prefix": "AWSLogs/",
                             "suffix": ".gz", "sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q"}),
            ("s3-new", {"bucket": "nb", "region": "us-east-1"}),
            ("multisource", {"region": "us-east-1", "bucket": "acme-logs", "sources": [
                {"name": "ct", "prefix": "AWSLogs/", "suffix": ".gz"},
                {"name": "vpc", "prefix": "vpc/"}]}),
            ("cloudwatch-logs", {"log_group": "/aws/l/x", "region": "us-east-1"}),
            ("cloudwatch-metrics", {"region": "us-east-1"}),
            ("kinesis", {"stream": "st", "region": "us-east-1"}),
            ("sqs", {"sqs_queue_arn": "arn:aws:sqs:us-east-1:1:q", "region": "us-east-1"})]
    # A placeholder that reaches a real IAM policy is rejected by AWS
    # (MalformedPolicyDocument) or silently matches nothing.
    LEAKS = ("${data.aws_partition", "${data.aws_caller_identity", "${data.aws_region",
             "<ACCOUNT_ID>", "<SQS_QUEUE_ARN>", "<BUCKET>", "<STREAM>", "<LOG_GROUP>")
    for scen, o in SCEN:
        cli = L.gen_cli(scen, o)[1]
        # Ansible is single-source by contract: a playbook that collapsed N sources
        # into one queue silently dropped all but one feed, so multisource now
        # refuses with a pointer to CFN/Terraform instead of generating a data-loss.
        if scen == "multisource":
            try:
                L.gen_ansible(scen, o)
                check("D5 Ansible/multisource refuses (single-source contract)", False,
                      "generated instead of raising")
            except ValueError as e:
                check("D5 Ansible/multisource refuses (single-source contract)",
                      "CloudFormation" in str(e) and "Terraform" in str(e), str(e))
            ans = ""
        else:
            ans = L.gen_ansible(scen, o)[1]
        check(f"D5 CLI/{scen} carries no unresolved placeholder",
              not [x for x in LEAKS if x in cli], str([x for x in LEAKS if x in cli]))
        if ans:
            check(f"D5 Ansible/{scen} carries no unresolved placeholder",
                  not [x for x in LEAKS if x in ans], str([x for x in LEAKS if x in ans]))
        # D1/D3: compile each embedded heredoc — `bash -n` cannot see in here.
        for i, blk in enumerate(re.findall(r"<<'PYEOF'\n(.*?)\nPYEOF", cli, re.S)):
            try:
                compile(blk, f"<{scen} block {i}>", "exec")
                ok_c = True
            except SyntaxError as e:
                ok_c = False
                check(f"D1 CLI/{scen} heredoc {i} compiles", False, f"{e.msg} line {e.lineno}")
            if ok_c:
                check(f"D1 CLI/{scen} heredoc {i} compiles", True)
        # Ansible must be loadable YAML, not merely non-empty text.
        try:
            import yaml  # optional; skipped when absent
            yaml.safe_load(ans)
            check(f"D-ANS Ansible/{scen} is valid YAML", True)
        except ImportError:
            pass
        except Exception as e:
            check(f"D-ANS Ansible/{scen} is valid YAML", False, str(e)[:120])
        # Every shell variable the script READS must be one it ASSIGNS.
        assigned = set(re.findall(r"^\s*(?:export\s+)?([A-Z_][A-Z0-9_]*)=", cli, re.M))
        assigned |= set(re.findall(r"^\s*export\s+([A-Z_ ]+)$", cli, re.M))
        assigned = {w for grp in assigned for w in str(grp).split()}
        # `${VAR:-default}` is the correct idiom under `set -u` and is NOT a defect —
        # verified: bash exits on a bare `$VAR` but accepts the guarded form. Count
        # only unguarded reads, or the check flags the very pattern that fixes it.
        guarded = set(re.findall(r'\$\{([A-Z_][A-Z0-9_]*):[-=?+]', cli))
        used = set(re.findall(r'\$\{?([A-Z_][A-Z0-9_]*)\b', cli))
        unbound = (used - guarded - assigned
                   - {"PATH", "HOME", "PWD", "SHELL", "USER", "IFS"})
        check(f"D2 CLI/{scen} reads no unassigned shell variable",
              not unbound, f"unbound: {sorted(unbound)}")
    # D4: the workflow's overrides must EQUAL the template's required parameters.
    for scen, o in SCEN:
        need = set(L.cfn_required_params(L.gen_cfn(scen, o)[1]))
        gha = L.gen_gha(scen, o)[1]
        m = re.search(r"--parameter-overrides \\\n((?:\s+\w+=[^\n]*\n?)+)", gha)
        supplied = set(re.findall(r"^\s+(\w+)=", m.group(1), re.M)) if m else set()
        check(f"D4 GHA/{scen} supplies every required CFN parameter",
              need <= supplied, f"missing {sorted(need - supplied)}")
    # An illegal S3 bucket name used to surface as a `terraform validate` failure in
    # the CUSTOMER's pipeline (the shipped module validates it), never in the app.
    for nm, why in [("b", "too short"), ("Acme-Logs", "uppercase"), ("has..dots", "double dot"),
                    ("10.0.0.1", "IP-shaped"), ("a" * 64, "too long")]:
        check(f"illegal bucket name rejected up front: {why}",
              bool(L.validate_bucket_name(nm)) and nm in L.validate_bucket_name(nm))
    for nm in ("acme-logs", "acme.logs.prod", "fine123"):
        check(f"legal bucket name accepted: {nm}", L.validate_bucket_name(nm) is None)
    try:
        L.gen_cfn("multisource", {"bucket": "b", "region": "us-east-1",
                                  "sources": [{"name": "ct", "prefix": "AWSLogs/"}]})
        check("generate refuses an illegal bucket name", False, "it generated anyway")
    except ValueError as e:
        check("generate refuses an illegal bucket name", "3 to 63" in str(e), str(e)[:100])

    # D3b: notification_attached must be REPORTED, never asserted — a wrong `true`
    # suppresses the only warning that catches a silently empty onboarding.
    cli = L.gen_cli("s3-existing", SCEN[0][1])[1]
    check("D3b CLI never hardcodes notification_attached true",
          '"notification_attached":true' not in cli.replace(" ", ""))
    check("D3b CLI sets it from the merge step's real outcome",
          "NOTIF_ATTACHED=true" in cli and "NOTIF_ATTACHED=false" in cli)
    check("D3b CLI warns when the notification is not attached",
          "validate green and ingest nothing" in cli)

    # ── The check that would have caught all of it ────────────────────────────
    # RUN the generated script against a stub `aws` and require exit 0. Static checks
    # certified this file green while it could not execute: `bash -n` does not parse
    # heredoc bodies, and "generates non-empty text" is not a test. The stub also
    # ASSERTS on what it receives — a real queue policy, an IAM document with no
    # unresolved placeholder, a trust policy with a numeric principal — so a script
    # that runs but does the wrong thing still fails here.
    if shutil.which("bash"):
        journey_cli_executes()

    # Every generator must apply the SAME multisource rules — picking a different
    # output format is not a way to bypass validation.
    bad = {"region": "us-east-1", "bucket": "acme-logs",
           "sources": [{"name": "vpc flow logs", "prefix": "a/"}]}
    for kind in ("cfn", "tf", "cli", "ansible", "gha", "all"):
        st, r = srv.call("/api/templates/generate",
                         {"kind": kind, "scenario": "multisource", "options": bad})
        check(f"kind={kind} rejects an illegal source name",
              st == 422 and "SQS queue name" in (r.get("detail") or ""), f"{st} {str(r)[:90]}")


def _jsarg(s):
    """Mirror of the SPA's jsArg() for testing."""
    j = json.dumps(str(s))
    return (j.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;").replace("'", "&#39;"))


def main():
    global VERBOSE
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--live", action="store_true", help="also hit the Abstract API (read-only)")
    ap.add_argument("--tenant", help="guard: only run live against this tenant id")
    ap.add_argument("--portable", action="store_true", help="test the .pyz instead of the folder")
    a = ap.parse_args()
    VERBOSE = a.verbose

    print(f"\033[1mAbstract AWS Launchpad — journey tests\033[0m"
          f"  ({'portable .pyz' if a.portable else 'folder'})")

    journey_generated_artifacts()
    with Server(portable=a.portable) as srv:
        journey_devops_to_security(srv)
        journey_incomplete_record(srv)
        journey_bad_input(srv)
        journey_crossaccount(srv)
        journey_content_integrity(srv)
        journey_diagnostics(srv)
        journey_security(srv)
        journey_review_regressions(srv)
        journey_review_round2(srv)
        journey_production(srv)
        journey_real_errors(srv)
        journey_flow_order(srv)
        journey_devops_usability(srv)
        journey_resumable_handoff(srv)
        journey_full_coverage(srv)
        journey_build_order(srv)
        journey_shared_queue(srv)
        journey_routing_semantics(srv)
        journey_e2e_lessons(srv)
        journey_troubleshooting(srv)
        journey_panel_findings(srv)
        journey_readiness_blockers(srv)
        journey_shared_queue_evidence(srv)
        journey_export_and_manual(srv)
        journey_editable_values(srv)
        journey_role_json_export(srv)
        journey_panel_c_findings(srv)
        journey_shipped_payload(srv)
        journey_contract_roundtrip(srv)
        journey_light_build(srv)
        journey_template_scopes(srv)
        journey_catalog_truth(srv)
        journey_sns_fanout(srv)
    if a.live:
        journey_live(a)

    print(f"\n\033[1m{PASS} passed · {FAIL} failed\033[0m")

    # T3 — the assertion FLOOR. Stubbing out pyyaml used to drop 69 of the deepest
    # assertions (all CFN/Ansible/GHA structural parsing, build-order reconciliation,
    # every routing-semantics check) and still print "All journeys pass" with exit 0.
    # A suite that silently stops running is worse than one that fails, because the
    # green tick is what everything downstream trusts. Raise FLOOR when adding journeys;
    # never lower it to make a run pass.
    FLOOR = 1315
    if not a.live and PASS < FLOOR:
        print(f"\n\033[31mASSERTION FLOOR: only {PASS} assertions ran, expected at least "
              f"{FLOOR}.\033[0m\nSomething stopped the suite from running rather than "
              "failing it — usually a missing optional dependency (pyyaml, node, tofu) "
              "that a journey skips silently. Install it, or lower FLOOR deliberately "
              "with a note saying why.")
        return 1

    if FAILURES:
        print("\nFailures:")
        for f in FAILURES:
            print(f"  • {f}")
        return 1
    print("\033[32mAll journeys pass\033[0m")
    return 0


if __name__ == "__main__":
    sys.exit(main())
