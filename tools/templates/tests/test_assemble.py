"""Assembled AWS templates: template.yml `assemble: {from, set}` makes template.yaml a generated
file (the snippet specialized for fixed parameter values), owned by generate, read by validate."""
import json
import os
import shutil
from pathlib import Path

import pytest
import yaml

from tools.templates import cfn_specialize, generate, params
from tools.templates.model import ContractError, load_all, load_template

REPO = Path(__file__).resolve().parents[3]
REAL_SOURCE = REPO / "templates" / "aws" / "_snippets" / "s3-log-source.yaml"
# The pre-port CloudTrail example (templates/aws/examples/cloudtrail.json at 34b4c33), verbatim in
# its keys: it set SourceType and NotificationPath, which the per-source template does not declare.
REAL_CLOUDTRAIL_EXAMPLE_DOC = [
    {"ParameterKey": "SourceType", "ParameterValue": "CloudTrail"},
    {"ParameterKey": "AuthMode", "ParameterValue": "AssumeRole"},
    {"ParameterKey": "AbstractPrincipalArn", "ParameterValue": "<AbstractPrincipalArn>"},
    {"ParameterKey": "ExternalId", "ParameterValue": "<ExternalId>"},
    {"ParameterKey": "NotificationPath", "ParameterValue": "CloudTrailToSNSToSQS"},
    {"ParameterKey": "CtIsMultiRegion", "ParameterValue": "true"},
    {"ParameterKey": "CtIncludeGlobalServiceEvents", "ParameterValue": "true"},
    {"ParameterKey": "CtIncludeManagementEvents", "ParameterValue": "true"},
    {"ParameterKey": "CtIncludeS3DataEvents", "ParameterValue": "false"},
    {"ParameterKey": "EnableDlqAlarm", "ParameterValue": "true"},
    {"ParameterKey": "ExportToSsm", "ParameterValue": "true"},
]

SNIPPET = """\
AWSTemplateFormatVersion: "2010-09-09"
Description: Snippet used only by the tooling tests.
Parameters:
  SourceType:
    Type: String
    AllowedValues: [Alpha, Beta]
  NamePrefix:
    Type: String
    Default: abstract
  AlphaOnly:
    Type: String
    Default: extra
Conditions:
  IsAlpha: !Equals [!Ref SourceType, Alpha]
Resources:
  Queue:
    Type: AWS::SQS::Queue
    Properties:
      # this comment cannot survive a YAML round trip
      QueueName: !Sub "${NamePrefix}-${SourceType}-queue"
      SqsManagedSseEnabled: true
  AlphaQueue:
    Type: AWS::SQS::Queue
    Condition: IsAlpha
    Properties:
      QueueName: !Sub "${NamePrefix}-${AlphaOnly}"
      SqsManagedSseEnabled: true
Outputs:
  QueueArn:
    Value: !GetAtt Queue.Arn
  AlphaQueueArn:
    Condition: IsAlpha
    Value: !GetAtt AlphaQueue.Arn
"""

DEPLOY = ("#!/usr/bin/env bash\nset -euo pipefail\n"
          "aws cloudformation deploy --stack-name \"${1:?stack name}\" --template-file template.yaml \\\n"
          "  --parameter-overrides \"$(jq -r '.[] | \"\\(.ParameterKey)=\\(.ParameterValue)\"' parameters.example.json)\"\n")

TID = "aws-source-fixture-beta"


def contract(**changes) -> dict:
    d = {"id": TID, "title": "Fixture beta source", "cloud": "aws", "role": "source", "scope": "account",
         "summary": "An assembled AWS template used only by the tooling tests.",
         "formats": ["cloudformation", "script"],
         "assemble": {"from": "_snippets/fixture-source.yaml", "set": {"SourceType": "Beta"}},
         "permissions": [{"role": "CloudFormation", "where": "account", "why": "create the fixture"}],
         "creates": ["Nothing real"], "never_touches": ["everything"],
         "parameters": [{"name": "NamePrefix", "type": "string", "required": False,
                         "description": "Name prefix", "default": "abstract"}],
         "outputs": ["QueueArn"], "live_test": "static"}
    d.update(changes)
    return d


def write_contract(folder: Path, data: dict) -> None:
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))


@pytest.fixture
def beta(tree) -> Path:
    """tree/aws/_snippets/fixture-source.yaml and an assembled template using it, with no
    template.yaml on disk (generate has not run)."""
    snippets = tree / "aws" / "_snippets"
    snippets.mkdir()
    (snippets / "fixture-source.yaml").write_text(SNIPPET)
    folder = tree / "aws" / TID
    folder.mkdir()
    write_contract(folder, contract())
    (folder / "deploy.sh").write_text(DEPLOY)
    return folder


def problems_of(tree: Path) -> list[str]:
    with pytest.raises(ContractError) as e:
        load_all(tree)
    return e.value.problems


# --- model ---------------------------------------------------------------------------------------

def test_assembled_template_loads_without_an_authored_template_yaml(beta, tree):
    assert not (beta / "template.yaml").exists()
    assert TID in {t.id for t in load_all(tree)}


def test_unassembled_cloudformation_still_needs_its_template_yaml(tree):
    (tree / "aws" / "aws-source-fixture-bucket" / "template.yaml").unlink()
    assert any("aws-source-fixture-bucket" in p and "needs template.yaml" in p for p in problems_of(tree))


def test_assemble_is_aws_only(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["assemble"] = {"from": "_snippets/x.yaml", "set": {"A": "b"}}
    write_contract(folder, data)
    assert any("azure-source-fixture-hub" in p and "assemble" in p and "aws" in p for p in problems_of(tree))


def test_assemble_needs_the_cloudformation_format(beta, tree):
    write_contract(beta, contract(formats=["script"]))
    assert any(TID in p and "assemble" in p and "cloudformation" in p for p in problems_of(tree))


def test_assemble_from_must_exist(beta, tree):
    write_contract(beta, contract(assemble={"from": "_snippets/missing.yaml", "set": {"SourceType": "Beta"}}))
    assert any(TID in p and "_snippets/missing.yaml" in p and "does not exist" in p for p in problems_of(tree))


@pytest.mark.parametrize("path", ["_snippets/../aws-source-fixture-bucket/template.yaml", "../x.yaml",
                                  "/etc/hosts", "fixture-source.yaml", "_snippets/.hidden.yaml"])
def test_assemble_from_must_be_a_path_under_snippets(beta, tree, path):
    write_contract(beta, contract(assemble={"from": path, "set": {"SourceType": "Beta"}}))
    assert any(TID in p and "assemble/from" in p for p in problems_of(tree))


def test_assemble_from_may_not_escape_snippets_through_a_symlink(beta, tree):
    os.symlink(tree / "aws" / "aws-source-fixture-bucket" / "template.yaml", tree / "aws" / "_snippets" / "link.yaml")
    write_contract(beta, contract(assemble={"from": "_snippets/link.yaml", "set": {"BucketName": "x"}}))
    assert any(TID in p and "outside" in p and "_snippets" in p for p in problems_of(tree))


def test_every_set_key_must_be_a_parameter_of_the_source(beta, tree):
    write_contract(beta, contract(assemble={"from": "_snippets/fixture-source.yaml",
                                            "set": {"SourceType": "Beta", "Nope": "x"}}))
    assert any(TID in p and "'Nope'" in p and "not a parameter of _snippets/fixture-source.yaml" in p
               for p in problems_of(tree))


def test_a_set_value_the_source_refuses_is_a_contract_problem(beta, tree):
    write_contract(beta, contract(assemble={"from": "_snippets/fixture-source.yaml", "set": {"SourceType": "Gamma"}}))
    assert any(TID in p and "Gamma" in p for p in problems_of(tree))


@pytest.mark.parametrize("bad", [{}, {"SourceType": 1}, {"SourceType": True}])
def test_set_is_a_non_empty_map_of_strings(beta, tree, bad):
    write_contract(beta, contract(assemble={"from": "_snippets/fixture-source.yaml", "set": bad}))
    assert any(TID in p and "assemble" in p for p in problems_of(tree))


def test_an_unreadable_source_is_a_contract_problem(beta, tree):
    (tree / "aws" / "_snippets" / "fixture-source.yaml").write_text("Parameters: [unclosed\n")
    assert any(TID in p and "_snippets/fixture-source.yaml" in p for p in problems_of(tree))


# --- generate ------------------------------------------------------------------------------------

def test_generate_writes_banner_plus_the_specialized_dump(beta):
    t = load_template(beta)
    text = generate.expected_files(t)["template.yaml"]
    doc = cfn_specialize.specialize(cfn_specialize.load(SNIPPET), {"SourceType": "Beta"})
    doc["Description"] = f"Abstract Security - {t.title}. {t.raw['summary']}"   # the variant's own
    body = cfn_specialize.dump(doc)
    banner, rest = text.split("\n", 2)[:2], text.split("\n", 2)[2]
    assert rest == body
    assert banner[0].startswith("# Generated from templates/aws/_snippets/fixture-source.yaml with SourceType=Beta")
    assert "Do not edit" in banner[0] and banner[1].startswith("# ")
    assert "comments" in banner[1]                         # the source's comments do not survive
    assert text.endswith("\n") and not text.endswith("\n\n")
    assert cfn_specialize.load(text) == cfn_specialize.load(body)


def test_generated_template_drops_what_the_value_makes_unreachable(beta):
    doc = cfn_specialize.load(generate.expected_files(load_template(beta))["template.yaml"])
    assert set(doc["Parameters"]) == {"NamePrefix"}
    assert set(doc["Resources"]) == {"Queue"} and set(doc["Outputs"]) == {"QueueArn"}
    assert doc["Resources"]["Queue"]["Properties"]["QueueName"] == {"Fn::Sub": "${NamePrefix}-Beta-queue"}


def test_check_reports_a_hand_edit_to_the_assembled_template(beta, tree, monkeypatch):
    monkeypatch.setattr(generate, "compile_arm", lambda t: (t.path / "azuredeploy.json").read_text())
    assert f"aws/{TID}/template.yaml" in generate.run(tree, check=True)      # missing before generate
    generate.run(tree, check=False)
    assert generate.run(tree, check=True) == []
    target = beta / "template.yaml"
    target.write_text(target.read_text().replace("SqsManagedSseEnabled: true", "SqsManagedSseEnabled: false"))
    assert generate.run(tree, check=True) == [f"aws/{TID}/template.yaml"]


def test_a_source_edit_makes_the_assembled_template_stale_and_generate_heals_it(beta, tree, monkeypatch):
    monkeypatch.setattr(generate, "compile_arm", lambda t: (t.path / "azuredeploy.json").read_text())
    generate.run(tree, check=False)
    src = tree / "aws" / "_snippets" / "fixture-source.yaml"
    src.write_text(src.read_text().replace("-queue", "-q"))
    load_all(tree)                                         # a stale template.yaml never blocks loading
    assert generate.run(tree, check=True) == [f"aws/{TID}/template.yaml"]
    assert generate.run(tree, check=False) == [f"aws/{TID}/template.yaml"]
    assert generate.run(tree, check=True) == []
    assert "${NamePrefix}-Beta-q" in (beta / "template.yaml").read_text()


# --- params (validate) ---------------------------------------------------------------------------

def test_params_check_reads_the_assembled_document(beta):
    assert params.check(load_template(beta)) == []        # no template.yaml on disk yet


def test_a_parameter_the_value_removed_is_missing_from_the_assembled_document(beta):
    write_contract(beta, contract(parameters=[
        {"name": "NamePrefix", "type": "string", "required": False, "description": "Name prefix", "default": "abstract"},
        {"name": "AlphaOnly", "type": "string", "required": False, "description": "Alpha only", "default": "extra"}],
        outputs=["QueueArn", "AlphaQueueArn"]))
    problems = params.check(load_template(beta))
    assert any("'AlphaOnly'" in p and "missing from template.yaml (assembled from _snippets/fixture-source.yaml)" in p
               for p in problems), problems
    assert any("'AlphaQueueArn'" in p and "missing from template.yaml (assembled" in p for p in problems), problems


def test_validate_reports_a_template_yaml_that_differs_from_its_assembly(beta):
    t = load_template(beta)
    (beta / "template.yaml").write_text(generate.expected_files(t)["template.yaml"])
    assert params.check(t) == []
    (beta / "template.yaml").write_text(generate.expected_files(t)["template.yaml"] + "# hand edit\n")
    problems = params.check(t)
    assert any(TID in p and "template.yaml differs from its assembly of _snippets/fixture-source.yaml" in p
               and "generate" in p for p in problems), problems


# --- the real source: the CloudTrail example that still carries keys the per-source template lost --

def _real_cloudtrail(tree: Path) -> Path:
    """The real generic S3 source assembled for CloudTrail, its template.yml declaring exactly the
    parameters and outputs of the assembled document (so params.check is otherwise clean)."""
    snippets = tree / "aws" / "_snippets"
    snippets.mkdir(exist_ok=True)
    shutil.copy(REAL_SOURCE, snippets / "s3-log-source.yaml")
    folder = tree / "aws" / "aws-source-cloudtrail-fixture"
    folder.mkdir()
    doc = cfn_specialize.specialize(cfn_specialize.load(REAL_SOURCE.read_text()), {"SourceType": "CloudTrail"})
    srcs = params.cfn_params(doc)
    data = contract(id="aws-source-cloudtrail-fixture", title="Fixture CloudTrail source",
                    assemble={"from": "_snippets/s3-log-source.yaml", "set": {"SourceType": "CloudTrail"}},
                    parameters=[{"name": n, "type": s.type, "required": s.required, "description": f"{n} parameter"}
                                for n, s in srcs.items()],
                    outputs=list(doc["Outputs"]))
    write_contract(folder, data)
    (folder / "deploy.sh").write_text(DEPLOY)
    return folder


def test_real_cloudtrail_assembly_is_clean(tree):
    assert params.check(load_template(_real_cloudtrail(tree))) == []


def test_real_cloudtrail_example_still_holding_sourcetype_and_notificationpath_fails(tree):
    folder = _real_cloudtrail(tree)
    (folder / "examples").mkdir()
    (folder / "examples" / "default.parameters.json").write_text(json.dumps(REAL_CLOUDTRAIL_EXAMPLE_DOC))
    problems = params.check(load_template(folder))
    assert len(problems) == 2, problems                    # exactly those two keys, nothing else
    for key in ("SourceType", "NotificationPath"):
        assert any(f"examples/default.parameters.json sets {key!r}, which is not a parameter" in p
                   for p in problems), (key, problems)


def test_assembled_description_is_the_template_own_title_and_summary():
    # The source's Description speaks for all eight variants ("pick the source with the
    # SourceType parameter"); the CloudFormation console must show the variant's own one.
    import yaml as _yaml
    root = Path(__file__).resolve().parents[3] / "templates"
    from tools.templates.model import load_template
    t = load_template(root / "aws" / "aws-source-waf-logs-s3-sqs")
    desc = [line for line in t.assembled.splitlines() if line.startswith("Description:")][0]
    assert t.title in desc and "SourceType" not in desc
