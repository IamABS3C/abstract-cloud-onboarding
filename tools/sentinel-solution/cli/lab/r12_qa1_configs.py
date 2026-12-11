"""Read-only view of the QA1 tenant's configurations, for the 1.2.2 destination proof. Never writes.
  QA1_KEY=... python r12_qa1_configs.py auth                 GET /v2/auth/ (also the Tailscale check)
  QA1_KEY=... python r12_qa1_configs.py list <out.json>      every configuration, every page: nanoid, name, integration,
                                                             active, created_by; prints the count and any abs-r12-* name
  python r12_qa1_configs.py diff <before.json> <after.json>  ids added and removed, by name
  QA1_KEY=... python r12_qa1_configs.py get <id>...          each configuration's name, active and non-secret parameters
  QA1_KEY=... python r12_qa1_configs.py delete <prefix> <id>...  DELETE each id, one call each, only when its name starts with
                                                             <prefix> (abs-r12 or sentinel-abs-r12): never another user's object
The key is read from QA1_KEY and never printed or written."""
import json
import os
import sys
import urllib.error
import urllib.request

BASE = "https://api.qa1.abstractsecurity.dev"
VENDOR = "IXu3wzoGTW"
SAFE_PARAMS = ("tenant_id", "client_id", "data_collection_endpoint", "data_collection_rule_id", "log_stream_name")


def call(path, method="GET"):
    req = urllib.request.Request(BASE + path, method=method, headers={"Authorization": "Bearer " + os.environ["QA1_KEY"],
                                                       "X-AS-Vendor-Account-ID": VENDOR, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, None


def list_all():
    out, page = [], 1
    while True:
        st, j = call(f"/v2/configurations/?page_number={page}&page_size=100")
        if st != 200:
            sys.exit(f"list HTTP {st}")
        items = j.get("items") or []
        out += [{"nanoid": c.get("nanoid"), "name": c.get("name"), "integration_id": c.get("integration_id"),
                 "active": c.get("active"), "created_by": c.get("created_by")} for c in items]
        if not items or j["page_number"] * j["page_size"] >= j["total_count"]:
            return out, j["total_count"]
        page += 1


def main():
    cmd = sys.argv[1]
    if cmd == "auth":
        st, j = call("/v2/auth/")
        print("GET /v2/auth/ HTTP", st, "vendor accounts:", len((j or {}).get("vendor_accounts", []) or []) if isinstance(j, dict) else "")
    elif cmd == "list":
        items, total = list_all()
        json.dump(items, open(sys.argv[2], "w"), indent=1)
        mine = [c for c in items if (c["name"] or "").startswith("abs-r12")]
        print(f"configurations listed {len(items)} (total_count {total}); abs-r12-* names: {[(c['name'], c['nanoid']) for c in mine]}")
    elif cmd == "diff":
        a = {c["nanoid"]: c for c in json.load(open(sys.argv[2]))}
        b = {c["nanoid"]: c for c in json.load(open(sys.argv[3]))}
        print(f"before {len(a)}, after {len(b)}")
        print("added:", [(b[i]["name"], i) for i in sorted(set(b) - set(a))])
        print("removed:", [(a[i]["name"], i) for i in sorted(set(a) - set(b))])
        changed = [i for i in set(a) & set(b) if a[i] != b[i]]
        print("changed (same id, other fields):", [(a[i]["name"], i) for i in sorted(changed)])
    elif cmd == "delete":
        prefix = sys.argv[2]
        assert prefix.startswith(("abs-r12", "sentinel-abs-r12")), prefix
        for i in sys.argv[3:]:
            st, j = call(f"/v2/configurations/{i}")
            if st != 200 or not (j.get("name") or "").startswith(prefix):
                print(i, "not deleted: HTTP", st, (j or {}).get("name"))
                continue
            st2, _ = call(f"/v1/configurations/{i}?vendor_account_id={VENDOR}", "DELETE")
            print(i, j.get("name"), "DELETE HTTP", st2, "then GET HTTP", call(f"/v2/configurations/{i}")[0])
    elif cmd == "get":
        for i in sys.argv[2:]:
            st, j = call(f"/v2/configurations/{i}")
            if st != 200:
                print(i, "HTTP", st)
                continue
            p = j.get("parameters") or {}
            print(json.dumps({"nanoid": i, "name": j.get("name"), "active": j.get("active"), "integration_id": j.get("integration_id"),
                              "parameters": {k: p.get(k) for k in SAFE_PARAMS}}))


if __name__ == "__main__":
    main()
