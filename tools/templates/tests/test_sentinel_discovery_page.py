"""The Sentinel Discovery page (docs/public/sentinel-discovery, tools/sentinel_discovery_page).

The committed folder is a fresh build; every download is a byte copy of its source and the zip holds the same bytes under
one top-level folder; every link is beside the page or on an allowed public host, and everything beside the page is on
the publish allowlist; no wording the house rules ban, no internal word, no other pipeline vendor and no test narrative;
every printed command block has a passing run in tools/sentinel-discovery/proof.json; the Reference covers every
parameter, output and permission of template.yml; and the Sentinel solution's playbook links here exactly once."""
import fnmatch
import html
import re
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlparse

import pytest
import yaml

from tools.sentinel_discovery_page import blocks as B, files as F, page
from tools.templates import publish

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "docs/public/sentinel-discovery"
PAGE = (OUT / "index.html").read_text()
TEXT = page.W.visible_text(PAGE)
TPL = yaml.safe_load((F.TEMPLATE / "template.yml").read_text())


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_the_committed_folder_is_a_fresh_build(tmp_path):
    page.build(tmp_path)
    built, committed = _tree(tmp_path), _tree(OUT)
    # the ready-made PDFs are printed from the built page (tools.sentinel_walkthrough.print_pdfs), not by the build
    committed = {k: v for k, v in committed.items() if not k.startswith("pdf/")}
    assert sorted(built) == sorted(committed), "run: python -m tools.sentinel_discovery_page.page"
    # deflate output can differ between zlib builds, so the zip is compared by its members, not its bytes
    zname = f"files/{F.ZIP}"

    def members(b: bytes) -> list:
        import io
        with zipfile.ZipFile(io.BytesIO(b)) as zf:
            return [(i.filename, i.external_attr, i.date_time, zf.read(i)) for i in zf.infolist()]
    assert members(built.pop(zname)) == members(committed.pop(zname)), f"stale: {zname}"
    stale = [k for k in built if built[k] != committed[k]]
    assert not stale, f"stale: {stale}; run: python -m tools.sentinel_discovery_page.page"


@pytest.mark.parametrize("name", sorted(F.FILES))
def test_every_download_is_byte_identical_to_its_source(name):
    src = F.FILES[name][0]
    assert (OUT / "files" / name).read_bytes() == src.read_bytes(), name


def test_the_template_downloads_are_the_template_itself():
    for n in ("azuredeploy.json", "createUiDefinition.json"):
        assert (OUT / "files" / n).read_bytes() == (F.TEMPLATE / n).read_bytes()
    assert (OUT / "files/Get-SentinelInventory.ps1").read_bytes() == (F.KIT / "Get-SentinelInventory.ps1").read_bytes()


def test_the_zip_has_one_top_level_folder_and_the_same_bytes():
    with zipfile.ZipFile(OUT / "files" / F.ZIP) as zf:
        names = zf.namelist()
        assert {n.split("/")[0] for n in names} == {B.FOLDER}
        assert sorted(n.split("/", 1)[1] for n in names) == sorted(F.FILES)
        for n in names:
            assert zf.read(n) == F.FILES[n.split("/", 1)[1]][0].read_bytes(), n


def test_every_link_is_relative_or_on_an_allowed_public_host():
    refs = re.findall(r'(?:href|src)="([^"]+)"', PAGE) + re.findall(r"url\(([^)]+)\)", PAGE)
    assert len(refs) > 20
    from tools.templates import homes
    # the Discovery template's public home (homes.json), as a folder to which a file name is appended
    mirror = "".join(homes.raw_folder_parts("templates/azure/azure-destination-sentinel-discovery"))
    seen_button = False
    for r in refs:
        r = html.unescape(r)
        if r.startswith("#"):
            continue
        u = urlparse(r)
        if not u.scheme:
            assert not r.startswith(("/", "..", "~")) and "Users/" not in r, r
            assert (OUT / unquote(r.split("#")[0])).is_file(), f"{r} is not beside the page"
            continue
        assert u.scheme == "https" and u.netloc in page.ALLOWED_HOSTS, r
        if u.netloc == "portal.azure.com":   # the Deploy to Azure button loads the template and its form from the public mirror
            loaded = [unquote(x) for x in re.findall(r"https%3A%2F%2F[^/]+", r)]
            wb = "".join(homes.raw_folder_parts("templates/azure/_pieces/azure-destination-sentinel-discovery/inventory-workbook"))   # the inventory workbook's own button (round 4A)
            # the Discovery & Assessment workbook on its own, for Source coverage (2026-12-08)
            da = "".join(homes.raw_folder_parts("templates/azure/_pieces/azure-destination-sentinel-solution/workbook-assessment"))
            assert loaded in ([mirror + "azuredeploy.json", mirror + "createUiDefinition.json"],
                              [wb + "azuredeploy.json", wb + "createUiDefinition.json"], [da + "azuredeploy.json", da + "createUiDefinition.json"]), r
            seen_button = True
    assert seen_button
    for bad in ("claude.ai", "localhost", "file://", "abstract-cloud-onboarding"):
        assert bad not in PAGE, bad
    allowed = publish.DOCS_SITE_GLOBS["sentinel-discovery"]
    for r in {html.unescape(x).split("#")[0] for x in refs if not urlparse(html.unescape(x)).scheme and not x.startswith("#")}:
        assert any(fnmatch.fnmatch(unquote(r), g) for g in allowed), f"{r} would not be published"


def test_every_file_beside_the_page_is_on_the_publish_allowlist():
    refused = [p.relative_to(OUT).as_posix() for p in OUT.rglob("*") if p.is_file() and not publish._allowed(
        PurePosixPath("sentinel-discovery") / p.relative_to(OUT).as_posix(), set(), publish.DOCS_GLOBS, publish.DOCS_GLOBS, set(),
        publish.DOCS_SITE_GLOBS, by_path=True)]
    assert not refused, f"not on DOCS_SITE_GLOBS: {refused}"


def test_house_wording_and_no_internal_words():
    assert page.gate(PAGE) == []
    for word in ("lane", "catch-all", "data plane"):
        assert not re.search(rf"\b{word}\b", TEXT, re.I), word


def test_no_other_pipeline_vendor_is_named():
    for vendor in ("Cribl", "DataBahn", "Bindplane", "Edge Delta", "Tenzir", "Observo", "Calyptia", "Fluent Bit", "Fluentd",
                   "Logstash", "Splunk", "Sumo Logic", "Datadog", "Kafka"):
        assert vendor.lower() not in PAGE.lower(), vendor


def test_no_test_narrative():
    for rx in (r"\blab\b", r"\btested\b", r"\bverified\b", r"\bmeasured\b", r"\bwe ran\b", r"\bproof\b", r"\bpassed\b",
               r"\bscratch\b", r"\bevidence\b", r"\bin our\b", r"sentinel-example", r"abs-disc"):
        assert not re.search(rx, TEXT, re.I), rx


def test_every_printed_block_has_a_passing_run():
    proof = B.load_proof()
    printed = {html.unescape(c) for c in re.findall(r"<pre><code>(.*?)</code></pre>", PAGE, re.S)}
    assert printed, "no command block on the page"
    by_text = {b["code"]: bid for bid, b in B.BLOCKS.items()}
    for text in printed:
        assert text in by_text, f"printed block not in blocks.BLOCKS: {text[:80]}"
        rec = proof["blocks"].get(B.sha(text))
        assert rec and rec["status"] == "passed", by_text[text]
        assert "scratch" in rec["where"], rec["where"]


def test_each_method_on_the_page_has_its_blocks_proven():
    ctx = page.Ctx()
    shown = re.findall(r'name="method" value="([a-z-]+)"', PAGE)   # menu-cli, menu-ps (round 4A)
    assert shown == [m[0] for m in ctx.methods] and shown[0] == "form"
    for m in shown:
        assert all(B.proven(b) for b in page.METHOD_BLOCKS[m]), m
    for m in ctx.hidden:
        assert f'value="{m}"' not in PAGE and not re.search(rf'data-m="[^"]*\b{m}\b', PAGE), m


def test_layout_title_cards_steps_check_reference():
    order = [PAGE.index(x) for x in ('<h2>Sentinel <span class="bar">Discovery</span></h2>', 'id="chooser"', 'class="flow"', 'id="check"', 'id="reference"')]
    assert order == sorted(order)
    assert "Choose how you" in TEXT
    assert '<details class="refall">' in PAGE and "<details class=\"refall\" open" not in PAGE
    flow = PAGE.split('<ol class="flow">', 1)[1].split('id="check"', 1)[0]
    steps = flow.split('<li class="fstep"')[1:]
    assert len(steps) >= 8
    for li in steps:
        assert 'class="fwhy"' in li and 'class="qdone"' in li and '<details class="more">' in li, li[:120]
    assert "<details open" not in PAGE


def test_the_default_method_reads_correctly_without_script():
    first = re.findall(r'<li class="fstep" id="s-([a-z-]+)" data-m="([^"]*)"( hidden)?', PAGE)
    shown = [sid for sid, _m, hid in first if not hid]
    assert shown[:2] == ["before", "form-deploy"]
    nums = re.findall(r'<li class="fstep"[^>]*data-m="[^"]*"><div class="fhead"><span class="fnum" aria-hidden="true">(\d+)</span>', PAGE)
    assert nums == [str(i) for i in range(1, len(nums) + 1)]


def test_the_reference_covers_every_parameter_output_and_permission():
    ref = PAGE.split('id="reference"', 1)[1]
    for p in TPL["parameters"]:
        assert f"<code>{p['name']}</code>" in ref, p["name"]
    for o in TPL["outputs"]:
        assert f"<code>{o}</code>" in ref, o
    for perm in TPL["permissions"]:
        assert html.escape(perm["role"]) in ref and html.escape(perm["why"]) in ref, perm["role"]
    for words in ("assignSubscriptionReader=false", "What leaves your tenant", "Cost and run time", "Cleanup", "teardown.sh"):
        assert words in ref, words


def test_reports_and_workbook_are_covered():
    for words in ("report.html", "inventory.zip", "read_errors.csv", "summary.json", "Sentinel-Inventory-Workbook.json",
                  "Advanced editor", "Send a copy to Abstract", "Microsoft Entra user account"):
        assert words in TEXT, words


def test_the_solution_playbook_links_here_once_from_its_reference():
    wt = (REPO / "docs/public/sentinel-walkthrough/index.html").read_text()
    link = '<a href="../sentinel-discovery/">Sentinel Discovery package</a>'
    assert wt.count("../sentinel-discovery/") == 1 and wt.index(link) > wt.index('id="reference"')
    assert "Inventory an existing workspace: see the" in wt


def test_proof_records_carry_no_lab_identity():
    raw = B.PROOF.read_text()
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", raw)
    assert "@" not in raw and "/Users/" not in raw



def test_a_method_without_proof_drops_out_and_the_rest_still_build(monkeypatch):
    proof = B.load_proof()
    gone = {B.sha(B.BLOCKS["installer-ps"]["code"])}
    trimmed = {**proof, "blocks": {k: v for k, v in proof["blocks"].items() if k not in gone}}
    monkeypatch.setattr(B, "load_proof", lambda: trimmed)
    ctx = page.Ctx()
    assert ctx.hidden == ["installer"]
    html_ = page.render(ctx)
    assert 'value="installer"' not in html_ and "--start discovery" not in html_
    assert 'value="form"' in html_


def test_cleanup_says_the_whole_group_goes_and_the_sas_is_quoted():
    assert re.search(r"deletes the\s+whole\s+discovery resource group", TEXT)
    assert "the SAS URL Abstract gave you" in TEXT   # the form's Send a copy to Abstract field (2026-12-05: the Azure CLI method is folded into the form)
    assert "Leave out workspaceResourceGroup" not in TEXT
