#!/usr/bin/env python3
"""Positive controls in the scratch workspace (abs-r5-ccf-1205), posted straight to the API connector's DCR streams.

1. ASIM alert flow: one CAPTURED insight (lab/evidence/350, first sample record) with created_at/updated_at moved to the send
   time, so the flow's "updated in the last 20 minutes" filter selects it. Expect one row in ASimAlertEventLogs and one in
   AbstractInsights_CL with the captured nanoid.
2. Exact-copy detector (Cost & Value, c-dup-within): one CAPTURED volume point (evidence 352) sent twice in one request.
   Expect the detector to report 1 extra copy in AbstractVolume_CL.
"""
import json, subprocess, sys, urllib.request, datetime as dt
from pathlib import Path
EV = Path(__file__).resolve().parents[1] / "evidence"
dce, imm = sys.argv[1], sys.argv[2]
tok = subprocess.run(["az", "account", "get-access-token", "--resource", "https://monitor.azure.com", "--query", "accessToken", "-o", "tsv"],
                     capture_output=True, text=True).stdout.strip()
now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
ins = json.loads((EV / "350-acme-api-insights.json").read_text())["sample"][0]
ins = {**ins, "created_at": now, "updated_at": now}
vol = json.loads((EV / "352-acme-api-volume.json").read_text())["series"]["data_volume"]["first"][0]
out = {"sent_utc": now, "insight_nanoid": ins["nanoid"], "volume_point": vol}
for stream, body in [("Custom-AbstractApiInsights", [ins]), ("Custom-AbstractApiVolume", [vol, vol])]:
    req = urllib.request.Request(f"{dce}/dataCollectionRules/{imm}/streams/{stream}?api-version=2023-01-01", data=json.dumps(body).encode(),
                                 method="POST", headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        out[stream] = r.status
print(json.dumps(out))
