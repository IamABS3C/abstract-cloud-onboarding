# Abstract Security — Google Cloud templates

Everything needed to send Google Cloud logs to Abstract. Each template lists what it creates and what it never touches; you deploy it in your own account, with your own credentials.

| | Template | Scope | Deploy |
|---|---|---|---|
| <img src="images/diagrams/gcp-orgwide-audit-logs.png" width="180" alt=""> | **All of GCP through one organization sink to Pub/Sub** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.pubsub.audit-logs) |
| <img src="images/diagrams/gcp.org-sink.folder.png" width="180" alt=""> | **Folder-scope log sink to Pub/Sub** | Folder | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.org-sink.folder) |
| <img src="images/diagrams/gcp.org-sink.project-pilot.png" width="180" alt=""> | **Single-project pilot sink to Pub/Sub** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.org-sink.project-pilot) |
| <img src="images/diagrams/gcp.workspace.png" width="180" alt=""> | **Google Workspace identity logs through the Reports API** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.workspace) |
| <img src="images/diagrams/gcp.audit-config.png" width="180" alt=""> | **Enable Data Access audit logs** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.audit-config) |
| <img src="images/diagrams/gcp.bootstrap.png" width="180" alt=""> | **Bootstrap the GCP logging project** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.bootstrap) |
| <img src="images/diagrams/gcp.scc-findings.png" width="180" alt=""> | **Security Command Center findings to Pub/Sub** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.scc-findings) |
| <img src="images/diagrams/gcp.gcs-archive.png" width="180" alt=""> | **Cold archive of GCP logs in Cloud Storage** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.gcs-archive) |
| <img src="images/diagrams/gcs-pubsub-notifications.png" width="180" alt=""> | **Logs already in a Cloud Storage bucket, through Pub/Sub notifications** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.gcs.pubsub-notifications) |
| <img src="images/diagrams/gcp.monitoring.png" width="180" alt=""> | **Alert on the GCP log pipeline itself** | Project | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.monitoring) |
| <img src="images/diagrams/gcp.asset-inventory.png" width="180" alt=""> | **Cloud Asset Inventory resource and IAM-policy changes to Pub/Sub** | Organization | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/gcp.asset-inventory) |

**Launch Stack** and **Deploy** open the template in Abstract Cloud Onboarding (sign-in required): one click to the console or to a cloud shell with the template already downloaded.

## Or from Google Cloud Shell

```bash
git clone https://github.com/IamABS3C/abstract-gcp-templates.git && cd abstract-gcp-templates
export ORG_ID=<org-id>
export LOG_PROJECT=<log-project-id>

# Read-only preflight: roles/logging.configWriter at the organization is the blocker.
scripts/preflight.sh --project "$LOG_PROJECT" --org-id "$ORG_ID"

cd deployments/01-organization
terraform init
terraform plan  -var org_id="$ORG_ID" -var log_project="$LOG_PROJECT"
terraform apply -var org_id="$ORG_ID" -var log_project="$LOG_PROJECT"

# Or without Terraform: dry run by default, add --confirm to apply.
# scripts/deploy-abstract-gcp.sh --scope organization \
#   --scope-id "$ORG_ID" --log-project "$LOG_PROJECT"
```

Each template's parameters, permissions and checks are in the file itself and in `docs/`.
