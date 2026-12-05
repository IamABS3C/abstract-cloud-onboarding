"""The content descriptions in content_text.py reach content.json unchanged and keep to the house rules."""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "brand"))
import content_text as ct  # noqa: E402

CONTENT = json.loads((HERE.parents[1] / "templates/azure/azure-destination-sentinel-solution/content/content.json").read_text())
# Words this project does not use in customer text; real item names (the hunting query "Sources stored only in the
# Abstract table") are taken out before the check.
BANNED = re.compile(r"(?<![\w-])(lanes?|catch-all|data plane|only|first|best|by far|seamless(ly)?|robust|leverag\w*|empower\w*)(?![\w-])", re.I)
ITEM_NAMES = ("Sources stored only in the Abstract table", "SourcesOnlyInAbstractTable")


def texts():
    yield from (ct.rule_description(k) for k in ct.RULES)
    yield from (ct.tag_value(v) for v in ct.HUNTING.values())   # a saved-search tag holds 256 characters
    yield from ct.TEMPLATES.values()
    yield from ct.PARAMS.values()
    yield from ct.PLAYBOOK_PARAMS.values()
    yield ct.CONNECTOR_MARKDOWN
    yield from (d for _, d in ct.CONNECTOR_STEPS)
    yield ct.CUSTOM_CONNECTOR_API
    yield ct.PACKAGE_HTML


def test_rule_descriptions_are_ascii_short_and_start_with_identifies():
    for key in ct.RULES:
        d = ct.rule_description(key)
        assert d.isascii() and len(d) <= 5000 and d.startswith("Identifies "), key


def test_no_banned_words_and_no_field_labels():
    for t in texts():
        plain = t
        for name in ITEM_NAMES:
            plain = plain.replace(name, "")
        assert not BANNED.search(plain), (BANNED.search(plain).group(0), t[:80])
        assert not re.search(r"\b(What|When|Consequence|Portal|Find):\s", t), t[:80]


def test_every_text_reaches_content_json():
    blob = json.dumps(CONTENT)
    for t in texts():
        assert json.dumps(t)[1:-1] in blob, t[:80]
    rules = [r for r in CONTENT["resources"] if r["type"].endswith("alertRules")]
    assert len(rules) == 6 and all(r["properties"]["description"] == ct.rule_description(ct.RULE_NAMES[r["properties"]["displayName"]])
                                   for r in rules)


def test_each_content_template_has_its_own_description():
    tmpl = [r["properties"] for r in CONTENT["resources"] if r["type"].endswith("contentTemplates")]
    for p in tmpl:
        assert f"({p['contentKind']}) from " not in p["description"], p["displayName"]
    assert len({p["description"] for p in tmpl if p["contentKind"] in ("AnalyticsRule", "Workbook", "Playbook", "HuntingQuery")}) == 17


def test_brand_keeps_a_generator_description_and_replaces_the_generic_one():
    import apply_brand
    doc = {"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
           "contentVersion": "1.0.0.0", "resources": [
        {"type": "Microsoft.OperationalInsights/workspaces/providers/contentTemplates",
         "properties": {"contentKind": "Workbook", "description": "Workbook X (Workbook) from Solution 1.0"}},
        {"type": "Microsoft.OperationalInsights/workspaces/providers/contentTemplates",
         "properties": {"contentKind": "Workbook", "description": "A workbook on cost."}}]}
    apply_brand.brand_document(doc)
    brand = json.loads((HERE / "brand" / "brand.json").read_text())
    assert doc["resources"][0]["properties"]["description"] == brand["byAsset"]["Workbook"]
    assert doc["resources"][1]["properties"]["description"] == "A workbook on cost."
