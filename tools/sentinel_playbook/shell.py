"""Page shell for the Abstract x Microsoft Sentinel playbook: one static, single-file HTML page."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LOGO_PATH = REPO / "docs/public/brand/abstract-logo-white.svg"
APP_JS = HERE / "app.js"
UI_JS = HERE / "ui.js"
GUIDE_UI_JS = HERE / "guide_ui.js"
WIZARD_JS = HERE / "wizard.js"

# (id, label, colour var). Stage colours: Discover teal, Plan amber, Build pink, Prove blue.
TABS: list[tuple[str, str, str]] = [
    ("start", "Start", "var(--pink)"),
    ("discover", "Discover", "var(--teal)"),
    ("plan", "Plan", "var(--amber)"),
    ("builder", "Builder", "var(--pink)"),
    ("build", "Build", "var(--pink)"),
    ("setup", "Settings", "var(--pink)"),
    ("sources", "Sources", "var(--pink)"),
    ("content", "Content", "var(--amber)"),
    ("prove", "Prove", "var(--blue)"),
    ("compare", "How others do it", "var(--blue)"),
    ("automate", "Automate", "var(--mute)"),
    ("resources", "Resources", "var(--teal)"),
]

FONTS = ("https://fonts.googleapis.com/css2?family=Barlow:wght@400;500;600;700"
         "&family=Barlow+Semi+Condensed:wght@600;700;800&family=JetBrains+Mono:wght@400;500;600"
         "&family=Caveat+Brush&display=swap")

ANNOUNCEMENT = "Microsoft's own rules, workbooks and user behaviour analytics, running on everything Abstract sends you →"

# The setup playbook (tools/sentinel_walkthrough) is the step-by-step route; this page links to it at its top.
WALKTHROUGH = "../sentinel-walkthrough/"
WALKTHROUGH_TEXT = "Setting it up? Open the setup playbook."

# Links into the guide this page replaced keep working: its tab and section ids that the playbook renamed, mapped to the
# playbook's view or element id. The guide's source tabs (okta, firewalls, syslog, cloudtrail, crowdstrike, asim, findings,
# lake) are still element ids on Sources, and content is still a view, so they need no alias. The guide's Troubleshoot tab
# (fix) has no counterpart; its nearest is Prove.
ROUTE_ALIASES: dict[str, str] = {
    "discovery": "discover",
    "d-steps": "discover-steps",
    "d-reads": "discover-report",
    "foundation": "build",
    "verify": "prove",
    "v-check": "prove-check",
    "v-parser": "prove-parser",
    "v-cutover": "prove-cutover",
    "fix": "prove",
    "x-table": "prove",
}

# The mockup's hash router, extended: a hash may be a view id, the id of an element inside a view
# (show that view, scroll to the element), an old guide id from ROUTE_ALIASES, "<view>/<more>" (show that view; its own script
# reads the rest, as #builder/<route-id> does), or anything else (show Start).
ROUTER_JS = (
    'var ALIASES=' + json.dumps(ROUTE_ALIASES, separators=(",", ":")) + ';'
    'function show(){var h=(location.hash||"#start").slice(1);try{h=decodeURIComponent(h)}catch(e){}'
    'if(Object.prototype.hasOwnProperty.call(ALIASES,h))h=ALIASES[h];var name=null,target=null;'
    'var sl=h.indexOf("/");if(sl>0){var pre=h.slice(0,sl);document.querySelectorAll(".view").forEach(function(v){if(v.dataset.view===pre)h=pre})}'
    'document.querySelectorAll(".view").forEach(function(v){if(v.dataset.view===h)name=h});'
    'if(!name){var el=h?document.getElementById(h):null;var host=el&&el.closest(".view");'
    'if(host){name=host.dataset.view;target=el}}'
    'if(!name)name="start";'
    'document.querySelectorAll(".view").forEach(function(v){v.hidden=v.dataset.view!==name});'
    'document.querySelectorAll(".rail a").forEach(function(a){a.classList.toggle("on",a.getAttribute("href")==="#"+name)});'
    'if(target)target.scrollIntoView();else scrollTo(0,0)}\n'
    'addEventListener("hashchange",show);show();\n'
)


@dataclass
class View:
    id: str
    label: str
    color: str
    kicker: str
    title_html: str
    lede: str
    toc: list[tuple[str, str]]
    body: str
    head: bool = True  # False: the body carries its own hero (Start), so no view header is drawn


@dataclass
class Edition:
    name: str
    customer: str | None
    report: dict | None
    public: bool


def _paths(svg: str) -> list[str]:
    return re.findall(r"<path\b[^>]*/>", svg)


def logo_svg() -> str:
    """The official white lockup, verbatim, with a class for the header CSS."""
    svg = LOGO_PATH.read_text().strip()
    return svg.replace("<svg", '<svg class="logo" role="img" aria-label="Abstract"', 1)


def mark_svg() -> str:
    """The standalone mark: the lockup's first four paths plus the gradient they reference, ids prefixed mk-."""
    svg = LOGO_PATH.read_text()
    paths = _paths(svg)[1:5]  # path 0 is the mask rectangle
    grad = re.search(r"<linearGradient\b.*?</linearGradient>", svg, re.S).group(0)
    inner = grad + "".join(paths)
    ids = set(re.findall(r'id="([^"]+)"', inner))
    for i in ids:
        inner = inner.replace(f'id="{i}"', f'id="mk-{i}"').replace(f"url(#{i})", f"url(#mk-{i})")
    return inner


def _data_script(data: dict | None) -> str:
    if not data:
        return ""
    lines = []
    for key, value in data.items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError(f"data key is not a JS identifier: {key!r}")
        blob = json.dumps(value, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--")
        lines.append(f"window.{key} = {blob};")
    return "<script>\n" + "\n".join(lines) + "\n</script>\n"


def _app_script() -> str:
    """The client logic (window.PB), inlined after the data script that sets window.CATALOG and window.PRICES, then the
    page script (ui.js) that wires the views to it."""
    out = ""
    for path in (APP_JS, UI_JS, GUIDE_UI_JS, WIZARD_JS):
        if path.is_file():
            js = path.read_text(encoding="utf-8").strip().replace("</script", "<\\/script")
            out += f"<script>\n{js}\n</script>\n"
    return out


def favicon() -> str:
    """The mark as an inline SVG favicon, so the page asks the network for nothing."""
    from urllib.parse import quote

    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 169 150">{mark_svg()}</svg>'
    return "data:image/svg+xml," + quote(svg, safe=" =:/;,'")


def _css() -> str:
    """theme.css, then the views' components, then the guide steps' styles (guide.css), then print.css last so its print rules win."""
    return "".join((HERE / n).read_text(encoding="utf-8") for n in ("theme.css", "views.css", "guide.css", "print.css") if (HERE / n).is_file())


def _print_front(edition: Edition, cover_image: str | None) -> str:
    """Print-only cover and contents page. Hidden on screen; the running header is print_head_css() plus print.css."""
    img = f'<img src="{cover_image}" alt="">' if cover_image else ""
    who = f"<p>Prepared for {escape(edition.customer)}</p>" if edition.customer else ""
    items = "".join(f'<li><a href="#{tid}"><b>{i:02d}</b>{escape(label)}</a></li>' for i, (tid, label, _) in enumerate(TABS))
    return (f'<div class="print-cover">{logo_svg()}<h1 class="disp">Abstract to Microsoft Sentinel</h1>'
            f'<p class="sub">The playbook · {escape(edition.name)}</p>{who}{img}</div>\n'
            f'<nav class="print-toc"><h2 class="disp">Contents</h2><ol>{items}</ol></nav>\n')


def print_head_css() -> str:
    """The logo half of the running header: the official lockup with its wordmark in ink, in the top-left page margin box."""
    import base64

    svg = LOGO_PATH.read_text()
    head, rest = svg.split("</mask>", 1)
    body, defs = rest.split("<defs>", 1)
    svg = head + "</mask>" + body.replace('fill="white"', 'fill="#060608"') + "<defs>" + defs  # wordmark only
    svg = re.sub(r'<svg width="\d+" height="\d+"', '<svg width="106" height="20"', svg, count=1)
    uri = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode("ascii")
    return ('@media print{@page{@top-left{content:url("' + uri + '");vertical-align:bottom;padding-bottom:4mm;width:40%;'
            'border-bottom:.3mm solid #dcdce2}}@page:first{@top-left{content:none;border:0}}}')


def _rail() -> str:
    links = "\n".join(
        f'    <a href="#{tid}" data-tab="{tid}" style="--c:{colour}"><b>{i:02d}</b>{escape(label)}</a>'
        for i, (tid, label, colour) in enumerate(TABS)
    )
    return f'  <nav class="wrap rail">\n{links}\n  </nav>'


def _view(v: View, n: int = 0) -> str:
    toc = "".join(f'<a href="#{escape(a)}">{escape(t)}</a>' for a, t in v.toc)
    anchors = "".join(
        f'<span id="{escape(a)}"></span>' for a, _ in v.toc if f'id="{escape(a)}"' not in v.body
    )
    chapter = (f'<div class="chapter" style="--c:{v.color}"><span>{n:02d}</span><h2 class="disp">{escape(v.label)}</h2>'
               f'<p>{escape(v.lede)}</p></div>')
    if not v.head:
        return f'<section class="view" data-view="{escape(v.id)}" hidden>\n{chapter}{anchors}\n{v.body}\n</section>'
    head = (
        f'<section class="blk vhead" style="border-top:0"><div class="wrap">'
        f'<p class="kick" style="--c:{v.color}">{escape(v.kicker)}</p>'
        f'<h2 class="disp">{v.title_html}</h2>'
        f'<p class="lead">{escape(v.lede)}</p>'
        + (f'<nav class="toc">{toc}</nav>' if toc else "")
        + anchors
        + "</div></section>"
    )
    return f'<section class="view" data-view="{escape(v.id)}" hidden>\n{chapter}{head}\n{v.body}\n</section>'


def render(views: list[View], edition: Edition, data: dict | None = None, cover_image: str | None = None) -> str:
    css = _css()
    robots = "" if edition.public else '<meta name="robots" content="noindex">\n'
    for_label = escape(edition.name)
    who = f" · prepared for {escape(edition.customer)}" if edition.customer else ""
    ordered = {v.id: v for v in views}
    missing = [t[0] for t in TABS if t[0] not in ordered]
    if missing:
        raise ValueError(f"no view for tabs: {missing}")
    body = "\n".join(_view(ordered[t[0]], i) for i, t in enumerate(TABS))
    # Markers views use to place the official artwork, as in the approved mockup.
    body = body.replace("@@LOGO@@", logo_svg()).replace("@@MARK@@", mark_svg())
    # The public page offers the released PDF (built from this page by the release); an edition for one customer has no
    # released PDF, so its button prints the page.
    pdf_button = ('<a class="cta ghost" href="files/Abstract-Sentinel-Playbook.pdf" download>PDF <i>↓</i></a>' if edition.public
                  else '<a class="cta ghost" href="#start" data-print>PDF <i>↓</i></a>')
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Abstract to Microsoft Sentinel</title>
<link rel="icon" href="{favicon()}">
{robots}<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FONTS}">
<style>
{css}</style>
<style>{print_head_css()}</style></head>
<body>
{_print_front(edition, cover_image)}<div class="ann">{ANNOUNCEMENT} <a href="{WALKTHROUGH}" style="color:inherit">{WALKTHROUGH_TEXT}</a></div>
<header class="top">
  <div class="wrap topin"><a href="#start">{logo_svg()}</a><span class="for">Microsoft Sentinel playbook</span><span class="sp"></span>
    {pdf_button}<a class="cta" href="#plan">Build your plan <i>→</i></a></div>
{_rail()}
</header>

<main>
{body}
</main>
<footer><div class="wrap">Abstract Security · Microsoft Sentinel playbook · {for_label}{who} · Lab results are measured in Abstract's lab; estimates and examples are labelled; vendor facts link to their source.</div></footer>
<dialog id="lightbox" aria-label="Enlarged image"><form method="dialog"><button class="close" aria-label="Close">Close</button></form><img alt=""></dialog>
{_data_script(data)}{_app_script()}<script>
{ROUTER_JS}</script>
</body></html>
"""
