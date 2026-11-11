"""The playbook's source catalog: 21 sources, recommendations only where lab proof exists."""
import json
import os
import re
from dataclasses import replace
from pathlib import Path

import pytest

from tools.sentinel_playbook.catalog import SOURCES, load_lane_names, load_proof, validate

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
        assert set(p) - {"note"} == {"table", "rows_sent", "rows_landed", "refused", "run", "evidence"}, sid
        assert 0 < p["rows_landed"] <= p["rows_sent"], sid
        assert p["refused"] == 0, sid
    for k, f in PROOF_DATA["facts"].items():
        assert "value" in f and f["evidence"], k
    assert PROOF_DATA["facts"]["dataflows"]["value"] == 19
    assert PROOF_DATA["facts"]["asim_tables"]["value"] == 11
    assert PROOF_DATA["facts"]["dcr_log_errors"]["value"] == 0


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
