"""The Deploy to Azure form against the 2026-12-03 ARM template and form audit, through cuidef_eval.

Three kinds of check:
  - every combination the old form let through and the template accepted still sends exactly the same outputs
    (fixtures/form-matrix-origin-main.json, computed from the form at origin/main ce8fc60);
  - each of the audit's 11 findings has a check that passes on the fixed form;
  - each finding check FAILS on the old form (fixtures/createUiDefinition.origin-main.json), so the test proves the fix.

What reaches Azure is proven separately: lab/validate_form_matrix.sh sends every combination the form lets through to
`az deployment group validate`, recorded in lab/evidence/208-form-matrix.json.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

FORM_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(FORM_DIR))
import form_matrix as M  # noqa: E402
from cuidef_eval import NullRef, blocks, evaluate, visible_controls  # noqa: E402

REPO = FORM_DIR.parents[2]
SOLUTION = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
GOLDEN = json.loads((FIXTURES / "form-matrix-origin-main.json").read_text())["combos"]
NEW = json.loads((SOLUTION / "createUiDefinition.json").read_text())
OLD = json.loads((FIXTURES / "createUiDefinition.origin-main.json").read_text())


def run(form: dict, name: str):
    """(outputs, block reasons) of a named combination on a form."""
    _, over = M.C[name]
    vals = M.defaults()
    vals.update(json.loads(json.dumps(over)))
    outs = {}
    for k, v in form["parameters"]["outputs"].items():
        try:
            outs[k] = evaluate(v, vals, M.ENV)
        except NullRef:   # the old form's discovery outputs read a tab the values no longer carry
            outs[k] = None
    return outs, blocks(form, vals, M.ENV)


def controls(form: dict):
    def walk(els):
        for e in els:
            yield e
            if e["type"] == "Microsoft.Common.Section":
                yield from walk(e["elements"])
    p = form["parameters"]
    return list(walk(p["basics"])) + [e for st in p["steps"] for e in walk(st["elements"])]


def by_name(form: dict) -> dict:
    return {e["name"]: e for e in controls(form)}


# ------------------------------------------------------------------------------------------------ unchanged behaviour
VALID = sorted(n for n, g in GOLDEN.items() if n[0] in "cv" and not g["blocked"])
# Discovery left the solution on 2026-12-03 (owner decision, PR #96): its parameters and the discovery-only choice are gone.
GONE = {"c02-discovery-only"}
STILL_VALID = [n for n in VALID if n not in GONE]


# Round 3 (2026-12-04) added two playbook settings; every combination sends them, at the template defaults unless the
# Playbooks step changes them.
ROUND3_DEFAULTS = {"verdictConfidenceThreshold": 80, "verdictCloseBenign": False}
# Round 7 added four: the Sentinel automation role (off unless ticked), its principal, the automation rule order and keeping
# an existing Abstract connection (no connection in these scratch groups).
ROUND3_DEFAULTS.update({"grantSentinelAutomationRole": False, "sentinelAutomationPrincipalId": "", "automationRuleOrder": 900,
                        "keepAbstractConnections": False, "keepAbstractConnectionsFor": [], "deployApiConnector": True})


def without_discovery(outs: dict) -> dict:
    return {**{k: v for k, v in outs.items() if "iscovery" not in k}, **ROUND3_DEFAULTS}


def test_the_old_form_reproduces_the_audit():
    """The evaluator on the old form gives the audit's verdicts: d01-d08 pass the form, d09 and d10 are blocked."""
    for name in [f"d{i:02d}" for i in range(1, 11)]:
        full = next(n for n in GOLDEN if n.startswith(name))
        assert bool(GOLDEN[full]["blocked"]) == (name in ("d09", "d10")), full
    assert len(VALID) == 41, VALID   # the audit's 44 validate passes = these 26 c and 15 v, plus d11, d12 and d13


@pytest.mark.parametrize("name", STILL_VALID)
def test_valid_combination_sends_the_same(name):
    """Everything but discovery is sent exactly as before; no discovery parameter is sent any more."""
    outs, why = run(NEW, name)
    assert not why, why
    assert outs == with_fallback(without_discovery(GOLDEN[name]["outputs"]), name)


def with_fallback(want: dict, name: str) -> dict:
    """The fallback table choice (2026-12-05) replaced Store each event once: with the Azure resources deployed, the form
    sends the choice (default When needed, which is store-once on); content alone keeps excludeAsimFromAbstractTable and
    sends an empty fallbackTable unless the earlier rule has no fallback dataflow."""
    want = dict(want)
    vals = dict(M.defaults(), **json.loads(json.dumps(M.C[name][1])))
    if want.get("deployDataPlane"):
        choice = vals["collection.on_collection.fallbackTable"]
        want["fallbackTable"] = choice
        want["excludeAsimFromAbstractTable"] = choice == "whenNeeded"
    else:
        want["fallbackTable"] = ""
    return want


def test_everything_equals_azure_resources_and_content():
    """With discovery gone, Everything sends what Azure resources + content sends."""
    assert run(NEW, "c05-everything")[0] == run(NEW, "c01-default-dataplane-content")[0]


# ------------------------------------------------------------------------------------------------ the 11 findings
def f1_destination(form):
    """1. The destinations: every dead end blocked, offered on an Azure-resources-only run, never on content only."""
    for d in ("d03-dest-skip-app", "d04-dest-no-vendor-acct", "d06-dest-script-no-vault", "d07-dest-picker-no-app"):
        if not run(form, d)[1]:
            return False
    outs, why = run(form, "c28-dest-resources-only")
    if why or outs["createAbstractDestination"] is not True or outs["keyVaultMode"] != "Create":
        return False
    return run(form, "d05-dest-content-only")[0]["createAbstractDestination"] is False


def f2_family_only(form):
    return all(run(form, d)[1] for d in ("d01-family-only-no-family", "d02-all-vendors-no-families",
                                         "d16-content-only-family-only-manual"))


def f3_responder_every_mode(form):
    """3. Responder held outside this deployment is found with the key 'Later' too (no RoleAssignmentExists)."""
    return run(form, "c30-later-responder-held")[0]["grantPlaybookResponder"] is False


def f4_access_policy_vault(form):
    return bool(run(form, "d14-dest-policy-vault")[1])


def f5_lake_category(form):
    return bool(run(form, "d13-lake-no-categories")[1])


def f6_providers(form):
    rp = set(form["parameters"]["config"]["basics"]["subscription"]["resourceProviders"])
    return {"Microsoft.ContainerInstance", "Microsoft.Storage", "Microsoft.ManagedIdentity"} <= rp


def f7_error_boxes_block(form):
    """7. Each Error box is paired with a blocking control: shown together, so Create stays disabled."""
    for d in ("d17-lake-wrong-plan", "d18-dcr-other-region"):
        if not run(form, d)[1]:
            return False
    # Round 7 (owner decision 2026-12-05): a missing Sentinel automation role no longer blocks. The form skips the two
    # playbook automation rules (or grants the role when ticked), so d19 passes and sends the rules off.
    outs, why = run(form, "d19-automation-role-missing")
    if why or outs["deployPlaybookAutomationRules"] is not False or outs["grantSentinelAutomationRole"] is not False:
        return False
    els = by_name(form)
    if els["autoRoleMissing"]["options"]["icon"] != "Warning" or "autoRoleBlock" in els:
        return False
    for box in ("dceRegionBad", "dcrRegionBad", "lakeWrongPlan"):
        vis = els[box]["visible"]
        if not any(e["name"].endswith("Block") and e.get("visible") == vis for e in els.values()):
            return False
    return True


def f8_status_boxes(form):
    """8. On an existing workspace where no vendor table exists (404: no properties), every status line evaluates, and
    there is one per vendor option (15)."""
    vals = M.defaults()
    vals.update(json.loads(json.dumps(M.EXISTING_WS)))
    vals["basics.choice"] = "dataplane"
    for k in list(vals):
        if ".tbl_" in k:
            vals[k] = {}
    status = [e for e in controls(form) if e["name"].startswith("status_")]
    for e in status:
        try:
            evaluate(e["options"]["text"], vals, M.ENV)
        except NullRef:
            return False
    return len(status) == 15


def f9_text(form):
    """9. The three contradictions are corrected: the playbooks' Key Vault box, the grants module header and the nested
    template's enableAsim description."""
    box = by_name(form)["kvRbac"]["options"]["text"]
    if "grants them only when it stores the key" in box:
        return False
    if form is OLD:
        return True   # the two bicep texts are checked on the files below
    grants = (SOLUTION / "playbook-grants.bicep").read_text()
    nested = (SOLUTION.parent / "azure-destination-sentinel" / "main.bicep").read_text()
    return ("deployed by main.bicep when it stored the Abstract API key" not in grants
            and "Every event still also lands in the Abstract table.')" not in nested)


def f10_client_secret_in_kv(form):
    outs, why = run(form, "c27-dest-secret-in-kv")
    return (not why and outs["abstractClientSecretUri"] == "https://auditkvrbac.vault.azure.net/secrets/abstract-client-secret"
            and outs["abstractClientSecret"] == "" and bool(run(form, "d15-dest-secret-uri-other-rg")[1]))


def f11_polish(form):
    """11. Polish: client ID from the picked app, '1 hour', correct placeholders, tags text, tooltips about 450 at most,
    no HTML in Basics, slider steps, and a selector that reports a registered app as 'new' still grants."""
    els = by_name(form)
    outs, _ = run(form, "c23-abstract-destination")
    if outs["abstractClientId"] != M.G2:
        return False
    vals = M.defaults()
    vals.update(json.loads(json.dumps(M.C["c23-abstract-destination"][1])))
    if any(p.endswith(".abstractClientId") for p, _ in visible_controls(form, vals, M.ENV)):
        return False   # the picked app's client ID is not asked again
    hours = [o["label"] for o in els["lookbackHours"]["constraints"]["allowedValues"]]
    if "1 hours" in hours or "1 hour" not in hours:
        return False
    for blk in ("noPartBlock", "noKvBlock"):
        if "Choose Create new" in els[blk].get("placeholder", ""):
            return False
    if "Data collection rules" not in els["tags"]["toolTip"]:
        return False
    if any(isinstance(e.get("toolTip"), str) and len(e["toolTip"]) > 470 for e in els.values()):
        return False
    if "<img" in form["parameters"]["config"]["basics"]["description"]:
        return False
    if any(e["type"] == "Microsoft.Common.Slider" and "step" not in e for e in els.values()):
        return False
    return run(form, "c29-picker-registered-new")[0]["principalId"] == "11111111-1111-1111-1111-111111111111"


@pytest.mark.parametrize("choice", ["whenNeeded", "always", "off"])
def test_fallback_table_choice_is_sent_and_off_warns(choice):
    """The fallback table choice reaches the template, and Off shows the warning naming the selected vendors' gaps."""
    vals = dict(M.defaults(), **{"basics.choice": "dataplane", "collection.on_collection.fallbackTable": choice,
                                  "vendors.on_vendors.nativeVendors": ["okta", "aws-cloudtrail"]})
    outs = {k: evaluate(v, vals, M.ENV) for k, v in NEW["parameters"]["outputs"].items() if k in ("fallbackTable", "excludeAsimFromAbstractTable")}
    assert outs == {"fallbackTable": choice, "excludeAsimFromAbstractTable": choice == "whenNeeded"}
    shown = {p.rsplit(".", 1)[-1] for p, _ in visible_controls(NEW, vals, M.ENV)}
    assert ("fallbackOffWarn" in shown) == (choice == "off") and ("fallbackOffVendors" in shown) == (choice == "off")
    if choice == "off":
        text = evaluate(by_name(NEW)["fallbackOffVendors"]["options"]["text"], vals, M.ENV)
        assert "Okta records that are not System Log events" in text and "CloudTrail" in text and "Cisco Umbrella" not in text
        assert "will not be stored" in by_name(NEW)["fallbackOffWarn"]["options"]["text"]
    assert by_name(NEW)["fallbackTable"]["defaultValue"].startswith("When no other table takes the event")


FINDINGS = [f1_destination, f2_family_only, f3_responder_every_mode, f4_access_policy_vault, f5_lake_category,
            f6_providers, f7_error_boxes_block, f8_status_boxes, f9_text, f10_client_secret_in_kv, f11_polish]


@pytest.mark.parametrize("check", FINDINGS, ids=[f.__name__ for f in FINDINGS])
def test_finding_fixed(check):
    assert check(NEW)


@pytest.mark.parametrize("check", FINDINGS, ids=[f.__name__ for f in FINDINGS])
def test_finding_fails_on_origin_main(check):
    """The same check on the form before the fixes: it must fail, or the test would not prove the fix."""
    try:
        ok = check(OLD)
    except (KeyError, NullRef, TypeError, ValueError):
        ok = False
    assert not ok


def test_destination_only_run_sets_the_abstract_environment():
    """Review finding: with no Playbooks tab, the destinations still need the Abstract API URL of the tenant."""
    outs, why = run(NEW, "c31-dest-other-environment")
    assert not why and outs["abstractBaseUrl"] == "https://api.example.abstractsecurity.app" and outs["createAbstractDestination"] is True
    form = json.loads((SOLUTION / "forms" / "createUiDefinition.dataplane.json").read_text())
    assert "destBaseUrlOther" in form["parameters"]["outputs"]["abstractBaseUrl"]


def test_d08_app_vault_name_is_required():
    """d08 was 'probably blocked': the rule sat on an empty, non-required box. Now the box is required for Existing."""
    assert run(NEW, "d08-app-script-existing-vault-noname")[1]
    assert not run(OLD, "d08-app-script-existing-vault-noname")[1]


def test_every_dead_end_probe_is_blocked_or_gone():
    """The audit's ten probes d01-d10: each blocked by the form, except d05, which the form no longer offers (the
    destinations are not on a content-only run, so it sends createAbstractDestination false)."""
    for name in sorted(n for n in M.C if re.match(r"d(0[1-9]|10)-", n)):
        outs, why = run(NEW, name)
        if name.startswith("d05"):
            assert outs["createAbstractDestination"] is False and not why
        else:
            assert why, name


@pytest.mark.parametrize("preset", ["dataplane", "content", "dataplane-content", "everything"])
def test_presets_keep_the_destination_working(preset):
    """The dataplane preset has no Playbooks tab: the destinations' API key must still be sent."""
    form = json.loads((SOLUTION / "forms" / f"createUiDefinition.{preset}.json").read_text())
    outs = form["parameters"]["outputs"]
    text = json.dumps(form)
    if preset in ("dataplane", "dataplane-content", "everything"):
        assert "destApiKey" in outs["abstractApiKey"] and "destKeyMode" in outs["keyVaultMode"]
    else:
        assert "steps('app')" not in text


def test_static_form_checks():
    """tests/test_forms.py, which is a script, run under pytest so CI runs it."""
    import subprocess
    rc = subprocess.run([sys.executable, str(FORM_DIR / "tests" / "test_forms.py")], capture_output=True, text=True)
    assert rc.returncode == 0, rc.stdout[-2000:]


def test_d14_existing_vault_without_template_deployment_is_blocked():
    """Round 3: the playbooks' connections take the key by a Key Vault reference, which Azure refuses while the vault's
    template deployment access is off. The form stops there, and lets the same vault through once it is on (c18)."""
    assert run(NEW, "d14-kv-existing-no-template-deployment")[1]
    assert not run(NEW, "c18-kv-existing")[1]


def test_r7_grant_sends_the_role_and_the_rules():
    """Round 7: with the role missing and the grant ticked, the rules deploy and the role is granted to Azure Security
    Insights, by the object ID Graph returned or, when Graph gave none, the one typed in."""
    over = dict(M.C["d19-automation-role-missing"][1])
    vals = M.defaults()
    vals.update(json.loads(json.dumps(over)))
    vals["playbooks.on_playbooks.grantSentinelAutomationRole"] = True
    vals["playbooks.on_playbooks.sentinelSpApi"] = {"value": [{"id": "aaaaaaaa-0000-0000-0000-000000000001"}]}
    outs = {k: evaluate(v, vals, M.ENV) for k, v in NEW["parameters"]["outputs"].items()
            if k in ("deployPlaybookAutomationRules", "grantSentinelAutomationRole", "sentinelAutomationPrincipalId")}
    assert outs == {"deployPlaybookAutomationRules": True, "grantSentinelAutomationRole": True,
                    "sentinelAutomationPrincipalId": "aaaaaaaa-0000-0000-0000-000000000001"}
    vals["playbooks.on_playbooks.sentinelSpApi"] = {"value": []}
    vals["playbooks.on_playbooks.sentinelSpManual"] = "bbbbbbbb-0000-0000-0000-000000000002"
    assert evaluate(NEW["parameters"]["outputs"]["sentinelAutomationPrincipalId"], vals, M.ENV) == "bbbbbbbb-0000-0000-0000-000000000002"
    assert not blocks(NEW, vals, M.ENV)


def test_r7_existing_connection_is_kept():
    vals = M.defaults()
    vals["playbooks.on_playbooks.abstractConnApi_enrich"] = {"name": "abstractsecurity-Abstract-Enrich-Incident"}
    assert evaluate(NEW["parameters"]["outputs"]["keepAbstractConnectionsFor"], vals, M.ENV) == ["Abstract-Enrich-Incident"]


def test_store_once_off_is_its_own_case():
    """Review finding 12: once the fallback table defaulted to When needed, c11 (store-once off) sent what c10 sends."""
    vals = lambda n: dict(M.defaults(), **json.loads(json.dumps(M.C[n][1])))
    assert vals("c11-asim-no-store-once")["collection.on_collection.fallbackTable"] == "always"
    assert vals("c10-asim-store-once") != vals("c11-asim-no-store-once")
