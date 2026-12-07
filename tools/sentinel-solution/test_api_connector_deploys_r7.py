"""Round 7 (Round 6's measured finding): the API connector item must deploy its DCR and tables, not only store them.

The api-connector piece carried Abstract-Api-DCR and the four tables only inside the contentTemplate's
properties.mainTemplate, which ARM stores as data and never deploys. An item install left the connector page with no DCR
and no tables. The nested deployment abstract-api-connector must also deploy them at its top level, the DCR after each
table; the copies inside mainTemplate stay, so a Content hub install is unchanged."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PIECE = REPO / "templates/azure/_pieces/azure-destination-sentinel-solution/api-connector/azuredeploy.json"
SOLUTION = REPO / "templates/azure/azure-destination-sentinel-solution/azuredeploy.json"
PULL = REPO / "tools/sentinel-ccf/pull/mainTemplate.json"
# Matt's decision (round 7): one rule per workspace, so two workspaces in one resource group keep their own. DCR names
# are at most 64 characters: the prefix is 17, so the workspace name is cut at 47.
DCR = "[concat('Abstract-Api-DCR-', take(parameters('workspace'), 47))]"
TABLES = ["AbstractInsights_CL", "AbstractRules_CL", "AbstractVolume_CL", "AbstractMttx_CL"]


def nested(doc):
    """The template of the abstract-api-connector deployment, wherever it sits."""
    stack = [doc]
    while stack:
        n = stack.pop()
        if isinstance(n, dict):
            if n.get("type") == "Microsoft.Resources/deployments" and n.get("name") == "abstract-api-connector":
                return n["properties"]["template"]
            stack.extend(n.values())
        elif isinstance(n, list):
            stack.extend(n)
    raise AssertionError("no abstract-api-connector deployment")


def top(tpl, rtype):
    return [r for r in tpl["resources"] if r["type"] == rtype]


@pytest.mark.parametrize("path", [PIECE, SOLUTION, PULL], ids=["piece", "solution", "pull-package"])
def test_dcr_and_tables_deploy_at_the_top_level(path):
    doc = json.loads(path.read_text())
    tpl = doc if path == PULL else nested(doc)
    tables = top(tpl, "Microsoft.OperationalInsights/workspaces/tables")
    names = sorted(t["name"] for t in tables)
    assert names == sorted(f"[concat(parameters('workspace'), '/{t}')]" for t in TABLES), names
    dcrs = top(tpl, "Microsoft.Insights/dataCollectionRules")
    assert [d["name"] for d in dcrs] == [DCR]
    deps = dcrs[0].get("dependsOn", [])
    for t in TABLES:
        assert any(t in d for d in deps), f"the DCR does not wait for {t}: {deps}"
    # Measured (evidence 603): the DCR is refused with InvalidEndpoint unless the workspace-named DCE exists, and
    # nothing else creates it, so the deployment makes it and the DCR waits for it.
    dces = top(tpl, "Microsoft.Insights/dataCollectionEndpoints")
    assert [d["name"] for d in dces] == ["[parameters('workspace')]"]
    assert dcrs[0]["properties"]["dataCollectionEndpointId"] == "[variables('dataCollectionEndpointId1')]"
    assert any("dataCollectionEndpoints" in d for d in deps)
    # Every output stream of the DCR's custom tables is a table this deployment makes.
    outs = {f["outputStream"] for f in dcrs[0]["properties"]["dataFlows"] if f["outputStream"].startswith("Custom-")}
    assert outs == {f"Custom-{t}" for t in TABLES}


@pytest.mark.parametrize("path", [PIECE, SOLUTION, PULL], ids=["piece", "solution", "pull-package"])
def test_the_content_hub_copies_stay(path):
    doc = json.loads(path.read_text())
    tpl = doc if path == PULL else nested(doc)
    ct = [r for r in top(tpl, "Microsoft.OperationalInsights/workspaces/providers/contentTemplates")
          if r["properties"].get("contentKind") == "DataConnector"]
    inner = ct[0]["properties"]["mainTemplate"]["resources"]
    assert sorted(r["name"] for r in inner if r["type"].endswith("/tables")) == sorted(TABLES)
    assert [r["name"] for r in inner if r["type"] == "Microsoft.Insights/dataCollectionRules"] == ["Abstract-Api-DCR"]   # Connect reads this one: test_ccf_connect.py
