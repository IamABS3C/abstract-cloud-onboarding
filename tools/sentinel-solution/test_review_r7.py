"""Round 7 cross-review (Antigravity's review of PR #107): one regression test per real finding. Each failed on the branch
before its fix; lab/r7/review-response.md records the failing run and the fix.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE / "form"))
sys.path.insert(0, str(REPO))
import form_matrix as M  # noqa: E402
from cuidef_eval import blocks, evaluate  # noqa: E402

SOL = REPO / "templates/azure/azure-destination-sentinel-solution"
PIECES = REPO / "templates/azure/_pieces/azure-destination-sentinel-solution"
TPL = json.loads((SOL / "azuredeploy.json").read_text())
FORM = json.loads((SOL / "createUiDefinition.json").read_text())
CONTENT = json.loads((SOL / "content/content.json").read_text())
NOT_FOUND = {"error": {"code": "NotFound"}}


def walk(rs):
    for r in rs:
        yield r
        if r["type"] == "Microsoft.Resources/deployments" and isinstance(r.get("properties", {}).get("template"), dict):
            yield from walk(r["properties"]["template"]["resources"])


def content_module():
    return next(r for r in TPL["resources"] if r.get("name") == "abstract-sentinel-content")


def outs(form, vals):
    return {k: evaluate(v, vals, M.ENV) for k, v in form["parameters"]["outputs"].items()}


# ------------------------------------------------------------------------------------------------ 1.1
def test_1_1_key_vault_reference_needs_the_playbooks():
    p = content_module()["properties"]["parameters"]["abstractApiKey"]
    assert "deployPlaybooks" in json.dumps(p), p


def test_1_1_destination_vault_without_template_deployment_is_blocked():
    vals = M.defaults()
    vals.update(json.loads(json.dumps(M.C["c23-abstract-destination"][1])))
    vals["app.on_app.destKeyMode"] = "existing"
    vals["app.on_app.destKvExisting"] = "kvnotemplate"
    vals["app.on_app.destKvListApi"] = {"value": [{"name": "kvnotemplate", "location": "eastus", "properties": {
        "enableRbacAuthorization": True, "enabledForTemplateDeployment": False}}]}
    assert blocks(FORM, vals, M.ENV), "a destination vault without template deployment must block while playbooks install"


# ------------------------------------------------------------------------------------------------ 1.2
def test_1_2_each_playbook_keeps_its_own_connection():
    assert TPL["parameters"]["keepAbstractConnectionsFor"]["type"] == "array"
    for r in walk(CONTENT["resources"]):
        if r["type"] == "Microsoft.Resources/deployments" and r["name"].startswith("abstract-playbook-") \
                and "keepAbstractConnection" in r["properties"]["parameters"]:
            assert "keepAbstractConnectionsFor" in json.dumps(r["properties"]["parameters"]["keepAbstractConnection"]), r["name"]
    vals = M.defaults()
    vals["playbooks.on_playbooks.abstractConnApi_verdict"] = {"name": "abstractsecurity-Abstract-Verdict"}
    assert outs(FORM, vals)["keepAbstractConnectionsFor"] == ["Abstract-Verdict"]


# ------------------------------------------------------------------------------------------------ 1.3
def test_1_3_rerun_keeps_tuned_playbook_settings_and_order():
    vals = M.defaults()
    vals["playbooks.on_playbooks.pb_verdict"] = {"properties": {"parameters": {
        "abstractVendorAccountId": {"value": "Tenant1"}, "verdictConfidenceThreshold": {"value": 70},
        "verdictCloseBenign": {"value": True}}}}
    vals["playbooks.on_playbooks.pb_enrich"] = {"properties": {"parameters": {
        "abstractVendorAccountId": {"value": "Tenant1"}, "lookbackHours": {"value": 72}}}}
    vals["content.on_content.autoNowApi"] = {"value": [{"name": "d3e4f5a6-7182-5c9d-0e1f-2a3b4c5d6e7f",
                                                        "properties": {"order": 950, "triggeringLogic": {"isEnabled": False}}}]}
    o = outs(FORM, vals)
    assert (o["abstractVendorAccountId"], o["lookbackHours"], o["verdictConfidenceThreshold"], o["verdictCloseBenign"],
            o["automationRuleOrder"]) == ("Tenant1", 72, 70, True, 950), o
    fresh = outs(FORM, M.defaults())
    assert (fresh["lookbackHours"], fresh["verdictConfidenceThreshold"], fresh["verdictCloseBenign"],
            fresh["automationRuleOrder"]) == (24, 80, False, 900)


# ------------------------------------------------------------------------------------------------ 1.4
def test_1_4_piece_key_from_key_vault_is_written_on_rerun():
    t = json.loads((PIECES / "playbook-verdict/azuredeploy.json").read_text())
    pb = next(r for r in t["resources"] if r.get("name") == "abstract-playbook-verdict")
    assert "playbookKeyGiven" in json.dumps(pb["properties"]["parameters"]["keepAbstractConnection"])
    f = json.loads((PIECES / "playbook-verdict/createUiDefinition.json").read_text())
    vals = {"options.connNow": {"name": "abstractsecurity-Abstract-Verdict"}, "options.apiKey": "", "options.secretUri": "",
            "options.pbNow": {"properties": {"parameters": {"keyVaultSecretUri": {"value": "https://kv.vault.azure.net/secrets/k?api-version=7.4"}}}}}
    assert evaluate(f["parameters"]["outputs"]["keepAbstractConnections"], vals, {}) is False


# ------------------------------------------------------------------------------------------------ 1.5
def test_1_5_piece_forms_survive_404_lookups():
    """A lookup of something not there yet answers 404 with no properties; every expression must still evaluate."""
    for d in sorted(PIECES.glob("*/createUiDefinition.json")):
        f = json.loads(d.read_text())
        vals = {}
        groups = [("basics", f["parameters"]["basics"])] + [(s["name"], s["elements"]) for s in f["parameters"]["steps"]]
        for step, els in groups:
            for e in els:
                key = f"{step}.{e['name']}"
                if e["type"] == "Microsoft.Solutions.ArmApiControl":
                    vals[key] = dict(NOT_FOUND)
                elif e["type"] == "Microsoft.Solutions.ResourceSelector":
                    vals[key] = {"name": "ws", "id": "/subscriptions/s/resourceGroups/rg/providers/x/ws", "location": "eastus"}
                elif e["type"] in ("Microsoft.Common.TextBox", "Microsoft.Common.PasswordBox"):
                    vals[key] = e.get("defaultValue", "")
                elif e["type"] == "Microsoft.Common.CheckBox":
                    vals[key] = bool(e.get("defaultValue"))
                elif e["type"] == "Microsoft.Common.DropDown":
                    vals[key] = [] if e.get("multiselect") else None
        if NOT_FOUND not in vals.values():
            continue
        for v in f["parameters"]["outputs"].values():
            evaluate(v, dict(vals), {"location": "eastus"})          # raises NullRef on a member of null
        for _, els in groups:
            for e in els:
                if isinstance(e.get("visible"), str) and e["visible"].startswith("["):
                    evaluate(e["visible"], dict(vals), {"location": "eastus"})


# ------------------------------------------------------------------------------------------------ 1.6
def test_1_6_app_by_script_grants_are_per_app():
    b = (REPO / "templates/azure/azure-destination-sentinel-app-by-script/main.bicep").read_text()
    for res in ("metricsPublisherAssignment", "monitoringContributorAssignment"):
        block = b[b.index(f"resource {res} "):][:900]
        assert "appDisplayName" in block.split("properties")[0], res


# ------------------------------------------------------------------------------------------------ 2.1
def test_2_1_enrich_escapes_and_skips_empty_values():
    wf = next(r for r in walk(CONTENT["resources"]) if r["type"] == "Microsoft.Logic/workflows"
              and "Enrich" in json.dumps(r.get("tags", {})))
    actions = json.dumps(wf["properties"]["definition"]["actions"])
    assert "Entity_conditions" in actions
    assert actions.count("not(empty(coalesce(item()?['properties']") >= 3, "each kind drops entities without the property"
    assert "'\\\\', '\\\\\\\\'" in actions, "a backslash in a value must be doubled in the condition JSON"
    assert "not(contains(coalesce(item()?['properties']?['address'], ''), ':'))" in actions, "no IPv6 in the Ipv4 fields"


# ------------------------------------------------------------------------------------------------ 3.x
def test_3_texts_match_the_template():
    sys.path.insert(0, str(HERE))
    import content_text as ct
    import help_text as ht
    sys.path.insert(0, str(HERE / "playbooks"))
    import build_playbooks as bp
    assert "not filtered" not in ct.TEMPLATES["playbook:Abstract-Enrich-Incident"]
    wb = ht.render("deployWorkbooks")
    assert "four workbooks" in wb and "eight tabs" not in wb
    assert "the Abstract workbook" not in ht.render("deployParsers")
    for name in ("kvMode", "kvUriManual"):
        assert "read the key from this URI" not in ht.render(name) and "fails each playbook" not in ht.render(name), name
    for name in ("kvRbacOff", "kvAccessPolicies", "kvRbac"):
        assert "or the playbooks fail" not in ht.INFO[name], name
    assert "abstractsecurity-" in bp.KEY_HOWTO and "Key Vault Secrets User" not in bp.KEY_HOWTO
    assert "Tune at source on closed" in ht.render("deployPlaybookAutomationRules")
    assert "or it never fires" not in ct.RULES["finding"]


# ------------------------------------------------------------------------------------------------ 4.1
# Letters on either side make another word; an underscore or dot makes an identifier (allowed, see NAMES).
BANNED = re.compile(r"(?<![A-Za-z_.])(only|first|best|lanes?|catch-all|data plane)(?![A-Za-z_])", re.I)
NAMES = ("Sources stored only in the Abstract table", "Azure resources only", "Content only",
         # identifiers, not words: a tag name and the field Abstract stamps
         "abstract-lane-family", "abstract_lane", "abstract-lane")
TEXT_KEYS = {"description", "toolTip", "text", "label", "placeholder", "message", "what", "needs", "gap", "summary",
             "descriptionMarkdown", "descriptionHtml", "title", "infoMessages"}


def _clean(s):
    for n in NAMES:
        s = s.replace(n, "")
    if s.startswith("["):                                   # an ARM expression: its prose literals
        s = " ".join(x for x in re.findall(r"'((?:[^']|'')*)'", s) if " " in x)
    return re.sub(r"@\{[^}]*\}", " ", s)                    # a Logic App expression inside a comment is code, not text


def _scan(node, where, out, keys=TEXT_KEYS):
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ("query", "transformKql", "serializedData", "parserQuery", "mainTemplate") or k.startswith("rule"):
                continue
            if isinstance(v, str) and k in keys:
                m = BANNED.search(_clean(v))
                if m:
                    out.append(f"{where}:{k}: {m.group(0)}: {v[:90]}")
            else:
                _scan(v, where, out, keys)
    elif isinstance(node, list):
        for v in node:
            _scan(v, where, out, keys)


def test_4_1_no_unused_words_in_customer_text():
    out = []
    files = [SOL / "createUiDefinition.json", SOL / "content/template-spec/templateSpec.installer.json",
             SOL / "content/content-hub-solutions.json", PIECES / "catalog.json"]
    files += sorted(PIECES.glob("*/createUiDefinition.json")) + sorted(PIECES.glob("*/azuredeploy.json"))
    for f in files:
        doc = json.loads(f.read_text())
        if f.name == "templateSpec.installer.json":
            doc = {k: v for k, v in doc.items() if k != "variables"}
        _scan(doc, f.relative_to(REPO), out)
    for k, p in TPL["parameters"].items():                     # the solution's own parameters and outputs
        m = BANNED.search(_clean((p.get("metadata") or {}).get("description", "")))
        if m:
            out.append(f"azuredeploy:{k}: {m.group(0)}")
    m = BANNED.search(_clean(json.dumps(TPL["outputs"]["abstractCommands"])))
    if m:
        out.append(f"azuredeploy:abstractCommands: {m.group(0)}")
    for r in walk(CONTENT["resources"]):                      # incident comments and connector descriptions
        if r["type"] in ("Microsoft.Logic/workflows", "Microsoft.Web/customApis"):
            _scan(r, f"content:{r['type']}", out, TEXT_KEYS | {"message"})
    assert not out, f"{len(out)} hits:\n" + "\n".join(out[:60])


def test_no_piece_form_hides_a_password_confirmation():
    """arm-ttk's "Credential Confirmation Should Not Be Hidden" failed the templates CI job on the playbook pieces' key
    box; arm-ttk is skipped where it is not installed, so this holds the rule on every machine."""
    pieces = REPO / "templates/azure/_pieces/azure-destination-sentinel-solution"
    bad = []
    for form in sorted(pieces.glob("*/createUiDefinition.json")):
        stack = [json.loads(form.read_text())]
        while stack:
            n = stack.pop()
            if isinstance(n, dict):
                if n.get("type") == "Microsoft.Common.PasswordBox" and (n.get("options") or {}).get("hideConfirmation") is not False:
                    bad.append(f"{form.parent.name}:{n['name']}")
                stack.extend(n.values())
            elif isinstance(n, list):
                stack.extend(n)
    assert not bad, bad


def _forms_and_templates():
    """Every piece folder and the solution folder: (name, template, createUiDefinition or None)."""
    roots = [REPO / "templates/azure/_pieces/azure-destination-sentinel-solution",
             REPO / "templates/azure/_pieces"]
    dirs = sorted({d for r in roots for d in r.glob("**/") if (d / "azuredeploy.json").is_file()})
    dirs.append(REPO / "templates/azure/azure-destination-sentinel-solution")
    for d in dirs:
        form = d / "createUiDefinition.json"
        yield d.name, json.loads((d / "azuredeploy.json").read_text()), json.loads(form.read_text()) if form.is_file() else None


def test_every_declared_parameter_is_referenced():
    """arm-ttk "Parameters Must Be Referenced" (CI, run 47845701493): keepAbstractConnectionsFor was declared on the
    playbook pieces and used nowhere. arm-ttk is skipped where it is not installed, so this holds the rule everywhere."""
    bad = []
    for name, t, _ in _forms_and_templates():
        body = json.dumps({k: v for k, v in t.items() if k != "parameters"})
        bad += [f"{name}:{p}" for p in t.get("parameters", {}) if f"parameters('{p}')" not in body]
    assert not bad, bad


def test_every_text_box_has_a_regex():
    """arm-ttk "Textboxes Are Well Formed": a regex with a message, or a regex in one of its validations (CI, run
    47845701493: the vendor pieces' doubleRouteBlock had only an isValid validation)."""
    bad = []
    for name, _, form in _forms_and_templates():
        stack = [form] if form else []
        while stack:
            n = stack.pop()
            if isinstance(n, dict):
                if n.get("type") == "Microsoft.Common.TextBox":
                    c = n.get("constraints") or {}
                    ok = (any(v.get("regex") for v in c["validations"]) if c.get("validations")
                          else bool(c.get("regex")) and bool(c.get("validationMessage")))
                    if not ok:
                        bad.append(f"{name}:{n['name']}")
                stack.extend(n.values())
            elif isinstance(n, list):
                stack.extend(n)
    assert not bad, bad


def _scopes(node, path=""):
    """Every template scope: the file itself and each nested deployment's own template."""
    if isinstance(node, dict):
        if isinstance(node.get("resources"), (list, dict)) and "$schema" in node:
            yield path, node
        for k, v in node.items():
            yield from _scopes(v, f"{path}/{node.get('name', k) if k == 'properties' else k}")
    elif isinstance(node, list):
        for v in node:
            yield from _scopes(v, path)


def test_every_variable_is_referenced():
    """arm-ttk "Variables Must Be Referenced". The main merge left the size guard checkedCatchAllTransformKql defined and
    read by nothing, so an oversized transformation reached Azure instead of being refused with words."""
    bad = []
    docs = [(n, t) for n, t, _ in _forms_and_templates()]
    docs.append(("azure-destination-sentinel", json.loads((REPO / "templates/azure/azure-destination-sentinel/azuredeploy.json").read_text())))
    for name, doc in docs:
        for path, t in _scopes(doc):
            body = json.dumps(t)
            bad += [f"{name}{path}:{v}" for v in t.get("variables", {}) if v != "copy" and f"variables('{v}')" not in body]
    assert not bad, bad


def test_the_fallback_dataflow_goes_through_the_size_guard():
    t = json.loads((REPO / "templates/azure/azure-destination-sentinel/azuredeploy.json").read_text())
    assert "transformLimit" in t["variables"]["checkedCatchAllTransformKql"] and "fail(" in t["variables"]["checkedCatchAllTransformKql"]
    flows = json.dumps(t["variables"]["fallbackFlows"])
    assert "variables('checkedCatchAllTransformKql')" in flows and "variables('catchAllTransformKql')" not in flows
