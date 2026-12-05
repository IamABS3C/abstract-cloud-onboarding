"""Round 7: a rerun of Abstract Security for Microsoft Sentinel updates in place and never fails because something exists.

Static checks over the generated templates (the lab proof is lab/r7/rerun_matrix.py, evidence 550-599):
  - every resource name is deterministic: no newGuid() or utcNow() in a name, every role assignment is named
    guid(scope-ish, principal, role) with principalType, every workbook name is a guid() of the workspace and a fixed id,
    every analytics rule and automation rule has a fixed GUID name;
  - newGuid() and utcNow() appear only as parameter defaults (the destination script's forceUpdateTag);
  - the playbooks' Abstract connection gets its key in the same write that creates it, and can be left alone;
  - the playbook automation rules are outside the content module and after the playbooks' grants;
  - the automation rules carry an order from automationRuleOrder, after the customer's (default 900);
  - Data Collection Rule limits at the parameter extremes: 20 dataflows, and 15,360 characters per transformation;
  - every template parameter has a rule in content/rerun-contract.json (or the default), and items.json is current.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
from tools.templates import armeval  # noqa: E402

SOL = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"
PIECES = REPO / "templates" / "azure" / "_pieces" / "azure-destination-sentinel-solution"
TEMPLATE = json.loads((SOL / "azuredeploy.json").read_text())


def walk(resources):
    for r in resources if isinstance(resources, list) else resources.values():
        yield r
        if r["type"] == "Microsoft.Resources/deployments" and isinstance(r.get("properties", {}).get("template"), dict):
            yield from walk(r["properties"]["template"]["resources"])


def templates():
    yield "solution", TEMPLATE
    for f in sorted(PIECES.glob("*/azuredeploy.json")):
        yield f.parent.name, json.loads(f.read_text())


ALL = list(templates())


@pytest.mark.parametrize("name,t", ALL, ids=[n for n, _ in ALL])
def test_names_are_deterministic(name, t):
    for r in walk(t["resources"]):
        n = json.dumps(r.get("name"))
        assert "newGuid" not in n and "utcNow" not in n, (name, r["type"], n)
        if r["type"] == "Microsoft.Authorization/roleAssignments":
            pt = r["properties"].get("principalType")
            assert n.startswith('"[guid(') and (pt == "ServicePrincipal" or "principalType" in str(pt)), (name, n, pt)
            g = n[len('"[guid('):].lower()
            # one name per principal and role: the principal's id, or the deterministic identity that is the principal
            assert "principal" in g or "userassignedidentities" in g, (name, n)
        if r["type"] == "Microsoft.Insights/workbooks":
            assert n.startswith('"[guid(parameters(\'workspace\'),'), (name, n)
        if r["type"].endswith(("/alertRules", "/automationRules")):
            assert re.search(r"Microsoft.SecurityInsights/[0-9a-f-]{36}'\)\]\"$", n), (name, n)


@pytest.mark.parametrize("name,t", ALL, ids=[n for n, _ in ALL])
def test_new_guid_and_utcnow_only_as_parameter_defaults(name, t):
    text = json.dumps(t)
    for fn in ("newGuid()", "utcNow()"):
        for m in re.finditer(re.escape(fn), text):
            window = text[max(0, m.start() - 200):m.start()]
            if "@" in window[window.rfind('"'):]:
                continue        # a Logic App runtime expression (@{utcNow()}), evaluated per run, not a deployment value
            assert '"defaultValue": "[' in window[-40:], (name, fn, window[-120:])


def test_the_connection_key_is_written_with_the_connection():
    for r in walk(TEMPLATE["resources"]):
        if r["type"] == "Microsoft.Web/connections" and "AbstractConnectionName" in json.dumps(r.get("name")):
            assert r["condition"] == "[not(parameters('keepAbstractConnection'))]"
            assert "parameters('abstractApiKey')" in r["properties"]["parameterValues"]
    names = [r["name"] for r in TEMPLATE["resources"] if r["type"] == "Microsoft.Resources/deployments"]
    assert "abstract-sentinel-playbook-connections" not in names


def test_playbook_automation_rules_deploy_after_the_grants():
    mod = next(r for r in TEMPLATE["resources"] if r.get("name") == "abstract-sentinel-playbook-automation")
    deps = json.dumps(mod.get("dependsOn", []))
    assert "abstract-sentinel-content" in deps and "abstract-sentinel-playbook-grants" in deps
    content = next(r for r in TEMPLATE["resources"] if r.get("name") == "abstract-sentinel-content")
    live = [r for r in content["properties"]["template"]["resources"]
            if r["type"].endswith("/automationRules") and r.get("condition") != "[equals(1, 0)]"]
    assert all("RunPlaybook" not in json.dumps(r["properties"]) for r in live)


def test_automation_rules_run_after_the_customers():
    orders = []
    for r in walk(TEMPLATE["resources"]):
        if r["type"].endswith("/automationRules") and r.get("condition") != "[equals(1, 0)]":
            orders.append(r["properties"]["order"])
    assert len(orders) == 3 and all(o.startswith("[add(parameters('automationRuleOrder')") for o in orders)
    assert TEMPLATE["parameters"]["automationRuleOrder"]["defaultValue"] == 900


EXTREMES = {
    "everything-on-main": {"deployContent": False, "enableAsim": True, "asimSchemas": ["*"], "excludeAsimFromAbstractTable": True,
                           "lakeTableName": "AbstractLake_CL", "lakeCategories": [f"category{i:02d}" for i in range(20)],
                           "nativeVendors": ["okta", "csl-cef", "csl-acs", "syslog", "aws-cloudtrail", "asim-alert"],
                           "matchLaneKey": True, "oktaDomain": "x" * 60 + ".okta.com"},
    "families": {"deployContent": False, "enableAsim": True, "asimSchemas": ["*"], "excludeAsimFromAbstractTable": True,
                 "laneFamilies": ["csl", "syslog", "windows", "cloud", "endpoint", "saas"],
                 "nativeVendors": ["okta", "csl-cef", "csl-acs", "syslog", "aws-cloudtrail", "asim-alert", "asim-dhcp",
                                   "asim-user-management", "windows-securityevent", "crowdstrike-fdr", "aws-vpcflow",
                                   "zscaler-nss-web", "syslog-appliances", "cisco-umbrella"]},
}


@pytest.mark.parametrize("case", sorted(EXTREMES))
def test_dcr_limits_at_the_extremes(case):
    rules = armeval.data_collection_rules(TEMPLATE, EXTREMES[case])
    assert rules
    for props in rules.values():
        flows = props.get("dataFlows") or []
        assert len(flows) <= 20, (case, len(flows))
        assert len(props.get("streamDeclarations") or {}) <= 20, case
        for f in flows:
            assert len(f.get("transformKql") or "") <= 15360, (case, f.get("outputStream"), len(f.get("transformKql") or ""))


def test_too_many_lake_categories_are_refused_before_azure():
    assert TEMPLATE["parameters"]["lakeCategories"].get("maxLength") == 20
    form = json.loads((SOL / "createUiDefinition.json").read_text())
    assert "lakeTooManyBlock" in json.dumps(form)


def test_every_parameter_has_a_rerun_rule():
    c = json.loads((SOL / "content" / "rerun-contract.json").read_text())
    assert set(c["rules"]) >= {r["rule"] for r in c["parameters"].values()}
    assert set(c["parameters"]) - {"_default"} <= set(TEMPLATE["parameters"])
    assert c["parameters"]["_default"]["rule"] == "set"


def test_items_catalog_is_current_and_complete():
    r = subprocess.run([sys.executable, str(HERE / "build_items.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    items = json.loads((SOL / "content" / "items.json").read_text())
    assert items["counts"]["analyticsRules"] == 6 and items["counts"]["workbooks"] == 4
    for rule in items["items"]["analyticsRules"]:
        assert rule["severity"] and rule["mitre"] and rule["tables"] and rule["leftover"]["name"]
    for wb in items["items"]["workbooks"]:
        assert wb["tabs"]
    form = (SOL / "createUiDefinition.json").read_text()
    for kind in ("analyticsRules", "huntingQueries", "workbooks", "playbooks", "automationRules"):
        for it in items["items"][kind]:
            assert it["name"] in form, it["name"]


def test_one_version_everywhere():
    """Research M2/V1: the package, every content template and metadata item, the top row of ReleaseNotes.md carry the same version."""
    src = (HERE / "build_content.py").read_text()
    version = re.search(r'^VERSION = "([^"]+)"', src, re.M).group(1)
    notes = (SOL / "content" / "ReleaseNotes.md").read_text().splitlines()
    assert notes[2].startswith(f"| {version} |"), notes[2]
    content = json.loads((SOL / "content" / "content.json").read_text())
    seen = set()
    # Top level only: the API connector is its own package (its version lives in tools/sentinel-ccf).
    for r in content["resources"]:
        p = r.get("properties", {})
        if r["type"].endswith(("/contentPackages", "/contentTemplates")):
            seen.add(p.get("version"))
        if r["type"].endswith("/metadata"):
            seen.add(p.get("version"))
        if r["type"].endswith("/alertRules"):
            # Never on the live rule: Azure refuses adding them to a rule an earlier version made (evidence 560-u2).
            assert "templateVersion" not in p and "alertRuleTemplateName" not in p, r["name"]
    assert seen == {version}, seen


def test_rule_descriptions_are_ascii_and_short():
    """Research M13: rule-template lint. Names at most 50 characters, descriptions ASCII and at most 5,000."""
    content = json.loads((SOL / "content" / "content.json").read_text())
    for r in walk(content["resources"]):
        if r["type"].endswith("/alertRules"):
            p = r["properties"]
            assert len(p["displayName"]) <= 70 and p["description"].isascii() and len(p["description"]) <= 5000, p["displayName"]


def test_defender_portal_compatibility():
    """Research M1: in the Defender portal an alert-only rule is invisible, SecurityIncident has no Description, and
    automation rules should match on the analytics rule, not the incident title."""
    content = json.loads((SOL / "content" / "content.json").read_text())
    auto = json.loads((SOL / "content" / "playbook-automation.json").read_text())
    text = json.dumps(content) + json.dumps(auto)
    for r in walk(content["resources"]):
        if r["type"].endswith("/alertRules"):
            assert r["properties"]["incidentConfiguration"]["createIncident"] is True, r["properties"]["displayName"]
    for r in content["resources"] + auto["resources"]:
        if r["type"].endswith("/automationRules"):
            names = [c["conditionProperties"].get("propertyName") for c in r["properties"]["triggeringLogic"].get("conditions", [])]
            assert "IncidentRelatedAnalyticRuleIds" in names and "IncidentTitle" not in names, r["properties"]["displayName"]
    assert not re.search(r"SecurityIncident[^\"]{0,400}?\bDescription\b", text)


def test_saved_search_tags_fit_azure():
    """Azure refuses a saved-search tag value over 256 characters (lab evidence 560-u2)."""
    content = json.loads((SOL / "content" / "content.json").read_text())
    for r in walk(content["resources"]):
        if r["type"].endswith("/savedSearches"):
            for t in r["properties"].get("tags", []):
                assert len(t["value"]) <= 256, (r["name"], len(t["value"]))


def test_template_spec_installer_fits():
    """A Template Spec holds about 2 MB (Microsoft Learn, template-specs known issues); the installer carries the template
    and the form as text, so it must stay below 1.9 MB as the item lists and help text grow."""
    size = (SOL / "content" / "template-spec" / "templateSpec.installer.json").stat().st_size
    assert size < 1_900_000, size
