#!/usr/bin/env python3
"""Lab only: install Microsoft Content Hub solutions into the lab workspace (contentProductPackages, as the portal does)."""
import json, os, subprocess, sys, tempfile, time
SUB="507fb9e4-adf6-4813-aee4-793198e23390"; RG="abstract-sentinel-lanes-lab"; WS="abstract-sentinel-lanes-ws"
BASE=f"https://management.azure.com/subscriptions/{SUB}/resourceGroups/{RG}/providers/Microsoft.OperationalInsights/workspaces/{WS}/providers/Microsoft.SecurityInsights"
API="2024-09-01"
def az(method,url,body=None):
    cmd=["az","rest","--method",method,"--url",url]
    if body is not None:
        with tempfile.NamedTemporaryFile("w",suffix=".json",delete=False) as f: json.dump(body,f)
        cmd+=["--body","@"+f.name]
    r=subprocess.run(cmd,capture_output=True,text=True)
    if r.returncode: raise SystemExit(f"{method} {url[:120]}: {r.stderr[:600]}")
    return json.loads(r.stdout) if r.stdout.strip() else {}
names=sys.argv[1:]
import urllib.parse
def lookup(want):
    field="contentId" if "." in want else "displayName"
    f=urllib.parse.quote(f"properties/{field} eq '{want}'")
    return az("get",f"{BASE}/contentProductPackages?api-version={API}&$filter={f}").get("value",[])
for want in names:
    hits=lookup(want)
    if not hits:
        print(want,"NOT FOUND"); continue
    i=hits[0]; pid=i["name"]; full=az("get",f"{BASE}/contentProductPackages/{pid}?api-version={API}")
    pc=full["properties"].get("packagedContent")
    dep=f"sol-{pid[-40:]}"[:64]
    body={"properties":{"mode":"Incremental","template":pc,"parameters":{"workspace":{"value":WS},"workspace-location":{"value":"eastus"}}}}
    az("put",f"https://management.azure.com/subscriptions/{SUB}/resourceGroups/{RG}/providers/Microsoft.Resources/deployments/{dep}?api-version=2021-04-01",body)
    for _ in range(40):
        time.sleep(15)
        s=az("get",f"https://management.azure.com/subscriptions/{SUB}/resourceGroups/{RG}/providers/Microsoft.Resources/deployments/{dep}?api-version=2021-04-01")["properties"]
        if s["provisioningState"] in ("Succeeded","Failed","Canceled"): break
    print(want, full["properties"].get("version"), pid, s["provisioningState"], json.dumps(s.get("error"))[:400] if s.get("error") else "")
