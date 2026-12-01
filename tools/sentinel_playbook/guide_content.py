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

# ---------------------------------------------------------------------------------------------------------------------
# The guided installer (templates/azure/azure-destination-sentinel-solution/scripts/Install-AbstractSentinel.ps1).
# ---------------------------------------------------------------------------------------------------------------------
from tools.sentinel_wizards.export import REPO_URL  # noqa: E402  the mirror's clone URL, built from tools/templates/links.MIRROR

# The ONE release tag the guide's Cloud Shell command clones. scripts/publish-mirror.sh names a tag at each publish
# (release-<UTC time>-<commit>), so this is bumped by hand to the first release that carries the installer, then the guide is
# rebuilt. The Deploy to Azure links stay on links.BRANCH: publish.check_mirror requires that of every portal link.
GUIDE_TAG = "release-20261201T190019Z-42f4b16"
SOLUTION_DIR = "templates/azure/azure-destination-sentinel-solution"
INSTALLER = "Install-AbstractSentinel.ps1"

# The installer reads azuredeploy.json and content/ from the folder above its own, so it runs from a clone of the template
# folder, never as a lone download. A clone on the tag also lets it record that tag in abstract-sentinel-settings.json.
INSTALLER_CLONE = (f"git clone --depth 1 --branch {GUIDE_TAG} {REPO_URL}\n"
                   f"cd abstract-cloud-templates/{SOLUTION_DIR}/scripts\n"
                   f"./{INSTALLER}")
INSTALLER_REPLAY = f"./{INSTALLER} -AnswersFile <output-folder>/abstract-sentinel-answers.json -NonInteractive -Yes"
# The same clone, for the command-line route: deploy.sh, Bicep and Terraform all run from the solution folder.
CLI_CLONE = (f"git clone --depth 1 --branch {GUIDE_TAG} {REPO_URL}\n"
             f"cd abstract-cloud-templates/{SOLUTION_DIR}")

# The installer's levels and exit codes, in its own words (the script's .DESCRIPTION block).
INSTALLER_LEVELS = [
    ("Quick", "Three questions: subscription, workspace and app. Every other value is kept from the last deployment of this "
              "solution in the resource group, or is the template default."),
    ("Standard", "The main choices: ASIM, lake, vendors, lane families, content switches and Key Vault."),
    ("Advanced", "Every parameter of the template, grouped by module, with its description and the recommended value."),
    ("Answers file", "<code>-AnswersFile</code> replays a saved run from <code>abstract-sentinel-answers.json</code>. "
                     "Add <code>-NonInteractive -Yes</code> to run it with no prompts, for example from a pipeline."),
]
INSTALLER_FILES = [
    ("abstract-sentinel-settings.json", "Every value Abstract needs: tenant ID, client ID, endpoint, each rule's immutable ID and "
                                        "stream, the workspace, and the template version and release. No secret."),
    ("abstract-sentinel-summary.md", "The same in plain words, to hand to Abstract."),
    ("abstract-sentinel-answers.json", "Every choice made, to run it again with <code>-AnswersFile</code>."),
    ("abstract-sentinel-parameters.json", "The parameters passed to the deployment, without secure values."),
]
INSTALLER_EXIT_CODES = [
    ("0", "Done"), ("1", "A step failed"), ("2", "Bad arguments or answers file"),
    ("3", "A lane family rule name is taken by a rule this solution did not make"), ("4", "Preflight failed"),
    ("5", "Stopped at the preview"), ("6", "A verification check failed"),
]


def analytics_rules() -> list[tuple[str, str]]:
    """(enabledAnalyticsRules id, rule name) from the installer's own data block, so the guide lists the ids the template takes."""
    import json
    import re
    from pathlib import Path

    ps1 = (Path(__file__).resolve().parents[2] / SOLUTION_DIR / "scripts" / INSTALLER).read_text(encoding="utf-8")
    block = re.search(r"# data:analytics-rules.*?\n\$script:AnalyticsRules = @'\n(.*?)\n'@", ps1, re.S)
    if not block:
        raise ValueError("the installer has no data:analytics-rules block")
    return [(r["id"], r["displayName"]) for r in json.loads(block.group(1))]


# ---------------------------------------------------------------------------------------------------------------------
# Every Sentinel template folder, labelled. The solution is the single front door; the template matrix of 2026-11-30
# (abstract-customer-os report-output/microsoft-sentinel-center-2026-11-25/center/template-matrix-2026-11-30.md,
# "Recommended labels") gives each other folder a "use this only when" line. A test keeps one label per folder.
# ---------------------------------------------------------------------------------------------------------------------
TEMPLATE_LABELS = {
    "azure-destination-sentinel-solution": "Start here. The data plane, vendor lanes, content and discovery in one deployment, each "
                                           "with its own switch.",
    "azure-destination-sentinel": "Use this only when you need a workspace tier other than the default, a workspace without Microsoft "
                                  "Sentinel, a table with another name or shape, or the role granted to a user or group. Otherwise it is "
                                  "the part of the solution that builds the data plane.",
    "azure-destination-sentinel-app-by-graph": "Use this only when a command-line deployment must create the Abstract app and no "
                                               "privileged identity may exist beforehand. Then deploy the solution with the same "
                                               "endpoint and rule names.",
    "azure-destination-sentinel-app-by-script": "Use this only when a team that works in the portal must have the app created for it "
                                                "and accepts a privileged identity made beforehand. Then deploy the solution with the "
                                                "same rule names and principalId empty.",
    "azure-destination-sentinel-discovery": "Use this only to inventory a workspace in another resource group or subscription, with "
                                            "nothing else deployed. The solution runs the same inventory in its own resource group.",
    "azure-destination-sentinel-content-pack": "Not for customers. It is the input the solution's content is built from, and deployed "
                                               "beside the solution it would install an older version of the same content.",
}
