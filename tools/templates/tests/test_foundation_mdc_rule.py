"""azure-foundation-event-hub: the hub-level rule Defender for Cloud continuous export writes with.

Continuous export picks a rule on the hub itself, and the built-in export policy cdfcce10 takes a hub-level rule id,
so the namespace-level abstract-diagnostics-send rule never qualifies and perHubSasRules (Listen consumer rules) does
not either. The foundation creates abstract-mdc-send on the mdc hub when mdc is a hub source, and emits its id for
the management-group policy template. These checks read the compiled template, so they hold for the portal button
and deploy.sh alike.
"""
import json
from pathlib import Path

import yaml

FOLDER = Path(__file__).resolve().parents[3] / "templates" / "azure" / "azure-foundation-event-hub"


def _arm() -> dict:
    return json.loads((FOLDER / "azuredeploy.json").read_text(encoding="utf-8"))


def _resources(arm: dict) -> list[dict]:
    r = arm["resources"]
    return list(r.values()) if isinstance(r, dict) else r


def test_the_rule_is_on_the_mdc_hub_with_send_only():
    arm = _arm()
    rules = [r for r in _resources(arm) if r["type"] == "Microsoft.EventHub/namespaces/eventhubs/authorizationRules"
             and "defenderForCloudSendRuleName" in json.dumps(r["name"])]
    assert len(rules) == 1, "one hub-level rule for Defender for Cloud export"
    rule = rules[0]
    assert rule["properties"]["rights"] == ["Send"]
    assert "createMdcRule" in rule["condition"]
    assert arm["parameters"]["defenderForCloudHubSource"]["defaultValue"] == "mdc"
    assert arm["parameters"]["defenderForCloudSendRuleName"]["defaultValue"] == "abstract-mdc-send"


def test_the_rule_is_created_only_when_its_hub_exists():
    cond = _arm()["variables"]["createMdcRule"]
    for part in ("parameters('enableSas')", "parameters('autoHubNaming')", "variables('mdcSource')", "variables('cleanedSources')"):
        assert part in cond, part


def test_the_id_is_an_output_and_declared():
    assert "defenderForCloudSendRuleId" in _arm()["outputs"]
    t = yaml.safe_load((FOLDER / "template.yml").read_text(encoding="utf-8"))
    assert "defenderForCloudSendRuleId" in t["outputs"]


def test_the_defender_hub_is_documented_as_the_xdr_streaming_target():
    t = yaml.safe_load((FOLDER / "template.yml").read_text(encoding="utf-8"))
    hub_sources = next(p for p in t["parameters"] if p["name"] == "hubSources")["description"]
    assert "Defender XDR Streaming API target" in hub_sources
    assert any("Streaming API" in p and "never by this or any Azure template" in p for p in t["prerequisites"])
