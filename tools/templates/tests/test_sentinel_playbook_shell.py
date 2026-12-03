"""The Sentinel playbook page shell: tabs, official logo, story line, single file, data injection."""
import json
import re
from pathlib import Path

from tools.sentinel_playbook.shell import TABS, Edition, View, render

REPO = Path(__file__).resolve().parents[3]
LOGO = (REPO / "docs/public/brand/abstract-logo-white.svg").read_text()

EXPECTED = ["start", "discover", "plan", "builder", "build", "setup", "sources", "content", "prove", "compare", "automate", "resources"]


def _views():
    out = []
    for tab_id, label, colour in TABS:
        title = "Others ship data.<br>We make Sentinel <span class=\"bar\">work.</span>" if tab_id == "start" else label
        out.append(View(tab_id, label, colour, f"{label} kicker", title, f"{label} lede", [(f"{tab_id}-a", "Part A")], (f"<p>{label} body</p>" + ('<svg viewBox="0 0 169 150">@@MARK@@</svg>' if tab_id == "start" else ""))))
    return out


def _page(data=None):
    return render(_views(), Edition("Test", None, None, True), data)


def test_tabs_in_order():
    html = _page()
    rail = re.search(r'<nav class="wrap rail">(.*?)</nav>', html, re.S).group(1)
    assert re.findall(r'href="#([a-z]+)"', rail) == EXPECTED
    assert [t[0] for t in TABS] == EXPECTED
    assert "copilot" not in html.lower()


def test_stage_colours():
    colours = {t[0]: t[2] for t in TABS}
    assert colours["discover"] == "var(--teal)"
    assert colours["plan"] == "var(--amber)"
    assert colours["build"] == "var(--pink)"
    assert colours["prove"] == "var(--blue)"


def test_logo_is_official():
    first_d = re.search(r'<path d="([^"]+)"', LOGO).group(1)
    html = _page()
    assert first_d in html
    first_mark_d = re.findall(r'<path d="([^"]+)" fill="#E8005D"', LOGO)[0]
    assert html.count(first_mark_d) >= 2  # lockup and standalone mark
    assert "mk-" in html


def test_story_line():
    html = _page()
    start = re.search(r'<section class="view" data-view="start"[^>]*>(.*?)</section>', html, re.S).group(1)
    assert "Others ship data." in start
    assert "We make Sentinel" in start


def test_single_file():
    html = _page()
    links = re.findall(r'<link rel="stylesheet"[^>]*>', html)
    assert links and all("fonts.googleapis.com" in link for link in links)
    assert "<script src=" not in html
    assert not re.findall(r'(?:src|href)="https?://(?!fonts\.g)', html)


def test_data_emitted():
    html = _page({"CATALOG": {"a": [1, 2]}, "PRICES": {"x": "</script>"}})
    assert "window.CATALOG = " in html and "window.PRICES = " in html
    assert json.loads(re.search(r"window\.CATALOG = (.*?);\n", html).group(1)) == {"a": [1, 2]}
    assert "</script>\"" not in html.split("window.PRICES = ")[1].split(";\n")[0]
    data_pos = html.index("window.CATALOG")
    router_pos = html.index("function show()")
    assert data_pos < router_pos


def test_router_section_hash():
    from tools.sentinel_playbook.shell import ROUTER_JS

    assert "closest(\".view\")" in ROUTER_JS and "scrollIntoView" in ROUTER_JS
    views = _views()
    views[2] = View("plan", "Plan", "var(--amber)", "k", "Plan", "l", [("plan-x", "X")], "<p>b</p>")
    html = render(views, Edition("Test", None, None, True))
    plan = re.search(r'<section class="view" data-view="plan"[^>]*>(.*?)</section>\s*<section class="view"', html, re.S).group(1)
    assert 'href="#plan-x"' in plan and plan.count('id="plan-x"') == 1


def test_router_survives_bad_hash():
    from tools.sentinel_playbook.shell import ROUTER_JS

    assert "try{h=decodeURIComponent(h)}catch(e){}" in ROUTER_JS
    assert 'if(!name)name="start"' in ROUTER_JS


def test_app_js_inlined_after_data_script_and_before_router():
    html = _page({"CATALOG": [1]})
    app = (REPO / "tools/sentinel_playbook/app.js").read_text()
    assert app.strip() in html
    assert html.index("window.CATALOG") < html.index(app.strip()[:60]) < html.index("function show()")
    assert html.count(app.strip()[:60]) == 1


def test_app_js_cannot_close_its_script_tag():
    assert "</script" not in (REPO / "tools/sentinel_playbook/app.js").read_text().lower()


def test_build_emits_catalog_prices_and_proof(tmp_path):
    from tools.sentinel_playbook.build import build

    html = build(tmp_path).read_text()
    for key in ("CATALOG", "PRICES", "PROOF"):
        assert f"window.{key} = " in html
    assert "window.PB" in html or "root.PB" in html
