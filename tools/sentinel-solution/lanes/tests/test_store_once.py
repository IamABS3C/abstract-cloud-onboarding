"""Store each event once (excludeAsimFromAbstractTable) for vendor lanes, with or without an ASIM route.

With it on, the main rule's catch-all keeps out of AbstractEventLogs_CL every event an ASIM route or a main-rule vendor lane
stores; the lane part needs excludeNativeVendorsFromAsim (on by default). Before, the lane part hung off the ASIM routes, so
a deployment with vendor lanes and no ASIM route stored every lane event twice (measured in the lab with csl-cef).

Every case is read from the compiled template (azuredeploy.json) through tools/templates/armeval.py, which reproduces the
lab's stored rule (test_families.test_evaluator_reproduces_the_lab_rule), and the model (dcr_model.py) must agree.
"""
import hashlib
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
CATALOG, ORDER, ROUTES, SCHEMA = dcr_model.load()
CATCH_ALL = "Custom-AbstractEventLogs_CL"
# The markers the portal form reads store-once from (form/build_forms.py d_once): the ASIM drop, or _lane as the last term
# of the catch-all's drop clause.
ASIM_MARKER = "where not((_sel_"
LANE_MARKERS = ("| where not(_lane)", " or _lane)")
# Lanes that can run on the main rule; a familyOnly lane runs only on its family's rule, which has no catch-all.
MAIN_CAPABLE = sorted({l["option"] for l in CATALOG if not l.get("familyOnly")})
FAMILY_ONLY = sorted({l["option"] for l in CATALOG if l.get("familyOnly")})


def rules(params):
    return armeval.data_collection_rules(TEMPLATE, dict({"deployContent": False}, **params))


def catch_all(params):
    flows = rules(params)["abstract-dcr"]["dataFlows"]
    got = [f for f in flows if f["outputStream"] == CATCH_ALL]
    assert len(got) == 1, params
    return got[0]["transformKql"]


def variable(params, name):
    scope = armeval.Scope(TEMPLATE, dict({"deployContent": False}, **params), armeval.Context(), "main")
    return scope.value(f"[variables('{name}')]")


def model_main(params):
    return dcr_model.rules(params, CATALOG, ORDER, ROUTES, SCHEMA)["abstract-dcr"]


def selection(option):
    """The selectKql text of every dataflow an option turns on."""
    return [l["selectKql"] for l in CATALOG if l["option"] == option]


# (a) ASIM off, csl-cef, store-once on: the catch-all drops the lane's events.
def test_asim_off_csl_cef_store_once_drops_the_lane():
    params = {"enableAsim": False, "nativeVendors": ["csl-cef"], "excludeAsimFromAbstractTable": True}
    kql = catch_all(params)
    (sel,) = selection("csl-cef")
    assert kql.startswith(f"source\n| extend _lane = (({sel}))\n| where not(_lane)\n| project-away _lane\n"), kql[:600]
    assert ASIM_MARKER not in kql
    flows = rules(params)["abstract-dcr"]["dataFlows"]
    assert [f["outputStream"] for f in flows] == [CATCH_ALL, "Microsoft-CommonSecurityLog"]
    assert [(f["outputStream"], f["transformKql"]) for f in flows] == \
        [(f["outputStream"], f["transformKql"]) for f in model_main(params)]
    # the parser and the rules read CommonSecurityLog, because the event is stored only there
    assert variable(params, "parserNativeVendors") == ["csl-cef"]
    assert variable(params, "parserReadsAsim") is False


# (b) ASIM off, store-once off: the catch-all is the plain schema transformation, as before.
@pytest.mark.parametrize("vendors", [["csl-cef"], MAIN_CAPABLE])
def test_asim_off_store_once_off_is_unchanged(vendors):
    params = {"enableAsim": False, "nativeVendors": vendors, "excludeAsimFromAbstractTable": False}
    assert catch_all(params) == SCHEMA["transformKql"]
    assert variable(params, "parserNativeVendors") == []


def test_store_once_needs_the_lane_exclusion():
    """excludeNativeVendorsFromAsim off: the lanes are not kept out, so the catch-all keeps them, as before."""
    params = {"nativeVendors": ["csl-cef"], "excludeAsimFromAbstractTable": True, "excludeNativeVendorsFromAsim": False}
    assert catch_all(params) == SCHEMA["transformKql"]
    assert variable(params, "parserNativeVendors") == []


# (c) ASIM on, store-once on: byte for byte what the J0 template made (fixture recorded from the older template).
def test_asim_on_store_once_on_is_byte_identical():
    fixture = json.loads(FIXTURE.read_text())
    cases = [c for c in fixture["cases"] if c["params"].get("enableAsim") and c["params"].get("excludeAsimFromAbstractTable")]
    assert {c["name"] for c in cases} >= {"lab", "every-lane-store-once-lake"}
    for case in cases:
        got = rules(case["params"])["abstract-dcr"]["dataFlows"]
        assert [{"outputStream": f["outputStream"], "chars": len(f["transformKql"]),
                 "sha256": hashlib.sha256(f["transformKql"].encode()).hexdigest()} for f in got] == \
            case["dataflows"], case["name"]


# (d) every catalog lane option, one at a time, ASIM off: the catch-all excludes it.
@pytest.mark.parametrize("option", MAIN_CAPABLE)
def test_every_main_lane_is_kept_out_without_asim(option):
    params = {"enableAsim": False, "nativeVendors": [option], "excludeAsimFromAbstractTable": True}
    kql = catch_all(params)
    head, _, _ = kql.partition("\n| project-away _lane\n")
    assert "| where not(_lane)" in head, option
    lane_line = head.split("\n")[1]
    assert lane_line.startswith("| extend _lane = ")
    for sel in selection(option):
        assert f"({sel})" in lane_line, (option, sel)
    assert [(f["outputStream"], f["transformKql"]) for f in rules(params)["abstract-dcr"]["dataFlows"]] == \
        [(f["outputStream"], f["transformKql"]) for f in model_main(params)]
    assert set(variable(params, "parserNativeVendors")) == {l["name"] for l in CATALOG if l["option"] == option}


@pytest.mark.parametrize("option", FAMILY_ONLY)
def test_family_only_lanes_need_no_catch_all_change(option):
    """A familyOnly lane runs on its family's rule, which has no catch-all: the main rule's catch-all is untouched, and the
    parser reads the lane's tables whatever store-once says."""
    family = next(l["family"] for l in CATALOG if l["option"] == option)
    for once in (True, False):
        params = {"enableAsim": False, "nativeVendors": [option], "laneFamilies": [family], "excludeAsimFromAbstractTable": once}
        assert catch_all(params) == SCHEMA["transformKql"]
        assert set(variable(params, "parserNativeVendors")) == {l["name"] for l in CATALOG if l["option"] == option}


def test_lake_and_lanes_without_asim():
    on = {"nativeVendors": ["okta", "csl-cef"], "lakeTableName": "AbstractLake_CL", "lakeCategories": ["network"],
          "excludeAsimFromAbstractTable": True}
    assert "| where not(_lake or _lane)\n" in catch_all(on)
    off = dict(on, excludeAsimFromAbstractTable=False)
    assert "| where not(_lake)\n" in catch_all(off)


@pytest.mark.parametrize("asim", [False, True])
@pytest.mark.parametrize("lake", [False, True])
@pytest.mark.parametrize("vendors", [[], ["csl-cef"], ["okta", "syslog", "asim-alert"]])
def test_form_markers_follow_store_once(asim, lake, vendors):
    """The portal form's existing-data-plane derivation (d_once) reads store-once from the catch-all's text: a marker is
    there exactly when store-once is on and the catch-all drops something for it."""
    for once in (True, False):
        params = {"enableAsim": asim, "nativeVendors": vendors, "excludeAsimFromAbstractTable": once,
                  "lakeTableName": "AbstractLake_CL" if lake else "", "lakeCategories": ["network"] if lake else []}
        kql = catch_all(params)
        derived = (asim and ASIM_MARKER in kql) or any(m in kql for m in LANE_MARKERS)
        assert derived == (once and (asim or bool(vendors))), params


def test_worst_cases_still_fit():
    """The 15,360-character and 20-dataflow worst cases still pass, and store-once with no ASIM route stays inside them."""
    assert dcr_model.problems(CATALOG, ORDER, ROUTES, SCHEMA) == []
    lanes = [l for l in dcr_model.ordered(CATALOG, ORDER) if not l.get("familyOnly")]
    flows = dcr_model.main_rule(SCHEMA, ROUTES, lanes, False, ["*"], True, "AbstractLake_CL", ["network", "dns", "process"],
                                True, "d" * dcr_model.OKTA_DOMAIN_MAX, True)
    assert len(flows) <= dcr_model.FLOWS
    assert all(len(f["transformKql"]) <= dcr_model.LIMIT for f in flows), [len(f["transformKql"]) for f in flows]
    worst = dcr_model.worst_cases(CATALOG, ORDER, ROUTES, SCHEMA)[dcr_model.MAIN]
    assert len(flows[0]["transformKql"]) <= max(n for n, _ in worst[1])
