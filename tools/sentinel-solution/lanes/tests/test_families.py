"""Lane families: one Data Collection Rule per family, computed from the compiled solution template (azuredeploy.json) by
tools/templates/armeval.py, which reproduces the lab's stored rule exactly (test_evaluator_reproduces_the_lab_rule).

  python tests/test_families.py --record <old azuredeploy.json>   rewrite fixtures/main-dcr-j0.json from an older template
"""
import hashlib
import itertools
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE / "scripts"))
from tools.templates import armeval  # noqa: E402
import dcr_model  # noqa: E402

SOLUTION = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"
TEMPLATE = json.loads((SOLUTION / "azuredeploy.json").read_text())
FIXTURE = HERE / "tests" / "fixtures" / "main-dcr-j0.json"
LAB_RULE = HERE.parent / "lab" / "evidence" / "96-dcr-after-j0.json"
CATALOG, ORDER, ROUTES, SCHEMA = dcr_model.load()
NO_CONTENT = {"deployContent": False}


def rules(params):
    return armeval.data_collection_rules(TEMPLATE, dict(NO_CONTENT, **params))


def digest(flows):
    return [{"outputStream": f["outputStream"], "chars": len(f["transformKql"]),
             "sha256": hashlib.sha256(f["transformKql"].encode()).hexdigest()} for f in flows]


def test_evaluator_reproduces_the_lab_rule():
    """Calibration: the lab parameters through the compiled template give the 19 dataflows Azure stored, string for string."""
    live = json.loads(LAB_RULE.read_text())["dataFlows"]
    lab = {k: v["value"] for k, v in json.loads((HERE.parent / "lab" / "lab-merged.parameters.json").read_text())["parameters"].items()}
    mine = rules(lab)["abstract-dcr"]["dataFlows"]
    assert [(f["outputStream"], f["transformKql"], f["streams"], f["destinations"]) for f in mine] == \
        [(f["outputStream"], f["transformKql"], f["streams"], f["destinations"]) for f in live]


def test_no_family_keeps_the_main_rule_byte_for_byte():
    """A deployment that lists no laneFamilies gets exactly the main rule the J0 template made, and no other rule."""
    fixture = json.loads(FIXTURE.read_text())
    assert fixture["cases"], "no cases"
    live = digest(json.loads(LAB_RULE.read_text())["dataFlows"])
    for case in fixture["cases"]:
        got = rules(case["params"])
        assert list(got) == ["abstract-dcr"], (case["name"], list(got))
        assert digest(got["abstract-dcr"]["dataFlows"]) == case["dataflows"], case["name"]
        if case["name"] == "lab":
            assert case["dataflows"] == live


def _legacy():
    return [l["option"] for l in CATALOG if not l.get("familyOnly")]


def test_a_family_moves_its_lanes_to_its_own_rule():
    families = sorted({l["family"] for l in CATALOG if l["family"] != "main" and not l.get("familyOnly")})
    params = {"enableAsim": True, "excludeAsimFromAbstractTable": True, "lakeTableName": "AbstractLake_CL",
              "lakeCategories": ["network"], "nativeVendors": sorted(set(_legacy())), "laneFamilies": families}
    got = rules(params)
    assert sorted(got) == sorted(["abstract-dcr"] + [f"abstract-dcr-{f}" for f in families])
    main = [f["outputStream"] for f in got["abstract-dcr"]["dataFlows"]]
    # the main rule keeps the catch-all, the 8 ASIM routes, the lake and the main-family lanes only
    assert main[:10] == ["Custom-AbstractEventLogs_CL"] + [r["outputStream"] for r in ROUTES] + ["Custom-AbstractLake_CL"]
    assert set(main[10:]) == {l["outputStream"] for l in CATALOG if l["family"] == "main"}
    for family in families:
        flows = got[f"abstract-dcr-{family}"]["dataFlows"]
        assert [f["outputStream"] for f in flows] == [l["outputStream"] for l in dcr_model.ordered(CATALOG, ORDER)
                                                     if l["family"] == family and l["option"] in params["nativeVendors"]]
        assert all(f["streams"] == ["Custom-AbstractEventLogs_CL"] for f in flows)


def test_family_rule_shape():
    """Same endpoint, same stream declaration as the main rule, one destination, the family tag."""
    res = armeval.deploy(TEMPLATE, dict(NO_CONTENT, nativeVendors=["aws-cloudtrail", "okta"], laneFamilies=["cloud", "saas"], principalId="app"))
    dcrs = {r.name: r for r in res if r.type == "Microsoft.Insights/dataCollectionRules"}
    main, cloud = dcrs["abstract-dcr"].properties, dcrs["abstract-dcr-cloud"].properties
    assert cloud["dataCollectionEndpointId"] == main["dataCollectionEndpointId"]
    assert cloud["streamDeclarations"] == main["streamDeclarations"]
    assert cloud["destinations"]["logAnalytics"][0]["workspaceResourceId"] == main["destinations"]["logAnalytics"][0]["workspaceResourceId"]
    kinds = [(r.path.rsplit("/", 1)[-1], r.type) for r in res]
    for family in ("cloud", "saas"):
        mod = f"abstract-sentinel-dcr-{family}"
        assert (mod, "Microsoft.Insights/diagnosticSettings") in kinds        # its own DCRLogErrors setting
        assert (mod, "Microsoft.Authorization/roleAssignments") in kinds      # Monitoring Metrics Publisher for the app
    saas = [r for r in res if r.path.endswith("abstract-sentinel-dcr-saas") and r.type == "Microsoft.OperationalInsights/workspaces/tables"]
    assert [r.name.rsplit("/", 1)[-1] for r in saas] == ["OktaV2_CL"]                           # the family rule creates its vendor table


def test_model_matches_the_template():
    """dcr_model.py (what gen_lanes.py checks the limits with) computes what the compiled template computes."""
    legacy = sorted(set(_legacy()))
    fams = sorted({l["family"] for l in CATALOG if l["family"] != "main"})
    n = 0
    for asim, lake, vendors, families in itertools.product([True, False], [True, False], [legacy, ["okta", "syslog"], []],
                                                           [[], fams, ["csl", "cloud"]]):
        allowed = [v for v in vendors]
        allowed += [l["option"] for l in CATALOG if l.get("familyOnly") and l["family"] in families]
        params = {"enableAsim": asim, "excludeAsimFromAbstractTable": asim, "lakeTableName": "AbstractLake_CL" if lake else "",
                  "lakeCategories": ["network", "dns"] if lake else [], "nativeVendors": sorted(set(allowed)), "laneFamilies": families,
                  "oktaDomain": "example.okta.com"}
        got = {k: [(f["outputStream"], f["transformKql"]) for f in v["dataFlows"]] for k, v in rules(params).items()}
        want = {k: [(f["outputStream"], f["transformKql"]) for f in v] for k, v in dcr_model.rules(params, CATALOG, ORDER, ROUTES, SCHEMA).items()}
        assert got == want, params
        n += 1
    assert n == 36


def test_template_refuses_what_azure_would():
    familyonly = [l for l in CATALOG if l.get("familyOnly")]
    if familyonly:
        with pytest.raises(armeval.Fail, match="laneFamilies"):
            rules({"nativeVendors": [familyonly[0]["option"]]})
    with pytest.raises(armeval.Fail, match="laneFamilies has unsupported values"):
        rules({"nativeVendors": ["okta"], "laneFamilies": ["main"]})


def test_generator_fails_the_build_over_a_limit():
    """dcr_model.problems is what gen_lanes.py exits 1 on: 21 lanes in one family, or one transformation over 15,360."""
    lane = next(l for l in CATALOG if l["name"] == "aws-cloudtrail")
    many = [dict(lane, name=f"x{i}", option=f"x{i}", familyOnly=True) for i in range(21)]
    found = dcr_model.problems(CATALOG + many, ORDER + [l["name"] for l in many], ROUTES, SCHEMA)
    cloud = sum(1 for l in CATALOG if l["family"] == "cloud") + 21
    assert any(f"cloud rule: {cloud} dataflows" in p for p in found), found
    huge = dict(lane, name="huge", option="huge", family="saas", familyOnly=True, transformKql="source\n| where " + lane["selectKql"] + "\n" + "x" * 15400)
    found = dcr_model.problems(CATALOG + [huge], ORDER + ["huge"], ROUTES, SCHEMA)
    assert any("characters after precedence splicing" in p for p in found), found
    assert dcr_model.problems(CATALOG, ORDER, ROUTES, SCHEMA) == []
    # gen_lanes.main() exits 1 on whatever limit_problems returns; call it directly, so the test needs no network.
    import gen_lanes
    lanes = json.loads((SOLUTION / "content" / "native-lanes.generated.json").read_text())["lanes"]
    assert gen_lanes.limit_problems(lanes) == []
    assert gen_lanes.limit_problems(lanes + [dict(lane, name="unlisted", option="unlisted")]) == \
        ["lanes missing from content/lane-precedence.json: ['unlisted']"]


def record(old_template_path):
    """Rewrite the fixture from an older compiled template (see the module docstring)."""
    fixture = json.loads(FIXTURE.read_text())
    old = json.loads(Path(old_template_path).read_text())
    for case in fixture["cases"]:
        case["dataflows"] = digest(armeval.data_collection_rules(old, dict(NO_CONTENT, **case["params"]))["abstract-dcr"]["dataFlows"])
    FIXTURE.write_text(json.dumps(fixture, indent=1) + "\n")


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--record":
    record(sys.argv[2])
