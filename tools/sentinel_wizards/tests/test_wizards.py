"""The Sentinel wizards: routes, help text, generated portal forms and dashboard_data().

What each group catches:
  - a route field or fixed switch that is not a parameter of its template (the deployment would ignore it);
  - a parameter with no help, help too thin to act on, or no example where a typed value needs one;
  - a generated form that is stale, unbranded, outputs a name the template lacks, misses a required parameter, reads a
    control that does not exist, or uses a form-language shape that stops the portal (measured, see build_forms.py);
  - the createUiDefinition rules arm-ttk checks (its CreateUIDefinition group). arm-ttk itself is not installed here and
    lint.py runs it on azuredeploy.json only, so these are Python restatements of those rules, not arm-ttk;
  - the builder and the portal disagreeing on which fields a route has;
  - dashboard_data() drifting from CONTRACT.md or from one run to the next.
"""
from __future__ import annotations

import json
import re

import pytest

from tools.sentinel_wizards import export, fields as F, forms, model, routes as R
from tools.templates import params as tparams
from tools.templates.model import load_template

BRAND = json.loads((forms.BRAND_DIR / "brand.json").read_text())
ALL_TEMPLATES = [F.DATAPLANE, F.APP_BY_SCRIPT, F.CONTENT_PACK, F.DISCOVERY, F.SOLUTION, F.PUSH]
ROUTES = model.routes()
ARM_ROUTES = [r for r in ROUTES if r.kind == "arm"]
FORM_ROUTES = [model.route(i) for i in forms.ROUTE_IDS]

# https://learn.microsoft.com/azure/azure-resource-manager/managed-applications/create-uidefinition-functions, as listed in
# tools/sentinel-solution/form/tests/test_forms.py
KNOWN = {"add", "and", "basics", "bool", "coalesce", "concat", "contains", "decodeBase64", "decodeUriComponent", "div", "empty",
         "encodeBase64", "encodeUriComponent", "endsWith", "equals", "filter", "first", "float", "greater", "greaterOrEquals",
         "guid", "if", "indexOf", "int", "last", "lastIndexOf", "length", "less", "lessOrEquals", "location", "map", "max", "min",
         "mod", "mul", "not", "or", "parse", "replace", "resourceGroup", "skip", "split", "startsWith", "steps", "string", "sub",
         "subscription", "substring", "take", "toLower", "toUpper", "utcNow"}
VALUE_LESS = {"Microsoft.Common.InfoBox", "Microsoft.Common.TextBlock", "Microsoft.Common.Section",
              "Microsoft.Solutions.ArmApiControl"}


# ------------------------------------------------------------------------------------------------ routes and help
def test_route_ids_and_menu_order():
    assert [r.id for r in ROUTES[:5]] == [m["id"] for m in R.MENU]
    assert [r.id for r in ROUTES[5:]] == ["discovery", "dataplane-own-app", "app-by-script", "content-pack",
                                          "push-connector", "app-by-graph", "ingestion-api"]
    assert [r.id for r in ROUTES if r.recommended] == ["dataplane-content"]


def test_the_content_pack_is_never_offered_in_the_guide():
    """The content pack installs the solution's content package id at an older version with older rules: it is the
    solution's build input, not for customers. The builder data must never offer it, under any route id."""
    data = export.dashboard_data()
    assert F.CONTENT_PACK not in {r["template"] for r in data["routes"]}
    assert "content-pack" not in {r["id"] for r in data["routes"]}
    assert not any(F.CONTENT_PACK in (r["portalUrl"] or "") + (r["templateUri"] or "") for r in data["routes"])
    # Still built and tested, because forms.py generates its form.
    assert "content-pack" in [r.id for r in ROUTES]


@pytest.mark.parametrize("route", ARM_ROUTES, ids=lambda r: r.id)
def test_every_route_field_and_switch_is_a_template_parameter(route):
    have = set(model.arm(route.template)["parameters"])
    assert set(route.fields) <= have
    assert set(route.fixed) <= have
    assert not set(route.fields) & set(route.fixed)
    assert sum(len(s.fields) for s in route.steps) == len(route.fields)


def test_menu_switches_match_the_spec():
    fixed = {m["id"]: m["fixed"] for m in R.MENU}
    assert "discovery-only" not in fixed
    assert fixed["dataplane"] == {"deployContent": False}
    assert fixed["content"] == {"deployDataPlane": False, "createWorkspace": False}
    assert fixed["dataplane-content"] == {}
    assert fixed["everything"] == {}
    assert fixed["custom"] == {}
    custom = model.route("custom")
    assert {"deployDataPlane", "deployContent"} <= set(custom.fields)
    assert not [n for n in custom.fields if "iscovery" in n]


def test_a_route_naming_a_missing_parameter_raises(monkeypatch):
    bad = dict(R.ROUTES[7], steps=[{"id": "x", "label": "X", "intro": "", "fields": ["noSuchParameter"]}])
    with pytest.raises(model.RouteError, match="noSuchParameter"):
        model.build_route(bad)
    with pytest.raises(model.RouteError, match="fixed parameter"):
        model.build_route(dict(R.ROUTES[7], fixed={"noSuchSwitch": True}))


@pytest.mark.parametrize("template", ALL_TEMPLATES)
def test_help_covers_every_parameter_of_every_template(template):
    missing = [p for p in model.arm(template)["parameters"] if p not in F.HELP]
    assert not missing


BANNED = re.compile(r"%|\bUSD\b|\$[0-9]|\bsav(e|es|ing|ings)\b|cheaper|cheapest|\bbest\b|world's|reduc|\bcost-", re.I)
NAMES = ()     # names that quote a claim word; none since the daily summary became "Daily volume and aggregation summary"


@pytest.mark.parametrize("route", ARM_ROUTES, ids=lambda r: r.id)
def test_help_is_actionable(route):
    for name, f in route.fields.items():
        assert f.label[:1].isupper() and not f.label.endswith("."), (name, f.label)
        text = f.help + " " + (f.example or "")
        for n in NAMES:
            text = text.replace(n, "")
        assert not BANNED.search(text), (name, BANNED.search(text).group(0))
        for marker in ("Find it:", "Default:", "Example:"):
            assert marker not in f.help, (name, f"{marker} belongs in its own key")
        if not f.advanced:
            assert len(f.help) >= 120, (name, len(f.help))
        if f.type in ("string", "int", "array") and not f.secret:
            assert f.example, (name, "needs an example")


@pytest.mark.parametrize("route", ARM_ROUTES, ids=lambda r: r.id)
def test_examples_are_valid_values(route):
    for name, f in route.fields.items():
        if not f.example:
            continue
        if f.type == "int":
            v = int(f.example)
            assert (f.min is None or v >= f.min) and (f.max is None or v <= f.max), (name, v)
        if f.type in ("array", "object"):
            parsed = json.loads(f.example)
            assert isinstance(parsed, list if f.type == "array" else dict), name
            if f.allowed and f.type == "array":
                assert set(parsed) <= {a["value"] for a in f.allowed}, name
        if f.allowed and f.type in ("string", "int"):
            assert (int(f.example) if f.type == "int" else f.example) in [a["value"] for a in f.allowed], name


def test_offer_and_catalog_lists_are_real():
    dp = model.route("dataplane-own-app").fields
    assert [a["value"] for a in dp["workspaceSku"].allowed] == ["PerGB2018"]
    assert [a["value"] for a in dp["asimSchemas"].allowed] == sorted(p.stem for p in model.ASIM_DIR.glob("*.kql"))
    ev = model.route("everything").fields
    assert [a["value"] for a in ev["enabledAnalyticsRules"].allowed] == ["finding", "high-or-critical", "repeated-auth-failures",
                                                                          "data-stopped", "new-source", "ingestion-errors"]
    assert "okta" in [a["value"] for a in ev["nativeVendors"].allowed]


def test_tooltip_format():
    f = model.route("everything").fields["dataCollectionRuleName"]
    tip = f.tooltip()
    assert tip.startswith(f.help) and "Find it: Azure portal > Monitor" in tip
    assert tip.index("Find it:") < tip.index("Example:") < tip.index("Default: abstract-dcr.")
    loc = model.route("discovery").fields["location"]
    assert loc.default == "the resource group's region" and loc.expression_default


# ------------------------------------------------------------------------------------------------ generated forms
def test_generated_forms_are_current():
    assert forms.main(check=True) == 0, "run python3 -m tools.sentinel_wizards.forms"


def test_push_form_copies_are_byte_identical():
    paths = forms.outputs_path("push-connector")
    assert len({p.read_bytes() for p in paths}) == 1


def _form(route):
    return json.loads(forms.outputs_path(route.id)[0].read_text(encoding="utf-8"))


def _elements(els, prefix):
    """(path, element) for every control, with the Section name in the path of the controls inside it."""
    for e in els:
        if e["type"] == "Microsoft.Common.Section":
            yield from _elements(e["elements"], f"{prefix}.{e['name']}")
        yield f"{prefix}.{e['name']}", e


def _controls(doc):
    p = doc["parameters"]
    out = dict(_elements(p["basics"], "basics"))
    for st in p["steps"]:
        out.update(_elements(st["elements"], f"steps('{st['name']}')"))
    return out


def _exprs(node):
    if isinstance(node, dict):
        for v in node.values():
            yield from _exprs(v)
    elif isinstance(node, list):
        for v in node:
            yield from _exprs(v)
    elif isinstance(node, str) and node.startswith("[") and node.endswith("]"):
        yield node[1:-1]


def _code(expr):
    return re.sub(r"'(?:[^']|'')*'", "''", expr)


@pytest.mark.parametrize("route", FORM_ROUTES, ids=lambda r: r.id)
def test_form_brand_header_and_support(route):
    doc = _form(route)
    entry = BRAND["forms"]["templates"][route.template]
    desc = doc["parameters"]["config"]["basics"]["description"]
    folder = entry.get("logoFolder", route.template)
    from tools.templates import homes
    assert desc.startswith(f'<img src="{homes.raw_file(f"templates/azure/{folder}/" + BRAND["hosting"]["formLogoFile"])}"')
    assert f"**{entry['title']}**" in desc and entry["description"] in desc and route.pitch in desc
    if route.template != F.PUSH:
        assert entry["title"] == model.template_yml(route.template)["title"]
    assert [e["name"] for e in doc["parameters"]["basics"]][-1] == BRAND["forms"]["support"]["name"]


@pytest.mark.parametrize("route", FORM_ROUTES, ids=lambda r: r.id)
def test_form_outputs_are_template_parameters_and_cover_the_required_ones(route):
    doc = _form(route)
    params = model.arm(route.template)["parameters"]
    outs = doc["parameters"]["outputs"]
    assert set(outs) <= set(params)
    assert {n for n, p in params.items() if "defaultValue" not in p} <= set(outs)
    if "location" in params:                               # arm-ttk: Location Should Be In Outputs
        assert outs["location"] == "[location()]"


@pytest.mark.parametrize("route", FORM_ROUTES, ids=lambda r: r.id)
def test_every_reference_names_a_control_that_exists(route):
    doc = _form(route)
    controls = _controls(doc)
    names = {p.rsplit(".", 1)[1] for p in controls}
    for expr in _exprs(doc):
        code = _code(expr)
        for step, rest in re.findall(r"steps\('(\w+)'\)((?:\.\w+)+)", expr):
            parts = rest.strip(".").split(".")
            path = f"steps('{step}')." + parts[0]
            if parts[0] == forms.SECTION:
                path += "." + parts[1]
            assert path in controls, (route.id, path)
        for name in re.findall(r"basics\('(\w+)'\)", code + expr):
            assert f"basics.{name}" in controls or name in names, (route.id, name)


@pytest.mark.parametrize("route", FORM_ROUTES, ids=lambda r: r.id)
def test_form_language_shapes_that_stop_the_portal(route):
    code = [_code(e) for e in _exprs(_form(route))]
    called = {m for c in code for m in re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(", c)}
    assert called <= KNOWN, called - KNOWN
    assert not [c for c in code if re.search(r"[\)\w]\[", c)], "bracket indexing"
    assert not [c for c in code if re.search(r"parse\((substring|replace|coalesce\(steps)\(", c)], "parse of cut-up text"
    assert not [c for c in code if c.count("first(filter(") != c.count("coalesce(first(filter(")], "unguarded first()"
    tc = _form(route)["parameters"]["outputs"].get("tableColumns")
    if tc:
        assert tc.startswith("[parse(if("), "parse() must sit outside if()"


@pytest.mark.parametrize("route", FORM_ROUTES, ids=lambda r: r.id)
def test_every_control_with_a_value_has_a_tooltip(route):
    for path, e in _controls(_form(route)).items():
        if e["type"] in VALUE_LESS:
            continue
        tip = e.get("toolTip")
        if isinstance(tip, dict):
            tip = " ".join(tip.values())
        assert tip and len(tip) >= 60, (route.id, path)


@pytest.mark.parametrize("route", FORM_ROUTES, ids=lambda r: r.id)
def test_arm_ttk_createuidefinition_rules(route):
    doc = _form(route)
    assert doc["handler"] == "Microsoft.Azure.CreateUIDef"
    assert doc["$schema"].endswith("CreateUIDefinition.MultiVm.json#")
    params = model.arm(route.template)["parameters"]
    controls = _controls(doc)
    for path, e in controls.items():
        if e["type"] == "Microsoft.Common.TextBox":         # Textboxes Are Well Formed, Validations Must Have Message
            c = e.get("constraints", {})
            rules = c.get("validations") or ([{"regex": c["regex"], "message": c.get("validationMessage")}] if c.get("regex") else [])
            assert rules, (route.id, path, "no validation")
            assert all(r.get("message") for r in rules), (route.id, path)
        if e["type"] == "Microsoft.Common.PasswordBox":
            assert e["constraints"].get("regex") and e["constraints"].get("validationMessage"), path
            assert e["options"].get("hideConfirmation") is False, path
        if e["type"] in ("Microsoft.Common.DropDown", "Microsoft.Common.OptionsGroup") and "defaultValue" in e:
            allowed = e["constraints"]["allowedValues"]
            if isinstance(allowed, list) and not e.get("multiselect"):
                assert e["defaultValue"] in [a["label"] for a in allowed], (route.id, path)
    # Password Textboxes Must Be Used For Password Parameters
    for name, value in doc["parameters"]["outputs"].items():
        if params[name]["type"].lower() == "securestring":
            types = {controls[f"steps('{s}').{n}"]["type"] for s, n in re.findall(r"steps\('(\w+)'\)\.(\w+)", value)}
            assert "Microsoft.Common.PasswordBox" in types and "Microsoft.Common.TextBox" not in types, name
    # Allowed Values Should Actually Be Allowed: a control that feeds a parameter directly offers only allowed values.
    for name, value in doc["parameters"]["outputs"].items():
        allowed = params[name].get("allowedValues")
        if not allowed:
            continue
        for s, n in set(re.findall(r"steps\('(\w+)'\)\.(?:advanced\.)?(\w+)", value)):
            if n != name:
                continue                                   # a condition, not the value
            el = controls.get(f"steps('{s}').{n}") or controls.get(f"steps('{s}').advanced.{n}")
            if el and isinstance(el.get("constraints", {}).get("allowedValues"), list):
                assert {a["value"] for a in el["constraints"]["allowedValues"]} <= set(allowed), (route.id, name)


def test_advanced_fields_sit_in_sections_shown_only_on_every_setting():
    for route in FORM_ROUTES:
        doc = _form(route)
        form = forms.Form(route)
        form.build()
        for st in doc["parameters"]["steps"]:
            for e in st["elements"]:
                if e["type"] == "Microsoft.Common.Section":
                    assert e["visible"] == f"[{forms.ALL}]"
                    # every control in the Section sets an advanced field, a picker's sub-controls included
                    assert all(route.fields[form.owner[c["name"]]].advanced for c in e["elements"]), route.id
        for name, value in doc["parameters"]["outputs"].items():
            f = route.fields.get(name)
            # location is the Basics region, always sent; FORM_SENDS are fixed values another control makes moot
            if f and f.advanced and name != "location" and name not in forms.FORM_SENDS.get(route.template, {}):
                assert value.startswith("[if(") or value.startswith("[parse(if("), (route.id, name)


def test_builder_and_portal_show_the_same_fields():
    for route in FORM_ROUTES:
        outs = set(_form(route)["parameters"]["outputs"]) - set(forms.FORM_CONSTANTS.get(route.template, {})) - {"location"}
        params = model.arm(route.template)["parameters"]
        shown = {n for n in route.fields if n != "location" and str(params[n].get("defaultValue")) not in forms.NO_LITERAL}
        assert outs == shown, (route.id, sorted(outs ^ shown))


def test_discovery_picks_any_resource_group_and_reads_the_row():
    doc = _form(model.route("discovery"))
    api = next(e for e in doc["parameters"]["steps"][0]["elements"] if e["name"] == "wsApi")
    assert "resourceGroup =~" not in api["request"]["body"]["query"]
    outs = doc["parameters"]["outputs"]
    assert ".resourceGroup," in outs["workspaceResourceGroup"] and ".subscriptionId," in outs["workspaceSubscriptionId"]
    assert "forceUpdateTag" not in outs
    assert "portal-ui" in load_template(model.AZURE / F.DISCOVERY).formats


def test_push_form_replaces_typed_name_and_region_with_the_picker():
    doc = _form(model.route("push-connector"))
    outs = doc["parameters"]["outputs"]
    assert set(outs) == {"location", "workspace", "workspace-location"}
    assert "wsApi.data" in outs["workspace-location"]
    text = json.dumps(doc)
    assert "31 March 2027" in text and "stored twice" in text


@pytest.mark.parametrize("template", [F.DATAPLANE, F.APP_BY_SCRIPT])
def test_asim_list_matches_the_mappings(template):
    assert tparams.asim_problems(load_template(model.AZURE / template)) == []


# ------------------------------------------------------------------------------------------------ dashboard_data()
ROUTE_KEYS = {"id", "group", "label", "pitch", "recommended", "kind", "template", "templateUri", "portalUrl", "scope",
              "terraform", "fixed", "creates", "neverTouches", "permissions", "steps", "fields", "next"}
FIELD_KEYS = {"label", "type", "default", "allowed", "min", "max", "help", "findIt", "example", "advanced", "required",
              "secret", "showIf", "requiredIf"}


def test_dashboard_data_is_deterministic():
    assert export.to_text() == export.to_text()
    assert json.loads(export.to_text()) == export.dashboard_data()


def test_dashboard_data_matches_the_contract():
    d = export.dashboard_data()
    assert set(d) == {"schema", "mirror", "groups", "routes"} and d["schema"] == "abstract-sentinel-wizards/1"
    assert d["mirror"] == {"repo": "https://github.com/IamABS3C/abstract-cloud-templates"}
    assert [g["id"] for g in d["groups"]] == ["solution", "standalone"]
    for r in d["routes"]:
        assert set(r) == ROUTE_KEYS, r["id"]
        assert r["kind"] in ("arm", "cli", "steps")
        assert r["group"] in ("solution", "standalone")
        for s in r["steps"]:
            assert set(s) == {"id", "label", "intro", "fields"} and set(s["fields"]) <= set(r["fields"])
        for name, f in r["fields"].items():
            assert set(f) <= FIELD_KEYS and {"label", "type", "help", "advanced", "required", "secret"} <= set(f), name
            assert f["type"] in ("string", "int", "bool", "array", "object", "securestring")
            for k in f.get("showIf", {}):
                assert k in r["fields"], (r["id"], name, k)
            if f["secret"]:
                assert f["default"] in ("", None)
        if r["kind"] == "arm":
            assert r["portalUrl"].startswith("https://portal.azure.com/#create/Microsoft.Template/uri/")
            assert "createUIDefinitionUri" in r["portalUrl"], r["id"]
        else:
            assert r["portalUrl"] is None and not r["fields"]


def test_dashboard_portal_links():
    d = {r["id"]: r for r in export.dashboard_data()["routes"]}
    assert d["dataplane-content"]["portalUrl"].endswith("forms%2FcreateUiDefinition.dataplane-content.json")
    assert d["custom"]["portalUrl"].endswith("azure-destination-sentinel-solution%2FcreateUiDefinition.json")
    from tools.templates import homes
    # The push connector package publishes to the destinations repository at the path homes.json gives it.
    assert d["push-connector"]["templateUri"] == homes.raw_file("docs/public/sentinel-guide/files/abstract-sentinel-push-connector.json")
    assert d["push-connector"]["templateUri"].startswith(_dest_raw())
    assert d["push-connector"]["portalUrl"].endswith("abstract-sentinel-push-connector.form.json")
    assert "discovery" not in d
    assert d["ingestion-api"]["next"] == [{"label": "The steps", "href": "#automate-api"},
                                          {"label": "Send a test event", "href": "#automate-api-test"}]
    assert d["dataplane-content"]["terraform"] is True and d["app-by-script"]["terraform"] is False


def _dest_raw() -> str:
    from tools.templates import homes
    return f"{homes.RAW_HOST}/{homes.DESTINATIONS}/{homes.BRANCH}/"


def _repo_file(url: str):
    """The source file behind a public raw URL, in either public home (tools/templates/homes.json)."""
    from tools.templates import homes
    if url.startswith(_dest_raw()):
        want = url[len(_dest_raw()):]
        for f in [*(model.REPO / "templates").rglob("*"), *(model.REPO / "docs/public").rglob("*")]:
            if f.is_file() and homes.destination_path(f.relative_to(model.REPO).as_posix()) == want:
                return f
        return model.REPO / "does-not-exist"
    rel = url[len(export.RAW):]
    return model.REPO / rel.replace("docs/sentinel-guide/", "docs/public/sentinel-guide/", 1)


def test_portal_and_template_links_point_at_files_in_this_repository():
    """A link to a file the mirror will not have opens a 404 in the portal with nothing failing. The solution's preset
    forms (forms/createUiDefinition.<route>.json) are generated by build_forms.py."""
    from urllib.parse import unquote
    for r in export.dashboard_data()["routes"]:
        urls = [r["templateUri"]] if r["templateUri"] else []
        if r["portalUrl"]:
            rest = r["portalUrl"][len(export.PORTAL):]
            urls += [unquote(u) for u in rest.split("/createUIDefinitionUri/")]
        for u in urls:
            assert u.startswith((export.RAW, _dest_raw())) and _repo_file(u).is_file(), (r["id"], u)


def test_portal_and_template_links_are_in_the_publish_plan(tmp_path):
    """A file in this repository is not enough: the mirror carries only what publish's allowlist lets through, and a link to
    a file it refuses opens a 404 in the portal. Builds the mirror of this repository with publish's own planner."""
    from pathlib import Path
    from urllib.parse import unquote
    from tools.templates import publish
    from tools.templates import publish_destinations
    files = set(publish.build_mirror(Path(model.REPO).resolve(), tmp_path / "mirror"))
    dest = {d for _, d in publish_destinations.plan_files(Path(model.REPO).resolve())[0]}
    for r in export.dashboard_data()["routes"]:
        urls = [r["templateUri"]] if r["templateUri"] else []
        if r["portalUrl"]:
            urls += [unquote(u) for u in r["portalUrl"][len(export.PORTAL):].split("/createUIDefinitionUri/")]
        for u in urls:
            if u.startswith(_dest_raw()):
                assert u[len(_dest_raw()):] in dest, (r["id"], u)
            else:
                assert u.startswith(export.RAW) and u[len(export.RAW):] in files, (r["id"], u)


def test_routes_with_the_data_plane_off_require_the_workspace_name():
    for r in ROUTES:
        if r.fixed.get("deployDataPlane") is False:
            assert r.fields["workspaceName"].required, r.id


def test_enable_sentinel_is_false_for_an_existing_workspace():
    for rid in ("dataplane-own-app", "app-by-script"):
        out = _form(model.route(rid))["parameters"]["outputs"]["enableSentinel"]
        assert out.endswith(", equals(steps('workspace').workspaceMode, 'new'))]"), out


def test_write_json(tmp_path):
    p = export.write_json(tmp_path / "x" / "wizard.json")
    assert json.loads(p.read_text()) == export.dashboard_data()


# ------------------------------------------------------------------------------------------------ pickers
# The documented properties of the selector elements (Microsoft Learn, createUiDefinition elements reference). Neither
# documents constraints for ResourceSelector, so it cannot be made required: a blocker does that.
RESOURCE_SELECTOR_KEYS = {"name", "type", "label", "toolTip", "resourceType", "options", "visible"}
SP_SELECTOR_KEYS = {"name", "type", "label", "toolTip", "defaultValue", "constraints", "options", "visible"}


def _flat(doc):
    for path, e in _controls(doc).items():
        yield path, e


def _by_name(doc):
    return {p.rsplit(".", 1)[1]: e for p, e in _controls(doc).items()}


PICKED = {
    "dataplane-own-app": {"principalIdMode": "Microsoft.Common.OptionsGroup",
                          "principalIdApp": "Microsoft.Common.ServicePrincipalSelector",
                          "principalIdManual": "Microsoft.Common.TextBox",
                          "dcApi": "Microsoft.Solutions.ArmApiControl",
                          "dceMode": "Microsoft.Common.OptionsGroup", "dceNameNew": "Microsoft.Common.TextBox",
                          "dceExisting": "Microsoft.Common.DropDown", "noDceBlock": "Microsoft.Common.TextBox",
                          "dcrMode": "Microsoft.Common.OptionsGroup", "dcrNameNew": "Microsoft.Common.TextBox",
                          "dcrExisting": "Microsoft.Common.DropDown", "noDcrBlock": "Microsoft.Common.TextBox",
                          "dcrForeign": "Microsoft.Common.InfoBox",
                          "lakeCategories": "Microsoft.Common.DropDown", "lakeCategoriesOther": "Microsoft.Common.TextBox",
                          "existingRegion": "Microsoft.Common.InfoBox", "newRegion": "Microsoft.Common.InfoBox"},
    "app-by-script": {"dceMode": "Microsoft.Common.OptionsGroup", "dceExisting": "Microsoft.Common.DropDown",
                      "dcrMode": "Microsoft.Common.OptionsGroup", "dcrExisting": "Microsoft.Common.DropDown",
                      "managedIdentityResourceIdMode": "Microsoft.Common.OptionsGroup",
                      "managedIdentityResourceIdPick": "Microsoft.Solutions.ResourceSelector",
                      "managedIdentityResourceIdBlock": "Microsoft.Common.TextBox",
                      "managedIdentityResourceIdManual": "Microsoft.Common.TextBox",
                      "existingKeyVaultResourceIdMode": "Microsoft.Common.OptionsGroup",
                      "existingKeyVaultResourceIdPick": "Microsoft.Solutions.ResourceSelector",
                      "existingKeyVaultResourceIdManual": "Microsoft.Common.TextBox",
                      "secretReaderObjectIdMode": "Microsoft.Common.OptionsGroup",
                      "secretReaderObjectIdApp": "Microsoft.Common.ServicePrincipalSelector",
                      "secretReaderObjectIdManual": "Microsoft.Common.TextBox",
                      "regionInfo": "Microsoft.Common.InfoBox", "existingRegion": "Microsoft.Common.InfoBox"},
    "content-pack": {"apiKeyMode": "Microsoft.Common.OptionsGroup", "abstractApiKey": "Microsoft.Common.PasswordBox",
                     "kvApi": "Microsoft.Solutions.ArmApiControl", "kvNameCheck": "Microsoft.Solutions.ArmApiControl",
                     "keyVaultNameNew": "Microsoft.Common.TextBox", "keyVaultNameExisting": "Microsoft.Common.DropDown",
                     "noKeyVaultBlock": "Microsoft.Common.TextBox", "keyVaultAccessPolicies": "Microsoft.Common.InfoBox",
                     "grantPlaybookRoles": "Microsoft.Common.CheckBox",
                     "keyVaultSecretUriMode": "Microsoft.Common.OptionsGroup",
                     "keyVaultSecretUriPick": "Microsoft.Solutions.ResourceSelector",
                     "keyVaultSecretUriBlock": "Microsoft.Common.TextBox", "secretsApi": "Microsoft.Solutions.ArmApiControl",
                     "keyVaultSecretUriSecret": "Microsoft.Common.DropDown", "noSecretBlock": "Microsoft.Common.TextBox",
                     "keyVaultSecretUriManual": "Microsoft.Common.TextBox", "playbookRoles": "Microsoft.Common.InfoBox"},
    "discovery": {"workspacePicked": "Microsoft.Common.DropDown",
                  "workspaceSubscriptionManual": "Microsoft.Common.DropDown",
                  "workspaceResourceGroupManual": "Microsoft.Common.DropDown",
                  "workspaceNameManual": "Microsoft.Common.DropDown",
                  "subsApi": "Microsoft.Solutions.ArmApiControl", "rgApi": "Microsoft.Solutions.ArmApiControl",
                  "wsListApi": "Microsoft.Solutions.ArmApiControl", "storageNameCheck": "Microsoft.Solutions.ArmApiControl",
                  "storageInGroup": "Microsoft.Solutions.ArmApiControl", "regionInfo": "Microsoft.Common.InfoBox"},
}


@pytest.mark.parametrize("route_id", sorted(PICKED))
def test_upgraded_controls_exist(route_id):
    els = _by_name(_form(model.route(route_id)))
    for name, typ in PICKED[route_id].items():
        assert name in els and els[name]["type"] == typ, (route_id, name)


def test_untouched_forms_have_no_pickers():
    for rid in ("push-connector",):
        types = {e["type"] for e in _by_name(_form(model.route(rid))).values()}
        assert not types & {"Microsoft.Solutions.ResourceSelector", "Microsoft.Common.ServicePrincipalSelector"}, rid


@pytest.mark.parametrize("route", FORM_ROUTES, ids=lambda r: r.id)
def test_selectors_use_only_documented_properties(route):
    for path, e in _flat(_form(route)):
        if e["type"] == "Microsoft.Solutions.ResourceSelector":
            assert set(e) <= RESOURCE_SELECTOR_KEYS, (path, set(e) - RESOURCE_SELECTOR_KEYS)
            assert set(e["options"]["filter"]) <= {"subscription", "location"}
            assert set(e["options"]["filter"].values()) <= {"all", "onBasics"}
        if e["type"] == "Microsoft.Common.ServicePrincipalSelector":
            assert set(e) <= SP_SELECTOR_KEYS, (path, set(e) - SP_SELECTOR_KEYS)
            assert set(e["label"]) == {"password", "certificateThumbprint", "authenticationType", "sectionHeader"}
            assert e["options"] == {"hideCertificate": True}


@pytest.mark.parametrize("route", FORM_ROUTES, ids=lambda r: r.id)
def test_every_resource_selector_has_a_blocker_and_a_typed_fallback(route):
    els = _by_name(_form(route))
    outs = _form(route)["parameters"]["outputs"]
    for name, e in els.items():
        if e["type"] != "Microsoft.Solutions.ResourceSelector":
            continue
        param = name[:-len("Pick")]
        block = els[f"{param}Block"]
        assert block["constraints"]["validations"][0]["isValid"] == "[equals(1, 2)]"
        assert f"empty(coalesce(coalesce(" in block["visible"] and f".{name}, " in block["visible"]
        assert f".{param}Manual" in outs[param] and f".{name}, " in outs[param], param


def test_principal_pickers_send_the_service_principal_object_id():
    for rid, param in (("dataplane-own-app", "principalId"), ("app-by-script", "secretReaderObjectId")):
        out = _form(model.route(rid))["parameters"]["outputs"][param]
        assert f"first(coalesce(steps('" in out and f".{param}App, " in out and ".objectId)" in out, (rid, out)
        assert f".{param}Manual, ''" in out


def test_data_collection_pickers_check_collisions_region_and_ownership():
    for rid in ("dataplane-own-app", "app-by-script"):
        doc = _form(model.route(rid))
        els = _by_name(doc)
        api = els["dcApi"]["request"]
        assert api["method"] == "POST" and "resourceGroup =~" in api["body"]["query"]
        # the Abstract-rule test reads the table name the form sends, not a fixed name
        assert "properties.streamDeclarations" in api["body"]["query"] and "customTableName" in api["body"]["query"]
        for kind in ("dce", "dcr"):
            rules = els[f"{kind}NameNew"]["constraints"]["validations"]
            assert any("isValid" in r and "dcApi.data" in r["isValid"] for r in rules), (rid, kind)
            assert "coalesce(first(filter(" in els[f"{kind}RegionBad"]["visible"], (rid, kind)
            assert not model.route(rid).fields["dataCollectionEndpointName" if kind == "dce" else
                                                "dataCollectionRuleName"].advanced
        assert "isAbstract" in els["dcrForeign"]["visible"]
        outs = doc["parameters"]["outputs"]
        assert outs["dataCollectionEndpointName"].startswith("[if(equals(steps('ingestion').dceMode, 'new')")


def test_lake_categories_match_the_solution_form():
    import importlib.util
    path = model.REPO / "tools" / "sentinel-solution" / "form" / "build_forms.py"
    spec = importlib.util.spec_from_file_location("_solution_build_forms", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert forms.LAKE_CATEGORIES == mod.LAKE_CATEGORIES
    el = _by_name(_form(model.route("dataplane-own-app")))["lakeCategories"]
    assert el["multiselect"] is True and all(a.get("description") for a in el["constraints"]["allowedValues"])
    out = _form(model.route("dataplane-own-app"))["parameters"]["outputs"]["lakeCategories"]
    assert "lakeCategoriesOther" in out and "split(" in out and out.endswith(", parse('[]'))]")
    # With no interaction the portal sends what the builder sends: the template default (no category preselected).
    assert el.get("defaultValue", []) == model.arm(F.DATAPLANE)["parameters"]["lakeCategories"]["defaultValue"] == []


def test_picker_defaults_match_the_template_defaults():
    """A picker's starting value is what the builder sends for the same untouched field: the template default."""
    for rid, kind, param in (("dataplane-own-app", "dce", "dataCollectionEndpointName"),
                             ("dataplane-own-app", "dcr", "dataCollectionRuleName"),
                             ("app-by-script", "dce", "dataCollectionEndpointName"),
                             ("app-by-script", "dcr", "dataCollectionRuleName")):
        els = _by_name(_form(model.route(rid)))
        assert els[f"{kind}Mode"]["defaultValue"] == "Create new"
        assert els[f"{kind}NameNew"]["defaultValue"] == model.arm(model.route(rid).template)["parameters"][param]["defaultValue"]
    sr = _by_name(_form(model.route("app-by-script")))["secretReaderObjectIdMode"]
    assert sr["defaultValue"] == "Nobody for now"          # sends '', the template default
    assert model.arm(F.APP_BY_SCRIPT)["parameters"]["secretReaderObjectId"]["defaultValue"] == ""


def test_discovery_lists_subscriptions_and_resource_groups_instead_of_typing():
    doc = _form(model.route("discovery"))
    els = _by_name(doc)
    assert not [n for n, e in els.items() if e["type"] == "Microsoft.Common.TextBox" and n.startswith("workspace")]
    assert "/subscriptions?api-version=" in els["subsApi"]["request"]["path"]
    assert "/resourcegroups?api-version=" in els["rgApi"]["request"]["path"]
    check = els["storageNameCheck"]["request"]
    assert check["method"] == "POST" and "Microsoft.Storage/checkNameAvailability" in check["path"]
    assert check["body"]["type"] == "Microsoft.Storage/storageAccounts"
    rules = els["storageAccountName"]["constraints"]["validations"]
    assert any("storageNameCheck.nameAvailable" in r.get("isValid", "") for r in rules)
    # The template always creates the account (no existing choice), so the form offers none.
    assert "existing" not in (model.AZURE / F.DISCOVERY / "main.bicep").read_text().split("resource storage ")[1].split("{")[0]


@pytest.mark.parametrize("route", FORM_ROUTES, ids=lambda r: r.id)
def test_lists_that_can_fall_back_to_the_no_op_path_gate_their_rows(route):
    """The no-op GET answers with the operations list, so its value[] must never reach a dropdown."""
    doc = _form(route)
    text = json.dumps(doc)
    for path, e in _flat(doc):
        if e["type"] != "Microsoft.Solutions.ArmApiControl" or forms.NOOP_GET.strip("'") not in e["request"]["path"]:
            continue
        step, name = re.match(r"steps\('(\w+)'\)\.(\w+)", path).groups()
        ref = f"coalesce(steps('{step}').{name}.value"
        assert text.count(ref) == text.count("parse('[]'), " + ref) > 0, (route.id, name)


@pytest.mark.parametrize("route", FORM_ROUTES, ids=lambda r: r.id)
def test_basics_expressions_have_no_escaped_quote(route):
    """An escaped quote inside an expression on Basics stops the sandbox (convertBasicsLocSubRGFunctions, measured)."""
    for e in _form(route)["parameters"]["basics"]:
        for expr in _exprs(e):
            assert not re.search(r"\w''\w", expr), (route.id, e["name"])


@pytest.mark.parametrize("route", FORM_ROUTES, ids=lambda r: r.id)
def test_form_only_controls_take_label_and_tooltip_from_fields(route):
    for path, e in _flat(_form(route)):
        n = path.rsplit(".", 1)[1]
        if n not in F.CONTROLS:
            continue
        tip = e["toolTip"]["password"] if isinstance(e["toolTip"], dict) else e["toolTip"]
        assert tip == forms.ctip(n), (route.id, n)
        if e["type"] == "Microsoft.Common.ServicePrincipalSelector":
            assert e["label"]["sectionHeader"] == F.CONTROLS[n]["label"], n
        else:
            assert e["label"] == F.CONTROLS[n]["label"], (route.id, n)


def test_form_only_controls_are_used_and_never_reach_the_builder():
    used = set()
    for route in FORM_ROUTES:
        used |= set(_by_name(_form(route)))
    assert set(F.CONTROLS) <= used, set(F.CONTROLS) - used
    for r in export.dashboard_data()["routes"]:
        assert not set(r["fields"]) & set(F.CONTROLS), r["id"]
    for name, e in F.CONTROLS.items():
        assert e["label"][:1].isupper() and len(e["help"]) >= 80, name
        assert not BANNED.search(e["help"]), name


def test_regions_are_stated_where_a_template_splits_them():
    texts = {rid: json.dumps(_form(model.route(rid))) for rid in ("dataplane-own-app", "app-by-script", "discovery")}
    assert "the region chosen on Basics" in texts["discovery"]
    assert "The Key Vault this deployment creates and the deployment script go in" in texts["app-by-script"]
    for rid in ("dataplane-own-app", "app-by-script"):
        assert "are created in this region, whatever region is selected on Basics" in texts[rid]


# ------------------------------------------------------------------------------------------------ the Abstract API key
KEY_FIELDS = ("abstractApiKey", "keyVaultName", "keyVaultSecretName", "grantPlaybookRoles")


def test_key_fields_show_only_when_the_deployment_stores_the_key():
    """Solution routes with content, and the content pack: the key and vault fields need keyVaultMode Create or Existing,
    the secret URI needs None. The key is a secret, so the builder asks for it at run time and never writes it."""
    for rid in ("content", "dataplane-content", "everything", "custom", "content-pack"):
        r = model.route(rid)
        for n in KEY_FIELDS:
            assert r.fields[n].show_if["keyVaultMode"] == ["Create", "Existing"], (rid, n)
        assert r.fields["keyVaultSecretUri"].show_if["keyVaultMode"] == "None", rid
        assert r.fields["abstractApiKey"].secret and r.fields["abstractApiKey"].example is None, rid
        step = next(s for s in r.steps if "keyVaultMode" in s.fields)
        assert step.label == "Playbooks" and set(KEY_FIELDS) <= set(step.fields), rid
        if r.template == F.SOLUTION:
            assert r.fields["keyVaultMode"].show_if["deployPlaybooks"] is True, rid
    for rid in ("dataplane",):
        assert "keyVaultMode" not in model.route(rid).fields, rid
    # the app-by-script vault keeps its own meaning and labels
    assert model.route("app-by-script").fields["keyVaultMode"].label == "Where the client secret is kept"
    assert model.route("content-pack").fields["keyVaultMode"].label == "Store the Abstract API key"


def test_a_list_in_show_if_needs_a_string_enum():
    bad = {**next(r for r in R.ROUTES if r["id"] == "content-pack"), "id": "bad-any-of",
           "steps": [{"id": "s", "label": "S", "intro": "", "fields": [
               "workspace", ("customTableName", {"showIf": {"workspace": ["a", "b"]}})]}]}
    with pytest.raises(model.RouteError, match="allowed values"):
        model.build_route(bad)
    ok = {**bad, "steps": [{"id": "s", "label": "S", "intro": "", "fields": [
        "keyVaultMode", ("keyVaultName", {"showIf": {"keyVaultMode": ["Create", "Existing"]}})]}]}
    assert model.build_route(ok).fields["keyVaultName"].show_if == {"keyVaultMode": ["Create", "Existing"]}
    with pytest.raises(model.RouteError, match="allowed values"):
        model.build_route({**ok, "steps": [{"id": "s", "label": "S", "intro": "", "fields": [
            "keyVaultMode", ("keyVaultName", {"showIf": {"keyVaultMode": ["Create", "Sometimes"]}})]}]})


def test_content_pack_key_choice_mirrors_the_solution_playbooks_tab():
    doc = _form(model.route("content-pack"))
    els, outs = _by_name(doc), doc["parameters"]["outputs"]
    mode = els["apiKeyMode"]
    assert mode["defaultValue"] == "Later"
    assert [a["value"] for a in mode["constraints"]["allowedValues"]] == ["later", "create", "existing", "secret"]
    key = els["abstractApiKey"]
    assert key["label"] == {"password": "Abstract API key", "confirmPassword": "Confirm the Abstract API key"}
    assert key["options"]["hideConfirmation"] is False and key["constraints"]["required"] is True
    # hidden controls send the template defaults, so Later deploys exactly as before
    assert outs["keyVaultMode"].endswith("'Existing', 'None'))]")
    assert outs["abstractApiKey"].endswith(", coalesce(steps('automation').abstractApiKey, ''), '')]")
    assert outs["keyVaultSecretName"].endswith(", 'abstract-api-key')]")
    assert outs["grantPlaybookRoles"].endswith(", bool('true'))]")
    assert outs["keyVaultName"].endswith(", '')]")
    assert "'?api-version=7.4'" in outs["keyVaultSecretUri"]
    # a new vault's name is checked with Azure; an existing one comes from this resource group only
    assert "Microsoft.KeyVault/checkNameAvailability" in els["kvNameCheck"]["request"]["path"]
    assert "resourceGroup =~" in els["kvApi"]["request"]["body"]["query"]
    assert re.match(forms.TEXT_RULES["keyVaultSecretUri"][0],
                    "https://myvault.vault.azure.net/secrets/abstract-api-key?api-version=7.4")
    assert not re.match(forms.TEXT_RULES["keyVaultSecretUri"][0], "https://myvault.vault.azure.net/secrets/abstract-api-key")


def _all_form_files():
    """Every portal form in the repo: the generated standalone forms, the solution form, its presets and Template Spec form,
    and the copies the playbook site publishes."""
    root = model.REPO
    pats = ["templates/**/createUiDefinition*.json", "templates/**/uiFormDefinition.json", "tools/**/*createUiDefinition*.json",
            "tools/**/*.form.json", "docs/public/**/*createUiDefinition*.json", "docs/public/**/*.form.json"]
    return sorted({p for pat in pats for p in root.glob(pat)})


def test_no_form_output_is_a_bare_empty_string_expression():
    # The portal does not evaluate "['']": it sends the four characters ['']. Measured in the sandbox 2026-11-12 on
    # keyVaultNameSuffix. An empty output is written as "" instead.
    files = _all_form_files()
    assert len(files) >= 10, files
    bad = []
    for path in files:
        doc = json.loads(path.read_text(encoding="utf-8"))
        outs = doc.get("parameters", {}).get("outputs") or doc.get("view", {}).get("outputs", {}).get("parameters", {}) or {}
        bad += [f"{path.relative_to(model.REPO)}:{k}" for k, v in outs.items() if isinstance(v, str) and v.replace(" ", "") == "['']"]
    assert not bad, bad


def test_built_mirror_passes_the_publish_link_check(tmp_path):
    """CI's catalog step runs publish.check_mirror over the built mirror, and the guide page carries the builder's data. A
    raw link that names no file (the bare mirror root) failed it there on PR 68 while every local test passed. The
    restricted-name gate needs the private list, so it gets a pattern that matches nothing; CI runs the real list."""
    from pathlib import Path
    from tools.templates import publish
    out = tmp_path / "mirror"
    publish.build_mirror(Path(model.REPO).resolve(), out)
    assert publish.check_mirror(out, name_patterns="zz-no-such-name-zz") == []
