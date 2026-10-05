import json
import shutil

import pytest
import yaml

from tools.templates import generate, lint, params
from tools.templates.model import ContractError, load_all, load_template

HUB = ("azure", "azure-source-fixture-hub")


def _arm_only(tree):
    """The hub fixture re-authored as a content-pack ARM source: mainTemplate.json, no Bicep."""
    folder = tree / HUB[0] / HUB[1]
    shutil.copy(folder / "azuredeploy.json", folder / "mainTemplate.json")
    (folder / "main.bicep").unlink()
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["formats"] = ["arm", "portal-ui", "script"]
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    return folder


def test_arm_without_bicep_validates_through_main_template(tree):
    folder = _arm_only(tree)
    t = load_template(folder)
    assert params.check(t) == []
    assert "bicep-lint" not in [c[0] for c in lint.commands(t)]
    assert "arm-ttk" in [c[0] for c in lint.commands(t)]


def test_generate_copies_main_template_byte_for_byte(tree):
    folder = _arm_only(tree)
    (folder / "mainTemplate.json").write_text(json.dumps({"parameters": {}, "outputs": {}}) + "\n")
    t = load_template(folder)
    assert generate.expected_files(t)["azuredeploy.json"] == (folder / "mainTemplate.json").read_text()


def test_arm_with_neither_source_is_rejected(tree):
    folder = _arm_only(tree)
    (folder / "mainTemplate.json").unlink()
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("arm needs the bicep format or an authored mainTemplate.json" in p for p in e.value.problems)


def test_both_sources_is_rejected(tree):
    folder = tree / HUB[0] / HUB[1]
    shutil.copy(folder / "azuredeploy.json", folder / "mainTemplate.json")
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("two sources" in p for p in e.value.problems)
