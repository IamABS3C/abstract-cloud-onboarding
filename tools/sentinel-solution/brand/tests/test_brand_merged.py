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
    assert p["icon"].startswith("<img") and "data:image/svg+xml;base64," in p["icon"]
    assert BRAND["product"]["publicTagline"] in p["descriptionHtml"]
    assert p["support"]["link"] == "https://www.abstract.security/contact-us" and p["support"]["email"] == "support@abstract.security"


def test_connector_tile_and_form_carry_the_mark():
    tile = next(r for r in CONTENT["resources"] if r["type"].endswith("dataConnectorDefinitions"))
    assert CONTENT["variables"]["logo"].startswith("data:image/svg+xml;base64,") or "data:image/svg" in json.dumps(tile)
    cui = json.loads((SOL / "createUiDefinition.json").read_text())
    assert "data:image/svg+xml;base64," in cui["parameters"]["config"]["basics"]["description"]


def test_workbook_headers_carry_no_data_uri_image():
    # The portal renders a data: URI in a workbook text item as a broken image (measured 2026-11-08).
    books = [r for r in CONTENT["resources"] if r["type"] == "Microsoft.Insights/workbooks" and "condition" in r]
    assert books
    for b in books:
        data = json.loads(b["properties"]["serializedData"])
        assert "data:image" not in json.dumps(data["items"][0]), b["properties"]["displayName"]


def test_decided_wording():
    for path in GENERATED:
        text = path.read_text()
        assert "not affiliated" not in text.lower(), path.name
        assert "™" not in text and "®" not in text, path.name
