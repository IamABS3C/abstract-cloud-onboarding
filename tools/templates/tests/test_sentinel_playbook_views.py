"""The Sentinel playbook's Start, Discover, Plan, Prove, Compare, Automate and Resources views."""
import html
import json
import re
from pathlib import Path

import pytest

from tools.sentinel_playbook.catalog import SOURCES
from tools.sentinel_playbook.shell import TABS, Edition, render

REPO = Path(__file__).resolve().parents[3]
PB = REPO / "tools/sentinel_playbook"
REAL = ["start", "discover", "plan", "builder", "build", "sources", "content", "prove", "compare", "automate", "resources"]
PUBLIC = Edition("Public edition", None, None, True)


@pytest.fixture(scope="module")
def ctx():
    from tools.sentinel_playbook.views import load_ctx

    return load_ctx()


@pytest.fixture(scope="module")
def views(ctx):
    from tools.sentinel_playbook.views import all_views

    return {v.id: v for v in all_views(PUBLIC, ctx)}


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    from tools.sentinel_playbook.build import build

    return build(tmp_path_factory.mktemp("pb")).read_text(encoding="utf-8")


def _view_html(page_html, vid):
    m = re.search(rf'<section class="view" data-view="{vid}"[^>]*>(.*?)\n</section>\n(?=<section class="view"|</main>)', page_html, re.S)
    assert m, f"view {vid} not in page"
    return m.group(1)


def test_every_tab_has_view(views):
    assert list(views) == [t[0] for t in TABS]
    for vid in REAL:
        v = views[vid]
        assert "Content arrives in a later task" not in v.body and "placeholder</span>" not in v.title_html, vid
        assert v.toc, f"{vid} has no contents"
        for anchor, _ in v.toc:
            assert f'id="{anchor}"' in v.body, f"{vid}: toc anchor {anchor} has no section"


def test_facts_come_from_proof(views, ctx):
    start = views["start"].body
    stats = re.search(r'<div class="stats">(.*?)</div>\s*</div></section>', start, re.S).group(1)
    shown = re.findall(r'<div class="n"[^>]*>(.*?)</div>', stats)
    shown = [re.sub(r"<[^>]+>", "", s).strip() for s in shown]
    facts = {str(f["value"]) for f in ctx.proof["facts"].values()}
    assert len(shown) == 4
    for n in shown:
        assert n in facts, f"Start shows {n!r}, which is not a proof.json fact"
    assert shown == ["19", "11", "0", "25/25"]


def test_start_story_and_panel(views):
    v = views["start"]
    text = html.unescape(re.sub(r"<[^>]+>", " ", v.title_html + v.body))
    text = re.sub(r"\s+", " ", text)
    assert "Others ship data. We make Sentinel work." in text
    assert "One deployment, every step with the role that does it" in text
    assert "One script fills them in after the deployment, or read them from Outputs (Build step 11)" in text
    assert "One query that must return nothing" in text
    assert "@@MARK@@" in v.body  # the official mark at the centre of the lanes
    assert 'src="data:image/webp;base64,' in v.body
    for stage in ("Discover", "Plan", "Build", "Prove"):
        assert f"<h4>{stage}</h4>" in v.body
    # The scope switches: one per source family, filled by ui.js, and a hook every later tab can use (data-family).
    assert 'id="start-scope"' in v.body and 'id="scope-switches"' in v.body
    assert ("start-scope", "Your scope") in v.toc


def test_architecture_image_is_committed():
    img = PB / "assets/architecture-dark.webp"
    assert img.is_file() and img.read_bytes()[8:12] == b"WEBP"


def test_compare_rows_cited():
    rows = json.loads((PB / "compare.json").read_text(encoding="utf-8"))
    assert len(rows) >= 20
    for r in rows:
        assert set(r) >= {"vendor", "topic", "quote", "url", "retrieved"}, r
        assert r["url"].startswith("https://"), r
        assert r["retrieved"] >= "2026-11-11", r
        assert r["quote"].strip() and r["vendor"].strip() and r["topic"].strip()
        assert "silent" not in r["quote"].lower()
    assert any(r["vendor"] == "Microsoft" for r in rows), "no 'What Microsoft offers natively' rows"


def test_compare_view_groups_by_topic_with_abstract_row(views):
    body = views["compare"].body
    rows = json.loads((PB / "compare.json").read_text(encoding="utf-8"))
    for topic in {r["topic"] for r in rows}:
        assert topic in body
    assert "What Microsoft offers natively" in body
    abstract_links = re.findall(r'<tr class="abs">.*?</tr>', body, re.S)
    assert abstract_links and all(re.search(r'href="#[a-z]+"', a) for a in abstract_links)
    # Never a URL as link text.
    assert not re.search(r">\s*https?://", body)


def _banned_hits(text):
    from tools.sentinel_playbook.wording import banned_hits

    return banned_hits(text)


def test_no_banned_words(page):
    from tools.sentinel_playbook.wording import page_banned_hits, visible_text

    assert page_banned_hits(visible_text(page)) == []
    # Text the page renders in the browser from data.
    for s in SOURCES:
        strings = [s.name, s.reason or "", s.no_lake_reason or ""]
        for o in s.options:
            strings += [o.where, o.gives, o.costs, *o.lights]
        assert _banned_hits(" ".join(strings)) == [], s.id
    rows = json.loads((PB / "compare.json").read_text(encoding="utf-8"))
    assert _banned_hits(" ".join(r["quote"] + " " + r["vendor"] + " " + r["topic"] for r in rows)) == []
    assert _banned_hits((PB / "ui.js").read_text(encoding="utf-8")) == []


def test_banned_word_allowance_is_closed(page):
    """The exempt strings are exact: the clone line and the catalog's own GitHub values. The same word anywhere else still fails."""
    from tools.sentinel_playbook.guide_content import INSTALLER_CLONE
    from tools.sentinel_playbook.wording import allowed_visible, page_banned_hits, visible_text

    allowed = allowed_visible()
    assert INSTALLER_CLONE.splitlines()[0] in allowed
    assert all("github" in a.lower() or "iamabs3c" in a.lower() for a in allowed), allowed
    vis = visible_text(page)
    assert page_banned_hits(vis + " See our GitHub page.") == ["github"]
    assert page_banned_hits(vis + " IamABS3C") == ["IamABS3C"]
    assert page_banned_hits(vis + " this is unverified") == ["unverified"]


def test_no_internal_names(page):
    """Product code names, test environments and lab account names never reach the visible page."""
    from tools.sentinel_playbook.wording import internal_hits, visible_text

    assert internal_hits(visible_text(page)) == []
    assert internal_hits("Run ASTRO Verdict") == [] and internal_hits("the qa1 tenant") == []  # ASTRO is the product name (2026-12-02); QA1 matched as written


def test_scope_switches_drive_the_page():
    ui = (PB / "ui.js").read_text(encoding="utf-8")
    assert "PB.scopedChoices(" in ui and "PB.scopedVolumes(" in ui and "[data-family]" in ui and "pb.scope.v1" in ui


def test_banned_list_copied_from_guide():
    from tools.sentinel_playbook.wording import BANNED

    assert BANNED == ["TODO", "TBD", "to confirm", "defect", "workaround", "lorem", "—", " gap", "github", "IamABS3C", "not built",
                      "untested", "not yet", "unverified", "limitation"]


def test_print_includes_all_views(page):
    css = (PB / "print.css").read_text(encoding="utf-8")
    assert re.search(r"@media\s+print\s*\{[^@]*\.view\[hidden\]\s*\{\s*display\s*:\s*block", css)
    assert ".print-cover" in css and ".print-toc" in css and "@top-right" in css
    assert re.search(r'@top-left\{content:url\("data:image/svg\+xml;base64,', page)  # running header logo
    assert css.strip() in page
    assert page.index("--pink:#FF216B") < page.index(css.strip()[:40])  # after theme.css, so it wins
    cover = re.search(r'<div class="print-cover">(.*?)</div>\s*<nav class="print-toc"', page, re.S).group(1)
    assert 'class="logo"' in cover and "data:image/webp;base64," in cover
    toc = re.search(r'<nav class="print-toc">(.*?)</nav>', page, re.S).group(1)
    for tid, label, _ in TABS:
        assert f'href="#{tid}"' in toc


def test_discover_deploy_link_matches_readme(views):
    from tools.sentinel_playbook.guide_content import DEPLOY_DISCOVERY

    readme = (REPO / "templates/azure/azure-destination-sentinel-discovery/README.md").read_text()
    assert f"]({DEPLOY_DISCOVERY})" in readme
    body = views["discover"].body
    assert f'href="{DEPLOY_DISCOVERY}"' in body
    for f in ("report.html", "inventory.zip", "csv/*.csv", "summary.json", "read_errors.csv"):
        assert f in body
    assert 'id="discover-steps"' in body
    assert re.search(r'<input[^>]+type="file"[^>]+id="report-file"', body)


def test_plan_view_mounts(views):
    body = views["plan"].body
    for el in ("plan-grid", "plan-cards", "plan-est", "plan-flows", "plan-download", "plan-copy", "plan-conflicts", "plan-nolake"):
        assert f'id="{el}"' in body, el
    assert "CommonSecurityLog" in body and "counts all its sources together" in body


def test_prove_view(views):
    from tools.sentinel_playbook.guide_content import VERIFY_KQL

    body = views["prove"].body
    assert "DCRLogErrors" in VERIFY_KQL and "union isfuzzy=true" in VERIFY_KQL
    from html import escape

    assert escape(VERIFY_KQL) in body
    assert "total sent by the destination equals total rows across the tables" in body.lower()
    assert "az monitor data-collection rule show" in body and "--query dataFlows" in body
    assert 'id="drift-flows"' in body


def test_automate_view(views):
    body = views["automate"].body
    assert "az deployment group create" in body and "--parameters @plan.parameters.json" in body
    assert 'data-hook="automate-terraform"' in body and 'data-hook="automate-connect"' in body
    assert "Codeless Connector" in body and "Logs Ingestion API" in body


def test_content_view_describes_the_tabbed_workbook(views):
    body = views["content"].body
    assert 'data-hook="content-workbooks"' in body
    assert "Abstract Security for Microsoft Sentinel" in body and "Sources &amp; coverage" in body and "Data health" in body
    assert "Abstract Security - Data Health" not in body and "Abstract Security - Cost by Table" not in body
    assert "My workbooks" in body and "estimate" in body


def test_resources_view(views):
    body = views["resources"].body
    links = re.findall(r'href="(https://[^"]+)"', body)
    assert len(links) >= 20
    assert all(l.startswith("https://learn.microsoft.com/") for l in links)
    for tid, label, _ in TABS:
        if tid != "resources":
            assert f'data-tab-links="{tid}"' in body, tid


def test_option_tables_unique_per_source_except_windows():
    for s in SOURCES:
        tables = [o.table for o in s.options]
        if s.id == "windows-security-events":
            assert len(set(tables)) == 1  # both options write SecurityEvent: the UI keys on table and where
            continue
        assert len(tables) == len(set(tables)), s.id


def test_build_page_works(page):
    assert 'rel="icon" href="data:image/svg+xml' in page
    for vid in REAL:
        assert "Content arrives in a later task" not in _view_html(page, vid)
    assert "window.LANES = " in page and "window.EXAMPLE_VOLUMES = " in page
    assert page.count("@@") == 0



# ---- fix round 1 ----
PROOF = json.loads((PB / "proof.json").read_text(encoding="utf-8"))
DIAGRAM_SOURCES = {"Okta": "okta", "CrowdStrike": "crowdstrike-hosts", "Palo Alto": "palo-alto", "Fortinet": "fortinet",
                   "Cisco": "cisco-asa", "AWS": "aws-cloudtrail", "Check Point": "check-point", "F5": "f5-big-ip-asm"}


def test_diagram_shows_only_proven_sources():
    spec = json.loads((PB / "assets/architecture-dark.spec.json").read_text())
    nodes = [n for p in spec["pages"] for n in p["nodes"] if n.get("parent") == "gsrc"]
    assert nodes
    for n in nodes:
        assert n["label"] in DIAGRAM_SOURCES, f"{n['label']} has no proof.json source entry"
        assert DIAGRAM_SOURCES[n["label"]] in PROOF["sources"], n["label"]
    labels = {n["label"] for n in nodes}
    assert not labels & {"Zscaler", "Google Cloud"}
    assert "lake_row_landed" in PROOF["facts"]  # the lake lane in the diagram is measured


def test_new_facts_cite_lab_records():
    f = PROOF["facts"]
    assert f["ccf_push_dataflows"]["value"] == 12 and f["ccf_push_dataflows"]["evidence"] == "tools/sentinel-ccf/ASSESSMENT.md"
    assert f["ccf_push_secret_years"]["value"] == 2 and f["ccf_push_secret_years"]["evidence"] == "tools/sentinel-ccf/ASSESSMENT.md"
    c = f["solution_content_installed"]
    assert c["evidence"] == "tools/sentinel-solution/lab/evidence/76-content-after-health-rules.txt"
    assert (REPO / c["evidence"]).is_file()
    assert "report-output/sentinel-destination-2026-11-07/finish-2026-11-10/92-workbooks-deploy.txt" in c["also_evidence"]
    assert "tools/sentinel-solution/lab/evidence/07-content-state.txt" in c["also_evidence"]
    assert "6 analytics rules" in c["value"] and "3 automation rules" in c["value"] and "2 workbooks" in c["value"]
    assert "4 hunting queries" in c["value"]
    assert f["lake_row_landed"]["evidence"].startswith("tools/sentinel-solution/lab/evidence/")


def test_ccf_and_content_figures_read_from_proof(views):
    src = (PB / "views/automate.py").read_text()
    assert "12 dataflows" not in src and "two years" not in src
    f = PROOF["facts"]
    body = views["automate"].body
    assert f"{f['ccf_push_dataflows']['value']} dataflows" in body
    assert f"{f['ccf_push_secret_years']['value']} years" in body
    assert f["solution_content_installed"]["value"] in views["compare"].body


def test_compare_rows_have_a_kind_and_never_dress_a_paraphrase_as_a_quote(views):
    rows = json.loads((PB / "compare.json").read_text(encoding="utf-8"))
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids))
    for r in rows:
        assert r["kind"] in {"quote", "summary", "count"}, r
        if r["kind"] == "quote":
            assert not re.search(r"[“”\"]", r["quote"]), "a quote row holds only the vendor's words; the page adds the marks"
    body = views["compare"].body
    from html import escape

    for label in ("Quote", "Summary of the vendor's page", "Counted by Abstract from the vendor's page"):
        assert escape(label) in body, label
    for r in rows:
        assert f'id="cmp-{r["id"]}"' in body
    css = (PB / "print.css").read_text()
    assert re.search(r'a\.cite::after\s*\{\s*content:\s*" \(" attr\(href\) "\)"', css)


def test_usual_way_cells_cite_compare_rows(views):
    start = views["start"].body
    old = re.search(r'<div class="col old">(.*?)</ul></div>', start, re.S).group(1)
    cells = re.findall(r"<li>(.*?)</li>", old, re.S)
    assert len(cells) == 5
    rows = {r["id"] for r in json.loads((PB / "compare.json").read_text(encoding="utf-8"))}
    for c in cells:
        m = re.search(r'href="#cmp-([a-z0-9-]+)"', c)
        assert m and m.group(1) in rows, c
    assert "No acceptance query" not in start


def test_footer_is_true(page):
    assert "Lab results are measured in Abstract's lab; estimates and examples are labelled; vendor facts link to their source." in page
    assert "every number on this page is measured" not in page


def test_usual_way_is_muted_not_struck_through(page):
    css = "".join((PB / n).read_text(encoding="utf-8") for n in ("theme.css", "views.css", "print.css"))
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if ".vs .old" in sel or ".old " in sel:
            assert "line-through" not in body, sel.strip()
    assert "line-through" not in re.search(r'<div class="col old">.*?</ul></div>', page, re.S).group(0)


# The tab ids of the guide this page replaced (docs/public/sentinel-guide before the playbook): links to them are in READMEs,
# emails and bookmarks.
OLD_GUIDE_TABS = ["start", "foundation", "okta", "firewalls", "syslog", "cloudtrail", "crowdstrike", "asim", "findings",
                  "lake", "discovery", "content", "verify", "fix"]


def test_old_guide_links_land_on_their_part(page):
    m = re.search(r"var ALIASES=(\{.*?\});", page)
    assert m, "the router carries no alias map"
    aliases = json.loads(m.group(1))
    from tools.sentinel_playbook.shell import ROUTE_ALIASES

    assert aliases == ROUTE_ALIASES
    assert {"discovery": "discover", "foundation": "build", "verify": "prove", "fix": "prove"}.items() <= aliases.items()

    def resolves(h):
        return bool(re.search(rf'(?<![\w-])(?:id|data-view)="{re.escape(h)}"', page))

    for old, new in aliases.items():
        assert resolves(new), f"#{old} -> #{new}, which the page does not have"
        assert not resolves(old), f"#{old} is a real id now; drop its alias"
    for tab in OLD_GUIDE_TABS:
        assert resolves(aliases.get(tab, tab)), f"#{tab} from the old guide would open Start"


def test_connect_script_is_on_build_and_automate(views):
    build, auto = views["build"].body, views["automate"].body
    # the alternative sits right after step 11 and before step 12, and no step is renumbered
    i11, ialt, i12 = (build.index(x) for x in ('id="foundation-s11"', 'id="build-connect"', 'id="foundation-s12"'))
    assert i11 < ialt < i12
    for n in range(1, 15):
        assert f'id="foundation-s{n}"' in build
    alt = build[ialt:i12]
    for want in ("Connect Abstract with one script", "Done when", "read back", "Run it again", 'href="files/connect-abstract.sh"',
                 "--vendor-account", "--client-secret-uri", "Cloud Shell"):
        assert want in alt, want
    assert 'data-hook="automate-connect"' in auto and "automate-connect-section" in auto
    sec = auto[auto.index("automate-connect-section"):]
    for want in ("finds an existing destination by name", "Key Vault", "never on a command line", "What is proven", 'href="files/connect-abstract.sh"'):
        assert want in sec, want


# ---- Automate: the push connector and Logs Ingestion API ways, with working buttons ----
def _ways_cards(body):
    ways = body[body.index('id="automate-ways"'):body.index('id="automate-cli"')]
    return re.findall(r'<div class="opt[^"]*">(.*?)(?=<div class="opt|</div></div></section>|$)', ways, re.S)


def test_every_way_has_buttons_that_resolve(views, page):
    from urllib.parse import unquote

    body = views["automate"].body
    cards = _ways_cards(body)
    assert len(cards) == 3
    ids = set(re.findall(r'id="([^"]+)"', page))
    mirror = {"docs/sentinel-guide/": "docs/public/sentinel-guide/", "templates/": "templates/"}
    for card in cards:
        acts = re.search(r'<div class="acts">(.*?)</div>', card, re.S)
        assert acts, card[:80]
        hrefs = [html.unescape(h) for h in re.findall(r'href="([^"]+)"', acts.group(1))]
        assert len(hrefs) == 2, hrefs
        for h in hrefs:
            if h.startswith("#"):
                assert h[1:] in ids, h
                continue
            assert h.startswith("https://portal.azure.com/#create/Microsoft.Template/uri/"), h
            for raw in re.findall(r"https%3A%2F%2Fraw\.githubusercontent\.com%2FIamABS3C%2Fabstract-cloud-templates%2Fmain%2F[^/]+", h):
                rel = unquote(raw).split("/main/", 1)[1]
                local = next(v + rel[len(k):] for k, v in mirror.items() if rel.startswith(k))
                assert (REPO / local).is_file(), local


def test_push_connector_section(views, ctx):
    body = views["automate"].body
    sec = body[body.index('id="automate-ccf"'):body.index('id="automate-api"')]
    assert 'href="files/abstract-sentinel-push-connector.json" download' in sec
    for name in ("ccf-gallery", "ccf-connector", "ccf-confirm", "ccf-values"):
        assert ctx.shots.get(name) and ctx.shots[name] in sec, name
    for want in ("Deploy Abstract Security push connector resources", "DCR Immutable ID", "Log Stream Name", "31 March 2027",
                 "stored twice", "DCRLogErrors", PROOF["facts"]["ccf_push_first_click"]["value"].split(",")[0]):
        assert html.escape(want) in sec or want in sec, want
    assert html.escape(PROOF["facts"]["ccf_push_destination_call"]["value"]) in sec
    assert 'href="#foundation-s13"' in sec and 'href="#automate-api-test"' in sec


def test_ingestion_api_section_carries_the_tested_snippets(views):
    body = views["automate"].body
    sec = body[body.index('id="automate-api"'):]
    for f in ("send-test-event.sh", "send-test-event.ps1", "check-test-event.kql"):
        assert html.escape((PB / "snippets" / f).read_text(encoding="utf-8")) in sec, f
    assert 'href="#f-hand"' in sec and 'href="files/all_fields.json" download' in sec
    assert PROOF["facts"]["ingestion_api_test_event"]["evidence"].endswith("12-check-test-event.json")
    assert html.escape(PROOF["facts"]["ingestion_api_test_event"]["value"]) in sec
    # the secret is read at a prompt, never written into the snippet
    for f in ("send-test-event.sh", "send-test-event.ps1"):
        src = (PB / "snippets" / f).read_text(encoding="utf-8")
        assert "read -rsp" in src or "-AsSecureString" in src
        assert "client_secret=\"$CLIENT_SECRET\"" not in src


def test_refresh_keeps_assets_the_views_own(tmp_path):
    from tools.sentinel_playbook.guide_bridge import VIEW_FILES, VIEW_SHOTS, _copy_set
    from tools.sentinel_playbook.views import SHOT_NAMES

    for n in SHOT_NAMES:
        assert (PB / "shots" / f"{n}.webp").is_file(), n
    for f in VIEW_FILES:
        assert (PB / "files" / f).is_file(), f
    src, dest = tmp_path / "src", tmp_path / "dest"
    src.mkdir(); dest.mkdir()
    (src / "guide.webp").write_bytes(b"g")
    for n in [*VIEW_SHOTS, "stale.webp"]:
        (dest / n).write_bytes(b"v")
    _copy_set({"guide.webp"}, [src], dest, VIEW_SHOTS)
    left = {p.name for p in dest.iterdir()}
    assert left == {"guide.webp", *VIEW_SHOTS}, "a refresh deleted a view's asset, or kept a stale one"



def test_report_loader_takes_the_zip_the_folder_or_dropped_files():
    # Matt, 2026-11-27: the kit writes inventory.zip and a folder; the loader accepted only .csv and .json, so the zip was
    # greyed out in the picker and a dropped folder did nothing. Proven in a browser with a real kit 1.3.0 report.
    html = (REPO / "docs/public/sentinel-guide/index.html").read_text()
    ui = (PB / "ui.js").read_text()
    assert 'id="report-file" accept=".zip,.csv,.json' in html and 'id="report-folder" webkitdirectory' in html
    assert 'id="report-drop"' in html and 'id="report-pick-folder"' in html
    assert 'new DecompressionStream("deflate-raw")' in ui and "webkitGetAsEntry" in ui
    assert "WANTED = /^(tables\\.csv|summary\\.json)$/i" in ui     # exact names: sentinel_scope_tables.csv is not tables.csv
