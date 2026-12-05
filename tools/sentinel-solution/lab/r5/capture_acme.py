#!/usr/bin/env python3
"""Capture the four Abstract API responses the API connector polls, from ACME (k5ZkaL1zrx), read-only GETs.

Writes lab/evidence/350..353. The key is read from the keychain inside this process and never written; people's names
and e-mail addresses in the responses are replaced with "<redacted>". Records are trimmed to the first few, with the
counts kept, so the evidence shows the envelope, the array path and every field the transformations read.
"""
import json, subprocess, sys, urllib.request, datetime as dt
from pathlib import Path
EV = Path(__file__).resolve().parents[1] / "evidence"
VA, BASE = "k5ZkaL1zrx", "https://api.abstractsecurity.app"
KEY = subprocess.run(["security", "find-generic-password", "-a", "profile:acme:api_key", "-w"], capture_output=True, text=True).stdout.strip()
PEOPLE = {"username", "first_name", "last_name", "email"}

def get(path):
    req = urllib.request.Request(BASE + path, headers={"Authorization": "Bearer " + KEY, "x-as-vendor-account-id": VA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.status, json.loads(r.read())

def scrub(o):
    if isinstance(o, dict):
        return {k: ("<redacted>" if k in PEOPLE and isinstance(v, str) and v not in ("Astro",) else scrub(v)) for k, v in o.items()}
    if isinstance(o, list):
        return [scrub(i) for i in o]
    return o

now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
out = {}
st, ins = get("/v1/insights/?sort=-updated_at&page_size=200")
st2, asc = get("/v1/insights/?sort=updated_at&page_size=5")
upd = [i["updated_at"] for i in ins["insights"]]
out[350] = ("insights", {"request": "GET /v1/insights/?sort=-updated_at&page_size=200", "status": st, "captured_utc": now,
            "envelope": {k: v for k, v in ins.items() if k != "insights"}, "array_path": "$.insights", "records": len(ins["insights"]),
            "sorted_descending_by_updated_at": upd == sorted(upd, reverse=True),
            "ascending_control_first_updated_at": [i["updated_at"] for i in asc["insights"]],
            "entity_types": {t: sum(1 for i in ins["insights"] if i["created_by_entity_type"] == t) for t in {i["created_by_entity_type"] for i in ins["insights"]}},
            "with_detected_at": sum(1 for i in ins["insights"] if i.get("detected_at")), "with_closed_at": sum(1 for i in ins["insights"] if i.get("closed_at")),
            "sample": scrub(ins["insights"][:3])})
st, r1 = get("/v3/rules/?page_size=1000&page_number=1&sort_by=name&sort_order=ASC")
st_, r2 = get("/v3/rules/?page_size=1000&page_number=2&sort_by=name&sort_order=ASC")
st__, rf = get("/v3/rules/?page_size=3&finding_count_window=7d&sort_by=finding_count&sort_order=DESC")
out[351] = ("rules", {"request": "GET /v3/rules/?page_size=1000&page_number=1&sort_by=name&sort_order=ASC", "status": st, "captured_utc": now,
            "envelope": {k: v for k, v in r1.items() if k != "items"}, "array_path": "$.items", "records_page1": len(r1["items"]),
            "records_page2": len(r2["items"]), "distinct_nanoids": len({i["nanoid"] for i in r1["items"]}),
            "enabled": sum(1 for i in r1["items"] if i["is_enabled"]),
            "finding_count_sort_returns_count_field": any("finding" in k for k in rf["items"][0]) if rf["items"] else None,
            "sample": scrub(r1["items"][:2])})
st, dm = get("/v1/dashboard/metrics?timeframe=1D")
d = dm["dashboard_metrics"]
out[352] = ("volume", {"request": "GET /v1/dashboard/metrics?timeframe=1D", "status": st, "captured_utc": now,
            "series": {k: {"points": len(v["value"]), "total": v.get("total"), "rate": v.get("rate"), "first": v["value"][:1]} for k, v in d.items() if isinstance(v, dict)},
            "array_paths": ["$.dashboard_metrics.data_volume.value", "$.dashboard_metrics.data_reduction.value", "$.dashboard_metrics.total_findings.value"]})
st, mt = get("/v1/insights/dashboard/mttx?timeframe=30d")
out[353] = ("mttx", {"request": "GET /v1/insights/dashboard/mttx?timeframe=30d", "status": st, "captured_utc": now, "response": mt,
            "note": "x-abstract-source live-only in the spec, not marked verified; 200 here"})
for n, (name, body) in out.items():
    (EV / f"{n}-acme-api-{name}.json").write_text(json.dumps(body, indent=1) + "\n")
    print(n, name, body.get("status"))
