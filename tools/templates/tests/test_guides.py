"""The guide gate: a guide can only lead somewhere real, and every template is reachable from one."""
import copy
from pathlib import Path

import pytest
import yaml

from tools.templates import guides
from tools.templates.model import load_all

FIXTURES = Path(__file__).parent / "fixtures" / "templates"
REPO = Path(__file__).resolve().parents[3]

GOOD = {
    "cloud": "gcp",
    "title": "Set up the fixture",
    "intro": "What you will end up with.",
    "start": "where",
    "before": [{"stage": "assess", "who": "Cloud admin", "where": "Cloud Shell", "do": "Check what you have."}],
    "after": [{"stage": "cleanup", "who": "Cloud admin", "where": "Cloud Shell", "do": "Remove it."}],
    "questions": [
        {"id": "where", "ask": "Where are the logs?", "options": [
            {"label": "In a topic", "next": "plan:topic"},
            {"label": "Nowhere yet", "next": "how-many"}]},
        {"id": "how-many", "ask": "How many?", "options": [{"label": "One", "next": "plan:topic"}]},
    ],
    "plans": [{
        "id": "topic", "title": "One topic", "fits": "You have one topic.", "why": "Fewest parts.",
        "ruled_out": ["Two topics: you have one."],
        "steps": [
            {"stage": "source", "who": "Abstract admin", "where": "Abstract console", "do": "Start the integration.",
             "gives": ["ProjectId"]},
            {"stage": "source", "who": "Cloud admin", "where": "Cloud Shell", "do": "Deploy it.",
             "template": "gcp-source-fixture-topic", "needs": ["ProjectId"], "gives": ["SubscriptionId"]},
            {"stage": "verify", "who": "Abstract admin", "where": "Abstract console", "do": "Paste and check.",
             "needs": ["SubscriptionId"]},
        ]}],
    "advanced": [],
    "gaps": [],
}


def _templates():
    return {t.id: t for t in load_all(FIXTURES)}


def _gcp_only(ts):
    return {k: v for k, v in ts.items() if v.cloud == "gcp"}


def test_a_good_guide_has_no_problems():
    assert guides.problems(guides.validate(copy.deepcopy(GOOD)), _gcp_only(_templates())) == []


def test_resolve_wraps_each_plan_in_before_and_after():
    steps = guides.resolve(GOOD, GOOD["plans"][0])
    assert [s["stage"] for s in steps] == ["assess", "source", "source", "verify", "cleanup"]


@pytest.mark.parametrize("mutate,expect", [
    (lambda g: g["questions"][0]["options"].append({"label": "x", "next": "nowhere"}), "names no question or plan: nowhere"),
    (lambda g: g["questions"][0]["options"].append({"label": "x", "next": "plan:missing"}), "names no question or plan: plan:missing"),
    (lambda g: g["questions"].append({"id": "orphan", "ask": "Never asked?", "options": [{"label": "a", "next": "plan:topic"}]}), "question orphan is never reached"),
    (lambda g: g["plans"][0]["steps"][1].update(template="gcp-source-nope"), "unknown template gcp-source-nope"),
    (lambda g: g["plans"][0]["steps"][1].update(set={"NoSuchParam": "x"}), "sets NoSuchParam, which gcp-source-fixture-topic does not have"),
    (lambda g: g["plans"][0]["steps"][1].update(needs=["Unseen"]), "needs Unseen, which no earlier step gives"),
    (lambda g: g.update(after=[]), "plan topic has no cleanup step"),
    (lambda g: g.update(before=[]), "plan topic has no assess step"),
    (lambda g: g["plans"][0]["steps"].pop(), "plan topic has no verify step"),
])
def test_each_broken_guide_is_named(mutate, expect):
    g = copy.deepcopy(GOOD)
    mutate(g)
    problems = guides.problems(guides.validate(g), _gcp_only(_templates()))
    assert any(expect in p for p in problems), problems


def test_a_plan_no_answer_reaches_is_named():
    g = copy.deepcopy(GOOD)
    g["plans"].append(copy.deepcopy(g["plans"][0]) | {"id": "lonely"})
    assert any("plan lonely is never reached" in p for p in guides.problems(g, _gcp_only(_templates())))


def test_a_set_value_must_be_allowed(tmp_path):
    ts = _gcp_only(_templates())
    t = ts["gcp-source-fixture-topic"]
    p = t.parameters[0]
    t.raw["parameters"] = [{**t.raw["parameters"][0], "allowed": ["a", "b"]}]
    g = copy.deepcopy(GOOD)
    g["plans"][0]["steps"][1]["set"] = {p.name: "z"}
    assert any(f"sets {p.name} to 'z'" in x for x in guides.problems(g, ts))


def test_a_template_in_no_plan_is_named_unless_listed_as_advanced():
    ts = _templates()
    gcp = _gcp_only(ts)
    assert guides.unreached({"gcp": GOOD}, gcp) == []
    extra = {**gcp, "azure-source-fixture-hub": ts["azure-source-fixture-hub"]}
    assert guides.unreached({"gcp": GOOD, "azure": {"cloud": "azure", "plans": [], "advanced": []}}, extra) == ["azure-source-fixture-hub"]
    adv = {"cloud": "azure", "plans": [], "advanced": [{"template": "azure-source-fixture-hub", "why": "rarely needed"}]}
    assert guides.unreached({"gcp": GOOD, "azure": adv}, extra) == []


def test_schema_rejects_an_unknown_stage():
    g = copy.deepcopy(GOOD)
    g["before"][0]["stage"] = "deploy"
    with pytest.raises(guides.GuideError):
        guides.validate(g)


def test_the_real_guides_are_sound():
    """Every shipped guide passes the gate, and together they reach every template."""
    templates = {t.id: t for t in load_all(REPO / "templates")}
    shipped = guides.load_all(REPO / "tools" / "guides")
    for cloud, g in shipped.items():
        mine = {k: v for k, v in templates.items() if v.cloud == cloud}
        assert guides.problems(g, mine) == [], cloud
    assert guides.unreached(shipped, templates) == []


def test_a_step_can_be_optional_and_must_say_when_to_skip():
    g = copy.deepcopy(GOOD)
    g["plans"][0]["steps"][1]["optional"] = True
    assert any("optional but has no note saying when to skip it" in p
               for p in guides.problems(guides.validate(g), _gcp_only(_templates())))
    g["plans"][0]["steps"][1]["note"] = "Skip unless you need the fixture topic."
    assert guides.problems(guides.validate(g), _gcp_only(_templates())) == []
