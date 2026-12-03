"""A rerun must not undo what an earlier deployment set (final review, 2026-11-12).

What each test catches:
  - a content-only rerun that installs the ASim_AbstractEvent parser from default ASIM and vendor settings, so it stops
    reading the tables the existing data plane stores events in;
  - a rerun with the API key left for later that installs the playbooks again with an empty secret URI;
  - a playbook role grant that fails with RoleAssignmentExists because the role was already assigned by hand;
  - a generated vault name that collides with a soft-deleted, purge-protected vault;
  - Create new re-applied to a vault that already exists, reopening its network settings;
  - Terraform users not told that the key lands in the state in plain text.
The forms are checked as generated JSON: whether a lookup returns rows is only ever proven in the portal.
"""
from __future__ import annotations

import json
import re

import pytest

from tools.sentinel_wizards import fields as F, forms, model

SOL = model.AZURE / F.SOLUTION
PACK = model.AZURE / F.CONTENT_PACK
DP_FIELDS = ["enableAsim", "excludeAsimFromAbstractTable", "nativeVendors", "excludeNativeVendorsFromAsim"]
RESPONDER, SECRETS_USER = "3e150937-b8fe-4cfb-8069-0eaf05ecd056", "4633458b-17de-408a-b874-0445c86b69e6"


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _flat(elements):
    for e in elements:
        yield e
        if e.get("type") == "Microsoft.Common.Section":
            yield from _flat(e["elements"])


def _els(doc):
    p = doc["parameters"]
    return {e["name"]: e for e in _flat(p["basics"] + [e for st in p["steps"] for e in st["elements"]])}


SOL_FORMS = {"main": _json(SOL / "createUiDefinition.json"),
             **{c: _json(SOL / "forms" / f"createUiDefinition.{c}.json")
                for c in ("content", "dataplane", "dataplane-content", "everything", "discovery-only")}}
PACK_FORM = json.loads(forms.render("content-pack"))


# ------------------------------------------------------------------------------------------------ 2a existing data plane
def test_content_only_reads_the_existing_data_plane():
    for name in ("main", "content"):
        doc = SOL_FORMS[name]
        els, outs = _els(doc), doc["parameters"]["outputs"]
        sec = els["on_existingDataPlane"]
        assert sec["type"] == "Microsoft.Common.Section" and sec["label"] == "Your existing Azure resources", name
        assert "Microsoft.Insights/dataCollectionRules/" in els["dpRuleApi"]["request"]["path"], name
        assert "Custom-AbstractEventLogs_CL" in els["dpListApi"]["request"]["body"]["query"], name
        for n in ("ctEnableAsim", "ctExcludeAsim", "ctNativeVendors", "ctExcludeNative"):
            tip = els[n]["toolTip"]
            assert "describe what that deployment set" in tip and "parser reads" in tip, (name, n)
        for n in DP_FIELDS:
            assert "on_existingDataPlane" in outs[n], (name, n)
            assert "dpRuleApi" in outs[n], (name, n)       # derived from the rule's dataflows, the answers as fallback
    # the data plane presets keep reading their own tabs
    for name in ("dataplane",):
        outs = SOL_FORMS[name]["parameters"]["outputs"]
        assert all("on_existingDataPlane" not in outs[n] for n in DP_FIELDS), name
    for name in ("main", "dataplane-content", "everything"):
        outs = SOL_FORMS[name]["parameters"]["outputs"]
        assert all(outs[n].startswith("[if(") and "steps('" in outs[n] for n in DP_FIELDS), name
    # derivation markers: the ASIM streams, the store-once clause and the lanes' streams
    out = SOL_FORMS["content"]["parameters"]["outputs"]
    assert "Microsoft-ASimAuditEventLogs" in out["enableAsim"]
    assert "where not((_sel_" in out["excludeAsimFromAbstractTable"]
    # lanes that can run on the main rule (the rule the form reads); a familyOnly lane is never on it
    family_only = {v["name"] for v in json.loads((SOL / "content" / "native-lanes.generated.json").read_text())["lanes"] if v.get("familyOnly")}
    lanes = [n for n in json.loads((SOL / "content" / "lane-precedence.json").read_text())["order"] if n not in family_only]
    assert lanes and all(f'"{n}",' in out["nativeVendors"] for n in lanes)


def test_derivation_markers_match_the_catalogs():
    """The form tells csl-cef from csl-acs (both write CommonSecurityLog) by 'cisco' in the transformation, and reads
    vendor events kept out of ASIM from '| where not(' in an ASIM dataflow. Both must hold for the catalogs."""
    lanes = (json.loads((SOL / "content" / "native-vendors.json").read_text())["vendors"]
             + json.loads((SOL / "content" / "native-lanes.generated.json").read_text())["lanes"])
    by = {v["name"]: v for v in lanes}
    # Only lanes that can run on the main rule share it with csl-cef and the ASIM routes; a familyOnly lane (for example a
    # CrowdStrike FDR lane writing an ASim table) runs only on its family's own rule.
    lanes = [v for v in lanes if not v.get("familyOnly")]
    assert "cisco" in by["csl-acs"]["transformKql"].lower() and "cisco" not in by["csl-cef"]["transformKql"].lower()
    order = [n for n in json.loads((SOL / "content" / "lane-precedence.json").read_text())["order"] if not by[n].get("familyOnly")]
    # every lane before csl-cef that could be spliced into its not() clause leaves out 'cisco'
    for n in order[:order.index("csl-cef")]:
        assert "cisco" not in by[n]["selectKql"].lower(), n
    routes = json.loads((model.AZURE / "_modules" / "sentinel" / "sentinel-asim-routes.generated.json").read_text())["routes"]
    assert all("| where not(" not in r["transformKql"] for r in routes)
    streams = {r["outputStream"] for r in routes}
    assert not streams & {v["outputStream"] for v in lanes}


def test_builder_content_route_describes_the_existing_data_plane():
    r = model.route("content")
    step = next(s for s in r.steps if s.id == "existing")
    assert step.fields == DP_FIELDS
    for n in DP_FIELDS:
        assert "Describe the existing data plane" in r.fields[n].help and not r.fields[n].advanced, n
    c = model.route("custom")
    for n in DP_FIELDS:      # shown with the data plane off too, and saying so
        assert "deployDataPlane" not in c.fields[n].show_if, n
        assert "describe the existing data plane" in c.fields[n].help, n


# ------------------------------------------------------------------------------------------------ 2b the secret URI on a rerun
def test_later_keeps_the_secret_uri_the_installed_playbooks_read():
    for name, doc in [("main", SOL_FORMS["main"]), ("content", SOL_FORMS["content"]), ("content-pack", PACK_FORM)]:
        els, out = _els(doc), doc["parameters"]["outputs"]["keyVaultSecretUri"]
        assert "Microsoft.Logic/workflows/Abstract-Enrich-Incident" in els["pb_enrich"]["request"]["path"], name
        assert "pb_enrich.properties" in out and ".parameters, " in out and "keyVaultSecretUri" in out, name
        assert "'later'" in out, name
        assert "Later keeps that" in els["keepSecret"]["options"]["text"], name
    for rid in ("content", "dataplane-content", "custom", "content-pack"):
        h = model.route(rid).fields["keyVaultSecretUri"].help
        assert "sets the playbooks' secret URI to empty" in h, rid
        assert "clears the secret URI" in model.route(rid).fields["keyVaultMode"].help, rid


# ------------------------------------------------------------------------------------------------ 3 grants that already exist
@pytest.mark.parametrize("tpl", [SOL, PACK], ids=["solution", "content-pack"])
def test_templates_split_the_two_grants(tpl):
    arm = _json(tpl / "azuredeploy.json")
    p = arm["parameters"]
    for n in ("grantPlaybookRoles", "grantPlaybookResponder", "grantPlaybookSecretsUser"):
        assert p[n]["type"] == "bool" and p[n]["defaultValue"] is True, n
    text = json.dumps(arm)
    assert "grantSecretsUser" in text and "grantResponder" in text
    # each role assignment loop sits behind its own switch
    grants = next(r for r in _walk_resources(arm) if r.get("type") == "Microsoft.Resources/deployments"
                  and "grantResponder" in json.dumps(r.get("properties", {}).get("parameters", {})))
    inner = grants["properties"]["template"]["resources"]
    conds = sorted(r.get("condition", "") for r in (inner.values() if isinstance(inner, dict) else inner)
                   if r["type"] == "Microsoft.Authorization/roleAssignments")
    assert conds == ["[parameters('grantResponder')]", "[parameters('grantSecretsUser')]"], conds
    yml = model.template_yml(tpl.name)
    assert {"grantPlaybookResponder", "grantPlaybookSecretsUser", "keyVaultNameSuffix"} <= {x["name"] for x in yml["parameters"]}


def _walk_resources(node):
    if isinstance(node, dict):
        if "type" in node and "properties" in node:
            yield node
        for v in node.values():
            yield from _walk_resources(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk_resources(v)


def test_forms_skip_a_grant_the_playbooks_already_hold():
    for name, doc in [("main", SOL_FORMS["main"]), ("content", SOL_FORMS["content"]), ("content-pack", PACK_FORM)]:
        out, els = doc["parameters"]["outputs"], _els(doc)
        for param, role in (("grantPlaybookResponder", RESPONDER), ("grantPlaybookSecretsUser", SECRETS_USER)):
            o = out[param]
            assert role in o and "empty(filter(" in o and "identity.principalId" in o.replace(", parse(", ".") or "identity" in o
            assert "'Abstract playbook '" in o, (name, param)     # the deployment's own assignments are re-applied
        apis = {e["name"]: e["request"]["path"] for e in els.values() if e["type"] == "Microsoft.Solutions.ArmApiControl"
                and e["request"].get("method") == "GET"}
        assert "roleAssignments" in apis["raWsApi"] and "roleAssignments" in apis["raSecretApi"], name
        texts = " ".join(e["options"]["text"] for e in els.values() if e["type"] == "Microsoft.Common.InfoBox")
        assert texts.count("RoleAssignmentExists") >= 2, name


def test_grant_help_documents_the_partial_manual_grant():
    for rid in ("content", "content-pack"):
        r = model.route(rid)
        for n in ("grantPlaybookResponder", "grantPlaybookSecretsUser"):
            assert "if only some of them hold the role" in r.fields[n].help, (rid, n)
            assert r.fields[n].show_if.get("grantPlaybookRoles") is True, (rid, n)


# ------------------------------------------------------------------------------------------------ 4 and 5 the vault name
@pytest.mark.parametrize("tpl", [SOL, PACK], ids=["solution", "content-pack"])
def test_generated_vault_name_takes_a_suffix_that_defaults_to_the_old_name(tpl):
    arm = _json(tpl / "azuredeploy.json")
    assert arm["parameters"]["keyVaultNameSuffix"]["defaultValue"] == ""
    name = arm["variables"]["apiKeyVaultName"]
    # empty suffix: the two-argument uniqueString earlier runs used; otherwise the suffix is mixed in
    assert "uniqueString(resourceGroup().id, 'abstract-sentinel-api-key')" in name
    assert "uniqueString(resourceGroup().id, 'abstract-sentinel-api-key', parameters('keyVaultNameSuffix'))" in name
    d = arm["parameters"]["keyVaultMode"]["metadata"]["description"]
    assert "rerun with Existing" in d and "no network rules" in d


def test_forms_ask_for_the_new_vault_name_and_refuse_a_taken_one():
    for name, doc, ctl in [("main", SOL_FORMS["main"], "kvNameNew"), ("content", SOL_FORMS["content"], "kvNameNew"),
                           ("content-pack", PACK_FORM, "keyVaultNameNew")]:
        els = _els(doc)
        box = els[ctl]
        assert box["constraints"]["required"] is True and not box.get("defaultValue"), name
        vals = " ".join(v.get("isValid", "") + v.get("regex", "") for v in box["constraints"]["validations"])
        assert not any(v.get("regex", "").startswith("^$|") for v in box["constraints"]["validations"]), name
        assert "kvDeletedApi" in vals, name                         # 4: a soft-deleted, purge-protected name
        deleted = next(e for e in els.values() if e["name"] == "kvDeletedApi")
        assert "Microsoft.KeyVault/deletedVaults" in deleted["request"]["path"], name
        assert "checkNameAvailability" in json.dumps(doc), name
        exists = [v for v in box["constraints"]["validations"] if "already in this resource group" in v.get("message", "")]
        assert exists and "In an existing Key Vault" in exists[0]["message"], name   # 5: steer to Existing
        info = els["kvExistsHere" if ctl == "kvNameNew" else "keyVaultExistsHere"]
        assert info["type"] == "Microsoft.Common.InfoBox" and "reopen" in info["options"]["text"], name
        assert doc["parameters"]["outputs"]["keyVaultNameSuffix"] == "", name     # a bare [''] is sent as text


# ------------------------------------------------------------------------------------------------ 6 Terraform state
def test_terraform_users_are_told_the_key_lands_in_the_state():
    readme = (SOL / "README.md").read_text(encoding="utf-8")
    assert re.search(r"Terraform \(the terraform/ folder\): abstractApiKey is written in plain text to the Terraform state", readme)
    tf = (SOL / "terraform" / "variables.tf").read_text(encoding="utf-8")
    block = re.search(r'variable "abstractApiKey" \{.*?\n\}', tf, re.S).group(0)
    assert "parameters_content" in block and "existing-secret path" in block
    assert {"keyVaultNameSuffix", "grantPlaybookResponder", "grantPlaybookSecretsUser"} <= set(
        re.findall(r'^variable "(\w+)"', tf, re.M))


def test_content_pack_lookups_never_read_the_resource_group_id():
    """resourceGroup().id has no value while Basics creates a new resource group (forms.pk_api_key_vault), so the new
    lookups build the id from the group's name, as the solution form's RGID does."""
    for e in _els(PACK_FORM).values():
        if e["type"] == "Microsoft.Solutions.ArmApiControl" and e["request"].get("method") == "GET":
            assert "resourceGroup().id" not in e["request"]["path"], e["name"]
