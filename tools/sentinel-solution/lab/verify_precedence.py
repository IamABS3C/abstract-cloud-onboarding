#!/usr/bin/env python3
"""Lab only, read-only. Prove lane precedence per event: where did each event of one lanes send and one solution send land?

  verify_precedence.py <workspace-customer-id> <send_lanes.py> <lanes-run-id> <lanes sent-at> <solution-run-id> <solution sent-at>

The lanes send is rebuilt from send_lanes.py's own fixtures (same order, same deny filter, same ids), so every event has
a key that survives into its table:
  AbstractEventLogs_CL and every ASim table   the Abstract event id (id / AdditionalFields.AbstractEventId)
  AbstractLake_CL                             the Abstract event id, read through /search (Auxiliary plan)
  Syslog                                      the raw line: a row belongs to an event when SyslogMessage and ProcessName
                                              are both inside that event's event.original, sent within 2 s of <sent-at>
  AWSCloudTrail                               AwsEventId = eventID of the record in event.original
  CrowdStrikeHostsV2_CL                       DeviceId = device_id of the record
  OktaV2_CL                                   EventOriginalUid = uuid of the Okta record (solution send)
CommonSecurityLog rows carry no per-event key; they are counted per vendor in the send window, and the CSL lanes'
events are proven absent from every keyed table. Every zero from a keyed table is retried 3 times, 60 s apart.
Prints one row per sender lane: events sent, events found per table, events found in no table, events in more than one.
"""
import collections
import importlib.util
import json
import subprocess
import sys
import time

WS, SENDER, RUN, SENT, SOLRUN, SOLSENT = sys.argv[1:7]
ASIM = ["ASimAuditEventLogs", "ASimAuthenticationEventLogs", "ASimDnsActivityLogs", "ASimFileEventLogs", "ASimNetworkSessionLogs",
        "ASimProcessEventLogs", "ASimRegistryEventLogs", "ASimWebSessionLogs", "ASimAlertEventLogs", "ASimDhcpEventLogs",
        "ASimUserManagementActivityLogs"]
AFTER = f"| where ingestion_time() > datetime({SENT}) - 5m"


def kq(s):
    return "@'" + str(s).replace("'", "''") + "'"


def run(kql, search=False, retry=True):
    for attempt in range(4):
        if search:
            body = json.dumps({"query": kql})
            r = subprocess.run(["az", "rest", "--method", "post", "--resource", "https://api.loganalytics.io", "--url",
                                f"https://api.loganalytics.io/v1/workspaces/{WS}/search?timespan=P1D", "--body", body,
                                "--query", "tables[0].rows", "-o", "json"], capture_output=True, text=True)
            rows = json.loads(r.stdout or "[]") if not r.returncode else None
        else:
            r = subprocess.run(["az", "monitor", "log-analytics", "query", "-w", WS, "--analytics-query", kql, "-t", "P2D",
                                "-o", "json"], capture_output=True, text=True)
            # keyed by column name: the query API's JSON object order is not the projection order
            cols = [c.strip() for c in kql.rsplit("| distinct", 1)[1].split(",")] if "| distinct" in kql else None
            rows = [[row.get(c) for c in cols] if cols else [v for k, v in row.items() if k != "TableName"]
                    for row in json.loads(r.stdout or "[]")] if not r.returncode else None
        if rows is None:
            print(f"ERROR {r.stderr.strip()[:400]}\nKQL: {kql[:300]}")
            return []
        if rows or not retry or attempt == 3:
            return rows
        time.sleep(60)


spec = importlib.util.spec_from_file_location("send_lanes", SENDER)
sl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sl)
events = {}                        # id -> (sender lane, event)
for lane, evs in sl.fixtures().items():
    for n, e in enumerate(evs):
        if sl.DENY.search(json.dumps(e)):
            continue
        events[f"{RUN}-{lane}-{n}"] = (lane, e)
sent_by_lane = collections.Counter(lane for lane, _ in events.values())
where = collections.defaultdict(set)          # id -> tables


def orig(e):
    return str((e.get("event") or {}).get("original", ""))


# 1. Keyed by the Abstract event id
for r in run(f"AbstractEventLogs_CL {AFTER} | extend i = coalesce(tostring(column_ifexists('id', '')), tostring(acs_id)) "
             f"| where i startswith '{RUN}-' or i startswith '{SOLRUN}-' | distinct i"):
    where[r[0]].add("AbstractEventLogs_CL")
for r in run(f"union isfuzzy=true {', '.join(ASIM)} {AFTER} | extend i = tostring(AdditionalFields.AbstractEventId) "
             f"| where i startswith '{RUN}-' or i startswith '{SOLRUN}-' | distinct i, Type"):
    where[r[0]].add(r[1])
for r in run(f"AbstractLake_CL | where TimeGenerated > datetime({SENT}) - 10m | extend i = coalesce(tostring(column_ifexists('id', '')), "
             f"tostring(column_ifexists('acs_id', ''))) | where i startswith '{RUN}-' or i startswith '{SOLRUN}-' | distinct i", search=True):
    where[r[0]].add("AbstractLake_CL")

# 2. Syslog by raw line
WIN = f"| where TimeGenerated between (datetime({SENT}) - 2s .. datetime({SENT}) + 2s)"
sys_ev = [(i, orig(e)) for i, (lane, e) in events.items() if lane.startswith("syslog-")]
rows = []
for k in range(0, len(sys_ev), 40):
    chunk = sys_ev[k:k + 40]
    dt = "datatable(i:string, raw:string)[" + ", ".join(f"{kq(i)}, {kq(raw)}" for i, raw in chunk) + "]"
    rows += run(f"let sent = {dt}; Syslog {WIN} | where CollectorHostName == 'Abstract' | extend k = 1 "
                "| join kind=inner (sent | extend k = 1) on k | where isnotempty(SyslogMessage) and indexof(raw, SyslogMessage) >= 0 "
                "and indexof(raw, ProcessName) >= 0 | distinct i")
for r in rows:
    where[r[0]].add("Syslog")

# 3. AWSCloudTrail by eventID, CrowdStrikeHostsV2_CL by device_id
ct = [(i, json.loads(orig(e)).get("eventID")) for i, (lane, e) in events.items() if lane == "cloudtrail" and orig(e).startswith("{")]
ct = [(i, x) for i, x in ct if x]
if ct:
    dt = "datatable(i:string, eid:string)[" + ", ".join(f"{kq(i)}, {kq(x)}" for i, x in ct) + "]"
    for r in run(f"let sent = {dt}; AWSCloudTrail {WIN} | extend k = tolower(tostring(AwsEventId)) | join kind=inner (sent | extend k = tolower(eid)) on k | distinct i"):
        where[r[0]].add("AWSCloudTrail")
cs = []
for i, (lane, e) in events.items():
    if lane == "crowdstrike-hosts":
        try:
            cs.append((i, json.loads(orig(e)).get("device_id")))
        except ValueError:
            pass
cs = [(i, x) for i, x in cs if x]
if cs:
    dt = "datatable(i:string, did:string)[" + ", ".join(f"{kq(i)}, {kq(x)}" for i, x in cs) + "]"
    for r in run(f"let sent = {dt}; CrowdStrikeHostsV2_CL | where TimeGenerated between (datetime({SENT}) .. datetime({SENT}) + 5m) "
                 "| extend k = tostring(DeviceId) | join kind=inner (sent | extend k = did) on k | distinct i"):
        where[r[0]].add("CrowdStrikeHostsV2_CL")

# The solution send's Okta event, by the uuid of the Okta sample it carries
okta_uuid = json.load(open(__import__("pathlib").Path(__file__).resolve().parent / "fixtures" / "okta-system-log-sample.json"))
okta_uuid = (okta_uuid[0] if isinstance(okta_uuid, list) else okta_uuid).get("uuid")
SOLWIN = f"| where TimeGenerated between (datetime({SOLSENT}) - 2s .. datetime({SOLSENT}) + 2s)"
if okta_uuid and run(f"OktaV2_CL {SOLWIN} | where EventOriginalUid == {kq(okta_uuid)} | count")[0][0]:
    where[f"{SOLRUN}-okta"].add("OktaV2_CL")

# 4. CommonSecurityLog has no per-event key: rows in the send window by vendor
csl = run(f"CommonSecurityLog {WIN} | where CollectorHostName == 'Abstract' | summarize n = count() by DeviceVendor, DeviceProduct")

# 5. Report per sender lane
tables = sorted({t for ts in where.values() for t in ts})
print(f"lanes run {RUN} sent {SENT}; solution run {SOLRUN} sent {SOLSENT}; workspace {WS}")
print("Per sender lane: events sent, then events found in each table (keyed by event), none = found in no keyed table,")
print("multi = found in more than one table. CSL lanes have no keyed table; see the CommonSecurityLog counts below.\n")
hdr = ["sender lane", "sent"] + tables + ["none", "multi"]
print(" | ".join(hdr))
total_multi = []
for lane in sent_by_lane:
    ids = [i for i, (l, _) in events.items() if l == lane]
    cnt = collections.Counter(t for i in ids for t in where.get(i, ()))
    none = sum(1 for i in ids if not where.get(i))
    multi = [i for i in ids if len(where.get(i, ())) > 1]
    total_multi += [(i, sorted(where[i])) for i in multi]
    print(" | ".join([lane, str(len(ids))] + [str(cnt.get(t, 0)) for t in tables] + [str(none), str(len(multi))]))
sol = sorted(i for i in where if i.startswith(SOLRUN + "-"))
print(f"\nSolution run {SOLRUN}: " + "; ".join(f"{i}: {', '.join(sorted(where[i]))}" for i in sol))
print("\nCommonSecurityLog rows in the lanes send window (no per-event key):", json.dumps(csl))
print("\nEvents found in more than one table:", json.dumps(total_multi) if total_multi else "none")
dhcp = [i for i, (lane, e) in events.items() if str((e.get("network") or {}).get("protocol", "")).lower() == "dhcp"
        and str(e.get("action", "")).lower().startswith("dhcp")]
print(f"\nThe {len(dhcp)} Infoblox DHCP events (selected by both syslog and asim-dhcp before precedence):",
      json.dumps(dict(collections.Counter(",".join(sorted(where.get(i, ()))) or "none" for i in dhcp))))
print("\nDCRLogErrors since the send:", json.dumps(run(f"DCRLogErrors | where TimeGenerated > datetime({SENT}) - 5m "
                                                     "| summarize n = count() by OperationName, tostring(Message)", retry=False)))
print("DCRLogErrors in the last day:", json.dumps(run("DCRLogErrors | where TimeGenerated > ago(1d) | summarize n = count(), "
                                                    "lastSeen = max(TimeGenerated) by OperationName", retry=False)))
