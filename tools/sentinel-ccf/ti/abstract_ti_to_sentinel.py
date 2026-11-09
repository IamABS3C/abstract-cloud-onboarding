#!/usr/bin/env python3
"""Prototype: turn Abstract threat-intel records into STIX 2.1 indicators and upload them to Microsoft Sentinel.

Target: the Sentinel STIX objects upload API (preview), documented at
https://learn.microsoft.com/azure/sentinel/stix-objects-api (retrieved 2026-11-08):
  POST https://api.ti.sentinel.azure.com/workspaces/{workspaceId}/threat-intelligence-stix-objects:upload?api-version=2024-02-01-preview
  100 objects per request; the caller needs Microsoft Sentinel Contributor on the workspace; token audience is ARM.

Input: a JSON array of Abstract model records, as returned by GET /v1/models/threat__intel__model_/records
(recordsPage[].entries; either the wrapped or the bare form is accepted). The field mapping below is measured against
QA1's Intel Gallery on 2026-11-08 (Observable, Type, First_Seen, Last_Seen, Expiration_Date, Labels, Abstract_Score,
TLP, Source_Score, Feedname, Description). Feeds disagree on format, so Type is case-insensitive and aliased, "N/A"
means absent, and Labels may be a JSON object, a Python-style list or a comma-separated string.

Indicator ids are deterministic (uuid5 of type:value), so a re-run updates the same indicator rather than adding one.

Auth: AZ_TENANT_ID + AZ_CLIENT_ID + AZ_CLIENT_SECRET, or --az-cli to use the signed-in az account (lab only).
Usage: abstract_ti_to_sentinel.py --workspace-id <guid> --records records.json [--az-cli] [--dry-run]
"""
import argparse
import ast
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

TLP = {"clear": "613f2e26-407d-48c7-9eca-b8e91df99dc9", "white": "613f2e26-407d-48c7-9eca-b8e91df99dc9",
       "green": "34098fce-860f-48ae-8e50-ebd3cc5e41da", "amber": "f88d31f6-486f-44da-b317-01333bde0b82",
       "red": "5e57c739-391a-4eb3-b6be-7d15ca92d5ed"}
PATTERNS = {
    "ipv4": "[ipv4-addr:value = '{v}']", "ipv6": "[ipv6-addr:value = '{v}']", "domain": "[domain-name:value = '{v}']",
    "url": "[url:value = '{v}']", "md5": "[file:hashes.'MD5' = '{v}']", "sha1": "[file:hashes.'SHA-1' = '{v}']",
    "sha256": "[file:hashes.'SHA-256' = '{v}']",
}
# Measured Type values so far: Domain, url, sha256_hash. The rest are the likely spellings and are INFERRED.
ALIASES = {"domain": "domain", "domain_name": "domain", "fqdn": "domain", "hostname": "domain", "url": "url", "uri": "url",
           "ip": "ipv4", "ipv4": "ipv4", "ip_address": "ipv4", "ipv6": "ipv6", "md5": "md5", "md5_hash": "md5",
           "sha1": "sha1", "sha1_hash": "sha1", "sha256": "sha256", "sha256_hash": "sha256"}


def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def clean(v):
    v = str(v).strip() if v is not None else ""
    return "" if v.upper() == "N/A" else v


def stamp(v):
    """Abstract writes naive ISO timestamps, sometimes date only; Sentinel wants RFC 3339 UTC."""
    v = clean(v)
    if not v:
        return ""
    if len(v) == 10:
        return v + "T00:00:00.000Z"
    return v if v.endswith("Z") or "+" in v[10:] else v.split(".")[0] + ".000Z"


def tags(raw):
    raw = clean(raw)
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except ValueError:
        try:
            parsed = ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            return [t.strip() for t in raw.split(",") if t.strip()]
    if isinstance(parsed, dict):
        out = [f"{k}:{v}" for k, v in parsed.items() if not isinstance(v, list) and v not in (None, "")]
        out += [str(t) for v in parsed.values() if isinstance(v, list) for t in v]
        return out
    return [str(t) for t in parsed] if isinstance(parsed, list) else [str(parsed)]


def to_stix(rec):
    e = rec.get("entries", rec)
    kind = ALIASES.get(clean(e.get("Type")).lower())
    value = clean(e.get("Observable"))
    if not kind or not value:
        return None, f"unsupported or empty: Type={e.get('Type')!r} Observable={value!r}"
    created = stamp(e.get("First_Seen")) or stamp(e.get("__validFrom")) or now()
    until = stamp(e.get("Expiration_Date"))
    labels = sorted(set(tags(e.get("Labels")) + ["abstract-security"] + [f"feed:{clean(e.get('Feedname'))}"] * bool(clean(e.get("Feedname")))
                        + [f"abstract-score:{clean(e.get('Abstract_Score'))}"] * bool(clean(e.get("Abstract_Score")))))
    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
    obj = {
        "type": "indicator", "spec_version": "2.1", "id": f"indicator--{uuid.uuid5(NS, kind + ':' + value)}",
        "created": created, "modified": stamp(e.get("Last_Seen")) or now(),
        "name": f"Abstract {kind}: {value}"[:256], "description": clean(e.get("Description")) or f"Observable from {clean(e.get('Feedname')) or 'Abstract Security'}.",
        "indicator_types": ["malicious-activity"], "pattern": PATTERNS[kind].format(v=escaped), "pattern_type": "stix",
        "pattern_version": "2.1", "valid_from": created, "labels": labels,
    }
    if until and until > created:
        obj["valid_until"] = until
    if clean(e.get("Source_Score")).isdigit():
        obj["confidence"] = min(100, int(clean(e.get("Source_Score"))))
    tlp = TLP.get(clean(e.get("TLP")).lower())
    if tlp:
        obj["object_marking_refs"] = [f"marking-definition--{tlp}"]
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
