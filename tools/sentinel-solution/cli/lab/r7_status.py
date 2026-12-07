#!/usr/bin/env python3
"""State of the Round 7 fresh runs: group, deployments with durations, and any failed operation's message."""
import json, subprocess
from pathlib import Path
R = Path(__file__).resolve().parent / "runs"


def az(*a):
    r = subprocess.run(["az", *a, "-o", "json"], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else []


for d in sorted(R.glob("r7-fresh-*")):
    if not (d / "state.env").exists():
        print(d.name, "no state yet"); continue
    s = dict(l.split("=", 1) for l in (d / "state.env").read_text().split())
    print("==", d.name, s["RG"], s.get("WS"), "app", s.get("AID"))
    for x in az("deployment", "group", "list", "-g", s["RG"]):
        p = x["properties"]
        print("  ", x["name"], p["provisioningState"], p.get("duration"))
        if p["provisioningState"] == "Failed":
            for o in az("deployment", "operation", "group", "list", "-g", s["RG"], "-n", x["name"]):
                if o["properties"]["provisioningState"] == "Failed":
                    print("     FAILED", (o["properties"].get("targetResource") or {}).get("id"), json.dumps(o["properties"].get("statusMessage"))[:1500])
