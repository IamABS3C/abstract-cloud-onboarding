#!/usr/bin/env python3
"""Round 4 lab helper: abstract_api.py <acme|QA> METHOD PATH [json-body|@file]  -> prints status + JSON. Key from keychain, never printed."""
import json, subprocess, sys, urllib.request, urllib.error
P = {"acme": ("k5ZkaL1zrx", "https://api.abstractsecurity.app"), "QA": ("IXu3wzoGTW", "https://api.qa1.abstractsecurity.dev")}
prof, method, path = sys.argv[1], sys.argv[2].upper(), sys.argv[3]
body = sys.argv[4] if len(sys.argv) > 4 else None
if body and body.startswith("@"): body = open(body[1:]).read()
va, base = P[prof]
key = subprocess.run(["security", "find-generic-password", "-a", f"profile:{prof}:api_key", "-w"], capture_output=True, text=True).stdout.strip()
req = urllib.request.Request(base + path, data=body.encode() if body else None, method=method,
    headers={"Authorization": "Bearer " + key, "x-as-vendor-account-id": va, "Content-Type": "application/json", "Accept": "application/json"})
try:
    with urllib.request.urlopen(req, timeout=120) as r:
        st, raw = r.status, r.read().decode()
except urllib.error.HTTPError as e:
    st, raw = e.code, e.read().decode(errors="replace")
print(st)
try: print(json.dumps(json.loads(raw), indent=1))
except Exception: print(raw[:3000])
