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

## Azure

| | Template | Scope | Deploy |
|---|---|---|---|
| | **Set up first** | | |
| <img src="assets/diagrams/azure-eventhub-source.png" width="180" alt=""> | **Event Hub source** | Resource group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fsource%2Feventhub-source.azuredeploy.json/createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fsource%2Feventhub-source.createUiDefinition.json) |
| | **Sources** | | |
| <img src="assets/diagrams/azure-activity-log-subscription.png" width="180" alt=""> | **Activity Log, one subscription** | Subscription | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fsubscription%2Factivitylog.azuredeploy.json/uiFormDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fsubscription%2Factivitylog.uiFormDefinition.json) |
| <img src="assets/diagrams/azure-entra-diagnostics.png" width="180" alt=""> | **Entra ID logs** | Tenant | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Ftenant%2Fentra-diagnostics.azuredeploy.json/uiFormDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Ftenant%2Fentra-diagnostics.uiFormDefinition.json) |
| <img src="assets/diagrams/azure-policy-at-scale.png" width="180" alt=""> | **Azure logs, every subscription** | Management group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fpolicy%2Fabstract-logstreams-policy.azuredeploy.json/uiFormDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fpolicy%2Fabstract-logstreams-policy.uiFormDefinition.json) |
| | **Access** | | |
| <img src="assets/diagrams/azure.policy.app-registration.png" width="180" alt=""> | **App registrations, by policy** | Management group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fpolicy%2Fabstract-appreg-policy.azuredeploy.json/uiFormDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fpolicy%2Fabstract-appreg-policy.uiFormDefinition.json) |
| <img src="assets/diagrams/azure.automation.app-registration.png" width="180" alt=""> | **App registrations, by Logic App** | Resource group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fautomation%2Fabstract-appreg-automation.azuredeploy.json/createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fautomation%2Fabstract-appreg-automation.createUiDefinition.json) |
| <img src="assets/diagrams/azure.key-vault.role-assignment.png" width="180" alt=""> | **Key Vault role assignment** | Resource group | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/azure.key-vault.role-assignment) |
| | **Destinations** | | |
| <img src="assets/diagrams/azure.sentinel.destination.png" width="180" alt=""> | **Sentinel destination** | Resource group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fdestinations%2Fsentinel-destination.azuredeploy.json/createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fdestinations%2Fsentinel-destination.createUiDefinition.json) |
| <img src="assets/diagrams/azure.sentinel.destination-with-app.png" width="180" alt=""> | **Sentinel destination, app by script** | Resource group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fdestinations%2Fsentinel-destination-with-app.azuredeploy.json/createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fdestinations%2Fsentinel-destination-with-app.createUiDefinition.json) |
| <img src="assets/diagrams/azure.sentinel.destination-graph.png" width="180" alt=""> | **Sentinel destination, app by Graph** | Resource group | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/azure.sentinel.destination-graph) |
| <img src="assets/diagrams/azure.event-hub.destination.png" width="180" alt=""> | **Event Hub destination** | Resource group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fdestinations%2Feventhub-destination.azuredeploy.json/createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fdestinations%2Feventhub-destination.createUiDefinition.json) |
| <img src="assets/diagrams/azure.managed-app.png" width="180" alt=""> | **Sentinel content pack** | Resource group | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/azure.managed-app) |
| | **Monitoring** | | |
| <img src="assets/diagrams/azure-eventhub-health-alerts.png" width="180" alt=""> | **Pipeline health alerts** | Resource group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fmonitoring%2Fpipeline-health-alerts.azuredeploy.json/createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fmonitoring%2Fpipeline-health-alerts.createUiDefinition.json) |

## Google Cloud

| | Template | Scope | Deploy |
|---|---|---|---|
| | **Set up first** | | |
| <img src="assets/diagrams/gcp.bootstrap.png" width="180" alt=""> | **Logging project** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.bootstrap) |
| <img src="assets/diagrams/gcp.audit-config.png" width="180" alt=""> | **Data Access audit logging** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.audit-config) |
| | **Sources** | | |
| <img src="assets/diagrams/gcp-orgwide-audit-logs.png" width="180" alt=""> | **Audit logs, whole organization** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.pubsub.audit-logs) |
| <img src="assets/diagrams/gcp.org-sink.folder.png" width="180" alt=""> | **Audit logs, one folder** | Folder | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.org-sink.folder) |
| <img src="assets/diagrams/gcp.org-sink.project-pilot.png" width="180" alt=""> | **Audit logs, one project** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.org-sink.project-pilot) |
| <img src="assets/diagrams/gcp.workspace.png" width="180" alt=""> | **Google Workspace logs** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.workspace) |
| <img src="assets/diagrams/gcp.scc-findings.png" width="180" alt=""> | **Security Command Center findings** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.scc-findings) |
| <img src="assets/diagrams/gcs-pubsub-notifications.png" width="180" alt=""> | **Logs in a Cloud Storage bucket** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.gcs.pubsub-notifications) |
| <img src="assets/diagrams/gcp.asset-inventory.png" width="180" alt=""> | **Asset and IAM changes** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.asset-inventory) |
| | **Monitoring** | | |
| <img src="assets/diagrams/gcp.monitoring.png" width="180" alt=""> | **Pipeline health alerts** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.monitoring) |
| | **Archive** | | |
| <img src="assets/diagrams/gcp.gcs-archive.png" width="180" alt=""> | **Log archive bucket** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.gcs-archive) |

Templates live under `templates/<cloud>/`. Details for each are in Abstract Cloud Onboarding and in the template's own docs.
