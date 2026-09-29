# Naming

One convention for every template, on every cloud, in the app, the template repos and the docs.

## Template names

`<What it collects, sends or sets up>[, <variant>]`

- Sentence case, six words at most, no verbs, no "Abstract".
- The format (Bicep, CloudFormation, Terraform) is not in the name; it is shown beside it.
- A variant follows a comma only when there is more than one of the same thing:
  `Audit logs, one folder` · `Sentinel destination, app by script` · `S3 log sources, Terraform`.

## Kinds, always in this order

| Kind | Means |
| --- | --- |
| Set up first | Needed before anything else: the logging project, the Event Hub, Data Access settings |
| Source | Sends logs to Abstract |
| Access | Credentials or roles Abstract signs in with |
| Destination | Abstract sends data to you |
| Monitoring | Tells you when a pipeline stops |
| Archive | Keeps a copy of logs in your cloud |

## Resources the templates create

`abstract-<thing>[-<role>]`, lower case: `abstract-audit-logs` (topic), `abstract-audit-logs-sub`
(subscription), `abstract-org-audit-sink` (sink), `abstract-pubsub-reader` (service account),
`abstract-dce` / `abstract-dcr` (Azure). Never rename a deployed resource to follow this: most
renames replace the resource.

## Ids

`<cloud>.<service>.<variant>`, as in `app/catalog/entries.yml`. Ids are permanent: the app's
page addresses, the corpus and the Notion registry all key on them.

## Where the names live

`app/catalog/entries.yml` is the only place a template name is written. The app, the template
repo READMEs (`export/gen_public_readmes.py`) and the GCP walkthrough are generated from it.

## Folder and file names

GCP deployment folders are numbered in the order they are set up. AWS CloudFormation files are
named after the template. Azure file names are unchanged, because public Deploy to Azure links
point at them.

| Was | Now |
| --- | --- |
| `deployments/00-assessment` | `deployments/00-preflight` |
| `deployments/06-bootstrap` | `deployments/01-logging-project` |
| `deployments/01-organization` | `deployments/02-audit-logs-organization` |
| `deployments/02-folder` | `deployments/02-audit-logs-folder` |
| `deployments/03-project-pilot` | `deployments/02-audit-logs-project` |
| `deployments/05-audit-config` | `deployments/03-data-access` |
| `deployments/04-workspace` | `deployments/04-workspace` |
| `deployments/10-monitoring` | `deployments/05-health-alerts` |
| `deployments/07-scc-findings` | `deployments/06-scc-findings` |
| `deployments/11-asset-inventory` | `deployments/07-asset-inventory` |
| `deployments/09-gcs-notifications` | `deployments/08-bucket-logs` |
| `deployments/08-gcs-archive` | `deployments/09-log-archive` |
| `abstract-aws-s3sqs.yaml` | `s3-log-source.yaml` |
| `abstract-aws-master.yaml` | `s3-log-sources-multi.yaml` |
| `abstract-helper.yaml` | `s3-log-sources-helper.yaml` |
| `abstract-aws-cloudwatch-logs.yaml` | `cloudwatch-logs-source.yaml` |
| `abstract-aws-kinesis.yaml` | `kinesis-source.yaml` |
| `abstract-aws-waf-security-lake.yaml` | `security-lake-source.yaml` |
| `abstract-iam-role-s3-sqs.yaml` | `read-role.yaml` |

Terraform state keys keep the old folder names (`prefix` in each `backend.tf.example`, and
`remote_state_prefix`), so state that already exists is still found. Like ids, they never change.
