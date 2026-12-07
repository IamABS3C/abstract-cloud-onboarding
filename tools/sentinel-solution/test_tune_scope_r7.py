"""Round 7 (Round 6's evidence 585; Matt's decision): the Tune at source automation rule covers only the analytics rules
whose alerts carry a source address (the SrcIpAddr custom detail), the one input Tune at Source builds a filter from.

The Finding rule maps DvcIpAddr (the asim-alert lane writes host_ipv4 there) and no SrcIpAddr, so Tune at Source could
never tune a Finding incident, yet the automation rule ran it on every closed one."""
from __future__ import annotations

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONTENT = REPO / "templates/azure/azure-destination-sentinel-solution/content"
TUNE = "Abstract Security - Tune at source on closed Abstract incidents"


def rules():
    c = json.loads((CONTENT / "content.json").read_text())
    return {r["name"].split("/")[-1].rstrip("')]"): r["properties"] for r in c["resources"] if r["type"].endswith("/alertRules")}


def covered(rule):
    ids = set()
    for cond in rule["triggeringLogic"]["conditions"]:
        cp = cond.get("conditionProperties", {})
        if cp.get("propertyName") == "IncidentRelatedAnalyticRuleIds":
            for v in cp["propertyValues"]:
                ids |= set(re.findall(r"'([0-9a-f-]{36})'", v))
    return ids


def automation(doc):
    return {r["properties"]["displayName"]: r["properties"] for r in doc["resources"]
            if r["type"].endswith("/automationRules") and r.get("condition") != "[equals(1, 0)]"}


def test_tune_covers_exactly_the_rules_with_a_source_address():
    with_src = {rid for rid, p in rules().items() if "SrcIpAddr" in (p.get("customDetails") or {})}
    assert with_src, "no analytics rule maps SrcIpAddr"
    auto = automation(json.loads((CONTENT / "playbook-automation.json").read_text()))
    assert covered(auto[TUNE]) == with_src


def test_verdict_still_covers_the_finding_rule():
    finding = next(rid for rid, p in rules().items() if p["displayName"] == "Abstract Security - Finding")
    auto = automation(json.loads((CONTENT / "playbook-automation.json").read_text()))
    assert finding in covered(auto["Abstract Security - Run ASTRO Verdict on Abstract incidents"])


def test_a_hand_run_on_an_incident_without_a_source_address_says_so_plainly():
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent / "playbooks"))
    import build_playbooks as bp
    text = json.dumps(bp.tune_actions())
    m = re.search(r'"Comment_no_ip".*?"message": "(.*?)"', text)
    msg = m.group(1)
    names = [p["displayName"] for p in rules().values() if "SrcIpAddr" in (p.get("customDetails") or {})]
    for n in names:
        assert n in msg, f"the comment does not name {n}"
    assert "no source address" in msg
    assert sorted(bp.SOURCE_ADDRESS_RULES) == sorted(names)
