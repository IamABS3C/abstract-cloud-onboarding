"""The Defender for Cloud export assignment passes only data types the built-in policy accepts.

azure-source-all-logs-management-group-policy assigns the built-in cdfcce10 ("Deploy export to Event Hub for
Microsoft Defender for Cloud data"), whose exportedDataTypes parameter has a closed allowedValues list. The template
once defaulted to ['Alerts'], which is not on that list, so turning the export on failed the assignment. The list
here is the one read from the lab tenant on 2026-11-27 (lab-evidence/.../01-cdfcce10-definition.json). Every place
that carries the value must stay inside it: main.bicep (allowed and default), template.yml, the portal form (choices,
default and output) and the example parameter files.
"""
import json
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[3]
FOLDER = REPO / "templates" / "azure" / "azure-source-all-logs-management-group-policy"
POLICY = REPO / "tools" / "templates" / "lab-evidence" / "azure-source-all-logs-management-group-policy" / "01-cdfcce10-definition.json"
DEFAULT = ["Security recommendations", "Security alerts"]


def _allowed() -> list[str]:
    return json.loads(POLICY.read_text(encoding="utf-8"))["parameters"]["exportedDataTypes"]["allowedValues"]


def test_the_captured_policy_is_the_built_in():
    doc = json.loads(POLICY.read_text(encoding="utf-8"))
    assert doc["name"] == "cdfcce10-4578-4ecd-9703-530938e4abcb"
    assert "Alerts" not in _allowed() and set(DEFAULT) <= set(_allowed())


def test_main_bicep_allows_only_the_built_in_names_and_defaults_to_recommendations_and_alerts():
    text = (FOLDER / "main.bicep").read_text(encoding="utf-8")
    m = re.search(r"@allowed\(\[([^\]]*)\]\)\s*param defenderExportedDataTypes array = \[([^\]]*)\]", text)
    assert m, "defenderExportedDataTypes needs an @allowed list"
    allowed, default = (re.findall(r"'([^']+)'", g) for g in m.groups())
    assert allowed == _allowed()
    assert default == DEFAULT


def test_template_yml_matches():
    t = yaml.safe_load((FOLDER / "template.yml").read_text(encoding="utf-8"))
    p = next(p for p in t["parameters"] if p["name"] == "defenderExportedDataTypes")
    assert p["allowed"] == _allowed() and p["default"] == DEFAULT


def test_the_portal_form_offers_the_field_and_passes_it_through():
    form = json.loads((FOLDER / "uiFormDefinition.json").read_text(encoding="utf-8"))
    els = [e for s in form["view"]["properties"]["steps"] for e in s["elements"]]
    field = next(e for e in els if e["name"] == "defenderExportedDataTypes")
    assert [v["value"] for v in field["constraints"]["allowedValues"]] == _allowed()
    assert field["defaultValue"] == DEFAULT
    out = form["view"]["outputs"]["parameters"]["defenderExportedDataTypes"]
    assert out == "[steps('additional').defenderExportedDataTypes]"


def test_example_parameter_files_use_allowed_names():
    files = [FOLDER / "parameters.example.json", *sorted((FOLDER / "examples").glob("*.parameters.json"))]
    for f in files:
        params = json.loads(f.read_text(encoding="utf-8"))["parameters"]
        if "defenderExportedDataTypes" in params:
            assert set(params["defenderExportedDataTypes"]["value"]) <= set(_allowed()), f.name
