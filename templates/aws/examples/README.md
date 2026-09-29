# Example parameter files

Ready-to-edit parameter files for `aws cloudformation create-stack`/`deploy` and the console
"Upload a file" parameter option. Replace the `REPLACE_*` placeholders first.

```bash
# create-stack form
aws cloudformation create-stack \
  --stack-name abstract-cloudtrail \
  --template-body file://templates/s3-log-source.yaml \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameters file://examples/cloudtrail.json

# deploy form (parameters as KEY=VALUE, not JSON) - use the values from the file
```

| File | Template | Source |
| --- | --- | --- |
| `cloudtrail.json` | `s3-log-source.yaml` | CloudTrail (multi-region, mgmt events, DLQ alarm) |
| `vpc-flow-logs.json` | `s3-log-source.yaml` | VPC Flow Logs (SSE-KMS) |
| `waf.json` | `s3-log-source.yaml` | WAF |
| `cloudwatch-logs.json` | `cloudwatch-logs-source.yaml` | CloudWatch Logs |
| `kinesis.json` | `kinesis-source.yaml` | Kinesis |

Use [`scripts/deploy.sh`](../scripts/deploy.sh) for a guided alternative that fills these in
for you and can pick existing resources from live menus.
