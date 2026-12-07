#!/usr/bin/env python3
"""Round 6 row 4: post synthetic Abstract finding rows into the acme2 scratch workspace, through the main rule's findings
route (asim-alert -> ASimAlertEventLogs), as my lab user (Monitoring Metrics Publisher on that one rule, Matt's approval
relayed 2026-12-06). The rows carry a real ACME insight id, so the Verdict playbook has something real to read. The token is
held in this process only.
  python3 row4_post.py post N        posts N rows, prints the marker
  python3 row4_post.py count MARKER  counts them in ASimAlertEventLogs and AbstractEventLogs_CL
"""
import datetime as dt, json, subprocess, sys, urllib.error, urllib.request, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = dict(l.split("=", 1) for l in (HERE.parents[1] / "cli" / "lab" / "state-r6-cli-acme2.env").read_text().split())
RG, WS = STATE["RG"], STATE["WS"]
INSIGHT = "7UC6Ef8Pc9"


def az(*a):
    r = subprocess.run(["az", *a, "-o", "json"], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"az {' '.join(a[:3])}: {r.stderr[-600:]}")
    return json.loads(r.stdout) if r.stdout.strip() else None


def post(n):
    marker = "abs-r6-row4-" + uuid.uuid4().hex[:8]
    dcr = az("monitor", "data-collection", "rule", "show", "-g", RG, "-n", "abstract-dcr")
    dce = az("monitor", "data-collection", "endpoint", "show", "-g", RG, "-n", "abstract-dce")
    tok = subprocess.run(["az", "account", "get-access-token", "--resource", "https://monitor.azure.com", "--query", "accessToken", "-o", "tsv"],
                         capture_output=True, text=True).stdout.strip()
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    rows = [{"timestamp": now, "ingested_time": now, "id": INSIGHT, "acs_type": "finding", "type": "finding", "severity": "high",
             "message": f"{marker} synthetic Abstract finding {i + 1} of {n} (round 6 row 4 test)",
             "rule": {"id": "abs-r6-row4", "name": "abs-r6 row 4 synthetic finding", "description": "round 6 row 4 test"},
             "data_stream": {"dataset": "abstract.finding"}, "host_name": "abs-r6-row4-host"} for i in range(n)]
    url = f"{dce['logsIngestion']['endpoint']}/dataCollectionRules/{dcr['immutableId']}/streams/Custom-AbstractEventLogs_CL?api-version=2023-01-01"
    req = urllib.request.Request(url, method="POST", data=json.dumps(rows).encode(), headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    tok = None
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            print(json.dumps({"posted_utc": now, "rows": n, "marker": marker, "insight_id": INSIGHT, "status": r.status}))
    except urllib.error.HTTPError as e:
        print(json.dumps({"posted_utc": now, "marker": marker, "status": e.code, "body": e.read().decode(errors="replace")[-400:]}))


def count(marker):
    w = az("monitor", "log-analytics", "workspace", "show", "-g", RG, "-n", WS)
    out = {}
    for t, q in (("ASimAlertEventLogs", f"ASimAlertEventLogs | where TimeGenerated > ago(6h) | where EventMessage has '{marker}' | summarize Rows=count(), Ids=make_set(tostring(AdditionalFields.AbstractEventId))"),
                 ("AbstractEventLogs_CL", f"AbstractEventLogs_CL | where TimeGenerated > ago(6h) | where tostring(pack_all()) has '{marker}' | summarize Rows=count()")):
        out[t] = az("monitor", "log-analytics", "query", "-w", w["customerId"], "--timespan", "PT6H", "--analytics-query", q)
    print(json.dumps({"measured_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "marker": marker, **out}))


if __name__ == "__main__":
    post(int(sys.argv[2])) if sys.argv[1] == "post" else count(sys.argv[2])
