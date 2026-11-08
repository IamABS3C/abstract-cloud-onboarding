#!/usr/bin/env python3
"""Prototype: turn Abstract threat-intel records into STIX 2.1 indicators and upload them to Microsoft Sentinel.

Target: the Sentinel STIX objects upload API (preview), documented at
https://learn.microsoft.com/azure/sentinel/stix-objects-api (retrieved 2026-11-08):
  POST https://api.ti.sentinel.azure.com/workspaces/{workspaceId}/threat-intelligence-stix-objects:upload?api-version=2024-02-01-preview
  100 objects per request; the caller needs Microsoft Sentinel Contributor on the workspace; token audience is ARM.

Input: a JSON array of flat records, one per observable. Abstract documents model records as "a map of field name to
stringified value" (GET /v1/models/{model_id}/records). Which field names a given intel model uses is NOT verified
here, so the mapping is explicit in FIELD_MAP and must be checked against a real export before use.

Indicator ids are deterministic (uuid5 of type:value), so a re-run updates the same indicator rather than adding one.

Auth: AZ_TENANT_ID + AZ_CLIENT_ID + AZ_CLIENT_SECRET, or --az-cli to use the signed-in az account (lab only).
Usage: abstract_ti_to_sentinel.py --workspace-id <guid> --records records.json [--az-cli] [--dry-run]
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid

API = "https://api.ti.sentinel.azure.com/workspaces/{ws}/threat-intelligence-stix-objects:upload?api-version=2024-02-01-preview"
NS = uuid.UUID("6f2f6a1e-3d0b-5c56-9a3f-0a7b7c1d9e10")      # namespace for deterministic indicator ids
BATCH = 100                                                  # documented per-request limit
SOURCE_SYSTEM = "Abstract Security"

# Field names in the Abstract record -> meaning. UNVERIFIED against a production intel model.
FIELD_MAP = {"type": "indicator_type", "value": "value", "confidence": "confidence", "first_seen": "first_seen",
             "valid_until": "valid_until", "description": "description", "source": "source", "tags": "tags"}

PATTERNS = {
    "ipv4": "[ipv4-addr:value = '{v}']", "ipv6": "[ipv6-addr:value = '{v}']", "domain": "[domain-name:value = '{v}']",
    "url": "[url:value = '{v}']", "md5": "[file:hashes.'MD5' = '{v}']", "sha1": "[file:hashes.'SHA-1' = '{v}']",
    "sha256": "[file:hashes.'SHA-256' = '{v}']",
}


def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def to_stix(rec):
    get = lambda key: rec.get(FIELD_MAP[key])
    kind = str(get("type") or "").lower()
    value = str(get("value") or "")
    if kind not in PATTERNS or not value:
        return None, f"unsupported or empty: type={kind!r} value={value!r}"
    if "'" in value or "\\" in value:
        return None, f"value needs STIX escaping, skipped: {value!r}"
    stamp = now()
    obj = {
        "type": "indicator", "spec_version": "2.1", "id": f"indicator--{uuid.uuid5(NS, kind + ':' + value)}",
        "created": get("first_seen") or stamp, "modified": stamp,
        "name": f"Abstract {kind}: {value}", "description": get("description") or "Indicator from Abstract Security.",
        "indicator_types": ["malicious-activity"], "pattern": PATTERNS[kind].format(v=value), "pattern_type": "stix",
        "pattern_version": "2.1", "valid_from": get("first_seen") or stamp,
    }
    if get("valid_until"):
        obj["valid_until"] = get("valid_until")
    if str(get("confidence") or "").isdigit():
        obj["confidence"] = min(100, int(get("confidence")))
    tags = get("tags") or []
    tags = tags if isinstance(tags, list) else [t.strip() for t in str(tags).split(",") if t.strip()]
    obj["labels"] = sorted(set(tags + ["abstract-security"] + ([f"source:{get('source')}"] if get("source") else [])))
    return obj, None


def token(az_cli):
    if az_cli:
        return subprocess.check_output(["az", "account", "get-access-token", "--resource", "https://management.azure.com",
                                        "--query", "accessToken", "-o", "tsv"], text=True).strip()
    body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": os.environ["AZ_CLIENT_ID"],
                                   "client_secret": os.environ["AZ_CLIENT_SECRET"], "scope": "https://management.azure.com/.default"}).encode()
    url = f"https://login.microsoftonline.com/{os.environ['AZ_TENANT_ID']}/oauth2/v2.0/token"
    with urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=30) as r:
        return json.load(r)["access_token"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace-id", required=True)
    ap.add_argument("--records", required=True)
    ap.add_argument("--az-cli", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    objs, skipped = [], []
    for rec in json.load(open(a.records)):
        o, err = to_stix(rec)
        objs.append(o) if o else skipped.append(err)
    for s in skipped:
        print("SKIP", s)
    if a.dry_run:
        print(json.dumps(objs, indent=2))
        return 0

    tok, rc = token(a.az_cli), 0
    for i in range(0, len(objs), BATCH):
        batch = objs[i:i + BATCH]
        req = urllib.request.Request(API.format(ws=a.workspace_id), method="POST",
                                     data=json.dumps({"sourcesystem": SOURCE_SYSTEM, "stixobjects": batch}).encode(),
                                     headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read().decode()
                print(f"batch {i // BATCH}: HTTP {r.status}, {len(batch)} objects, body: {body or '(empty)'}")
                # 200 can still carry per-record validation errors.
                if body and json.loads(body).get("errors"):
                    rc = 1
        except urllib.error.HTTPError as e:
            print(f"batch {i // BATCH}: HTTP {e.code}: {e.read().decode()[:800]}")
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
