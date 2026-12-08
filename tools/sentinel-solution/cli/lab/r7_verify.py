#!/usr/bin/env python3
"""Read-back and arrival for the Round 7 template deployment proof (r7_deploy.sh).
  r7_verify.py readback   GET every resource the pre-deploy what-if said it creates, plus the playbooks' role grants
  r7_verify.py post       three rows to the main rule as the throwaway app, with a one-hour secret held in memory and removed
  r7_verify.py count M    the rows carrying marker M in AbstractEventLogs_CL
"""
import concurrent.futures as cf, datetime as dt, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request, uuid
from collections import Counter
from pathlib import Path
D = Path(__file__).resolve().parent / "runs" / os.environ.get("R7_RUN", "r7-deploy")
S = dict(l.split("=", 1) for l in (D / "state.env").read_text().split())
RG, WS = S["RG"], S["WS"]


def az(*a):
    r = subprocess.run(["az", *a, "-o", "json"], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"az {' '.join(a[:3])}: {r.stderr[-900:]}")
    return json.loads(r.stdout) if r.stdout.strip() else None


def token(res):
    return az("account", "get-access-token", "--resource", res)["accessToken"]


VER = [("diagnosticSettings", "2021-05-01-preview"), ("roleAssignments", "2022-04-01"), ("Microsoft.SecurityInsights", "2024-09-01"),
       ("dataCollection", "2023-03-11"), ("workbooks", "2023-06-01"), ("workspaces/[^/]+/tables", "2022-10-01"), ("savedSearches", "2020-08-01"),
       ("OperationalInsights/workspaces", "2022-10-01"), ("Microsoft.Logic", "2019-05-01"), ("Microsoft.Web", "2016-06-01"),
       ("userAssignedIdentities", "2023-01-31"), ("deploymentScripts", "2023-08-01")]


def kind(i):
    return "/".join(p.split("/")[0] + "/" + "/".join(p.split("/")[1::2]) for p in i.split("/providers/")[1:])


def get(i, tok, ver=None):
    ver = ver or next(v for k, v in VER if re.search(k, i))
    for _ in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"https://management.azure.com{i}?api-version={ver}", headers={"Authorization": "Bearer " + tok}), timeout=60) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            b = e.read().decode(errors="replace")
            if e.code in (429, 500, 502, 503):
                time.sleep(5); continue
            return e.code, b[:300]
    return e.code, b[:300]


def readback():
    tok = token("https://management.azure.com")
    ids = [c["resourceId"] for c in json.loads((D / "whatif.json").read_text())["changes"] if c["changeType"] == "Create"]
    with cf.ThreadPoolExecutor(8) as ex:
        res = dict(zip(ids, ex.map(lambda i: get(i, tok), ids)))
    ok = {i for i, (s, _) in res.items() if s == 200}
    want, have = Counter(map(kind, ids)), Counter(map(kind, ok))
    for k in sorted(want):
        print(f"{have[k]:3} of {want[k]:3}  {k}")
    for i in ids:
        if i not in ok:
            print("MISSING", i.split("/resourceGroups/")[1], res[i])
    base = f"/subscriptions/{ids[0].split('/')[2]}/resourceGroups/{RG}"
    w = f"{base}/providers/Microsoft.OperationalInsights/workspaces/{WS}"
    ra = az("role", "assignment", "list", "--scope", w)
    n = 0
    for p in ("Abstract-Enrich-Incident", "Abstract-Verdict", "Abstract-Tune-At-Source"):
        pid = get(f"{base}/providers/Microsoft.Logic/workflows/{p}", tok)[1]["identity"]["principalId"]
        roles = [x["roleDefinitionName"] for x in ra if x["principalId"] == pid]
        n += bool(roles); print("playbook grant", p, roles)
    print(f"TOTAL {len(ok) + n} of {len(ids) + 3}")
    st = lambda i: res[next(x for x in ids if x.endswith(i))][1]
    for i in ids:
        b = res[i][1]
        if not isinstance(b, dict): continue
        p = b.get("properties", {})
        if "/dataCollectionEndpoints/" in i or re.search("dataCollectionRules/[^/]+$", i):
            print("DCE/DCR", b["name"], p.get("provisioningState"), p.get("immutableId", ""), len(p.get("dataFlows", [])), "flows")
        if "/tables/" in i: print("table", b["name"], p.get("provisioningState"), p.get("plan"), len((p.get("schema") or {}).get("columns", [])), "columns")
        if "/alertRules/" in i: print("analytics rule", b["name"], p["displayName"], "enabled", p["enabled"])
        if "/workbooks/" in i: print("workbook", p.get("displayName"))
        if "/savedSearches/" in i: print("saved search", b["name"])
        if "/workflows/" in i: print("playbook", b["name"], p["state"])
        if "/automationRules/" in i:
            t = p["triggeringLogic"]
            print("automation rule", p["displayName"], "enabled", t["isEnabled"], "order", p["order"], "| rules",
                  [v.split("/")[-1] for c in t["conditions"] for v in c["conditionProperties"].get("propertyValues", []) if "/alertRules/" in v])


def post():
    app = az("ad", "app", "show", "--id", S["AID"])
    tenant = az("account", "show")["tenantId"]
    end = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    g = f"https://graph.microsoft.com/v1.0/applications/{app['id']}"
    pw = az("rest", "--method", "POST", "--url", g + "/addPassword", "--body", json.dumps({"passwordCredential": {"displayName": "r7 proof (temporary)", "endDateTime": end}}))
    print("temporary secret added, keyId", pw["keyId"], dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
    try:
        form = urllib.parse.urlencode({"client_id": S["AID"], "client_secret": pw["secretText"], "grant_type": "client_credentials", "scope": "https://monitor.azure.com/.default"}).encode()
        for k in range(12):
            try:
                with urllib.request.urlopen(f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token", data=form, timeout=60) as r:
                    tok = json.loads(r.read())["access_token"]; break
            except urllib.error.HTTPError as e:
                print("token", e.code, json.loads(e.read()).get("error")); time.sleep(10)
        out = json.loads(max((f for f in D.glob("deploy-*.json") if f.stat().st_size), key=lambda f: f.stat().st_mtime).read_text())["properties"]["outputs"]
        m = "abs-r7-proof-" + uuid.uuid4().hex[:8]; now = dt.datetime.now(dt.timezone.utc).isoformat()
        rows = [{"timestamp": now, "ingested_time": now, "id": f"{m}-{i}", "message": f"{m} row {i} of 3", "severity": "low"} for i in (1, 2, 3)]
        u = f"{out['dataCollectionEndpointUrl']['value']}/dataCollectionRules/{out['dataCollectionRuleImmutableId']['value']}/streams/{out['logStreamName']['value']}?api-version=2023-01-01"
        for k in range(20):
            try:
                with urllib.request.urlopen(urllib.request.Request(u, json.dumps(rows).encode(), {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}), timeout=60) as r:
                    print("POST as the app ->", r.status, "marker", m, now); break
            except urllib.error.HTTPError as e:
                print("POST ->", e.code, e.read().decode()[:300]); time.sleep(30)
    finally:
        pwid = pw["keyId"]; pw = form = tok = None
        az("rest", "--method", "POST", "--url", g + "/removePassword", "--body", json.dumps({"keyId": pwid}))
        left = [x["keyId"] for x in az("ad", "app", "show", "--id", S["AID"])["passwordCredentials"]]
        print("temporary secret removed, read back absent:", pwid not in left)


def count(m):
    cid = az("monitor", "log-analytics", "workspace", "show", "-g", RG, "-n", WS)["customerId"]
    for k in range(40):
        r = az("monitor", "log-analytics", "query", "-w", cid, "--analytics-query", f"AbstractEventLogs_CL | where message has '{m}' | project TimeGenerated, message, ingested=ingestion_time() | order by message asc")
        if len(r) >= 3: break
        time.sleep(20)
    print(dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), len(r), "rows in AbstractEventLogs_CL")
    for x in r: print(" ", x["TimeGenerated"], x["message"], "ingested", x["ingested"])


{"readback": readback, "post": post}.get(sys.argv[1], lambda: count(sys.argv[2]))()
