"""The Defender custom detections piece (PREVIEW, not proven live): four of the six analytics rules in Microsoft Defender XDR
form, as one optional template of its own.

What is held here: both forms of a rule come from one source; every detection is created off; the main template, its form,
its Terraform and its content do not know the piece exists; no group name, default or full choice installs it; names and
fields are within Microsoft's limits; the help, the options list and the item list name it; every text says what it needs."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
AZURE = REPO / "templates" / "azure"
SOL = AZURE / "azure-destination-sentinel-solution"
PIECES = AZURE / "_pieces" / "azure-destination-sentinel-solution"
PIECE = PIECES / "defender-detections"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "pieces"))
import defender_detections as dd  # noqa: E402
import options_catalog as oc  # noqa: E402

CONTENT = json.loads((SOL / "content" / "content.json").read_text())
RULES = {re.search(r"'([a-z-]+)'\)\]$", r["properties"]["enabled"]).group(1): r
         for r in CONTENT["resources"] if r["type"].endswith("/alertRules")}
TEMPLATE = json.loads((PIECE / "azuredeploy.json").read_text())
CATALOG = json.loads((PIECES / "catalog.json").read_text())
MANIFEST = json.loads((AZURE / "_cli/abstract-sentinel/manifest.json").read_text())
ENTRY = next(p for p in CATALOG["preview"] if p["id"] == "defender-detections")
ITEM = next(i for i in MANIFEST["items"] if i["id"] == "defender-detections")
EXPECTED = {"high-or-critical", "repeated-auth-failures", "finding", "ingestion-errors"}


def nested(t=TEMPLATE):
    return {r["name"].removeprefix("abstract-defender-"): r for r in t["resources"]}


def detection(key, t=TEMPLATE):
    return nested(t)[key]["properties"]["template"]["resources"]["detectionRule"]["properties"]


def expression(key, t=TEMPLATE):
    value = nested(t)[key]["properties"]["parameters"]["queryText"]["value"]
    return t["variables"][re.fullmatch(r"\[variables\('(\w+)'\)\]", value).group(1)]


def query(key, t=TEMPLATE, vendors=("okta",)):
    """The query a deployment sends: the piece's expression evaluated over its own variables."""
    expr = expression(key, t)
    m = re.fullmatch(r"\[concat\(replace\(variables\('(\w+)'\), '__ABSTRACT_NATIVE_VENDORS__', string\(parameters\('\w+'\)\)\), "
                     r"variables\('(\w+)'\)\)\]|\[replace\(variables\('(\w+)'\), '__ABSTRACT_NATIVE_VENDORS__', "
                     r"string\(parameters\('\w+'\)\)\)\]", expr)
    assert m, expr
    v = t["variables"]
    body = v[m.group(1) or m.group(3)].replace("__ABSTRACT_NATIVE_VENDORS__", json.dumps(list(vendors)))
    return body + (v[m.group(2)] if m.group(2) else "")


def test_four_rules_have_a_detection_and_the_other_two_say_why_not():
    assert set(nested()) == EXPECTED == set(dd.VARIANTS)
    assert set(dd.NOT_EXPRESSIBLE) == set(RULES) - EXPECTED == {"data-stopped", "new-source"}
    assert all(len(why) > 60 for why in dd.NOT_EXPRESSIBLE.values())
    for key in dd.NOT_EXPRESSIBLE:      # the reason is true of the rule today: no entity, and more history than 4 hours
        p = RULES[key]["properties"]
        assert not p.get("entityMappings") and p["queryPeriod"] in ("P2D", "P14D")


@pytest.mark.parametrize("key", sorted(EXPECTED))
def test_both_forms_come_from_one_source(key):
    rule = RULES[key]["properties"]
    var = re.search(r"variables\('(\w+)'\)", rule["query"]).group(1)
    assert TEMPLATE["variables"][var] == CONTENT["variables"][var]
    expr = expression(key)
    assert rule["query"][1:-1] in expr, "the detection does not use the rule's own query expression"
    body = CONTENT["variables"][var].replace("__ABSTRACT_NATIVE_VENDORS__", '["okta"]')
    suffix = dd.VARIANTS[key].get("eventTime")
    assert query(key) == body + (f"\n| extend TimeGenerated = {suffix}" if suffix else "")
    a = detection(key)["detectionAction"]["alertTemplate"]
    assert a["severity"] == rule["severity"].lower() and a["customDetails"] == rule["customDetails"]


def test_a_change_to_a_rule_reaches_the_detection():
    changed = json.loads(json.dumps(CONTENT))
    changed["variables"]["ruleFinding"] += "\n| where 1 == 1"
    for r in changed["resources"]:
        if r["type"].endswith("/alertRules") and r["properties"]["displayName"].endswith("- Finding"):
            r["properties"]["severity"] = "Low"
    t = dd.template(changed)
    assert query("finding", t).endswith("| where 1 == 1") and not query("finding").endswith("| where 1 == 1")
    assert detection("finding", t)["detectionAction"]["alertTemplate"]["severity"] == "low"


def test_every_detection_is_created_off_and_no_parameter_can_turn_one_on():
    for key in EXPECTED:
        assert detection(key)["status"] == "disabled"
    assert set(TEMPLATE["parameters"]) == {"parserNativeVendors", "enabledNativeVendors"}
    assert '"enabled"' not in json.dumps(TEMPLATE["resources"])


def test_it_uses_the_documented_extension_shape():
    assert "languageVersion" not in TEMPLATE and isinstance(TEMPLATE["resources"], list)
    for r in TEMPLATE["resources"]:
        assert r["type"] == "Microsoft.Resources/deployments" and r["properties"]["expressionEvaluationOptions"] == {"scope": "inner"}
        inner = r["properties"]["template"]
        assert inner["languageVersion"] == "2.0" and inner["imports"] == {"MicrosoftSecurity": {"provider": "MicrosoftSecurity", "version": "1.0.0"}}
        d = inner["resources"]["detectionRule"]
        assert d["type"] == "Microsoft.Security/detectionRules@2026-06-01-preview" and d["import"] == "MicrosoftSecurity"
        assert set(d["properties"]) == {"id", "displayName", "description", "status", "queryCondition", "schedule", "detectionAction"}


def test_names_and_fields_are_within_limits():
    ids = [detection(k)["id"] for k in EXPECTED]
    assert len(set(ids)) == 4
    for key in EXPECTED:
        d, a, rule = detection(key), detection(key)["detectionAction"]["alertTemplate"], RULES[key]
        # Microsoft's convention for a detection that comes from a Sentinel rule: xdr- and the rule's GUID, 40 characters.
        assert d["id"] == "xdr-" + rule["name"].split("/")[-1].rstrip("')]") and len(d["id"]) == 40
        assert len(nested()[key]["name"]) <= 64
        assert d["displayName"].startswith(rule["properties"]["displayName"]) and len(d["displayName"]) <= 120
        assert len(a["title"]) <= 120 and 0 < len(a["description"]) <= 600 and len(d["description"]) <= 1000
        assert d["description"].isascii() and a["description"].isascii()
        assert d["schedule"] == {"frequency": "PT1H"}       # a fixed frequency: custom ones are outside the preview
        assert len(a["customDetails"]) <= 20
        assert len(a.get("tactics", [])) <= 1
        for text in (a["title"], a["description"]):
            assert len(re.findall(r"\{\{\w+\}\}", text)) <= 3


def columns(kql):
    """Columns of the last project, plus any extend after it."""
    tail = kql.rsplit("| project ", 1)[1]
    cols = set(re.findall(r"(?:^|,)\s*(\w+)", re.sub(r"\([^()]*(?:\([^()]*\)[^()]*)*\)", "", tail.split("\n|")[0])))
    return cols | set(re.findall(r"\| extend (\w+) =", tail))


@pytest.mark.parametrize("key", sorted(EXPECTED))
def test_the_query_returns_every_column_the_alert_uses(key):
    cols, a = columns(query(key)), detection(key)["detectionAction"]["alertTemplate"]
    used = {"TimeGenerated"} | set(a["customDetails"].values()) | set(re.findall(r"\{\{(\w+)\}\}", a["title"] + a["description"]))
    for maps in a["entityMappings"].values():
        assert maps
        for m in maps:
            used |= {v for k, v in m.items() if k.endswith("Column")}
    assert used <= cols, used - cols


def test_entities_are_the_rules_own_and_an_unknown_one_is_refused():
    for key in EXPECTED:
        want = {f["columnName"] for e in RULES[key]["properties"]["entityMappings"] for f in e["fieldMappings"]}
        got = {v for maps in detection(key)["detectionAction"]["alertTemplate"]["entityMappings"].values()
               for m in maps for k, v in m.items() if k.endswith("Column")}
        assert got == want
    with pytest.raises(SystemExit):
        dd.entity_mappings([{"entityType": "Planet", "fieldMappings": [{"identifier": "Name", "columnName": "X"}]}])


# ------------------------------------------------------------------------------------- a customer who does not want it
TRACE = re.compile(r"MicrosoftSecurity|Microsoft\.Security/detectionRules|defender-detections|abstract-defender-|defenderDetections", re.I)
# Every file a default install reads, in every way of installing it.
MAIN = [SOL / "azuredeploy.json", SOL / "main.bicep", SOL / "createUiDefinition.json", SOL / "template.yml", SOL / "parameters.example.json",
        SOL / "content" / "content.json", SOL / "content" / "items.json", SOL / "content" / "playbook-automation.json",
        SOL / "content" / "rerun-contract.json", *sorted((SOL / "forms").glob("*.json")), *sorted((SOL / "terraform").glob("*.tf")),
        *sorted((SOL / "content" / "template-spec").glob("*.json"))]


def test_the_main_template_and_its_form_do_not_know_the_piece():
    assert len(MAIN) >= 14
    for p in MAIN:
        hit = TRACE.search(p.read_text())
        assert not hit, f"{p.relative_to(REPO)}: {hit.group(0)}"
    assert TRACE.search((PIECE / "azuredeploy.json").read_text()), "the check cannot fail"


def _git(*a):
    return subprocess.run(["git", "-C", str(REPO), *a], capture_output=True, text=True)


def test_a_branch_that_changes_the_detections_leaves_the_main_files_byte_identical():
    """Against the commit this branch left main at. CI checks out one commit, with no main to compare with, so it skips there;
    the two tests beside this one hold the same thing without git."""
    base = _git("merge-base", "HEAD", "origin/main").stdout.strip()
    if not base:
        pytest.skip("no origin/main in this checkout")
    changed = set(_git("diff", "--name-only", base).stdout.split())
    own = {"tools/sentinel-solution/defender_detections.py", "tools/sentinel-solution/cli/src/57-defender.ps1"}
    if not changed & own:
        pytest.skip("this branch does not change the detections")
    assert not changed & {p.relative_to(REPO).as_posix() for p in MAIN}


def test_the_main_build_does_not_read_the_detections():
    """content.json is byte for byte the same with the detections module taken away."""
    code = ("import sys; sys.path.insert(0, sys.argv[1]); sys.modules['defender_detections'] = None; import build_content as b; "
            "assert b._brand_text(b.build()) == b.OUT.read_text(); print('same')")
    r = subprocess.run([sys.executable, "-c", code, str(HERE)], capture_output=True, text=True, cwd=REPO)
    assert r.returncode == 0 and r.stdout.strip().endswith("same"), r.stderr[-2000:]
    mains = (HERE / "build_content.py").read_text() + (HERE / "form" / "build_forms.py").read_text() + (HERE / "build_items.py").read_text()
    assert "defender_detections" not in mains and "DEFENDER_VARIANTS" not in mains


def test_no_default_group_or_full_choice_installs_it():
    assert "defender-detections" not in {p["id"] for p in CATALOG["pieces"]}        # the guides and the buttons list these
    assert ITEM["aliases"] == [] and ITEM["preview"] is True and ITEM["group"] == "preview"
    assert all("defender-detections" not in (i.get("aliases") or []) for i in MANIFEST["items"])
    for i in MANIFEST["items"]:
        if i["group"] == "full":
            assert i["template"] == "azure-destination-sentinel-solution/azuredeploy.json"
    assert not any("detection" in c["value"] for c in MANIFEST["form"]["choices"])


# ------------------------------------------------------------------------------------------------- what a person is told
def test_every_place_says_preview_and_what_it_needs():
    form = json.loads((PIECE / "createUiDefinition.json").read_text())
    texts = {"catalog": ENTRY["label"] + " " + ENTRY["what"] + " " + ENTRY["needs"],
             "installer": ITEM["label"] + " " + ITEM["what"] + " " + ITEM["needs"],
             "template": TEMPLATE["metadata"]["description"], "form": json.dumps(form),
             "help": re.sub(r"\s+", " ", re.search(r"--items defender-detections.*?duplicate alerts", oc.cli_facts()["help"], re.S).group(0))}
    for key in EXPECTED:
        texts[key] = detection(key)["description"]
    for where, t in texts.items():
        low = t.lower()
        assert "preview" in low, where
        assert "microsoft 365 e5" in low and "defender portal" in low, where
        assert "duplicate alerts" in low, where
    for where in ("catalog", "installer", "template", "form", "help"):
        low = texts[where].lower()
        assert "customdetection.readwrite.all" in low and "security administrator" in low and "microsoft sentinel contributor" in low, where
        for word in ("150 alerts", "automation rules", "medium", "not been tested"):
            assert word in low, (where, word)


def test_help_options_and_items_agree():
    g = oc.gather()
    assert oc.check(g) == []
    assert "defender-detections" in {i["id"] for i in g["items"]} and "defender-detections" in g["_cli"]["help"]
    assert "defender-detections" not in g["itemGroups"]
    cut = dict(g, _cli={**g["_cli"], "help": g["_cli"]["help"].replace("defender-detections", "x")})
    assert any("defender-detections" in b for b in oc.check(cut))


def test_the_installer_knows_the_detections_it_made():
    assert ITEM["detections"] == [{"id": detection(k)["id"], "name": detection(k)["displayName"]} for k in dd.VARIANTS]
    assert ITEM["deployment"] == "abstract-piece-defender-detections" and ITEM["section"] == "content"
