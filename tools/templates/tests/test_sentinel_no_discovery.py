"""The Sentinel solution, its portal forms and the setup walkthrough name no Discovery: the solution no longer deploys the
discovery inventory or the Sentinel Discovery workbook, and the guides no longer offer them. The standalone discovery
template (templates/azure/azure-destination-sentinel-discovery) stays in the repository as its own template.

The playbook's Reference carries one link to the separate Sentinel Discovery package (DISCOVERY_LINK), taken out by its
exact text before the search, and it must appear exactly once.

The one other allowed hit is the MITRE ATT&CK tactic Discovery (T1518) that tags the hunting query Rare or newly-seen product:
it is an ATT&CK tactic name, not this feature, and is taken out by its exact JSON shape before the search.

Round 5 (2026-12-05): the solution's fourth workbook is titled "Discovery & Assessment" at Matt's request (an inventory,
SOC scorecard and portability view of the workspace, not the removed Sentinel Discovery inventory deployment). Its exact
title is taken out before the search; every internal name of it says "assessment"."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SOLUTION = ROOT / "templates" / "azure" / "azure-destination-sentinel-solution"
WALKTHROUGH = ROOT / "docs" / "public" / "sentinel-walkthrough"
FORMS = [SOLUTION / "createUiDefinition.json", SOLUTION / "content" / "template-spec" / "uiFormDefinition.json",
         *sorted((SOLUTION / "forms").glob("createUiDefinition.*.json"))]
WORD = re.compile(r"discover", re.I)
# The ATT&CK tactic tag, as azuredeploy.json carries it (plain, and escaped inside a nested template string).
TACTIC = re.compile(r'\{\s*"name":\s*"tactics",\s*"value":\s*"Discovery"\s*\}|\{\\"name\\":\\"tactics\\",\\"value\\":\\"Discovery\\"\}')


DISCOVERY_LINK = ('<p class="muted">Inventory an existing workspace: see the <a href="../sentinel-discovery/">Sentinel Discovery package</a>.</p>')


ASSESSMENT_TITLE = re.compile(r"Discovery\s+(?:&|&amp;)\s+Assessment")   # \s+: the PDF text wraps the title


def _hits(text: str) -> list[str]:
    text = ASSESSMENT_TITLE.sub("", text)
    return [text[max(0, m.start() - 40):m.end() + 40] for m in WORD.finditer(text)]


def test_compiled_template_has_no_discovery():
    text = (SOLUTION / "azuredeploy.json").read_text(encoding="utf-8")
    assert TACTIC.search(text), "the hunting query's ATT&CK tactic tag moved: update TACTIC"
    assert _hits(TACTIC.sub("", text)) == []


@pytest.mark.parametrize("form", FORMS, ids=lambda p: p.name)
def test_forms_have_no_discovery(form):
    assert _hits(form.read_text(encoding="utf-8")) == []


def test_no_discovery_preset_form():
    assert not (SOLUTION / "forms" / "createUiDefinition.discovery-only.json").exists()


def test_walkthrough_page_has_no_discovery():
    text = (WALKTHROUGH / "index.html").read_text(encoding="utf-8")
    assert text.count(DISCOVERY_LINK) == 1, "the Reference links the Sentinel Discovery package exactly once"
    assert text.index(DISCOVERY_LINK) > text.index('id="reference"')
    assert _hits(text.replace(DISCOVERY_LINK, "")) == []


def test_walkthrough_pdf_has_no_discovery():
    from pypdf import PdfReader

    reader = PdfReader(str(WALKTHROUGH / "pdf/abstract-sentinel-all-methods.pdf"))   # the ready-made PDF with every method
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert len(text) > 10000, "the PDF text could not be read"
    assert _hits(text) == []
