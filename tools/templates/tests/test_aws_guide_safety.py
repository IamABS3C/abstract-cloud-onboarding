"""Four ways the AWS guide could stop a working feed or leak a secret, each pinned with a control
that fails when the old wording or behaviour comes back.

1. A role shared by several integrations must never have its External ID rotated once one of them
   is saved: every saved integration keeps presenting the old value and stops.
2. The External ID must never be written into a tracked or published file.
3. Rolling back an AWS Config delivery channel restores every field, not only the bucket.
4. The SNS shared-bucket merge is preceded by a check that no other new-object notification overlaps
   the unfiltered topic entry, which S3 would refuse.
"""
from __future__ import annotations

import copy
import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tools.templates import guides

REPO = Path(__file__).resolve().parents[3]
AWS = guides.load(REPO / "tools" / "guides" / "aws.yml")
SHARED_ROLE_TEMPLATES = {"aws-source-multiple-sources-one-bucket", "aws-source-s3-sqs-organization-stackset",
                         "aws-source-existing-bucket-queues", "aws-source-network-firewall-logs-s3-sqs"}


def _text(step: dict) -> str:
    return " ".join(" ".join(str(step.get(k, "")).split()) for k in ("do", "note", "warning", "verify", "commands"))


def _plans(guide):
    return {p["id"]: guides.resolve(guide, p) for p in guide["plans"]}


# 1 ---------------------------------------------------------------------------------------------
def _unsafe_rotations(guide) -> list[str]:
    """Steps of shared-role plans that tell the reader to change the External ID to the form's value
    without forbidding it once an integration is saved."""
    out = []
    for pid, steps in _plans(guide).items():
        if not any(set(guides.step_templates(s)) & SHARED_ROLE_TEMPLATES for s in steps):
            continue
        for i, s in enumerate(steps, 1):
            t = _text(s)
            if "form's value" in t and "never change it" not in t:
                out.append(f"{pid} step {i}")
    return out


def test_a_shared_external_id_is_never_rotated_after_an_integration_is_saved():
    assert _unsafe_rotations(AWS) == []


def test_the_rotation_check_catches_the_old_wording():
    g = copy.deepcopy(AWS)
    plan = next(p for p in g["plans"] if p["id"] == "multi-source")
    step = next(s for s in plan["steps"] if s["stage"] == "verify")
    step["do"] = ("If a form shows a different External ID than the shared record, do not start over: change "
                  "the stack's External ID to the form's value (Update, Use existing template).")
    assert _unsafe_rotations(g) == ["multi-source step 4"]


# 2 ---------------------------------------------------------------------------------------------
_SECRET_FILE = re.compile(r"(parameters\.example\.json|terraform\.tfvars|\btfvars\b)", re.I)
_FORBIDS = re.compile(r"never (write|in)\b", re.I)


def _secret_into_file(guide) -> list[str]:
    """Steps that name a parameter file the External ID could be written into without forbidding it."""
    return [f"{pid} step {i}" for pid, steps in _plans(guide).items() for i, s in enumerate(steps, 1)
            if _SECRET_FILE.search(_text(s)) and not _FORBIDS.search(_text(s))]


def test_no_step_puts_the_external_id_in_a_file():
    assert _secret_into_file(AWS) == []


def test_the_file_check_catches_the_old_stackset_wording():
    g = copy.deepcopy(AWS)
    step = next(s for s in next(p for p in g["plans"] if p["id"] == "stackset")["steps"] if s["stage"] == "source")
    step["do"] = "Put the two values from the shared record in the source template's parameters.example.json."
    assert _secret_into_file(g) == ["stackset step 3"]


def _stub_aws(tmp_path: Path) -> dict:
    stub = tmp_path / "bin"
    stub.mkdir()
    (stub / "aws").write_text("#!/bin/sh\nexit 0\n")
    (stub / "aws").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("ABSTRACT_")}
    env["PATH"] = f"{stub}{os.pathsep}{env['PATH']}"
    return env


@pytest.mark.skipif(not (shutil.which("jq") and shutil.which("bash")), reason="needs jq and bash")
def test_stackset_deploy_takes_the_external_id_from_the_environment_and_writes_no_file(tmp_path):
    folder = REPO / "templates" / "aws" / "aws-source-s3-sqs-organization-stackset"
    example = REPO / "templates" / "aws" / "aws-source-load-balancer-logs-s3-sqs" / "parameters.example.json"
    before = hashlib.sha256(example.read_bytes()).hexdigest()
    env = _stub_aws(tmp_path)
    args = ["bash", str(folder / "deploy.sh"), "aws-source-load-balancer-logs-s3-sqs", "ou-test", "us-east-1", "--dry-run"]

    refused = subprocess.run(args, env=env, capture_output=True, text=True)
    assert refused.returncode == 2
    assert "ABSTRACT_EXTERNAL_ID" in refused.stderr and "ExternalId" in refused.stderr

    env.update(ABSTRACT_EXTERNAL_ID="11111111-2222-3333-4444-555555555555", ABSTRACT_PRINCIPAL="111122223333")
    ok = subprocess.run(args + ["--param", "NamePrefix=acme"], env=env, capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
    assert "ParameterValue=11111111-2222-3333-4444-555555555555" in ok.stdout
    assert "ParameterValue=111122223333" in ok.stdout and "ParameterValue=acme" in ok.stdout
    assert hashlib.sha256(example.read_bytes()).hexdigest() == before


# 3 ---------------------------------------------------------------------------------------------
def _config_rollback_problems(guide) -> list[str]:
    steps = _plans(guide)["config"]
    out = []
    every = " ".join(_text(s) for s in steps)
    if re.search(r"put-delivery-channel --delivery-channel name=", every):
        out.append("a delivery channel is written from a name and bucket only, dropping its other fields")
    cleanup = next(s for s in steps if s["stage"] == "cleanup")
    if "file://config-channel-original.json" not in cleanup.get("commands", "") \
            or "config-channel-backup.json" not in cleanup.get("commands", ""):
        out.append("clean-up does not restore the whole saved channel")
    return out


def test_aws_config_rollback_restores_every_channel_field():
    assert _config_rollback_problems(AWS) == []


def test_the_config_check_catches_a_bucket_only_rollback():
    g = copy.deepcopy(AWS)
    cleanup = next(s for s in next(p for p in g["plans"] if p["id"] == "config")["steps"] if s["stage"] == "cleanup")
    cleanup["commands"] = ("aws configservice put-delivery-channel --delivery-channel name=default,s3BucketName=old\n"
                           "aws cloudformation delete-stack --stack-name x\n")
    assert len(_config_rollback_problems(g)) == 2


def test_the_config_template_keeps_the_channel_s_other_fields():
    text = (REPO / "templates" / "aws" / "aws-source-config-history-s3-sqs" / "template.yml").read_text()
    assert "--delivery-channel name=" not in text
    assert "file://config-channel-abstract.json" in text


# 4 ---------------------------------------------------------------------------------------------
_COUNT = re.compile(r"^jq '(\[.*ObjectCreated.*\] \| length)' notification-backup\.json$", re.M)


def _sns_merge_step(guide) -> dict:
    return next(s for s in _plans(guide)["existing-sns"] if "put-bucket-notification-configuration" in s.get("commands", ""))


def test_the_sns_merge_counts_overlapping_notifications_before_it_writes():
    cmds = _sns_merge_step(AWS)["commands"]
    m = _COUNT.search(cmds)
    assert m, "no overlap count before the merge"
    assert cmds.index(m.group(0)) < cmds.index("put-bucket-notification-configuration")


@pytest.mark.skipif(not shutil.which("jq"), reason="needs jq")
@pytest.mark.parametrize("config, expect", [
    ("{}", "0"),
    ('{"QueueConfigurations":[{"Id":"billing","Events":["s3:ObjectCreated:*"],'
     '"Filter":{"Key":{"FilterRules":[{"Name":"prefix","Value":"billing/"}]}}}]}', "1"),
    ('{"LambdaFunctionConfigurations":[{"Id":"gone","Events":["s3:ObjectRemoved:*"]}]}', "0"),
])
def test_the_overlap_count_counts_every_new_object_notification(tmp_path, config, expect):
    expr = _COUNT.search(_sns_merge_step(AWS)["commands"]).group(1)
    f = tmp_path / "notification-backup.json"
    f.write_text(config)
    out = subprocess.run(["jq", expr, str(f)], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == expect
