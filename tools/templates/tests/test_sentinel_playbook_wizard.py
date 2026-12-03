"""The playbook's Builder tab: every route from tools.sentinel_wizards.export.dashboard_data() (or, until that package exists, the
contract-shaped fixture) reaches the page, the tab sits in the rail and the print contents, the page stays offline, and the visible
text keeps the playbook's wording rules. The generators themselves are tested in tools/sentinel_playbook/tests/wizard.test.mjs."""
import html
import json
import re
from pathlib import Path
from urllib.parse import urlparse

import pytest

from tools.sentinel_playbook.shell import TABS

REPO = Path(__file__).resolve().parents[3]
PB = REPO / "tools/sentinel_playbook"


@pytest.fixture(scope="module")
def data():
    from tools.sentinel_playbook.wizard_data import load

    return load()


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    from tools.sentinel_playbook.build import build

    return build(tmp_path_factory.mktemp("pbw")).read_text(encoding="utf-8")


def _view(page_html, vid):
    m = re.search(rf'<section class="view" data-view="{vid}"[^>]*>(.*?)\n</section>\n(?=<section class="view"|</main>)', page_html, re.S)
    assert m, vid
    return m.group(1)


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k not in ("templateUri", "portalUrl", "raw", "href", "id", "template", "group"):
                yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def test_builder_tab_follows_plan_in_the_rail_and_the_print_contents(page):
    ids = [t[0] for t in TABS]
    assert ids.index("builder") == ids.index("plan") + 1
    rail = re.search(r'<nav class="wrap rail">(.*?)</nav>', page, re.S).group(1)
    assert re.search(r'href="#builder" data-tab="builder"[^>]*><b>02</b>Builder</a>', rail)
    toc = re.search(r'<nav class="print-toc">(.*?)</nav>', page, re.S).group(1)
    assert '<a href="#builder"><b>02</b>Builder</a>' in toc


def test_every_route_is_on_the_page(page, data):
    body = _view(page, "builder")
    menu = re.search(r'<nav class="wz-menu"[^>]*>(.*?)</nav>', body, re.S).group(1)
    assert re.findall(r'data-route="([^"]+)"', menu) == [r["id"] for g in data["groups"] for r in data["routes"] if r["group"] == g["id"]]
    assert {r["group"] for r in data["routes"]} <= {g["id"] for g in data["groups"]}
    for r in data["routes"]:
        art = re.search(rf'<article class="wz-pr" id="builder-route-{re.escape(r["id"])}">(.*?)</article>', body, re.S)
        assert art, r["id"]
        text = html.unescape(art.group(1))
        assert r["label"] in text and (r.get("pitch") or "") in text
        for f in r["fields"].values():
            assert f["label"] in text, f"{r['id']}: {f['label']} missing from the print summary"
        for x in r.get("creates") or []:
            assert x in text
        for p in r.get("permissions") or []:
            assert p["role"] in text
        if r.get("recommended"):
            assert '<i class="rec">Recommended</i>' in art.group(1)
    page_data = json.loads(re.search(r"window\.WIZARD = (.*?);\n", page).group(1))
    assert page_data == data


def test_the_summary_has_no_inputs_and_the_app_has_its_mounts(page):
    body = _view(page, "builder")
    summary = body[body.index('id="builder-routes"'):]
    assert not re.search(r"<(input|select|textarea)\b", summary)
    for el in ('id="wz-menu"', 'id="wz-form"', 'id="wz-out"', "<noscript>"):
        assert el in body, el
    css = (PB / "print.css").read_text(encoding="utf-8")
    assert re.search(r"section#builder-deploy[^{]*\{display:none", css) and ".wz-prdetail{display:block" in css


def test_deep_link_reaches_the_builder():
    from tools.sentinel_playbook.shell import ROUTER_JS

    assert 'var sl=h.indexOf("/")' in ROUTER_JS
    js = (PB / "wizard.js").read_text(encoding="utf-8")
    assert "/^builder\\/(.+)$/" in js and '"#builder/" + route.id' in js and "hashchange" in js


def test_page_stays_offline(page):
    js = (PB / "wizard.js").read_text(encoding="utf-8")
    assert not re.search(r"\bfetch\(|XMLHttpRequest|WebSocket|sendBeacon|<script src=|import\(", js)
    assert "</script" not in js.lower()
    assert js.strip() in page
    assert "<script src=" not in page
    # Every external address the page links or loads, by host: only the ones the playbook already used.
    hosts = {urlparse(u).netloc for u in re.findall(r'(?:src|href)="(https?://[^"]+)"', page)}
    allowed = {"fonts.googleapis.com", "fonts.gstatic.com", "portal.azure.com", "learn.microsoft.com", "techcommunity.microsoft.com",
               "raw.githubusercontent.com", "github.com", "cribl.io", "docs.cribl.io", "bindplane.com", "docs.bindplane.com",
               "docs.edgedelta.com", "docs.datadoghq.com", "www.datadoghq.com", "tenzir.com", "virtualmetric-docs.pages.dev",
                   # the Microsoft source catalog's two non-Learn sources (tools/sentinel_playbook/microsoft_sources.json)
                   "azure.microsoft.com", "docs.github.com"}
    assert hosts <= allowed, hosts - allowed


def test_downloads_work_on_the_site_and_in_the_artifact():
    js = (PB / "wizard.js").read_text(encoding="utf-8")
    assert 'c.use("downloads")' in js and "dl.save({ filename: name, data:" in js  # the artifact's downloads capability
    assert "URL.createObjectURL(new Blob(" in js and "a.download = name" in js  # GitHub Pages


def test_visible_text_keeps_the_wording_rules(data):
    from tools.sentinel_playbook.wording import banned_hits

    assert banned_hits((PB / "wizard.js").read_text(encoding="utf-8")) == []
    assert banned_hits((PB / "views/wizard.py").read_text(encoding="utf-8")) == []
    for r in data["routes"]:
        assert banned_hits(" ".join(_strings(r))) == [], r["id"]
    assert banned_hits(" ".join(_strings(data["groups"]))) == []


def test_expression_words_match_the_script():
    from tools.sentinel_playbook.views.wizard import EXPR_WORDS

    js = (PB / "wizard.js").read_text(encoding="utf-8")
    block = re.search(r"var EXPR_WORDS = \{(.*?)\};", js, re.S).group(1)
    assert dict(re.findall(r'"([^"]+)": "([^"]+)"', block)) == EXPR_WORDS


def test_a_build_never_falls_back_to_the_fixture(monkeypatch):
    from tools.sentinel_playbook import wizard_data

    if wizard_data.source() == "export":
        assert wizard_data.load(allow_fixture=False)["schema"] == "abstract-sentinel-wizards/1"
        return
    monkeypatch.delenv("PB_WIZARD_FIXTURE", raising=False)
    with pytest.raises(RuntimeError, match="sentinel_wizards.export is missing"):
        wizard_data.load()


def test_fixture_follows_the_contract():
    from tools.sentinel_playbook.wizard_data import load_fixture

    fx = load_fixture()
    assert fx["schema"] == "abstract-sentinel-wizards/1"
    kinds = {r["kind"] for r in fx["routes"]}
    assert {"arm", "cli", "steps"} <= kinds
    fields = [f for r in fx["routes"] for f in r["fields"].values()]
    assert any(f.get("showIf") for f in fields) and any(f["secret"] for f in fields)
    keys = {"label", "type", "default", "help", "findIt", "example", "advanced", "required", "secret"}
    for r in fx["routes"]:
        assert {"id", "group", "label", "pitch", "recommended", "kind", "template", "templateUri", "portalUrl", "scope", "terraform", "fixed",
                "creates", "neverTouches", "permissions", "steps", "fields", "next"} <= set(r), r["id"]
        for f in r["fields"].values():
            assert keys <= set(f), r["id"]
