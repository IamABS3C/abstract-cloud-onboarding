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


def test_the_longest_master_prefix_still_makes_valid_names_in_every_region():
    # S3 bucket names stop at 63 characters. The longest child bucket is
    # <prefix>-route53-route53resolver-<12-digit account>-<14-character Region, e.g. ap-southeast-2>.
    import re
    doc = cfn_specialize.load((AWS / "aws-source-multiple-sources-one-bucket" / "template.yaml").read_text())
    m = re.fullmatch(r"\^\[a-z\]\[a-z0-9-\]\{1,(\d+)\}\$", doc["Parameters"]["NamePrefix"]["AllowedPattern"])
    longest = 1 + int(m.group(1))
    snippet = (AWS / "_snippets" / "s3-log-source.yaml").read_text()
    slugs = dict(re.findall(r"^    (\w+):\s+\{.*BucketSlug: \"([a-z0-9-]+)\" \}", snippet, re.M))
    pairs = {"cloudtrail": "CloudTrail", "cloudfront": "CloudFront", "alb": "LoadBalancer", "route53": "Route53Resolver",
             "s3access": "S3AccessLogs", "vpcflow": "VPCFlowLogs", "waf": "WAF"}
    for child, source in pairs.items():
        bucket = f"{'a' * longest}-{child}-{slugs[source]}-123456789012-ap-southeast-2"
        assert len(bucket) <= 63, (child, len(bucket))
        role = f"{'a' * longest}-{child}-{source}-role"
        assert len(role) <= 64, (child, len(role))


def test_the_master_names_the_waf_bucket_the_way_waf_requires():
    # WAF delivers only to a bucket whose name starts with aws-waf-logs-; the child's generated name
    # (<prefix>-waf-logs-…) never does, so the master must pass an explicit one.
    doc = cfn_specialize.load((AWS / "aws-source-multiple-sources-one-bucket" / "template.yaml").read_text())
    waf = doc["Resources"]["WAFStack"]["Properties"]["Parameters"]
    sub = waf["BucketName"]["Fn::Sub"]
    assert sub.startswith("aws-waf-logs-"), sub
    longest = sub.replace("${NamePrefix}", "a" * 11).replace("${AWS::AccountId}", "1" * 12).replace("${AWS::Region}", "ap-southeast-2")
    assert len(longest) <= 63, longest
