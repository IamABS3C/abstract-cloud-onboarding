"""Draft a template.yml from a compiled ARM template and the old catalog entry, so a port starts
from facts instead of retyping them. Every judgement the draft cannot make is a `REVIEW:`
placeholder, which the model then refuses until a person replaces it."""
from __future__ import annotations

import sys

import yaml

from .model import _strings
from .params import cfn_params

TYPE = {"string": "string", "securestring": "securestring", "int": "int", "bool": "bool",
        "array": "array", "object": "object", "secureobject": "object"}
SCOPE = {"Resource group": "resource-group", "Subscription": "subscription",
         "Management group": "management-group", "Tenant": "tenant",
         # Google Cloud
         "Organization": "organization", "Folder": "folder", "Project": "project",
         "Billing account": "billing-account",
         # AWS
         "Account": "account"}
DEFAULT_FORMATS = ["bicep", "arm", "portal-ui", "script"]
DEFAULT_FORMATS_CFN = ["cloudformation", "launch-stack", "script"]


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


def _cfn_param(name: str, p: dict, source) -> dict:
    """One CloudFormation parameter. Type and required come from params.cfn_params, the reader
    validate uses, so the draft cannot disagree with validate: NoEcho -> securestring, Number ->
    int, List<...>/CommaDelimitedList -> array, and a String 'true'/'false' stays a string."""
    d = {"name": name, "type": source.type, "required": source.required,
         "description": " ".join(str(p.get("Description") or "").split()) or f"REVIEW: describe {name}"}
    if "Default" in p and source.type != "securestring":
        d["default"] = p["Default"]
    if p.get("AllowedValues"):
        d["allowed"] = list(p["AllowedValues"])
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


def draft(cloud: str, new_id: str, arm: dict | None, entry: dict, corpus: dict | None,
          formats: list[str] | None = None, depends_on: list[str] | None = None, cfn: dict | None = None) -> str:
    """A template.yml draft. Parameters and outputs come from the compiled ARM template, or, for
    AWS, from the CloudFormation document `cfn` (an assembled template is scaffolded from its
    specialized dump, so the draft lists exactly the parameters validate will read)."""
    role = entry["category"]
    title = entry["title"]
    d: dict = {
        "id": new_id,
        "title": f"REVIEW: {title}" if len(title.split()) > 6 else title,
        "cloud": cloud,
        "role": role,
        "scope": SCOPE[entry["scope"]],
        "summary": entry["summary"],
        "formats": list(formats or (DEFAULT_FORMATS_CFN if cfn is not None else DEFAULT_FORMATS)),
        "depends_on": list(depends_on or []),
        "permissions": [{"role": p["role"], "where": p["scope"], "why": f"{p['who']}: {p['why']}"}
                        for p in entry.get("permissions") or []],
        "creates": list(entry.get("creates") or ["REVIEW: what this template creates"]),
        "never_touches": list(entry.get("never_touches") or ["REVIEW: what this template never changes"]),
    }
    if entry.get("prerequisites"):
        d["prerequisites"] = list(entry["prerequisites"])
    if cfn is not None:
        sources = cfn_params(cfn)
        d["parameters"] = [_cfn_param(n, p, sources[n]) for n, p in (cfn.get("Parameters") or {}).items()]
        d["outputs"] = list((cfn.get("Outputs") or {}).keys())
    else:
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


def _tf_params(folder) -> tuple[list[dict], list[str]]:
    """Parameters and outputs from a Terraform root: a variable's description, a `sensitive`
    variable as securestring (never a default), each validation message appended as a note."""
    import hcl2

    from .params import _tf_type, tf_outputs
    params = []
    for f in sorted(folder.glob("*.tf")):
        with f.open(encoding="utf-8") as fh:
            doc = hcl2.load(fh)
        for block in doc.get("variable", []):
            for name, body in block.items():
                sensitive = body.get("sensitive") is True
                desc = str(body.get("description") or f"REVIEW: describe {name}").strip()
                notes = [str(v.get("error_message", "")).strip() for v in body.get("validation", []) or []]
                notes = [n for n in notes if n and n not in desc]
                if notes:
                    desc = desc.rstrip(".") + ". " + " ".join(notes)
                d = {"name": name, "type": "securestring" if sensitive else _tf_type(body.get("type")),
                     "required": "default" not in body, "description": desc}
                if "default" in body and not sensitive:
                    d["default"] = body["default"]
                params.append(d)
    return params, sorted(tf_outputs(folder))


def draft_tf(cloud: str, new_id: str, folder, entry: dict | None,
             formats: list[str] | None = None, depends_on: list[str] | None = None) -> str:
    """draft() for a Terraform root: parameters and outputs come from the .tf files; the rest from
    the old catalog entry when there is one, else `REVIEW:` placeholders."""
    entry = entry or {"category": new_id.split("-")[1], "title": "REVIEW: a title of six words at most",
                      "scope": "REVIEW", "summary": "REVIEW: one or two sentences"}
    arm = {"parameters": {}, "outputs": {}}
    text = draft(cloud, new_id, arm, {**entry, "scope": entry["scope"] if entry["scope"] in SCOPE else "Project"},
                 None, formats=formats or ["terraform", "script", "cloud-shell"], depends_on=depends_on)
    d = yaml.safe_load(text)
    d["parameters"], d["outputs"] = _tf_params(folder)
    return yaml.safe_dump(d, sort_keys=False, allow_unicode=True, width=100)
