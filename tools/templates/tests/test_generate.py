import json
from pathlib import Path
from urllib.parse import unquote

import yaml

from tools.templates import generate, links
from tools.templates.model import load_template
from tools.templates.tests.conftest import need


def test_links_point_at_the_mirror_on_main(tree):
    t = load_template(tree / "gcp" / "gcp-source-fixture-topic")
    url = links.cloud_shell(t)
    assert "cloudshell_git_repo=https://github.com/IamABS3C/abstract-cloud-templates" in url
    assert "cloudshell_git_branch=main" in url
    assert "cloudshell_workspace=templates/gcp/gcp-source-fixture-topic" in url
    az = load_template(tree / "azure" / "azure-source-fixture-hub")
    d = unquote(links.deploy_to_azure(az))
    assert "raw.githubusercontent.com/IamABS3C/abstract-cloud-templates/main/templates/azure/azure-source-fixture-hub/azuredeploy.json" in d
    assert "createUiDefinition.json" in d


def test_aws_parameters_example_is_cli_format(tree):
    files = generate.expected_files(load_template(tree / "aws" / "aws-source-fixture-bucket"))
    assert json.loads(files["parameters.example.json"]) == [
        {"ParameterKey": "BucketName", "ParameterValue": "acme-security-logs"},
        {"ParameterKey": "NamePrefix", "ParameterValue": "abstract"}]


def test_azure_parameters_example_is_arm_format(tree):
    t = load_template(tree / "azure" / "azure-source-fixture-hub")
    files = generate.expected_files(t, arm=json.loads((t.path / "azuredeploy.json").read_text()))
    doc = json.loads(files["parameters.example.json"])
    assert doc["parameters"] == {"eventHubName": {"value": "abstract-logs"}}


def test_gcp_tfvars_example(tree):
    files = generate.expected_files(load_template(tree / "gcp" / "gcp-source-fixture-topic"))
    assert files["terraform.tfvars.example"] == 'project_id = "acme-logging"\ntopic_name = "abstract-logs"\n'


def test_readme_has_deploy_and_parameters(tree):
    t = load_template(tree / "gcp" / "gcp-source-fixture-topic")
    readme = generate.expected_files(t)["README.md"]
    assert readme.startswith("# Fixture topic source\n")
    assert "cloudshell_git_branch=main" in readme
    assert "| `project_id` | string | yes |" in readme


def test_readme_escapes_table_cells(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["parameters"][0]["description"] = "Bucket | name <with>\nnewline"
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    readme = generate.expected_files(load_template(folder))["README.md"]
    row = [line for line in readme.splitlines() if line.startswith("| `BucketName`")]
    assert len(row) == 1 and "\\|" in row[0] and "&lt;with&gt;" in row[0]


def test_check_reports_missing_then_clean_then_hand_edit(tree):
    need("az")
    assert generate.run(tree, check=True)                     # nothing generated yet
    generate.run(tree, check=False)
    assert generate.run(tree, check=True) == []
    readme = tree / "aws" / "aws-source-fixture-bucket" / "README.md"
    readme.write_text(readme.read_text() + "hand edit\n")
    stale = generate.run(tree, check=True)
    assert stale == ["aws/aws-source-fixture-bucket/README.md"]


def test_aws_secret_parameter_is_never_written(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["parameters"].append({"name": "ApiToken", "type": "securestring", "required": False,
                               "description": "Token", "default": "real-default-value"})
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    files = generate.expected_files(load_template(folder))
    assert '"<ApiToken>"' in files["parameters.example.json"]
    assert "real-default-value" not in files["parameters.example.json"]


def test_gcp_secret_parameter_is_never_written(tree):
    folder = tree / "gcp" / "gcp-source-fixture-topic"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["parameters"].append({"name": "api_key", "type": "string", "secret": True, "required": True,
                               "description": "Key", "example": "sk-live-123"})
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    files = generate.expected_files(load_template(folder))
    assert 'api_key = "<api_key>"' in files["terraform.tfvars.example"]
    assert "sk-live-123" not in files["terraform.tfvars.example"]


def test_azure_secret_parameter_is_never_written(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["parameters"].append({"name": "adminPassword", "type": "securestring", "secret": True,
                               "required": True, "description": "Password", "example": "hunter2"})
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    t = load_template(folder)
    files = generate.expected_files(t, arm=json.loads((folder / "azuredeploy.json").read_text()))
    assert '"<adminPassword>"' in files["parameters.example.json"]
    assert "hunter2" not in files["parameters.example.json"]


def test_check_reports_hand_edit_without_az(tree, monkeypatch):
    fixture_arm = json.loads((tree / "azure" / "azure-source-fixture-hub" / "azuredeploy.json").read_text())
    monkeypatch.setattr(generate, "compile_arm", lambda t: json.dumps(fixture_arm, indent=2) + "\n")
    generate.run(tree, check=False)
    assert generate.run(tree, check=True) == []
    p = tree / "gcp" / "gcp-source-fixture-topic" / "terraform.tfvars.example"
    p.write_text("project_id = \"edited\"\n")
    assert generate.run(tree, check=True) == ["gcp/gcp-source-fixture-topic/terraform.tfvars.example"]
