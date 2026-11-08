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
    assert BRAND["product"]["publicTagline"] in p["descriptionHtml"]
    assert p["support"]["link"] == "https://www.abstract.security/contact-us" and p["support"]["email"] == "support@abstract.security"


def test_connector_tile_and_form_carry_the_mark():
    tile = next(r for r in CONTENT["resources"] if r["type"].endswith("dataConnectorDefinitions"))
    assert CONTENT["variables"]["logo"].startswith("data:image/svg+xml;base64,") or "data:image/svg" in json.dumps(tile)
    # The form description loads the hosted mark: a data URI there renders blank (measured 2026-11-08).
    cui = json.loads((SOL / "createUiDefinition.json").read_text())
    hosted = BRAND["hosting"]["rawBase"] + SOL.name + "/" + BRAND["hosting"]["logoFile"]
    assert cui["parameters"]["config"]["basics"]["description"].startswith(f'<img src="{hosted}"')


def test_workbook_headers_load_the_hosted_mark_not_a_data_uri():
    # The portal renders a data: URI in a workbook text item as a broken image (measured 2026-11-08), so the header loads
    # the official mark published in the solution folder on the public mirror.
    hosted = BRAND["hosting"]["rawBase"] + SOL.name + "/" + BRAND["hosting"]["logoFile"]
    books = [r for r in CONTENT["resources"] if r["type"] == "Microsoft.Insights/workbooks" and "condition" in r]
    assert books
    for b in books:
        data = json.loads(b["properties"]["serializedData"])
        head = json.dumps(data["items"][0])
        assert "data:image" not in head, b["properties"]["displayName"]
        assert hosted in data["items"][0]["content"]["json"], b["properties"]["displayName"]


def test_every_logo_file_is_a_byte_copy_of_the_official_mark():
    import sys
    sys.path.insert(0, str(HERE))
    import apply_brand
    azure = REPO / "templates" / "azure"
    folders = apply_brand.logo_folders(azure)
    assert len(folders) >= 14
    mark = (HERE / BRAND["assets"]["logoSvg"]).read_bytes()
    for f in folders:
        assert (f / BRAND["hosting"]["logoFile"]).read_bytes() == mark, f.name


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
