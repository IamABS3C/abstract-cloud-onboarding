# Abstract Security — Google Cloud templates

Everything needed to send Google Cloud logs to Abstract. Each template lists what it creates and what it never touches; you deploy it in your own account, with your own credentials.

## Guided setup (recommended)

One walkthrough creates and checks everything, in order: project, permissions, pipeline, Data Access, Google Workspace and alerts. Nothing changes until you say yes.

```bash
git clone https://github.com/IamABS3C/abstract-gcp-templates.git && cd abstract-gcp-templates
cloudshell launch-tutorial WALKTHROUGH.md     # in Cloud Shell: opens the walkthrough beside the terminal
./scripts/abstract-gcp-setup.sh               # anywhere with gcloud; add --check to verify only
```

## Templates

| | Template | Scope | Deploy |
|---|---|---|---|
| | **Set up first** | | |
| <img src="images/diagrams/gcp.bootstrap.png" width="180" alt=""> | **Logging project** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.bootstrap) |
| <img src="images/diagrams/gcp.audit-config.png" width="180" alt=""> | **Data Access audit logging** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.audit-config) |
| | **Sources** | | |
| <img src="images/diagrams/gcp-orgwide-audit-logs.png" width="180" alt=""> | **Audit logs, whole organization** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.pubsub.audit-logs) |
| <img src="images/diagrams/gcp.org-sink.folder.png" width="180" alt=""> | **Audit logs, one folder** | Folder | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.org-sink.folder) |
| <img src="images/diagrams/gcp.org-sink.project-pilot.png" width="180" alt=""> | **Audit logs, one project** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.org-sink.project-pilot) |
| <img src="images/diagrams/gcp.workspace.png" width="180" alt=""> | **Google Workspace logs** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.workspace) |
| <img src="images/diagrams/gcp.scc-findings.png" width="180" alt=""> | **Security Command Center findings** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.scc-findings) |
| <img src="images/diagrams/gcs-pubsub-notifications.png" width="180" alt=""> | **Logs in a Cloud Storage bucket** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.gcs.pubsub-notifications) |
| <img src="images/diagrams/gcp.asset-inventory.png" width="180" alt=""> | **Asset and IAM changes** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.asset-inventory) |
| | **Monitoring** | | |
| <img src="images/diagrams/gcp.monitoring.png" width="180" alt=""> | **Pipeline health alerts** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.monitoring) |
| | **Archive** | | |
| <img src="images/diagrams/gcp.gcs-archive.png" width="180" alt=""> | **Log archive bucket** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.gcs-archive) |

**Launch Stack** and **Deploy** open the template in Abstract Cloud Onboarding (sign-in required): one click to the console or to a cloud shell with the template already downloaded.

## Or from Google Cloud Shell

```bash
git clone https://github.com/IamABS3C/abstract-gcp-templates.git && cd abstract-gcp-templates
export ORG_ID=<org-id>
export LOG_PROJECT=<log-project-id>

# Read-only preflight: roles/logging.configWriter at the organization is the blocker.
scripts/preflight.sh --project "$LOG_PROJECT" --org-id "$ORG_ID"

cd deployments/02-audit-logs-organization
terraform init
terraform plan  -var org_id="$ORG_ID" -var log_project="$LOG_PROJECT"
terraform apply -var org_id="$ORG_ID" -var log_project="$LOG_PROJECT"

# Or without Terraform: dry run by default, add --confirm to apply.
# scripts/deploy-abstract-gcp.sh --scope organization \
#   --scope-id "$ORG_ID" --log-project "$LOG_PROJECT"
```

Each template's parameters, permissions and checks are in the file itself and in `docs/`.

<details><summary>Renamed folders (for older copies)</summary>

`deployments/00-assessment` → `deployments/00-preflight`  
`deployments/06-bootstrap` → `deployments/01-logging-project`  
`deployments/01-organization` → `deployments/02-audit-logs-organization`  
`deployments/02-folder` → `deployments/02-audit-logs-folder`  
`deployments/03-project-pilot` → `deployments/02-audit-logs-project`  
`deployments/05-audit-config` → `deployments/03-data-access`  
`deployments/10-monitoring` → `deployments/05-health-alerts`  
`deployments/07-scc-findings` → `deployments/06-scc-findings`  
`deployments/11-asset-inventory` → `deployments/07-asset-inventory`  
`deployments/09-gcs-notifications` → `deployments/08-bucket-logs`  
`deployments/08-gcs-archive` → `deployments/09-log-archive`  

Move your `backend.tf`, `terraform.tfvars`, `.terraform/` and any local state into the new folder before `plan`. State keys keep the old names, so remote state is still found.

</details>
