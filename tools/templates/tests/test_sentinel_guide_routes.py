"""The Sentinel guide's deployment routes, verification checklist, lane families and Microsoft source catalog.

The guide is built by tools/sentinel_playbook; these tests read a fresh build, never docs/public/sentinel-guide by hand."""
import html
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

import pytest

from tools.sentinel_playbook.shell import Edition

REPO = Path(__file__).resolve().parents[3]
PB = REPO / "tools/sentinel_playbook"
PUBLIC = Edition("Public edition", None, None, True)


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    from tools.sentinel_playbook.build import build

    return build(tmp_path_factory.mktemp("routes")).read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def views():
    from tools.sentinel_playbook.views import all_views, load_ctx

    return {v.id: v for v in all_views(PUBLIC, load_ctx())}


# --- the pinned release and the links -------------------------------------------------------------------------------------

def test_clone_command_uses_the_one_tag_and_the_mirror():
    from tools.sentinel_playbook import guide_content as g
    from tools.sentinel_wizards.export import REPO_URL
    from tools.templates import links

    assert re.fullmatch(r"release-\d{8}T\d{6}Z-[0-9a-f]{7}", g.GUIDE_TAG)
    assert REPO_URL == f"https://github.com/{links.MIRROR}"  # no .git: publish.check_mirror reads that as another repository
    for cmd in (g.INSTALLER_CLONE, g.CLI_CLONE):
        first = cmd.splitlines()[0]
        assert first == f"git clone --depth 1 --branch {g.GUIDE_TAG} {REPO_URL}"
    assert g.INSTALLER_CLONE.endswith(f"./{g.INSTALLER}")
    # The tag is written once: no other release tag anywhere in the guide sources.
    tags = set()
    for f in list(PB.glob("*.py")) + list((PB / "views").glob("*.py")):
        tags |= set(re.findall(r"release-\d{8}T\d{6}Z-[0-9a-f]{7}", f.read_text(encoding="utf-8")))
    assert tags == {g.GUIDE_TAG}


def test_page_shows_the_clone_command_on_the_tag(page):
    from tools.sentinel_playbook.guide_content import CLI_CLONE, GUIDE_TAG, INSTALLER_CLONE

    assert html.escape(INSTALLER_CLONE) in page and html.escape(CLI_CLONE) in page
    shown = set(re.findall(r"--branch (release-[0-9TZ-]+[0-9a-f]+)", html.unescape(page)))
    assert shown == {GUIDE_TAG}


def test_every_deploy_to_azure_link_loads_the_mirror_on_its_branch(page):
    """publish.check_mirror refuses a portal link that is not on links.BRANCH, so the buttons stay there while the clone is pinned."""
    from tools.templates import links

    portal = re.findall(r'href="(https://portal\.azure\.com/#create/[^"]+)"', page)
    assert len(portal) >= 5
    from tools.templates import homes
    prefixes = tuple(f"https://raw.githubusercontent.com/{repo}/{links.BRANCH}/" for repo in (links.MIRROR, homes.DESTINATIONS))
    for href in portal:
        raws = [unquote(r) for r in re.findall(r"https%3A%2F%2Fraw\.githubusercontent\.com[^/]+", html.unescape(href))]
        assert raws, href
        assert all(r.startswith(prefixes) for r in raws), raws


def test_installer_is_offered_and_published():
    from tools.sentinel_playbook.guide_bridge import VIEW_FILES
    from tools.templates.publish import DOCS_SITE_GLOBS

    assert "Install-AbstractSentinel.ps1" in VIEW_FILES
    assert "files/Install-AbstractSentinel.ps1" in DOCS_SITE_GLOBS["sentinel-guide"]
    assert (PB / "files/Install-AbstractSentinel.ps1").read_bytes() == \
        (REPO / "templates/azure/azure-destination-sentinel-solution/scripts/Install-AbstractSentinel.ps1").read_bytes()


# --- choose, follow one route, verify ----------------------------------------------------------------------------------------

ROUTE_PARTS = ["f-steps", "build-installer", "build-cli", "f-hand"]


def test_build_opens_with_the_route_chooser(views):
    body = views["build"].body
    ids = re.findall(r'<section class="part" id="([a-z-]+)"', body)
    assert ids[0] == "build-choose" and ids[1] == "build-app"
    assert [a for a, _ in views["build"].toc][0] == "build-choose"
    chooser = re.search(r'id="build-choose".*?</section>', body, re.S).group(0)
    targets = re.findall(r'href="#([a-z0-9-]+)"', chooser)
    for t in ("f-steps", "build-installer", "build-cli", "f-file", "build-app"):
        assert t in targets, t
        assert f'id="{t}"' in body, t


def test_every_route_ends_at_the_checklist(views):
    body = views["build"].body
    for pid in ROUTE_PARTS:
        sec = re.search(rf'<section class="part" id="{pid}">.*?</section>', body, re.S).group(0)
        assert 'href="#prove-verify"' in sec, pid
    assert 'id="prove-verify"' in views["prove"].body
    assert views["prove"].toc[0] == ("prove-verify", "Verify the deployment")


def test_route_steps_are_numbered_in_order(views):
    body = views["build"].body
    for prefix, n in (("installer", 9), ("cli", 6)):
        nums = re.findall(rf'<li class="step" id="{prefix}-s(\d+)"><div class="stephead"><span class="num">(\d+)</span>', body)
        assert [int(a) for a, _ in nums] == list(range(1, n + 1)) and all(a == b for a, b in nums), prefix


def test_checklist_covers_connector_rows_errors_and_rules(views):
    from tools.sentinel_playbook import families as fam
    from tools.sentinel_playbook.guide_content import analytics_rules

    body = html.unescape(views["prove"].body)
    sec = body[body.index('id="prove-verify"'):body.index('id="prove-rule"')]
    assert "Connected" in sec and "AbstractEventLogs_CL" in sec and "DCRLogErrors" in sec
    assert "enabledAnalyticsRules" in sec and "turned off by the next deployment" in sec
    for f in fam.ORDER:  # one query per family, generated from the lane files
        assert fam.family_kql(f) in sec, f
    for t in {l.table for l in fam.load()[1]}:
        assert t in sec, t
    for rid, name in analytics_rules():
        assert rid in sec and name in sec, rid


def test_analytics_rule_ids_are_the_templates():
    from tools.sentinel_playbook.guide_content import analytics_rules

    ids = [i for i, _ in analytics_rules()]
    desc = json.loads((REPO / "templates/azure/azure-destination-sentinel-solution/azuredeploy.json").read_text())[
        "parameters"]["enabledAnalyticsRules"]["metadata"]["description"]
    assert len(ids) == 6 and all(f"{i} (" in desc for i in ids), ids


# --- every template labelled -------------------------------------------------------------------------------------------------

def test_every_sentinel_template_has_one_label(views):
    from tools.sentinel_playbook.guide_content import TEMPLATE_LABELS
    from tools.sentinel_playbook.views.build import TEMPLATE_ORDER

    # The standalone discovery template stays in the repository as its own template; the guide does not offer it.
    folders = sorted(p.name for p in (REPO / "templates/azure").glob("azure-destination-sentinel*") if (p / "template.yml").is_file()
                     and p.name != "azure-destination-sentinel-discovery")
    assert sorted(TEMPLATE_LABELS) == folders == sorted(TEMPLATE_ORDER)
    body = html.unescape(views["build"].body)
    sec = body[body.index('id="build-templates"'):]
    for tid, label in TEMPLATE_LABELS.items():
        assert tid in sec and label in sec, tid
    for tid in folders:
        if tid != "azure-destination-sentinel-solution" and tid != "azure-destination-sentinel-content-pack":
            assert TEMPLATE_LABELS[tid].startswith("Use this only"), tid
    row = re.search(r"<tr><th scope=row><b>[^<]*</b><br><code>azure-destination-sentinel-content-pack</code>.*?</tr>", body, re.S).group(0)
    assert "portal.azure.com" not in row and TEMPLATE_LABELS["azure-destination-sentinel-content-pack"].startswith("Not for customers")


# --- lane families ----------------------------------------------------------------------------------------------------------

def test_families_table_is_generated_from_the_lane_files(views):
    from tools.sentinel_playbook import families as fam

    gen = json.loads((REPO / "templates/azure/azure-destination-sentinel-solution/content/native-lanes.generated.json").read_text())
    assert set(gen["families"]) == set(fam.ORDER)
    descs, lanes = fam.load()
    assert len(lanes) == len(gen["lanes"]) + 1  # plus okta, from native-vendors.json
    body = html.unescape(views["sources"].body)
    sec = body[body.index('id="sources-families"'):body.index('id="sources-microsoft"')]
    for f, d in descs.items():
        assert d in sec, f
    for l in lanes:
        assert l.table in sec and l.option in sec, l
        if l.solution:
            assert l.solution in sec, l


# --- the Microsoft source catalog --------------------------------------------------------------------------------------------

CATALOG = Path.home() / "Documents/GitHub/abstract-customer-os/report-output/microsoft-sentinel-center-2026-11-25/research/microsoft-source-catalog-2026-12-01.md"


def test_catalog_data_file_is_the_research_json():
    doc = json.loads((PB / "microsoft_sources.json").read_text(encoding="utf-8"))
    assert doc["retrieved"] == "2026-12-01" and len(doc["rows"]) == 89
    assert all(r["retrieved"] == "2026-12-01" for r in doc["rows"])
    if not CATALOG.is_file():
        pytest.skip("the research catalog is not on this machine")
    t = CATALOG.read_text(encoding="utf-8")
    assert json.loads(t.split("```json", 1)[1].split("```", 1)[0]) == doc["rows"]


def test_catalog_rows_render_with_their_urls_and_labels(views):
    from tools.sentinel_playbook.views.sources import MS_FIELDS, UNCONFIRMED, load_ms_sources, unconfirmed
    from tools.sentinel_playbook.wording import RENDERED_MS_FIELDS

    assert set(RENDERED_MS_FIELDS) <= set(MS_FIELDS)
    doc = load_ms_sources()
    body = views["sources"].body
    sec = body[body.index('id="sources-microsoft"'):]
    for r in doc["rows"]:
        assert html.escape(r["name"]) in sec, r["name"]
        for u in r["urls"]:
            assert f'href="{html.escape(u)}"' in sec, u
    flagged = sum(1 for r in doc["rows"] if unconfirmed(r))
    assert flagged == 45  # the catalog's own count, rows_with_any_unconfirmed
    assert sec.count(UNCONFIRMED) == flagged + 1  # each flagged row, plus the sentence that explains the label
    assert "recommendation" not in MS_FIELDS


def test_dated_facts_are_on_the_page(views):
    sec = html.unescape(views["sources"].body)
    for needle in ("31 July 2026", "AzureDiagnostics", "Auxiliary", "At most 10", "At most 5", "same region", "31 March 2027",
                   "15 November 2026", "DeviceTvm", "14 September 2026"):
        assert needle in sec, needle
    doc = json.loads((PB / "microsoft_sources.json").read_text(encoding="utf-8"))
    assert all(f["urls"] and all(u.startswith("https://learn.microsoft.com/") for u in f["urls"]) for f in doc["facts"])


# --- the new screenshots ----------------------------------------------------------------------------------------------------

def test_lab_screenshots_are_wired_and_captioned(page):
    from tools.sentinel_playbook.views import PAGE_SHOTS

    for n in PAGE_SHOTS:
        assert (PB / "shots" / f"{n}.webp").read_bytes()[8:12] == b"WEBP", n
        fig = re.search(rf'<figure class="shot"><button class="zoom" type="button" data-src="shots/{n}\.webp".*?</figure>', page, re.S)
        assert fig, n
        assert '<span class="credit">Lab workspace</span>' in fig.group(0), n
    assert "DEPRECATED" in page and "isDeprecated" in page and "appears" in page
