#!/usr/bin/env python3
"""Capture REAL screenshots of the Light app for the user guide.

    python3 bin/capture_screenshots.py [--port 8322] [--out dist/guide/shots]

How, and why this way
---------------------
The app is photographed exactly as it renders — same HTML, same CSS, same code path —
so the guide cannot drift into showing a mock-up of a product that has moved on.

To reach a filled-in state without real credentials, a tiny LOCAL PROXY sits in front of
the running app and appends one <script> to the page that assigns the app's own state
and calls its own render(). Everything else passes straight through.

The alternatives were both worse:
  * clicking through with a real API key would put a live tenant, account id and
    External ID into a document meant for customers;
  * a `?eval=` hook in the app would be an arbitrary-code-execution hole shipped to
    every user, to save a build-time inconvenience.

The proxy exists only while this script runs. Nothing is added to the application.

Every value below is invented: tenant "Northwind Trading", AWS account 123456789012.
"""
import argparse
import json
import pathlib
import shutil
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent.parent
CHROME = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
          "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
          "/usr/bin/google-chrome", "/usr/bin/chromium")

FAKE = {
    "tenant": "Northwind Trading", "tenantId": "Nw7xK2pQ4a",
    "acct": "123456789012",
    "ext": "8f14e45f-ceea-467a-9e2b-3c1d4a5b6c7d",
    "bucket": "northwind-security-logs",
    "qarn": "arn:aws:sqs:us-east-1:210987654321:abstract-cloudtrail",
    "qurl": "https://sqs.us-east-1.amazonaws.com/210987654321/abstract-cloudtrail",
    "role": "arn:aws:iam::210987654321:role/AbstractIntegrationRole",
}
J = json.dumps

BASE_STATE = f"""
  Object.assign(S, {{
    tab:'onboard', base:'https://api.abstractsecurity.app',
    tenantName:{J(FAKE['tenant'])}, tenantId:{J(FAKE['tenantId'])},
    acct:{J(FAKE['acct'])}, ext:{J(FAKE['ext'])},
    acctVia:'AbstractAWSAccountId default',
    integration:'default.cloudtrail.1_0_7', scenario:'s3-existing', famExtra:{{}},
    opts:{{region:'us-east-1', bucket:{J(FAKE['bucket'])}, prefix:'AWSLogs/',
          sqs_queue_arn:{J(FAKE['qarn'])}}},
    bucketMode:'existing', roleMode:'create', routing:'direct', scope:'all',
  }});
"""

KEEP = {'01-connect': [1], '02-values': [1, 2], '03-integration': [3], '04-configure': [4], '05-sns-and-existing-role': [4], '06-templates': [5], '07-templates-ready': [5], '08-notification': [6], '09-notification-cli': [6], '10-paste': [7], '11-create': [8], '12-payload': [8], '13-diagnose': None}

SHOTS = [
    ("01-connect", "Step 1 — connect to Abstract",
     "Object.assign(S,{tenantName:'',tenantId:'',acct:'',ext:''});"),
    ("02-values", "Steps 1-2 — connected, with the two values AWS needs", ""),
    ("03-integration", "Step 3 — choose the integration", ""),
    ("04-configure", "Step 4 — configure it", ""),
    ("05-sns-and-existing-role", "Step 4 — SNS fan-out and reusing an existing role",
     "Object.assign(S,{routing:'sns',roleMode:'existing',existingRole:'NorthwindAbstractRole'});"),
    ("06-templates", "Step 5 — the three templates", ""),
    ("07-templates-ready", "Step 5 — after Generate",
     "S.gen={all:[{name:'abstract-s3-existing-combined.yaml',content:'x'}]};"),
    ("08-notification", "Step 6 — attach the bucket notification (script)", ""),
    ("09-notification-cli", "Step 6 — the by-hand commands",
     "Object.assign(S,{notifyTab:'cli'});"),
    ("10-paste", "Step 7 — paste back whatever AWS printed",
     "Object.assign(S,{parsed:true,parseNotes:['Queue URL derived from the queue ARN.'],"
     f"fields:{{region:'us-east-1',role_arn:{J(FAKE['role'])},external_id:{J(FAKE['ext'])},"
     f"s3_bucket:{J(FAKE['bucket'])},sqs_url:{J(FAKE['qurl'])},sqs_queue_arn:{J(FAKE['qarn'])}}}}});"),
    ("11-create", "Step 8 — create the integration",
     "Object.assign(S,{parsed:true,"
     f"fields:{{region:'us-east-1',role_arn:{J(FAKE['role'])},external_id:{J(FAKE['ext'])},"
     f"s3_bucket:{J(FAKE['bucket'])},sqs_url:{J(FAKE['qurl'])},sqs_queue_arn:{J(FAKE['qarn'])}}}}});"),
    ("12-payload", "Step 8 — exactly what will be sent",
     "Object.assign(S,{showPayload:true,parsed:true,"
     f"fields:{{region:'us-east-1',role_arn:{J(FAKE['role'])},external_id:{J(FAKE['ext'])},"
     f"s3_bucket:{J(FAKE['bucket'])},sqs_url:{J(FAKE['qurl'])},sqs_queue_arn:{J(FAKE['qarn'])}}}}});"),
    ("13-diagnose", "The “Data isn’t arriving” tab",
     "Object.assign(S,{tab:'diagnose'});"),
]

_extra = {"js": "", "focus": ""}


def focus(keep):
    """Hide every step section except the ones named, so the image is about one thing.

    `keep` is a list of 1-based step numbers as the app renders them. Passing None keeps
    the whole page, which is right for the first and last shots where the shape of the
    flow IS the point.
    """
    if not keep:
        return ""
    idx = ",".join(str(k - 1) for k in keep)
    return ("var K=[" + idx + "];"
            "document.querySelectorAll('#view > section').forEach(function(el,i){"
            "  if(K.indexOf(i)<0) el.style.display='none';});"
            "var n=document.querySelector('.note');")


def make_proxy(upstream):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _pass(self, body=None):
            url = upstream + self.path
            req = urllib.request.Request(url, data=body, method=self.command)
            for k, v in self.headers.items():
                if k.lower() not in ("host", "content-length", "accept-encoding"):
                    req.add_header(k, v)
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    data, status, hdrs = r.read(), r.status, dict(r.headers)
            except urllib.error.HTTPError as e:
                data, status, hdrs = e.read(), e.code, dict(e.headers)

            ctype = hdrs.get("Content-Type", "")
            if "text/html" in ctype:
                # Append the state script AFTER the app's own, so its functions exist.
                # `let BOOT`/`let S` at the top of a classic script do NOT become
                # window properties, so window.BOOT is forever undefined and the wait
                # loop never fires. Reference the bindings lexically instead.
                inject = ("<script>window.addEventListener('load',function(){"
                          "var n=0;var t=setInterval(function(){"
                          "if(typeof render==='function'&&typeof BOOT!=='undefined'"
                          "&&BOOT.catalog){"
                          "clearInterval(t);try{" + BASE_STATE + _extra["js"] +
                          "render();" + _extra["focus"] +
                          "}catch(e){document.title='SHOT-ERROR '+e;}}"
                          "else if(++n>80){clearInterval(t);}},100);});</script>")
                data = data.decode("utf-8", "replace") + inject
                data = data.encode("utf-8")
                hdrs.pop("Content-Security-Policy", None)   # the inline script is ours
            self.send_response(status)
            for k, v in hdrs.items():
                if k.lower() not in ("content-length", "transfer-encoding",
                                     "content-encoding", "content-security-policy"):
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._pass()

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            self._pass(self.rfile.read(n) if n else b"")
    return H


def chrome():
    for c in CHROME:
        if pathlib.Path(c).exists() or shutil.which(c):
            return c
    return shutil.which("google-chrome") or shutil.which("chromium")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8322)
    ap.add_argument("--proxy-port", type=int, default=8765)
    ap.add_argument("--out", default="dist/guide/shots")
    a = ap.parse_args()

    exe = chrome()
    if not exe:
        print("no Chrome/Edge found", file=sys.stderr)
        return 2
    up = f"http://127.0.0.1:{a.port}"
    try:
        urllib.request.urlopen(up + "/", timeout=5)
    except Exception:
        print(f"the app is not answering on {up}", file=sys.stderr)
        return 2

    srv = ThreadingHTTPServer(("127.0.0.1", a.proxy_port), make_proxy(up))
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    out = HERE / a.out
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.png"):
        f.unlink()

    good = 0
    for name, caption, js in SHOTS:
        _extra["js"] = js
        _extra["focus"] = focus(KEEP.get(name))
        target = out / (name + ".png")
        subprocess.run([exe, "--headless", "--disable-gpu", "--hide-scrollbars",
                        "--window-size=1200,1500", "--virtual-time-budget=12000",
                        "--force-device-scale-factor=2",
                        f"--screenshot={target}", f"http://127.0.0.1:{a.proxy_port}/"],
                       capture_output=True, timeout=120)
        ok = target.exists() and target.stat().st_size > 20000
        good += ok
        print(f"  {'OK  ' if ok else 'FAIL'} {name}.png  {caption}")

    srv.shutdown()
    (out / "captions.json").write_text(
        json.dumps([{"file": n + ".png", "caption": c} for n, c, _ in SHOTS], indent=2),
        encoding="utf-8")
    print(f"\n{good}/{len(SHOTS)} captured -> {out.relative_to(HERE)}")
    return 0 if good == len(SHOTS) else 1


if __name__ == "__main__":
    sys.exit(main())
