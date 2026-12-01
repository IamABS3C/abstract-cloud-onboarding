"""The solution's own content reads every table a lane family's rule writes, so a source routed to a family rule is neither
invisible nor reported as stopped. Derived from the lane catalog, so a lane added later fails here until the content reads
its table. The behaviour against real lab rows is in tools/sentinel-solution/lab/evidence (190-195)."""
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
SOL = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"
CONTENT = SOL / "content"
CATALOG = json.loads((CONTENT / "native-vendors.json").read_text())["vendors"] + \
    json.loads((CONTENT / "native-lanes.generated.json").read_text())["lanes"]
FAMILY_LANES = [l for l in CATALOG if l.get("family", "main") != "main"]
PARSER = (CONTENT / "parsers" / "ASim_AbstractEvent.kql").read_text()
ROWS = (CONTENT / "rules" / "_abstract-rows.kql").read_text()
BUILT = json.loads((CONTENT / "content.json").read_text())["variables"]
sys.path.insert(0, str(REPO / "tools" / "sentinel-solution" / "content" / "workbooks"))
sys.path.insert(0, str(REPO / "tools" / "sentinel-solution" / "form"))
import hub  # noqa: E402
import build_forms  # noqa: E402


def table(lane):
    return lane["outputStream"].split("-", 1)[1]


def gate(lane):
    """How the content recognises the lane in its list: its own name, or the shared prefix of a multi-dataflow option."""
    return lane["name"] if lane["option"] == lane["name"] else f"{lane['option']}-"


def test_every_family_lane_table_is_read_by_the_parser_the_health_rules_and_the_connector():
    for lane in FAMILY_LANES:
        for name, text in (("parser", PARSER), ("AbstractRows", ROWS), ("connector", BUILT["connectorBase"])):
            assert table(lane) in text, f"{name} does not read {table(lane)} ({lane['name']})"
            # The connector tile reads every Abstract-marked row of CommonSecurityLog and Syslog (CollectorHostName
            # 'Abstract') whatever the lane list says; every other table is gated on the deployment's lanes.
            if not (name == "connector" and table(lane) in ("CommonSecurityLog", "Syslog")):
                assert gate(lane) in text, f"{name} never checks the lane list for {lane['name']}"


def test_every_family_lane_table_is_an_abstract_table_in_the_hub_workbook():
    for lane in FAMILY_LANES:
        assert table(lane) in hub.ABSTRACT_TABLES, lane["name"]
        assert table(lane) in hub.USAGE_ROWS or table(lane).startswith("ASim"), lane["name"]


def test_rules_stay_within_sentinels_query_limit_with_every_lane_on():
    every = json.dumps([l["name"] for l in CATALOG])
    for name in ("ruleHighOrCritical", "ruleAuthFailures", "ruleFinding", "ruleDataStopped", "ruleNewSource",
                 "ruleIngestionErrors", "huntTableOnly"):
        assert len(BUILT[name].replace("__ABSTRACT_NATIVE_VENDORS__", every)) <= 10000, name


def test_data_stopped_does_not_report_a_source_that_moved_to_another_table():
    stopped = BUILT["ruleDataStopped"]
    assert "join kind=leftanti stillArriving on V, P" in stopped
    assert "by V = tolower(Vendor), P = tolower(Product)" in BUILT["ruleNewSource"]


def test_ingestion_errors_reads_every_rule_on_the_abstract_stream():
    """Every family rule takes the same stream as the main rule, and the rule filters on the stream, not on a rule name."""
    q = BUILT["ruleIngestionErrors"]
    assert re.search(r"InputStreamId\s+contains\s+\"Abstract\"", q)
    assert "abstract-dcr" not in q and "_ResourceId" in q
    family_bicep = (SOL / "family-dcr.bicep").read_text()
    assert "var streamName = 'Custom-AbstractEventLogs_CL'" in family_bicep and "category: 'LogErrors'" in family_bicep


def test_content_only_form_finds_each_lane_on_the_lab_family_rules():
    """The form tells lanes that share a table on a family rule apart by literals (build_forms.family_markers). Checked
    against the six family rules the lab stored (evidence 154), read back from Azure after the 11-29 deploy."""
    order = json.loads((CONTENT / "lane-precedence.json").read_text())["order"]
    marks = build_forms.family_markers(CATALOG, order)
    evidence = REPO / "tools" / "sentinel-solution" / "lab" / "evidence"
    for family in ("csl", "syslog", "windows", "cloud", "endpoint", "saas"):
        rule = json.loads((evidence / f"154-dcr-{family}.json").read_text())
        flows = rule.get("dataFlows") or rule["properties"]["dataFlows"]
        assert flows
        for flow in flows:
            t = flow["transformKql"].lower()
            hits = []
            for lane in FAMILY_LANES:
                if lane["family"] != family or lane["outputStream"] != flow["outputStream"]:
                    continue
                mine, later = marks.get(lane["name"], ("", []))
                if (mine and mine not in t) or any(m in t for m in later):
                    continue
                hits.append(lane["name"])
            assert len(hits) == 1, (family, flow["outputStream"], hits)
