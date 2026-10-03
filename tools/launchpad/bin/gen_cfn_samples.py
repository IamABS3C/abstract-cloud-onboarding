#!/usr/bin/env python3
"""Write one CloudFormation sample per generator branch, for schema linting.

Used by `bin/verify.sh` section 3a. Kept as its own file rather than a heredoc inside
verify.sh so the shell never has to nest quoting around a Python block — that nesting is
how the section silently failed to install the first time it was written.

Every branch that produces materially different YAML gets a sample: each role family,
the KMS variants (which append a statement), the DLQ variant (which adds resources and
alarms), and all three multisource routing modes (which build entirely different data
planes). A branch with no sample here is a branch cfn-lint never sees.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import launchpad as L  # noqa: E402

SINGLE = {
    "s3-existing": dict(bucket="acme-security-logs", prefix="AWSLogs/",
                        sqs_queue_arn="arn:aws:sqs:us-east-1:111122223333:abstract-notify", kms=True),
    "s3-new": dict(bucket="acme-security-logs", prefix="AWSLogs/", dlq=True),
    "crossaccount": dict(bucket="acme-security-logs", bucket_owner_account="999988887777",
                         prefix="AWSLogs/", sqs_queue_arn="arn:aws:sqs:us-east-1:111122223333:abstract-notify"),
    "s3-export": dict(bucket="acme-exports", prefix="exports/"),
    "sqs": dict(sqs_queue_arn="arn:aws:sqs:us-east-1:111122223333:abstract-notify"),
    "kinesis": dict(stream="abstract-stream", kms=True),
    "cloudwatch-logs": dict(log_group="/aws/lambda/x"),
    "cloudwatch-metrics": {},
}
MULTI_SOURCES = [{"name": "ct", "prefix": "AWSLogs/", "suffix": ".json.gz"},
                 {"name": "gd", "prefix": "guardduty/"}]


def main():
    out = pathlib.Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for scen, extra in SINGLE.items():
        body = L.gen_cfn(scen, dict(region="us-east-1", **extra))[1]
        (out / f"{scen}.yaml").write_text(body, encoding="utf-8")
    # The three SCOPES are three different templates, and the combined one is assembled
    # from the other two — so a break there is invisible unless all three are linted.
    for scen in ("s3-existing", "s3-new"):
        for scope in ("role", "infra", "all"):
            body = L.gen_cfn(scen, dict(region="us-east-1", scope=scope,
                                        bucket="acme-security-logs", prefix="AWSLogs/",
                                        sqs_queue_arn="arn:aws:sqs:us-east-1:111122223333:abstract-notify"))[1]
            (out / f"scope-{scen}-{scope}.yaml").write_text(body, encoding="utf-8")
    # SNS fan-out for a SINGLE source — a different data plane (topic + policy +
    # subscription) and a different S3 destination type, so it needs its own samples.
    for scen in ("s3-existing", "s3-new"):
        for scope in ("infra", "all"):
            body = L.gen_cfn(scen, dict(region="us-east-1", scope=scope, routing_mode="sns",
                                        bucket="acme-security-logs", prefix="AWSLogs/",
                                        sqs_queue_arn="arn:aws:sqs:us-east-1:111122223333:abstract-notify"))[1]
            (out / f"sns-{scen}-{scope}.yaml").write_text(body, encoding="utf-8")
    # ...and with a topic that already exists, which skips the CreateTopic condition.
    body = L.gen_cfn("s3-existing", dict(region="us-east-1", scope="infra", routing_mode="sns",
                                         bucket="acme-security-logs", prefix="AWSLogs/",
                                         sns_topic_arn="arn:aws:sns:us-east-1:111122223333:existing"))[1]
    (out / "sns-existing-topic.yaml").write_text(body, encoding="utf-8")
    # Reusing a role emits an AWS::IAM::Policy instead of an AWS::IAM::Role, and builds
    # the role ARN from a name rather than a !GetAtt — a different template shape.
    body = L.gen_cfn("s3-existing", dict(
        region="us-east-1", bucket="acme-security-logs", prefix="AWSLogs/",
        sqs_queue_arn="arn:aws:sqs:us-east-1:111122223333:abstract-notify",
        existing_role_name="CorpStandardAbstractRole"))[1]
    (out / "existing-role.yaml").write_text(body, encoding="utf-8")
    for mode in ("direct", "sns", "eventbridge"):
        body = L.gen_cfn("multisource", dict(
            region="us-east-1", bucket="acme-security-logs", routing_mode=mode, dlq=True,
            sources=[dict(s) for s in MULTI_SOURCES]))[1]
        (out / f"multisource-{mode}.yaml").write_text(body, encoding="utf-8")
    print(len(list(out.glob("*.yaml"))))


if __name__ == "__main__":
    main()
