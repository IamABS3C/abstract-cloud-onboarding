"""Files the manual guide's steps load, generated from the template sources (never typed).

The Check Point rule is the solution template's main rule for the Check Point values both guides use (nativeVendors
[csl-cef], enableAsim false, excludeAsimFromAbstractTable true): the catch-all into AbstractEventLogs_CL, which drops what the
csl-cef lane takes, and the csl-cef lane into CommonSecurityLog. It is computed from the compiled template (azuredeploy.json)
by tools/templates/armeval.py and kept in manual_checkpoint_rule.json; `python -m tools.sentinel_guides.manual_files --refresh-rule`
rewrites that file, and a test fails when the file and the template disagree."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from tools.sentinel_playbook import manual_steps as ms

REPO = Path(__file__).resolve().parents[2]
SETTINGS_SCRIPT = REPO / "templates/azure/azure-destination-sentinel-solution/scripts/get-abstract-settings.sh"
LANES = REPO / "templates/azure/azure-destination-sentinel-solution/content/native-lanes.generated.json"
SCHEMA = REPO / "templates/azure/_modules/sentinel/sentinel-destination.schema.json"
SAMPLE = REPO / "templates/azure/_modules/sentinel/all_fields.json"
CONTENT_FILES = ["ASim_AbstractEvent.kql", "rule-high-or-critical.json", "rule-finding.json", "rule-data-stopped.json",
                 "rule-ingestion-errors.json", "rule-new-source.json", "rule-repeated-auth-failures.json",
                 *[f"{w}.json" for w in ms.WORKBOOK_FILES], *[f"{w}.meta.json" for w in ms.WORKBOOK_FILES], "automation-tag.json"]


def cef_lane() -> dict:
    return next(l for l in json.loads(LANES.read_text())["lanes"] if l["name"] == "csl-cef")


RULE_FILE = Path(__file__).resolve().parent / "manual_checkpoint_rule.json"
TEMPLATE = REPO / "templates/azure/azure-destination-sentinel-solution/azuredeploy.json"
# The Check Point values, the same in both guides (tools/sentinel_guides/arm.py CHECKPOINT sets them in the parameters file).
CHECKPOINT_PARAMS = {"enableAsim": False, "nativeVendors": ["csl-cef"], "excludeAsimFromAbstractTable": True}


def compiled_rules(params: dict) -> dict:
    """Every Data Collection Rule the template builds for these parameters (content off), as armeval computes them, with the
    endpoint and workspace IDs replaced by __DCE_RESOURCE_ID__ and __WORKSPACE_RESOURCE_ID__."""
    from tools.templates import armeval
    rules = armeval.data_collection_rules(json.loads(TEMPLATE.read_text()), dict({"deployContent": False}, **params))
    out = {}
    for name, props in rules.items():
        props = json.loads(json.dumps(props))
        props["dataCollectionEndpointId"] = "__DCE_RESOURCE_ID__"
        for d in props["destinations"]["logAnalytics"]:
            d["workspaceResourceId"] = "__WORKSPACE_RESOURCE_ID__"
        out[name] = {k: props[k] for k in ("streamDeclarations", "dataFlows", "destinations", "dataCollectionEndpointId")}
    return out


def refresh_rule() -> Path:
    rule = compiled_rules(CHECKPOINT_PARAMS)["abstract-dcr"]
    RULE_FILE.write_text(json.dumps({
        "description": ("The Data Collection Rule Abstract's solution template builds for the Check Point example: nativeVendors "
                        "[csl-cef], enableAsim false, excludeAsimFromAbstractTable true, every other setting at its default (the "
                        "values of tools/sentinel_guides/arm.py CHECKPOINT). Computed from templates/azure/azure-destination-"
                        "sentinel-solution/azuredeploy.json by tools/templates/armeval.py, with the endpoint and workspace IDs "
                        "replaced by __DCE_RESOURCE_ID__ and __WORKSPACE_RESOURCE_ID__. Regenerate with `python -m "
                        "tools.sentinel_guides.manual_files --refresh-rule`; a test fails when this file and the template differ."),
        "properties": rule}, indent=2) + "\n")
    return RULE_FILE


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
    # The vendor list the template computes for the Check Point values (parserNativeVendors), not an empty list.
    ms.build_downloads(tmp, vendors=list(CHECKPOINT_PARAMS["nativeVendors"]))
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
    shutil.copyfile(SETTINGS_SCRIPT, out / SETTINGS_SCRIPT.name)   # byte for byte: a test pins it
    return sorted([*files, SETTINGS_SCRIPT.name])


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--refresh-rule"]:
        print(refresh_rule())
    else:
        print("\n".join(build(Path(sys.argv[1]))))
