"""The ARM/Bicep customer guide (docs/public/sentinel-arm), built by tools/sentinel_guides/arm.py.

What it checks: the page names every resource type in azuredeploy.json, top level and nested; files/azuredeploy.json is the
template byte for byte; the Check Point parameters file names only real parameters with allowed values; the resource walk
deploys exactly what the recorded what-if says, type by type; and the page passes the wording gates. The wording gate strips
URLs first, because the published template's address and the clone command name the hosting site by design."""
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from tools.sentinel_guides import arm
from tools.sentinel_playbook.wording import INTERNAL, banned_hits, internal_hits, visible_text

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "docs/public/sentinel-arm"
TEMPLATE = json.loads(arm.TEMPLATE.read_text(encoding="utf-8"))
PROOF = json.loads(arm.PROOF.read_text(encoding="utf-8"))
GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


@pytest.fixture(scope="module")
def page() -> str:
    arm.build(OUT)
    return (OUT / "index.html").read_text(encoding="utf-8")


def test_page_lists_every_resource_type(page):
    text = visible_text(page)
    missing = sorted({t for t in arm.all_types(TEMPLATE) if t not in text})
    assert not missing, missing


def test_walk_covers_every_resource():
    rows = arm.walk(TEMPLATE)
    assert len(rows) == len(arm.all_types(TEMPLATE)) == PROOF["template"]["resources_total"]


def test_walk_matches_recorded_whatif():
    """The resources the walk deploys, per type, equal the what-if's non-Ignore changes (nested deployments themselves are not
    listed by what-if)."""
    short = lambda t: t.replace("Microsoft.OperationalInsights/workspaces/providers/", "Microsoft.SecurityInsights/")
    walk = Counter()
    for r in arm.walk(TEMPLATE):
        if r["deployed"] and r["type"] != "Microsoft.Resources/deployments":
            walk[short(r["type"])] += r["copies"]
    whatif = Counter(c["type"] for c in PROOF["whatif"]["changes"] if c["changeType"] != "Ignore")
    # The recorded run predates the removal of the solution's second workbook; later_removed names exactly what left since.
    assert walk + Counter(PROOF["whatif"].get("later_removed", {})) == whatif
    assert PROOF["whatif"]["status"] == "Succeeded" and "Delete" not in PROOF["whatif"]["counts"]
    # Check Point is stored once with no ASIM route: the csl-cef lane writes CommonSecurityLog, and the catch-all drops what that
    # lane takes (measured on the what-if's computed rule, not read from the Bicep).
    streams = {f["outputStream"]: f for f in PROOF["whatif_dcr"]["dataFlows"]}
    assert set(streams) == {"Custom-AbstractEventLogs_CL", "Microsoft-CommonSecurityLog"}
    assert streams["Custom-AbstractEventLogs_CL"]["drops_cef_lane"]
    assert not streams["Microsoft-CommonSecurityLog"]["drops_cef_lane"]
    params = arm.checkpoint_parameters()["parameters"]
    assert "excludeNativeVendorsFromAsim" not in params  # left at its default (true)
    assert "enableAsim" not in params and "asimSchemas" not in params  # no ASIM route: store once does not need one
    assert params["excludeAsimFromAbstractTable"]["value"] is True


def test_template_copy_is_byte_identical(page):
    assert (OUT / "files/azuredeploy.json").read_bytes() == arm.TEMPLATE.read_bytes()
    assert PROOF["template"]["sha256"] == arm.template_facts()["sha256"], "arm_proof.json is stale: rerun --record"


def test_template_is_one_nested_file():
    facts = arm.template_facts()
    assert facts["templateLink"] == 0 and facts["relativePath"] == 0 and facts["primaryScriptUri"] == 0
    assert facts["nested_deployments"] >= 5
    assert PROOF["bicep"]["json_equal"] is True


def test_checkpoint_parameters_are_real_and_allowed(page):
    on_disk = json.loads((OUT / "files/checkpoint.parameters.json").read_text(encoding="utf-8"))
    assert on_disk == arm.checkpoint_parameters()
    params = TEMPLATE["parameters"]
    pytype = {"bool": bool, "array": list, "string": str, "int": int, "object": dict}
    V = TEMPLATE["variables"]
    vendors = {v["option"] for v in list(V["$fxv#0"]["vendors"]) + list(V["$fxv#1"]["lanes"])}
    routes = json.loads((REPO / "templates/azure/_modules/sentinel/sentinel-asim-routes.generated.json").read_text())["routes"]
    rules = set(re.findall(r"'([a-z-]+)'", V["unknownRules"].split("lambdaVariables")[0])) - {"r"}
    for name, spec in on_disk["parameters"].items():
        assert name in params, name
        value = spec["value"]
        assert isinstance(value, pytype[params[name]["type"].lower()]), name
        if "allowedValues" in params[name]:
            assert value in params[name]["allowedValues"], name
    assert set(on_disk["parameters"]["nativeVendors"]["value"]) <= vendors
    assert set(on_disk["parameters"].get("asimSchemas", {}).get("value", [])) <= {r["name"] for r in routes}
    assert set(on_disk["parameters"]["enabledAnalyticsRules"]["value"]) <= rules


def test_wording_gates(page):
    text = visible_text(page)
    no_urls = re.sub(r"https?://\S+", " ", text)
    assert banned_hits(no_urls) == []
    assert internal_hits(text) == []
    assert not re.search(r"\b(simply|just)\b", no_urls, re.I)


def test_no_lab_names_in_public_files(page):
    """No internal name, and no GUID that the template itself does not carry (a subscription, tenant or object ID from the
    test environment would be one)."""
    known = {g.lower() for g in GUID.findall(arm.TEMPLATE.read_text(encoding="utf-8"))} | {"00000000-0000-0000-0000-000000000000"}
    for f in OUT.rglob("*"):
        if f.suffix in (".html", ".json", ".sh"):
            body = f.read_text(encoding="utf-8", errors="ignore")
            if f.name != "azuredeploy.json":  # the published template, checked byte for byte against the repository above
                assert not [n for n in INTERNAL if n.lower() in body.lower()], f.name
            assert not {g.lower() for g in GUID.findall(body)} - known, f.name


def test_every_shot_is_used_and_present(page):
    used = set(re.findall(r'src="shots/([^"]+)"', page))
    present = {p.name for p in (OUT / "shots").iterdir()}
    assert used and used <= present
    assert present <= used, present - used


def test_settings_script_is_the_templates_byte_for_byte(page):
    assert (OUT / "files/get-abstract-settings.sh").read_bytes() == (arm.TDIR / "scripts/get-abstract-settings.sh").read_bytes()
    assert "--deployment azure-destination-sentinel-solution" in visible_text(page)


def test_every_vendor_section_lists_every_option(page):
    from tools.sentinel_guides import lanes
    sec = page.split('id="vendors"')[1].split('id="update"')[0]
    for o in lanes.options():
        assert f"<code>{o['option']}</code>" in sec, o["option"]


def test_deployment_proof_is_recorded():
    d = PROOF["deployment"]
    assert d["provisioningState"] == "Succeeded" and d["dataFlowCount"] == 2 and d["rbacAssigned"] is True
