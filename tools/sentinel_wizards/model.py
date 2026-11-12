"""Load the Sentinel routes: routes.py and fields.py merged with what each template itself declares.

Type, default, allowed values, min and max come from the compiled template (azuredeploy.json, or the CCF package's
mainTemplate.json); title, creates, never touches and permissions from template.yml. A route that names a parameter its
template does not have raises RouteError, so a renamed parameter stops the build instead of producing a field that
deploys nothing.

Allowed values of three array parameters come from the catalog the template itself validates against, because the
template declares no allowedValues for them: asimSchemas (the ASIM mappings, templates/azure/_modules/sentinel/asim/*.kql,
the list params.asim_problems enforces), nativeVendors (the solution's lane-precedence.json, which main.bicep reads) and
enabledAnalyticsRules (the list main.bicep checks it against).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from . import fields as F
from . import routes as R

REPO = Path(__file__).resolve().parents[2]
AZURE = REPO / "templates" / "azure"
CCF_PUSH = REPO / "tools" / "sentinel-ccf" / "push" / "mainTemplate.json"
ASIM_DIR = AZURE / "_modules" / "sentinel" / "asim"

# A default that is an ARM expression, as a person reads it.
EXPRESSION_DEFAULTS = {
    "[resourceGroup().location]": "the resource group's region",
    "[resourceGroup().name]": "this resource group",
    "[resourceGroup().id]": "this resource group",
    "[subscription().subscriptionId]": "this subscription",
    "[last(split(subscription().id, '/'))]": "this subscription",
    "[utcNow()]": "the time of the deployment",
}


class RouteError(Exception):
    pass


@dataclass
class Field:
    name: str
    label: str
    type: str
    default: object            # the template's default as data; an expression default as its readable string
    expression_default: bool    # True when the template default is an ARM expression (default is then prose)
    allowed: list | None        # [{"value": v, "label": l}]
    min: int | None
    max: int | None
    help: str
    find_it: str | None
    example: str | None
    advanced: bool
    required: bool
    secret: bool
    show_if: dict = field(default_factory=dict)
    required_if: dict = field(default_factory=dict)   # required only while every listed field equals the value

    def default_text(self) -> str:
        """The default as a tooltip shows it, or '' when the default is empty."""
        d = self.default
        if d is None or d == "" or d == [] or d == {}:
            return ""
        if self.expression_default:
            return str(d)
        if isinstance(d, bool):
            return "on" if d else "off"
        for a in self.allowed or []:
            if a["value"] == d:
                return a["label"]
        if d == ["*"] and self.name.endswith("asimSchemas"):
            return "every schema"
        return d if isinstance(d, str) else json.dumps(d)

    def tooltip(self) -> str:
        parts = [self.help.rstrip()]
        for key, value in (("Find it", self.find_it), ("Example", self.example), ("Default", self.default_text())):
            if value not in (None, ""):
                text = str(value).rstrip()
                parts.append(f"{key}: {text}" + ("" if text.endswith(".") else "."))
        return " ".join(parts)


@dataclass
class Step:
    id: str
    label: str
    intro: str
    fields: list[str]


@dataclass
class Route:
    id: str
    group: str
    label: str
    pitch: str
    recommended: bool
    kind: str
    template: str | None
    scope: str
    terraform: bool
    fixed: dict
    creates: list[str]
    never_touches: list[str]
    permissions: list[dict]
    steps: list[Step]
    fields: dict[str, Field]
    next: list[dict]


# ------------------------------------------------------------------------------------------------ template sources
def template_path(template: str) -> Path:
    return CCF_PUSH if template == F.PUSH else AZURE / template / "azuredeploy.json"


@lru_cache(maxsize=None)
def arm(template: str) -> dict:
    return json.loads(template_path(template).read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def template_yml(template: str) -> dict:
    p = AZURE / template / "template.yml"
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.is_file() else {}


def asim_stems() -> list[str]:
    return sorted(p.stem for p in ASIM_DIR.glob("*.kql"))


def native_vendors() -> list[str]:
    return json.loads((AZURE / F.SOLUTION / "content" / "lane-precedence.json").read_text())["order"]


def analytics_rules() -> list[str]:
    bicep = (AZURE / F.SOLUTION / "main.bicep").read_text(encoding="utf-8")
    m = re.search(r"var unknownRules = filter\(enabledAnalyticsRules, r => !contains\(\[([^\]]*)\]", bicep)
    if not m:
        raise RouteError("main.bicep no longer lists the supported analytics rules (var unknownRules)")
    return re.findall(r"'([^']+)'", m.group(1))


CATALOG_ALLOWED = {"asimSchemas": asim_stems, "nativeVendors": native_vendors, "enabledAnalyticsRules": analytics_rules}


def make_field(template: str, name: str, spec: dict, show_if: dict | None = None) -> Field:
    try:
        h = F.help_for(template, name)
    except KeyError:
        raise RouteError(f"{template}: parameter {name!r} has no HELP entry in fields.py") from None
    ptype = spec["type"].lower()
    default = spec.get("defaultValue")
    expression = isinstance(default, str) and default.startswith("[") and default.endswith("]")
    if expression:
        if default not in EXPRESSION_DEFAULTS:
            raise RouteError(f"{template}: {name} has the expression default {default}, which EXPRESSION_DEFAULTS does not read")
        default = EXPRESSION_DEFAULTS[default]
    values = spec.get("allowedValues")
    if values is None and name in CATALOG_ALLOWED and ptype == "array":
        values = CATALOG_ALLOWED[name]()
    allowed = None
    if values is not None:
        offer = h.get("offer")
        if offer is not None:
            extra = [v for v in offer if v not in values]
            if extra:
                raise RouteError(f"{template}: {name} offers {extra}, which the template does not allow")
            values = [v for v in values if v in offer]
        labels = h.get("labels") or {}
        allowed = [{"value": v, "label": labels.get(str(v), str(v))} for v in values]
    return Field(name=name, label=h["label"], type=ptype, default=default, expression_default=expression,
                 allowed=allowed, min=spec.get("minValue"), max=spec.get("maxValue"), help=h["help"],
                 find_it=h.get("find_it"), example=h.get("example"), advanced=bool(h.get("advanced")),
                 required="defaultValue" not in spec, secret=ptype in ("securestring", "secureobject"),
                 show_if=dict(show_if or {}))


def _meta(r: dict) -> tuple[list, list, list]:
    if r["template"] == F.PUSH:
        return R.PUSH_META["creates"], R.PUSH_META["neverTouches"], R.PUSH_META["permissions"]
    creates, never, perms = [], [], []
    for t in r["meta"]:
        y = template_yml(t)
        creates += [c for c in y.get("creates", []) if c not in creates]
        never += [c for c in y.get("never_touches", []) if c not in never]
        perms += [p for p in y.get("permissions", []) if p not in perms]
    return creates, never, perms


def build_route(r: dict) -> Route:
    template = r["template"]
    params = arm(template)["parameters"] if r["kind"] == "arm" else {}
    fixed = dict(r.get("fixed", {}))
    for name in fixed:
        if name not in params:
            raise RouteError(f"route {r['id']}: fixed parameter {name!r} is not a parameter of {template}")
    steps, out = [], {}
    for st in r["steps"]:
        names = []
        for f in st["fields"]:
            name, extra = (f, {}) if isinstance(f, str) else f
            if name not in params:
                raise RouteError(f"route {r['id']}: field {name!r} is not a parameter of {template}")
            if name in fixed:
                continue
            show_if = {}
            for k, v in extra.get("showIf", {}).items():
                if isinstance(v, list):
                    # Any of the listed values: only on a string field with allowed values, so it can never be read as an
                    # array field's value.
                    allowed = params.get(k, {}).get("allowedValues")
                    if params.get(k, {}).get("type", "").lower() != "string" or not allowed or not set(v) <= set(allowed):
                        raise RouteError(f"route {r['id']}: {name} is shown for any of {v} of {k}, which needs a string "
                                         f"parameter whose allowed values include them")
                if k in fixed:
                    if fixed[k] not in (v if isinstance(v, list) else [v]):
                        raise RouteError(f"route {r['id']}: {name} is shown only when {k}={v}, which the route fixes to {fixed[k]}")
                    continue
                show_if[k] = v
            if name in out:
                raise RouteError(f"route {r['id']}: field {name!r} is listed twice")
            out[name] = make_field(template, name, params[name], show_if)
            req = extra.get("required")
            if isinstance(req, dict):          # required only while the listed fields hold these values
                for k, v in req.items():
                    if k in fixed and fixed[k] != v:
                        req = None             # never required on this route
                        break
                if req:
                    out[name].required_if = {k: v for k, v in req.items() if k not in fixed}
                    if not out[name].required_if:
                        out[name].required = True
            elif req:
                out[name].required = True
            # A route can say more than the shared help (what the field means on this route) and show a field the
            # shared entry hides behind Show every setting.
            if "help" in extra:
                out[name].help = extra["help"]
            if "advanced" in extra:
                out[name].advanced = bool(extra["advanced"])
            names.append(name)
        steps.append(Step(st["id"], st["label"], st["intro"], names))
    for f in out.values():
        for k in [*f.show_if, *f.required_if]:
            if k not in out:
                raise RouteError(f"route {r['id']}: {f.name} depends on {k}, which the route does not show")
    y = template_yml(template) if template else {}
    creates, never, perms = _meta(r) if template else ([], [], [])
    return Route(id=r["id"], group=r["group"], label=r["label"], pitch=r["pitch"], recommended=r.get("recommended", False),
                 kind=r["kind"], template=template, scope=y.get("scope", "resource-group"),
                 terraform=bool(template) and (AZURE / template / "terraform").is_dir(), fixed=fixed, creates=creates,
                 never_touches=never, permissions=perms, steps=steps, fields=out, next=list(r.get("next", [])))


def routes() -> list[Route]:
    ids = [r["id"] for r in R.ROUTES]
    if len(ids) != len(set(ids)):
        raise RouteError(f"route ids repeat: {ids}")
    return [build_route(r) for r in R.ROUTES]


def route(route_id: str) -> Route:
    return next(build_route(r) for r in R.ROUTES if r["id"] == route_id)
