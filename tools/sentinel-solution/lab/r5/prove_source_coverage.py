#!/usr/bin/env python3
"""Lab proof of the Source coverage tab (Discovery & Assessment workbook), in a new scratch resource group.

  prove_source_coverage.py setup    RG          create RG, a scratch workspace and Sentinel on it
  prove_source_coverage.py deploy   RG OUT.json validate and deploy the Discovery & Assessment piece on the scratch workspace; validate
                                                the solution template against it (createWorkspace false); deploy one more copy of the
                                                workbook whose Workspace defaults to the READ-ONLY lab workspace, for the screenshots;
                                                read every deployed workbook back
  prove_source_coverage.py classic  RG OUT.json positive control for the classic-table tile: post one record through the HTTP Data
                                                Collector API into the scratch workspace (never the lab), wait for its classic table,
                                                then run the a-cov-classic catalog entry and the gate against the scratch workspace
  prove_source_coverage.py teardown RG

The lab workspace (abstract-sentinel-solution-lab) is only read: the screenshot copy is a workbook resource in the scratch group
whose parameters point at the lab workspace's resource id. Nothing is written in the lab group.
Every create and delete is appended to created-objects.md.
"""
import datetime as dt
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
SUB = "507fb9e4-adf6-4813-aee4-793198e23390"
LOC = "eastus"
LAB_WS = f"/subscriptions/{SUB}/resourceGroups/abstract-sentinel-solution-lab/providers/Microsoft.OperationalInsights/workspaces/abstract-sentinel-rdkarswaom2d2"
LOG = Path(__file__).resolve().parent / "created-objects.md"
PIECE = REPO / "templates/azure/_pieces/azure-destination-sentinel-solution/workbook-discovery-assessment/azuredeploy.json"
SOLUTION = REPO / "templates/azure/azure-destination-sentinel-solution/azuredeploy.json"
sys.path.insert(0, str(REPO / "tools/sentinel-solution/content/workbooks"))


def az(*a, check=True):
    r = subprocess.run(["az", *a, "-o", "json"], capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(f"az {' '.join(a[:3])} failed: {r.stderr[-1500:]}")
    return json.loads(r.stdout) if r.stdout.strip() else None


def log(obj, status):
    with LOG.open("a") as f:
        f.write(f"| {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} | Azure lab subscription | {obj} | {status} |\n")


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def setup(rg):
    az("group", "create", "-n", rg, "-l", LOC, "--tags", "purpose=abstract-source-coverage-lab")
    log(f"scratch group {rg} (source coverage)", "created")
    ws = az("monitor", "log-analytics", "workspace", "create", "-g", rg, "-n", f"{rg}-ws", "-l", LOC)
    az("rest", "--method", "put", "--url", f"https://management.azure.com{ws['id']}/providers/Microsoft.SecurityInsights/onboardingStates/default?api-version=2024-03-01",
       "--body", "{\"properties\":{}}")
    log(f"in {rg}: workspace {rg}-ws and Sentinel on it", "created (goes with the group)")
    print(json.dumps({"workspace": ws["id"]}))


def lab_view_template():
    """One workbook resource: the built Discovery & Assessment workbook with its Workspace defaulting to the lab workspace."""
    import suite
    d = json.dumps(suite.built()["assessment"])
    d = d.replace("__WORKSPACE_ID__", LAB_WS).replace("__SUBSCRIPTION_ID__", SUB)
    for k, v in suite.WORKBOOKS.items():
        d = d.replace(v["placeholder"], f"/subscriptions/{SUB}/resourceGroups/none/providers/Microsoft.Insights/workbooks/{k}")
    return {"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#", "contentVersion": "1.0.0.0",
            "resources": [{"type": "Microsoft.Insights/workbooks", "apiVersion": "2022-04-01", "name": "[guid(resourceGroup().id, 'source-coverage-lab-view')]",
                           "location": "[resourceGroup().location]", "kind": "shared",
                           "properties": {"displayName": "Source coverage lab view: Discovery & Assessment", "category": "sentinel",
                                          "sourceId": LAB_WS, "serializedData": d}}],
            "outputs": {"id": {"type": "string", "value": "[resourceId('Microsoft.Insights/workbooks', guid(resourceGroup().id, 'source-coverage-lab-view'))]"}}}


def deploy(rg, out):
    ws = f"{rg}-ws"
    res = {"what": f"ARM acceptance of the Source coverage tab in scratch group {rg} (workspace {ws}); the lab view reads {LAB_WS.split('/')[-1]} read-only",
           "commit": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=REPO).stdout.strip()}
    v = az("deployment", "group", "validate", "-g", rg, "--template-file", str(PIECE), "--parameters", f"workspace={ws}")
    res["piece_validate"] = [v["properties"]["provisioningState"], now()]
    d = az("deployment", "group", "create", "-g", rg, "-n", "abstract-discovery-assessment-piece", "--template-file", str(PIECE), "--parameters", f"workspace={ws}")
    res["piece_deploy"] = [d["properties"]["provisioningState"], now()]
    log(f"in {rg}: the Discovery & Assessment workbook piece (workbook + its metadata on {ws})", "created (goes with the group)")
    v = az("deployment", "group", "validate", "-g", rg, "--template-file", str(SOLUTION), "--parameters", "createWorkspace=false",
           f"workspaceName={ws}", f"existingWorkspaceLocation={LOC}")
    res["solution_validate (createWorkspace=false, existing scratch workspace)"] = [v["properties"]["provisioningState"], now()]
    tmp = Path(tempfile.mkdtemp(prefix="abs-cov-")) / "lab-view.json"
    tmp.write_text(json.dumps(lab_view_template()))
    d = az("deployment", "group", "create", "-g", rg, "-n", "source-coverage-lab-view", "--template-file", str(tmp))
    res["lab_view_deploy"] = [d["properties"]["provisioningState"], now()]
    log(f"in {rg}: workbook 'Source coverage lab view' (Workspace parameter defaults to the lab workspace; reads only)", "created (goes with the group)")
    back = []
    for w in az("resource", "list", "-g", rg, "--resource-type", "Microsoft.Insights/workbooks"):
        full = az("rest", "--method", "get", "--url", f"https://management.azure.com{w['id']}?api-version=2022-04-01&canFetchContent=true")
        data = full["properties"]["serializedData"]
        doc = json.loads(data)
        tabs = next(i for i in doc["items"] if i.get("name") == "tabs")["content"]["links"]
        cov = next((i for i in doc["items"] if i.get("name") == "tab-coverage"), None)
        back.append({"id": w["id"], "displayName": full["properties"]["displayName"], "chars": len(data),
                     "under_arm_limit": len(data) < 131072, "placeholders_left": sorted(set(re.findall(r"__[A-Z_]+__", data))),
                     "tabs": [l["linkLabel"] for l in tabs],
                     "coverage_items": [i["name"] for i in cov["content"]["items"]] if cov else None})
    res["deployed_workbooks_read_back"] = back
    Path(out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1)[:3000])


def classic(rg, out):
    """One record through the HTTP Data Collector API (SharedKey), into the scratch workspace only. The key is read in this
    process and never printed or written."""
    import base64, hashlib, hmac, time, urllib.request
    ws = az("monitor", "log-analytics", "workspace", "show", "-g", rg, "-n", f"{rg}-ws")
    key = az("monitor", "log-analytics", "workspace", "get-shared-keys", "-g", rg, "-n", f"{rg}-ws")["primarySharedKey"]
    body = json.dumps([{"probe": "source-coverage classic-table control", "at": now()}]).encode()
    date = dt.datetime.now(dt.timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
    sig = base64.b64encode(hmac.new(base64.b64decode(key), f"POST\n{len(body)}\napplication/json\nx-ms-date:{date}\n/api/logs".encode(),
                                    hashlib.sha256).digest()).decode()
    req = urllib.request.Request(f"https://{ws['customerId']}.ods.opinsights.azure.com/api/logs?api-version=2016-04-01", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Log-Type": "AbsCovProbe", "x-ms-date": date,
                                          "Authorization": f"SharedKey {ws['customerId']}:{sig}"})
    code = urllib.request.urlopen(req, timeout=60).status
    log(f"in {rg}: classic table AbsCovProbe_CL in {rg}-ws, one record through the HTTP Data Collector API", "created (goes with the group)")
    res = {"what": "Positive control for a-cov-classic: a classic custom table made through the HTTP Data Collector API in the scratch workspace",
           "post_status": code, "posted_utc": now(), "polls": []}
    for _ in range(40):
        tabs = az("rest", "--method", "get", "--url", f"https://management.azure.com{ws['id']}/tables?api-version=2022-10-01")["value"]
        hit = [x for x in tabs if x["name"] == "AbsCovProbe_CL"]
        res["polls"].append({"at": now(), "found": bool(hit)})
        if hit:
            res["table"] = {"name": hit[0]["name"], "tableType": hit[0]["properties"]["schema"].get("tableType"),
                            "tableSubType": hit[0]["properties"]["schema"].get("tableSubType")}
            break
        time.sleep(30)
    g = subprocess.run([sys.executable, str(REPO / "tools/sentinel-solution/content/workbooks/suite_gate.py"), "--workspace", ws["customerId"],
                        "--workspace-resource", ws["id"], "--only", "a-cov-classic", "--days", "1"], capture_output=True, text=True)
    res["gate_a_cov_classic"] = g.stdout.strip().splitlines()
    Path(out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


def teardown(rg):
    az("group", "delete", "-n", rg, "--yes")
    exists = az("group", "exists", "-n", rg)
    log(f"scratch group {rg} (source coverage)", f"deleted (az group exists: {str(exists).lower()})")
    print(json.dumps({"group": rg, "exists": exists}))


if __name__ == "__main__":
    cmd, rg = sys.argv[1], sys.argv[2]
    {"setup": lambda: setup(rg), "deploy": lambda: deploy(rg, sys.argv[3]), "classic": lambda: classic(rg, sys.argv[3]),
     "teardown": lambda: teardown(rg)}[cmd]()
