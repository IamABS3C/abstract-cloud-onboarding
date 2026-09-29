# Abstract Security — AWS templates

Everything needed to send AWS logs to Abstract. Each template lists what it creates and what it never touches; you deploy it in your own account, with your own credentials.

| | Template | Scope | Deploy |
|---|---|---|---|
| <img src="images/diagrams/aws.s3-sqs.cloudformation.png" width="180" alt=""> | **One S3-delivered AWS log source to SQS, by CloudFormation** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.s3-sqs.cloudformation) |
| <img src="images/diagrams/aws.multi-source.png" width="180" alt=""> | **Many AWS log sources in one deploy, by CloudFormation master stack** | Account | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.multi-source) |
| <img src="images/diagrams/aws.cloudwatch-logs.png" width="180" alt=""> | **CloudWatch Logs read access for Abstract, by CloudFormation** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.cloudwatch-logs) |
| <img src="images/diagrams/aws.kinesis.png" width="180" alt=""> | **Kinesis Data Streams read access for Abstract, by CloudFormation** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.kinesis) |
| <img src="images/diagrams/aws.waf-security-lake.png" width="180" alt=""> | **WAF and other logs from Amazon Security Lake, by CloudFormation** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.waf-security-lake) |
| <img src="images/diagrams/aws.iam-role-s3-sqs.png" width="180" alt=""> | **Cross-account IAM role for an existing S3 bucket and SQS queue** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.iam-role-s3-sqs) |
| <img src="images/diagrams/aws.s3-sqs.terraform.png" width="180" alt=""> | **Several sources in one S3 bucket, one queue each, by Terraform** | Account | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.s3-sqs.terraform) |
| <img src="images/diagrams/aws.stacksets.png" width="180" alt=""> | **Roll an AWS source across an organization with StackSets** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.stacksets) |

**Launch Stack** and **Deploy** open the template in Abstract Cloud Onboarding (sign-in required): one click to the console or to a cloud shell with the template already downloaded.

## Or from AWS CloudShell

```bash
git clone https://github.com/IamABS3C/abstract-aws-templates.git && cd abstract-aws-templates
aws cloudformation deploy \
  --template-file cloudformation/abstract-aws-s3sqs.yaml \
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
