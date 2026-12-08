#!/usr/bin/env python3
"""Diff the four deployed poller connections (ARM GET, key redacted) against the RestApiPoller resources in the shipped
api-connector piece (templates/azure/_pieces/.../api-connector/azuredeploy.json). Ignores queryWindowInMin (lab 5 min),
and the values the portal fills in (key, vendor account, base URL, DCE, DCR id). Exit 1 on any other difference."""
import json, subprocess, sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[4]
RG, WS, SUB = sys.argv[1], sys.argv[2], "507fb9e4-adf6-4813-aee4-793198e23390"
tpl = json.load(open(REPO / "templates/azure/_pieces/azure-destination-sentinel-solution/api-connector/azuredeploy.json"))
mt = tpl["resources"][0]["properties"]["template"]["resources"][3]["properties"]["mainTemplate"]
shipped = {}
for r in mt["resources"]:
    if r.get("kind") == "RestApiPoller":
        n = r["name"].split("'AbstractApi")[1].split("'")[0]
        shipped[n] = r["properties"]
def clean(o):
    # ARM normalises on read: camel-cases the first letter of keys, adds nulls, false and {} defaults. Undo only that.
    if isinstance(o, dict):
        out = {}
        for k, v in o.items():
            v = clean(v)
            if v is None or v == {} or v is False:
                continue
            out[k[:1].lower() + k[1:]] = v
        return out
    if isinstance(o, list):
        return [clean(x) for x in o]
    return o
def norm(p):
    p = json.loads(json.dumps(p))
    p.get("request", {}).pop("queryWindowInMin", None)
    p.get("request", {})["apiEndpoint"] = p["request"]["apiEndpoint"].split("/", 3)[-1] if "concat" not in p["request"]["apiEndpoint"] else p["request"]["apiEndpoint"].split("'/")[1].split("'")[0].lstrip("/")
    p.get("request", {}).get("headers", {}).pop("X-AS-Vendor-Account-ID", None)
    for k in ("ApiKey",):
        p.get("auth", {}).pop(k, None); p.get("auth", {}).pop(k[:1].lower() + k[1:], None)
    p.pop("dcrConfig", None)
    return clean(p)
bad = 0
for n, sp in shipped.items():
    url = f"https://management.azure.com/subscriptions/{SUB}/resourceGroups/{RG}/providers/Microsoft.OperationalInsights/workspaces/{WS}/providers/Microsoft.SecurityInsights/dataConnectors/AbstractApi{n}R6?api-version=2023-02-01-preview"
    got = json.loads(subprocess.run(["az", "rest", "--method", "get", "--url", url], capture_output=True, text=True).stdout)["properties"]
    a, b = norm(sp), norm(got)
    keys = sorted(set(a) | set(b))
    diffs = [k for k in keys if json.dumps(a.get(k), sort_keys=True) != json.dumps(b.get(k), sort_keys=True)]
    # server-side fields the API adds on read
    diffs = [k for k in diffs if k not in ("isActive", "connectorDefinitionName") or a.get(k) is not None]
    print(n, "identical" if not diffs else "DIFFERENT: " + ", ".join(diffs))
    for k in diffs:
        print("   shipped:", json.dumps(a.get(k), sort_keys=True)[:400]); print("   live:   ", json.dumps(b.get(k), sort_keys=True)[:400])
    bad += bool(diffs)
sys.exit(1 if bad else 0)
