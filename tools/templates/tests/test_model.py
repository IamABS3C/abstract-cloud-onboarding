from pathlib import Path

import pytest
import yaml

from tools.templates.model import ContractError, load_all, load_template


def edit(folder: Path, **changes) -> None:
    p = folder / "template.yml"
    data = yaml.safe_load(p.read_text())
    data.update(changes)
    p.write_text(yaml.safe_dump(data, sort_keys=False))


def test_loads_all_four_fixtures_and_ignores_old_layout(tree):
    ids = sorted(t.id for t in load_all(tree))
    assert ids == ["aws-source-fixture-bucket", "azure-source-fixture-hub", "azure-source-fixture-sub", "gcp-source-fixture-topic"]


def test_parameters_are_typed(tree):
    t = load_template(tree / "azure" / "azure-source-fixture-hub")
    p = {x.name: x for x in t.parameters}
    assert p["eventHubName"].required is True and p["location"].required is False
    assert p["eventHubName"].example == "abstract-logs"


def test_id_must_equal_folder(tree):
    edit(tree / "azure" / "azure-source-fixture-hub", id="azure-source-other-name")
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("azure-source-fixture-hub" in p and "folder" in p for p in e.value.problems)


def test_cloud_and_role_must_match_id(tree):
    edit(tree / "aws" / "aws-source-fixture-bucket", role="access")
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("role" in p and "aws-source-fixture-bucket" in p for p in e.value.problems)


def test_schema_violation_is_reported(tree):
    edit(tree / "gcp" / "gcp-source-fixture-topic", role="sink")
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("gcp-source-fixture-topic" in p for p in e.value.problems)


def test_title_has_at_most_ten_words(tree):
    edit(tree / "gcp" / "gcp-source-fixture-topic", title="One two three four five six seven eight nine ten eleven")
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("ten words" in p for p in e.value.problems)


def test_a_ten_word_outcome_and_method_title_passes(tree):
    edit(tree / "gcp" / "gcp-source-fixture-topic", title="Fixture logs to Abstract: new topic and pull subscription")
    assert any(t.title.startswith("Fixture logs to Abstract") for t in load_all(tree))


def test_format_must_belong_to_cloud(tree):
    edit(tree / "gcp" / "gcp-source-fixture-topic", formats=["terraform", "portal-ui"])
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("portal-ui" in p for p in e.value.problems)


def test_authored_file_must_exist(tree):
    (tree / "aws" / "aws-source-fixture-bucket" / "deploy.sh").unlink()
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("deploy.sh" in p for p in e.value.problems)


def test_depends_on_must_exist(tree):
    edit(tree / "azure" / "azure-source-fixture-hub", depends_on=["azure-foundation-missing"])
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("azure-foundation-missing" in p for p in e.value.problems)


def test_output_mapping_must_name_a_declared_output(tree):
    edit(tree / "gcp" / "gcp-source-fixture-topic",
         abstract={"integration": "google_cloud_pub_sub", "parameters_from_outputs": {"subscription_id": "outputs.nope"}})
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("outputs.nope" in p for p in e.value.problems)


def test_all_problems_reported_together(tree):
    edit(tree / "azure" / "azure-source-fixture-hub", id="azure-source-wrong")
    edit(tree / "gcp" / "gcp-source-fixture-topic", role="sink")
    with pytest.raises(ContractError) as e:
        load_all(tree)
    joined = "\n".join(e.value.problems)
    assert "azure-source-fixture-hub" in joined and "gcp-source-fixture-topic" in joined


def test_malformed_yaml_is_reported_as_contract_error(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    (folder / "template.yml").write_text("id: [unclosed")
    with pytest.raises(ContractError) as e:
        load_template(folder)
    assert any("azure-source-fixture-hub" in p and "not valid YAML" in p for p in e.value.problems)


def test_title_may_name_abstract(tree):
    """Titles say what reaches Abstract (spec 2026-10-07 guided setup, section 4)."""
    edit(tree / "azure" / "azure-source-fixture-hub", title="Fixture hub to Abstract")
    assert any(t.title == "Fixture hub to Abstract" for t in load_all(tree))


def test_title_must_start_with_capital_letter(tree):
    edit(tree / "azure" / "azure-source-fixture-hub", title="fixture hub source")
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("start with a capital letter" in p for p in e.value.problems)


def test_duplicate_parameter_name_is_reported(tree):
    edit(tree / "azure" / "azure-source-fixture-hub",
         parameters=[
             {"name": "eventHubName", "type": "string", "required": True,
              "description": "Event Hub name", "example": "abstract-logs"},
             {"name": "eventHubName", "type": "string", "required": False,
              "description": "Duplicate name"},
         ])
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("declared twice" in p for p in e.value.problems)


def test_launch_stack_requires_cloudformation_format(tree):
    edit(tree / "aws" / "aws-source-fixture-bucket", formats=["launch-stack", "script"])
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("launch-stack needs the cloudformation format" in p for p in e.value.problems)


def test_secret_parameter_must_not_carry_an_example(tree):
    edit(tree / "azure" / "azure-source-fixture-hub",
         parameters=[{"name": "sasToken", "type": "string", "required": True,
                      "description": "A shared access signature", "secret": True,
                      "example": "sv=2021&sig=realvalue"}])
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("sasToken" in p and "secret" in p and "example" in p for p in e.value.problems)


def test_secret_parameter_must_not_carry_a_default(tree):
    edit(tree / "azure" / "azure-source-fixture-hub",
         parameters=[{"name": "sasToken", "type": "string", "required": False,
                      "description": "A shared access signature", "secret": True,
                      "default": "sv=2021&sig=realvalue"}])
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("sasToken" in p and "secret" in p and "default" in p for p in e.value.problems)


def test_securestring_parameter_must_not_carry_an_example_or_default(tree):
    edit(tree / "azure" / "azure-source-fixture-hub",
         parameters=[{"name": "apiKey", "type": "securestring", "required": True,
                      "description": "An API key", "example": "AKIAREALVALUE"}])
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("apiKey" in p and "securestring" in p and "example" in p for p in e.value.problems)


def test_non_secret_parameter_may_still_carry_an_example(tree):
    t = load_template(tree / "azure" / "azure-source-fixture-hub")
    assert any(p.example is not None and not p.secret for p in t.parameters)


def test_legacy_dir_is_silently_ignored(tree, monkeypatch):
    """A folder listed in LEGACY_DIRS has no template.yml, is not reported as a problem and does not
    load as a template. The real list is empty since 1D, so the test lists one for itself."""
    from tools.templates import model
    monkeypatch.setattr(model, "LEGACY_DIRS", {("gcp", "oldlayout")})
    (tree / "gcp" / "oldlayout").mkdir()
    ids = {t.id for t in load_all(tree)}
    assert "oldlayout" not in ids and len(load_all(tree)) == 4


def test_unknown_folder_with_no_template_yml_is_a_problem(tree):
    """A folder that is neither a real template (template.yml) nor a known pre-cutover
    LEGACY_DIRS folder must not vanish silently -- it is reported."""
    folder = tree / "gcp" / "gcp-source-misnamed"
    folder.mkdir()
    (folder / "template.yaml").write_text("id: gcp-source-misnamed\n")  # wrong extension
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("gcp-source-misnamed" in p for p in e.value.problems)


def test_underscore_shared_folder_is_not_a_problem(tree):
    """templates/<cloud>/_modules and _snippets carry no template.yml by design."""
    (tree / "gcp" / "_modules").mkdir()
    load_all(tree)  # must not raise


def test_arm_format_requires_bicep_format(tree):
    edit(tree / "azure" / "azure-source-fixture-hub", formats=["arm", "portal-ui", "script"])
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("arm" in p and "bicep" in p for p in e.value.problems)


def test_rich_verify_prerequisites_and_cost_load(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    edit(folder, verify=[{"check": "Hubs exist", "command": "az eventhubs eventhub list", "healthy": "Three hubs"}, "az group show"],
         prerequisites=["Register Microsoft.EventHub"], cost="Per throughput unit",
         when_to_use="You stream Azure logs", when_not_to_use="You already have a hub")
    t = load_template(folder)
    assert t.raw["verify"][0]["check"] == "Hubs exist"


def test_verify_object_without_check_is_rejected(tree):
    edit(tree / "azure" / "azure-source-fixture-hub", verify=[{"healthy": "x"}])
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("verify/0" in p for p in e.value.problems)



def test_review_placeholder_is_rejected(tree):
    edit(tree / "azure" / "azure-source-fixture-hub", never_touches=["REVIEW: fill in"])
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("never_touches/0" in p and "REVIEW:" in p for p in e.value.problems)


def test_every_real_aws_abstract_integration_is_a_known_integration():
    """abstract.integration on an AWS template names the Abstract integration it feeds, by its id
    in the Launchpad's integration truth file (read from the platform's own GET /v1/integrations)
    with `default.` and the version stripped. A name that is not there is invented, so it is
    refused here rather than trusted. The file covers the AWS integrations only."""
    import json
    from pathlib import Path
    from tools.templates.model import load_all
    repo = Path(__file__).resolve().parents[3]
    truth = json.loads((repo / "tools" / "launchpad" / "data" / "integration-truth.json").read_text())
    known = {k.removeprefix("default.").rsplit(".", 1)[0] for k in truth["integrations"]}
    named = {t.id: t.raw["abstract"]["integration"] for t in load_all(repo / "templates") if t.cloud == "aws" and t.raw.get("abstract")}
    assert named, "no AWS template names an integration: the gate would check nothing"
    assert {tid: i for tid, i in named.items() if i not in known} == {}
