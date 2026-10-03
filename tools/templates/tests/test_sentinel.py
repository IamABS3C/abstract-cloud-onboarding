import json
import shutil
from pathlib import Path

import pytest

from tools.templates import generate, params, sentinel
from tools.templates.model import load_template

HERE = Path(__file__).parent
FIX = HERE / "fixtures" / "sentinel"
REPO = HERE.parents[2]
BASELINE = REPO / "internal" / "migration" / "sentinel-generated-baseline"
OUTPUTS = ["sentinel-destination.schema.json", "sentinel-asim-routes.generated.json",
           "all_fields.json", "all_fields.transform.kql"]


def test_regenerates_committed_outputs_byte_identical():
    got = sentinel.expected_files(REPO / "templates" / "azure" / "_modules" / "sentinel")
    assert sorted(got) == sorted(OUTPUTS)
    for name in OUTPUTS:
        assert got[name] == (BASELINE / name).read_text(encoding="utf-8"), name


def test_fixture_outputs_match_the_old_scripts():
    got = sentinel.expected_files(FIX)
    for name in OUTPUTS:
        assert got[name] == (FIX / name).read_text(encoding="utf-8"), name


def test_schema_derivation_rules():
    schema = json.loads(sentinel.expected_files(FIX)["sentinel-destination.schema.json"])
    cols = {c["name"]: c["type"] for c in schema["tableColumns"]}
    assert cols["TimeGenerated"] == "datetime"
    assert cols["action"] == "string" and cols["severity_score"] == "real"
    assert cols["cloud"] == "dynamic" and cols["ext"] == "dynamic"      # nested paths collapse to the root
    assert "cloud_account_id" not in cols
    assert "acs_type" in cols and "id" not in cols and "type" not in cols  # reserved keys renamed
    assert schema["transformKql"].startswith("source\n| extend TimeGenerated = case(")
    assert "project-away ['id'], ['type']" in schema["transformKql"]
    assert sentinel.expected_files(FIX)["all_fields.transform.kql"] == sentinel.TIME_KQL


def test_one_route_per_kql_sorted_by_stem():
    doc = json.loads(sentinel.expected_files(FIX)["sentinel-asim-routes.generated.json"])
    assert [r["name"] for r in doc["routes"]] == ["Authentication", "Dns"]
    assert [r["source"] for r in doc["routes"]] == ["Authentication.kql", "Dns.kql"]
    assert doc["routes"][1]["outputStream"] == "Microsoft-ASimDnsActivityLogs"
    assert not doc["routes"][1]["transformKql"].startswith("//")


def _mod(tmp_path) -> Path:
    d = tmp_path / "mod"
    shutil.copytree(FIX, d)
    return d


def test_unsupported_kql_function_is_refused(tmp_path):
    d = _mod(tmp_path)
    (d / "asim" / "Dns.kql").write_text("// ASIM schema: Dns\n// outputStream: Microsoft-ASimDnsActivityLogs\n"
                                        "source\n| extend a = bag_pack('k', 1)\n")
    with pytest.raises(ValueError, match="not supported in Azure Monitor"):
        sentinel.expected_files(d)


def test_kql_without_headers_or_source_is_refused(tmp_path):
    d = _mod(tmp_path)
    (d / "asim" / "Dns.kql").write_text("source\n| where true\n")
    with pytest.raises(ValueError, match="ASIM schema"):
        sentinel.expected_files(d)
    (d / "asim" / "Dns.kql").write_text("// ASIM schema: Dns\n// outputStream: Microsoft-ASimDnsActivityLogs\nfoo\n")
    with pytest.raises(ValueError, match="start from `source`"):
        sentinel.expected_files(d)


def _sentinel_repo(tmp_path) -> Path:
    root = tmp_path / "templates"
    (root / "azure" / "_modules").mkdir(parents=True)
    shutil.copytree(FIX, root / "azure" / "_modules" / "sentinel")
    return root


def test_generate_writes_and_checks_the_sentinel_outputs(tmp_path):
    root = _sentinel_repo(tmp_path)
    # the fixture carries the outputs; remove them to start from a clean module
    for n in OUTPUTS:
        (root / "azure" / "_modules" / "sentinel" / n).unlink()
    stale = generate.run(root, check=True)
    assert sorted(stale) == sorted(f"templates/azure/_modules/sentinel/{n}" for n in OUTPUTS)
    generate.run(root, check=False)
    assert generate.run(root, check=True) == []
    out = root / "azure" / "_modules" / "sentinel" / "all_fields.json"
    out.write_text(out.read_text() + " ")
    assert generate.run(root, check=True) == ["templates/azure/_modules/sentinel/all_fields.json"]


def _asim_template(tree, values):
    folder = tree / "azure" / "azure-source-fixture-hub"
    form = json.loads((folder / "createUiDefinition.json").read_text())
    form["parameters"]["basics"].append({"name": "asimSchemas", "type": "Microsoft.Common.DropDown",
                                         "constraints": {"allowedValues": [{"label": v, "value": v} for v in values]}})
    (folder / "createUiDefinition.json").write_text(json.dumps(form))
    shutil.copytree(FIX, tree / "azure" / "_modules" / "sentinel")
    return load_template(folder), json.loads((folder / "azuredeploy.json").read_text())


def test_form_asim_list_must_match_the_kql_stems(tree):
    t, arm = _asim_template(tree, ["Authentication", "Dns"])
    assert params.check(t, arm=arm) == []


def test_form_offering_a_missing_stem_and_omitting_a_present_one(tree):
    t, arm = _asim_template(tree, ["Authentication", "Bogus"])
    out = params.check(t, arm=arm)
    assert any("asimSchemas offers Bogus, which has no _modules/sentinel/asim/Bogus.kql" in p for p in out)
    assert any("Dns" in p and "asimSchemas" in p and "does not offer" in p for p in out)
