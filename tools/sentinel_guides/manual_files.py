"""Files the manual guide's steps load, generated from the template sources (never typed).

The Check Point rule is the solution template's main rule for the template guide's Check Point values (nativeVendors csl-cef,
ASIM NetworkSession for other sources, store once): the catch-all into AbstractEventLogs_CL without Check Point, the ASIM
NetworkSession route without Check Point, and the csl-cef lane into CommonSecurityLog. See manual_checkpoint_rule.json."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from tools.sentinel_playbook import manual_steps as ms

REPO = Path(__file__).resolve().parents[2]
LANES = REPO / "templates/azure/azure-destination-sentinel-solution/content/native-lanes.generated.json"
SCHEMA = REPO / "templates/azure/_modules/sentinel/sentinel-destination.schema.json"
SAMPLE = REPO / "templates/azure/_modules/sentinel/all_fields.json"
CONTENT_FILES = ["ASim_AbstractEvent.kql", "rule-high-or-critical.json", "rule-finding.json", "rule-data-stopped.json",
                 "rule-ingestion-errors.json", "rule-new-source.json", "rule-repeated-auth-failures.json",
                 "workbook-abstract.json", "automation-tag.json"]


def cef_lane() -> dict:
    return next(l for l in json.loads(LANES.read_text())["lanes"] if l["name"] == "csl-cef")


RULE_FILE = Path(__file__).resolve().parent / "manual_checkpoint_rule.json"


def checkpoint_rule() -> dict:
    """The rule body (placeholders __LOCATION__, __DCE_RESOURCE_ID__, __WORKSPACE_RESOURCE_ID__): the solution template's own rule
    for the Check Point example, as its what-if evaluates it (manual_checkpoint_rule.json says how it was taken)."""
    return {"location": "__LOCATION__", "properties": json.loads(RULE_FILE.read_text())["properties"]}


def checkpoint_template() -> dict:
    """A one-resource ARM template holding the same rule, for the portal's Deploy a custom template page."""
    props = json.loads(json.dumps(checkpoint_rule()["properties"]))
    props["dataCollectionEndpointId"] = "[resourceId('Microsoft.Insights/dataCollectionEndpoints', parameters('dataCollectionEndpointName'))]"
    props["destinations"]["logAnalytics"][0]["workspaceResourceId"] = \
        "[resourceId('Microsoft.OperationalInsights/workspaces', parameters('workspaceName'))]"
    for f in props["dataFlows"]:   # a string starting with [ is an ARM expression; none of these do, but keep it safe
        if f["transformKql"].startswith("["):
            f["transformKql"] = "[" + f["transformKql"]
    return {
        "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
        "contentVersion": "1.0.0.0",
        "parameters": {
            "workspaceName": {"type": "string", "metadata": {"description": "The Microsoft Sentinel workspace, in this resource group."}},
            "dataCollectionEndpointName": {"type": "string", "defaultValue": "abstract-dce"},
            "dataCollectionRuleName": {"type": "string", "defaultValue": "abstract-dcr"},
            "location": {"type": "string", "defaultValue": "[resourceGroup().location]",
                         "metadata": {"description": "The workspace's region."}},
        },
        "resources": [{"type": "Microsoft.Insights/dataCollectionRules", "apiVersion": "2024-03-11",
                       "name": "[parameters('dataCollectionRuleName')]", "location": "[parameters('location')]",
                       "properties": props}],
        "outputs": {"dataCollectionRuleImmutableId": {"type": "string", "value":
                    "[reference(resourceId('Microsoft.Insights/dataCollectionRules', parameters('dataCollectionRuleName')), '2024-03-11').immutableId]"}},
    }


def table_sample() -> list[dict]:
    """The custom-log wizard's sample: the template's sample plus id and type, so the wizard builds acs_id and acs_type."""
    row = dict(json.loads(SAMPLE.read_text())[0])
    row["id"] = "string"
    row["type"] = "string"
    return [dict(sorted(row.items()))]


def build(outdir: Path) -> list[str]:
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "_all"
    ms.build_downloads(tmp)
    files: dict[str, str] = {
        "abstract-table.sample.json": json.dumps(table_sample(), indent=2) + "\n",
        "abstract-table.transform.kql": json.loads(SCHEMA.read_text())["transformKql"].rstrip("\n") + "\n",
        "abstract-table.columns.txt": (tmp / "abstract-table.columns.txt").read_text(),
        "abstract-table.json": (tmp / "abstract-table.json").read_text(),
        "abstract-dcr-checkpoint.template.json": json.dumps(checkpoint_template(), indent=2) + "\n",
    }
    for n in CONTENT_FILES:
        files[n] = (tmp / n).read_text()
    shutil.rmtree(tmp)
    for n, text in files.items():
        (out / n).write_text(text)
    return sorted(files)


if __name__ == "__main__":
    import sys
    print("\n".join(build(Path(sys.argv[1]))))
