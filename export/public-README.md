# Abstract Cloud Templates

Every template for sending AWS logs to Abstract, in one repository. Azure and Google Cloud templates are published from `templates/azure` and `templates/gcp` by `python -m tools.templates publish`.

## AWS

| | Template | Scope | Deploy |
|---|---|---|---|
| | **Sources** | | |
| <img src="assets/diagrams/aws.s3-sqs.cloudformation.png" width="180" alt=""> | **S3 log source** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.s3-sqs.cloudformation) |
| <img src="assets/diagrams/aws.multi-source.png" width="180" alt=""> | **S3 log sources, multi-source stack** | Account | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.multi-source) |
| <img src="assets/diagrams/aws.cloudwatch-logs.png" width="180" alt=""> | **CloudWatch Logs source** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.cloudwatch-logs) |
| <img src="assets/diagrams/aws.kinesis.png" width="180" alt=""> | **Kinesis stream source** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.kinesis) |
| <img src="assets/diagrams/aws.waf-security-lake.png" width="180" alt=""> | **Security Lake source** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.waf-security-lake) |
| <img src="assets/diagrams/aws.s3-sqs.terraform.png" width="180" alt=""> | **S3 log sources, Terraform** | Account | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.s3-sqs.terraform) |
| <img src="assets/diagrams/aws.stacksets.png" width="180" alt=""> | **S3 log source, organization-wide** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.stacksets) |
| | **Access** | | |
| <img src="assets/diagrams/aws.iam-role-s3-sqs.png" width="180" alt=""> | **Read role, existing bucket and queue** | Account | [Launch Stack](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/aws.iam-role-s3-sqs) |

Templates live under `templates/<cloud>/`. Details for each are in Abstract Cloud Onboarding and in the template's own docs.
