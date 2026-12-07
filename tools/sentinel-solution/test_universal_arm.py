"""The universal Sentinel template's three opt-ins (appMode CreateWithScript, installContentHubSolutions,
createAbstractDestination) add resources only when switched on: with all three off, the compiled template deploys what the
template before them deployed (fixtures/universal-arm-baseline.json, recorded from origin/main's azuredeploy.json on
2026-12-02, before the opt-ins existed).

  python tools/sentinel-solution/test_universal_arm.py --record <old azuredeploy.json>   rewrite the baseline fixture

Evaluated with tools/templates/armeval.py. Values only Azure knows (an existing identity's principal id, a deployment
script's outputs) come from STUBS, so a test that needs one says which.
"""
import hashlib
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
from tools.templates import armeval  # noqa: E402

SOLUTION = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"
TEMPLATE = json.loads((SOLUTION / "azuredeploy.json").read_text())
FIXTURE = HERE / "fixtures" / "universal-arm-baseline.json"
HUB = json.loads((SOLUTION / "content" / "content-hub-solutions.json").read_text())["lanes"]
LAB = HERE / "lab"
NEW_MODULES = {"abstract-sentinel-app": "appMode", "abstract-sentinel-content-hub": "installContentHubSolutions",
               "abstract-sentinel-destination": "createAbstractDestination",
               # round 7: the playbook automation rules in their own module, after the playbooks and their grants (the
               # round 3 playbook-connections module is gone: the content module sets the key in the same write)
               "abstract-sentinel-playbook-automation": "deployPlaybookAutomationRules",
               # round 7: opt-in Microsoft Sentinel Automation Contributor for Azure Security Insights, fixed guid name
               "[guid(resourceGroup().id, variables('checkedAutomationPrincipal'), variables('sentinelAutomationContributorRoleId'))]":
                   "grantSentinelAutomationRole"}
# Parameter sets the baseline records, each with the content module off (armeval cannot evaluate the playbooks'
# reference() to their own Logic Apps): the defaults, and every committed lab parameters file.
CASES = {"defaults": {}, **{p.stem: {k: v["value"] for k, v in json.loads(p.read_text())["parameters"].items()}
                            for p in sorted(LAB.glob("lab*.parameters.json")) if p.name != "lab-universal-arm.parameters.json"}}
NO_CONTENT = {"deployContent": False}


# The table wait's identity and script are in the data plane of most cases; armeval cannot ask Azure for them.
_real_reference = armeval._reference


def _table_wait_reference(scope, rid):
    if "/userAssignedIdentities/abstract-table-wait-" in rid:
        return {"principalId": "table-wait-identity"}
    if "/deploymentScripts/abstract-table-wait-" in rid:
        return {"outputs": {"attempts": 3, "waitedSeconds": 75}}
    return _real_reference(scope, rid)


armeval._reference = _table_wait_reference


class All:
    all = True

    def __call__(self, r):
        return True


def _resources(t):
    r = t["resources"]
    return list(r.values()) if isinstance(r, dict) else list(r)


# Round 3 (2026-12-04) added one deliberate change to the data plane: on a workspace it creates, the table wait
# (_modules/sentinel-table-wait.bicep) runs before the rules. _normal takes exactly that out, and
# test_table_wait_runs_only_on_a_new_workspace_with_microsoft_streams covers it.
TABLE_WAIT_PARAMS = {"waitForStreams"}
TABLE_WAIT_VARS = {"microsoftStreams", "waitForTables"}


def _strip_table_wait(template):
    # Bicep stamps each module with a hash of its own source, which any change to the module changes.
    template.get("metadata", {}).get("_generator", {}).pop("templateHash", None)
    template.get("parameters", {}).pop("waitForStreams", None)
    for v in TABLE_WAIT_VARS:
        template.get("variables", {}).pop(v, None)
    template.get("outputs", {}).pop("tableWaitSeconds", None)
    res = template.get("resources")
    items = list(res.items()) if isinstance(res, dict) else list(enumerate(res or []))
    keep = {k: r for k, r in items if "abstract-table-wait" not in json.dumps(r.get("name", ""))}
    for r in keep.values():
        if isinstance(r.get("dependsOn"), list):
            r["dependsOn"] = [d for d in r["dependsOn"] if "abstract-table-wait" not in d and d != "tableWait"]
    template["resources"] = keep if isinstance(res, dict) else list(keep.values())


def _normal(res):
    """A top-level resource with what the opt-ins legitimately change taken out: the principal a module grants to, which
    is now principalId or the created app's, dependsOn, which now names the new conditional modules, and the table wait."""
    r = json.loads(json.dumps(res))
    r.pop("dependsOn", None)
    params = (r.get("properties") or {}).get("parameters")
    if isinstance(params, dict):
        params.pop("principalId", None)
        for k in TABLE_WAIT_PARAMS:
            params.pop(k, None)
    inner = (r.get("properties") or {}).get("template")
    if isinstance(inner, dict):
        _strip_table_wait(inner)
    # Round 3: a vault this template creates allows template deployment, for the playbooks' Key Vault reference.
    if r.get("type") == "Microsoft.KeyVault/vaults" and isinstance(r.get("properties"), dict):
        r["properties"].pop("enabledForTemplateDeployment", None)
    return hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest()


def deployed(template, params):
    """[(module path, type, name)] for every resource the deployment creates."""
    rs = armeval.deploy(template, dict(NO_CONTENT, **params), want=All())
    return sorted([r.path, r.type, r.name] for r in rs if "abstract-table-wait" not in r.path)


def record(old_path):
    old = json.loads(Path(old_path).read_text())
    doc = {"what": "origin/main azuredeploy.json before the universal-ARM opt-ins, recorded by test_universal_arm.py --record",
           "resources": {r["name"]: {"type": r["type"], "condition": r.get("condition"), "sha256": _normal(r)}
                         for r in _resources(old)},
           "parameters": {k: v.get("defaultValue") for k, v in old["parameters"].items()},
           "outputs": sorted(old["outputs"]),
           "cases": {name: deployed(old, params) for name, params in CASES.items()}}
    FIXTURE.parent.mkdir(exist_ok=True)
    FIXTURE.write_text(json.dumps(doc, indent=1) + "\n")
    print(f"wrote {FIXTURE} ({len(doc['resources'])} resources, {len(doc['cases'])} cases)")


BASE = json.loads(FIXTURE.read_text()) if FIXTURE.is_file() else None


# --------------------------------------------------------------------------------------------- off: exactly as before
# Round 3 rebuilt the content module on purpose (the playbooks on the Abstract connector, the workbook's The case tab).
# Its type and condition are still checked here; what it deploys is checked by test_content_contracts.py and proven live
# in lab evidence 214-215 and 218-220.
# Round 7 changed the data plane on purpose: a new workspace raises the table's total retention to the workspace's
# (lab evidence 550-a5). That change is checked by test_rerun_contract.py.
# Round 6 gave the data plane the fallback table choice (fallbackTable); with it empty, every Data Collection Rule it
# deploys is unchanged, which test_fallback_table.py proves by evaluating the template before and after over a matrix.
REBUILT = {"abstract-sentinel-content", "abstract-sentinel-data-plane"}


def test_every_earlier_resource_is_unchanged():
    now = {r["name"]: r for r in _resources(TEMPLATE)}
    for name, was in BASE["resources"].items():
        assert name in now, name
        assert now[name]["type"] == was["type"] and now[name].get("condition") == was["condition"], name
        if name in REBUILT:
            continue
        assert _normal(now[name]) == was["sha256"], f"{name} changed beyond its principalId and dependsOn"


def test_the_only_new_resources_are_the_three_opt_in_modules():
    added = {r["name"]: r for r in _resources(TEMPLATE)} .keys() - BASE["resources"].keys()
    assert added == set(NEW_MODULES)
    now = {r["name"]: r for r in _resources(TEMPLATE)}
    for name, switch in NEW_MODULES.items():
        # conditional on its switch (directly, or through the variable that also checks its prerequisites)
        assert now[name].get("condition", "").startswith("[") and now[name]["condition"] != "[true()]", name


def test_parameters_and_outputs_only_grow():
    for k, default in BASE["parameters"].items():
        assert k in TEMPLATE["parameters"], k
        assert TEMPLATE["parameters"][k].get("defaultValue") == default, k
    assert set(BASE["outputs"]) <= set(TEMPLATE["outputs"])
    new = {k: v.get("defaultValue") for k, v in TEMPLATE["parameters"].items() if k not in BASE["parameters"]}
    assert new["appMode"] == "Existing"
    assert new["installContentHubSolutions"] is False
    assert new["createAbstractDestination"] is False
    assert new["grantSentinelAutomationRole"] is False and new["keepAbstractConnections"] is False
    assert new["automationRuleOrder"] == 900


@pytest.mark.parametrize("case", sorted(CASES))
def test_with_the_opt_ins_off_every_case_deploys_what_it_did_before(case):
    assert case in BASE["cases"], f"{case}: re-record the baseline"
    assert deployed(TEMPLATE, CASES[case]) == BASE["cases"][case]


def test_principal_id_reaches_every_rule_grant_by_default():
    params = dict(NO_CONTENT, principalId="pid-given", nativeVendors=["okta", "csl-cef"], laneFamilies=["csl"])
    grants = [r for r in armeval.deploy(TEMPLATE, params, want=All()) if r.type == "Microsoft.Authorization/roleAssignments"
              and "abstract-table-wait" not in r.path]
    assert len(grants) == 2   # the main rule and the csl family rule
    assert {g.properties["principalId"] for g in grants} == {"pid-given"}


# --------------------------------------------------------------------------------------------- on: what each adds
STUBS = {
    "userAssignedIdentities/creator": {"principalId": "runner-principal"},
    "deploymentScripts/abstract-table-wait-": {"outputs": {"attempts": 3, "waitedSeconds": 75}},
    "deploymentScripts/abstract-create-app": {"outputs": {"appId": "app-id", "spObjectId": "sp-created", "tenantId": "t",
                                                           "keyVaultSecretUri": "https://abskv-x.vault.azure.net/secrets/s"}},
}


@pytest.fixture
def stubbed(monkeypatch):
    real = armeval._reference

    def ref(scope, rid):
        for tail, value in STUBS.items():
            if tail.endswith("-") and "/" + tail in rid:
                return value
            if rid.endswith(tail) or ("/" + tail.split("/")[0] + "/" in rid and rid.endswith("/" + tail.split("/")[1])):
                return value
        if "/Microsoft.ManagedIdentity/userAssignedIdentities/" in rid:
            return {"principalId": "made-identity"}
        if "/Microsoft.Insights/dataCollectionEndpoints/" in rid:
            return {"logsIngestion": {"endpoint": "https://dce.eastus-1.ingest.monitor.azure.com"}}
        if "/Microsoft.Insights/dataCollectionRules/" in rid:
            return {"immutableId": "dcr-" + rid.rsplit("/", 1)[1]}
        return real(scope, rid)
    monkeypatch.setattr(armeval, "_reference", ref)


APP = {"appMode": "CreateWithScript", "principalId": "ignored",
       "appManagedIdentityResourceId": "/subscriptions/s/resourceGroups/g/providers/Microsoft.ManagedIdentity/userAssignedIdentities/creator"}


def test_app_opt_in_creates_the_app_and_grants_its_principal(stubbed):
    params = dict(NO_CONTENT, **APP, nativeVendors=["csl-cef"], laneFamilies=["csl"])
    rs = armeval.deploy(TEMPLATE, params, want=All())
    scripts = [r for r in rs if r.type == "Microsoft.Resources/deploymentScripts" and "abstract-table-wait" not in r.name]
    assert [s.name for s in scripts] == ["abstract-create-app"]
    env = {e["name"]: e.get("value") for e in scripts[0].properties["environmentVariables"]}
    assert env["KEY_VAULT_MODE"] == "Create" and env["KV_NAME"].startswith("abskv-")
    assert any(r.type == "Microsoft.KeyVault/vaults" and r.name.startswith("abskv-") for r in rs)
    grants = [r for r in rs if r.type == "Microsoft.Authorization/roleAssignments" and r.path.count("/") >= 1
              and "3913510d-42f4-4e42-8a64-420c390055eb" in r.properties["roleDefinitionId"]]
    assert len(grants) == 2 and {g.properties["principalId"] for g in grants} == {"sp-created"}


def test_app_opt_in_needs_the_identity():
    with pytest.raises(armeval.Fail, match="appManagedIdentityResourceId"):
        armeval.deploy(TEMPLATE, dict(NO_CONTENT, appMode="CreateWithScript"), want=All())


def test_content_hub_opt_in_installs_each_recorded_solution_once(stubbed):
    params = dict(NO_CONTENT, nativeVendors=["csl-cef", "csl-acs", "okta", "aws-vpcflow"], laneFamilies=["cloud"],
                  installContentHubSolutions=True)
    rs = armeval.deploy(TEMPLATE, params, want=All())
    script = next(r for r in rs if r.type == "Microsoft.Resources/deploymentScripts" and r.name.startswith("abstract-content-hub"))
    env = {e["name"]: e.get("value") for e in script.properties["environmentVariables"]}
    # each vendor's own solution, then the solutions whose rules read its table (build_forms.py HUB_EXTRAS), each once
    want = list(dict.fromkeys(i for v in ["csl-cef", "csl-acs", "okta", "aws-vpcflow"] for i in HUB[v]["contentIds"]))
    assert env["CONTENT_IDS"].split() == want
    assert want[:2] == ["azuresentinel.azure-sentinel-solution-commoneventformat", "azuresentinel.azure-sentinel-solution-paloaltopanos"]
    assert "azuresentinel.azure-sentinel-solution-okta" in want and len(want) == len(set(want))
    roles = [r for r in rs if r.type == "Microsoft.Authorization/roleAssignments" and "ab8e14d6" in r.properties["roleDefinitionId"]]
    assert len(roles) == 1   # Microsoft Sentinel Contributor, resource group scope


def test_content_hub_gaps_are_recorded_not_guessed():
    gaps = {k for k, v in HUB.items() if v["gap"]}
    assert "aws-vpcflow" in gaps and "syslog-appliances" not in gaps and "cisco-umbrella" not in gaps
    # Sophos XG and Veeam ids corrected 2026-12-04 and installed in the lab (evidence 211)
    assert HUB["syslog-appliances"]["contentIds"] == ["azuresentinel.azure-sentinel-solution-iscbind",
                                                      "azuresentinel.azure-sentinel-solution-sophosxgfirewall",
                                                      "veeamsoftware.azure-sentinel-solution-veeamapp"]
    assert "AWS VPC Flow Logs" in HUB["aws-vpcflow"]["gap"]   # not in the Content hub catalog; its other solutions still install
    # approved by the owner 2026-12-03 from the lab catalog's id; not yet lab-proven as an install
    assert HUB["cisco-umbrella"]["contentIds"] == ["azuresentinel.azure-sentinel-solution-ciscoumbrella"]


def test_destination_opt_in_refuses_without_the_stored_key():
    with pytest.raises(armeval.Fail, match="keyVaultMode Create or Existing"):
        armeval.deploy(TEMPLATE, dict(NO_CONTENT, createAbstractDestination=True, principalId="p",
                                      abstractVendorAccountId="v", abstractClientSecret="x"), want=All())


def test_destination_opt_in_makes_one_destination_per_rule(stubbed):
    params = dict(NO_CONTENT, **APP, nativeVendors=["csl-cef", "okta"], laneFamilies=["csl"], keyVaultMode="Create",
                  abstractApiKey="k", abstractVendorAccountId="v", createAbstractDestination=True,
                  abstractDestinationName="proof", abstractDestinationActive=False)
    rs = armeval.deploy(TEMPLATE, params, want=All())
    script = next(r for r in rs if r.type == "Microsoft.Resources/deploymentScripts" and r.name.startswith("abstract-destination-"))
    env = {e["name"]: e for e in script.properties["environmentVariables"]}
    dests = json.loads(env["DESTINATIONS"]["value"])
    assert [d["name"] for d in dests] == ["proof", "proof-csl"]
    assert {d["client_id"] for d in dests} == {"app-id"}
    assert env["ABSTRACT_ACTIVE"]["value"] == "False"
    assert env["API_KEY_SECRET_URI"]["value"].endswith("/secrets/abstract-api-key")
    assert env["CLIENT_SECRET_URI"]["value"].endswith("/secrets/abstract-sentinel-client-secret")
    assert "value" not in env["CLIENT_SECRET"]   # a secureValue, never a plain one
    readers = [r for r in rs if r.type == "Microsoft.Authorization/roleAssignments" and "4633458b" in r.properties["roleDefinitionId"]]
    assert len(readers) == 2   # the API-key secret and the client secret, nothing wider


def test_table_wait_runs_only_on_a_new_workspace_with_microsoft_streams(stubbed):
    """The InvalidOutputTable fix (lab evidence 213): a workspace this deployment creates waits for its Microsoft tables
    before any rule, once, covering the family rules' streams too; an existing workspace and a rule writing only Custom-*
    streams never run the script."""
    def waits(params):
        rs = armeval.deploy(TEMPLATE, dict(NO_CONTENT, **params), want=All())
        return [r for r in rs if r.type == "Microsoft.Resources/deploymentScripts" and r.name.startswith("abstract-table-wait-")]
    w = waits({"nativeVendors": ["csl-cef", "okta", "windows-securityevent"], "laneFamilies": ["windows"]})
    assert len(w) == 1
    env = {e["name"]: e.get("value") for e in w[0].properties["environmentVariables"]}
    assert set(env["STREAMS"].split()) == {"Microsoft-CommonSecurityLog", "Microsoft-SecurityEvent"}
    assert w[0].properties["timeout"] == "PT30M" and w[0].properties["cleanupPreference"] == "OnSuccess"
    assert waits({}) == []                                                    # the catch-all only: Custom-* stream
    assert waits({"nativeVendors": ["okta"]}) == []                           # a Custom-*_CL vendor table
    assert waits({"createWorkspace": False, "workspaceName": "ws", "nativeVendors": ["csl-cef"]}) == []


def test_every_deployment_script_is_bounded_and_cleaned_up():
    """Every deploymentScripts resource the solution can deploy: at most 30 minutes, a retention interval, OnSuccess."""
    found = []

    def walk(t):
        res = t.get("resources")
        for r in (res.values() if isinstance(res, dict) else res or []):
            if not isinstance(r, dict):
                continue
            if r.get("type") == "Microsoft.Resources/deploymentScripts":
                found.append(r)
            props = r.get("properties")
            inner = props.get("template") if isinstance(props, dict) else None
            if isinstance(inner, dict):
                walk(inner)
    walk(TEMPLATE)
    assert len(found) == 4   # app, table wait, Content hub, destination
    for r in found:
        p = r["properties"]
        assert p["timeout"] == "PT30M" and p["retentionInterval"] == "PT1H" and p["cleanupPreference"] == "OnSuccess", r["name"]


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--record":
        record(sys.argv[2])
    else:
        print(__doc__)


EXISTING = dict(NO_CONTENT, nativeVendors=["csl-cef"], laneFamilies=["csl"], keyVaultMode="Create", abstractApiKey="k",
                abstractVendorAccountId="v", createAbstractDestination=True, principalId="sp-mine",
                abstractClientSecret="s", abstractDestinationName="byo")


def test_destination_with_an_existing_app_needs_its_client_id():
    """appMode Existing: validation refuses the destinations without abstractClientId, before anything is created (the
    ACME run of 2026-12-03 found the script failing on an empty client_id instead)."""
    with pytest.raises(armeval.Fail, match="abstractClientId"):
        armeval.deploy(TEMPLATE, EXISTING, want=All())


def test_destination_with_an_existing_app_sends_its_client_id_to_every_rule(stubbed):
    rs = armeval.deploy(TEMPLATE, dict(EXISTING, abstractClientId="client-mine"), want=All())
    script = next(r for r in rs if r.type == "Microsoft.Resources/deploymentScripts" and r.name.startswith("abstract-destination-"))
    env = {e["name"]: e for e in script.properties["environmentVariables"]}
    dests = json.loads(env["DESTINATIONS"]["value"])
    assert [(d["name"], d["client_id"]) for d in dests] == [("byo", "client-mine"), ("byo-csl", "client-mine")]
    assert env["CLIENT_SECRET_URI"]["value"] == "" and "secureValue" in env["CLIENT_SECRET"]
