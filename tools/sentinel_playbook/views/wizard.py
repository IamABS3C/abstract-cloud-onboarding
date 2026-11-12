"""Builder: pick a deployment route from a menu, fill in only the fields it needs, and take away the Deploy to Azure link, the az and
PowerShell commands, a parameters.json and, where the template has Terraform, a terraform.tfvars.

Every route, field, label, default and help text comes from tools.sentinel_wizards.export.dashboard_data() (ctx.wizard), the same
definition the portal forms are generated from. The menu and the print summary are rendered here; the form and the commands are
rendered in the browser by wizard.js from window.WIZARD."""
from __future__ import annotations

from html import escape as e

from ..shell import Edition, View
from . import Ctx
from ._html import section

C = "var(--pink)"

# The same words wizard.js (EXPR_WORDS) uses for a default that is an ARM expression.
EXPR_WORDS = {
    "[resourceGroup().location]": "the resource group's region",
    "[resourceGroup().name]": "this resource group",
    "[subscription().subscriptionId]": "this subscription",
    "[utcNow()]": "the time of the deployment",
}
KIND_WORDS = {"arm": "Deploy to Azure, Azure CLI, PowerShell or a parameters file", "cli": "A shell only, with the template's deploy.sh",
              "steps": "Steps in the Azure portal"}


def badges(route: dict) -> list[tuple[str, str]]:
    """The same badges wizard.js shows: (css class, text)."""
    out = []
    if route.get("recommended"):
        out.append(("rec", "Recommended"))
    if route.get("kind") == "cli":
        out.append(("cli", "CLI only"))
    if route.get("kind") == "steps":
        out.append(("steps", "Steps"))
    if route.get("preview") or "push" in (route.get("id") or ""):
        out.append(("pre", "Preview"))
    return out


def default_words(field: dict) -> str:
    d = field.get("default")
    if d is None or d == "":
        return ""
    if isinstance(d, str) and d.startswith("[") and d.endswith("]") and not d.startswith("[["):
        return EXPR_WORDS.get(d, "set by the template")
    if isinstance(d, bool):
        return "on" if d else "off"
    if isinstance(d, (list, dict)):
        import json

        return json.dumps(d)
    return str(d)


def _badges_html(route: dict) -> str:
    return "".join(f'<i class="{c}">{e(t)}</i>' for c, t in badges(route))


def _menu(data: dict) -> str:
    routes = data.get("routes") or []
    groups = []
    for g in data.get("groups") or []:
        mine = [r for r in routes if r.get("group") == g["id"]]
        if not mine:
            continue
        items = "".join(
            f'<li><button type="button" class="wz-route" data-route="{e(r["id"])}" aria-current="false" aria-controls="wz-form">'
            f'<b>{e(r["label"])}</b><span class="wz-badges">{_badges_html(r)}</span><span class="wz-rp">{e(r.get("pitch") or "")}</span></button></li>'
            for r in mine)
        groups.append(f'<div class="wz-group"><p class="cl" style="--c:var(--teal)">{e(g["label"])}</p>'
                      + (f'<p class="wz-gi">{e(g["intro"])}</p>' if g.get("intro") else "") + f"<ul>{items}</ul></div>")
    return f'<nav class="wz-menu" id="wz-menu" aria-label="Deployment routes">{"".join(groups)}</nav>'


def _flags(route: dict, name: str, f: dict) -> str:
    notes = []
    if f.get("required"):
        notes.append("Required")
    elif f.get("requiredIf"):
        when = " and ".join(f'{(route.get("fields") or {}).get(k, {}).get("label", k)} is '
                            f'{("on" if v else "off") if isinstance(v, bool) else v}' for k, v in f["requiredIf"].items())
        notes.append(f"Required when {when}")
    if f.get("secret"):
        notes.append("Secret: asked for when the command runs")
    if f.get("advanced"):
        notes.append("Tuning: hidden under Recommended settings")
    for k, v in (f.get("showIf") or {}).items():
        other = (route.get("fields") or {}).get(k, {}).get("label", k)
        val = ("on" if v else "off") if isinstance(v, bool) else str(v)
        notes.append(f"Shown when {other} is {val}")
    return "; ".join(notes)


def _print_route(route: dict, data: dict) -> str:
    fields = route.get("fields") or {}
    order: list[str] = []
    for s in route.get("steps") or []:
        order += [n for n in s.get("fields") or [] if n in fields and n not in order]
    order += [n for n in fields if n not in order]
    rows = "".join(
        f'<tr><th scope="row">{e(fields[n].get("label") or n)}<code>{e(n)}</code></th>'
        f'<td>{e(default_words(fields[n])) or "&nbsp;"}</td><td>{e(_flags(route, n, fields[n]))}</td></tr>' for n in order)
    table = (f'<div class="tblwrap"><table class="tbl"><thead><tr><th>Setting</th><th>Default</th><th>Notes</th></tr></thead>'
             f"<tbody>{rows}</tbody></table></div>") if rows else ""
    fixed = route.get("fixed") or {}
    fixed_html = ('<p class="fine">Set by this route: ' + ", ".join(
        f"<code>{e(k)}={e(str(v).lower() if isinstance(v, bool) else str(v))}</code>" for k, v in fixed.items()) + ".</p>") if fixed else ""
    steps = ""
    if route.get("kind") == "steps":
        steps = '<ol class="steps">' + "".join(f'<li><b>{e(s["label"])}</b><span>{e(s.get("intro") or "")}</span></li>'
                                               for s in route.get("steps") or []) + "</ol>"
    lists = []
    if route.get("creates"):
        lists.append(("Creates", "".join(f"<li>{e(x)}</li>" for x in route["creates"])))
    if route.get("permissions"):
        lists.append(("Needs these roles", "".join(
            f'<li><b>{e(p["role"])}</b><span class="wz-where">{e(p["where"])}</span>' + (e(p["why"]) if p.get("why") else "") + "</li>"
            for p in route["permissions"])))
    if route.get("neverTouches"):
        lists.append(("Never touches", "".join(f"<li>{e(x)}</li>" for x in route["neverTouches"])))
    lists_html = '<div class="wz-lists">' + "".join(f'<div class="wz-list"><p class="cl">{e(t)}</p><ul>{li}</ul></div>' for t, li in lists) + "</div>"
    group = next((g["label"] for g in data.get("groups") or [] if g["id"] == route.get("group")), route.get("group") or "")
    template = f' · template <code>{e(route["template"])}</code>' if route.get("template") else ""
    return (f'<article class="wz-pr" id="builder-route-{e(route["id"])}"><p class="cl">{e(group)}</p>'
            f'<h3>{e(route["label"])}<span class="wz-badges">{_badges_html(route)}</span></h3>'
            f'<p>{e(route.get("pitch") or "")}</p><p class="fine">{e(KIND_WORDS.get(route.get("kind"), ""))}{template}</p>'
            f'<p class="wz-open"><a href="#builder/{e(route["id"])}">Open it in the builder</a></p>'
            f'{steps}{lists_html}<div class="wz-prdetail">{fixed_html}{table}</div></article>')


def view(edition: Edition, ctx: Ctx) -> View:
    data = ctx.wizard or {}
    routes = data.get("routes") or []
    app = (
        '<div class="wz-grid">'
        + _menu(data)
        + '<div class="wz-form" id="wz-form"><noscript><p class="fine">The builder needs JavaScript. Every route and its settings are listed '
          'under <a href="#builder-routes">Every route</a>.</p></noscript></div>'
        + '<aside class="wz-out" id="wz-out" aria-label="Deploy this route"></aside>'
        + "</div>"
    )
    summary = "".join(_print_route(r, data) for r in routes)
    body = (
        section("builder-deploy", "03 · Build · your deployment", 'Pick a route. <span class="bar">Get exactly that.</span>',
                "Each route shows only the settings it uses, with the same labels, defaults and help as the Azure portal's wizard. "
                "The commands and files on the right follow what you type, and nothing you type leaves this page.", app, C, "wz")
        + section("builder-routes", "03 · Build · every route", 'Every route, <span class="bar">at a glance.</span>',
                  "What each route deploys, the settings it asks for and their defaults, the roles it needs and what it never touches.",
                  f'<div class="wz-prs">{summary}</div>', C, "wz-all")
    )
    return View("builder", "Builder", C, "03 · Build · your deployment", 'Build your <span class="bar">deployment.</span>',
                "Choose what to deploy from a menu, fill in only what that choice needs, and take the Deploy to Azure link, the commands "
                "and the parameters file with you.",
                [("builder-deploy", "Build it"), ("builder-routes", "Every route")], body)
