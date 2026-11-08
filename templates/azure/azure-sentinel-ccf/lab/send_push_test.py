#!/usr/bin/env python3
"""Lab only: send one tagged ACS batch through the credentials the portal's Deploy button created, to prove each lane.

Reads tenant/client/secret/dce/dcr from a 0600 JSON file (never printed). Modelled on
azure-sentinel-solution/lab/send_test_events.py; adds a CEF-native event for the CommonSecurityLog lane.
Usage: send_push_test.py <creds.json> <run-id> <okta-sample.json>
"""
import datetime as dt
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

STREAM = "Custom-AbstractEventLogs_CL"


def token(c):
    body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": c["client"], "client_secret": c["secret"],
                                   "scope": "https://monitor.azure.com/.default"}).encode()
    with urllib.request.urlopen(urllib.request.Request(f"https://login.microsoftonline.com/{c['tenant']}/oauth2/v2.0/token", data=body), timeout=30) as r:
        return json.load(r)["access_token"]


def env(run, n, now, kind="event", **acs):
    e = {"id": f"{run}-{n}", "type": kind, "acs_type": kind, "@timestamp": now, "timestamp": now, "ingested_time": now,
         "data_stream": {"dataset": run}, "acs_resource_id": "", "acs_resource_name": "", "acs_resource_type": ""}
    e.update(acs)
    return e


def main():
    creds, run, okta_path = json.load(open(sys.argv[1])), sys.argv[2], sys.argv[3]
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z"
    okta = json.load(open(okta_path))
    okta["published"] = now
    cef = f"CEF:0|LabVendor|LabFW|1.0|100|Lab deny|5|src=10.20.0.5 dst=10.20.0.9 cs1={run}"
    events = [
        env(run, "auth", now, vendor="labvendor", product="labauth", action="login", severity="low", user_name="alice@lab.example",
            source_ipv4="198.51.100.10", event={"category": ["authentication"], "outcome": "success"}, message=f"{run} authentication"),
        env(run, "netsession", now, vendor="labvendor", product="labfw", action="allow", severity="low", source_ipv4="10.20.0.5", dest_ipv4="10.20.0.9",
            source_port=51515, dest_port=443, network={"transport": "tcp"}, event={"category": ["network"], "outcome": "success"}, message=f"{run} network session"),
        env(run, "lake", now, vendor="labvendor", product="labnet", severity="low", host_name="lab-host-01", event={"category": ["network"]}, message=f"{run} network category, no addresses"),
        env(run, "okta", now, vendor="okta", product="okta", action=okta["eventType"], severity="low", user_name=okta["actor"]["alternateId"],
            source_ipv4=okta["client"]["ipAddress"], event={"category": ["configuration"], "outcome": "success", "original": json.dumps(okta)}, message=f"{run} okta"),
        env(run, "cef", now, vendor="labvendor", product="labfw", action="deny", severity="medium", source_ipv4="10.20.0.5", dest_ipv4="10.20.0.9",
            source_port=51516, dest_port=22, host_name="lab-fw-01", network={"transport": "tcp"}, event={"category": ["network"], "outcome": "failure", "original": cef}, message=f"{run} cef"),
        env(run, "nolane", now, kind="finding", vendor="labvendor", product="labdetect", severity="high", event={"category": ["intrusion_detection"]}, message=f"{run} finding no route takes"),
    ]
    url = f"{creds['dce']}/dataCollectionRules/{creds['dcr']}/streams/{STREAM}?api-version=2023-01-01"
    tok = token(creds)
    print(f"run={run} sent_at={now} events={len(events)}")
    for attempt in range(1, 9):
        req = urllib.request.Request(url, data=json.dumps(events).encode(), method="POST", headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                print(f"POST attempt {attempt}: HTTP {r.status}")
                return 0 if r.status == 204 else 1
        except urllib.error.HTTPError as e:
            print(f"POST attempt {attempt}: HTTP {e.code} {e.read()[:300].decode(errors='replace')}")
            if e.code != 403:
                return 1
            time.sleep(60)       # role assignment propagation
    return 1


if __name__ == "__main__":
    sys.exit(main())
