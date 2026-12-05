#!/usr/bin/env python3
"""Round 4 live proof (round 3 harness, one lab rule and incident per Abstract insight) of the three playbooks on a lab Microsoft Sentinel incident (scratch resource group only).

  python tools/sentinel-solution/lab/r4/prove_playbooks.py <step> --rg <scratch rg> [...]

Steps (each writes or extends one evidence file; nothing secret is recorded: run history is read as action names,
statuses and HTTP status codes, never inputs or outputs, and incident comments are recorded as written):

  rule      create a lab scheduled rule (every 5 minutes, a `print` query, no data needed) whose alert carries the custom
            details the playbooks read: AbstractInsightId, SrcIpAddr, EventProduct
  incident  wait for the rule's incident and print its id
  run       run one playbook on the incident through Sentinel's runPlaybook API and record its run
  set       set one workflow parameter on a scratch playbook (to drive the guard and the failure branch)
  close     close the incident with a classification (Tune at Source acts only on FalsePositive or BenignPositive)

Abstract objects a run creates (a tuning filter) are deleted by delete_filter.py and recorded in created-objects.md.
"""
import argparse
import datetime as dt
import json
import subprocess
import sys
import time
import urllib.request
import urllib.error
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent / "evidence"
SUB = "507fb9e4-adf6-4813-aee4-793198e23390"
ARM = "https://management.azure.com"
READ_ONLY = {"abstract-sentinel-solution-lab"}
SI = "2024-09-01"


def token():
    return subprocess.run(["az", "account", "get-access-token", "--subscription", SUB, "--query", "accessToken", "-o", "tsv"],
                          capture_output=True, text=True, check=True).stdout.strip()


def arm(method, path, body=None):
    req = urllib.request.Request(ARM + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read().decode()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"_text": raw[:1500]}


def ws_path(rg):
    _, d = arm("GET", f"/subscriptions/{SUB}/resourceGroups/{rg}/providers/Microsoft.OperationalInsights/workspaces?api-version=2023-09-01")
    name = d["value"][0]["name"]
    return f"/subscriptions/{SUB}/resourceGroups/{rg}/providers/Microsoft.OperationalInsights/workspaces/{name}", name


def save(evidence, key, value):
    p = EVIDENCE / evidence
    doc = json.loads(p.read_text()) if p.is_file() else {}
    doc[key] = value
    p.write_text(json.dumps(doc, indent=1) + "\n")


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def step_rule(a):
    ws, _ = ws_path(a.rg)
    rid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"r4-playbook-lab/{a.rg}/{a.insight}"))
    q = (f"print AbstractInsightId = '{a.insight}', SrcIpAddr = '{a.ip}', EventProduct = 'Round 4 playbook lab', "
         f"Title = 'Round 4 playbook lab incident {a.insight}'")
    body = {"kind": "Scheduled", "properties": {
        "displayName": f"Round 4 playbook lab {a.insight} (scratch, deleted with its resource group)", "enabled": True, "query": q,
        "queryFrequency": "PT5M", "queryPeriod": "PT5M", "severity": "Medium", "triggerOperator": "GreaterThan",
        "triggerThreshold": 0, "suppressionDuration": "PT1H", "suppressionEnabled": False, "tactics": [],
        "customDetails": {"AbstractInsightId": "AbstractInsightId", "SrcIpAddr": "SrcIpAddr", "EventProduct": "EventProduct"},
        "entityMappings": [{"entityType": "IP", "fieldMappings": [{"identifier": "Address", "columnName": "SrcIpAddr"}]}],
        "incidentConfiguration": {"createIncident": True, "groupingConfiguration": {
            "enabled": False, "reopenClosedIncident": False, "lookbackDuration": "PT5H", "matchingMethod": "AllEntities",
            "groupByEntities": [], "groupByAlertDetails": [], "groupByCustomDetails": []}}}}
    st, d = arm("PUT", f"{ws}/providers/Microsoft.SecurityInsights/alertRules/{rid}?api-version={SI}", body)
    print(st, d.get("name"), d.get("error"))
    save(a.evidence, "lab_rule_" + a.insight, {"at": now(), "status": st, "rule_id": rid, "query": q, "frequency": "PT5M",
                                  "custom_details": ["AbstractInsightId", "SrcIpAddr", "EventProduct"]})


def incidents(ws):
    _, d = arm("GET", f"{ws}/providers/Microsoft.SecurityInsights/incidents?api-version={SI}&$orderby=properties/createdTimeUtc%20desc&$top=10")
    return d.get("value", [])


def step_incident(a):
    ws, _ = ws_path(a.rg)
    deadline = time.time() + a.wait * 60
    while time.time() < deadline:
        v = [i for i in incidents(ws) if f"Round 4 playbook lab {a.insight}" in i["properties"]["title"]]
        if v:
            i = v[0]
            print(i["name"], i["properties"]["incidentNumber"], i["properties"]["title"], i["properties"]["status"])
            save(a.evidence, "incident_" + a.insight, {"at": now(), "insight": a.insight, "id": i["name"], "number": i["properties"]["incidentNumber"],
                                          "title": i["properties"]["title"], "created": i["properties"]["createdTimeUtc"]})
            return
        time.sleep(30)
    sys.exit("no incident yet")


def run_actions(wf, run_name):
    """Every action of a run (nested scopes included), as name -> status and code; never inputs or outputs."""
    rows, url = [], f"{wf}/runs/{run_name}/actions?api-version=2019-05-01"
    while url:
        _, d = arm("GET", url.replace(ARM, ""))
        for x in d.get("value", []):
            p = x["properties"]
            rows.append({"action": x["name"], "status": p.get("status"), "code": p.get("code")})
        url = d.get("nextLink")
    return sorted(rows, key=lambda r: r["action"])


def comments(ws, inc):
    _, d = arm("GET", f"{ws}/providers/Microsoft.SecurityInsights/incidents/{inc}/comments?api-version={SI}")
    return sorted(({"created": c["properties"]["createdTimeUtc"], "author": (c["properties"].get("author") or {}).get("name"),
                    "message": c["properties"]["message"]} for c in d.get("value", [])), key=lambda c: c["created"])


def step_run(a):
    ws, _ = ws_path(a.rg)
    inc = a.incident or json.loads((EVIDENCE / a.evidence).read_text())["incident_" + a.insight]["id"]
    wf = f"/subscriptions/{SUB}/resourceGroups/{a.rg}/providers/Microsoft.Logic/workflows/{a.playbook}"
    _, before = arm("GET", f"{wf}/runs?api-version=2019-05-01&$top=1")
    prev = {r["name"] for r in before.get("value", [])}
    tenant = subprocess.run(["az", "account", "show", "--query", "tenantId", "-o", "tsv"], capture_output=True, text=True).stdout.strip()
    started = now()
    st, d = arm("POST", f"{ws}/providers/Microsoft.SecurityInsights/incidents/{inc}/runPlaybook?api-version=2024-04-01-preview",
                {"logicAppsResourceId": wf, "tenantId": tenant})
    print("runPlaybook", st, d if st >= 300 else "", flush=True)
    if st >= 300:
        sys.exit("runPlaybook refused; nothing recorded")
    run = None
    deadline = time.time() + a.wait * 60
    while time.time() < deadline:
        time.sleep(20)
        _, r = arm("GET", f"{wf}/runs?api-version=2019-05-01&$top=3")
        new = [x for x in r.get("value", []) if x["name"] not in prev]
        if new and new[0]["properties"]["status"] not in ("Running", "Waiting"):
            run = new[0]
            break
        if new:
            print(new[0]["name"], new[0]["properties"]["status"], flush=True)
    if not run:
        sys.exit("run did not finish in time")
    p = run["properties"]
    time.sleep(10)
    rec = {"case": a.case, "playbook": a.playbook, "requested": started, "runPlaybook_status": st, "run": run["name"],
           "status": p["status"], "start": p.get("startTime"), "end": p.get("endTime"),
           "error_code": (p.get("error") or {}).get("code"), "actions": run_actions(wf, run["name"]),
           "incident_comments_after": comments(ws, inc)}
    _, inc_now = arm("GET", f"{ws}/providers/Microsoft.SecurityInsights/incidents/{inc}?api-version={SI}")
    ip = inc_now.get("properties", {})
    rec["incident_after"] = {k: ip.get(k) for k in ("severity", "status", "classification", "classificationReason", "classificationComment")}
    p_ = EVIDENCE / a.evidence
    doc = json.loads(p_.read_text()) if p_.is_file() else {}
    doc.setdefault("runs", []).append(rec)
    p_.write_text(json.dumps(doc, indent=1) + "\n")
    print(a.playbook, p["status"], [x for x in rec["actions"] if x["status"] not in ("Succeeded", "Skipped")])


def step_set(a):
    wf = f"/subscriptions/{SUB}/resourceGroups/{a.rg}/providers/Microsoft.Logic/workflows/{a.playbook}?api-version=2019-05-01"
    _, d = arm("GET", wf)
    params = d["properties"]["parameters"]
    old = params[a.param]["value"]
    params[a.param]["value"] = json.loads(a.value)
    body = {"location": d["location"], "identity": d.get("identity"), "tags": d.get("tags"),
            "properties": {"state": d["properties"]["state"], "definition": d["properties"]["definition"], "parameters": params}}
    if body["identity"]:
        body["identity"] = {"type": body["identity"]["type"]}
    st, r = arm("PUT", wf, body)
    print("set", a.playbook, a.param, "->", a.value, st, r.get("error"))
    p_ = EVIDENCE / a.evidence
    doc = json.loads(p_.read_text()) if p_.is_file() else {}
    shown = "(a Key Vault URI)" if a.param == "keyVaultSecretUri" else old
    doc.setdefault("parameter_changes", []).append({"at": now(), "playbook": a.playbook, "parameter": a.param,
                                                    "from": shown, "to": json.loads(a.value), "status": st})
    p_.write_text(json.dumps(doc, indent=1) + "\n")


def step_close(a):
    ws, _ = ws_path(a.rg)
    inc = a.incident or json.loads((EVIDENCE / a.evidence).read_text())["incident_" + a.insight]["id"]
    url = f"{ws}/providers/Microsoft.SecurityInsights/incidents/{inc}?api-version={SI}"
    _, d = arm("GET", url)
    p = d["properties"]
    body = {"etag": d.get("etag"), "properties": {"title": p["title"], "severity": p["severity"], "status": "Closed",
                                                   "classification": a.classification, "classificationReason": a.reason,
                                                   "classificationComment": "Round 4 playbook lab: closed to drive Tune at Source."}}
    st, r = arm("PUT", url, body)
    print("close", st, r.get("error"))
    save(a.evidence, "closed", {"at": now(), "classification": a.classification, "reason": a.reason, "status": st})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["rule", "incident", "run", "set", "close"])
    ap.add_argument("--rg", required=True)
    ap.add_argument("--evidence", required=True)
    ap.add_argument("--insight", default="")
    ap.add_argument("--ip", default="203.0.113.77")
    ap.add_argument("--incident", default="")
    ap.add_argument("--playbook", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--param", default="")
    ap.add_argument("--value", default="")
    ap.add_argument("--classification", default="FalsePositive")
    ap.add_argument("--reason", default="IncorrectAlertLogic")
    ap.add_argument("--wait", type=int, default=20)
    a = ap.parse_args()
    if a.rg in READ_ONLY:
        sys.exit("read-only resource group")
    globals()["step_" + a.step](a)


if __name__ == "__main__":
    main()
