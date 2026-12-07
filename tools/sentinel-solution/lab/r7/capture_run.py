"""Capture one Logic App run for the alert-fallback proof: every action's status and timing, every repetition of the
re-read calls with its HTTP status, and the trigger's alert and entity counts. Abstract calls are listed by status only;
their inputs are secure and never read. Usage: capture_run.py <rg> <workflow> <out.json> [run-name]"""
import json, subprocess, sys

SUB = "507fb9e4-adf6-4813-aee4-793198e23390"
rg, wf, out = sys.argv[1:4]
base = f"https://management.azure.com/subscriptions/{SUB}/resourceGroups/{rg}/providers/Microsoft.Logic/workflows/{wf}"
V = "api-version=2019-05-01"


def get(url):
    return json.loads(subprocess.run(["az", "rest", "--method", "get", "--url", url], capture_output=True, text=True, check=True).stdout)


def link(c):
    import urllib.request
    with urllib.request.urlopen(c["uri"], timeout=60) as r:
        return json.loads(r.read())


run = sys.argv[4] if len(sys.argv) > 4 and sys.argv[4] else get(f"{base}/runs?{V}&$top=1")["value"][0]["name"]
r = get(f"{base}/runs/{run}?{V}")
trig = get(f"{base}/runs/{run}/triggers/Microsoft_Sentinel_incident?{V}") if False else None
acts, url = [], f"{base}/runs/{run}/actions?{V}"
while url:
    page = get(url)
    acts += page["value"]
    url = page.get("nextLink")
rec = {"workflow": wf, "run": run, "status": r["properties"]["status"], "start": r["properties"]["startTime"],
       "end": r["properties"].get("endTime"), "actions": {}}
# The trigger output: counts only.
th = r["properties"]["trigger"]
if th.get("outputsLink"):
    body = link(th["outputsLink"]).get("body", {})
    p = {k[0].upper() + k[1:] if k.lower() == "alerts" else k: v for k, v in body.get("object", {}).get("properties", {}).items()}
    rec["trigger"] = {"incident": body.get("object", {}).get("name"), "alerts": len(p.get("Alerts") or []),
                      "relatedEntities": len(p.get("relatedEntities") or []),
                      "alertAdditionalDataKeys": [sorted(((x.get("properties") or {}).get("additionalData") or {}).keys()) for x in (p.get("Alerts") or [])],
                      "alertCustomDetails": [((x.get("properties") or {}).get("additionalData") or {}).get("Custom Details") for x in (p.get("Alerts") or [])],
                      "entityKinds": [x.get("kind") for x in (p.get("relatedEntities") or [])]}
for a in acts:
    pa = a["properties"]
    rec["actions"][a["name"]] = {"status": pa["status"], "start": pa.get("startTime"), "end": pa.get("endTime"),
                                 "repetitions": pa.get("repetitionCount")}
    if a["name"] in ("List_incident_alerts", "List_incident_entities", "Set_alerts", "Delay_before_read", "Get_alert_entity") or a["name"].startswith("Read_alerts"):
        reps = get(f"{base}/runs/{run}/actions/{a['name']}/repetitions?{V}").get("value", []) if a["name"] in ("List_incident_alerts", "Set_alerts", "Get_alert_entity") and pa["status"] != "Skipped" else []
        rows = []
        for rp in reps:
            q = rp["properties"]
            row = {"index": rp["name"], "status": q["status"], "code": q.get("code"), "start": q.get("startTime")}
            if a["name"] == "Get_alert_entity" and q.get("outputsLink"):
                o = link(q["outputsLink"])
                row["httpStatus"] = o.get("statusCode")
                row["customDetails"] = (((o.get("body") or {}).get("properties") or {}).get("additionalData") or {}).get("Custom Details")
            if a["name"] == "List_incident_alerts" and q.get("outputsLink"):
                o = link(q["outputsLink"])
                row["httpStatus"] = o.get("statusCode")
                row["alerts"] = len((o.get("body") or {}).get("value") or [])
            rows.append(row)
        if rows:
            rec["actions"][a["name"]]["repetitionDetail"] = rows
        if a["name"] == "List_incident_entities" and pa.get("outputsLink"):
            o = link(pa["outputsLink"])
            rec["actions"][a["name"]]["httpStatus"] = o.get("statusCode")
            rec["actions"][a["name"]]["entities"] = len((o.get("body") or {}).get("entities") or [])
    if a["name"] in ("Get_Abstract_insight_id", "Get_source_ip") and pa.get("outputsLink"):
        o = link(pa["outputsLink"])
        rec["actions"][a["name"]]["value"] = o.get("body") if isinstance(o, dict) else o
json.dump(rec, open(out, "w"), indent=1)
print(json.dumps({k: v for k, v in rec.items() if k != "actions"}))
for k, v in rec["actions"].items():
    print(k, v["status"], v.get("repetitions") or "", v.get("httpStatus", ""), v.get("value", ""), json.dumps(v.get("repetitionDetail", ""))[:300])
