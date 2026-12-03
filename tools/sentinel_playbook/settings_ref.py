"""Every setting of every Sentinel template, generated from the templates themselves so the reference cannot drift.

For each azuredeploy.json parameter: its type, default, limits and allowed values, the template's own description, and where
the portal form (createUiDefinition.json) sets it, found by reading which form fields each form output reads. A setting no
form output sets is marked "file or command line only". Secure settings never show a value.

settings(folder) returns the rows; coverage() returns {template: (described, total)} so a test can require every setting."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
AZURE = REPO / "templates/azure"
SENTINEL_TEMPLATES = ["azure-destination-sentinel-solution", "azure-destination-sentinel", "azure-destination-sentinel-app-by-script",
                      "azure-destination-sentinel-discovery", "azure-destination-sentinel-content-pack"]

_STEP_REF = re.compile(r"steps\('([^']+)'\)\.([A-Za-z0-9_]+)\.([A-Za-z0-9_\-]+)|steps\('([^']+)'\)\.([A-Za-z0-9_\-]+)")
_BASIC_REF = re.compile(r"basics\('([A-Za-z0-9_\-]+)'\)")
# Form fields that steer the form but are not themselves a setting's value.
_NOT_INPUT = {"ArmApiControl", "InfoBox", "TextBlock", "Section"}
_STEERING = {"choice", "depth", "partDataPlane", "partContent", "partDiscovery", "workspaceMode"}


@dataclass
class Setting:
    name: str
    type: str
    default: str
    limits: str
    allowed: list[str]
    description: str
    secure: bool
    form: list[str] = field(default_factory=list)   # "Tab › Field label" of the fields that set it
    shown_when: list[str] = field(default_factory=list)  # fields that must be on before those fields appear
    advanced: bool = False                           # shown only under "All settings"


def _label(el: dict) -> str:
    lab = el.get("label")
    if isinstance(lab, dict):
        lab = lab.get("sectionHeader") or lab.get("password") or next(iter(lab.values()), "")
    if not lab and el.get("type", "").endswith("TagsByResource"):
        lab = "Tags"
    return (lab or el["name"]).strip()


def _form_index(ui: dict) -> dict[tuple[str, str], tuple]:
    """(step name, element name) -> (tab label, field label, advanced-only, visible expression). Basics use step 'basics'."""
    idx: dict[tuple[str, str], tuple] = {}

    def walk(step: str, tab: str, els: list[dict]):
        for el in els:
            vis = el.get("visible")
            adv = isinstance(vis, str) and "equals(basics('depth'), 'all')" in vis
            if el.get("type", "").split(".")[-1] not in _NOT_INPUT:
                idx[(step, el["name"])] = (tab, _label(el), adv, vis if isinstance(vis, str) else "")
            if el.get("elements"):
                walk(step, tab, el["elements"])

    p = ui["parameters"]
    walk("basics", "Basics", p.get("basics", []))
    for st in p.get("steps", []):
        walk(st["name"], st["label"], st.get("elements", []))
    return idx


def _form_paths(expr: str, idx: dict) -> tuple[list[str], list[str], bool]:
    """(fields that set the value, fields that only switch those fields on, advanced-only) for one form output.
    A field is a switch when another field the output reads is shown only when it is set. The fields that steer the whole
    form (what to deploy, new or existing workspace, which settings to show) count only when the output reads nothing else."""
    if expr.strip() == "[location()]":
        return ["Basics › Region"], [], False
    refs = _refs(expr, idx, skip_steering=True) or _refs(expr, idx, skip_steering=False)
    def is_switch(key):
        n = key[1]
        return any(o != key and (f".{n})" in idx[o][3] or f".{n}," in idx[o][3] or f"('{n}')" in idx[o][3]) for o in refs)
    value = [k for k in refs if not is_switch(k)] or refs
    switches = [k for k in refs if k not in value]
    name = lambda k: f"{idx[k][0]} › {idx[k][1]}"
    adv = bool(value) and all(idx[k][2] for k in value)
    return [name(k) for k in value], [name(k) for k in switches], adv


def _refs(expr: str, idx: dict, skip_steering: bool) -> list[tuple[str, str]]:
    found = []
    for m in _STEP_REF.finditer(expr):
        key = (m.group(1), m.group(3)) if m.group(1) else (m.group(4), m.group(5))
        if key in idx and key not in found:
            found.append(key)
    for m in _BASIC_REF.finditer(expr):
        key = ("basics", m.group(1))
        if skip_steering and m.group(1) in _STEERING:
            continue
        if key in idx and key not in found:
            found.append(key)
    return found


def _fmt(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (dict, list)):
        s = json.dumps(v)
        return s if len(s) <= 80 else s[:77] + "…"
    return "" if v is None else str(v)


def settings(folder: str) -> list[Setting]:
    tdir = AZURE / folder
    params = json.loads((tdir / "azuredeploy.json").read_text(encoding="utf-8"))["parameters"]
    ui_path = tdir / "createUiDefinition.json"
    outputs, idx = {}, {}
    if ui_path.is_file():
        ui = json.loads(ui_path.read_text(encoding="utf-8"))
        outputs, idx = ui["parameters"].get("outputs", {}), _form_index(ui)
    rows = []
    for name, p in params.items():
        secure = p.get("type", "").lower().startswith("secure")
        lim = []
        for a, b in (("minValue", "min"), ("maxValue", "max"), ("minLength", "min length"), ("maxLength", "max length")):
            if a in p:
                lim.append(f"{b} {p[a]}")
        form, switches, adv = _form_paths(outputs[name], idx) if isinstance(outputs.get(name), str) else ([], [], False)
        rows.append(Setting(name=name, type=p.get("type", ""), default="" if secure else _fmt(p.get("defaultValue")),
                            limits=", ".join(lim), allowed=[_fmt(v) for v in p.get("allowedValues", [])],
                            description=(p.get("metadata") or {}).get("description", "").strip(), secure=secure,
                            form=form, shown_when=switches, advanced=adv))
    return rows


def coverage() -> dict[str, tuple[int, int]]:
    """{template: (settings with a description, all settings)}."""
    out = {}
    for f in SENTINEL_TEMPLATES:
        rows = settings(f)
        out[f] = (sum(1 for r in rows if r.description), len(rows))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# HTML. Rows are grouped by the portal form tab that sets them; settings no form field sets come last.
# ---------------------------------------------------------------------------------------------------------------------
from html import escape as _e  # noqa: E402

TITLES = {
    "azure-destination-sentinel-solution": "Abstract Security for Microsoft Sentinel (the solution)",
    "azure-destination-sentinel": "Sentinel data plane only",
    "azure-destination-sentinel-app-by-script": "Data plane and the Abstract app, created by a script",
    "azure-destination-sentinel-discovery": "Discovery report",
    "azure-destination-sentinel-content-pack": "Content pack (older; use the solution's Content part instead)",
}
NO_FORM = "Template file or command line only"


def _code(s: str) -> str:
    return f"<code>{_e(s)}</code>"


def anchor(folder: str, name: str) -> str:
    """The solution's settings own the short anchors (set-<name>); the other templates are prefixed, so ids stay unique."""
    short = folder.replace("azure-destination-sentinel", "").strip("-")
    return f"set-{name}" if short == "solution" else f"set-{short or 'dataplane'}-{name}"


def _row(r: Setting, folder: str) -> str:
    badges = []
    if r.advanced:
        badges.append('<span class="b adv">Show every setting</span>')
    if r.secure:
        badges.append('<span class="b sec">Secret: never shown, never logged</span>')
    where = "<br>".join(_e(p) for p in r.form) if r.form else f'<span class="muted">{NO_FORM}</span>'
    if r.shown_when:
        where += '<div class="when">Appears after: ' + "; ".join(_e(p) for p in r.shown_when) + "</div>"
    val = [f"<div>{_e(r.type)}</div>"]
    if r.default not in ("", None) and not r.secure:
        val.append(f"<div>Default {_code(r.default)}</div>")
    if r.limits:
        val.append(f"<div>{_e(r.limits)}</div>")
    if r.allowed:
        val.append("<div>One of " + ", ".join(_code(a) for a in r.allowed) + "</div>")
    return (f'<tr id="{_e(anchor(folder, r.name))}"><th scope="row">{_code(r.name)}{"".join(badges)}</th>'
            f'<td>{where}</td><td class="val">{"".join(val)}</td><td>{_e(r.description)}</td></tr>')


def render_template(folder: str) -> str:
    rows = settings(folder)
    tabs: dict[str, list[Setting]] = {}
    for r in rows:
        tab = r.form[0].split(" › ")[0] if r.form else NO_FORM
        tabs.setdefault(tab, []).append(r)
    order = sorted(tabs, key=lambda t: (t == NO_FORM,))
    body = "".join(f'<tr class="grp"><th colspan="4">{_e(t)}</th></tr>' + "".join(_row(r, folder) for r in tabs[t]) for t in order)
    return (f'<section class="tpl" id="tpl-{_e(folder)}"><h2>{_e(TITLES.get(folder, folder))}</h2>'
            f'<p class="meta">{_code(f"templates/azure/{folder}")} · {len(rows)} settings</p>'
            '<div class="tblwrap"><table class="set"><thead><tr><th>Setting</th><th>Where in the portal form</th>'
            f'<th>Type, default, allowed</th><th>What it does, when to change it, where to find the value</th></tr></thead><tbody>{body}</tbody></table></div></section>')
