#!/usr/bin/env python3
"""Round 6 test bed: prove events reach Sentinel, from Abstract (path b) and straight from the app (path a).

  destination_arrival.py route  DEST_ID                  route the ACME HTTP collector I created to destination DEST_ID
  destination_arrival.py send   MARKER [N]               POST N synthetic events, tagged MARKER, to that collector
  destination_arrival.py direct RG MARKER [N]            path a: N events posted to the DCE as the app (client secret
                                                         read from the scratch Key Vault), no Abstract involved
  destination_arrival.py count  RG WS MARKER OUT.json    rows tagged MARKER in AbstractEventLogs_CL, and one sample row

Approved by Matt (relayed by the coordinator, 2026-12-05): route only the smallest feed I created. The source is the ACME HTTP
collector 'Synthetic Scenario Ingest (lab)' (hwrpS0N8U5kFfFpJg9chV), created by mherbert@abstract.security, checked
before any change. The ACME API key comes from the keychain, the collector token from that collector's own configuration,
and the app's client secret from the scratch Key Vault, each inside this process only; none is printed or written.
Every create is appended to created-objects.md as KEPT.
"""
import datetime as dt, json, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path
HERE = Path(__file__).resolve().parent
LOG = HERE / "created-objects.md"
BASE, VA = "https://api.abstractsecurity.app", "k5ZkaL1zrx"
SOURCE, SOURCE_INT, ME = "hwrpS0N8U5kFfFpJg9chV", "default.http_collector.1_0_0", "Uy0c5wHZ0k"


def key():
    return subprocess.run(["security", "find-generic-password", "-s", "abstract-integrations-lab", "-a", "profile:acme:api_key", "-w"],
                          capture_output=True, text=True).stdout.strip()


def abstract(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + key(), "X-AS-Vendor-Account-ID": VA, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[-600:]


def log(where, obj, status):
    with LOG.open("a") as f:
        f.write(f"| {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} | {where} | {obj} | {status} |\n")


def source():
    s, c = abstract("GET", f"/v2/configurations/{SOURCE}")
    assert s == 200, f"source read HTTP {s}"
    assert c["created_by"] == ME, f"the source was created by {c['created_by']}, not me: refusing"
    return c


def route(dest):
    source()
    s, d = abstract("GET", f"/v2/configurations/{dest}")
    assert s == 200 and d["integration_id"].startswith("default.azure_sentinel_destination"), f"destination {dest}: HTTP {s}"
    s, r = abstract("POST", "/v1/routes/", {"source_configuration_id": SOURCE, "destination_configuration_id": dest,
                                           "source_integration_id": SOURCE_INT, "destination_integration_id": d["integration_id"], "enabled": True})
    print("POST /v1/routes/", s, r if s >= 300 else r.get("nanoid"))
    if s < 300:
        log("ACME (k5ZkaL1zrx)", f"route {r.get('nanoid')}: source {SOURCE} 'Synthetic Scenario Ingest (lab)' (mine) to destination {dest} '{d['name']}' (Matt's approval, decision 1b)", "created, KEPT")


def send(marker, n):
    c = source()
    p = c["parameters"]
    url, tok = p.get("url_v2") or p["url"], p["token"]
    sep = "&" if "?" in url else "?"
    ok = 0
    for i in range(n):
        ev = {"message": f"{marker} synthetic event {i + 1} of {n}", "marker": marker, "severity": "low", "product": "abstract-sentinel-r6",
              "@timestamp": dt.datetime.now(dt.timezone.utc).isoformat()}
        req = urllib.request.Request(url + sep + "token=" + urllib.parse.quote(tok), method="POST", data=json.dumps(ev).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                ok += r.status < 300
        except urllib.error.HTTPError as e:
            print("collector refused event", i + 1, "HTTP", e.code)
    print(f"sent {ok} of {n} events tagged {marker} to the collector at {dt.datetime.now(dt.timezone.utc).isoformat()}")


def az(*a):
    r = subprocess.run(["az", *a, "-o", "json"], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"az {' '.join(a[:3])}: {r.stderr[-800:]}")
    return json.loads(r.stdout) if r.stdout.strip() else None


def direct(rg, marker, n):
    s = json.loads((HERE.parents[1] / "cli" / "lab" / "runs" / "r6-cli-acme" / "settings.json").read_text())
    kv, cid = s["keyVault"]["name"], s["identity"]["clientId"]
    tenant = az("account", "show")["tenantId"]
    secret = subprocess.run(["az", "keyvault", "secret", "show", "--vault-name", kv, "-n", s["keyVault"]["clientSecretName"], "--query", "value", "-o", "tsv"],
                            capture_output=True, text=True).stdout.strip()
    assert secret, "no client secret readable in the scratch Key Vault"
    body = urllib.parse.urlencode({"client_id": cid, "client_secret": secret, "grant_type": "client_credentials", "scope": "https://monitor.azure.com/.default"}).encode()
    with urllib.request.urlopen(urllib.request.Request(f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token", data=body), timeout=60) as r:
        tok = json.loads(r.read())["access_token"]
    secret = None
    dcr = az("monitor", "data-collection", "rule", "show", "-g", rg, "-n", s["intake"]["dataCollectionRuleName"])
    dce = az("monitor", "data-collection", "endpoint", "show", "-g", rg, "-n", s["intake"]["dataCollectionEndpointName"])
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    rows = [{"TimeGenerated": now, "message": f"{marker} direct event {i + 1} of {n}", "product": "abstract-sentinel-r6", "severity": "low"} for i in range(n)]
    url = f"{dce['logsIngestion']['endpoint']}/dataCollectionRules/{dcr['immutableId']}/streams/Custom-AbstractEventLogs_CL?api-version=2023-01-01"
    req = urllib.request.Request(url, method="POST", data=json.dumps(rows).encode(), headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            print("DCE POST as the app:", r.status, f"{n} rows tagged {marker}")
    except urllib.error.HTTPError as e:
        print("DCE POST as the app refused:", e.code, e.read().decode(errors="replace")[-400:])


def count(rg, ws, marker, out):
    w = az("monitor", "log-analytics", "workspace", "show", "-g", rg, "-n", ws)
    q = f"AbstractEventLogs_CL | where TimeGenerated > ago(6h) | where tostring(pack_all()) has '{marker}'"
    n = az("monitor", "log-analytics", "query", "-w", w["customerId"], "--timespan", "PT6H", "--analytics-query", q + " | summarize Rows = count(), First = min(TimeGenerated), Last = max(TimeGenerated)")
    sample = az("monitor", "log-analytics", "query", "-w", w["customerId"], "--timespan", "PT6H", "--analytics-query", q + " | take 1")
    res = {"measured_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "marker": marker, "rows": n, "sample_row": sample}
    Path(out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(n))


if __name__ == "__main__":
    c, a = sys.argv[1], sys.argv[2:]
    if c == "route":
        route(a[0])
    elif c == "send":
        send(a[0], int(a[1]) if len(a) > 1 else 5)
    elif c == "direct":
        direct(a[0], a[1], int(a[2]) if len(a) > 2 else 3)
    elif c == "count":
        count(*a)
