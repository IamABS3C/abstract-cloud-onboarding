#!/usr/bin/env python3
"""Round 7 live proof of the playbooks and automation rules with a real Abstract API key (scratch resource group only).

    python tools/sentinel-solution/lab/r7/prove_e2e.py <step> --rg <scratch rg> --evidence <NNN-name.json> [...]

It reuses round 4's steps (lab/r4/prove_playbooks.py: incident, run, set, close) and adds:

  abstract-rule   replace the solution's own rule (by its fixed id, default the Finding rule) with a 5-minute `print` rule
                  that carries the custom details and entities the playbooks read, so its incidents come from an Abstract
                  rule id and the solution's automation rules (Run ASTRO Verdict, Tune at source) start the playbooks by
                  themselves. A rerun of the template puts the real rule back.
  auto-runs       record every run of a playbook since a time, with the automation rule that started it when Azure says so.

Nothing secret is recorded: runs are read as action names and statuses, comments as written. The key stays on the
playbooks' connections (written from the scratch Key Vault by the template).
"""
import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "r4"))
import prove_playbooks as r4  # noqa: E402

FINDING_RULE_ID = "39247486-937c-5d06-bb48-49211a154781"


def step_abstract_rule(a):
    ws, _ = r4.ws_path(a.rg)
    q = (f"print AbstractInsightId = '{a.insight}', SrcIpAddr = '{a.ip}', Username = '{a.user}', "
         f"EventProduct = 'Round 7 lab', Title = 'Round 7 lab incident {a.insight}'")
    body = {"kind": "Scheduled", "properties": {
        "displayName": "Abstract Security - Finding", "enabled": True, "query": q,
        "description": "Round 7 lab stand-in for the Finding rule (scratch group; a rerun of the template restores the rule).",
        "queryFrequency": "PT5M", "queryPeriod": "PT5M", "severity": "Medium", "triggerOperator": "GreaterThan",
        "triggerThreshold": 0, "suppressionDuration": "PT1H", "suppressionEnabled": False, "tactics": [],
        "customDetails": {"AbstractInsightId": "AbstractInsightId", "SrcIpAddr": "SrcIpAddr", "EventProduct": "EventProduct"},
        "entityMappings": [{"entityType": "IP", "fieldMappings": [{"identifier": "Address", "columnName": "SrcIpAddr"}]},
                           {"entityType": "Account", "fieldMappings": [{"identifier": "FullName", "columnName": "Username"}]}],
        "alertDetailsOverride": {"alertDisplayNameFormat": "Round 7 lab incident {{AbstractInsightId}}"},
        "incidentConfiguration": {"createIncident": True, "groupingConfiguration": {
            "enabled": False, "reopenClosedIncident": False, "lookbackDuration": "PT5H", "matchingMethod": "AllEntities",
            "groupByEntities": [], "groupByAlertDetails": [], "groupByCustomDetails": []}}}}
    url = f"{ws}/providers/Microsoft.SecurityInsights/alertRules/{a.rule_id}?api-version={r4.SI}"
    _, cur = r4.arm("GET", url)
    if cur.get("etag"):
        body["etag"] = cur["etag"]
    st, d = r4.arm("PUT", url, body)
    print(st, d.get("name"), d.get("error"))
    r4.save(a.evidence, f"abstract_rule_{a.insight}", {"at": r4.now(), "status": st, "rule_id": a.rule_id, "query": q})


def step_auto_runs(a):
    wf = f"/subscriptions/{r4.SUB}/resourceGroups/{a.rg}/providers/Microsoft.Logic/workflows/{a.playbook}"
    _, d = r4.arm("GET", f"{wf}/runs?api-version=2019-05-01&$top=20")
    rows = []
    for x in d.get("value", []):
        p = x["properties"]
        if p.get("startTime", "") < a.since:
            continue
        trig = (p.get("trigger") or {})
        rows.append({"run": x["name"], "status": p["status"], "start": p.get("startTime"), "end": p.get("endTime"),
                     "trigger": trig.get("name"), "trigger_status": trig.get("status"),
                     "actions": r4.run_actions(wf, x["name"])})
    r4.save(a.evidence, f"auto_runs_{a.playbook}", {"at": r4.now(), "since": a.since, "runs": rows})
    for r in rows:
        print(r["run"], r["status"], r["start"], [x for x in r["actions"] if x["status"] not in ("Succeeded", "Skipped")][:6])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["abstract-rule", "auto-runs", "incident", "run", "set", "close"])
    ap.add_argument("--rg", required=True)
    ap.add_argument("--evidence", required=True)
    ap.add_argument("--insight", default="")
    ap.add_argument("--ip", default="198.51.100.155")
    ap.add_argument("--user", default="quinn.lee@demo.abstract.security")
    ap.add_argument("--rule-id", default=FINDING_RULE_ID)
    ap.add_argument("--since", default="")
    ap.add_argument("--incident", default="")
    ap.add_argument("--playbook", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--param", default="")
    ap.add_argument("--value", default="")
    ap.add_argument("--classification", default="FalsePositive")
    ap.add_argument("--reason", default="IncorrectAlertLogic")
    ap.add_argument("--wait", type=int, default=20)
    a = ap.parse_args()
    if a.rg in r4.READ_ONLY:
        sys.exit("read-only resource group")
    r4.EVIDENCE = HERE.parent / "evidence"
    if a.step in ("abstract-rule", "auto-runs"):
        globals()["step_" + a.step.replace("-", "_")](a)
    else:
        if a.step == "incident":
            # round 4 matches its own title; ours is "Round 7 lab incident <id>"
            ws, _ = r4.ws_path(a.rg)
            deadline = time.time() + a.wait * 60
            while time.time() < deadline:
                v = [i for i in r4.incidents(ws) if f"Round 7 lab incident {a.insight}" in i["properties"]["title"]]
                if v:
                    i = v[0]
                    print(i["name"], i["properties"]["incidentNumber"], i["properties"]["title"])
                    r4.save(a.evidence, "incident_" + a.insight, {"at": r4.now(), "insight": a.insight, "id": i["name"],
                                                                  "number": i["properties"]["incidentNumber"],
                                                                  "title": i["properties"]["title"],
                                                                  "created": i["properties"]["createdTimeUtc"]})
                    return
                time.sleep(30)
            sys.exit("no incident yet")
        getattr(r4, "step_" + a.step)(a)


if __name__ == "__main__":
    main()
