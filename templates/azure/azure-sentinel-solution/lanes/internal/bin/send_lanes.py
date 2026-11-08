#!/usr/bin/env python3
"""Lab only. Send captured events to a lane-lab DCR through the Logs Ingestion API.

Every event is a captured record: QA1 events (internal/captures) or abstract-integrations parsed_output (the repo's
parser output over its committed sample_data, read at send time and not copied here). What this script changes:
timestamp/@timestamp/ingested_time (send time), `id` (run tag), CloudTrail eventTime inside event.original (send time,
so the record is inside Azure's two-day window). Check Point has no parsed_output: its raw CEF lines get a minimal
envelope (vendor/product/type/event.original) because the CEF lane selects on the line itself.

env: AZ_TENANT_ID AZ_CLIENT_ID AZ_CLIENT_SECRET DCE_URL DCR_ID     usage: send_lanes.py <run-id> [--dry] [--only=lane,lane]
"""
import datetime as dt, glob, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
AI = Path.home() / "Documents/GitHub/abstract-integrations"
STREAM = "Custom-AbstractEventLogs_CL"
DENY = re.compile(r"caesars|sequoia(?! \(\d)|yum ?brands|oceanfirst|onemain|one main|plains|\bjuul\b|\bbmc\b|north ?american bancard", re.I)


def docs(path):
    s = open(path).read(); dec = json.JSONDecoder(); i = 0; out = []
    while True:
        m = re.search(r"\S", s[i:])
        if not m: return out
        i += m.start(); o, j = dec.raw_decode(s, i); i = j
        out += o if isinstance(o, list) else [o]


def parsed(d):
    return [e for f in sorted(glob.glob(str(AI / d / "parsed_output/*"))) for e in docs(f)]


def cap(name):
    return json.load(open(HERE / "captures" / name))["events"]


def fixtures():
    o = lambda e: str((e.get("event") or {}).get("original", ""))
    lanes = {}
    lanes["cef-panw"] = parsed("panw_cef")
    lanes["cef-trend"] = parsed("trend_micro_deep_security")
    lanes["cef-checkpoint"] = [{"vendor": "Check Point", "product": "Firewall", "type": "event", "event": {"original": l.strip()}}
                               for f in sorted(glob.glob(str(AI / "checkpoint_cef/sample_data/*.log"))) for l in open(f) if "CEF:" in l]
    asa = parsed("cisco_asa_syslog")
    lanes["acs-asa"] = [e for e in asa if "733100" in o(e)] + [e for e in asa if re.search(r"ASA-\d-(106023|302013|106100)", o(e))][:60]
    lanes["acs-fortinet"] = docs(AI / "fortigate_syslog/parsed_output/events.parsed.log")
    lanes["acs-f5asm"] = docs(AI / "f5_bigip/parsed_output/asm.parsed.log")
    lanes["syslog-nutanix"] = parsed("nutanix")
    lanes["syslog-infoblox"] = parsed("infoblox")
    lanes["crowdstrike-hosts"] = docs(AI / "crowdstrike_devices/parsed_output/sample.parsed.json")[:30]
    lanes["cloudtrail"] = cap("qa1-cloudtrail.json") + [e for e in cap("qa1-cloudtrail-consolelogin.json")]
    lanes["findings"] = cap("qa1-abstract-findings.json")
    lanes["oci-iam"] = cap("qa1-oci-iam.json")
    return lanes


def token():
    body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": os.environ["AZ_CLIENT_ID"],
                                   "client_secret": os.environ["AZ_CLIENT_SECRET"], "scope": "https://monitor.azure.com/.default"}).encode()
    with urllib.request.urlopen(urllib.request.Request(f"https://login.microsoftonline.com/{os.environ['AZ_TENANT_ID']}/oauth2/v2.0/token", data=body), timeout=30) as r:
        return json.load(r)["access_token"]


def main():
    run = sys.argv[1]; dry = "--dry" in sys.argv
    only = next((a.split("=", 1)[1].split(",") for a in sys.argv if a.startswith("--only=")), None)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z"
    lanes = fixtures(); events = []
    for lane, evs in lanes.items():
        if only and lane not in only: continue
        for n, e in enumerate(evs):
            e = json.loads(json.dumps(e))
            text = json.dumps(e)
            if DENY.search(text):
                print(f"SKIP customer name in {lane}[{n}]: {DENY.search(text).group(0)}"); continue
            kind = e.get("type") or "event"
            e.update({"id": f"{run}-{lane}-{n}", "type": kind, "acs_type": kind, "@timestamp": now, "timestamp": now, "ingested_time": now})
            e.setdefault("acs_resource_id", ""); e.setdefault("acs_resource_name", ""); e.setdefault("acs_resource_type", "")
            ev = e.get("event") or {}
            if lane == "cloudtrail" and isinstance(ev.get("original"), str):
                ev["original"] = re.sub(r'"eventTime":\s*"[^"]+"', f'"eventTime": "{now[:19]}Z"', ev["original"])
            events.append(e)
    print(f"run={run} sent_at={now} events={len(events)} " + " ".join(f"{k}={len(v)}" for k, v in lanes.items()))
    if dry: return 0
    url = f"{os.environ['DCE_URL']}/dataCollectionRules/{os.environ['DCR_ID']}/streams/{STREAM}?api-version=2023-01-01"
    tok = token(); batch, size, sent = [], 0, 0
    def flush():
        nonlocal batch, size, sent
        if not batch: return
        data = json.dumps(batch).encode()
        for attempt in range(1, 7):
            req = urllib.request.Request(url, data=data, method="POST", headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    print(f"POST {len(batch)} events {len(data)} bytes: HTTP {r.status}"); sent += len(batch); break
            except urllib.error.HTTPError as e:
                print(f"POST attempt {attempt}: HTTP {e.code} {e.read()[:300].decode(errors='replace')}")
                if e.code != 403: raise SystemExit(1)
                time.sleep(60)
        batch, size = [], 0
    for e in events:
        n = len(json.dumps(e))
        if size + n > 800_000: flush()
        batch.append(e); size += n
    flush()
    print(f"sent={sent}")
    return 0 if sent == len(events) else 1


if __name__ == "__main__":
    sys.exit(main())
