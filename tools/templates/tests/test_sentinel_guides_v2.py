"""Sentinel guides v2 (2026-12-05): one installer, four walkthrough methods, two Discovery methods, and Export PDF.

The walkthrough has exactly four method cards (the Deploy to Azure form, the guided installer, infrastructure as code, by hand
in the portal) and the Discovery page exactly two (the form, the installer started at Discovery); no method has two sections
that say the same thing; every PDF the pages link holds exactly the methods it is named for, in order, and nothing else.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from tools.sentinel_discovery_page import page as D
from tools.sentinel_walkthrough import page as P
from tools.sentinel_walkthrough import page_text as T

REPO = Path(__file__).resolve().parents[3]
WPAGE = (P.OUT / "index.html").read_text(encoding="utf-8")
DPAGE = (D.OUT / "index.html").read_text(encoding="utf-8")


def _cards(page: str) -> list[str]:
    chooser = page.split('id="chooser"', 1)[1].split("</section>", 1)[0]
    return re.findall(r'<input type="radio" name="method" value="([^"]+)"', chooser)


def _pb(page: str) -> dict:
    return json.loads(re.search(r'<script type="application/json" id="pb-data">(.*?)</script>', page, re.S).group(1).replace("<\\/", "</"))


def test_the_walkthrough_has_exactly_four_methods():
    assert _cards(WPAGE) == ["template-portal", "menu-cli", "template-cli", "manual-portal"]
    assert [c[2] for c in T.CARDS] == ["Deploy to Azure form", "Guided installer (abstract-sentinel)", "Infrastructure as code", "By hand in the portal"]
    # the shells are tabs inside a method's steps, never methods of their own
    assert P.GROUP == {"template-cli": ["template-cli", "template-powershell"], "menu-cli": ["menu-powershell", "menu-cli"]}


def test_discovery_has_exactly_two_methods():
    assert _cards(DPAGE) == ["form", "installer"]
    used = set()
    for v in re.findall(r'data-m="([^"]*)"', DPAGE.split('id="steps"', 1)[1]):
        used |= set(v.split())
    assert used == {"form", "installer"}, used   # no Azure CLI, PowerShell script or menu sections left


@pytest.mark.parametrize("meth", [c[0] for c in T.CARDS])
def test_no_walkthrough_method_has_two_sections_alike(meth):
    mod = P.model()
    ids = P.flow_ids(mod, dict(P.page_default(mod), method=meth))
    assert len(ids) == len(set(ids))
    titles = [P.plain(P._title(next(s for s in mod["steps"] if s["id"] == i))) for i in ids]
    assert len(titles) == len(set(titles)), [t for t in titles if titles.count(t) > 1]


@pytest.mark.parametrize("meth", ["form", "installer"])
def test_no_discovery_method_has_two_sections_alike(meth):
    steps = re.findall(r'<li class="fstep" id="s-([^"]+)" data-m="([^"]*)"[^>]*>.*?<h3>(.*?)</h3>', DPAGE, re.S)
    mine = [(sid, h) for sid, ms, h in steps if meth in ms.split()]
    titles = [h for _s, h in mine]
    assert mine and len(titles) == len(set(titles)), titles


def test_the_installer_is_one_section_with_two_shell_tabs():
    for page, sid in ((WPAGE, "menu-get"), (DPAGE, "inst-start")):
        li = re.search(rf'<li class="fstep" id="s-{sid}".*?</li>', page, re.S).group(0)
        assert re.findall(r'<button type="button" role="tab"[^>]*>([^<]+)</button>', li) in (["PowerShell", "Bash"], ["Bash", "PowerShell"]), sid
    assert "abstract-discovery-menu" not in DPAGE.split('id="steps"', 1)[1].split('id="reference"', 1)[0]
    assert "abstract-sentinel-menu" not in WPAGE.split('id="steps"', 1)[1].split('id="reference"', 1)[0]


def test_old_menu_names_are_named_once_in_the_reference():
    ref = WPAGE.split('id="reference"', 1)[1]
    for n, _ in T.OLD_NAMES:
        assert WPAGE.count(f"<code>{n}</code>") == 1 and f"<code>{n}</code>" in ref, n
    dref = DPAGE.split('id="reference"', 1)[1]
    assert "abstract-discovery-menu.sh" in dref and "Earlier methods and menus" in dref


def test_the_export_pdf_panel_offers_the_methods_and_sections():
    for page, mod, n in ((WPAGE, P, 4), (DPAGE, D, 2)):
        pb = _pb(page)
        assert len(pb["methods"]) == n
        assert [m["id"] for m in pb["methods"]] == re.findall(r'<input type="checkbox" name="pbm" value="([^"]+)"', page)
        assert [s["id"] for s in pb["sections"]] == re.findall(r'<input type="checkbox" name="pbs" value="([^"]+)"', page)
        for s in pb["sections"]:
            for eid in s["ids"]:
                assert f'id="{eid}"' in page, (s["id"], eid)
        assert "data-pb-open" in page and 'id="printbook"' in page
    assert {s["id"] for s in _pb(WPAGE)["sections"]} == {"ref", "one", "kql", "trouble"}   # Reference, Deploy one item, Every query, troubleshooting
    js = (REPO / "tools/sentinel_walkthrough/printbook.js").read_text()
    assert "window.print()" in js and "data-pb-ready" in js


def test_the_print_stylesheet_shows_the_book_alone():
    css = (REPO / "tools/sentinel_walkthrough/printbook.css").read_text()
    pr = css.split("@media print", 1)[1]
    assert "body>*:not(#printbook){display:none!important}" in pr        # no site navigation or controls
    assert ".pbch,.pbsec{break-before:page" in pr                         # each method starts on a new page
    assert "print-color-adjust:exact" in pr and "@page:first{margin:0}" in pr   # the dark cover, full bleed
    assert "#FF216B" in (REPO / "tools/sentinel_walkthrough/kit/theme.css").read_text().upper()


def _pdf_text(path: Path) -> str:
    from pypdf import PdfReader

    return "\n".join(p.extract_text() or "" for p in PdfReader(str(path)).pages)


def _chapters(text: str) -> list[tuple[int, int, str]]:
    """Each chapter opener: Method i of n, then the method's title on the next line (Chrome spaces out the kicker's letters)."""
    return [(int(a), int(b), c.strip().upper()) for a, b, c in re.findall(r"M\s*E\s*T\s*H\s*O\s*D\s+(\d+)\s+O\s*F\s+(\d+)\s*\n([^\n]+)", text)]


@pytest.mark.parametrize("which", ["walkthrough", "discovery"])
def test_each_ready_made_pdf_holds_exactly_its_methods(which):
    """The PDF selector, proven on its output: each ready-made PDF (printed from index.html?print=...) has one chapter per
    method it is named for, in order, the method's own title, and none of the other methods' chapters."""
    out, ready, methods = ((P.OUT, P.ready_pdfs(), _pb(WPAGE)["methods"]) if which == "walkthrough"
                           else (D.OUT, D.ready_pdfs(D.Ctx()), _pb(DPAGE)["methods"]))
    label = {m["id"]: m["label"] for m in methods}
    linked = WPAGE if which == "walkthrough" else DPAGE
    assert len(ready) == len(methods) + 1
    for name, _lab, ms, _ss in ready:
        f = out / "pdf" / name
        assert f.is_file() and f'href="pdf/{name}"' in linked, name
        text = _pdf_text(f)
        assert _chapters(text) == [(i + 1, len(ms), label[m].upper()) for i, m in enumerate(ms)], (name, _chapters(text))
        for other in set(label) - set(ms):
            assert label[other].upper() not in [c for _a, _b, c in _chapters(text)], (name, other)


@pytest.mark.parametrize("folder", [P.OUT, D.OUT])
def test_the_pdfs_link_only_to_public_addresses(folder):
    """A PDF printed from a local copy must not carry that copy's file paths: every link is https, none is file:."""
    from pypdf import PdfReader

    for f in sorted((folder / "pdf").glob("*.pdf")):
        raw = f.read_bytes()
        assert b"/Users/" not in raw and b"file:" not in raw and b"/home/" not in raw, f.name
        for pg in PdfReader(str(f)).pages:
            for a in pg.get("/Annots") or []:
                act = a.get_object().get("/A") or {}
                uri = act.get("/URI")
                assert uri is None or str(uri).startswith("https://"), (f.name, uri)


def _pdf_links(path: Path) -> set[str]:
    from pypdf import PdfReader

    out = set()
    for pg in PdfReader(str(path)).pages:
        for a in pg.get("/Annots") or []:
            uri = (a.get_object().get("/A") or {}).get("/URI")
            if uri:
                out.add(str(uri).rsplit("/", 1)[-1])
    return out


def test_a_chapter_keeps_its_own_downloads_whatever_method_is_on_screen():
    """The ready-made PDFs are printed with the form on screen; the Infrastructure as code chapter still links its template and
    settings scripts, because each chapter recomputes its download boxes from the files that belong to its method."""
    js = (REPO / "tools/sentinel_walkthrough/printbook.js").read_text()
    assert 'all(".files", node)' in js
    iac = _pdf_links(P.OUT / "pdf" / P.pdf_name("iac"))
    assert {"azuredeploy.json", "parameters.example.json", "get-abstract-settings.sh"} <= iac, iac


def test_browser_print_follows_the_method_on_screen():
    """Printing with the browser's own Print after an export prints the method now on screen, not the previous book."""
    js = (REPO / "tools/sentinel_walkthrough/printbook.js").read_text()
    before = js.split('addEventListener("beforeprint"', 1)[1].split("});", 1)[0]
    assert 'classList.contains("pbmode")' in before


def test_the_guides_say_what_the_installer_needs_for_the_report_and_a_new_group():
    """The comparison report (1.2.0) needs Python 3.9 or later and runs from the one-line install, writing assessment.html and
    assessment.json; a resource group that does not exist yet stops a --what-if preview before the template's changes."""
    steps = DPAGE.split('id="s-inst-assessment"', 1)[1].split('class="fstep"', 1)[0]
    assert "Python 3.9 or later" in steps and "assessment.html" in steps and "discovery compare" in steps
    assert "copy of this repository" not in steps
    deploy = WPAGE.split('id="s-menu-deploy"', 1)[1].split('class="fstep"', 1)[0]
    assert "az group create" in deploy and "does not exist yet" in deploy
