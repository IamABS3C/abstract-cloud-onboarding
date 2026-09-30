# Abstract Security — AWS templates

Everything needed to send AWS logs to Abstract. Each template lists what it creates and what it never touches; you deploy it in your own account, with your own credentials.

| | Template | Scope | Deploy |
|---|---|---|---|
| | **Sources** | | |
| <img src="images/diagrams/aws.s3-sqs.cloudformation.png" width="180" alt=""> | **S3 log source** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.s3-sqs.cloudformation) |
| <img src="images/diagrams/aws.multi-source.png" width="180" alt=""> | **S3 log sources, multi-source stack** | Account | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.multi-source) |
| <img src="images/diagrams/aws.cloudwatch-logs.png" width="180" alt=""> | **CloudWatch Logs source** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.cloudwatch-logs) |
| <img src="images/diagrams/aws.kinesis.png" width="180" alt=""> | **Kinesis stream source** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.kinesis) |
| <img src="images/diagrams/aws.waf-security-lake.png" width="180" alt=""> | **Security Lake source** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.waf-security-lake) |
| <img src="images/diagrams/aws.s3-sqs.terraform.png" width="180" alt=""> | **S3 log sources, Terraform** | Account | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.s3-sqs.terraform) |
| <img src="images/diagrams/aws.stacksets.png" width="180" alt=""> | **S3 log source, organization-wide** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.stacksets) |
| | **Access** | | |
| <img src="images/diagrams/aws.iam-role-s3-sqs.png" width="180" alt=""> | **Read role, existing bucket and queue** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.iam-role-s3-sqs) |

**Launch Stack** and **Deploy** open the template in Abstract Cloud Onboarding (sign-in required): one click to the console or to a cloud shell with the template already downloaded. Without an account, use the commands below.

## Or from AWS CloudShell

```bash
git clone https://github.com/IamABS3C/abstract-aws-templates.git && cd abstract-aws-templates
aws cloudformation deploy \
  --template-file cloudformation/s3-log-source.yaml \
  --stack-name abstract-vpcflow --region <region> \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
      SourceType=VPCFlowLogs AuthMode=AssumeRole \
      AbstractPrincipalArn=<abstract-principal-arn-or-account-id> ExternalId=<external-id> \
      VpcFlowResourceId=<vpc-id> VpcFlowTrafficType=ALL \
      BucketEncryption=SSE-KMS QueueEncryption=SSE-KMS KmsMode=CreateNew \
      ExportToSsm=true

aws cloudformation describe-stacks --stack-name abstract-vpcflow \
  --query 'Stacks[0].Outputs' --output table
```

Each template's parameters, permissions and checks are in the file itself and in `docs/`.

<details><summary>Renamed files (for older copies)</summary>

`abstract-aws-s3sqs.yaml` → `s3-log-source.yaml`  
`abstract-aws-master.yaml` → `s3-log-sources-multi.yaml`  
`abstract-helper.yaml` → `s3-log-sources-helper.yaml`  
`abstract-aws-cloudwatch-logs.yaml` → `cloudwatch-logs-source.yaml`  
`abstract-aws-kinesis.yaml` → `kinesis-source.yaml`  
`abstract-aws-waf-security-lake.yaml` → `security-lake-source.yaml`  
`abstract-iam-role-s3-sqs.yaml` → `read-role.yaml`  

Deployed stacks are unaffected. Re-publish before updating a multi-source stack, since it loads the child templates by name.

</details>
