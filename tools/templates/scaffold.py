"""Draft a template.yml from a compiled ARM template and the old catalog entry, so a port starts
from facts instead of retyping them. Every judgement the draft cannot make is a `REVIEW:`
placeholder, which the model then refuses until a person replaces it."""
from __future__ import annotations

import sys

import yaml

from .model import _strings

TYPE = {"string": "string", "securestring": "securestring", "int": "int", "bool": "bool",
        "array": "array", "object": "object", "secureobject": "object"}
SCOPE = {"Resource group": "resource-group", "Subscription": "subscription",
         "Management group": "management-group", "Tenant": "tenant"}
DEFAULT_FORMATS = ["bicep", "arm", "portal-ui", "script"]


def _param(name: str, p: dict) -> dict:
    kind = str(p["type"]).lower()
    d = {"name": name, "type": TYPE[kind], "required": "defaultValue" not in p,
         "description": (p.get("metadata") or {}).get("description") or f"REVIEW: describe {name}"}
    if kind == "secureobject":
        d["secret"] = True
    if "defaultValue" in p and kind not in ("securestring", "secureobject"):
        d["default"] = p["defaultValue"]
    if p.get("allowedValues"):
        d["allowed"] = p["allowedValues"]
    return d


def _integration(corpus: dict | None) -> str | None:
    raw = ((corpus or {}).get("abstract_integration") or {}).get("id")
    if not raw:
        return None
    return raw.removeprefix("default.").rsplit(".", 1)[0]


def _verify(item) -> dict:
    if isinstance(item, str):
        return {"check": item}
    return {k: item[k] for k in ("check", "command", "healthy") if item.get(k)}


def draft(cloud: str, new_id: str, arm: dict, entry: dict, corpus: dict | None,
          formats: list[str] | None = None, depends_on: list[str] | None = None) -> str:
    role = entry["category"]
    title = entry["title"]
    d: dict = {
        "id": new_id,
        "title": f"REVIEW: {title}" if len(title.split()) > 6 else title,
        "cloud": cloud,
        "role": role,
        "scope": SCOPE[entry["scope"]],
        "summary": entry["summary"],
        "formats": list(formats or DEFAULT_FORMATS),
        "depends_on": list(depends_on or []),
        "permissions": [{"role": p["role"], "where": p["scope"], "why": f"{p['who']}: {p['why']}"}
                        for p in entry.get("permissions") or []],
        "creates": list(entry.get("creates") or ["REVIEW: what this template creates"]),
        "never_touches": list(entry.get("never_touches") or ["REVIEW: what this template never changes"]),
    }
    if entry.get("prerequisites"):
        d["prerequisites"] = list(entry["prerequisites"])
    d["parameters"] = [_param(n, p) for n, p in (arm.get("parameters") or {}).items()]
    d["outputs"] = list((arm.get("outputs") or {}).keys())
    integration = _integration(corpus)
    if integration:
        d["abstract"] = {"integration": integration}
    if entry.get("verification"):
        d["verify"] = [_verify(v) for v in entry["verification"]]
    for key in ("cost", "when_to_use", "when_not_to_use"):
        if entry.get(key):
            d[key] = entry[key]
    d["live_test"] = "canary" if role in ("source", "foundation") else "static"
    for path, text in _strings(d):
        if text.startswith("REVIEW:"):
            print(f"REVIEW needed: {path}: {text}", file=sys.stderr)
    return yaml.safe_dump(d, sort_keys=False, allow_unicode=True, width=100)
