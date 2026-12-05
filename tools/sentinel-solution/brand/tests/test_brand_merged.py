"""Post-merge brand checks over the generated, committed packages. Each generator's own --check proves the files are current."""
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parents[1]
BRAND = json.loads((HERE / "brand.json").read_text())
SOL = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"
CONTENT = json.loads((SOL / "content" / "content.json").read_text())
PKG = next(r for r in CONTENT["resources"] if r["type"].endswith("contentPackages"))
GENERATED = [SOL / "content" / "content.json", SOL / "createUiDefinition.json", SOL / "content" / "template-spec" / "uiFormDefinition.json",
             SOL / "NOTICE.md", REPO / "tools" / "sentinel-ccf" / "push" / "mainTemplate.json",
             REPO / "templates" / "azure" / "azure-destination-sentinel-discovery" / "payload" / "workbook.json"]


def test_content_package_is_branded():
    p = PKG["properties"]
    assert p["publisherDisplayName"] == "Abstract Security"
    assert p["displayName"] == BRAND["product"]["name"]
    # Content hub uses icon as an <img src>: a bare data URI renders, an <img> string is a broken image (measured 2026-11-08).
    assert p["icon"].startswith("data:image/svg+xml;base64,") and "<img" not in p["icon"]
    assert PKG["apiVersion"] >= "2024-09-01"      # 2023-04-01-preview drops descriptionHtml, leaving Description empty
    # Audit 2026-12-03 item 20: the tagline is not a paragraph of its own in the Content hub description.
    assert f'<p>{BRAND["product"]["publicTagline"]}.</p>' not in p["descriptionHtml"]
    assert p["descriptionHtml"].startswith(f'<p><strong>{BRAND["product"]["name"]}</strong>')
    assert p["support"]["link"] == "https://www.abstract.security/contact-us" and p["support"]["email"] == "support@abstract.security"


def _hosted():
    """The lockup in the solution's folder, at the folder's public home (tools/templates/homes.json)."""
    from tools.templates import homes
    return homes.raw_file(f"templates/azure/{SOL.name}/{BRAND['hosting']['formLogoFile']}")


def test_connector_tile_and_form_carry_the_mark():
    tile = next(r for r in CONTENT["resources"] if r["type"].endswith("dataConnectorDefinitions"))
    assert CONTENT["variables"]["logo"].startswith("data:image/svg+xml;base64,") or "data:image/svg" in json.dumps(tile)
    # The form description loads the hosted lockup for light backgrounds: a data URI there renders blank (measured
    # 2026-11-08); the white-background logo, larger, since 2026-11-12.
    cui = json.loads((SOL / "createUiDefinition.json").read_text())
    hosted = _hosted()
    # Written as a markdown image since 2026-12-03: Microsoft Learn documents markdown in the Basics description, not HTML.
    assert cui["parameters"]["config"]["basics"]["description"].startswith(f'![Abstract Security]({hosted})')


def _workbook_json(doc, resource):
    """A workbook's JSON: serializedData itself, or the template variable a short expression reads it from (the tabbed
    workbook is longer than one ARM expression may be)."""
    s = resource["properties"]["serializedData"]
    if s.startswith("[") and "variables('" in s:
        return doc["variables"][s.split("variables('")[1].split("'")[0]]
    return s


def test_workbook_headers_load_the_hosted_mark_not_a_data_uri():
    # The portal renders a data: URI in a workbook text item as a broken image (measured 2026-11-08), so the header loads
    # the official lockup for light backgrounds published in the solution folder on the public mirror (since 2026-11-25).
    hosted = _hosted()
    books = [r for r in CONTENT["resources"] if r["type"] == "Microsoft.Insights/workbooks" and "condition" in r]
    assert books
    for b in books:
        data = json.loads(_workbook_json(CONTENT, b))
        head = json.dumps(data["items"][0])
        assert "data:image" not in head, b["properties"]["displayName"]
        assert hosted in data["items"][0]["content"]["json"], b["properties"]["displayName"]


def test_every_hosted_logo_file_is_a_byte_copy_of_the_official_lockup():
    import sys
    sys.path.insert(0, str(HERE))
    import apply_brand
    azure = REPO / "templates" / "azure"
    folders = apply_brand.logo_folders(azure)
    assert len(folders) >= 14
    logo = (HERE / BRAND["hosting"]["logoAsset"]).read_bytes()
    form_logo = (HERE / BRAND["hosting"]["formLogoAsset"]).read_bytes()
    for f in folders:
        assert (f / BRAND["hosting"]["logoFile"]).read_bytes() == logo, f.name
        assert (f / BRAND["hosting"]["formLogoFile"]).read_bytes() == form_logo, f.name
        assert not (f / "abstract-mark.svg").exists(), f.name


def test_hosting_base_matches_the_mirror():
    import sys
    sys.path.insert(0, str(REPO))
    from tools.templates import links
    assert BRAND["hosting"]["rawBase"] == f"https://raw.githubusercontent.com/{links.MIRROR}/{links.BRANCH}/templates/azure/"


def test_decided_wording():
    for path in GENERATED:
        text = path.read_text()
        assert "not affiliated" not in text.lower(), path.name
        assert "™" not in text and "®" not in text, path.name


# Wordmark vs icon (Matt, 2026-11-08): the full lockup wherever it fits, the icon-only mark only in square or small slots.
MARK_URI = "data:image/svg+xml;base64,"
LOCKUPS = ("abstract-logo-white.svg", "abstract-logo-black.svg")


def test_the_official_lockups_are_byte_copies_of_the_memory_assets():
    for name in LOCKUPS:
        assert (HERE / "assets" / name).read_bytes() == (REPO / "docs" / "public" / "brand" / name).read_bytes(), name
    assert BRAND["hosting"]["logoAsset"] == "assets/abstract-logo-white.svg"


def _header_text(wb_json):
    return json.loads(wb_json)["items"][0]["content"]["json"]


def test_wordmark_surfaces_carry_the_lockup_never_the_mark_alone():
    azure = REPO / "templates" / "azure"
    headers = []
    for doc_path in [SOL / "content" / "content.json", azure / "azure-destination-sentinel-content-pack" / "mainTemplate.json"]:
        doc = json.loads(doc_path.read_text())
        headers += [(doc_path.name, r["properties"]["displayName"], _header_text(_workbook_json(doc, r)))
                    for r in doc["resources"] if r["type"] == "Microsoft.Insights/workbooks"]
    headers.append(("workbook.json", "discovery", json.dumps(json.loads((azure / "azure-destination-sentinel-discovery" / "payload" / "workbook.json").read_text())["items"][0])))
    forms = sorted([*azure.glob("*/createUiDefinition.json"), *azure.glob("*/uiFormDefinition.json"), *azure.glob("*/content/template-spec/uiFormDefinition.json")])
    for f in forms:
        d = json.loads(f.read_text())
        desc = d["parameters"]["config"]["basics"]["description"] if d.get("handler") else d["view"]["properties"]["steps"][0]["description"]
        headers.append((str(f.relative_to(azure)), "Basics", desc))
    assert len(headers) >= 14 + 4
    for where, name, text in headers:
        head = text[:600]
        assert any(l in head for l in LOCKUPS), (where, name, "no lockup")
        assert "abstract-mark" not in text and MARK_URI not in head, (where, name, "the mark alone on a wordmark surface")


def test_icon_slots_carry_the_mark():
    p = PKG["properties"]
    assert p["icon"].startswith(MARK_URI)
    assert CONTENT["variables"]["logo"].startswith(MARK_URI)
