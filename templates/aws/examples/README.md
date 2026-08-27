# Example parameter files

Ready-to-edit parameter files for `aws cloudformation create-stack`/`deploy` and the console
"Upload a file" parameter option. Replace the `REPLACE_*` placeholders first.

```bash
# create-stack form
aws cloudformation create-stack \
  --stack-name abstract-cloudtrail \
  --template-body file://templates/abstract-aws-s3sqs.yaml \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameters file://examples/cloudtrail.json

# deploy form (parameters as KEY=VALUE, not JSON) - use the values from the file
```

| File | Template | Source |
| --- | --- | --- |
| `cloudtrail.json` | `abstract-aws-s3sqs.yaml` | CloudTrail (multi-region, mgmt events, DLQ alarm) |
| `vpc-flow-logs.json` | `abstract-aws-s3sqs.yaml` | VPC Flow Logs (SSE-KMS) |
| `waf.json` | `abstract-aws-s3sqs.yaml` | WAF |
| `cloudwatch-logs.json` | `abstract-aws-cloudwatch-logs.yaml` | CloudWatch Logs |
| `kinesis.json` | `abstract-aws-kinesis.yaml` | Kinesis |

Use [`scripts/deploy.sh`](../scripts/deploy.sh) for a guided alternative that fills these in
for you and can pick existing resources from live menus.
