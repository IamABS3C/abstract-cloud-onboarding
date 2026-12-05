#!/usr/bin/env python3
"""Round 4 lab deployments of the Abstract Security for Microsoft Sentinel solution, one evidence file per run.

  python tools/sentinel-solution/lab/r4/deploy.py --rg <scratch rg> --name <deployment> --evidence <NNN-name.json> \
      --params <file.json> [--set key=json ...] [--secret param=keychain-account ...] [--what "one line"] [--new-rg]

The template is the committed azuredeploy.json. Secure parameters are read from the macOS keychain inside this process
and sent in the ARM request body only: never on a command line, never in a file, never in the evidence. The evidence
records the deployment's state, timing, outputs (secret-free by the template's design), every failed operation, the
nested deployments and the deployment scripts with their durations.

Scratch resource groups only: the lab's read-only resource group is refused.
"""
import argparse
import datetime as dt
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
TEMPLATE = REPO / "templates/azure/azure-destination-sentinel-solution/azuredeploy.json"
EVIDENCE = HERE.parent / "evidence"
SUB = "507fb9e4-adf6-4813-aee4-793198e23390"
READ_ONLY = {"abstract-sentinel-solution-lab"}
ARM = "https://management.azure.com"


def token():
    return subprocess.run(["az", "account", "get-access-token", "--subscription", SUB, "--query", "accessToken", "-o", "tsv"],
                          capture_output=True, text=True, check=True).stdout.strip()


def arm(method, path, body=None, tok=None, tries=5):
    url = ARM + path
    data = json.dumps(body).encode() if body is not None else None
    delay = 5
    for attempt in range(1, tries + 1):
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Authorization": "Bearer " + (tok or token()), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = r.read().decode()
                return r.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            raw = e.read().decode(errors="replace")
            if e.code in (429, 500, 502, 503, 504) and attempt < tries:
                time.sleep(delay); delay *= 2; continue
            try:
                return e.code, json.loads(raw)
            except ValueError:
                return e.code, {"_text": raw[:2000]}
        except urllib.error.URLError:
            if attempt < tries:
                time.sleep(delay); delay *= 2; continue
            raise


def keychain(account):
    p = subprocess.run(["security", "find-generic-password", "-a", account, "-w"], capture_output=True, text=True)
    if p.returncode != 0 or not p.stdout.strip():
        sys.exit(f"keychain account {account} not readable")
    return p.stdout.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rg", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--evidence", required=True)
    ap.add_argument("--params", help="parameters file ({'parameters': {k: {'value': v}}} or a flat {k: v})")
    ap.add_argument("--set", action="append", default=[], help="key=<json value>")
    ap.add_argument("--secret", action="append", default=[], help="param=keychain account")
    ap.add_argument("--secret-stdin", action="append", default=[], help="param: one line read from stdin (in order)")
    ap.add_argument("--what", default="")
    ap.add_argument("--new-rg", action="store_true", help="create the resource group; refuse if it already exists")
    ap.add_argument("--location", default="eastus")
    ap.add_argument("--template", default=str(TEMPLATE))
    a = ap.parse_args()
    if a.rg in READ_ONLY:
        sys.exit(f"{a.rg} is read-only")

    params = {}
    if a.params:
        raw = json.loads(Path(a.params).read_text())
        raw = raw.get("parameters", raw)
        params = {k: (v["value"] if isinstance(v, dict) and set(v) == {"value"} else v) for k, v in raw.items()}
    for kv in a.set:
        k, v = kv.split("=", 1)
        params[k] = json.loads(v)
    secret_names = []
    body_params = {k: {"value": v} for k, v in params.items()}
    for kv in a.secret:
        k, acct = kv.split("=", 1)
        body_params[k] = {"value": keychain(acct)}
        secret_names.append(k)
    for k in a.secret_stdin:
        body_params[k] = {"value": sys.stdin.readline().rstrip("\n")}
        secret_names.append(k)

    tok = token()
    rg_path = f"/subscriptions/{SUB}/resourcegroups/{a.rg}"
    st, _ = arm("GET", rg_path + "?api-version=2021-04-01", tok=tok)
    prior = []
    if a.new_rg:
        if st == 200:
            sys.exit(f"{a.rg} already exists; --new-rg wants a brand-new group")
        arm("PUT", rg_path + "?api-version=2021-04-01", {"location": a.location, "tags": {"purpose": "sentinel-round4-lab", "owner": "claude-r4"}}, tok)
    elif st != 200:
        sys.exit(f"{a.rg} does not exist (pass --new-rg)")
    else:
        _, d = arm("GET", rg_path + "/providers/Microsoft.Resources/deployments?api-version=2021-04-01", tok=tok)
        prior = [x["name"] for x in d.get("value", [])]

    template_bytes = Path(a.template).read_bytes()
    template = json.loads(template_bytes)
    template_sha = __import__("hashlib").sha256(template_bytes).hexdigest()
    dep = f"{rg_path}/providers/Microsoft.Resources/deployments/{a.name}?api-version=2021-04-01"
    start = dt.datetime.now(dt.timezone.utc)
    st, body = arm("PUT", dep, {"properties": {"mode": "Incremental", "template": template, "parameters": body_params}}, tok)
    del body_params                                                   # the secret values go out of scope here
    if st not in (200, 201):
        state, props = "RejectedAtValidation", {"error": body.get("error", body)}
    else:
        while True:
            time.sleep(20)
            tok = token()
            st, d = arm("GET", dep, tok=tok)
            props = d.get("properties", {})
            state = props.get("provisioningState")
            print(f"{dt.datetime.now(dt.timezone.utc):%H:%M:%S} {a.name}: {state}", flush=True)
            if state in ("Succeeded", "Failed", "Canceled"):
                break
    end = dt.datetime.now(dt.timezone.utc)

    def ops(path_prefix, deployment, depth=0):
        _, o = arm("GET", f"{path_prefix}/providers/Microsoft.Resources/deployments/{deployment}/operations?api-version=2021-04-01", tok=tok)
        rows = []
        for x in o.get("value", []):
            p = x.get("properties", {})
            tr = p.get("targetResource") or {}
            row = {"type": tr.get("resourceType"), "name": tr.get("resourceName"), "state": p.get("provisioningState"),
                   "duration": p.get("duration")}
            if p.get("provisioningState") == "Failed":
                err = (p.get("statusMessage") or {}).get("error") or {}
                row["error"] = {"code": err.get("code"), "message": (err.get("message") or "")[:400],
                                "details": [{"code": e.get("code"), "message": (e.get("message") or "")[:600]} for e in err.get("details") or []]}
            rows.append(row)
            if tr.get("resourceType") == "Microsoft.Resources/deployments" and depth < 2:
                row["operations"] = ops(path_prefix, tr.get("resourceName"), depth + 1)
        return rows

    operations = ops(rg_path, a.name)
    _, scripts = arm("GET", rg_path + "/providers/Microsoft.Resources/deploymentScripts?api-version=2023-08-01", tok=tok)
    script_rows = []
    for s in scripts.get("value", []):
        sp = s.get("properties", {})
        status = sp.get("status") or {}
        script_rows.append({"name": s["name"], "state": sp.get("provisioningState"), "startTime": status.get("startTime"),
                            "endTime": status.get("endTime"), "timeout": sp.get("timeout"),
                            "cleanupPreference": sp.get("cleanupPreference"), "retentionInterval": sp.get("retentionInterval"),
                            "outputs": {k: v for k, v in (sp.get("outputs") or {}).items() if k in ("attempts", "waitedSeconds", "probeDeleted", "installed", "alreadyInstalled", "verified")}})
    outputs = {k: v.get("value") for k, v in (props.get("outputs") or {}).items()}
    for k in list(outputs):
        if k.lower().endswith(("secret", "key", "apikey")):
            outputs[k] = "(withheld)"
    doc = {"what": a.what, "run_by": "round 4 lab session (tools/sentinel-solution/lab/r4/deploy.py)",
           "resource_group": a.rg, "brand_new_resource_group": a.new_rg, "earlier_deployments_in_group": prior,
           "deployment": a.name, "template": str(Path(a.template).relative_to(REPO)),
           "template_sha256": template_sha,
           "template_commit": subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip(),
           "parameters": params, "secure_parameters_sent_not_recorded": secret_names,
           "window": [start.isoformat(timespec="seconds"), end.isoformat(timespec="seconds")],
           "state": state, "duration": props.get("duration"), "error": props.get("error"),
           "outputs": outputs, "deployment_scripts": script_rows, "operations": operations}
    out = EVIDENCE / a.evidence
    out.write_text(json.dumps(doc, indent=1) + "\n")
    print(f"{state} -> {out.relative_to(REPO)}")
    return 0 if state == "Succeeded" else 1


if __name__ == "__main__":
    sys.exit(main())
