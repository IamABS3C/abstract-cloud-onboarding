# Abstract Cloud Templates

Every template for sending AWS, Azure and Google Cloud logs to Abstract, in one repository.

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

## Google Cloud

| | Template | Scope | Deploy |
|---|---|---|---|
| | **Set up first** | | |
| <img src="assets/diagrams/gcp.bootstrap.png" width="180" alt=""> | **Logging project** | Project | [![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_git_branch=main&cloudshell_workspace=deployments/01-logging-project&cloudshell_tutorial=TUTORIAL.md) |
| <img src="assets/diagrams/gcp.audit-config.png" width="180" alt=""> | **Data Access audit logging** | Organization | [![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_git_branch=main&cloudshell_workspace=deployments/03-data-access&cloudshell_tutorial=TUTORIAL.md) |
| | **Sources** | | |
| <img src="assets/diagrams/gcp-orgwide-audit-logs.png" width="180" alt=""> | **Audit logs, whole organization** | Organization | [![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_git_branch=main&cloudshell_workspace=deployments/02-audit-logs-organization&cloudshell_tutorial=TUTORIAL.md) |
| <img src="assets/diagrams/gcp.org-sink.folder.png" width="180" alt=""> | **Audit logs, one folder** | Folder | [![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_git_branch=main&cloudshell_workspace=deployments/02-audit-logs-folder&cloudshell_tutorial=TUTORIAL.md) |
| <img src="assets/diagrams/gcp.org-sink.project-pilot.png" width="180" alt=""> | **Audit logs, one project** | Project | [![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_git_branch=main&cloudshell_workspace=deployments/02-audit-logs-project&cloudshell_tutorial=TUTORIAL.md) |
| <img src="assets/diagrams/gcp.workspace.png" width="180" alt=""> | **Google Workspace logs** | Project | [![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_git_branch=main&cloudshell_workspace=deployments/04-workspace&cloudshell_tutorial=TUTORIAL.md) |
| <img src="assets/diagrams/gcp.scc-findings.png" width="180" alt=""> | **Security Command Center findings** | Organization | [![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_git_branch=main&cloudshell_workspace=deployments/06-scc-findings&cloudshell_tutorial=TUTORIAL.md) |
| <img src="assets/diagrams/gcs-pubsub-notifications.png" width="180" alt=""> | **Logs in a Cloud Storage bucket** | Project | [![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_git_branch=main&cloudshell_workspace=deployments/08-bucket-logs&cloudshell_tutorial=TUTORIAL.md) |
| <img src="assets/diagrams/gcp.asset-inventory.png" width="180" alt=""> | **Asset and IAM changes** | Organization | [![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_git_branch=main&cloudshell_workspace=deployments/07-asset-inventory&cloudshell_tutorial=TUTORIAL.md) |
| | **Monitoring** | | |
| <img src="assets/diagrams/gcp.monitoring.png" width="180" alt=""> | **Pipeline health alerts** | Project | [![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_git_branch=main&cloudshell_workspace=deployments/05-health-alerts&cloudshell_tutorial=TUTORIAL.md) |
| | **Archive** | | |
| <img src="assets/diagrams/gcp.gcs-archive.png" width="180" alt=""> | **Log archive bucket** | Organization | [![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates&cloudshell_git_branch=main&cloudshell_workspace=deployments/09-log-archive&cloudshell_tutorial=TUTORIAL.md) |

Templates live under `templates/<cloud>/`. Details for each are in Abstract Cloud Onboarding and in the template's own docs.
