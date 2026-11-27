"""azure-access-m365-graph-apps: the two-app model, each app with its full permission list.

The permission ids are opaque GUIDs: a wrong one compiles, deploys, and consents to some other permission. So the
ids in _modules/microsoft-app-permission-ids.json must equal the ones read off the lab tenant's Microsoft Graph and Office 365 Management
APIs service principals (tools/templates/lab-evidence/azure-access-m365-graph-apps/01 and 02, 2026-11-27), and
the permission names must agree in that file, main.bicep's @allowed lists and defaults, and template.yml.
The default of each list is its whole allowed list, because the Microsoft 365 and Graph integrations always get
two apps with full per-app permissions.
"""
import json
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[3]
FOLDER = REPO / "templates" / "azure" / "azure-access-m365-graph-apps"
EVIDENCE = REPO / "tools" / "templates" / "lab-evidence" / "azure-access-m365-graph-apps"

# What microsoft_365_api 0.0.35 and microsoft_graph_api 1.8.3 ask for (manifests, main.py and the integration guide).
M365 = {"ActivityFeed.Read", "ActivityFeed.ReadDlp"}
GRAPH = {
    "AuditLog.Read.All", "Policy.Read.All", "Directory.Read.All", "SecurityAlert.Read.All", "SecurityIncident.Read.All",
    "DeviceManagementApps.Read.All", "DeviceManagementManagedDevices.Read.All", "IdentityRiskEvent.Read.All",
    "IdentityRiskyUser.Read.All", "ServiceHealth.Read.All", "SecurityIdentitiesHealth.Read.All",
    "SecurityEvents.Read.All", "Reports.Read.All", "AiEnterpriseInteraction.Read.All", "User.Read.All",
    "RoleManagement.Read.Directory", "Application.Read.All", "GroupMember.Read.All", "Device.Read.All",
}


def _evidence(name: str) -> dict[str, str]:
    text = (EVIDENCE / name).read_text(encoding="utf-8").split("\n", 1)[1]   # first line is a comment
    return {r["value"]: r["id"] for r in json.loads(text)}


def _ids() -> dict:
    return json.loads((FOLDER.parent / "_modules" / "microsoft-app-permission-ids.json").read_text(encoding="utf-8"))


def _bicep_list(param: str) -> tuple[list[str], list[str]]:
    """(allowed, default) of an array parameter in main.bicep."""
    text = (FOLDER / "main.bicep").read_text(encoding="utf-8")
    m = re.search(r"@allowed\(\[([^\]]*)\]\)\s*param " + param + r" array = \[([^\]]*)\]", text)
    assert m, f"no @allowed array parameter {param} in main.bicep"
    return re.findall(r"'([^']+)'", m.group(1)), re.findall(r"'([^']+)'", m.group(2))


def _yml_param(name: str) -> dict:
    t = yaml.safe_load((FOLDER / "template.yml").read_text(encoding="utf-8"))
    return next(p for p in t["parameters"] if p["name"] == name)


def test_ids_match_the_service_principals_read_in_the_lab():
    ids = _ids()
    graph_sp, o365_sp = _evidence("01-graph-sp-approles.json"), _evidence("02-o365mgmt-sp-approles.json")
    assert {k: graph_sp[k] for k in ids["graph"]} == ids["graph"]
    assert {k: o365_sp[k] for k in ids["office365Management"]} == ids["office365Management"]


def test_the_lists_are_exactly_what_the_integrations_ask_for():
    ids = _ids()
    assert set(ids["graph"]) == GRAPH
    assert set(ids["office365Management"]) == M365


def test_bicep_and_template_yml_agree_and_default_to_the_full_list():
    ids = _ids()
    for param, key in (("graphPermissions", "graph"), ("m365Permissions", "office365Management")):
        allowed, default = _bicep_list(param)
        y = _yml_param(param)
        assert set(allowed) == set(ids[key]), param
        assert default == allowed, f"{param}: the default must be the whole list (two apps, full permissions)"
        assert y["allowed"] == allowed and y["default"] == default, f"{param}: template.yml drifted from main.bicep"


def test_no_secret_is_created_or_output():
    text = (FOLDER / "main.bicep").read_text(encoding="utf-8")
    assert "passwordCredentials" not in text and "keyCredentials" not in text
    assert "listKeys" not in text and "addPassword" not in text
    assert not re.search(r"^output \w*[sS]ecret\w* ", text, re.M)


def test_each_app_is_consented_only_to_its_own_api():
    text = (FOLDER / "main.bicep").read_text(encoding="utf-8")
    m365 = re.search(r"resource m365App .*?\n}\n", text, re.S).group(0)
    graph = re.search(r"resource graphApp .*?\n}\n", text, re.S).group(0)
    assert "o365ManagementAppId" in m365 and "graphAppId" not in m365
    assert "graphAppId" in graph and "o365ManagementAppId" not in graph
