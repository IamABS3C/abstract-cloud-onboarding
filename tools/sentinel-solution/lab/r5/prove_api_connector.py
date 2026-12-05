#!/usr/bin/env python3
"""Lab proof of the Abstract API connector (tools/sentinel-ccf/pull) against ACME, in a new scratch resource group.

  prove_api_connector.py setup   RG          create RG, workspace, Sentinel; install pull/mainTemplate.json (the package)
  prove_api_connector.py connect RG [--window 5]   create the DCE, the DCR and tables, then PUT the four pollers fresh
  prove_api_connector.py count   RG OUT.json       rows, distinct ids and poll times per table, against the API's own totals
  prove_api_connector.py teardown RG

The ACME key is read from the keychain inside this process, written only into a 0600 body file in a private temp
directory for one `az rest` call, and deleted in a finally block. It is never printed.
"""
import json, os, subprocess, sys, tempfile, time, urllib.request, datetime as dt
from pathlib import Path
REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "tools" / "sentinel-ccf"))
import api_connector as api  # noqa: E402
SUB = "507fb9e4-adf6-4813-aee4-793198e23390"
LOC = "eastus"
VA, BASE = "k5ZkaL1zrx", "https://api.abstractsecurity.app"
LOG = Path(__file__).resolve().parent / "created-objects.md"
PAGING = False
ZERO_BASED = None   # --zero-based true|false overrides the shipped paging block's zeroBasedIndexing


def az(*a, check=True):
    r = subprocess.run(["az", *a, "-o", "json"], capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(f"az {' '.join(a[:3])} failed: {r.stderr[-1500:]}")
    return json.loads(r.stdout) if r.stdout.strip() else None


def log(where, obj, status):
    with LOG.open("a") as f:
        f.write(f"| {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} | {where} | {obj} | {status} |\n")


def ws_name(rg):
    return f"{rg}-ws"


def setup(rg):
    az("group", "create", "-n", rg, "-l", LOC, "--tags", "purpose=abstract-r5-assessment-lab")
    log("Azure lab subscription", f"scratch group {rg}", "created")
    ws = az("monitor", "log-analytics", "workspace", "create", "-g", rg, "-n", ws_name(rg), "-l", LOC)
    rid = ws["id"]
    az("rest", "--method", "put", "--url", f"https://management.azure.com{rid}/providers/Microsoft.SecurityInsights/onboardingStates/default?api-version=2024-03-01",
       "--body", "{\"properties\":{}}")
    pkg = REPO / "tools" / "sentinel-ccf" / "pull" / "mainTemplate.json"
    d = az("deployment", "group", "create", "-g", rg, "-n", "abstract-api-connector-package", "--template-file", str(pkg),
           "--parameters", f"workspace={ws_name(rg)}", f"workspace-location={LOC}")
    print(json.dumps({"workspace": rid, "customerId": ws["customerId"], "package": d["properties"]["provisioningState"]}))


def materialise(obj, ws_rid, dce_rid):
    t = json.dumps(obj)
    t = t.replace('"[variables(\'workspaceResourceId\')]"', json.dumps(ws_rid)).replace('"[variables(\'dataCollectionEndpointId1\')]"', json.dumps(dce_rid))
    t = t.replace('"[parameters(\'workspace-location\')]"', json.dumps(LOC))
    return json.loads(t)


def connect(rg, window):
    ws = az("monitor", "log-analytics", "workspace", "show", "-g", rg, "-n", ws_name(rg))
    dce = az("rest", "--method", "put", "--url", f"https://management.azure.com/subscriptions/{SUB}/resourceGroups/{rg}/providers/Microsoft.Insights/dataCollectionEndpoints/abstract-api-dce?api-version=2022-06-01",
             "--body", json.dumps({"location": LOC, "properties": {}}))
    tables = [materialise(t, ws["id"], dce["id"]) for t in api.TABLES]
    for t in tables:
        az("rest", "--method", "put", "--url", f"https://management.azure.com{ws['id']}/tables/{t['name']}?api-version=2022-10-01",
           "--body", json.dumps({"properties": t["properties"]}))
    dcr_doc = materialise(api.DCR, ws["id"], dce["id"])
    time.sleep(20)
    dcr = az("rest", "--method", "put", "--url", f"https://management.azure.com/subscriptions/{SUB}/resourceGroups/{rg}/providers/Microsoft.Insights/dataCollectionRules/{api.DCR_NAME}?api-version=2022-06-01",
             "--body", json.dumps({"location": LOC, "properties": dcr_doc["properties"]}))
    immutable, endpoint = dcr["properties"]["immutableId"], dce["properties"]["logsIngestion"]["endpoint"]
    key = subprocess.run(["security", "find-generic-password", "-a", "profile:acme:api_key", "-w"], capture_output=True, text=True).stdout.strip()
    tmp = tempfile.mkdtemp(prefix="abs-r5-")
    try:
        for k in (["rules"] if PAGING else api.REQUESTS):
            p = api.poller(k, window)
            if PAGING:   # the paging probe as of evidence 363 (name order, zero-based by default): kept to reproduce the old failure
                p["properties"]["request"]["queryParameters"] = {"sort_by": "name", "sort_order": "ASC"}
                p["properties"]["paging"] = {"pagingType": "CountBasedPaging", "pageNumberParaName": "page_number", "pageSize": 500,
                                             "pageSizeParameterName": "page_size"}
                # attempt 1 also set totalResultsJsonPath $.total_count and pageNumberJsonPath $.page_number: refused at create,
                # "Missing PageCountPath from config" (RES40002); the Abstract API returns no page count.
            if ZERO_BASED is not None and "paging" in p["properties"]:   # one change per test: flip zeroBasedIndexing only
                p["properties"]["paging"]["zeroBasedIndexing"] = ZERO_BASED
            text = json.dumps(p["properties"])
            text = (text.replace("[[parameters('apiKey')]", key).replace("[[parameters('vendorAccountId')]", VA)
                    .replace("[[concat(parameters('baseUrl'), '", BASE).replace("')]\"", "\"")
                    .replace("[[parameters('dcrConfig').dataCollectionEndpoint]", endpoint)
                    .replace("[[parameters('dcrConfig').dataCollectionRuleImmutableId]", immutable))
            body = {"kind": "RestApiPoller", "properties": json.loads(text)}
            f = os.path.join(tmp, f"{k}.json")
            fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as h:
                json.dump(body, h)
            name = f"AbstractApi{k.capitalize()}{'Paging' if PAGING else ''}Lab"
            r = subprocess.run(["az", "rest", "--method", "put", "--url",
                                f"https://management.azure.com{ws['id']}/providers/Microsoft.SecurityInsights/dataConnectors/{name}?api-version=2023-02-01-preview",
                                "--body", f"@{f}", "-o", "none"], capture_output=True, text=True)
            os.remove(f)
            print(k, "created" if r.returncode == 0 else "REFUSED: " + r.stderr.replace(key, "<key>")[-800:])
    finally:
        for x in os.listdir(tmp):
            os.remove(os.path.join(tmp, x))
        os.rmdir(tmp)
    print(json.dumps({"dcr_immutable_id": immutable, "dce": endpoint, "window_min": window,
                      "connected_utc": dt.datetime.now(dt.timezone.utc).isoformat()}))


def count(rg, out):
    ws = az("monitor", "log-analytics", "workspace", "show", "-g", rg, "-n", ws_name(rg))
    q = """union isfuzzy=true
 (AbstractInsights_CL | summarize Rows = count(), Distinct = dcount(InsightId_s), Polls = dcount(bin(TimeGenerated, 1m)), First = min(TimeGenerated), Last = max(TimeGenerated) | extend Table = 'AbstractInsights_CL'),
 (AbstractRules_CL | summarize Rows = count(), Distinct = dcount(RuleId_s), Polls = dcount(bin(TimeGenerated, 1m)), First = min(TimeGenerated), Last = max(TimeGenerated) | extend Table = 'AbstractRules_CL'),
 (AbstractVolume_CL | summarize Rows = count(), Distinct = dcount(strcat(Metric_s, Hour_t)), Polls = dcount(bin(TimeGenerated, 1m)), First = min(TimeGenerated), Last = max(TimeGenerated) | extend Table = 'AbstractVolume_CL'),
 (AbstractMttx_CL | summarize Rows = count(), Distinct = count(), Polls = dcount(bin(TimeGenerated, 1m)), First = min(TimeGenerated), Last = max(TimeGenerated) | extend Table = 'AbstractMttx_CL'),
 (ASimAlertEventLogs | summarize Rows = count(), Distinct = dcount(AlertId), Polls = dcount(bin(TimeGenerated, 1m)), First = min(TimeGenerated), Last = max(TimeGenerated) | extend Table = 'ASimAlertEventLogs')
| project Table, Rows, Distinct, Polls, First, Last"""
    rows = az("monitor", "log-analytics", "query", "-w", ws["customerId"], "--timespan", "P2D", "--analytics-query", q)
    perpoll = az("monitor", "log-analytics", "query", "-w", ws["customerId"], "--timespan", "P2D", "--analytics-query",
                 "union withsource=T AbstractInsights_CL, AbstractRules_CL, AbstractVolume_CL, AbstractMttx_CL | summarize Rows = count() by T, Poll = bin(TimeGenerated, 1m) | order by T asc, Poll asc")
    health = az("monitor", "log-analytics", "query", "-w", ws["customerId"], "--timespan", "P2D", "--analytics-query",
                "union isfuzzy=true SentinelHealth, (datatable(TimeGenerated:datetime)[]) | project TimeGenerated, SentinelResourceName = column_ifexists('SentinelResourceName',''), Status = column_ifexists('Status',''), Description = column_ifexists('Description',''), OperationName = column_ifexists('OperationName','') | order by TimeGenerated desc | take 30", check=False)
    body = {"measured_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "workspace": ws["id"], "tables": rows, "rows_per_poll": perpoll,
            "sentinel_health": health,
            "api_totals_same_time": api_totals()}
    Path(out).write_text(json.dumps(body, indent=1) + "\n")
    print(json.dumps(rows, indent=1))


def api_totals():
    key = subprocess.run(["security", "find-generic-password", "-a", "profile:acme:api_key", "-w"], capture_output=True, text=True).stdout.strip()
    def get(p):
        req = urllib.request.Request(BASE + p, headers={"Authorization": "Bearer " + key, "x-as-vendor-account-id": VA})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())
    return {"insights_total_count": get("/v1/insights/?page_size=1")["metadata"]["total_count"],
            "insights_newest_1000_distinct": len({i["id"] for i in get("/v1/insights/?page_size=1000&sort=-created_at")["insights"]}),
            "rules_total_count": get("/v3/rules/?page_size=1")["total_count"]}


def teardown(rg):
    az("group", "delete", "-n", rg, "--yes")
    gone = subprocess.run(["az", "group", "exists", "-n", rg], capture_output=True, text=True).stdout.strip()
    log("Azure lab subscription", f"scratch group {rg}", f"deleted (az group exists: {gone})")
    print("exists:", gone)


if __name__ == "__main__":
    cmd, rg = sys.argv[1], sys.argv[2]
    if cmd == "setup":
        setup(rg)
    elif cmd == "connect":
        PAGING = "--paging" in sys.argv
        if "--zero-based" in sys.argv:
            ZERO_BASED = sys.argv[sys.argv.index("--zero-based") + 1] == "true"
        w = int(sys.argv[sys.argv.index("--window") + 1]) if "--window" in sys.argv else None
        connect(rg, w)
    elif cmd == "count":
        count(rg, sys.argv[3])
    elif cmd == "teardown":
        teardown(rg)
