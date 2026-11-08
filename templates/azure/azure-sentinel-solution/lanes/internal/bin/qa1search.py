#!/usr/bin/env python3
"""Read-only QA1 v1 streamviewer search. Key from keychain, never printed.
usage: qa1search.py <out.json> <start> <end> <size> '<condition json>' [fields,comma]"""
import json, subprocess, sys, urllib.request
VA = "IXu3wzoGTW"; BASE = "https://api.qa1.abstractsecurity.dev"
key = subprocess.run(["security","find-generic-password","-s","abstract-integrations-lab","-a","profile:QA:api_key","-w"],capture_output=True,text=True).stdout.strip()
out, start, end, size, cond = sys.argv[1:6]
fields = sys.argv[6].split(",") if len(sys.argv) > 6 else ["id","vendor","product","type","action","data_stream.dataset","@timestamp","event.original"]
body = {"page_number":1,"page_size":int(size),"start_time":start,"end_time":end,"vendor_account_id":VA,
        "condition":json.loads(cond),"selected_fields":fields,"order_by":"@timestamp","order_type":"DESC","storage_type":"HOT"}
req = urllib.request.Request(BASE+"/v1/streamviewer/search", data=json.dumps(body).encode(), method="POST",
      headers={"Authorization":"Bearer "+key,"X-AS-Vendor-Account-ID":VA,"Content-Type":"application/json"})
with urllib.request.urlopen(req, timeout=120) as r: j = json.load(r)
json.dump(j, open(out,"w"), indent=1)
ev = j.get("events") or []
print("events", len(ev), "total", (j.get("metadata") or {}).get("total_events"), "message", j.get("message"))
