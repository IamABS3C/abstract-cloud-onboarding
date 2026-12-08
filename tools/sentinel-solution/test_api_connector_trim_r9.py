"""Round 9: the API connector deploys no rule and no endpoint of its own at the top level, and still deploys its four tables.

Measured on 2026-12-07 (lab/r7/api-connector-connect-followup.md): the portal's Connect builds its own rule,
Microsoft-Sentinel-Abstract-Api-DCR-<12 characters of the workspace customer id>, from the rule stored in the
contentTemplate, and its own endpoint, ASI-<customer id>. All four pollers wrote through those. Nothing used the top-level
rule Abstract-Api-DCR-<workspace> or the endpoint named after the workspace that round 7 (952b9293) added, so they go.
The four tables stay at the top level: workbooks and rules query them before anyone connects. The stored copies inside the
contentTemplate stay unchanged (test_api_connector_deploys_r7.py, test_ccf_connect.py)."""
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


@pytest.mark.parametrize("path", [PIECE, SOLUTION, PULL], ids=["piece", "solution", "pull-package"])
def test_no_top_level_rule_or_endpoint(path):
    doc = json.loads(path.read_text())
    tpl = doc if path == PULL else nested(doc)
    types = [r["type"] for r in tpl["resources"]]
    assert "Microsoft.Insights/dataCollectionRules" not in types, "the API connector deploys a rule Connect never uses"
    assert "Microsoft.Insights/dataCollectionEndpoints" not in types, "the API connector deploys an endpoint Connect never uses"
    # Nothing left waits for, or points at, the removed resources.
    text = json.dumps(tpl["resources"])
    assert "resourceId('Microsoft.Insights/dataCollectionEndpoints'" not in text
    assert "Abstract-Api-DCR-'" not in text


@pytest.mark.parametrize("path", [PIECE, SOLUTION, PULL], ids=["piece", "solution", "pull-package"])
def test_the_four_tables_still_deploy(path):
    doc = json.loads(path.read_text())
    tpl = doc if path == PULL else nested(doc)
    names = sorted(r["name"] for r in tpl["resources"] if r["type"] == "Microsoft.OperationalInsights/workspaces/tables")
    assert names == sorted(f"[concat(parameters('workspace'), '/{t}')]" for t in TABLES), names
