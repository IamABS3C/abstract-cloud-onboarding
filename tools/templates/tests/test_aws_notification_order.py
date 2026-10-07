"""S3 checks a bucket's notification destinations when it creates the bucket, so the queue and topic
policies that let S3 publish must exist first. They used to name the bucket with !GetAtt
LogBucket.Arn, which made them wait for the bucket instead: every per-source stack failed with
"Unable to validate the following destination configurations" (measured 2026-10-07, Launch Stack
of the multi-source master in us-east-1 and us-west-2). This pins the order in every template
assembled from the shared snippet.
"""
import json
from pathlib import Path

import pytest

from tools.templates import cfn_specialize

AWS = Path(__file__).resolve().parents[3] / "templates" / "aws"
ASSEMBLED = sorted(p.parent.name for p in AWS.glob("*/template.yaml")
                   if "NotificationConfiguration" in p.read_text() and "LogBucket:" in p.read_text())
POLICIES = ("NotificationQueuePolicy", "NotificationTopicPolicy")


def _refs(node) -> set[str]:
    """Every logical id a node references through Ref, GetAtt or a ${Name} in Sub."""
    text = json.dumps(node)
    out: set[str] = set()
    def walk(n):
        if isinstance(n, dict):
            for k, v in n.items():
                if k == "Ref" and isinstance(v, str):
                    out.add(v)
                elif k == "Fn::GetAtt":
                    out.add((v if isinstance(v, str) else v[0]).split(".")[0])
                elif k == "Fn::Sub":
                    s = v if isinstance(v, str) else v[0]
                    out.update(x.split(".")[0] for x in __import__("re").findall(r"\$\{([^}!]+)\}", s))
                walk(v)
        elif isinstance(n, list):
            for x in n:
                walk(x)
    walk(node)
    return out if text else set()


def test_the_population_is_every_s3_to_queue_template():
    assert len(ASSEMBLED) >= 8, ASSEMBLED


def _closure(res: dict, start: str) -> set[str]:
    """Every resource `start` waits for: its DependsOn and the resources it references, transitively."""
    seen: set[str] = set()
    todo = [start]
    while todo:
        r = res.get(todo.pop())
        if r is None:
            continue
        deps = r.get("DependsOn", [])
        deps = [deps] if isinstance(deps, str) else deps
        for d in set(deps) | (_refs({k: v for k, v in r.items() if k != "DependsOn"}) & set(res)):
            if d not in seen:
                seen.add(d)
                todo.append(d)
    return seen


@pytest.mark.parametrize("tid", ASSEMBLED)
def test_the_bucket_waits_for_the_policies_its_notifications_need(tid):
    doc = cfn_specialize.load((AWS / tid / "template.yaml").read_text())
    res = doc["Resources"]
    policies = {k for k, v in res.items() if v.get("Type") in ("AWS::SQS::QueuePolicy", "AWS::SNS::TopicPolicy")}
    for name in policies:
        assert "LogBucket" not in _refs(res[name]), f"{tid}: {name} depends on LogBucket"
    waits = _closure(res, "LogBucket")
    assert policies <= waits, f"{tid}: LogBucket does not wait for {sorted(policies - waits)}"


def test_the_master_takes_a_name_prefix_so_a_second_region_or_copy_can_deploy():
    # IAM role names are account-wide. The master hard-coded each child's NamePrefix, so a second
    # Region (or a second master) collided on every role.
    doc = cfn_specialize.load((AWS / "aws-source-multiple-sources-one-bucket" / "template.yaml").read_text())
    assert doc["Parameters"]["NamePrefix"]["Default"] == "abstract"      # existing stacks keep their names
    children = [r for r in doc["Resources"].values() if r.get("Type") == "AWS::CloudFormation::Stack"]
    assert children
    named = [c for c in children if "NamePrefix" in c["Properties"]["Parameters"]]
    assert len(named) >= 9                                    # Security Lake's child takes no prefix
    for c in named:
        assert "NamePrefix" in _refs(c["Properties"]["Parameters"]["NamePrefix"]), c["Properties"]["TemplateURL"]
