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
import datetime as dt, json, os, subprocess, sys, time, urllib.error, urllib.parse, urllib.request, uuid
from pathlib import Path
HERE = Path(__file__).resolve().parent
LOG = HERE / "created-objects.md"
# TENANT=qa1 (round 6 QA1 plan, row 5) uses QA1 and the collector made by the 'collector' command, whose id (never its
# token) is kept in qa1-arrival.json; the default stays the ACME source of the original run.
TENANT = os.environ.get("TENANT", "acme")
SOURCE_INT = "default.http_collector.1_0_0"
if TENANT == "qa1":
    BASE, VA, ME, KEYACCT, WHERE = "https://api.qa1.abstractsecurity.dev", "IXu3wzoGTW", "_RRkXAdxhO", "profile:QA:api_key", "QA1 (IXu3wzoGTW)"
    STATE = HERE / "qa1-arrival.json"
    SOURCE = json.loads(STATE.read_text())["source"] if STATE.exists() else ""
else:
    BASE, VA, ME, KEYACCT, WHERE = "https://api.abstractsecurity.app", "k5ZkaL1zrx", "Uy0c5wHZ0k", "profile:acme:api_key", "ACME (k5ZkaL1zrx)"
    SOURCE = "hwrpS0N8U5kFfFpJg9chV"


def key():
    return subprocess.run(["security", "find-generic-password", "-s", "abstract-integrations-lab", "-a", KEYACCT, "-w"],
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
        log(WHERE, f"route {r.get('nanoid')}: source {SOURCE} (mine) to destination {dest} '{d['name']}' (Matt's approval, relayed by the coordinator)", "created, KEPT")
        if TENANT == "qa1":
            st = json.loads(STATE.read_text()); st["route"] = r.get("nanoid"); STATE.write_text(json.dumps(st, indent=1) + "\n")


def collector(name):
    """QA1 row 5: create my own HTTP collector. The token is generated here and never printed or written."""
    assert TENANT == "qa1", "collector is for TENANT=qa1 only"
    assert not SOURCE, f"a collector is already recorded in {STATE.name}: {SOURCE}"
    s, lst = abstract("GET", "/v2/configurations/?page_size=200&name=" + urllib.parse.quote(name))
    items = (lst.get("items") or lst.get("data") or []) if isinstance(lst, dict) else []
    assert not [c for c in items if c.get("name") == name], f"a configuration named {name} exists already"
    bnd = uuid.uuid4().hex
    fields = {"name": name, "integration_id": SOURCE_INT, "parameters": json.dumps({"token": str(uuid.uuid4())}), "active": "true", "store_raw_event": "true", "vendor_account_id": VA}
    body = b"".join(f'--{bnd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()) + f"--{bnd}--\r\n".encode()
    fields = None
    req = urllib.request.Request(BASE + "/v2/configurations/", method="POST", data=body,
                                 headers={"Authorization": "Bearer " + key(), "X-AS-Vendor-Account-ID": VA, "Content-Type": f"multipart/form-data; boundary={bnd}"})
    body = None
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            s, c = r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise SystemExit(f"POST /v2/configurations/ HTTP {e.code}: {e.read().decode(errors='replace')[-400:]}")
    c = c.get("data", c)
    cid = c.get("nanoid") or c.get("id")
    print("POST /v2/configurations/", s, cid, c.get("name"), "active", c.get("active"), "created_by", c.get("created_by"))
    STATE.write_text(json.dumps({"source": cid, "name": name}, indent=1) + "\n")
    log(WHERE, f"HTTP collector source {cid} '{name}' (row 5 of the QA1 plan; token generated in-process, never printed)", "created, KEPT")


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
    if c == "collector":
        collector(a[0])
    elif c == "route":
        route(a[0])
    elif c == "send":
        send(a[0], int(a[1]) if len(a) > 1 else 5)
    elif c == "direct":
        direct(a[0], a[1], int(a[2]) if len(a) > 2 else 3)
    elif c == "count":
        count(*a)
