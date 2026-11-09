#!/usr/bin/env python3
"""Lab only: send one tagged ACS batch straight to the solution's DCR through the Logs Ingestion API.

The batch is shaped like the Abstract Azure Sentinel Destination's upload: the ACS event unwrapped, plus the keys
its 6-processor pipeline adds (timestamp = @timestamp, acs_type = type, acs_resource_*). Columns not in the stream
declaration (all_fields.json) are dropped by Azure, as they are for the real destination.

Credentials come from the environment and are never printed or written:
  AZ_TENANT_ID, AZ_CLIENT_ID, AZ_CLIENT_SECRET   the lab app (secret read from Key Vault by the caller)
  DCE_URL, DCR_ID                                the deployment outputs

Usage: python3 lab/send_test_events.py <run-id> <okta-sample.json> [bruteforce]
  bruteforce: instead of the routing batch, send 10 failed sign-ins then 1 success for one user from one address,
  the positive control for the "Repeated auth failures followed by success" rule.
Prints the run id, the expected home of each event, and the HTTP status of the POST. Exits 1 on a non-204.
"""
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

STREAM = "Custom-AbstractEventLogs_CL"


def token():
    body = urllib.parse.urlencode({
        "grant_type": "client_credentials", "client_id": os.environ["AZ_CLIENT_ID"],
        "client_secret": os.environ["AZ_CLIENT_SECRET"], "scope": "https://monitor.azure.com/.default"}).encode()
    url = f"https://login.microsoftonline.com/{os.environ['AZ_TENANT_ID']}/oauth2/v2.0/token"
    with urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=30) as r:
        return json.load(r)["access_token"]


def envelope(run, n, now, kind="event", **acs):
    e = {"id": f"{run}-{n}", "type": kind, "acs_type": kind, "@timestamp": now, "timestamp": now,
         "ingested_time": now, "data_stream": {"dataset": run}, "acs_resource_id": "", "acs_resource_name": "",
         "acs_resource_type": ""}
    e.update(acs)
    return e


def main():
    run, okta_path = sys.argv[1], sys.argv[2]
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z"
    okta_raw = json.load(open(okta_path))
    okta_raw["published"] = now        # the only change to Okta's sample record (see README, lab section)

    events = [
        envelope(run, "auth", now, vendor="labvendor", product="labauth", action="login", severity="low",
                 user_name="alice@lab.example", source_ipv4="198.51.100.10",
                 event={"category": ["authentication"], "outcome": "success"}, message=f"{run} authentication"),
        envelope(run, "netsession", now, vendor="labvendor", product="labfw", action="allow", severity="low",
                 source_ipv4="10.20.0.5", dest_ipv4="10.20.0.9", source_port=51515, dest_port=443,
                 network={"transport": "tcp"}, event={"category": ["network"], "outcome": "success"},
                 message=f"{run} network session"),
        envelope(run, "lake", now, vendor="labvendor", product="labnet", severity="low", host_name="lab-host-01",
                 event={"category": ["network"]}, message=f"{run} network category, no addresses"),
        envelope(run, "okta", now, vendor="okta", product="okta", action=okta_raw["eventType"], severity="low",
                 user_name=okta_raw["actor"]["alternateId"], source_ipv4=okta_raw["client"]["ipAddress"],
                 event={"category": ["configuration"], "outcome": "success", "original": json.dumps(okta_raw)},
                 message=f"{run} okta"),
        envelope(run, "nolane", now, kind="finding", vendor="labvendor", product="labdetect", severity="high",
                 event={"category": ["intrusion_detection"]}, message=f"{run} finding no route takes"),
    ]
    if len(sys.argv) > 3 and sys.argv[3] == "bruteforce":
        auth = dict(vendor="labvendor", product="labauth", action="login", severity="low",
                    user_name="bob@lab.example", source_ipv4="198.51.100.77")
        events = [envelope(run, f"fail{i}", now, event={"category": ["authentication"], "outcome": "failure"},
                           message=f"{run} failed sign-in {i}", **auth) for i in range(10)]
        events.append(envelope(run, "success", now, event={"category": ["authentication"], "outcome": "success"},
                               message=f"{run} successful sign-in", **auth))
        expected = {"fail0..fail9 + success": "ASimAuthenticationEventLogs; the brute-force rule returns 1 row"}
    else:
        expected = None
    expected = expected or {
        "auth": "ASimAuthenticationEventLogs (+ _Im_Authentication); absent from AbstractEventLogs_CL",
        "netsession": "ASimNetworkSessionLogs (+ _Im_NetworkSession); absent from AbstractLake_CL and AbstractEventLogs_CL",
        "lake": "AbstractLake_CL only",
        "okta": "OktaV2_CL only; absent from ASimAuditEventLogs and AbstractEventLogs_CL (excludeNativeVendorsFromAsim on)",
        "nolane": "AbstractEventLogs_CL only",
    }
    print(f"run={run} sent_at={now}")
    for k, v in expected.items():
        print(f"  {run}-{k}: expect {v}")

    url = f"{os.environ['DCE_URL']}/dataCollectionRules/{os.environ['DCR_ID']}/streams/{STREAM}?api-version=2023-01-01"
    data = json.dumps(events).encode()
    tok = token()
    for attempt in range(1, 7):
        req = urllib.request.Request(url, data=data, method="POST",
                                     headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                print(f"POST attempt {attempt}: HTTP {r.status}")
                return 0 if r.status == 204 else 1
        except urllib.error.HTTPError as e:
            print(f"POST attempt {attempt}: HTTP {e.code} {e.read()[:300].decode(errors='replace')}")
            if e.code != 403:
                return 1
            time.sleep(60)      # a 403 right after the deployment is role-assignment propagation
    return 1


if __name__ == "__main__":
    sys.exit(main())
