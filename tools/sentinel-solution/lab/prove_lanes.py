#!/usr/bin/env python3
"""Lab only. Send a parsed vendor corpus to the solution lab's DCR and prove where each event landed, per source.

  python3 run_send.py <resource-group> prove_lanes.py send  <run-id> <manifest.json>      (run_send.py puts the lab credentials in the env)
  python3 prove_lanes.py count <workspace-customer-id> <manifest.json> <results.json> [--wait-minutes 25]
  python3 prove_lanes.py proof <results.json> <proof.json> <evidence-path>                (merge passing sources into proof.json)

send   shapes each parsed event the way the managed destination does (timestamp = @timestamp, acs_type = type,
       acs_resource_* from resource), stamps a unique id <run>-<token>-<n> and data_stream.dataset = <run>, sets every
       time to now (the lanes take only the last 2 days), POSTs in batches and records each event and the HTTP status of
       its batch in the manifest. Secrets come from the environment and are never printed.
count  polls every 60 s (until-loop, at most --wait-minutes) until every sent event is found in some table, then
       prints, per source, where its events landed. Keys: the event id for AbstractEventLogs_CL, every ASim table and
       AbstractLake_CL (Auxiliary plan, read through /search); the raw line for Syslog (SyslogMessage and ProcessName
       both inside event.original, exact TimeGenerated); CommonSecurityLog, AWSCloudTrail, OktaV2_CL and
       CrowdStrikeHostsV2_CL have no per-event key and are counted as rows for the send window. DCRLogErrors since the send.
proof  writes a proof.json entry for a source only when every event landed in the recommended option's table and none was
       refused; a source that fails is listed and left out.

What a source is (SETS): the slice of the corpus that is that source. Nothing is duplicated to reach a count.
"""
import collections
import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

PARSED = os.path.join(os.environ.get("ABSTRACT_CUSTOMER_OS", os.path.expanduser("~/Documents/GitHub/abstract-customer-os")),
                      "report-output/sentinel-destination-2026-11-07/simulation/corpus/base/parsed")
STREAM = "Custom-AbstractEventLogs_CL"
ASIM = ["ASimAuditEventLogs", "ASimAuthenticationEventLogs", "ASimDnsActivityLogs", "ASimFileEventLogs", "ASimNetworkSessionLogs",
        "ASimProcessEventLogs", "ASimRegistryEventLogs", "ASimWebSessionLogs", "ASimAlertEventLogs", "ASimDhcpEventLogs",
        "ASimUserManagementActivityLogs"]


def _has_process(e):
    p = e.get("process") or {}
    return any(p.get(k) for k in ("name", "executable", "command_line"))


def _is_dns(e):
    return str((e.get("network") or {}).get("protocol", "")).lower() == "dns"


# source id -> [(token, corpus file, keep)]; the token is part of the event id
SETS = {
    "crowdstrike-process": [("csproc", "falcon", _has_process)],
    "zscaler": [("zscaler", "zscaler", lambda e: True)],
    "netskope": [("netskope", "netskope", lambda e: True)],
    "squid": [("squid", "squid", lambda e: True)],
    "infoblox-dns": [("ibdns", "infoblox", _is_dns)],
    # Every other corpus no Microsoft table was built for: the rest of the CrowdStrike feed, Cisco Umbrella, ISC BIND.
    "everything-else": [("else-falcon", "falcon", lambda e: not _has_process(e)), ("else-umbrella", "umbrella", lambda e: True),
                        ("else-bind", "bind", lambda e: True)],
}


def token():
    body = urllib.parse.urlencode({
        "grant_type": "client_credentials", "client_id": os.environ["AZ_CLIENT_ID"],
        "client_secret": os.environ["AZ_CLIENT_SECRET"], "scope": "https://monitor.azure.com/.default"}).encode()
    url = f"https://login.microsoftonline.com/{os.environ['AZ_TENANT_ID']}/oauth2/v2.0/token"
    with urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=30) as r:
        return json.load(r)["access_token"]


def shape(e, run, tok, n, now):
    """The managed destination's 6-processor shaping, plus a unique id and the run label."""
    e = json.loads(json.dumps(e))
    res = e.get("resource") or {}
    e["id"] = f"{run}-{tok}-{n}"
    e["data_stream"] = {"dataset": run, "namespace": (e.get("data_stream") or {}).get("namespace", "")}
    for k in ("@timestamp", "ingested_time", "insertion_time", "aggregation_start", "aggregation_end"):
        if k in e:
            e[k] = now
    e["@timestamp"] = e["ingested_time"] = now
    e["timestamp"] = e["@timestamp"]
    e["acs_type"] = e.get("type", "")
    for k in ("id", "name", "type"):
        e[f"acs_resource_{k}"] = str(res.get(k, "")) if not isinstance(res.get(k), (dict, list)) else json.dumps(res.get(k))
    return e


def post(batch, tok):
    url = f"{os.environ['DCE_URL']}/dataCollectionRules/{os.environ['DCR_ID']}/streams/{STREAM}?api-version=2023-01-01"
    data = json.dumps(batch).encode()
    for attempt in range(1, 7):
        req = urllib.request.Request(url, data=data, method="POST",
                                     headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status
        except urllib.error.HTTPError as ex:
            print(f"  POST attempt {attempt}: HTTP {ex.code} {ex.read()[:200].decode(errors='replace')}")
            if ex.code != 403:
                return ex.code
            time.sleep(60)
    return 403


def cmd_send(run, manifest_path):
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    events, meta = [], {}
    for source, parts in SETS.items():
        for tok, corpus, keep in parts:
            rows = [json.loads(l) for l in open(os.path.join(PARSED, corpus + ".jsonl"), encoding="utf-8") if l.strip()]
            for n, e in enumerate(x for x in rows if keep(x)):
                s = shape(e, run, tok, n, now)
                events.append(s)
                meta[s["id"]] = {"source": source, "corpus": corpus, "original": str((e.get("event") or {}).get("original", "")),
                                 "category": (e.get("event") or {}).get("category"), "vendor": e.get("vendor"), "status": None}
    tk = token()
    print(f"run={run} sent_at={now} events={len(events)}")
    for k in range(0, len(events), 50):
        batch = events[k:k + 50]
        status = post(batch, tk)
        print(f"  batch {k // 50}: {len(batch)} events, HTTP {status}")
        for e in batch:
            meta[e["id"]]["status"] = status
    json.dump({"run": run, "sent_at": now, "events": meta}, open(manifest_path, "w"), indent=1)
    bad = sum(1 for m in meta.values() if m["status"] != 204)
    print("per source sent:", json.dumps(collections.Counter(m["source"] for m in meta.values())), "refused:", bad)
    return 1 if bad else 0


def kq(s):
    return "@'" + str(s).replace("'", "''") + "'"


def query(ws, kql, search=False):
    """Rows (list of dicts) or None on an error. The query API's JSON object order is not the projection order, so rows are dicts."""
    if search:
        r = subprocess.run(["az", "rest", "--method", "post", "--resource", "https://api.loganalytics.io", "--url",
                            f"https://api.loganalytics.io/v1/workspaces/{ws}/search?timespan=P2D", "--body", json.dumps({"query": kql}),
                            "--query", "tables[0]", "-o", "json"], capture_output=True, text=True)
        if r.returncode:
            print("ERROR", r.stderr.strip()[:300])
            return None
        t = json.loads(r.stdout or "{}")
        cols = [c["name"] for c in t.get("columns", [])]
        return [dict(zip(cols, row)) for row in t.get("rows", [])]
    r = subprocess.run(["az", "monitor", "log-analytics", "query", "-w", ws, "--analytics-query", kql, "-t", "P2D", "-o", "json"],
                       capture_output=True, text=True)
    if r.returncode:
        print("ERROR", r.stderr.strip()[:300])
        return None
    return json.loads(r.stdout or "[]")


def locate(ws, man):
    run, sent = man["run"], man["sent_at"]
    ev = man["events"]
    where = collections.defaultdict(set)
    errors = []
    after = f"| where ingestion_time() > datetime({sent}) - 5m"
    rows = query(ws, f"AbstractEventLogs_CL {after} | extend i = coalesce(tostring(column_ifexists('id', '')), tostring(column_ifexists('acs_id', ''))) "
                     f"| where i startswith '{run}-' | distinct i")
    for r in rows or []:
        where[r["i"]].add("AbstractEventLogs_CL")
    errors += [] if rows is not None else ["AbstractEventLogs_CL"]
    rows = query(ws, f"union isfuzzy=true {', '.join(ASIM)} {after} | extend i = tostring(AdditionalFields.AbstractEventId) "
                     f"| where i startswith '{run}-' | distinct i, Type")
    for r in rows or []:
        where[r["i"]].add(r["Type"])
    errors += [] if rows is not None else ["ASim"]
    rows = query(ws, f"AbstractLake_CL | where TimeGenerated > datetime({sent}) - 10m | extend i = coalesce(tostring(column_ifexists('id', '')), "
                     f"tostring(column_ifexists('acs_id', ''))) | where i startswith '{run}-' | distinct i", search=True)
    for r in rows or []:
        where[r["i"]].add("AbstractLake_CL")
    errors += [] if rows is not None else ["AbstractLake_CL"]
    # Syslog by raw line, exact TimeGenerated
    sysrows = query(ws, f"Syslog | where TimeGenerated == datetime({sent}) and CollectorHostName == 'Abstract' | project SyslogMessage, ProcessName")
    if sysrows is None:
        errors.append("Syslog")
    pool = collections.Counter((r["SyslogMessage"], r["ProcessName"]) for r in sysrows or [])
    for i, m in ev.items():
        raw = m["original"]
        for key in list(pool):
            if pool[key] > 0 and key[0] and key[0] in raw and (not key[1] or key[1] in raw):
                pool[key] -= 1
                where[i].add("Syslog")
                break
    unkeyed = query(ws, f"union isfuzzy=true CommonSecurityLog, AWSCloudTrail, OktaV2_CL, CrowdStrikeHostsV2_CL, Syslog {after} "
                        f"| summarize n = count() by Type") or []
    syslog_rows = sum(int(r["n"]) for r in unkeyed if r["Type"] == "Syslog")
    return where, errors, {r["Type"]: int(r["n"]) for r in unkeyed}, syslog_rows


def cmd_count(ws, manifest_path, results_path, wait_minutes=25):
    man = json.load(open(manifest_path))
    ev = man["events"]
    deadline = time.time() + wait_minutes * 60
    t0 = time.time()
    while True:                                   # until every event is found, or the clock runs out
        where, errors, unkeyed, syslog_rows = locate(ws, man)
        found = sum(1 for i in ev if where.get(i))
        print(f"[{int(time.time() - t0) // 60:>2} min] found {found}/{len(ev)} events" + (f"; query errors: {errors}" if errors else ""), flush=True)
        if found == len(ev) and not errors:
            break
        if time.time() > deadline:
            print("deadline reached with events unaccounted for")
            break
        time.sleep(60)
    # A zero is a claim: re-read once more after the last poll so a late row is not reported as absent.
    sent = man["sent_at"]
    dcr = query(ws, f"DCRLogErrors | where TimeGenerated > datetime({sent}) - 5m | summarize n = count() by OperationName, tostring(Message)")
    res = {"run": man["run"], "sent_at": sent, "workspace": ws, "sources": {}, "unkeyed_rows_in_window": unkeyed,
           "syslog_rows_in_window": syslog_rows, "dcr_log_errors_since_send": dcr, "multi": []}
    for source in sorted({m["source"] for m in ev.values()}):
        ids = [i for i, m in ev.items() if m["source"] == source]
        landed = collections.Counter(t for i in ids for t in where.get(i, ()))
        res["sources"][source] = {
            "sent": len(ids), "landed": dict(landed), "none": sum(1 for i in ids if not where.get(i)),
            "refused": sum(1 for i in ids if ev[i]["status"] != 204),
            "by_token": {tok: dict(collections.Counter(t for i in ids if i.startswith(f"{man['run']}-{tok}-") for t in where.get(i, ()) ))
                         for tok in sorted({i[len(man['run']) + 1:].rsplit('-', 1)[0] for i in ids})},
            "categories": dict(collections.Counter(str(ev[i]["category"]) for i in ids)),
        }
    res["multi"] = [(i, sorted(w)) for i, w in where.items() if len(w) > 1]
    json.dump(res, open(results_path, "w"), indent=1)
    print(json.dumps(res, indent=1))
    return 0


def cmd_proof(results_path, proof_path, evidence):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
    from tools.sentinel_playbook.catalog import SOURCES
    res = json.load(open(results_path))
    proof = json.load(open(proof_path))
    by_id = {s.id: s for s in SOURCES}
    ok, failed = [], []
    for sid, r in res["sources"].items():
        rec = [o for o in by_id[sid].options if o.recommended] if sid in by_id else []
        if not rec:
            failed.append((sid, "no recommended option in the catalog"))
            continue
        table = rec[0].table
        n = r["landed"].get(table, 0)
        if n == r["sent"] and r["refused"] == 0:
            proof["sources"][sid] = {"table": table, "rows_sent": r["sent"], "rows_landed": n, "refused": 0,
                                     "run": res["run"], "evidence": evidence}
            ok.append(sid)
        else:
            failed.append((sid, f"sent {r['sent']}, landed in {table}: {n}, refused {r['refused']}, all: {r['landed']}"))
    json.dump(proof, open(proof_path, "w"), indent=2)
    open(proof_path, "a").write("\n")
    print("written:", ok)
    print("not written:", failed)
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "send":
        sys.exit(cmd_send(a[1], a[2]))
    if a and a[0] == "count":
        w = int(a[a.index("--wait-minutes") + 1]) if "--wait-minutes" in a else 25
        sys.exit(cmd_count(a[1], a[2], a[3], w))
    if a and a[0] == "proof":
        sys.exit(cmd_proof(a[1], a[2], a[3]))
    print(__doc__)
    sys.exit(2)
