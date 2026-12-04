"""The health rules, the Sentinel scope column and the mapping hunting query in the solution content.

Static checks only. The rules' behaviour was proven against a real lab workspace at pinned times
(tools/sentinel-solution/lab/prove_health_rules.py, evidence 75-health-rules.json); these keep the shape that made that
proof hold true in the shipped JSON.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SOL = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"
CONTENT = json.loads((SOL / "content" / "content.json").read_text())
RULES_DIR = SOL / "content" / "rules"
ALL_VENDORS = json.dumps(["okta", "crowdstrike-hosts", "csl-cef", "csl-acs", "syslog", "aws-cloudtrail", "asim-alert",
                          "asim-dhcp", "asim-user-management"])
KEYS = ["finding", "high-or-critical", "repeated-auth-failures", "data-stopped", "new-source", "ingestion-errors"]
HEALTH = {"ruleDataStopped": "Abstract Security - Data stopped arriving", "ruleNewSource": "Abstract Security - New source seen",
          "ruleIngestionErrors": "Abstract Security - Ingestion errors"}


def live_rules():
    return [r for r in CONTENT["resources"] if r["type"].endswith("providers/alertRules")]


def test_six_rules_each_switched_by_its_key_and_installed_off_by_default():
    rules = live_rules()
    assert len(rules) == 6
    enabled = sorted(re.search(r"'([a-z-]+)'\)\]$", r["properties"]["enabled"]).group(1) for r in rules)
    assert enabled == sorted(KEYS)
    assert CONTENT["parameters"]["enabledAnalyticsRules"]["defaultValue"] == []
    bicep = (SOL / "main.bicep").read_text()
    assert "!contains([" + ", ".join(f"'{k}'" for k in KEYS) + "], r)" in bicep


def test_every_rule_projects_the_sentinel_scope_column_and_fits_the_query_limit():
    v = CONTENT["variables"]
    names = ["ruleHighOrCritical", "ruleAuthFailures", "ruleFinding", *HEALTH]
    for name in names:
        q = v[name].replace("__ABSTRACT_NATIVE_VENDORS__", ALL_VENDORS)
        final_project = q[q.rindex("\n| project "):]
        final_project = final_project[: final_project.find("\n|", 1) if "\n|" in final_project[1:] else None]
        assert "SentinelScope_CF" in final_project, f"{name}: the last project drops SentinelScope_CF"
        assert len(q) <= 10000, f"{name}: {len(q)} characters; Sentinel allows 10,000"


def test_health_rules_share_one_table_list_and_pin_their_clock():
    prefix = (RULES_DIR / "_abstract-rows.kql").read_text()
    v = CONTENT["variables"]
    for name in ("ruleDataStopped", "ruleNewSource"):
        assert v[name].startswith(prefix) and "AbstractRows(" in v[name][len(prefix):], name
    for name in HEALTH:
        assert "let _now = now();" in v[name], f"{name}: the lab proof pins time through this line"
    stopped = (RULES_DIR / "data-stopped-arriving.kql").read_text()
    assert "let quiet = 3h;" in stopped and "(_now - quiet - 1h) .. (_now - quiet)" in stopped   # one alert per silence
    # every high-or-critical table is in the shared list, so the health rules see what the other rules see
    for table in re.findall(r"\b(ASim\w+Logs|AbstractEventLogs_CL|OktaV2_CL|CommonSecurityLog|Syslog)\b",
                            (RULES_DIR / "high-or-critical-event.kql").read_text()):
        assert table in prefix, table


def test_health_rules_are_left_out_of_the_abstract_incident_automation():
    health_ids = {re.search(r"/Microsoft\.SecurityInsights/([0-9a-f-]+)'\)\]$", r["name"]).group(1)
                  for r in live_rules() if r["properties"]["displayName"] in HEALTH.values()}
    assert len(health_ids) == 3
    for r in CONTENT["resources"]:
        if r["type"].endswith("automationRules"):
            conds = json.dumps(r["properties"]["triggeringLogic"].get("conditions", []))
            assert not any(h in conds for h in health_ids), r["properties"]["displayName"]


def test_health_rules_create_incidents_without_entity_grouping():
    for r in live_rules():
        p = r["properties"]
        if p["displayName"] in HEALTH.values():
            assert p["incidentConfiguration"]["createIncident"] is True          # visible in the Defender portal
            assert p["incidentConfiguration"]["groupingConfiguration"]["enabled"] is False
            assert p["queryFrequency"] == "PT1H"


def test_mapping_hunting_query_ships():
    names = [r["properties"]["displayName"] for r in CONTENT["resources"] if r["type"].endswith("savedSearches")]
    assert "Abstract Security - Sources stored only in the Abstract table" in names


def test_alert_formats_stay_within_sentinels_three_field_limit():
    # Measured 2026-11-27: Sentinel refused the deployment ("You have defined 4 parameters in 'AlertDescriptionFormat'.
    # The maximum allowed is 3.").
    for r in live_rules():
        o = r["properties"].get("alertDetailsOverride", {})
        for key in ("alertDisplayNameFormat", "alertDescriptionFormat"):
            assert len(re.findall(r"\{\{\w+\}\}", o.get(key, ""))) <= 3, (r["properties"]["displayName"], key)


def test_review_fixes_hold():
    """Devin Review on PR #72 (2026-11-27), each finding pinned."""
    v = CONTENT["variables"]
    # 1. as a filter, `has` matches whole terms only: 'Abstract' never matches Custom-AbstractEventLogs_CL (measured)
    for text in [v["ruleIngestionErrors"], (REPO / "tools/sentinel-solution/content/workbooks/hub.py").read_text()]:
        assert not re.search(r"InputStreamId\s+has\b", text)
        assert re.search(r"InputStreamId\s+contains\s+['\"]Abstract['\"]", text)
    # 2. arrival is judged by ingestion time, so late or backfilled events cannot hide a new source or fake a silence
    assert "Ingested = ingestion_time()" in (RULES_DIR / "_abstract-rows.kql").read_text()
    assert "FirstArrived = min(Ingested)" in v["ruleNewSource"] and "LastSeen = max(Ingested)" in v["ruleDataStopped"]
    # 3. the mapping query reads the tables directly, so a source also copied to an ASIM or vendor table is never listed
    hunt = next(r for r in CONTENT["resources"] if r["type"].endswith("savedSearches")
                and r["properties"]["displayName"] == "Abstract Security - Sources stored only in the Abstract table")
    assert "enabledNativeVendors" in hunt["properties"]["query"] and "AbstractRows(" in v["huntTableOnly"]
    code = "\n".join(l for l in v["huntTableOnly"].splitlines() if not l.strip().startswith("//"))
    assert "ASim_AbstractEvent" not in code
    # 4. the health rules see every enabled vendor lane, not the store-once list
    for r in live_rules():
        if r["properties"]["displayName"] in HEALTH.values():
            assert "parameters('enabledNativeVendors')" in r["properties"]["query"], r["properties"]["displayName"]
    assert "enabledNativeVendors: map(enabledNative, vendor => vendor.name)" in (SOL / "main.bicep").read_text()
