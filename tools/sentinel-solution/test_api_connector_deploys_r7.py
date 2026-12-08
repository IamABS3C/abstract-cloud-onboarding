"""Round 7 (Round 6's measured finding): the API connector item must deploy its tables, not only store them.

The api-connector piece carried Abstract-Api-DCR and the four tables only inside the contentTemplate's
properties.mainTemplate, which ARM stores as data and never deploys. An item install left the connector page with no DCR
and no tables. The nested deployment abstract-api-connector must also deploy them at its top level, the DCR after each
table; the copies inside mainTemplate stay, so a Content hub install is unchanged.

Round 9 took the top-level DCR and its endpoint out again: the portal's Connect makes its own and never used them
(lab/r7/api-connector-connect-followup.md). test_api_connector_trim_r9.py holds that; this file keeps the tables."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PIECE = REPO / "templates/azure/_pieces/azure-destination-sentinel-solution/api-connector/azuredeploy.json"
SOLUTION = REPO / "templates/azure/azure-destination-sentinel-solution/azuredeploy.json"
PULL = REPO / "tools/sentinel-ccf/pull/mainTemplate.json"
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
def test_tables_deploy_at_the_top_level(path):
    doc = json.loads(path.read_text())
    tpl = doc if path == PULL else nested(doc)
    tables = top(tpl, "Microsoft.OperationalInsights/workspaces/tables")
    names = sorted(t["name"] for t in tables)
    assert names == sorted(f"[concat(parameters('workspace'), '/{t}')]" for t in TABLES), names
    # Every output stream of the stored rule (the one Connect copies) is a table this deployment makes.
    ct = [r for r in top(tpl, "Microsoft.OperationalInsights/workspaces/providers/contentTemplates")
          if r["properties"].get("contentKind") == "DataConnector"]
    dcr = next(r for r in ct[0]["properties"]["mainTemplate"]["resources"] if r["type"] == "Microsoft.Insights/dataCollectionRules")
    outs = {f["outputStream"] for f in dcr["properties"]["dataFlows"] if f["outputStream"].startswith("Custom-")}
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
