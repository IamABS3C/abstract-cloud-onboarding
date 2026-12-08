"""Round 7: a playbook started with no alerts on the incident re-reads them before it gives up.

Round 6 measured it: Sentinel's runPlaybook and automation rules can start a playbook with alerts = [] (3 of 5 first runs),
and a retry 60 s later always carried the alert. Verdict reads AbstractInsightId and Tune at source reads SrcIpAddr from
the alerts' custom details; Enrich reads the incident's entities, which come from the alerts. Each playbook must:
- keep the alerts (and, for Enrich, the entities) in a variable seeded from the trigger;
- when the trigger carried none, re-read them from the incident with a delay and a bounded number of tries;
- read alerts and entities only through those variables afterwards.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "playbooks"))
import build_playbooks as bp  # noqa: E402

TRIGGER_ALERTS = "triggerBody()?['object']?['properties']?['Alerts']"
TRIGGER_ENTITIES = "triggerBody()?['object']?['properties']?['relatedEntities']"


def workflow(name):
    t = bp.playbook_template(name)
    wf = next(r for r in t["resources"] if r["type"] == "Microsoft.Logic/workflows")
    return wf["properties"]["definition"]["actions"]


def walk(actions, path=()):
    for k, a in actions.items():
        yield path + (k,), a
        for sub in ("actions",):
            if isinstance(a.get(sub), dict):
                yield from walk(a[sub], path + (k,))
        if isinstance(a.get("else"), dict):
            yield from walk(a["else"].get("actions", {}), path + (k, "else"))


def fallback_loops(actions, what):
    """The Until loops that POST the incident's /<what> with the playbook's managed identity."""
    out = []
    for p, a in walk(actions):
        if a.get("type") != "Until":
            continue
        calls = [x for _, x in walk(a["actions"]) if x.get("type") == "Http"
                 and x["inputs"].get("method") == "POST" and f"/{what}?api-version=" in x["inputs"].get("uri", "")
                 and x["inputs"].get("authentication", {}).get("type") == "ManagedServiceIdentity"]
        waits = [x for _, x in walk(a["actions"]) if x.get("type") == "Wait"]
        for c in calls:
            assert c["inputs"]["uri"] == ("@{concat('https://management.azure.com', triggerBody()?['object']?['id'], "
                                          f"'/{what}?api-version=" + bp.INCIDENT_API + "')}"), c["inputs"]["uri"]
        if calls and waits:
            out.append((p, a))
    return out


@pytest.mark.parametrize("name", list(bp.PLAYBOOKS))
def test_alerts_are_kept_in_a_variable_seeded_from_the_trigger(name):
    acts = workflow(name)
    init = [a for a in acts.values() if a.get("type") == "InitializeVariable"
            and a["inputs"]["variables"][0]["name"] == "Alerts"]
    assert init, f"{name}: no Alerts variable"
    assert TRIGGER_ALERTS in json.dumps(init[0])


@pytest.mark.parametrize("name", list(bp.PLAYBOOKS))
def test_empty_alerts_are_read_again_with_a_delay_and_bounded_tries(name):
    acts = workflow(name)
    loops = fallback_loops(acts, "alerts")
    assert loops, f"{name}: no bounded re-read of the incident's alerts"
    for p, a in loops:
        assert 1 < a["limit"]["count"] <= 10 and a["limit"]["timeout"].startswith("PT")
        assert "variables('Alerts')" in a["expression"]
    # The loop runs only when the trigger carried no alerts.
    gates = [a for _, a in walk(acts) if a.get("type") == "If" and "variables('Alerts')" in json.dumps(a.get("expression"))
             and fallback_loops(a.get("actions", {}), "alerts")]
    assert gates, f"{name}: the re-read is not gated on an empty Alerts variable"


@pytest.mark.parametrize("name", list(bp.PLAYBOOKS))
def test_alerts_and_entities_are_read_only_through_the_variables(name):
    acts = workflow(name)
    for p, a in walk(acts):
        if a.get("type") == "InitializeVariable":
            continue
        body = json.dumps({k: v for k, v in a.items() if k not in ("actions", "else")})
        assert TRIGGER_ALERTS not in body, f"{name}: {'/'.join(p)} reads the trigger's alerts directly"
        assert TRIGGER_ENTITIES not in body, f"{name}: {'/'.join(p)} reads the trigger's entities directly"


def test_enrich_reads_the_entities_again_when_the_trigger_has_none():
    acts = workflow("Abstract-Enrich-Incident")
    init = [a for a in acts.values() if a.get("type") == "InitializeVariable"
            and a["inputs"]["variables"][0]["name"] == "Entities"]
    assert init and TRIGGER_ENTITIES in json.dumps(init[0])
    calls = [a for _, a in walk(acts) if a.get("type") == "Http" and "/entities?api-version=" in a["inputs"].get("uri", "")]
    assert calls and calls[0]["inputs"]["authentication"]["type"] == "ManagedServiceIdentity"


@pytest.mark.parametrize("name", list(bp.PLAYBOOKS))
def test_no_variable_is_set_from_itself(name):
    """Logic Apps refuses a SetVariable whose value names the same variable (lab, 2026-12-05: WorkflowRunActionInputsInvalidProperty)."""
    for p, a in walk(workflow(name)):
        if a.get("type") == "SetVariable":
            assert f"variables('{a['inputs']['name']}')" not in json.dumps(a["inputs"]["value"]), "/".join(p)


@pytest.mark.parametrize("name", list(bp.PLAYBOOKS))
def test_a_failed_re_read_does_not_stop_the_playbook(name):
    """A 403 or 404 on the re-read must leave the playbook running on to its own 'nothing mapped' comment."""
    acts = workflow(name)
    for p, a in walk(acts):
        ra = a.get("runAfter") or {}
        for dep, states in ra.items():
            if dep.startswith("Wait_for_alerts"):
                assert "Failed" in states, f"{name}: {'/'.join(p)} stops when the re-read fails"


LAB = HERE / "lab" / "evidence"


def custom_detail(alerts, key):
    """alert_detail() in Python: the first alert's properties.additionalData['Custom Details'][key][0]."""
    if not alerts:
        return ""
    cd = ((alerts[0].get("properties") or {}).get("additionalData") or {}).get("Custom Details") or "{}"
    return (json.loads(cd).get(key) or [""])[0]


def test_the_re_read_stores_an_alert_with_its_custom_details():
    """Captured on a real Sentinel workspace (evidence 599): the incident's alert list has no custom details; the same
    alert read as a SecurityAlert entity has them where the playbooks read them. So Set_alerts must store the entity."""
    listed = json.loads((LAB / "599-arm-incident-alerts.json").read_text())["value"]
    entity = json.loads((LAB / "599-arm-alert-entity.json").read_text())
    assert custom_detail(listed, "AbstractInsightId") == ""
    assert custom_detail([entity], "AbstractInsightId") == "r7fbInsigh"
    assert custom_detail([entity], "SrcIpAddr") == "203.0.113.7"
    assert "['properties']?['additionalData']?['Custom Details']" in bp.alert_detail("x")
    for name in ("Abstract-Verdict", "Abstract-Tune-At-Source"):
        sets = [a for _, a in walk(workflow(name)) if a.get("type") == "SetVariable" and a["inputs"]["name"] == "Alerts"]
        assert sets and all(a["inputs"]["value"] == "@createArray(body('Get_alert_entity'))" for a in sets), name
        gets = [a for _, a in walk(workflow(name)) if a.get("type") == "Http" and a["inputs"]["method"] == "GET"]
        assert gets and "/providers/Microsoft.SecurityInsights/entities/" in gets[0]["inputs"]["uri"]
        assert "systemAlertId" in gets[0]["inputs"]["uri"] and bp.ALERT_ENTITY_API in gets[0]["inputs"]["uri"]
