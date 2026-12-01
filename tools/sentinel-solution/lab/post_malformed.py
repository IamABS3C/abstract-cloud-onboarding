#!/usr/bin/env python3
"""Lab only: the DCRLogErrors positive control. Post one deliberately truncated JSON body to a Data Collection Rule through
the Logs Ingestion API, as evidence 134 did for abstract-dcr-windows. Azure answers 204 and writes one DCRLogErrors row
("Unexpected end of an object or an array", OperationName Transformation) for that rule, so a later read of the
ingestion-errors rule can show it sees that rule's errors. No row reaches any table: the body does not parse.

Run through run_send.py, which supplies the credentials and the rule's immutable id:
  python3 lab/run_send.py <resource-group> --dcr abstract-dcr-csl lab/post_malformed.py <label>
Prints the send time, the client request id and the HTTP status. Exits 1 on anything but 204.
"""
import datetime as dt
import os
import sys
import urllib.error
import urllib.request

from send_test_events import STREAM, token

label = sys.argv[1] if len(sys.argv) > 1 else "control"
now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
rid = f"{label}-dcrlogerrors-control-{now}"
url = f"{os.environ['DCE_URL']}/dataCollectionRules/{os.environ['DCR_ID']}/streams/{STREAM}?api-version=2023-01-01"
body = b'[{"TimeGenerated": "' + now.encode() + b'", "vendor": "lab-control"'   # truncated on purpose
req = urllib.request.Request(url, data=body, method="POST", headers={
    "Authorization": f"Bearer {token()}", "Content-Type": "application/json", "x-ms-client-request-id": rid})
try:
    with urllib.request.urlopen(req, timeout=60) as r:
        status = r.status
except urllib.error.HTTPError as e:
    status = e.code
print(f"sent_at {now} x-ms-client-request-id {rid}\nHTTP {status}")
sys.exit(0 if status == 204 else 1)
