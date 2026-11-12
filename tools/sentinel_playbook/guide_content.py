"""Content copied verbatim from the Sentinel guide's build.py (abstract-customer-os report-output/sentinel-destination-2026-11-07/
guide/build.py), so the playbook never imports that file: it reads files outside this repository at import time.

VERIFY_KQL is the guide's verify() acceptance query, run against the lab on 2026-11-10, where it returned rows per table."""

# The Deploy to Azure link exactly as the solution's README generates it.
DEPLOY_SOLUTION = ("https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2F"
                   "abstract-cloud-templates%2Fmain%2Ftemplates%2Fazure%2Fazure-destination-sentinel-solution%2Fazuredeploy.json/"
                   "createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2Fabstract-cloud-templates%2Fmain%2F"
                   "templates%2Fazure%2Fazure-destination-sentinel-solution%2FcreateUiDefinition.json")

# The Deploy to Azure link exactly as the discovery template's README generates it.
DEPLOY_DISCOVERY = ("https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2F"
                    "abstract-cloud-templates%2Fmain%2Ftemplates%2Fazure%2Fazure-destination-sentinel-discovery%2Fazuredeploy.json/"
                    "createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2Fabstract-cloud-templates%2Fmain%2F"
                    "templates%2Fazure%2Fazure-destination-sentinel-discovery%2FcreateUiDefinition.json")

VERIFY_KQL = ("// Abstract rows that arrived in the last hour, in every table the routes write\n"
              "let since = ago(1h);\nunion isfuzzy=true\n"
              " (AbstractEventLogs_CL | where ingestion_time() > since and isnotempty(acs_type) | summarize Rows = count() by Table = \"AbstractEventLogs_CL\"),\n"
              " (union withsource = Table ASim*Logs | where ingestion_time() > since and isnotempty(tostring(AdditionalFields.AbstractEventId)) | summarize Rows = count() by Table),\n"
              " (CommonSecurityLog | where ingestion_time() > since and CollectorHostName == \"Abstract\" | summarize Rows = count() by Table = \"CommonSecurityLog\"),\n"
              " (Syslog | where ingestion_time() > since and CollectorHostName == \"Abstract\" | summarize Rows = count() by Table = \"Syslog\"),\n"
              " (AWSCloudTrail | where ingestion_time() > since | summarize Rows = count() by Table = \"AWSCloudTrail\"),\n"
              " (OktaV2_CL | where ingestion_time() > since | summarize Rows = count() by Table = \"OktaV2_CL\"),\n"
              " (CrowdStrikeHostsV2_CL | where ingestion_time() > since | summarize Rows = count() by Table = \"CrowdStrikeHostsV2_CL\")\n"
              "| order by Table asc\n\n"
              "// Anything Azure refused or dropped, last 4 hours (must be empty)\nDCRLogErrors\n| where TimeGenerated > ago(4h)\n| summarize Rows = count() by OperationName, Message")

PARSER_KQL = "ASim_AbstractEvent\n| where TimeGenerated > ago(1h)\n| summarize Rows = count() by AbstractSourceTable, EventVendor, EventProduct"

# The discovery report's files, as the guide's discovery() step "Open the report" lists them.
REPORT_FILES = [
    ("report.html", "The report"),
    ("inventory.zip", "Everything below in one file"),
    ("csv/*.csv", "One file per area"),
    ("summary.json", "Totals and the status of each area"),
    ("read_errors.csv", "Anything that could not be read, why, and the role that would grant it"),
]

# The guide's "What the report holds" table.
REPORT_SHEETS = [
    ("Overview", "Billable volume per day, tables with data, analytics rules enabled and the areas read"),
    ("Tables", "Each table's volume and plan, and what reads it"),
    ("Tier and benefits", "The workspace's tier and the benefits Microsoft applied"),
    ("Connectors", "Data connectors and data collection rules"),
    ("Content", "Analytics rules, hunting queries, workbooks and playbooks, and the tables each reaches"),
    ("UEBA and SOC optimization", "UEBA settings and Microsoft's SOC optimization recommendations"),
    ("CEF and Syslog", "Senders and their device vendors and products"),
    ("Data lake", "Tables on the lake tier"),
    ("Readiness", "What the Abstract routes would need in this workspace"),
    ("TCO", "Measured volume at list price, with each price's source and date"),
    ("Not read", "Anything the identity could not read"),
]
