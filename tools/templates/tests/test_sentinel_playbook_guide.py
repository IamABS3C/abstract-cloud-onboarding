"""The guide's build, source, content and discovery steps carried into the playbook (Task 5).

Every test reads the committed snapshot (tools/sentinel_playbook/guide_parts.json); only test_refresh_matches_snapshot
touches the guide's own folder, and it skips when that folder is absent."""
import json
import re
from pathlib import Path

import pytest

from tools.sentinel_playbook.shell import Edition

REPO = Path(__file__).resolve().parents[3]
PB = REPO / "tools/sentinel_playbook"
PUBLIC = Edition("Public edition", None, None, True)
GUIDE_DIR = Path.home() / "Documents/GitHub/abstract-customer-os/report-output/sentinel-destination-2026-11-07/guide"
SOURCE_ORDER = ["okta", "firewalls", "syslog", "cloudtrail", "crowdstrike", "asim", "findings", "lake"]


@pytest.fixture(scope="module")
def parts():
    from tools.sentinel_playbook.guide_bridge import guide_parts

    return guide_parts()


@pytest.fixture(scope="module")
def views():
    from tools.sentinel_playbook.views import all_views, load_ctx

    return {v.id: v for v in all_views(PUBLIC, load_ctx())}


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    from tools.sentinel_playbook.build import build

    d = tmp_path_factory.mktemp("pbguide")
    build(d)
    return d


@pytest.fixture(scope="module")
def page(out):
    return (out / "index.html").read_text(encoding="utf-8")


def _no_svg(html: str) -> str:
    return re.sub(r"<svg\b.*?</svg>", "", html, flags=re.S)


def _steps(html: str) -> int:
    return len(re.findall(r'<li class="step"', html))


def test_snapshot_has_every_part(parts):
    assert set(parts) == {"foundation", *SOURCE_ORDER, "discovery", "content"}
    for k, p in parts.items():
        assert {"id", "tab", "title", "lede", "body", "toc"} <= set(p), k
        assert p["body"].strip(), k


def test_69_steps_carry_over(views):
    build, sources, content, discover = (_steps(views[v].body) for v in ("build", "sources", "content", "discover"))
    # Foundation's own steps and its two alternatives (19), the guided installer's 9 and the command line's 6 (Build: 34), every
    # route, the content steps and the discovery steps.
    assert build + sources + content + discover >= 69, (build, sources, content, discover)
    assert (build, sources, content, discover) == (34, 40, 6, 4)
    assert _steps(views["prove"].body) == 5  # the verification checklist every route ends at
    assert "foundation-s1" in views["build"].body and "register-s1" in views["build"].body and "loadfile-s1" in views["build"].body


def test_views_are_not_placeholders(views):
    for vid in ("build", "sources", "content"):
        v = views[vid]
        assert "Content arrives in a later task" not in v.body and "placeholder</span>" not in v.title_html, vid
        assert v.toc, vid


def test_sources_has_the_eight_parts_in_order(views):
    body = views["sources"].body
    ids = re.findall(r'<section class="blk srcpart[^"]*" id="([a-z]+)"', body)
    assert ids == SOURCE_ORDER
    assert [a for a, _ in views["sources"].toc] == SOURCE_ORDER + ["sources-families", "sources-microsoft"]
    for i in SOURCE_ORDER:  # a colour-coded family header per part
        assert re.search(rf'id="{i}"[^>]*style="--c:var\(--[a-z]+\)"', body), i


def test_discover_hook_and_content_hook(views):
    d = views["discover"].body
    assert 'data-hook="discover-steps"' in d and "discovery-s1" in d and _steps(d) >= 4
    assert 'data-hook="content-workbooks"' in views["content"].body


def test_deploy_links_match_readme(parts):
    from tools.sentinel_playbook.guide_content import DEPLOY_DISCOVERY, DEPLOY_SOLUTION

    az = REPO / "templates/azure"
    for folder, url in (("azure-destination-sentinel-solution", DEPLOY_SOLUTION), ("azure-destination-sentinel-discovery", DEPLOY_DISCOVERY)):
        assert f"]({url})" in (az / folder / "README.md").read_text(encoding="utf-8"), folder
    import html as h

    assert h.escape(DEPLOY_SOLUTION) in parts["foundation"]["body"]
    assert h.escape(DEPLOY_DISCOVERY) in parts["discovery"]["body"]


def test_shots_and_diagrams_exist(parts):
    refs = set()
    for p in parts.values():
        refs |= set(re.findall(r'(?:src|data-src)="((?:shots|diagrams)/[^"]+)"', p["body"]))
    assert len(refs) >= 40
    for r in refs:
        assert (PB / r).is_file(), r


def test_downloads_are_plain_links_and_files_exist(parts):
    links = set()
    for p in parts.values():
        links |= set(re.findall(r'href="(files/[^"]+)" download=', p["body"]))
        assert "data-file=" not in p["body"]
    assert len(links) >= 4
    for l in links:
        assert (PB / l).is_file(), l


def test_build_copies_assets_next_to_the_page(out, parts):
    for p in parts.values():
        for r in re.findall(r'(?:src|data-src|href)="((?:shots|diagrams|files)/[^"]+)"', p["body"]):
            assert (out / r).is_file(), r


def test_ids_are_unique_across_views(page):
    ids = re.findall(r'\bid="([^"]+)"', _no_svg(page))
    dup = sorted({i for i in ids if ids.count(i) > 1})
    assert not dup, dup


def test_every_internal_link_resolves(page, views):
    body = _no_svg(page)
    ids = set(re.findall(r'\bid="([^"]+)"', body)) | set(views)
    # "#<view>/<more>" opens that view and its script reads the rest: the Builder's "#builder/<route id>".
    from tools.sentinel_playbook.wizard_data import load

    routes = {r["id"] for r in load()["routes"]}
    deep = {h for h in re.findall(r'href="#([^"]*)"', body) if "/" in h}
    assert all(h.split("/", 1)[0] == "builder" and h.split("/", 1)[1] in routes for h in deep), sorted(deep)
    bad = sorted({h for h in re.findall(r'href="#([^"]*)"', body) if h not in ids and h not in deep})
    assert not bad, bad
    # The guide's own tab names were rewritten to the playbook's.
    assert 'href="#foundation"' not in body and 'href="#discovery"' not in body and 'href="#verify"' not in body
    assert 'href="#findings"' in body and 'href="#content"' in body


def test_router_finds_the_view_of_a_section(page, views):
    for sid, vid in (("okta", "sources"), ("findings", "sources"), ("foundation-s1", "build"), ("content-s1", "content"), ("discovery-s1", "discover")):
        m = re.search(r'<section class="view" data-view="%s"[^>]*>(.*?)\n</section>\n(?=<section class="view"|</main>)' % vid, page, re.S)
        assert m and f'id="{sid}"' in m.group(1), (sid, vid)


def test_banned_wording_stays_out(page):
    from tools.sentinel_playbook.wording import page_banned_hits, visible_text

    assert page_banned_hits(visible_text(page)) == []


def test_no_private_paths_or_repo_links(page, parts):
    text = re.sub(r"<script\b.*?</script>", "", _no_svg(page), flags=re.S)  # prices.json's own provenance note names a path
    for needle in ("report-output", "/Users/", "abstract-customer-os"):
        assert needle not in text, needle
    for p in parts.values():
        stripped = re.sub(r'href="https://portal\.azure\.com/[^"]*"', "", p["body"])
        assert not re.search(r"github|iamabs3c", stripped, re.I)


def test_dark_styles_and_lightbox(page):
    css = (PB / "guide.css").read_text(encoding="utf-8")
    for cls in (".step", ".kv", ".shot", ".figs", "details.code", ".callout", "#lightbox", ".num", ".where", ".done", ".dl", ".deploy"):
        assert cls in css, cls
    assert '<dialog id="lightbox"' in page
    assert "guide.css" not in page and ".gd .step" in page  # inlined, not linked
    assert (PB / "guide_ui.js").is_file() and "abstract-playbook-done" in page


def test_refresh_matches_snapshot(tmp_path):
    if not GUIDE_DIR.is_dir():
        pytest.skip("the guide folder is not on this machine")
    from tools.sentinel_playbook.guide_bridge import refresh

    refresh(GUIDE_DIR, dest=tmp_path)
    assert json.loads((tmp_path / "guide_parts.json").read_text()) == json.loads((PB / "guide_parts.json").read_text())


def test_foundation_is_not_named_in_visible_text(page):
    from tools.sentinel_playbook.wording import visible_text

    assert "Foundation" not in visible_text(page)
    assert "Build step 1" in visible_text(page)


def test_build_step_references_point_at_the_right_steps(views):
    body = views["build"].body
    for n, title in ((1, "Open the Abstract solution"), (3, "Abstract app"), (11, "Copy the three values"), (12, "Copy the app")):
        m = re.search(rf'<li class="step" id="foundation-s{n}">.*?<h4>(.*?)</h4>', body, re.S)
        assert m and title in m.group(1), (n, m and m.group(1))


def test_part_title_is_not_repeated(views):
    assert "<h3>Set up once per workspace</h3>" not in views["build"].body
    assert "<h3>Okta into" not in views["sources"].body
