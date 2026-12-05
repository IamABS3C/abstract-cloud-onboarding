"""dashboard_data(): every Sentinel route as JSON, for the playbook's "Build your deployment" view (CONTRACT.md).

Deterministic: sorted keys, no timestamps. Run: python3 -m tools.sentinel_wizards.export [out.json]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import quote

from tools.templates import homes, links

from . import fields as F
from . import model
from . import routes as R

SCHEMA = "abstract-sentinel-wizards/1"
RAW = f"https://raw.githubusercontent.com/{links.MIRROR}/{links.BRANCH}/"
# The repository itself, for the builder's git clone. Not the raw root: a raw link that names no file fails the mirror's
# link check (publish.check_mirror), and a ".git" suffix reads there as another repository.
REPO_URL = f"https://github.com/{links.MIRROR}"
PORTAL = "https://portal.azure.com/#create/Microsoft.Template/uri/"
SOLUTION_DIR = f"templates/azure/{F.SOLUTION}"
# The push connector package and its form, as the guide publishes them on the mirror (docs/sentinel-guide/files/).
PUSH_TEMPLATE = "docs/sentinel-guide/files/abstract-sentinel-push-connector.json"
PUSH_FORM = "docs/sentinel-guide/files/abstract-sentinel-push-connector.form.json"


def raw(mirror_path: str) -> str:
    """The public raw URL of a file named by its path in the onboarding mirror (templates/..., docs/...): in the
    destinations repository when tools/templates/homes.json publishes it there, otherwise in the mirror."""
    source = "docs/public/" + mirror_path[len("docs/"):] if mirror_path.startswith("docs/") else mirror_path
    return homes.raw_file(source)


def _portal(template_path: str, form_path: str | None) -> str:
    url = PORTAL + quote(raw(template_path), safe="")
    if form_path:
        url += "/createUIDefinitionUri/" + quote(raw(form_path), safe="")
    return url


def template_uri(route: model.Route) -> str | None:
    if route.kind == "steps" or route.template is None:
        return None
    if route.template == F.PUSH:
        return raw(PUSH_TEMPLATE)
    if route.kind == "cli":
        return raw(f"templates/azure/{route.template}/main.bicep")
    return raw(f"templates/azure/{route.template}/azuredeploy.json")


def portal_url(route: model.Route) -> str | None:
    """The Deploy to Azure link that opens this route's form: the solution's preset form for a menu choice (the main form
    for Custom), the template's own form for a standalone route, the published copies for the push connector."""
    if route.kind != "arm":
        return None
    if route.template == F.PUSH:
        return _portal(PUSH_TEMPLATE, PUSH_FORM)
    if route.group == "solution":
        form = "createUiDefinition.json" if route.id == "custom" else f"forms/createUiDefinition.{route.id}.json"
        return _portal(f"{SOLUTION_DIR}/azuredeploy.json", f"{SOLUTION_DIR}/{form}")
    return links.deploy_to_azure(links_template(route.template))


def links_template(template_id: str):
    from tools.templates.model import load_template
    return load_template(model.AZURE / template_id)


def _field(f: model.Field) -> dict:
    out = {"label": f.label, "type": f.type, "default": f.default, "help": f.help, "findIt": f.find_it,
           "example": f.example, "advanced": f.advanced, "required": f.required, "secret": f.secret}
    if f.allowed is not None:
        out["allowed"] = f.allowed
    if f.min is not None:
        out["min"] = f.min
    if f.max is not None:
        out["max"] = f.max
    if f.show_if:
        out["showIf"] = f.show_if
    if f.required_if:
        out["requiredIf"] = f.required_if
    return out


def _route(r: model.Route) -> dict:
    return {
        "id": r.id, "group": r.group, "label": r.label, "pitch": r.pitch, "recommended": r.recommended, "kind": r.kind,
        "template": r.template, "templateUri": template_uri(r), "portalUrl": portal_url(r), "scope": r.scope,
        "terraform": r.terraform, "fixed": r.fixed, "creates": r.creates, "neverTouches": r.never_touches,
        "permissions": r.permissions,
        "steps": [{"id": s.id, "label": s.label, "intro": s.intro, "fields": s.fields} for s in r.steps],
        "fields": {n: _field(f) for n, f in r.fields.items()},
        "next": r.next,
    }


def public_route_ids() -> set[str]:
    """The routes the guide may offer: every route but one marked "public": False (routes.py)."""
    return {r["id"] for r in R.ROUTES if r.get("public", True)}


def dashboard_data() -> dict:
    return json.loads(json.dumps({
        "schema": SCHEMA,
        "mirror": {"repo": REPO_URL},
        "groups": R.GROUPS,
        "routes": [_route(r) for r in model.routes() if r.id in public_route_ids()],
    }, sort_keys=True))


def to_text() -> str:
    return json.dumps(dashboard_data(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write_json(path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(to_text(), encoding="utf-8")
    return path


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(write_json(sys.argv[1]))
    else:
        sys.stdout.write(to_text())
