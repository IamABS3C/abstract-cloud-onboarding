"""Source coverage: the Abstract integration match, the recognition table, rule attribution, and the lab output (evidence 451)."""
import copy
import json
import os
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
import compare  # noqa: E402
import source_coverage as sc  # noqa: E402

LAB = REPO / "tools" / "sentinel-solution" / "lab" / "evidence" / "451-assessment-with-source-coverage-lab-workspace" / "assessment.json"
A = json.loads(LAB.read_text())
C = A["source_coverage"]
INDEX = Path(os.environ.get("ABSTRACT_INTEGRATION_INDEX", Path.home() / "Documents/GitHub/Abstracts APIPhany/docs/INTEGRATION-INDEX.md"))


def line(table, vendor="", product="", tag=""):
    return sc.abstract_line(sc.match(table, vendor, product, tag))


# Pairs measured in the lab workspace (evidence 451), and what INTEGRATION-INDEX.md says about each.
HAS = [("CommonSecurityLog", "Cisco", "ASA", ""), ("CommonSecurityLog", "Palo Alto Networks", "PAN-OS", ""),
       ("CommonSecurityLog", "Check Point", "VPN-1 & FireWall-1", ""), ("CommonSecurityLog", "Check Point", "URL Filtering", ""),
       ("CommonSecurityLog", "Fortinet", "Fortigate", ""), ("CommonSecurityLog", "Trend Micro", "Deep Security Agent", ""),
       ("CommonSecurityLog", "Zscaler", "NSSWeblog", ""), ("CommonSecurityLog", "cisco", "asa", ""),
       ("OktaV2_CL", "", "", ""), ("CrowdStrikeHostsV2_CL", "", "", ""), ("CiscoUmbrellaDNS_CL", "", "", "")]
ON_REQUEST = [("CommonSecurityLog", "F5", "ASM", ""), ("CommonSecurityLog", "Infoblox", "NIOS", ""),
              ("CommonSecurityLog", "Palo Alto Networks", "Prisma Access", ""),   # the index names Strata, never Prisma Access
              ("CommonSecurityLog", "Cisco", "Firepower", ""),                     # no row for this product string yet
              ("CommonSecurityLog", "Example Vendor", "Widget", ""),
              ("Syslog", "", "", "sshd"), ("Syslog", "", "", "sudo"), ("Syslog", "", "", "named"), ("Syslog", "", "", "dhcpd"),
              ("Syslog", "", "", "Veeam_MP"), ("Syslog", "", "", ""), ("Widgets_CL", "", "", "")]


@pytest.mark.parametrize("pair", HAS)
def test_index_match_includes(pair):
    assert line(*pair) == sc.HAS


@pytest.mark.parametrize("pair", ON_REQUEST)
def test_index_match_excludes(pair):
    assert line(*pair) == sc.ON_REQUEST


def test_generic_collectors_and_unknown_names_never_count():
    row = dict(sc.match("CommonSecurityLog", "Cisco", "ASA"))
    for name in sc.DATA["abstract_index"]["generic_collectors"]:
        if name in sc.index_names():
            assert sc.abstract_line({**row, "abstract": name}) == sc.ON_REQUEST, name
    assert sc.abstract_line({**row, "abstract": "Cisco ASA Syslog (renamed)"}) == sc.ON_REQUEST
    assert sc.abstract_line(None) == sc.ON_REQUEST


def test_every_named_integration_is_in_the_index_snapshot():
    names = sc.index_names()
    assert len(names) > 100 and sc.DATA["abstract_index"]["retrieved"]
    for r in sc.DATA["sources"]:
        if r["abstract"]:
            assert r["abstract"] in names, r
            assert r["abstract"] not in sc.DATA["abstract_index"]["generic_collectors"], r


@pytest.mark.skipif(not INDEX.is_file(), reason="INTEGRATION-INDEX.md is not on this machine (CI): the committed snapshot is used")
def test_snapshot_is_the_current_index():
    import index_snapshot
    assert sorted(index_snapshot.parse_index(INDEX.read_text())) == sorted(sc.index_names())


def test_kql_map_carries_the_match_and_nothing_else():
    m = sc.kql_map()
    for r in sc.DATA["sources"]:
        name = sc.abstract_integration(r)
        if name:
            assert sc._k(name) in m, r
    for r in sc.DATA["sources"]:
        if r["abstract"] and not sc.abstract_integration(r):
            assert sc._k(r["abstract"]) not in m, r
    # Every shipped tile writes the line through the two constants, never its own wording.
    for q in (sc.per_source(), sc.cards()):
        assert sc.HAS in q and sc.ON_REQUEST in q


@pytest.mark.parametrize("query,source,want", [
    ("CommonSecurityLog | where DeviceVendor == 'Cisco' and DeviceProduct == 'ASA'", {"table": "CommonSecurityLog", "vendor": "Cisco", "product": "ASA"}, True),
    ("CommonSecurityLog | where DeviceVendor == 'Cisco' and DeviceProduct == 'ASA'", {"table": "CommonSecurityLog", "vendor": "F5", "product": "ASM"}, False),
    ("CommonSecurityLog | where DeviceVendor =~ 'Check Point'", {"table": "CommonSecurityLog", "vendor": "Check Point", "product": "URL Filtering"}, True),
    ("CommonSecurityLog | where DeviceVendor == 'Cisco' and DeviceProduct == 'ASA'", {"table": "CommonSecurityLog", "vendor": "Cisco", "product": "Umbrella"}, False),
    ("Syslog | where ProcessName == 'sshd'", {"table": "Syslog", "tags": ["sshd", "sudo"]}, True),
    ("Syslog | where ProcessName == 'sshd'", {"table": "Syslog", "tags": ["named"]}, False),
    ("SecurityEvent | where EventID == 4625", {"table": "CommonSecurityLog", "vendor": "Cisco", "product": "ASA"}, False),
    ("OktaV2_CL | where eventType_s == 'x'", {"table": "OktaV2_CL"}, True),
    ("OktaV2_CL | where eventType_s == 'x'", {"table": "CiscoUmbrellaDNS_CL"}, False),
])
def test_rule_attribution(query, source, want):
    assert sc.reads(query, source) is want


# ------------------------------------------------------------------------------------------------------ the lab output
def test_lab_found_the_measured_sources_and_matched_them():
    by = {s["source"]: s for s in C["sources"]}
    assert by["Cisco ASA"]["abstract"] == sc.HAS and by["Palo Alto Networks PAN-OS"]["abstract"] == sc.HAS
    assert by["F5 ASM"]["abstract"] == sc.ON_REQUEST and by["Infoblox NIOS"]["abstract"] == sc.ON_REQUEST
    assert by["Palo Alto Networks Prisma Access"]["abstract"] == sc.ON_REQUEST
    assert {s["abstract"] for s in C["sources"]} <= {sc.HAS, sc.ON_REQUEST}
    # ASA arrives with the action empty: a parse gap, never read as "allow only".
    assert by["Cisco ASA"]["unparsed_pct"]["value"] > 90
    gaps = {g["source"]: g["gap"] for g in C["collection_gaps"]["partial"]}
    assert gaps["Cisco ASA"].startswith("Event types unknown")
    assert gaps["Check Point URL Filtering"] == "Only allowed traffic arrives"
    assert [s["rank"] for s in C["sources"]] == list(range(1, len(C["sources"]) + 1))
    assert A["errors"] == {}


def test_lab_numbers_are_labelled_and_empty_results_carry_their_control():
    def walk(o):
        if isinstance(o, dict):
            if "value" in o and isinstance(o["value"], (int, float)) and not isinstance(o["value"], bool):
                assert o.get("label"), o
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(C)
    # The lab has no Heartbeat, DeviceInfo or sign-in data: the empty silent-host list is proven by its control, not assumed.
    assert C["collection_gaps"]["silent_hosts"] == [] and C["empty_controls"]["a-cov-silent"]["result"] == 0
    # Its one watchlist is a port list, which is configuration and not identity data: no "0 of N users match" is shown.
    assert C["empty_controls"]["a-cov-identity"]["result"] == 0
    assert all(s["identity_join"]["label"] == "No identity or asset data in this workspace" for s in C["sources"])


def _without_measured_names(cov):
    """The section with the tenant's own vendor, product, table and entity values removed: those are data, not text."""
    c = copy.deepcopy(cov)
    names = set()
    for s in c["sources"]:
        names.add(s["source"])
        for k in ("source", "table", "blast_radius", "parsers_in_workspace", "rules_reading_it", "hunting_reading_it"):
            s.pop(k, None)
        s["solution"].pop("name", None)
    for r in c["recommended_next_steps"]:
        r.pop("source")
    for g in c["collection_gaps"]["partial"]:
        g.pop("source"), g.pop("actions")
    return c, names


def test_section_names_no_vendor_outside_the_measured_values():
    sys.path.insert(0, str(REPO / "tools" / "sentinel-solution" / "content" / "workbooks" / "tests"))
    from test_suite import BANNED, OTHER_VENDORS
    c, names = _without_measured_names(C)
    text = json.dumps(c)
    page = re.sub(r"<[^>]+>", " ", "\n".join(compare.coverage_html(C, __import__("html").escape, lambda x: str(x.get("value")))))
    # Strip every measured value the page prints, then scan the prose left over.
    for s in C["sources"]:
        for v in (s["source"], s["table"], s["blast_radius"]["top_users"], s["blast_radius"]["top_hosts"], s["solution"].get("name") or "",
                  *s["parsers_in_workspace"]["value"]):
            if v:
                page = page.replace(__import__("html").escape(v), " ")
    for g in C["collection_gaps"]["partial"]:
        page = page.replace(__import__("html").escape(g["actions"]), " ")
    for blob in (text, page):
        for v in OTHER_VENDORS:
            assert not re.search(rf"\b{re.escape(v)}\b", blob), v
        for pat in BANNED:
            assert not re.search(pat, blob), pat
        assert not re.search(r"(?i)\bacme\b|k5ZkaL1zrx|IXu3wzoGTW|568ef2d8|rdkarswaom2d2", blob)
    for word in ("price", "turnaround", "USD"):
        assert word not in text and word not in page


def test_page_renders_the_cards():
    page = compare.page(A)
    assert "<h2>Source coverage</h2>" in page and page.count("class='card'") == len(C["sources"])
    for h in ("Parsed into these fields", "Joins your identity and asset data", "Detections and correlations this enables", "Blast radius"):
        assert page.count(h) >= len(C["sources"]), h


def test_classic_table_item_cites_both_conflicting_microsoft_sources_and_points_to_soc_optimization():
    sys.path.insert(0, str(REPO / "tools" / "sentinel-solution" / "content" / "workbooks"))
    import suite
    wb = json.dumps(suite.built()["assessment"])
    for s in sc.CLASSIC_SOURCES:
        assert s["url"] in wb and s["page_date"] in wb
    assert "learn.microsoft.com" in sc.CLASSIC_SOURCES[0]["url"] and "techcommunity.microsoft.com" in sc.CLASSIC_SOURCES[1]["url"]
    assert "conflict" in sc.CLASSIC_TEXT and "2026-09-14" in sc.CLASSIC_TEXT
    assert sc.SOC_OPTIMIZATION in wb
    entry = next(e for e in json.loads(suite.CATALOG.read_text())["entries"] if e["id"] == "a-cov-classic")
    assert entry["query"]["transformers"][0]["settings"]["tablePath"] == sc.CLASSIC_PATH


def test_gate_applies_an_equality_filter(monkeypatch):
    """The gate and the installer keep only the rows whose field equals the text; any other row is dropped."""
    sys.path.insert(0, str(REPO / "tools" / "sentinel-solution" / "content" / "workbooks"))
    import subprocess as sp
    import suite_gate
    body = {"value": [{"name": "A_CL", "properties": {"schema": {"tableSubType": "Classic"}}},
                      {"name": "B_CL", "properties": {"schema": {"tableSubType": "DataCollectionRuleBased"}}},
                      {"name": "C", "properties": {"schema": {"tableSubType": "Any"}}}]}
    monkeypatch.setattr(suite_gate.subprocess, "run", lambda *a, **k: sp.CompletedProcess(a, 0, json.dumps(body), ""))
    spec = {"path": "/x/tables", "urlParams": [{"key": "api-version", "value": "2022-10-01"}],
            "transformers": [{"settings": {"tablePath": sc.CLASSIC_PATH, "columns": [{"path": "$.name", "columnid": "Table"}]}}]}
    rows, err = suite_gate.arm("/x", spec)
    assert err is None and rows == [{"Table": "A_CL"}]
