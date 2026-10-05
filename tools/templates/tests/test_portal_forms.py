import json

import pytest

from tools.templates import links, params
from tools.templates.model import ContractError, load_all, load_template

SUB = ("azure", "azure-source-fixture-sub")
RG = ("azure", "azure-source-fixture-hub")


def _sub(tree):
    return tree / SUB[0] / SUB[1]


def _arm(folder):
    return json.loads((folder / "azuredeploy.json").read_text())


def test_subscription_fixture_validates(tree):
    t = load_template(_sub(tree))
    assert params.check(t, arm=_arm(t.path)) == []
    assert params.portal_form(t).name == "uiFormDefinition.json"
    assert params.portal_outputs(params.portal_form(t)) == {"hubId"}


def test_resource_group_form_is_createuidefinition(tree):
    t = load_template(tree / RG[0] / RG[1])
    assert params.portal_form(t).name == "createUiDefinition.json"
    assert params.portal_outputs(params.portal_form(t)) == {"eventHubName", "location"}


def test_wrong_form_file_for_scope_names_the_right_one(tree):
    folder = _sub(tree)
    (folder / "uiFormDefinition.json").rename(folder / "createUiDefinition.json")
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("uiFormDefinition.json" in p and "scope subscription" in p for p in e.value.problems)


def _edit_form(folder, fn):
    p = folder / "uiFormDefinition.json"
    doc = json.loads(p.read_text())
    fn(doc["view"]["outputs"])
    p.write_text(json.dumps(doc, indent=2))


def test_wrong_kind_is_a_problem(tree):
    folder = _sub(tree)
    _edit_form(folder, lambda o: o.update(kind="ResourceGroup"))
    problems = params.check(load_template(folder), arm=_arm(folder))
    assert any("outputs.kind" in p and "'Subscription'" in p for p in problems)


def test_missing_required_kind_field_is_a_problem(tree):
    folder = _sub(tree)
    _edit_form(folder, lambda o: o.pop("subscriptionId"))
    problems = params.check(load_template(folder), arm=_arm(folder))
    assert any("subscriptionId" in p and "requires" in p for p in problems)


def test_deploy_links_use_the_scope_bound_form_parameter(tree):
    assert "/uiFormDefinitionUri/" in links.deploy_to_azure(load_template(_sub(tree)))
    assert "uiFormDefinition.json" in links.deploy_to_azure(load_template(_sub(tree)))
    rg = links.deploy_to_azure(load_template(tree / RG[0] / RG[1]))
    assert "/createUIDefinitionUri/" in rg and "uiFormDefinitionUri" not in rg
