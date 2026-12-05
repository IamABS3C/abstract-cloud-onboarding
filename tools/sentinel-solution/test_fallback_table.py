"""The fallback table choice (fallbackTable: whenNeeded, always, off) of the universal Sentinel template, evaluated with
tools/templates/armeval.py.

  1. Backward compatibility: with fallbackTable left empty, every Data Collection Rule the template deploys is exactly
     what the template before the choice deployed (fixtures/fallback-backcompat.json, recorded from the round 5
     azuredeploy.json over a matrix of the parameters that shape the dataflows).
  2. whenNeeded: each event has one home. The main rule's fallback dataflow drops what the ASIM routes and the main-rule
     vendor tables take, whatever excludeNativeVendorsFromAsim says; a family rule gets one fallback dataflow for what none
     of its vendor tables takes.
  3. always: the main rule's fallback dataflow keeps every event; a family rule copies every event too.
  4. off: no dataflow writes AbstractEventLogs_CL on any rule (crowdstrike-fdr-other is left out), the table is still
     created, and a main rule left with no dataflow is refused with words.

  python tools/sentinel-solution/test_fallback_table.py --record <round 5 azuredeploy.json>   rewrite the fixture
"""
import hashlib
import itertools
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
from tools.templates import armeval  # noqa: E402

SOLUTION = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"
TEMPLATE = json.loads((SOLUTION / "azuredeploy.json").read_text())
FIXTURE = HERE / "fixtures" / "fallback-backcompat.json"
FALLBACK = "Custom-AbstractEventLogs_CL"
BASE = {"deployContent": False, "createWorkspace": False, "workspaceName": "ws"}


def matrix():
    """The parameter sets that shape the dataflows, each without fallbackTable (what an old parameters file sends)."""
    out = {}
    for ex, asim, vend, fam, key, excl, lake in itertools.product(
            [False, True], [False, True], [[], ["okta"], ["okta", "crowdstrike-fdr", "aws-cloudtrail", "asim-alert"]],
            [[], ["endpoint", "cloud"]], [False, True], [True, False], [False, True]):
        p = dict(BASE, excludeAsimFromAbstractTable=ex, enableAsim=asim, nativeVendors=vend, laneFamilies=fam,
                 matchLaneKey=key, excludeNativeVendorsFromAsim=excl)
        if lake:
            p.update(lakeTableName="AbstractLake_CL", lakeCategories=["network"])
        out[hashlib.sha256(json.dumps(p, sort_keys=True).encode()).hexdigest()[:16]] = p
    return out


def rules(template, params):
    """{rule name: [(outputStream, transformKql), ...]}, or the template's own refusal."""
    try:
        return {n: [(f["outputStream"], f["transformKql"]) for f in v["dataFlows"]]
                for n, v in armeval.data_collection_rules(template, params).items()}
    except armeval.Fail as e:
        return f"fail: {e}"


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def record(old_path):
    old = json.loads(Path(old_path).read_text())
    doc = {"what": "Data Collection Rules of the round 5 azuredeploy.json (before fallbackTable), per parameter set; "
                   "recorded by test_fallback_table.py --record",
           "cases": {k: {"params": p, "rules": digest(rules(old, p))} for k, p in matrix().items()}}
    FIXTURE.write_text(json.dumps(doc, indent=1) + "\n")
    print(f"wrote {FIXTURE} ({len(doc['cases'])} cases)")


# ------------------------------------------------------------------------------------------- 1. backward compatibility
def test_no_value_deploys_exactly_what_the_template_did_before():
    cases = json.loads(FIXTURE.read_text())["cases"]
    assert len(cases) == len(matrix()) == 192
    changed = [k for k, c in cases.items() if digest(rules(TEMPLATE, c["params"])) != c["rules"]]
    assert not changed, f"{len(changed)} of {len(cases)} parameter sets changed: {[cases[k]['params'] for k in changed[:3]]}"


def test_the_empty_value_follows_store_once():
    for ex, mode in ((False, "always"), (True, "whenNeeded")):
        p = dict(BASE, excludeAsimFromAbstractTable=ex, enableAsim=True, nativeVendors=["okta"])
        assert rules(TEMPLATE, p)["abstract-dcr"] == rules(TEMPLATE, dict(p, fallbackTable=mode))["abstract-dcr"], mode


# ------------------------------------------------------------------------------------------- 2-4. the three choices
SEL = dict(BASE, nativeVendors=["okta", "crowdstrike-fdr"], laneFamilies=["endpoint"], enableAsim=True, asimSchemas=["Authentication"])


def fallback_flows(r, rule):
    return [k for s, k in r[rule] if s == FALLBACK]


@pytest.mark.parametrize("excl", [True, False])
def test_when_needed_keeps_mapped_events_out(excl):
    r = rules(TEMPLATE, dict(SEL, fallbackTable="whenNeeded", excludeNativeVendorsFromAsim=excl))
    (main,) = fallback_flows(r, "abstract-dcr")
    assert "_sel_Authentication" in main and "parse_json(tostring(event.original)).eventType" in main   # ASIM and Okta out
    assert ("| where not((_sel_Authentication) or _lane)" in main) if excl else ("| where not((_sel_Authentication) or _fb)" in main)
    (fam,) = fallback_flows(r, "abstract-dcr-endpoint")
    assert fam.startswith("source\n| where not((") and "'falcon data replicator'" in fam
    assert len(r["abstract-dcr-endpoint"]) == 9   # eight ASim tables and the fallback dataflow; crowdstrike-fdr-other left out


def test_always_keeps_every_event():
    r = rules(TEMPLATE, dict(SEL, fallbackTable="always"))
    acs = json.loads((REPO / "templates/azure/_modules/sentinel/sentinel-destination.schema.json").read_text())["transformKql"]
    assert fallback_flows(r, "abstract-dcr") == [acs]
    assert fallback_flows(r, "abstract-dcr-endpoint") == [acs]


def test_off_writes_nothing_to_the_fallback_table():
    r = rules(TEMPLATE, dict(SEL, fallbackTable="off"))
    assert not fallback_flows(r, "abstract-dcr") and not fallback_flows(r, "abstract-dcr-endpoint")
    assert {s for s, _ in r["abstract-dcr"]} == {"Microsoft-ASimAuthenticationEventLogs", "Custom-OktaV2_CL"}
    tables = armeval.deploy(TEMPLATE, dict(SEL, fallbackTable="off"),
                            want=lambda x: x.type == "Microsoft.OperationalInsights/workspaces/tables")
    assert "AbstractEventLogs_CL" in {t.name.split("/")[-1] for t in tables}   # created, so the content's queries compile


def test_off_with_nothing_else_is_refused_in_words():
    got = rules(TEMPLATE, dict(BASE, fallbackTable="off"))
    assert isinstance(got, str) and "no dataflow, so nothing would be stored" in got
    got = rules(TEMPLATE, dict(BASE, fallbackTable="off", lakeTableName="AbstractLake_CL", lakeCategories=["network"]))
    assert not isinstance(got, str) and [s for s, _ in got["abstract-dcr"]] == ["Custom-AbstractLake_CL"]


@pytest.mark.parametrize("mode", ["whenNeeded", "always", "off"])
def test_every_rule_stays_inside_azure_limits(mode):
    params = dict(BASE, fallbackTable=mode, enableAsim=True, matchLaneKey=True,
                  nativeVendors=[v["option"] for v in json.loads((SOLUTION / "content/native-lanes.generated.json").read_text())["lanes"]
                                 if v.get("familyOnly")] + ["okta"],
                  laneFamilies=["csl", "syslog", "windows", "cloud", "endpoint", "saas"], oktaDomain="example.okta.com")
    for name, flows in rules(TEMPLATE, params).items():
        assert len(flows) <= 20, name
        assert all(len(k) <= 15360 for _, k in flows), (name, max(len(k) for _, k in flows))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--record":
        record(sys.argv[2])
    else:
        print(__doc__)


@pytest.mark.parametrize("mode,family_read", [("", True), ("whenNeeded", True), ("off", True), ("always", False)])
def test_the_parser_counts_a_family_event_once(mode, family_read):
    """Review finding 1: with always, the family rule copies every event to the fallback table, so the parser must not
    also read the family tables; in every other mode the family table is the one copy and the parser reads it."""
    p = dict(SEL, fallbackTable=mode)
    s = armeval.Scope(TEMPLATE, p, armeval.Context(), "main")
    vendors = s.value("[variables('parserNativeVendors')]")
    assert any(v.startswith("crowdstrike-fdr") for v in vendors) is family_read, vendors
    if mode == "always":
        assert fallback_flows(rules(TEMPLATE, p), "abstract-dcr-endpoint")   # the events are in the fallback table
