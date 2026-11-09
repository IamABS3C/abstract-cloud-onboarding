#!/usr/bin/env python3
"""Snapshot which integrations need which IAM role template, straight from the platform.

    ABSTRACT_API_KEY=... ABSTRACT_VENDOR_ACCOUNT_ID=... python3 bin/refresh_integration_truth.py

Writes data/integration-truth.json.

WHY THIS EXISTS
---------------
The Launchpad's CATALOG was hand-maintained, and it went stale without anything
noticing: it offered `default.cloudtrail.1_0_6` and `default.aws_bedrock.0_0_1`, neither
of which exists on the platform any more. Creating a configuration with a dead
integration id fails, and CloudTrail is the single most common AWS source — so the
flagship path was broken by a literal nobody had reason to re-read.

The platform already states the answer. Every integration that needs a cross-account
role carries, on one of its parameter steps:

    generate_permissions.permissions[].payload_template.template_name

That is the authoritative integration -> role-template mapping. It is not documentation
that can drift from the product; it IS the product. This script captures it so the gate
can check the catalog offline, with no tenant credentials in CI.

Re-run it after any platform release, and commit the diff — the diff is the release note
for anything the Launchpad has to care about.
"""
import json
import os
import pathlib
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent.parent
OUT = HERE / "data" / "integration-truth.json"
BASE = os.environ.get("ABSTRACT_BASE", "https://api.abstractsecurity.app")


def api(path, key, tenant):
    req = urllib.request.Request(
        BASE + path,
        headers={"Authorization": "Bearer " + key, "X-AS-Vendor-Account-ID": tenant})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def main():
    key = os.environ.get("ABSTRACT_API_KEY", "")
    tenant = os.environ.get("ABSTRACT_VENDOR_ACCOUNT_ID", "")
    if not key:
        print("ABSTRACT_API_KEY is not set. Pin a profile first:\n"
              '  eval "$(bash $HOME/.claude/dist/integrations-lab/bin/profile.sh pin acme)"',
              file=sys.stderr)
        return 2

    listing = api("/v1/integrations/?page_size=1000", key, tenant)
    ids = [i["id"] for i in listing.get("integrations", [])]
    print(f"listing: {len(ids)} integrations")

    def fetch(i):
        try:
            return i, api("/v1/integrations/" + i, key, tenant)
        except Exception as e:                                  # noqa: BLE001
            return i, {"_err": str(e)[:80]}

    with ThreadPoolExecutor(max_workers=12) as ex:
        details = dict(ex.map(fetch, ids))

    failed = sorted(i for i, d in details.items() if "_err" in d)
    if failed:
        # A partial snapshot would silently narrow the truth set and make the gate pass
        # on a catalog that is missing entries. Refuse rather than write a half-truth.
        print(f"{len(failed)} integration(s) failed to fetch; refusing to write a "
              f"partial snapshot: {failed[:5]}", file=sys.stderr)
        return 1

    truth = {}
    for i, d in details.items():
        for p in d.get("parameters") or []:
            gp = p.get("generate_permissions") or {}
            for perm in gp.get("permissions") or []:
                tn = (perm.get("payload_template") or {}).get("template_name")
                if not tn:
                    continue
                # The mandatory fields across every step, which is what a configuration
                # must carry at create time.
                mand = sorted({
                    f.get("key") for step in (d.get("parameters") or [])
                    for f in (step.get("fields") or [])
                    if f.get("mandatory") and f.get("key")})
                truth[i] = {"template_name": tn, "name": d.get("name", ""),
                            "mode": d.get("mode", ""), "mandatory": mand}

    doc = {
        "_source": "generate_permissions.permissions[].payload_template.template_name, "
                   "read from GET /v1/integrations/{id} — the platform's own declaration, "
                   "not documentation about it",
        "_refresh": "ABSTRACT_API_KEY=... ABSTRACT_VENDOR_ACCOUNT_ID=... "
                    "python3 bin/refresh_integration_truth.py",
        "_listing_total": len(ids),
        "integrations": dict(sorted(truth.items())),
    }
    OUT.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    fams = {}
    for v in truth.values():
        fams[v["template_name"]] = fams.get(v["template_name"], 0) + 1
    print(f"wrote {OUT.relative_to(HERE)}: {len(truth)} integrations need a role template")
    for f, n in sorted(fams.items()):
        print(f"  {f:30} {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
