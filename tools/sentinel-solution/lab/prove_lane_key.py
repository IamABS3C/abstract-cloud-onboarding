#!/usr/bin/env python3
"""Lab only. Prove matchLaneKey: a record stamped with ext.abstract_lane lands in the lane it names, an unstamped record lands
where the lanes' own conditions put it, a stamp naming no lane of the rule falls back to the conditions, and no record is
stored twice.

  python3 run_send.py <rg> --dcr <rule> prove_lane_key.py send <run> <rule> <manifest.json>   (once per rule below)
  python3 prove_lane_key.py count <workspace-customer-id> <manifest.json> <results.json>

Records come from the captured corpus prove_lanes.py sends (QA1 FDR captures, the simulation corpus), shaped and retimed by
prove_lanes.shape / retime exactly as J2 sent them; the only change is the stamp, which is what Abstract's route SET_FIELD
writes (measured in J3, evidence 162: ext.abstract_lane reaches the rule's input). Each case says the table it must land in,
or none (the rule drops it). The cases, per rule:

  abstract-dcr-endpoint  fdr-plain     FDR UserLogon, no stamp          -> ASimAuthenticationEventLogs (conditions)
                         fdr-stamped   FDR UserLogon, crowdstrike-fdr-auth -> ASimAuthenticationEventLogs (key)
                         falcon-other  Falcon API record, crowdstrike-fdr-other -> AbstractEventLogs_CL (key; no condition takes it)
                         falcon-plain  Falcon API record, no stamp      -> none (no lane of the rule selects it)
  abstract-dcr-cloud     ct-stamped    CloudTrail record, aws-cloudtrail -> AWSCloudTrail (key)
                         ct-plain      CloudTrail record, no stamp       -> AWSCloudTrail (conditions)
  abstract-dcr           ct-foreign    CloudTrail record, aws-cloudtrail (a lane of the cloud rule) -> as ct-main-plain
                         ct-main       CloudTrail record, main (the J3 probe stamp) -> as ct-main-plain
                         ct-main-plain CloudTrail record, no stamp       -> wherever the main rule's conditions put it
                         ct-alert      CloudTrail record, asim-alert     -> none: the key keeps it out of every other table and
                                                                            asim-alert's later `_kind == 'finding'` refuses it
"""
import collections
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prove_lanes as pl  # noqa: E402
import retime  # noqa: E402

AUTH = {"UserLogon", "UserLogonFailed2"}


def fdr_logons():
    seen, out = set(), []
    for e in pl.qa1("crowdstrike_fdr")():
        r = json.loads(e["event"]["original"])
        if r.get("event_simpleName") in AUTH and r.get("id") not in seen:
            seen.add(r.get("id"))
            out.append(e)
    return out


def fdr_other():
    return [e for e in pl.qa1("crowdstrike_fdr")() if json.loads(e["event"]["original"]).get("event_simpleName") == "CommandHistory"]


def falcon():
    return [e for e in pl.corpus("falcon")() if "process" not in json.dumps(e.get("event", {})).lower()]


def cloudtrail():
    return [e for e in pl.corpus("cloudtrail")() if str(e.get("vendor", "")).lower() == "aws"]


# rule -> [(case, loader, index, stamp or None, expected table or None, how it is found)]
PLAN = {
    "abstract-dcr-endpoint": [("fdr-plain", fdr_logons, 0, None, "ASimAuthenticationEventLogs", "fdr"),
                              ("fdr-stamped", fdr_logons, 1, "crowdstrike-fdr-auth", "ASimAuthenticationEventLogs", "fdr"),
                              ("falcon-other", falcon, 0, "crowdstrike-fdr-other", "AbstractEventLogs_CL", "id"),
                              ("falcon-plain", falcon, 1, None, None, "id")],
    # A second send to abstract-dcr-endpoint: a real FDR CommandHistory record (no auth/process/... lane takes it, so
    # crowdstrike-fdr-other does by its conditions) beside another Falcon API record stamped crowdstrike-fdr-other.
    "abstract-dcr-endpoint-check": [("fdr-cmd-plain", fdr_other, 0, None, "AbstractEventLogs_CL", "id"),
                                    ("falcon-other-2", falcon, 2, "crowdstrike-fdr-other", "AbstractEventLogs_CL", "id")],
    # A third send: falcon-other's record again, and falcon-plain's record, both stamped crowdstrike-fdr-other.
    "abstract-dcr-endpoint-repeat": [("falcon-other-r", falcon, 0, "crowdstrike-fdr-other", "AbstractEventLogs_CL", "id"),
                                     ("falcon-plain-r", falcon, 1, "crowdstrike-fdr-other", "AbstractEventLogs_CL", "id")],
    "abstract-dcr-cloud": [("ct-stamped", cloudtrail, 0, "aws-cloudtrail", "AWSCloudTrail", "ct"),
                           ("ct-plain", cloudtrail, 1, None, "AWSCloudTrail", "ct")],
    "abstract-dcr": [("ct-foreign", cloudtrail, 2, "aws-cloudtrail", "=ct-main-plain", "id"),
                     ("ct-main", cloudtrail, 3, "main", "=ct-main-plain", "id"),
                     ("ct-main-plain", cloudtrail, 4, None, "*", "id"),
                     # A stamp the lane's own later checks refuse: asim-alert keeps only findings (`where _kind ==
                     # 'finding'` after its first where), and the key keeps the record out of every other table, so it is
                     # stored nowhere. Measured: run j4k1 and j4k4 both lost it (evidence 199, 201); the parameter says so.
                     ("ct-alert", cloudtrail, 5, "asim-alert", None, "id")],
}


def cmd_send(run, rule, manifest_path):
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    when = retime.parse_now(now)
    man = json.load(open(manifest_path)) if os.path.exists(manifest_path) else {"run": run, "cases": {}}
    batch = []
    for case, load, i, stamp, want, how in PLAN[rule]:
        e = load()[i]
        s = pl.shape(retime.retime_event(e, when), run, case, 0, now)
        if stamp:
            s.setdefault("ext", {})
            if not isinstance(s["ext"], dict):
                s["ext"] = {}
            s["ext"]["abstract_lane"] = stamp
        raw = json.loads(str(s["event"]["original"])) if how in ("fdr", "ct") else {}
        key = s["id"] if how == "id" else str(raw.get("id") if how == "fdr" else raw.get("eventID"))
        man["cases"][case] = {"rule": rule, "sent_at": now, "stamp": stamp, "expected": want, "find_by": how, "key": key,
                              "vendor": s.get("vendor"), "product": s.get("product")}
        batch.append(s)
    status = pl.post(batch, pl.token())
    for case, *_ in PLAN[rule]:
        man["cases"][case]["status"] = status
    json.dump(man, open(manifest_path, "w"), indent=1)
    print(f"run={run} rule={rule} sent_at={now} records={len(batch)} HTTP {status}")
    return 0 if status == 204 else 1


ASIM = ["ASimAuditEventLogs", "ASimAuthenticationEventLogs", "ASimDnsActivityLogs", "ASimFileEventLogs", "ASimNetworkSessionLogs",
        "ASimProcessEventLogs", "ASimRegistryEventLogs", "ASimWebSessionLogs", "ASimAlertEventLogs", "ASimDhcpEventLogs",
        "ASimUserManagementActivityLogs"]


def cmd_count(ws, manifest_path, out_path):
    man = json.load(open(manifest_path))
    cases = man["cases"]
    since = min(c["sent_at"] for c in cases.values())
    ids = [c["key"] for c in cases.values() if c["find_by"] == "id"]
    fdr = [c["key"] for c in cases.values() if c["find_by"] == "fdr"]
    ct = [c["key"] for c in cases.values() if c["find_by"] == "ct"]
    il = lambda xs: ", ".join(pl.kq(x) for x in xs) or "''"  # noqa: E731
    q = f"""let since = datetime({since}) - 5m;
union isfuzzy=true
 (AbstractEventLogs_CL | where ingestion_time() > since | where tostring(acs_id) in ({il(ids)}) | project T = 'AbstractEventLogs_CL', k = tostring(acs_id)),
 (union withsource=T isfuzzy=true {', '.join(ASIM)} | where ingestion_time() > since
    | extend k = coalesce(tostring(AdditionalFields.AbstractEventId), tostring(column_ifexists('EventOriginalUid', '')))
    | where k in ({il(ids + fdr)}) | project T, k),
 (AWSCloudTrail | where ingestion_time() > since | where tostring(AwsEventId) in ({il(ct)}) | project T = 'AWSCloudTrail', k = tostring(AwsEventId))
| summarize n = count() by T, k"""
    rows = pl.query(ws, q)
    if rows is None:
        print(q)
        return 2
    where = collections.defaultdict(collections.Counter)
    for r in rows:
        where[r["k"]][r["T"]] += int(r["n"])
    res, ok = {}, True
    for case, c in cases.items():
        got = dict(where.get(c["key"], {}))
        res[case] = dict(c, landed=got)
    # The lake table (Auxiliary plan) is read through /search, as prove_lanes does.
    for r in pl.query(ws, f"AbstractLake_CL | where tostring(acs_id) in ({il(ids)}) | summarize n = count() by k = tostring(acs_id)", search=True) or []:
        res_case = next(c for c in res.values() if c["key"] == r["k"])
        res_case["landed"]["AbstractLake_CL"] = res_case["landed"].get("AbstractLake_CL", 0) + int(r["n"])
    for case, r in res.items():
        want, got = r["expected"], r["landed"]
        if want is None:
            good = not got
        elif want == "*":
            good = len(got) == 1 and sum(got.values()) == 1
        elif want.startswith("="):
            good = got == res[want[1:]]["landed"] and len(got) == 1 and sum(got.values()) == 1
        else:
            good = got == {want: 1}
        r["ok"] = good
        ok &= good
        print(f"{'PASS' if good else 'FAIL'} {case:14} {r['rule']:22} stamp={r['stamp']!s:22} expected={want!s:28} landed={got}")
    errs = pl.query(ws, f"DCRLogErrors | where TimeGenerated > datetime({since}) | summarize n = count() by Rule = tostring(split(_ResourceId, '/')[-1]), Message") or []
    json.dump({"workspace_customer_id_prefix": ws[:8], "run": man["run"], "cases": res, "dcr_log_errors_since_send": errs},
              open(out_path, "w"), indent=1)
    print("DCRLogErrors since the send:", errs)
    return 0 if ok and not errs else 1


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "send":
        sys.exit(cmd_send(*a[1:4]))
    if a[0] == "count":
        sys.exit(cmd_count(*a[1:4]))
    print(__doc__)
    sys.exit(2)
