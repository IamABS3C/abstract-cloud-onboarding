#!/usr/bin/env python3
"""The API connector's content templates as Sentinel stores them, with the Data Collection Rule names inside (the portal's Connect
resolves its rule from here), and the rules that really exist.   R7_RUN=<run folder> r7_stored_connector.py"""
import json, os, subprocess
from pathlib import Path
S = dict(l.split("=", 1) for l in (Path(__file__).resolve().parent / "runs" / os.environ["R7_RUN"] / "state.env").read_text().split())


def az(url):
    r = subprocess.run(["az", "rest", "--method", "GET", "--url", url, "-o", "json"], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr[-600:])
    return json.loads(r.stdout)


sub = subprocess.run(["az", "account", "show", "--query", "id", "-o", "tsv"], capture_output=True, text=True).stdout.strip()
G = f"https://management.azure.com/subscriptions/{sub}/resourceGroups/{S['RG']}/providers"
C = f"{G}/Microsoft.OperationalInsights/workspaces/{S['WS']}/providers/Microsoft.SecurityInsights/contentTemplates"
n, url = 0, f"{C}?api-version=2024-09-01"
while url:
    d = az(url)
    for t in d["value"]:
        if not t["name"].startswith(S["WS"] + "-dc-"):
            continue
        n += 1
        m = az(f"{C}/{t['name']}?api-version=2024-09-01")["properties"]["mainTemplate"]
        rules = [r["name"] for r in m["resources"] if r["type"] == "Microsoft.Insights/dataCollectionRules"]
        conns = [r.get("kind") for r in m["resources"] if r["type"].endswith("dataConnectors")]
        print("stored template", t["name"], "| rule names", rules, "| poller definitions", len(conns))
    url = d.get("nextLink")
print("stored connector templates", n)
print("deployed rules", [(r["name"], r["properties"]["immutableId"]) for r in az(f"{G}/Microsoft.Insights/dataCollectionRules?api-version=2023-03-11")["value"]])
