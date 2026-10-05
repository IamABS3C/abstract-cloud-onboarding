import json
from pathlib import Path

import pytest
import yaml

from tools.templates import params
from tools.templates.model import load_template
from tools.templates.tests.conftest import need


def arm_of(folder: Path) -> dict:
    return json.loads((folder / "azuredeploy.json").read_text())


def test_fixtures_agree(tree):
    for cloud, tid in [("azure", "azure-source-fixture-hub"), ("aws", "aws-source-fixture-bucket"),
                       ("gcp", "gcp-source-fixture-topic")]:
        t = load_template(tree / cloud / tid)
        arm = arm_of(t.path) if cloud == "azure" else None
        assert params.check(t, arm=arm) == [], tid


def test_readers():
    assert params.from_arm({"parameters": {"a": {"type": "SecureString"}, "b": {"type": "int", "defaultValue": 1}}}) == {
        "a": params.SourceParam("a", "securestring", True), "b": params.SourceParam("b", "int", False)}


def test_missing_in_contract(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    cfn = folder / "template.yaml"
    cfn.write_text(cfn.read_text().replace("Parameters:\n", "Parameters:\n  QueueName:\n    Type: String\n", 1))
    problems = params.check(load_template(folder))
    assert any("QueueName" in p and "template.yaml" in p and "not declared" in p for p in problems)


def test_missing_in_source(tree):
    folder = tree / "gcp" / "gcp-source-fixture-topic"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["parameters"].append({"name": "region", "type": "string", "required": True, "description": "Region"})
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    problems = params.check(load_template(folder))
    assert any("region" in p and "variables.tf" in p for p in problems)


def test_required_mismatch(tree):
    folder = tree / "gcp" / "gcp-source-fixture-topic"
    tf = folder / "variables.tf"
    tf.write_text(tf.read_text().replace('  default     = "abstract-logs"\n', ""))
    problems = params.check(load_template(folder))
    assert any("topic_name" in p and "required" in p for p in problems)


def test_type_mismatch(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    arm = arm_of(folder)
    arm["parameters"]["eventHubName"]["type"] = "int"
    problems = params.check(load_template(folder), arm=arm)
    assert any("eventHubName" in p and "type" in p for p in problems)


def test_portal_form_missing_required_output(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    ui = folder / "createUiDefinition.json"
    data = json.loads(ui.read_text())
    del data["parameters"]["outputs"]["eventHubName"]
    ui.write_text(json.dumps(data))
    problems = params.check(load_template(folder), arm=arm_of(folder))
    assert any("eventHubName" in p and "createUiDefinition.json" in p for p in problems)


def test_portal_form_names_unknown_parameter(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    ui = folder / "createUiDefinition.json"
    data = json.loads(ui.read_text())
    data["parameters"]["outputs"]["ghost"] = "[basics('ghost')]"
    ui.write_text(json.dumps(data))
    problems = params.check(load_template(folder), arm=arm_of(folder))
    assert any("ghost" in p for p in problems)


def test_deploy_script_must_use_the_parameters_file(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    (folder / "deploy.sh").write_text("#!/usr/bin/env bash\naws cloudformation deploy --stack-name x --template-file template.yaml\n")
    problems = params.check(load_template(folder))
    assert any("deploy.sh" in p and "parameters.example.json" in p for p in problems)


def test_compiled_bicep_matches_contract(tree):
    need("az")
    t = load_template(tree / "azure" / "azure-source-fixture-hub")
    assert params.check(t) == []


def test_arm_output_not_declared_is_caught(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    arm = arm_of(folder)
    arm["outputs"]["ghost"] = {"type": "string", "value": "x"}
    problems = params.check(load_template(folder), arm=arm)
    assert any("ghost" in p and "main.bicep" in p and "not declared" in p for p in problems)


def test_declared_output_missing_from_arm_is_caught(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["outputs"].append("consumerGroup")
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    problems = params.check(load_template(folder), arm=arm_of(folder))
    assert any("consumerGroup" in p and "main.bicep" in p and "missing" in p for p in problems)


def test_cfn_output_not_declared_is_caught(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    cfn = folder / "template.yaml"
    cfn.write_text(cfn.read_text() + "  BucketArn:\n    Value: dummy\n")
    problems = params.check(load_template(folder))
    assert any("BucketArn" in p and "template.yaml" in p and "not declared" in p for p in problems)


def test_tf_output_not_declared_is_caught(tree):
    folder = tree / "gcp" / "gcp-source-fixture-topic"
    tf = folder / "main.tf"
    tf.write_text(tf.read_text() + '\noutput "ghost" { value = "x" }\n')
    problems = params.check(load_template(folder))
    assert any("ghost" in p and "outputs.tf" in p and "not declared" in p for p in problems)


def test_declared_output_missing_from_tf_is_caught(tree):
    folder = tree / "gcp" / "gcp-source-fixture-topic"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["outputs"].append("subscription_id")
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    problems = params.check(load_template(folder))
    assert any("subscription_id" in p and "outputs.tf" in p and "missing" in p for p in problems)


def test_tf_outputs_reader_scans_every_tf_file(tmp_path):
    (tmp_path / "main.tf").write_text('output "a" { value = 1 }\n')
    (tmp_path / "outputs.tf").write_text('output "b" { value = 2 }\n')
    assert params.tf_outputs(tmp_path) == {"a", "b"}


def test_cfn_outputs_reader(tmp_path):
    f = tmp_path / "template.yaml"
    f.write_text("Outputs:\n  QueueArn:\n    Value: !GetAtt Queue.Arn\n")
    assert params.cfn_outputs(f) == {"QueueArn"}


def test_arm_outputs_reader():
    assert params.arm_outputs({"outputs": {"a": {"type": "string"}}}) == {"a"}


def test_cfn_type_ssm_list_parameter_is_array():
    assert params._cfn_type("AWS::SSM::Parameter::Value<List<String>>") == "array"
    assert params._cfn_type("AWS::SSM::Parameter::Value<String>") == "string"
    assert params._cfn_type("List<String>") == "array"
    assert params._cfn_type("CommaDelimitedList") == "array"
    assert params._cfn_type("String") == "string"


def _azure_with_example(tree, text):
    folder = tree / "azure" / "azure-source-fixture-hub"
    (folder / "examples").mkdir()
    (folder / "examples" / "hybrid.parameters.json").write_text(text)
    return folder


def test_example_profile_that_is_valid_passes(tree):
    folder = _azure_with_example(tree, json.dumps({"parameters": {"eventHubName": {"value": "x"}}}))
    assert params.check(load_template(folder), arm=arm_of(folder)) == []


def test_example_profile_with_jsonc_comment_is_refused(tree):
    folder = _azure_with_example(tree, '{\n  // pick a hub\n  "parameters": {}\n}\n')
    problems = params.check(load_template(folder), arm=arm_of(folder))
    assert any("examples/hybrid.parameters.json is not strict JSON (JSONC comments are not allowed)" in p
               for p in problems)


def test_example_profile_with_unknown_parameter_is_refused(tree):
    folder = _azure_with_example(tree, json.dumps({"parameters": {"nope": {"value": 1}}}))
    problems = params.check(load_template(folder), arm=arm_of(folder))
    assert any("examples/hybrid.parameters.json sets 'nope', which is not a parameter" in p for p in problems)


def _secret_hub(tree, kind, value):
    """The fixture hub with eventHubName made secret (kind "secret") or securestring, and an
    example profile setting it to value."""
    folder = tree / "azure" / "azure-source-fixture-hub"
    data = yaml.safe_load((folder / "template.yml").read_text())
    p = next(p for p in data["parameters"] if p["name"] == "eventHubName")
    p.pop("example", None)
    arm = arm_of(folder)
    if kind == "secret":
        p["secret"] = True
    else:
        p["type"] = "securestring"
        arm["parameters"]["eventHubName"]["type"] = "securestring"
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    (folder / "examples").mkdir()
    (folder / "examples" / "team.parameters.json").write_text(
        json.dumps({"parameters": {"eventHubName": value}}))
    return params.check(load_template(folder), arm=arm)


@pytest.mark.parametrize("kind", ["secret", "securestring"])
@pytest.mark.parametrize("value", [{"value": "https://hooks.example.test/T000/B000/abcdefabcdef"},
                                   {"value": "real-but-<partly>-placeholder"}, {"value": ""},
                                   {"value": 42}, "bare-string-not-an-entry"])
def test_example_profile_publishing_a_secret_value_is_refused(tree, kind, value):
    problems = _secret_hub(tree, kind, value)
    assert any(f"examples/team.parameters.json sets 'eventHubName', which is {kind}" in p for p in problems), problems


@pytest.mark.parametrize("kind", ["secret", "securestring"])
@pytest.mark.parametrize("value", [
    {"reference": {"keyVault": {"id": "/subscriptions/<sub>/resourceGroups/<rg>/providers/Microsoft.KeyVault/vaults/<kv>"},
                   "secretName": "abstract-webhook"}},
    {"value": "<your-failure-webhook-url>"}])
def test_example_profile_may_reference_a_key_vault_or_hold_a_placeholder_for_a_secret(tree, kind, value):
    assert _secret_hub(tree, kind, value) == []


# --- AWS example profiles are AWS CLI parameter files: [{ParameterKey, ParameterValue}] ----------
# Until Part 1C this read only the Azure {"parameters": {...}} shape, and a CFN list yielded no
# entries, so nothing in an AWS example was checked at all.

AWS = ("aws", "aws-source-fixture-bucket")


def _with_example(tree, cloud_tid, doc, name="default.parameters.json"):
    folder = tree / cloud_tid[0] / cloud_tid[1]
    (folder / "examples").mkdir(exist_ok=True)
    (folder / "examples" / name).write_text(doc if isinstance(doc, str) else json.dumps(doc))
    arm = arm_of(folder) if cloud_tid[0] == "azure" else None
    return params.check(load_template(folder), arm=arm)


def test_aws_example_in_the_cli_shape_passes(tree):
    assert _with_example(tree, AWS, [{"ParameterKey": "BucketName", "ParameterValue": "logs"},
                                     {"ParameterKey": "NamePrefix", "ParameterValue": "abstract"}]) == []


def test_aws_example_setting_an_undeclared_key_is_refused(tree):
    problems = _with_example(tree, AWS, [{"ParameterKey": "BucketName", "ParameterValue": "logs"},
                                         {"ParameterKey": "SourceType", "ParameterValue": "CloudTrail"}])
    assert any("examples/default.parameters.json sets 'SourceType', which is not a parameter" in p
               for p in problems), problems


@pytest.mark.parametrize("doc,why", [
    ({"parameters": {"BucketName": {"value": "logs"}}}, "must be a list"),
    ([["BucketName", "logs"]], "entry 0"),
    ([{"ParameterKey": "BucketName"}], "entry 0"),
    ([{"ParameterKey": "BucketName", "ParameterValue": 5}], "entry 0"),
    ([{"ParameterKey": "BucketName", "ParameterValue": "a", "UsePreviousValue": True}], "entry 0"),
    ([{"ParameterKey": "BucketName", "ParameterValue": "a"}, {"ParameterKey": "BucketName", "ParameterValue": "b"}],
     "'BucketName' twice"),
])
def test_aws_example_in_any_other_shape_is_refused(tree, doc, why):
    problems = _with_example(tree, AWS, doc)
    assert any("examples/default.parameters.json" in p and why in p for p in problems), problems


@pytest.mark.parametrize("doc", [[{"ParameterKey": "eventHubName", "ParameterValue": "x"}], {"eventHubName": "x"},
                                 {"parameters": ["eventHubName"]}])
def test_azure_example_not_in_the_arm_shape_is_refused(tree, doc):
    problems = _with_example(tree, ("azure", "azure-source-fixture-hub"), doc, "hybrid.parameters.json")
    assert any("examples/hybrid.parameters.json" in p and "parameters" in p for p in problems), problems


def _secret_bucket(tree, value):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    data = yaml.safe_load((folder / "template.yml").read_text())
    p = next(p for p in data["parameters"] if p["name"] == "BucketName")
    p.pop("example", None)
    p["type"] = "securestring"
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    cfn = folder / "template.yaml"
    cfn.write_text(cfn.read_text().replace("  BucketName:\n    Type: String\n", "  BucketName:\n    Type: String\n    NoEcho: true\n"))
    return _with_example(tree, AWS, [{"ParameterKey": "BucketName", "ParameterValue": value}])


@pytest.mark.parametrize("value", ["REPLACE_WITH_EXTERNAL_ID", "real-secret", "", "<partly>-real"])
def test_aws_example_publishing_a_securestring_value_is_refused(tree, value):
    problems = _secret_bucket(tree, value)
    assert any("examples/default.parameters.json sets 'BucketName', which is securestring" in p and "<placeholder>" in p
               for p in problems), problems


def test_aws_example_may_hold_a_placeholder_for_a_securestring(tree):
    assert _secret_bucket(tree, "<BucketName>") == []


# --- an AWS template that is Terraform only reads terraform.tfvars, like a GCP one --------------

def _tf_only_aws(tree, deploy_reads):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["formats"] = ["terraform", "script"]
    data["parameters"] = [{"name": "bucket_name", "type": "string", "required": True, "description": "Bucket",
                           "example": "acme-security-logs"}]
    data["outputs"] = ["queue_arn"]
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    (folder / "template.yaml").unlink()
    (folder / "terraform").mkdir()
    (folder / "terraform" / "variables.tf").write_text('variable "bucket_name" {\n  type = string\n}\n')
    (folder / "terraform" / "main.tf").write_text('output "queue_arn" {\n  value = var.bucket_name\n}\n')
    (folder / "deploy.sh").write_text(f"#!/usr/bin/env bash\nterraform -chdir=terraform apply -var-file=../{deploy_reads}\n")
    return folder


def test_terraform_only_aws_deploy_script_must_read_terraform_tfvars(tree):
    folder = _tf_only_aws(tree, "parameters.example.json")
    assert any("deploy.sh must read terraform.tfvars" in p for p in params.check(load_template(folder)))
    (folder / "deploy.sh").write_text("#!/usr/bin/env bash\nterraform -chdir=terraform apply -var-file=../terraform.tfvars\n")
    assert params.check(load_template(folder)) == []


def test_aws_template_with_cloudformation_still_reads_the_parameters_file(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    (folder / "deploy.sh").write_text("#!/usr/bin/env bash\naws cloudformation deploy --template-file template.yaml # terraform.tfvars\n")
    assert any("deploy.sh must read parameters.example.json" in p for p in params.check(load_template(folder)))


def test_terraform_only_aws_template_generates_a_tfvars_example_not_a_cfn_parameters_file(tree):
    from tools.templates import generate
    folder = _tf_only_aws(tree, "terraform.tfvars")
    files = generate.expected_files(load_template(folder))
    assert files["terraform.tfvars.example"] == 'bucket_name = "acme-security-logs"\n'
    assert "parameters.example.json" not in files


def test_script_only_aws_template_generates_no_parameters_file(tree):
    from tools.templates import generate
    folder = tree / "aws" / "aws-source-fixture-bucket"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["formats"] = ["script"]
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    files = generate.expected_files(load_template(folder))
    assert set(files) == {"README.md"}
