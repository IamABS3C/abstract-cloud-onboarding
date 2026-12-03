"""A rerun must run the Abstract destination script again, or an existing destination is never updated.

Measured 2026-12-03 (lab evidence 210): without forceUpdateTag, Azure treated the second deployment of the
deploymentScripts resource (same name, same properties shape) as done; Abstract kept the old client ID and got no
family destination. With forceUpdateTag = utcNow() the rerun updated the same configuration in place.
"""
import json
from pathlib import Path

SOL = Path(__file__).resolve().parents[2] / "templates/azure/azure-destination-sentinel-solution"


def _all(resources):
    for r in resources if isinstance(resources, list) else resources.values():
        yield r
        if r["type"] == "Microsoft.Resources/deployments":
            yield from _all(r["properties"]["template"]["resources"])


def test_destination_script_runs_on_every_deployment():
    tpl = json.loads((SOL / "azuredeploy.json").read_text())
    dest = [r for r in _all(tpl["resources"]) if r["type"] == "Microsoft.Resources/deploymentScripts"
            and "abstract-destination" in json.dumps(r.get("name", ""))]
    assert len(dest) == 1
    assert dest[0]["properties"].get("forceUpdateTag") == "[parameters('forceUpdateTag')]"
    bicep = (SOL / "abstract-destination.bicep").read_text()
    assert "param forceUpdateTag string = utcNow()" in bicep


def test_the_rerun_is_recorded():
    ev = json.loads((Path(__file__).resolve().parent / "lab/evidence/210-destination-update-rerun.json").read_text())
    assert "forceUpdateTag" in json.dumps(ev)
