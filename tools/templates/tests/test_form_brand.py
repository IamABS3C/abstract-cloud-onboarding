"""Every Azure portal form carries the brand on its Basics step: the official mark (an https copy published in the
template's own folder; a data: URI renders blank there, measured 2026-11-08), the template title, the brand paragraph
from brand.json, and the support InfoBox. The brand kit writes all four (apply_brand.py --forms, and build_forms.py for
the generated ones); this fails if any form lacks one, or if a rebrand would change a form."""
import json
import sys
from pathlib import Path

import pytest
import yaml

from tools.templates import homes

REPO = Path(__file__).resolve().parents[3]
AZURE = REPO / "templates" / "azure"
BRAND_DIR = REPO / "tools" / "sentinel-solution" / "brand"
BRAND = json.loads((BRAND_DIR / "brand.json").read_text())
FORMS = sorted([*AZURE.glob("*/createUiDefinition.json"), *AZURE.glob("*/uiFormDefinition.json"),
                *AZURE.glob("*/content/template-spec/uiFormDefinition.json")])


def test_every_azure_form_is_listed():
    # 10 createUiDefinition.json (the discovery template gained one with the Sentinel wizards), 4 uiFormDefinition.json
    # at wider scopes, and the solution's Template Spec form.
    assert len(FORMS) == 15, [str(f.relative_to(AZURE)) for f in FORMS]


def _basics(doc):
    if doc.get("handler") == "Microsoft.Azure.CreateUIDef":
        p = doc["parameters"]
        return p["config"]["basics"].get("description", ""), p.get("basics", []), None
    props = doc["view"]["properties"]
    step = props["steps"][0]
    return step.get("description", ""), step.get("elements", []), props.get("title")


@pytest.mark.parametrize("form", FORMS, ids=lambda f: str(f.relative_to(AZURE)))
def test_form_carries_logo_title_paragraph_and_support(form):
    template = form.relative_to(AZURE).parts[0]
    entry = BRAND["forms"]["templates"][template]
    assert entry["title"] == yaml.safe_load((AZURE / template / "template.yml").read_text())["title"]
    desc, elements, view_title = _basics(json.loads(form.read_text(encoding="utf-8")))
    h = BRAND["hosting"]
    folder = entry.get("logoFolder", template)
    logo = homes.raw_file(f"templates/azure/{folder}/{h['formLogoFile']}")  # the folder's public home (homes.json)
    assert h["formLogoFile"] == "abstract-logo-black.svg" and h["formPlateStyle"].startswith("background:#FFFFFF"), \
        "forms: the lockup for light backgrounds on a white plate (Matt, 2026-11-12)"
    assert h["formLogoHeight"] > 36, "larger than the 36 px workbook wordmark"
    if entry.get("logoMarkdown"):   # the solution's form: a markdown image, the format Microsoft Learn documents there
        assert desc.startswith(f"![Abstract Security]({logo})"), "full logo"
    else:
        assert desc.startswith(f'<img src="{logo}" height="{h["formLogoHeight"]}" alt="Abstract Security" style="{h["formPlateStyle"]}">'), "full logo"
    assert "abstract-mark" not in desc, "a wordmark surface must not carry the mark alone"
    assert (AZURE / folder / h["formLogoFile"]).read_bytes() == (BRAND_DIR / h["formLogoAsset"]).read_bytes(), \
        "the logo file the form loads, byte for byte the official lockup"
    assert f'**{entry["title"]}**' in desc, "title"
    assert entry["description"] in desc and entry["description"].startswith("Abstract Security: "), "paragraph"
    assert "data:image" not in desc, "a data URI renders blank in a form description"
    if view_title is not None:
        assert view_title == entry["title"], "Form view title"
    support = [e for e in elements if e.get("name") == BRAND["forms"]["support"]["name"]]
    assert len(support) == 1 and support[0]["type"] == "Microsoft.Common.InfoBox", "support box"
    assert "support@abstract.security" in support[0]["options"]["text"]
    assert support[0]["options"]["uri"] == "https://www.abstract.security/contact-us"


def test_brand_paragraphs_make_no_unproven_claims():
    banned = ("cost-optimi", "reduc", "world's first", "book a demo", "%", "save", "cheaper", "best")
    for template, entry in BRAND["forms"]["templates"].items():
        low = entry["description"].lower()
        assert not [b for b in banned if b in low], (template, [b for b in banned if b in low])


def test_rebranding_the_forms_changes_nothing():
    sys.path.insert(0, str(BRAND_DIR))
    import apply_brand
    assert apply_brand.brand_forms(AZURE, check=True) == []


def test_every_form_carries_one_brand_header():
    # A renamed template once kept its old header under the new one: the strip matched only the CURRENT title.
    checked = 0
    for f in FORMS:
        entry = BRAND["forms"]["templates"].get(f.relative_to(AZURE).parts[0])
        if not entry:
            continue
        desc, _, _ = _basics(json.loads(f.read_text()))
        assert desc.count(entry["description"]) == 1, f
        checked += 1
    assert checked >= 10


def test_a_renamed_form_is_rebranded_with_one_header():
    sys.path.insert(0, str(BRAND_DIR))
    import apply_brand
    entry = {"title": "New title", "description": "Abstract Security: the brand paragraph."}
    old = "**Old title**\n\nAbstract Security: the brand paragraph.\n\nThe form's own guidance."
    assert apply_brand._form_details(old, entry) == "The form's own guidance."
    assert apply_brand._form_details("**New title**\n\nAbstract Security: the brand paragraph.\n\nGuidance.", entry) == "Guidance."
