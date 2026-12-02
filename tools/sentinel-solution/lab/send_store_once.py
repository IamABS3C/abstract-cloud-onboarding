#!/usr/bin/env python3
"""Lab only: the store-once-without-ASIM proof. Sends one batch to a Data Collection Rule through the Logs Ingestion API:
captured Check Point CEF events (the csl-cef lane takes them) and one control event that no lane takes.

Each event gets an id that starts with the run id and the current time (the csl-cef lane keeps only the last 2 days), so
the batch is found again by id in AbstractEventLogs_CL and by time in a new workspace's CommonSecurityLog.

Credentials come from the environment and are never printed or written:
  AZ_TENANT_ID, AZ_CLIENT_ID, AZ_CLIENT_SECRET   an app with Monitoring Metrics Publisher on the rule
  DCE_URL, DCR_ID                                the deployment outputs

Usage: python3 send_store_once.py <run-id> <captured-checkpoint-events.json>
Prints the run id, the number of events of each kind and the HTTP status of the POST. Exits 1 on a non-204.
"""
import copy
import datetime as dt
import json
import os
import sys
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


def main():
    run, path = sys.argv[1], sys.argv[2]
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z"
    captured = json.load(open(path))
    batch = []
    for i, src in enumerate(captured):
        e = copy.deepcopy(src)
        e.update({"id": f"{run}-cp-{i}", "timestamp": now, "ingested_time": now, "acs_type": e.get("type", "event")})
        e["data_stream"] = dict(e.get("data_stream") or {}, dataset=run)
        batch.append(e)
    # The control: no lane takes it (no CEF header, no syslog line, no vendor a lane selects), so it must reach the table.
    batch.append({"id": f"{run}-control", "type": "event", "acs_type": "event", "timestamp": now, "ingested_time": now,
                  "vendor": "labvendor", "product": "labapp", "severity": "low", "message": f"{run} control event",
                  "data_stream": {"dataset": run}, "event": {"category": ["application"], "original": f"{run} plain text"}})
    url = f"{os.environ['DCE_URL']}/dataCollectionRules/{os.environ['DCR_ID']}/streams/{STREAM}?api-version=2023-01-01"
    req = urllib.request.Request(url, data=json.dumps(batch).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {token()}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            status = r.status
    except urllib.error.HTTPError as err:
        status = err.code
        print(err.read().decode()[:500])
    print(json.dumps({"run": run, "sent_at": now, "checkpoint_events": len(captured), "control_events": 1, "http_status": status}))
    sys.exit(0 if status == 204 else 1)


if __name__ == "__main__":
    main()
