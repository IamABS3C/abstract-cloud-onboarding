"""The playbook's source catalog: 21 sources, recommendations only where lab proof exists."""
import json
import os
import re
from dataclasses import replace
from pathlib import Path

import pytest

from tools.sentinel_playbook.catalog import MIN_CORPUS_EVENTS, SOURCES, load_lane_names, load_proof, validate

REPO = Path(__file__).resolve().parents[3]
PROOF = REPO / "tools/sentinel_playbook/proof.json"
CONTENT = REPO / "templates/azure/azure-destination-sentinel-solution/content"

LANES = load_lane_names(CONTENT)
PROOF_DATA = load_proof(PROOF)


def _by_id():
    return {s.id: s for s in SOURCES}


def test_21_sources_8_families():
    assert len(SOURCES) == 21
    assert len({s.family for s in SOURCES}) == 8
    assert len({s.id for s in SOURCES}) == 21


def test_every_option_lane_exists():
    assert {"csl-cef", "csl-acs", "syslog", "aws-cloudtrail", "crowdstrike-hosts", "okta"} <= LANES
    for s in SOURCES:
        for o in s.options:
            assert o.lane is None or o.lane in LANES, (s.id, o.where, o.lane)


def test_recommended_needs_proof():
    s = _by_id()["check-point"]
    assert any(o.recommended for o in s.options)
    assert validate(SOURCES, PROOF_DATA, LANES) == []
    stripped = {"sources": {k: v for k, v in PROOF_DATA["sources"].items() if k != "check-point"}, "facts": {}}
    problems = validate(SOURCES, stripped, LANES)
    assert any("check-point" in p and "proof" in p for p in problems), problems


def test_recommendation_must_match_proof_table_and_rows():
    cp = _by_id()["check-point"]
    rec = next(o for o in cp.options if o.recommended)
    wrong = {"sources": {**PROOF_DATA["sources"], "check-point": {**PROOF_DATA["sources"]["check-point"], "table": "Elsewhere"}}}
    assert any("check-point" in p and "table" in p for p in validate(SOURCES, wrong, LANES))
    empty = {"sources": {**PROOF_DATA["sources"], "check-point": {**PROOF_DATA["sources"]["check-point"], "rows_landed": 0}}}
    assert any("check-point" in p and "landed" in p for p in validate(SOURCES, empty, LANES))
    assert rec.table == PROOF_DATA["sources"]["check-point"]["table"]


def test_keep_on_microsoft_has_reason():
    by = _by_id()
    for sid in ("entra-id", "azure-activity", "windows-security-events"):
        assert by[sid].keep_on_microsoft is True
        assert by[sid].reason and by[sid].reason.strip()
    assert sum(1 for s in SOURCES if s.keep_on_microsoft) == 3
    broken = replace(by["entra-id"], reason="")
    assert any("entra-id" in p and "reason" in p for p in validate([broken], PROOF_DATA, LANES))


def test_one_recommendation_max():
    for s in SOURCES:
        assert sum(o.recommended for o in s.options) <= 1, s.id
    two = replace(_by_id()["okta"], options=[replace(o, recommended=True) for o in _by_id()["okta"].options])
    assert any("okta" in p and "recommend" in p for p in validate([two], PROOF_DATA, LANES))


def test_every_option_has_plain_gives_and_costs():
    for s in SOURCES:
        assert s.options, s.id
        for o in s.options:
            assert o.gives.strip() and o.costs.strip(), (s.id, o.where)


def test_proof_file_shape_and_evidence_paths():
    assert set(PROOF_DATA) == {"sources", "facts"}
    for sid, p in PROOF_DATA["sources"].items():
        assert sid in _by_id(), sid
        assert set(p) - {"note", "measured_on", "rest_to", "basis"} == {"table", "rows_sent", "rows_landed", "refused", "run", "evidence"}, sid
        assert 0 < p["rows_landed"] <= p["rows_sent"], sid
        assert p["refused"] == 0, sid
    for k, f in PROOF_DATA["facts"].items():
        assert "value" in f and f["evidence"], k
    assert PROOF_DATA["facts"]["dataflows"]["value"] == 19
    assert PROOF_DATA["facts"]["asim_tables"]["value"] == 11
    assert PROOF_DATA["facts"]["dcr_log_errors"]["value"] == 0
    # The user-changes lane was measured on one product only; the card's proof line names it (it is public, so plain words).
    assert PROOF_DATA["sources"]["user-changes"]["measured_on"] == "Oracle Cloud IAM user changes"


def test_no_customer_names_in_catalog_or_proof():
    text = (REPO / "tools/sentinel_playbook/catalog.py").read_text() + PROOF.read_text()
    for banned in ("sequoia", "caesars", "yum", "oceanfirst", "plains", "omf", "onemain"):
        assert not re.search(r"\b" + banned + r"\b", text.lower()), banned


def test_dataflow_fact_matches_the_dcr_evidence():
    dcr = json.loads((REPO / "tools/sentinel-solution/lab/evidence/67-dcr-after-precedence.json").read_text())
    assert len(dcr["dataFlows"]) == PROOF_DATA["facts"]["dataflows"]["value"]


def test_proof_evidence_files_exist():
    root = Path(os.environ.get("ABSTRACT_CUSTOMER_OS", Path.home() / "Documents/GitHub/abstract-customer-os"))
    entries = [p["evidence"] for p in PROOF_DATA["sources"].values()]
    for f in PROOF_DATA["facts"].values():
        entries += [f["evidence"], *f.get("also_evidence", [])]
    external = [e for e in entries if e.startswith("report-output/")]
    for ev in entries:
        if not ev.startswith("report-output/"):
            assert (REPO / ev).is_file(), ev
    if external and not root.is_dir():
        pytest.skip("report-output checkout not present: set ABSTRACT_CUSTOMER_OS")
    for ev in external:
        assert (root / ev).is_file(), ev


CATEGORIES = json.loads((REPO / "tools/sentinel_playbook/categories.json").read_text())
NEVER_LAKE = {"threat", "malware"}  # feed rules; Microsoft rates threat/IPS a poor lake fit


def test_every_lake_option_has_measured_categories():
    lake = [(s, o) for s in SOURCES for o in s.options if o.where == "Data lake"]
    assert {s.id for s, _ in lake} == {"check-point", "fortinet", "cisco-asa", "aws-cloudtrail", "linux-nutanix"}
    for s, o in lake:
        assert s.corpus in CATEGORIES["corpora"], f"{s.id}: no measured corpus"
        measured = CATEGORIES["corpora"][s.corpus]
        assert o.lake_categories, s.id
        assert sum(measured.values()) >= MIN_CORPUS_EVENTS, f"{s.id}: corpus too small for a lake option"
        for c in o.lake_categories:
            assert c in measured, f"{s.id}: {c!r} not in {s.corpus} {measured}"
            assert c not in NEVER_LAKE, f"{s.id}: {c} must stay out of the lake"
    assert all(not o.lake_categories for s in SOURCES for o in s.options if o.where != "Data lake")


def test_no_lake_option_where_nothing_would_match():
    for s in SOURCES:
        if s.corpus is None or set(CATEGORIES["corpora"].get(s.corpus, {})) <= {"null"}:
            assert not any(o.where == "Data lake" for o in s.options), s.id


def test_every_source_without_a_lake_option_says_why():
    for s in SOURCES:
        has = any(o.where == "Data lake" for o in s.options)
        if has:
            assert s.no_lake_reason is None, s.id
        elif not s.keep_on_microsoft:
            assert s.no_lake_reason and s.no_lake_reason.strip(), s.id


def test_okta_loses_its_lake_option_for_a_two_event_corpus():
    okta = next(s for s in SOURCES if s.id == "okta")
    assert not any(o.where == "Data lake" for o in okta.options)
    assert "2 events" in okta.no_lake_reason


def test_no_committed_playbook_file_holds_a_home_path():
    for f in (REPO / "tools/sentinel_playbook").rglob("*"):
        if f.is_file() and "__pycache__" not in f.parts and f.suffix not in {".pyc", ".svg", ".png", ".webp"}:
            assert "/Users/" not in f.read_text(encoding="utf-8", errors="ignore"), f


def test_categories_file_records_its_corpus():
    assert CATEGORIES["corpus_path"].endswith("corpus/base/parsed") and CATEGORIES["measured"].startswith("2026-")


def test_catalog_json_round_trips_every_field():
    from tools.sentinel_playbook.catalog import catalog_json

    data = json.loads(json.dumps(catalog_json()))
    assert [d["id"] for d in data] == [s.id for s in SOURCES]
    okta = next(d for d in data if d["id"] == "okta")
    assert okta["options"][0]["lane"] == "okta" and okta["options"][0]["recommended"] is True
    assert okta["no_lake_reason"] and all(o["lake_categories"] == [] for o in okta["options"])
    cp = next(d for d in data if d["id"] == "check-point")
    assert cp["options"][2]["lake_categories"] == ["network", "web"] and cp["corpus"] == "checkpoint"


def test_app_asim_table_map_matches_the_template_routes():
    routes = json.loads((REPO / "templates/azure/_modules/sentinel/sentinel-asim-routes.generated.json").read_text())["routes"]
    js = (REPO / "tools/sentinel_playbook/app.js").read_text()
    found = dict(re.findall(r"(ASim\w+Logs): \"(\w+)\"", js))
    assert found == {r["table"]: r["name"] for r in routes}


def test_prices_file_is_dated_and_has_every_tier():
    prices = json.loads((REPO / "tools/sentinel_playbook/prices.json").read_text())
    assert prices["region"] == "eastus" and prices["retrieved_utc"].startswith("2026-")
    assert set(prices["tiers"]) == {"analytics", "basic", "auxiliary", "lake"}
    for tier in prices["tiers"].values():
        ingest = sum(m["usd"] for m in tier["meters"] if m["role"] == "ingest")
        assert abs(ingest - tier["ingest_per_gb"]) < 1e-9
        assert tier["retention_per_gb_month"] > 0


def test_proof_entries_complete():
    """Task 8: every recommended option has a measured landing in ITS table, and the badges follow the measured tables."""
    by = _by_id()
    for s in SOURCES:
        for o in s.options:
            if o.recommended:
                p = PROOF_DATA["sources"][s.id]
                assert p["table"] == o.table and p["rows_landed"] > 0 and p["refused"] == 0, s.id
                assert p["rows_landed"] == p["rows_sent"] or p.get("note"), f"{s.id}: a partial landing must say where the rest went"
    for sid in ("zscaler", "netskope", "squid"):
        assert [o.table for o in by[sid].options if o.recommended] == ["ASimWebSessionLogs"], sid
    # Measured: Infoblox DNS lines are taken by the Syslog lane before ASIM DNS (precedence), so Syslog is what lands.
    assert [o.table for o in by["infoblox-dns"].options if o.recommended] == ["Syslog"]
    assert by["infoblox-dns"].default_table == "Syslog"
    assert PROOF_DATA["sources"]["infoblox-dns"]["rest_to"] == "CommonSecurityLog"
    # Measured: none of the CrowdStrike process-field events reached ASimProcessEventLogs; Everything else lands in seven tables.
    for sid in ("crowdstrike-process", "everything-else"):
        assert not any(o.recommended for o in by[sid].options), sid
        assert sid not in PROOF_DATA["sources"], sid
    assert "Oracle Cloud IAM" in PROOF_DATA["sources"]["user-changes"]["note"]
