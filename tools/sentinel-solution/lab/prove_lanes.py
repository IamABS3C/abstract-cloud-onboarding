#!/usr/bin/env python3
"""Lab only. Send a parsed vendor corpus to the solution lab's DCR and prove where each event landed, per source.

  python3 run_send.py <resource-group> prove_lanes.py send  <run-id> <manifest.json> [--sets a,b]  (lab credentials in the env)
  python3 prove_lanes.py count <workspace-customer-id> <manifest.json> <results.json> [--wait-minutes 25]
  python3 prove_lanes.py proof <results.json> <proof.json> <evidence-path>                (merge passing sources into proof.json)
  python3 prove_lanes.py sets                                                             (list the sets and their provenance)

send   shapes each parsed event the way the managed destination does (timestamp = @timestamp, acs_type = type,
       acs_resource_* from resource), stamps a unique id <run>-<token>-<n> and data_stream.dataset = <run>, sets every
       envelope time to now and, unless the set is a control, every raw time a lane reads inside event.original
       (retime.py: CloudTrail eventTime, Okta published; the lanes take only the last 2 days), POSTs in batches and
       records each event and the HTTP status of its batch in the manifest. Secrets come from the environment and are
       never printed. --sets picks the sets to send (default: the ones before J0, DEFAULT_SETS).
count  polls every 60 s (until-loop, at most --wait-minutes) until every sent event is found in some table, then
       prints, per source, where its events landed. Keys: the event id for AbstractEventLogs_CL, every ASim table and
       AbstractLake_CL (Auxiliary plan, read through /search); the raw line for Syslog (SyslogMessage and ProcessName
       both inside event.original, exact TimeGenerated); AWSCloudTrail by AwsEventId (the record's eventID) and OktaV2_CL
       by EventOriginalUid (the record's uuid), each at the exact retimed TimeGenerated, so a live feed into the same
       table is never counted; OktaV2_CL rows with an empty EventOriginalUid ingested after the send are counted
       separately (a record that is not an Okta System Log entry has no uuid). CommonSecurityLog and
       CrowdStrikeHostsV2_CL have no per-event key and are counted as rows for the send window. DCRLogErrors since the send.
proof  writes a proof.json entry for a source only when every event landed in the recommended option's table and none was
       refused; a source that fails is listed and left out.

What a source is (SETS): the slice of the corpus that is that source. Nothing is duplicated to reach a count.
"""
import collections
import datetime as dt
import glob
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import retime  # noqa: E402

PARSED = os.path.join(os.environ.get("ABSTRACT_CUSTOMER_OS", os.path.expanduser("~/Documents/GitHub/abstract-customer-os")),
                      "report-output/sentinel-destination-2026-11-07/simulation/corpus/base/parsed")
# Org-repo sample_data run through the repo's own parser (parsed_output). Read only, at send time, never copied here.
# Its provenance is unverified (no capture date, no source tenant), so a proof that rests on it says so.
ORG_REPO = os.environ.get("ABSTRACT_INTEGRATIONS", os.path.expanduser("~/Documents/GitHub/abstract-integrations"))
STREAM = "Custom-AbstractEventLogs_CL"
DENY = re.compile(r"caesars|sequoia(?! \(\d)|yum ?brands|oceanfirst|onemain|one main|plains|\bjuul\b|\bbmc\b|north ?american bancard", re.I)
ASIM = ["ASimAuditEventLogs", "ASimAuthenticationEventLogs", "ASimDnsActivityLogs", "ASimFileEventLogs", "ASimNetworkSessionLogs",
        "ASimProcessEventLogs", "ASimRegistryEventLogs", "ASimWebSessionLogs", "ASimAlertEventLogs", "ASimDhcpEventLogs",
        "ASimUserManagementActivityLogs"]


def _has_process(e):
    p = e.get("process") or {}
    return any(p.get(k) for k in ("name", "executable", "command_line"))


def _is_dns(e):
    return str((e.get("network") or {}).get("protocol", "")).lower() == "dns"


def _docs(path):
    """Every JSON document in a file: one object, an array, or several concatenated (the org repo's parsed_output)."""
    text, dec, i, out = open(path, encoding="utf-8").read(), json.JSONDecoder(), 0, []
    while True:
        m = re.search(r"\S", text[i:])
        if not m:
            return out
        i += m.start()
        obj, i = dec.raw_decode(text, i)
        out += obj if isinstance(obj, list) else [obj]


def corpus(name):
    """The simulation corpus: the QA1 managed parser's output over each vendor's sample, read back from QA1."""
    return lambda: [json.loads(l) for l in open(os.path.join(PARSED, name + ".jsonl"), encoding="utf-8") if l.strip()]


def qa1(*names):
    """QA1 captures in the simulation corpus (corpus/base/qa1): events read back from QA1 with event.original kept."""
    base = os.path.join(os.path.dirname(PARSED), "qa1")
    return lambda: [json.loads(l) for n in names for l in open(os.path.join(base, n + ".jsonl"), encoding="utf-8") if l.strip()]


LEARN = "Microsoft Learn documented sample, not a capture (envelope: vendor, product and type only)"


def learn_sample(name, **envelope):
    """A vendor-documented sample record kept in fixtures/ with its source, wrapped in the smallest Abstract envelope."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", name)
    return lambda: [dict(envelope, type="event", event={"original": json.load(open(path))["xml"]})]


def first(loader, n):
    return lambda: loader()[:n]


def org_repo(integration):
    return lambda: [e for f in sorted(glob.glob(os.path.join(ORG_REPO, integration, "parsed_output", "*"))) for e in _docs(f)]


def _vendor(name):
    return lambda e: str(e.get("vendor", "")).lower() == name


ALL = lambda e: True  # noqa: E731
CORPUS = "simulation corpus (QA1 managed parser over captured samples)"
ORG = "org-repo sample_data through the repo parser (provenance unverified)"

# source id -> [(token, loader, keep, retime raw times, provenance)]; the token is part of the event id
SETS = {
    "crowdstrike-process": [("csproc", corpus("falcon"), _has_process, True, CORPUS)],
    "zscaler": [("zscaler", corpus("zscaler"), ALL, True, CORPUS)],
    "netskope": [("netskope", corpus("netskope"), ALL, True, CORPUS)],
    "squid": [("squid", corpus("squid"), ALL, True, CORPUS)],
    "infoblox-dns": [("ibdns", corpus("infoblox"), _is_dns, True, CORPUS)],
    # Every other corpus no Microsoft table was built for: the rest of the CrowdStrike feed, Cisco Umbrella, ISC BIND.
    "everything-else": [("else-falcon", corpus("falcon"), lambda e: not _has_process(e), True, CORPUS),
                        ("else-umbrella", corpus("umbrella"), ALL, True, CORPUS), ("else-bind", corpus("bind"), ALL, True, CORPUS)],
    # J0. The Okta lane must take the System Log record and nothing else Okta sends; the CloudTrail lane must take a
    # replayed record once its eventTime is moved to the send time, and the control (same records, raw time kept) shows why.
    "okta-system-log": [("oktasys", corpus("okta"), _vendor("okta"), True, CORPUS)],
    "okta-user": [("oktauser", org_repo("okta_user"), ALL, True, ORG)],
    "okta-access-gateway": [("oktaoag", org_repo("okta_access_gateway"), ALL, True, ORG)],
    "cloudtrail": [("ct", corpus("cloudtrail"), _vendor("aws"), True, CORPUS)],
    "cloudtrail-raw-time-kept": [("ctraw", corpus("cloudtrail"), _vendor("aws"), False, CORPUS)],
    "cloudtrail-findings": [("ctfind", corpus("cloudtrail"), lambda e: not _vendor("aws")(e), True, CORPUS)],
}
QA1 = "QA1 capture (simulation corpus qa1/, event.original as QA1 stored it)"
# J2. Each set is sent to its lane family's own rule (run_send.py --dcr abstract-dcr-<family>): FAMILY_OF says which.
SETS.update({
    "fdr": [("fdr", qa1("crowdstrike_fdr"), ALL, True, QA1)],
    "windows": [("win", qa1("windows_4624", "windows_4625", "windows_4672", "windows_4688"), ALL, True, QA1)],
    "vpcflow": [("vpc", corpus("vpcflow"), ALL, True, CORPUS)],
    "zscaler-web": [("zsweb", corpus("zscaler"), ALL, True, CORPUS)],
    "syslog-appliances": [("bind", corpus("bind"), ALL, True, CORPUS),
                          ("sophos", first(org_repo("sophos_firewall"), 40), ALL, True, ORG),
                          ("veeam", first(org_repo("veeam_backup"), 40), _vendor("veeam"), True, ORG)],
    "umbrella": [("umb", corpus("umbrella"), ALL, True, CORPUS)],
    # No captured 1102 exists; Microsoft's documented sample (fixtures/windows-event-1102.learn.json) stands in, labelled so.
    "windows-1102": [("w1102", learn_sample("windows-event-1102.learn.json", vendor="Microsoft", product="Windows"), ALL, True, LEARN)],
})
FAMILY_OF = {"fdr": "endpoint", "windows": "windows", "windows-1102": "windows", "vpcflow": "cloud", "cloudtrail": "cloud", "zscaler-web": "csl",
             "syslog-appliances": "syslog", "umbrella": "saas", "okta-system-log": "saas"}
DEFAULT_SETS = ["crowdstrike-process", "zscaler", "netskope", "squid", "infoblox-dns", "everything-else"]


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
    if isinstance(res, list):          # some parsers write a list of resources; the columns take the first one
        res = res[0] if res and isinstance(res[0], dict) else {}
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


def cmd_send(run, manifest_path, names=None):
    names = names or DEFAULT_SETS
    unknown = [n for n in names if n not in SETS]
    if unknown:
        print(f"unknown sets {unknown}; known: {sorted(SETS)}")
        return 2
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    when = retime.parse_now(now)
    events, meta, skipped = [], {}, collections.Counter()
    for source in names:
        for tok, load, keep, move_raw_time, provenance in SETS[source]:
            for n, e in enumerate(x for x in load() if keep(x)):
                if DENY.search(json.dumps(e)):
                    skipped[source] += 1
                    continue
                original = str((e.get("event") or {}).get("original", ""))
                fired = retime.retime_raw(original, when)[1] if move_raw_time else []
                s = shape(retime.retime_event(e, when) if move_raw_time else e, run, tok, n, now)
                events.append(s)
                meta[s["id"]] = {"source": source, "token": tok, "provenance": provenance, "original": str((s.get("event") or {}).get("original", "")),
                                 "recordid": str((e.get("ext") or {}).get("recordid", "")),
                                 "retimed": fired, "category": (e.get("event") or {}).get("category"), "vendor": e.get("vendor"),
                                 "product": e.get("product"), "type": e.get("type"), "status": None}
    if skipped:
        print(f"skipped (customer name in the record): {dict(skipped)}")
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
    # Vendor tables keyed by the record's own id at the exact retimed time, so the lab's live feed is never counted.
    for table, column, field, at in (("AWSCloudTrail", "AwsEventId", "eventID", sent[:19] + "Z"), ("OktaV2_CL", "EventOriginalUid", "uuid", sent)):
        rows = query(ws, f"{table} {after} | where TimeGenerated == datetime({at}) | summarize n = count() by k = tolower(tostring({column}))")
        if rows is None:
            errors.append(table)
        hits = {r["k"]: int(r["n"]) for r in rows or [] if r["k"]}
        for i, m in ev.items():
            key = str(_raw_json(m["original"]).get(field, "")).lower()
            if key and hits.get(key, 0) > 0 and m.get("retimed"):
                hits[key] -= 1
                where[i].add(table)
    for table, kql, key_of in KEYED:
        wanted = {i: key_of(dict(m, id=i)) for i, m in ev.items()}
        wanted = {i: k for i, k in wanted.items() if k}
        if not wanted:
            continue
        rows = query(ws, f"{kql(after, run, wanted)}")
        if rows is None:
            errors.append(table)
        hits = collections.Counter()
        for r in rows or []:
            hits[(r.get("Type") or table, str(r["k"]).lower())] += int(r.get("n", 1))
        for i, k in wanted.items():
            for (t, key), n in hits.items():
                if key == str(k).lower() and n > 0:
                    hits[(t, key)] -= 1
                    where[i].add(t)
                    break
    unkeyed = query(ws, f"union isfuzzy=true CommonSecurityLog, AWSCloudTrail, OktaV2_CL, CrowdStrikeHostsV2_CL, Syslog {after} "
                        f"| summarize n = count() by Type") or []
    syslog_rows = sum(int(r["n"]) for r in unkeyed if r["Type"] == "Syslog")
    counts = {r["Type"]: int(r["n"]) for r in unkeyed}
    # An OktaV2_CL row with no uuid came from a record that is not an Okta System Log entry. The live feed sends only
    # System Log records (every OktaV2_CL row before this run has one), so rows like this after the send are this run's.
    empty = query(ws, f"OktaV2_CL {after} | where isempty(EventOriginalUid) | count")
    counts["OktaV2_CL rows with no EventOriginalUid"] = int(empty[0]["Count"]) if empty else (None if empty is None else 0)
    return where, errors, counts, syslog_rows


def _tokens(raw):
    """The fields of a quoted CSV line, RFC 4180: a doubled quote inside a field is one quote."""
    return [t.replace('""', '"') for t in re.findall(r'"((?:[^"]|"")*)"', raw)]


def _vpc_key(m):
    f = m["original"].split(" ")
    if m["token"] != "vpc" or len(f) != 14:
        return None
    f = ["" if x == "-" else x for x in f]
    return "|".join([f[2], f[3], f[4], f[5], f[6], f[9], f[13]])


def _umb_key(m, kind):
    t = _tokens(m["original"])
    if m["token"] != "umb" or not t:
        return None
    if kind == "web" and len(t) >= 23 and re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*://", t[7]):
        return f"{t[0]}|{t[7]}|{t[2]}"
    if kind == "dns" and len(t) >= 13 and re.match(r"\d+ \(", t[6]):
        return f"{t[0]}|{t[8]}|{t[3]}"
    if kind == "fw" and len(t) >= 14 and t[4] in ("OUTBOUND", "INBOUND", "BOTH"):
        return f"{t[0]}|{t[7]}|{t[8]}|{t[9]}|{t[10]}"
    return None


def _fdr_asim_names():
    """The event names the crowdstrike-fdr lanes send to an ASim table (Microsoft's routing, in each lane's selection).
    The captures repeat some FDR ids across event types, so only these events are keyed by id in the ASim tables."""
    catalog = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "templates", "azure",
                           "azure-destination-sentinel-solution", "content", "native-lanes.generated.json")
    names = set()
    for lane in json.load(open(catalog))["lanes"]:
        if lane["name"].startswith("crowdstrike-fdr-") and lane["name"] != "crowdstrike-fdr-other":
            names |= set(re.findall(r"'([A-Za-z0-9_]+)'", lane["selectKql"].split(" in (", 1)[1]))
    return names


FDR_ASIM_NAMES = _fdr_asim_names()
ASIM_ALL = "ASimAuditEventLogs, ASimAuthenticationEventLogs, ASimDnsActivityLogs, ASimFileEventLogs, ASimNetworkSessionLogs, " \
           "ASimProcessEventLogs, ASimRegistryEventLogs, ASimUserManagementActivityLogs"
# (table, query builder (after, run, {event id: key}), key of a sent event) for the tables the J2 lanes write. Each row is
# matched to one sent event by a value of the record itself, so a row from any other source can never be counted.
KEYED = [
    ("SecurityEvent", lambda after, run, w: f"SecurityEvent {after} | where EventOriginId startswith '{run}-' | summarize n = count() by k = EventOriginId",
     lambda m: m["id"] if m["token"] in ("win", "w1102") else None),     # EventOriginId carries the Abstract event id
    ("ASim (CrowdStrike FDR)", lambda after, run, w: f"union isfuzzy=true {ASIM_ALL} {after} | where tolower(tostring(EventOriginalUid)) in ("
     + ", ".join("'" + str(k).lower() + "'" for k in set(w.values())) + ") and isempty(tostring(AdditionalFields.AbstractEventId)) "
     "| summarize n = count() by k = tolower(tostring(EventOriginalUid)), Type",
     lambda m: _raw_json(m["original"]).get("id") if m["token"] == "fdr" and _raw_json(m["original"]).get("event_simpleName") in FDR_ASIM_NAMES else None),
    ("AWSVPCFlow", lambda after, run, w: f"AWSVPCFlow {after} | summarize n = count() by k = strcat(InterfaceId, '|', SrcAddr, '|', DstAddr, '|', "
     "tostring(SrcPort), '|', tostring(DstPort), '|', tostring(Bytes), '|', LogStatus)", _vpc_key),
    ("CommonSecurityLog", lambda after, run, w: f"CommonSecurityLog {after} | where DeviceVendor == 'Zscaler' and DeviceProduct == 'NSSWeblog' "
     "| summarize n = count() by k = ExtID", lambda m: m.get("recordid") if m["token"] == "zsweb" else None),
    ("CiscoUmbrellaWebTraffic_CL", lambda after, run, w: f"CiscoUmbrellaWebTraffic_CL {after} | summarize n = count() by k = strcat(Timestamp, '|', Url, '|', InternalClientIp)",
     lambda m: _umb_key(m, "web")),
    ("CiscoUmbrellaDNS_CL", lambda after, run, w: f"CiscoUmbrellaDNS_CL {after} | summarize n = count() by k = strcat(Timestamp, '|', Domain, '|', InternalIp)",
     lambda m: _umb_key(m, "dns")),
    ("CiscoUmbrellaCloudFirewall_CL", lambda after, run, w: f"CiscoUmbrellaCloudFirewall_CL {after} | summarize n = count() by k = strcat(Timestamp, '|', "
     "SourceIp, '|', tostring(SourcePort), '|', DestinationIp, '|', tostring(DestinationPort))", lambda m: _umb_key(m, "fw")),
]


def _raw_json(raw):
    try:
        obj = json.loads(raw)
    except ValueError:
        return {}
    return obj if isinstance(obj, dict) else {}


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
    dcr = query(ws, f"DCRLogErrors | where TimeGenerated > datetime({sent}) - 5m | summarize n = count() by OperationName, tostring(Message), rule = tostring(split(_ResourceId, '/')[-1])")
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
            "provenance": sorted({ev[i].get("provenance", "") for i in ids}),
            "retimed": dict(collections.Counter(r for i in ids for r in ev[i].get("retimed", []))),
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
        sys.exit(cmd_send(a[1], a[2], a[a.index("--sets") + 1].split(",") if "--sets" in a else None))
    if a and a[0] == "sets":
        for name, parts in SETS.items():
            print(f"{name}{' (default)' if name in DEFAULT_SETS else ''}: " + "; ".join(
                f"{tok}: {len([x for x in load() if keep(x)])} events, raw time {'moved' if mv else 'kept'}, {prov}"
                for tok, load, keep, mv, prov in parts))
        sys.exit(0)
    if a and a[0] == "count":
        w = int(a[a.index("--wait-minutes") + 1]) if "--wait-minutes" in a else 25
        sys.exit(cmd_count(a[1], a[2], a[3], w))
    if a and a[0] == "proof":
        sys.exit(cmd_proof(a[1], a[2], a[3]))
    print(__doc__)
    sys.exit(2)
