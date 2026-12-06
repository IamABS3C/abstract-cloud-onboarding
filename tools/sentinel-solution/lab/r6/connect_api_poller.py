#!/usr/bin/env python3
"""Round 6, one-time exception approved by Matt: connect the Abstract API poller on the ACME scratch workspace only.

  connect_api_poller.py connect RG WS KV [--window 5]   DCE, the four tables, the DCR, then the four pollers
  connect_api_poller.py count   RG WS OUT.json           rows and one sample row per poller table, plus SentinelHealth
  connect_api_poller.py gone    RG WS OUT.json           GET each poller, the DCR and the DCE: each must be 404

The ACME key is read from the scratch Key Vault (secret abstract-api-key) inside this process at connect time and sent
in the PUT body over HTTPS to ARM. It is never printed, never written to a file and never put on a command line; any error
text is scrubbed of it before it is printed. Refuses any group that is not abs-r6-cli-acme-*.
"""
import json, subprocess, sys, time, urllib.error, urllib.request, datetime as dt
from pathlib import Path
REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "tools" / "sentinel-ccf"))
import api_connector as api  # noqa: E402
SUB = "507fb9e4-adf6-4813-aee4-793198e23390"
LOC = "eastus"
VA, BASE = "k5ZkaL1zrx", "https://api.abstractsecurity.app"
ARM = "https://management.azure.com"
NAMES = {k: f"AbstractApi{k.capitalize()}R6" for k in api.REQUESTS}


def az(*a, check=True):
    r = subprocess.run(["az", *a, "-o", "json"], capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(f"az {' '.join(a[:3])} failed: {r.stderr[-1500:]}")
    return json.loads(r.stdout) if r.stdout.strip() else None


def token():
    return az("account", "get-access-token", "--resource", ARM)["accessToken"]


def arm(method, path, body=None, secret=""):
    req = urllib.request.Request(ARM + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")
        return e.code, (text.replace(secret, "<key>") if secret else text)[-800:]


def materialise(obj, ws_rid, dce_rid):
    t = json.dumps(obj)
    t = t.replace('"[variables(\'workspaceResourceId\')]"', json.dumps(ws_rid)).replace('"[variables(\'dataCollectionEndpointId1\')]"', json.dumps(dce_rid))
    t = t.replace('"[parameters(\'workspace-location\')]"', json.dumps(LOC))
    return json.loads(t)


def guard(rg):
    if not rg.startswith("abs-r6-cli-acme-"):
        raise SystemExit("the approval covers the ACME scratch workspace in abs-r6-cli-acme-* only")


def connect(rg, wsn, kv, window):
    guard(rg)
    ws = az("monitor", "log-analytics", "workspace", "show", "-g", rg, "-n", wsn)
    s, dce = arm("PUT", f"/subscriptions/{SUB}/resourceGroups/{rg}/providers/Microsoft.Insights/dataCollectionEndpoints/abstract-api-dce?api-version=2022-06-01",
                 {"location": LOC, "properties": {}})
    print("DCE abstract-api-dce", s)
    for t in [materialise(t, ws["id"], dce["id"]) for t in api.TABLES]:
        s, _ = arm("PUT", f"{ws['id']}/tables/{t['name']}?api-version=2022-10-01", {"properties": t["properties"]})
        print("table", t["name"], s)
    time.sleep(20)
    doc = materialise(api.DCR, ws["id"], dce["id"])
    s, dcr = arm("PUT", f"/subscriptions/{SUB}/resourceGroups/{rg}/providers/Microsoft.Insights/dataCollectionRules/{api.DCR_NAME}?api-version=2022-06-01",
                 {"location": LOC, "properties": doc["properties"]})
    print("DCR", api.DCR_NAME, s)
    immutable, endpoint = dcr["properties"]["immutableId"], dce["properties"]["logsIngestion"]["endpoint"]
    key = ""
    for _ in range(12):   # the Key Vault Secrets User grant can take a minute or two to apply
        r = subprocess.run(["az", "keyvault", "secret", "show", "--vault-name", kv, "-n", "abstract-api-key", "--query", "value", "-o", "tsv"],
                           capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            key = r.stdout.strip()
            break
        time.sleep(15)
    if not key:
        raise SystemExit("could not read abstract-api-key from the scratch Key Vault (no change made to the pollers)")
    print("key read from Key Vault", kv, "secret abstract-api-key (value not shown)")
    for k in api.REQUESTS:
        text = json.dumps(api.poller(k, window)["properties"])
        text = (text.replace("[[parameters('apiKey')]", key).replace("[[parameters('vendorAccountId')]", VA)
                .replace("[[concat(parameters('baseUrl'), '", BASE).replace("')]\"", "\"")
                .replace("[[parameters('dcrConfig').dataCollectionEndpoint]", endpoint)
                .replace("[[parameters('dcrConfig').dataCollectionRuleImmutableId]", immutable))
        s, out = arm("PUT", f"{ws['id']}/providers/Microsoft.SecurityInsights/dataConnectors/{NAMES[k]}?api-version=2023-02-01-preview",
                     {"kind": "RestApiPoller", "properties": json.loads(text)}, secret=key)
        print("poller", NAMES[k], s if s < 300 else f"{s} REFUSED: {out}")
    del key
    print(json.dumps({"dcr_immutable_id": immutable, "dce": endpoint, "window_min": window,
                      "connected_utc": dt.datetime.now(dt.timezone.utc).isoformat()}))


def query(cid, q):
    return az("monitor", "log-analytics", "query", "-w", cid, "--timespan", "P1D", "--analytics-query", q, check=False)


def count(rg, wsn, out):
    ws = az("monitor", "log-analytics", "workspace", "show", "-g", rg, "-n", wsn)
    res = {"measured_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "tables": {}}
    for t in ("AbstractInsights_CL", "AbstractRules_CL", "AbstractVolume_CL", "AbstractMttx_CL"):
        n = query(ws["customerId"], f"{t} | summarize Rows = count(), Polls = dcount(bin(TimeGenerated, 1m)), First = min(TimeGenerated), Last = max(TimeGenerated)")
        sample = query(ws["customerId"], f"{t} | take 1")
        res["tables"][t] = {"summary": n, "sample_row": sample}
        print(t, json.dumps(n))
    res["sentinel_health"] = query(ws["customerId"], "SentinelHealth | where SentinelResourceName has 'AbstractApi' | project TimeGenerated, SentinelResourceName, Status, Description | order by TimeGenerated desc | take 20")
    Path(out).write_text(json.dumps(res, indent=1) + "\n")


def gone(rg, wsn, out):
    ws_rid = f"/subscriptions/{SUB}/resourceGroups/{rg}/providers/Microsoft.OperationalInsights/workspaces/{wsn}"
    res = {"measured_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "reads": []}
    paths = [f"{ws_rid}/providers/Microsoft.SecurityInsights/dataConnectors/{n}?api-version=2023-02-01-preview" for n in NAMES.values()]
    paths += [f"/subscriptions/{SUB}/resourceGroups/{rg}/providers/Microsoft.Insights/dataCollectionRules/{api.DCR_NAME}?api-version=2022-06-01",
              f"/subscriptions/{SUB}/resourceGroups/{rg}/providers/Microsoft.Insights/dataCollectionEndpoints/abstract-api-dce?api-version=2022-06-01",
              f"/subscriptions/{SUB}/resourcegroups/{rg}?api-version=2021-04-01"]
    for p in paths:
        s, body = arm("GET", p)
        code = body.get("error", {}).get("code") if isinstance(body, dict) else (json.loads(body).get("error", {}).get("code") if body.strip().startswith("{") else body[:120])
        res["reads"].append({"GET": p, "status": s, "error_code": code})
        print(s, code, p.split("?")[0].split("/")[-1])
    Path(out).write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "connect":
        w = int(sys.argv[sys.argv.index("--window") + 1]) if "--window" in sys.argv else None
        connect(sys.argv[2], sys.argv[3], sys.argv[4], w)
    elif cmd == "count":
        count(sys.argv[2], sys.argv[3], sys.argv[4])
    elif cmd == "gone":
        gone(sys.argv[2], sys.argv[3], sys.argv[4])
