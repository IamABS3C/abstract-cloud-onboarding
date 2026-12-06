"""One small Deploy to Azure template for each piece of Abstract Security for Microsoft Sentinel, and the catalog of them.

  python tools/sentinel-solution/pieces/build_pieces.py           write every piece and both catalogs
  python tools/sentinel-solution/pieces/build_pieces.py --check   exit 1 when a written file differs from what it builds

Nothing here is written by hand. Every piece is cut from the files the universal template is built from, so a piece
deploys exactly what the universal deployment would for that item:

- a vendor's or a family's Data Collection Rule: the compiled family rule module inside azuredeploy.json (family-dcr.bicep),
  with the dataflows, tables and stream columns that azuredeploy.json itself computes for that vendor or family
  (tools/templates/armeval.py evaluates it, calibrated against the lab rule, evidence 96);
- an analytics rule, a hunting query, the parser, the workbook, the data connector page, a playbook and the Abstract API
  connector: the resources of content/content.json for that item (with its metadata), and the parser with any item whose
  query calls ASim_AbstractEvent;
- a Content hub set: the compiled content-hub.bicep module, with the solution ids content-hub-solutions.json lists;
- the Abstract destination: the compiled abstract-destination.bicep module, for one rule that already exists;
- the Sentinel Discovery inventory workbook: the workbook resource of the discovery template, with its payload.

Each piece is a folder templates/azure/_pieces/<template>/<id>/ with azuredeploy.json and createUiDefinition.json, and
catalog.json beside them lists them with
the words the guide and the two menu installers show (tools/sentinel-solution/menu/build_menus.py reads it).
"""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE.parent / "form"))

from tools.templates import armeval, homes  # noqa: E402
import build_forms as bf  # noqa: E402

AZURE = REPO / "templates" / "azure"
SOLUTION = AZURE / "azure-destination-sentinel-solution"
DISCOVERY = AZURE / "azure-destination-sentinel-discovery"
# Beside the template folders, not inside them: arm-ttk tests every JSON file under a template's folder as part of it.
PIECES_ROOT = AZURE / "_pieces"
OUT = PIECES_ROOT / "azure-destination-sentinel-solution"
DOUT = PIECES_ROOT / "azure-destination-sentinel-discovery"
# The folder that holds the Sentinel template folders and _pieces in public, from tools/templates/homes.json, in two parts:
# a raw link that names a folder is refused by the publisher, so RAW is only ever joined with a file below it.
RAW_HOST, RAW_PATH = homes.raw_folder_parts("templates/azure/azure-destination-sentinel-solution")
RAW_PATH = RAW_PATH.rstrip("/").rsplit("/", 1)[0] + "/"
RAW = RAW_HOST + RAW_PATH
PORTAL = "https://portal.azure.com/#create/Microsoft.Template/uri/"
SCHEMA = "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#"
CUID_SCHEMA = "https://schema.management.azure.com/schemas/0.1.2-preview/CreateUIDefinition.MultiVm.json#"
STREAM = "Custom-AbstractEventLogs_CL"

TEMPLATE = json.loads((SOLUTION / "azuredeploy.json").read_text())
CONTENT = json.loads((SOLUTION / "content" / "content.json").read_text())
NATIVE = (json.loads((SOLUTION / "content" / "native-vendors.json").read_text())["vendors"]
          + json.loads((SOLUTION / "content" / "native-lanes.generated.json").read_text())["lanes"])
FAMILY_ORDER = json.loads((SOLUTION / "content" / "native-lanes.generated.json").read_text())["families"]
HUB = json.loads((SOLUTION / "content" / "content-hub-solutions.json").read_text())["lanes"]

FAMILY_TEXT = {   # what each family rule holds, in the words of the portal form
    "csl": "CEF and other CommonSecurityLog sources",
    "syslog": "Syslog sources",
    "windows": "Windows Security events",
    "cloud": "AWS CloudTrail and VPC Flow Logs",
    "endpoint": "CrowdStrike Falcon",
    "saas": "Okta and Cisco Umbrella",
}


# ---------------------------------------------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------------------------------------------
def esc(value):
    """A literal for a template: a string that starts with [ would be read as an expression, so it gets [[."""
    if isinstance(value, str):
        return "[" + value if value.startswith("[") else value
    if isinstance(value, list):
        return [esc(v) for v in value]
    if isinstance(value, dict):
        return {k: esc(v) for k, v in value.items()}
    return value


def outer(obj):
    """obj without the templates of nested inner-scope deployments, whose expressions are not this template's."""
    if isinstance(obj, list):
        return [outer(x) for x in obj]
    if isinstance(obj, dict):
        if obj.get("type") == "Microsoft.Resources/deployments" and "template" in obj.get("properties", {}):
            props = {k: v for k, v in obj["properties"].items() if k != "template"}
            return outer(dict(obj, properties=props))
        return {k: outer(v) for k, v in obj.items()}
    return obj


def refs(obj, kind: str) -> set[str]:
    return set(re.findall(kind + r"\('([^']+)'\)", json.dumps(outer(obj))))


def calls_parser(resources: list) -> bool:
    """Whether a query in these resources (or the variables they use) calls ASim_AbstractEvent; KQL comments do not count."""
    text = json.dumps(resources) + "".join(json.dumps(CONTENT["variables"][v]) for v in refs(resources, "variables"))
    code = re.sub(r"(?m)^\s*//.*$", "", text.replace("\\n", "\n"))   # whole-line KQL comments
    return re.search(r"\bASim_AbstractEvent\b(?!')", code) is not None


def options() -> list[str]:
    seen = []
    for v in NATIVE:
        if v["option"] not in seen:
            seen.append(v["option"])
    return seen


def lanes_of(option: str) -> list[dict]:
    return [v for v in NATIVE if v["option"] == option]


def family_of(option: str) -> str:
    return lanes_of(option)[0]["family"]


def label_of(option: str) -> str:
    return bf.VENDOR_SOLUTIONS.get(option, {}).get("label") or option


def slug(text: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "-", text).lower()


def raw_url(rel: str) -> str:
    return RAW + rel


def button(template_rel: str, form_rel: str | None) -> str:
    url = PORTAL + quote(raw_url(template_rel), safe="")
    if form_rel:
        url += "/createUIDefinitionUri/" + quote(raw_url(form_rel), safe="")
    return url


NAME_RX = ("^[A-Za-z0-9][A-Za-z0-9._-]{0,126}$", "Use letters, digits, dots, hyphens or underscores.")


def text_box(name, label, tip, default="", required=False, regex=None, message=None, visible=True):
    regex, message = (regex, message) if regex else NAME_RX if required else ("^$|" + NAME_RX[0][1:], NAME_RX[1])
    return {"name": name, "type": "Microsoft.Common.TextBox", "label": label, "toolTip": tip, "defaultValue": default,
            "constraints": {"required": required, "regex": regex, "validationMessage": message}, "visible": visible}


def check_box(name, label, tip, default=False):
    return {"name": name, "type": "Microsoft.Common.CheckBox", "label": label, "toolTip": tip, "defaultValue": default}


def info(name, text, icon="Info"):
    return {"name": name, "type": "Microsoft.Common.InfoBox", "visible": True, "options": {"icon": icon, "text": text}}


WS_PICK = {"name": "workspace", "type": "Microsoft.Solutions.ResourceSelector", "label": "Microsoft Sentinel workspace",
           "toolTip": "The Log Analytics workspace that runs Microsoft Sentinel. It must be in the resource group chosen above.",
           "resourceType": "Microsoft.OperationalInsights/workspaces",
           "options": {"filter": {"subscription": "onBasics", "location": "all"}}}
REGION_NOTE = info("regionNote", "Region: choose the region of your Microsoft Sentinel workspace.")
WS_NOTE = info("wsNote", "Choose the resource group that holds your Microsoft Sentinel workspace, then pick the workspace. "
                         "The deployment adds to that workspace and changes nothing else in it.")


def ui(basics: list, steps: list, outputs: dict, title: str) -> dict:
    return {"$schema": CUID_SCHEMA, "handler": "Microsoft.Azure.CreateUIDef", "version": "0.1.2-preview",
            "parameters": {"config": {"isWizard": False, "basics": {"description": title}},
                           "basics": basics, "steps": steps, "outputs": outputs}}


# ---------------------------------------------------------------------------------------------------------------------
# Data Collection Rules for one vendor or one family
# ---------------------------------------------------------------------------------------------------------------------
def family_module() -> dict:
    for r in TEMPLATE["resources"]:
        if r["type"] == "Microsoft.Resources/deployments" and "copy" in r and "abstract-sentinel-dcr-" in r["name"]:
            return copy.deepcopy(r["properties"]["template"])
    raise SystemExit("azuredeploy.json has no family rule module")


FALLBACK_TEXT = ("Which of this rule's events also go to the fallback table, AbstractEventLogs_CL. whenNeeded (default): the "
                 "events none of its vendor tables takes. always: every event, as well as its vendor table. off: none; an event "
                 "no vendor table takes is dropped.")
FALLBACK_GAPS = bf.FALLBACK_GAPS
fallback_gap = bf.fallback_gap


# The fallback table choices a rule piece offers (fallbackTable), the default first.
FALLBACK_MODES = ["whenNeeded", "always", "off"]


def evaluated_rule(vendors: list[str], family: str, fallback: str = "whenNeeded") -> tuple[dict, list[dict]]:
    """What azuredeploy.json would PUT for these vendors with this fallbackTable: (the rule's properties, the tables its
    module creates). On the main rule the piece keeps its vendors' dataflows and the fallback dataflow."""
    params = {"deployContent": False, "createWorkspace": False, "workspaceName": "ws", "nativeVendors": vendors,
              "laneFamilies": [] if family == "main" else [family], "fallbackTable": fallback}
    if family != "main" and fallback == "off":   # a main rule with no dataflow is refused; a lake route keeps it valid
        params.update(lakeTableName="AbstractLake_CL", lakeCategories=["network"])
    res = armeval.deploy(TEMPLATE, params, want=lambda r: r.type in ("Microsoft.Insights/dataCollectionRules",
                                                                     "Microsoft.OperationalInsights/workspaces/tables"))
    if family == "main":
        rule = next(r for r in res if r.type == "Microsoft.Insights/dataCollectionRules" and r.name == "abstract-dcr")
        streams = {l["outputStream"] for v in vendors for l in lanes_of(v)}
        props = copy.deepcopy(rule.properties)
        props["dataFlows"] = [f for f in props["dataFlows"] if f["outputStream"] in streams or f["outputStream"] == STREAM]
        return props, []
    path = f"main/abstract-sentinel-dcr-{family}"
    rule = next(r for r in res if r.type == "Microsoft.Insights/dataCollectionRules" and r.path == path)
    tables = [{"name": t.name.split("/", 1)[1], "columns": t.properties["schema"]["columns"]}
              for t in res if t.type == "Microsoft.OperationalInsights/workspaces/tables" and t.path == path]
    return rule.properties, tables


def rule_piece(pid: str, vendors: list[str], family: str, rule_name: str, title: str) -> dict:
    by_mode, tables = {}, []
    for mode in FALLBACK_MODES:
        props, tables = evaluated_rule(vendors, family, mode)
        by_mode[mode] = [{"transformKql": f["transformKql"], "outputStream": f["outputStream"]} for f in props["dataFlows"]]
        if not [f for f in by_mode[mode] if f["outputStream"] != STREAM]:
            raise SystemExit(f"{pid}: the universal template gives no vendor dataflow for {vendors} ({mode})")
    flows = by_mode[FALLBACK_MODES[0]]
    cols = [{"name": c["name"], "type": c["type"]} for c in props["streamDeclarations"][STREAM]["columns"]]
    t = family_module()
    fixed = {"family": family, "streamColumns": cols, "flows": flows, "tables": tables}
    for name, value in fixed.items():
        t["parameters"].pop(name)
        t.setdefault("variables", {})[name] = esc(value)
    # One set of dataflows per fallback table choice; the fallbackTable parameter picks one.
    t["variables"]["flowsByMode"] = esc(by_mode)
    t["variables"]["flows"] = "[variables('flowsByMode')[parameters('fallbackTable')]]"
    t["parameters"] = {"fallbackTable": {
        "type": "string", "defaultValue": FALLBACK_MODES[0], "allowedValues": FALLBACK_MODES,
        "metadata": {"description": FALLBACK_TEXT}}, **t["parameters"]}
    text = json.dumps(t)
    for name in fixed:
        text = text.replace(f"parameters('{name}')", f"variables('{name}')")
    t = json.loads(text)
    p = t["parameters"]
    p["name"]["defaultValue"] = rule_name
    p["name"]["metadata"]["description"] = (f"Name of the new Data Collection Rule. Default {rule_name}. Abstract sends to it "
                                            "through its own Azure Sentinel Destination.")
    p["location"]["defaultValue"] = "[resourceGroup().location]"
    p["location"]["metadata"] = {"description": "Region of the workspace and the Data Collection Endpoint. Default: the resource group's region."}
    p["mainRuleName"]["defaultValue"] = "abstract-dcr"
    p["mainRuleName"]["metadata"]["description"] = "Name of your main Abstract Data Collection Rule, written as a tag on this rule. Default abstract-dcr."
    p["dataCollectionEndpointName"]["defaultValue"] = "abstract-dce"
    p["dataCollectionEndpointName"]["metadata"]["description"] = ("Name of the Data Collection Endpoint the Abstract deployment created, in this "
                                                                  "resource group. Default abstract-dce.")
    p["workspaceName"]["metadata"]["description"] = "Name of the Microsoft Sentinel workspace, in this resource group."
    t["metadata"] = {"description": title}
    outputs = sorted({f["outputStream"] for f in flows if f["outputStream"] != STREAM})
    return {"template": t, "flows": flows, "flowsByMode": by_mode, "tables": [x["name"] for x in tables], "outputStreams": outputs}


def rule_form(title: str, rule_name: str) -> dict:
    basics = [WS_NOTE, REGION_NOTE, WS_PICK,
              text_box("dce", "Data Collection Endpoint", "The endpoint the Abstract deployment created in this resource group.", "abstract-dce", True,
                       "^[A-Za-z0-9][A-Za-z0-9-]{1,62}[A-Za-z0-9]$", "Use 3 to 64 letters, digits or hyphens."),
              text_box("ruleName", "Name of the new rule", "Abstract sends to this rule through its own Azure Sentinel Destination.", rule_name, True,
                       "^[A-Za-z0-9][A-Za-z0-9-_]{1,62}[A-Za-z0-9]$", "Use 3 to 64 letters, digits, hyphens or underscores."),
              text_box("principalId", "Abstract app Object ID (optional)",
                       "The service principal Object ID of the app Abstract signs in as (Entra ID, Enterprise applications, the app, Object ID). "
                       "It gets Monitoring Metrics Publisher on this rule only. Empty skips the grant.", "", False,
                       "^$|^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", "Paste an Object ID (a GUID), or leave it empty."),
              check_box("errors", "Send this rule's ingestion errors to DCRLogErrors", "Recommended: the health rule Ingestion errors reads them.", True),
              {"name": "fallback", "type": "Microsoft.Common.DropDown", "label": "Fallback table (AbstractEventLogs_CL)",
               "toolTip": FALLBACK_TEXT, "defaultValue": "When no vendor table takes the event (recommended)",
               "constraints": {"allowedValues": [
                   {"label": "When no vendor table takes the event (recommended)", "value": "whenNeeded"},
                   {"label": "Always, as well as the vendor table", "value": "always"},
                   {"label": "Off: events no vendor table takes are not stored", "value": "off"}]}},
              info("fallbackOff", "Off: an event of this rule that no vendor table takes is dropped and stored nowhere. Use When "
                   "no vendor table takes the event to keep it in AbstractEventLogs_CL.", icon="Warning")
              | {"visible": "[equals(basics('fallback'), 'off')]"}]
    out = {"workspaceName": "[basics('workspace').name]", "location": "[location()]",
           "dataCollectionEndpointName": "[basics('dce')]", "name": "[basics('ruleName')]", "principalId": "[basics('principalId')]",
           "enableDcrErrorLogs": "[basics('errors')]", "fallbackTable": "[basics('fallback')]"}
    return ui(basics, [], out, title)


# ---------------------------------------------------------------------------------------------------------------------
# Content items from content/content.json
# ---------------------------------------------------------------------------------------------------------------------
def content_items() -> list[tuple[dict, dict]]:
    """(resource, its metadata) in content.json order, the package and its templates left out."""
    res = [r for r in CONTENT["resources"] if not r["type"].endswith(("contentPackages", "contentTemplates"))]
    pairs, i = [], 0
    while i < len(res):
        r = res[i]
        if r["type"].endswith("/metadata"):
            raise SystemExit(f"content.json: metadata without its item at {r['name']}")
        meta = res[i + 1] if i + 1 < len(res) and res[i + 1]["type"].endswith("/metadata") else None
        pairs.append((r, meta))
        i += 2 if meta else 1
    return pairs


def find(pairs, pred):
    return [p for p in pairs if pred(p[0])]


def content_template(resources: list[dict], title: str, enable_rule: str | None = None) -> dict:
    resources = copy.deepcopy(resources)
    for r in resources:
        r.pop("condition", None)
        if enable_rule:
            props = r.get("properties", {})
            if isinstance(props.get("enabled"), str) and "enabledAnalyticsRules" in props["enabled"]:
                props["enabled"] = "[parameters('enableRule')]"
    # the playbooks wait for the connector by deployment name: keep that, and drop any wait on an item not in this piece
    names = {r["name"] for r in resources}
    for r in resources:
        if "dependsOn" in r:
            keep = []
            for d in r["dependsOn"]:
                m = re.search(r"'Microsoft\.Resources/deployments', '([^']+)'", d)
                if m and m.group(1) not in names:
                    continue
                m = re.search(r"'Microsoft\.OperationalInsights/workspaces/savedSearches', parameters\('workspace'\), ?'([^']+)'", d)
                if m and not any(n.endswith(f"/{m.group(1)}')]") for n in names):
                    continue
                keep.append(d)
            if keep:
                r["dependsOn"] = keep
            else:
                r.pop("dependsOn")
    variables, want = {}, refs(resources, "variables")
    while want - set(variables):
        for v in sorted(want - set(variables)):
            variables[v] = CONTENT["variables"][v]
        want = refs(variables, "variables") | want
    params = {}
    for name in sorted(refs(resources, "parameters") | refs(variables, "parameters")):
        if name == "enableRule":
            continue
        spec = copy.deepcopy(CONTENT["parameters"][name])
        params[name] = spec
    if "workspace" in params:
        params["workspace"]["metadata"] = {"description": "Name of the Microsoft Sentinel workspace, in this resource group."}
    for loc in ("workspaceLocation", "location"):
        if loc in params:
            params[loc]["defaultValue"] = "[resourceGroup().location]"
            params[loc]["metadata"] = {"description": "Region of the workspace. Default: the resource group's region."}
    if "parserNativeVendors" in params:
        params["parserNativeVendors"]["metadata"] = {"description": (
            "The vendor tables Abstract fills in this workspace, by option name, so the query reads them too, for example "
            "[\"okta\",\"csl-cef\"]. Default: none.")}
    if "parserReadsAsim" in params:
        params["parserReadsAsim"]["metadata"] = {"description": "True when Abstract also writes Microsoft's ASim tables in this workspace, so the parser reads them too."}
    if "enabledNativeVendors" in params:
        params["enabledNativeVendors"]["metadata"] = {"description": "The vendor tables Abstract fills, by option name, as for parserNativeVendors."}
    if enable_rule:
        params["enableRule"] = {"type": "bool", "defaultValue": False,
                                "metadata": {"description": "Turn the rule on now. Default false: installed off, to review first."}}
    t = {"$schema": SCHEMA, "contentVersion": "1.0.0.0", "metadata": {"description": title}, "parameters": params,
         "variables": variables, "resources": resources}
    if "workspaceLocation" in params and "location" not in params:   # one region parameter, named as the portal form expects
        params["location"] = params.pop("workspaceLocation")
        t = json.loads(json.dumps(t).replace("parameters('workspaceLocation')", "parameters('location')"))
    if not variables:
        t.pop("variables")
    return t


def content_form(t: dict, title: str) -> dict:
    p = t["parameters"]
    basics = [WS_NOTE, WS_PICK]
    out = {"workspace": "[basics('workspace').name]"}
    if "workspaceLocation" in p:
        out["workspaceLocation"] = "[basics('workspace').location]"
    if "location" in p:
        out["location"] = "[location()]"
        basics.insert(1, REGION_NOTE)
    steps = []
    els = []
    if "enableRule" in p:
        els.append(check_box("enableRule", "Turn the rule on now", "Off installs it disabled, to review first: Microsoft Sentinel, Analytics, the rule, Enable.", False))
        out["enableRule"] = "[steps('options').enableRule]"
    if "parserNativeVendors" in p or "enabledNativeVendors" in p:
        els.append({"name": "vendors", "type": "Microsoft.Common.DropDown", "label": "Vendor tables Abstract fills here",
                    "toolTip": "So the query also reads the vendor tables Abstract writes in this workspace. None reads AbstractEventLogs_CL and the ASim tables only.",
                    "multiselect": True, "selectAll": True, "defaultValue": [],
                    "constraints": {"allowedValues": [{"label": label_of(o), "value": o} for o in options()], "required": False}})
        for name in ("parserNativeVendors", "enabledNativeVendors"):
            if name in p:
                out[name] = "[coalesce(steps('options').vendors, parse('[]'))]"
    if "parserReadsAsim" in p:
        els.append(check_box("asim", "Abstract also writes Microsoft's ASim tables here", "On when the ASIM option of the Abstract deployment is on.", False))
        out["parserReadsAsim"] = "[steps('options').asim]"
    if "abstractVendorAccountId" in p:
        els += [text_box("vendorAccount", "Abstract vendor account ID", "Selects your tenant in Abstract. Leave empty to set it later in the playbook's parameters.", "",
                         False, "^[A-Za-z0-9_-]{0,64}$", "Letters, digits, hyphens or underscores."),
                text_box("secretUri", "Key Vault secret URI of the Abstract API key (optional)",
                         "For example https://<vault>.vault.azure.net/secrets/abstract-api-key?api-version=7.4. "
                         + ("The vault must be in this resource group with Azure Resource Manager for template deployment on; the deployment "
                            "sets the key on the playbook's Abstract connection from it. " if "grantPlaybookRoles" in p else "")
                         + "Leave empty to set it later.", "", False,
                         "^$|^https://.+/secrets/.+$", "Paste the secret's URI, or leave it empty.")]
        out["abstractVendorAccountId"] = "[steps('options').vendorAccount]"
        out["keyVaultSecretUri"] = "[steps('options').secretUri]"
    if "grantPlaybookRoles" in p:
        els.append(check_box("grantRoles", "Grant the playbook's roles",
                             "Microsoft Sentinel Responder on the workspace and, with a secret URI, Key Vault Secrets User on that secret, for the "
                             "playbook's managed identity. Needs Owner or User Access Administrator. Off when it already holds them.", True))
        out["grantPlaybookRoles"] = "[steps('options').grantRoles]"
    if "abstractBaseUrl" in p:
        els.append(text_box("baseUrl", "Abstract API address", "The address of the Abstract API. Keep the default unless Abstract gives you another.",
                            "https://api.abstractsecurity.app", True, "^https://[^\\s]+$", "Use an https:// address."))
        out["abstractBaseUrl"] = "[steps('options').baseUrl]"
    if els:
        steps.append({"name": "options", "label": "Options", "elements": els})
    return ui(basics, steps, out, title)


# ---------------------------------------------------------------------------------------------------------------------
# Compiled modules: Content hub and the Abstract destination
# ---------------------------------------------------------------------------------------------------------------------
def module(name: str) -> dict:
    for r in TEMPLATE["resources"]:
        if r["type"] == "Microsoft.Resources/deployments" and r["name"] == name:
            return copy.deepcopy(r["properties"]["template"])
    raise SystemExit(f"azuredeploy.json has no module {name}")


def hub_piece(option: str, ids: list[str], names: list[str]) -> dict:
    t = module("abstract-sentinel-content-hub")
    t["parameters"].pop("contentIds")
    t.setdefault("variables", {})["contentIds"] = ids
    t = json.loads(json.dumps(t).replace("parameters('contentIds')", "variables('contentIds')"))
    p = t["parameters"]
    p["location"]["defaultValue"] = "[resourceGroup().location]"
    p["workspaceLocation"]["defaultValue"] = "[resourceGroup().location]"
    p["workspaceName"]["metadata"] = {"description": "Name of the Microsoft Sentinel workspace, in this resource group."}
    t["metadata"] = {"description": f"Installs the Microsoft Content hub solutions for {label_of(option)}: {', '.join(names)}."}
    return t


def playbook_access(t: dict, key: str, pname: str) -> dict:
    """What the universal template gives a playbook beyond its content, cut from the same compiled modules
    (playbook-grants.bicep, playbook-connections.bicep):
      - Microsoft Sentinel Responder on the workspace for its managed identity, so it can comment on and update incidents;
      - with keyVaultSecretUri naming a vault in this resource group: Key Vault Secrets User on that secret, and the Abstract
        API key set on its Abstract connection through a Key Vault reference (the value never enters the deployment's
        inputs, outputs or history; the vault needs Azure Resource Manager for template deployment on).
    Without both, a test run fails at its first Abstract call (401) and cannot write its failure comment (lab evidence 307, 329)."""
    t = copy.deepcopy(t)
    p = t["parameters"]
    p["grantPlaybookRoles"] = {"type": "bool", "defaultValue": True, "metadata": {"description": (
        "Grant the playbook's managed identity Microsoft Sentinel Responder on the workspace and, with keyVaultSecretUri, Key Vault "
        "Secrets User on that secret. Needs Owner or User Access Administrator here. Turn it off when the identity already holds them.")}}
    p["keyVaultSecretUri"]["metadata"] = {"description": (
        "Key Vault secret URI of the Abstract API key, for example https://<vault>.vault.azure.net/secrets/abstract-api-key?api-version=7.4. "
        "The vault must be in this resource group with Azure Resource Manager for template deployment on: the deployment sets the key on "
        "the playbook's Abstract connection from it. Empty: the playbook only adds an incident comment that no key is set.")}
    v = t.setdefault("variables", {})
    uri = "parameters('keyVaultSecretUri')"
    v["playbookKeyGiven"] = f"[not(empty({uri}))]"
    v["playbookKeyVaultName"] = f"[if(empty({uri}), 'unused-key-vault', first(split(last(split({uri}, '://')), '.')))]"
    v["playbookKeySecretName"] = f"[if(empty({uri}), 'unused-secret', first(split(first(split(last(split({uri}, '/secrets/')), '?')), '/')))]"
    deployment = f"abstract-playbook-{key}"
    principal = f"[reference(resourceId('Microsoft.Resources/deployments', '{deployment}'), '2021-04-01').outputs.principalId.value]"
    t["resources"].append({
        "type": "Microsoft.Resources/deployments", "apiVersion": "2021-04-01", "name": f"{deployment}-grants",
        "condition": "[parameters('grantPlaybookRoles')]",
        "dependsOn": [f"[resourceId('Microsoft.Resources/deployments', '{deployment}')]"],
        "properties": {"mode": "Incremental", "expressionEvaluationOptions": {"scope": "inner"},
                       "parameters": {"workspaceName": {"value": "[parameters('workspace')]"},
                                      "keyVaultName": {"value": "[variables('playbookKeyVaultName')]"},
                                      "secretName": {"value": "[variables('playbookKeySecretName')]"},
                                      "grantResponder": {"value": True},
                                      "grantSecretsUser": {"value": "[variables('playbookKeyGiven')]"},
                                      "playbooks": {"value": f"[createArray(createObject('name', '{pname}', 'principalId', {principal[1:-1]}))]"}},
                       "template": module("abstract-sentinel-playbook-grants")}})
    t["resources"].append({
        "type": "Microsoft.Resources/deployments", "apiVersion": "2021-04-01", "name": f"{deployment}-key",
        "condition": "[variables('playbookKeyGiven')]",
        "dependsOn": [f"[resourceId('Microsoft.Resources/deployments', '{deployment}')]"],
        "properties": {"mode": "Incremental", "expressionEvaluationOptions": {"scope": "inner"},
                       "parameters": {"location": {"value": f"[parameters('{'location' if 'location' in p else 'workspaceLocation'}')]"},
                                      "playbooks": {"value": [pname]},
                                      "apiKey": {"reference": {"keyVault": {"id": "[resourceId('Microsoft.KeyVault/vaults', variables('playbookKeyVaultName'))]"},
                                                               "secretName": "[variables('playbookKeySecretName')]"}}},
                       "template": module("abstract-sentinel-playbook-connections")}})
    return t


def hub_form(title: str) -> dict:
    basics = [WS_NOTE, WS_PICK,
              info("hubNote", "A deployment script installs the solutions as a managed identity this deployment creates and grants Microsoft Sentinel "
                              "Contributor on this resource group. You need Owner, or User Access Administrator, on the resource group.")]
    out = {"workspaceName": "[basics('workspace').name]", "workspaceLocation": "[basics('workspace').location]",
           "location": "[location()]"}
    return ui(basics, [], out, title)


def destination_piece() -> dict:
    inner = module("abstract-sentinel-destination")
    params = {
        "location": {"type": "string", "defaultValue": "[resourceGroup().location]",
                     "metadata": {"description": "Region for the deployment script. Default: the resource group's region."}},
        "dataCollectionRuleName": {"type": "string", "defaultValue": "abstract-dcr",
                                   "metadata": {"description": "The Data Collection Rule Abstract sends to, in this resource group. Default abstract-dcr."}},
        "dataCollectionEndpointName": {"type": "string", "defaultValue": "abstract-dce",
                                       "metadata": {"description": "The Data Collection Endpoint, in this resource group. Default abstract-dce."}},
        "destinationName": {"type": "string", "metadata": {"description": "Name of the destination in Abstract, for example sentinel-prod. A destination of that name is updated in place."}},
        "abstractVendorAccountId": {"type": "string", "metadata": {"description": "Your Abstract vendor account ID."}},
        "abstractBaseUrl": {"type": "string", "defaultValue": "https://api.abstractsecurity.app", "metadata": {"description": "The Abstract API address."}},
        "abstractIntegrationId": {"type": "string", "defaultValue": "default.azure_sentinel_destination.0_1_1",
                                  "metadata": {"description": "The Azure Sentinel Destination integration in Abstract. Keep the default."}},
        "abstractDestinationActive": {"type": "bool", "defaultValue": True, "metadata": {"description": "Create the destination switched on."}},
        "abstractClientId": {"type": "string", "metadata": {"description": "Application (client) ID of the app Abstract signs in as."}},
        "apiKeyVaultName": {"type": "string", "metadata": {"description": "Key Vault in this resource group that holds the Abstract API key."}},
        "apiKeySecretName": {"type": "string", "defaultValue": "abstract-api-key", "metadata": {"description": "Name of that secret. Default abstract-api-key."}},
        "clientSecretVaultName": {"type": "string", "defaultValue": "",
                                  "metadata": {"description": "Key Vault in this resource group that holds the app's client secret. Empty: give abstractClientSecret instead."}},
        "clientSecretName": {"type": "string", "defaultValue": "", "metadata": {"description": "Name of the client secret in that vault."}},
        "abstractClientSecret": {"type": "securestring", "defaultValue": "",
                                 "metadata": {"description": "The app's client secret, when it is not in Key Vault. Never written to the deployment's history."}},
    }
    rule = "[resourceId('Microsoft.Insights/dataCollectionRules', parameters('dataCollectionRuleName'))]"
    dce = "[resourceId('Microsoft.Insights/dataCollectionEndpoints', parameters('dataCollectionEndpointName'))]"
    dest = {"name": "[parameters('destinationName')]", "tenant_id": "[subscription().tenantId]", "client_id": "[parameters('abstractClientId')]",
            "data_collection_endpoint": f"[reference({dce[1:-1]}, '2024-03-11').logsIngestion.endpoint]",
            "data_collection_rule_id": f"[reference({rule[1:-1]}, '2024-03-11').immutableId]",
            "log_stream_name": STREAM}
    values = {"location": "[parameters('location')]", "seed": "[uniqueString(resourceGroup().id, parameters('destinationName'))]",
              "apiUrl": "[parameters('abstractBaseUrl')]", "vendorAccountId": "[parameters('abstractVendorAccountId')]",
              "integrationId": "[parameters('abstractIntegrationId')]", "active": "[parameters('abstractDestinationActive')]",
              "destinations": [dest], "apiKeyVaultName": "[parameters('apiKeyVaultName')]", "apiKeySecretName": "[parameters('apiKeySecretName')]",
              "clientSecretVaultName": "[parameters('clientSecretVaultName')]", "clientSecretName": "[parameters('clientSecretName')]",
              "clientSecret": "[parameters('abstractClientSecret')]"}
    nested = {"type": "Microsoft.Resources/deployments", "apiVersion": "2022-09-01", "name": "abstract-sentinel-destination",
              "properties": {"expressionEvaluationOptions": {"scope": "inner"}, "mode": "Incremental",
                             "parameters": {k: {"value": v} for k, v in values.items()}, "template": inner}}
    return {"$schema": SCHEMA, "contentVersion": "1.0.0.0",
            "metadata": {"description": "Creates the Azure Sentinel Destination in Abstract for one Data Collection Rule, through the Abstract API. No routes."},
            "parameters": params, "resources": [nested],
            "outputs": {"destinations": {"type": "array", "value": "[reference('abstract-sentinel-destination').outputs.destinations.value]"}}}


def destination_form(title: str) -> dict:
    guid = "^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
    basics = [info("destNote", "Creates one Azure Sentinel Destination in Abstract for one Data Collection Rule. A deployment script reads the "
                               "Abstract API key from Key Vault and calls the Abstract API. No routes are created."),
              text_box("ruleName", "Data Collection Rule", "The rule Abstract sends to, in this resource group.", "abstract-dcr", True),
              text_box("dce", "Data Collection Endpoint", "The endpoint, in this resource group.", "abstract-dce", True),
              text_box("destName", "Destination name in Abstract", "A destination of this name is updated in place, so keep it for reruns.", "", True)]
    steps = [{"name": "abstract", "label": "Abstract", "elements": [
        text_box("vendorAccount", "Abstract vendor account ID", "Selects your tenant in Abstract.", "", True,
                 "^[A-Za-z0-9_-]{1,64}$", "Letters, digits, hyphens or underscores."),
        text_box("baseUrl", "Abstract API address", "Keep the default unless Abstract gives you another.", "https://api.abstractsecurity.app", True,
                 "^https://[^\\s]+$", "Use an https:// address."),
        text_box("vault", "Key Vault with the Abstract API key", "A vault in this resource group, with Azure RBAC permissions.", "", True),
        text_box("secret", "API key secret name", "The secret that holds the Abstract API key.", "abstract-api-key", True)]},
        {"name": "app", "label": "Abstract app", "elements": [
            text_box("clientId", "Application (client) ID", "Of the app Abstract signs in as.", "", True, guid, "Paste a client ID (a GUID)."),
            text_box("secretVault", "Key Vault with the client secret (optional)", "Empty: type the secret below instead.", ""),
            text_box("secretName", "Client secret name in that vault", "The secret in that vault that holds the app's client secret.", "", False),
            {"name": "clientSecret", "type": "Microsoft.Common.PasswordBox", "label": {"password": "Client secret", "confirmPassword": "Confirm the client secret"},
             "toolTip": "Only when the secret is not in Key Vault. It never appears in the deployment's history.",
             "constraints": {"required": False, "regex": "^.{0,256}$", "validationMessage": "Up to 256 characters."}, "options": {"hideConfirmation": False}}]}]
    out = {"location": "[location()]", "dataCollectionRuleName": "[basics('ruleName')]", "dataCollectionEndpointName": "[basics('dce')]",
           "destinationName": "[basics('destName')]", "abstractVendorAccountId": "[steps('abstract').vendorAccount]",
           "abstractBaseUrl": "[steps('abstract').baseUrl]", "apiKeyVaultName": "[steps('abstract').vault]",
           "apiKeySecretName": "[steps('abstract').secret]", "abstractClientId": "[steps('app').clientId]",
           "clientSecretVaultName": "[steps('app').secretVault]", "clientSecretName": "[steps('app').secretName]",
           "abstractClientSecret": "[steps('app').clientSecret]"}
    return ui(basics, steps, out, title)


# ---------------------------------------------------------------------------------------------------------------------
# Sentinel Discovery: the inventory workbook
# ---------------------------------------------------------------------------------------------------------------------
def inventory_workbook() -> dict:
    data = (DISCOVERY / "payload" / "workbook.json").read_text()
    wsid = "[resourceId(parameters('workspaceResourceGroup'), 'Microsoft.OperationalInsights/workspaces', parameters('workspaceName'))]"
    return {"$schema": SCHEMA, "contentVersion": "1.0.0.0",
            "metadata": {"description": "Saves the Sentinel inventory workbook for one workspace. It reads the workspace only."},
            "parameters": {
                "workspaceName": {"type": "string", "metadata": {"description": "Name of the Microsoft Sentinel workspace."}},
                "workspaceResourceGroup": {"type": "string", "defaultValue": "[resourceGroup().name]",
                                           "metadata": {"description": "Resource group of the workspace. Default: this resource group."}},
                "location": {"type": "string", "defaultValue": "[resourceGroup().location]", "metadata": {"description": "Region of the workbook."}},
                "tags": {"type": "object", "defaultValue": {}, "metadata": {"description": "Tags on the workbook."}}},
            "variables": {"workspaceId": wsid},
            "resources": [{"type": "Microsoft.Insights/workbooks", "apiVersion": "2023-06-01",
                           "name": "[guid('sentinel-discovery-workbook', variables('workspaceId'), resourceGroup().id)]",
                           "location": "[parameters('location')]", "tags": "[parameters('tags')]", "kind": "shared",
                           "properties": {"displayName": "[format('Sentinel inventory ({0})', parameters('workspaceName'))]", "category": "sentinel",
                                          "version": "Notebook/1.0", "sourceId": "[variables('workspaceId')]", "serializedData": esc(data)}}],
            "outputs": {"workbookId": {"type": "string", "value": "[resourceId('Microsoft.Insights/workbooks', guid('sentinel-discovery-workbook', variables('workspaceId'), resourceGroup().id))]"}}}


def inventory_form(title: str) -> dict:
    basics = [info("wbNote", "Saves the Sentinel inventory workbook in this resource group, pointed at the workspace you pick. It only reads the workspace."),
              WS_PICK]
    out = {"workspaceName": "[basics('workspace').name]", "workspaceResourceGroup": "[split(basics('workspace').id, '/')[4]]",
           "location": "[location()]"}
    return ui(basics, [], out, title)


# ---------------------------------------------------------------------------------------------------------------------
# The catalog
# ---------------------------------------------------------------------------------------------------------------------
def build() -> tuple[dict[Path, str], dict, dict]:
    files: dict[Path, str] = {}
    pieces: list[dict] = []

    def add(pid, group, label, what, template, form, needs, inputs, root=OUT, folder_rel="_pieces/azure-destination-sentinel-solution", **extra):
        rel_t = f"{folder_rel}/{pid}/azuredeploy.json"
        rel_f = f"{folder_rel}/{pid}/createUiDefinition.json"
        files[root / pid / "azuredeploy.json"] = json.dumps(template, indent=2) + "\n"
        files[root / pid / "createUiDefinition.json"] = json.dumps(form, indent=2) + "\n"
        pieces.append(dict({"id": pid, "group": group, "label": label, "what": what, "needs": needs, "inputs": inputs,
                            "template": rel_t, "form": rel_f, "deployment": f"abstract-piece-{pid}", "button": button(rel_t, rel_f)}, **extra))

    dcr_needs = ("The Abstract Azure resources in this resource group first: the workspace with Microsoft Sentinel, the endpoint abstract-dce "
                 "and the table AbstractEventLogs_CL (deploy the Azure resources, or everything, once).")
    # vendors
    for opt in options():
        fam = family_of(opt)
        name = f"abstract-dcr-{opt}"
        title = f"Abstract Security for Microsoft Sentinel: a Data Collection Rule for {label_of(opt)}"
        got = rule_piece(f"vendor-{opt}", [opt], fam, name, title)
        tables = ", ".join(sorted({s.split("-", 1)[1] for s in got["outputStreams"]}))
        extra_note = next((l.get("optIn") for l in lanes_of(opt) if l.get("optIn")), "")
        add(f"vendor-{opt}", "vendor", label_of(opt),
            f"A Data Collection Rule, {name}, for {label_of(opt)}. It writes the matching Abstract events into {tables}."
            + (f" {extra_note}" if extra_note else ""),
            got["template"], rule_form(title, name), dcr_needs, ["workspaceName", "dataCollectionEndpointName", "name", "principalId"],
            option=opt, family=fam, rule=name, tables=sorted({s.split("-", 1)[1] for s in got["outputStreams"]}),
            createsTables=got["tables"], flows=got["flows"])
    # families
    for fam in [f for f in FAMILY_ORDER if f != "main"]:
        vendors = [o for o in options() if family_of(o) == fam]
        name = f"abstract-dcr-{fam}"
        title = f"Abstract Security for Microsoft Sentinel: the {fam} family rule"
        got = rule_piece(f"family-{fam}", vendors, fam, name, title)
        add(f"family-{fam}", "family", f"Family rule {fam}: {FAMILY_TEXT.get(fam, fam)}",
            f"The family rule {name} with every vendor of the family ({', '.join(label_of(v) for v in vendors)}), each into its own "
            "table, the same rule the full deployment makes when you choose this family.",
            got["template"], rule_form(title, name), dcr_needs, ["workspaceName", "dataCollectionEndpointName", "name", "principalId"],
            family=fam, rule=name, vendors=vendors, tables=sorted({s.split("-", 1)[1] for s in got["outputStreams"]}),
            createsTables=got["tables"], flows=got["flows"])
    # content
    pairs = content_items()
    parser = find(pairs, lambda r: r["type"].endswith("savedSearches") and r["name"].endswith("/ASim_AbstractEvent')]"))[0]
    ws_needs = "A Log Analytics workspace with Microsoft Sentinel in this resource group."

    def flat(ps):
        return [x for p in ps for x in p if x]

    def with_parser(ps):
        return flat([parser] + ps) if calls_parser(flat(ps)) else flat(ps)

    tpl = content_template(flat([parser]), "The ASim_AbstractEvent parser")
    add("parser", "content", "Parser ASim_AbstractEvent", "A workspace function that reads Abstract's events in the ASIM shape. The hunting queries and "
        "the workbook that call it install it with them.", tpl, content_form(tpl, "Parser ASim_AbstractEvent"), ws_needs, ["workspace"], kind="parser")
    conn = find(pairs, lambda r: "dataConnectorDefinitions" in r["type"])
    tpl = content_template(flat(conn), "The Abstract Security data connector page")
    add("data-connector", "content", "Data connector page Abstract Security",
        "The data connector page in Microsoft Sentinel that shows whether Abstract rows are arriving.", tpl, content_form(tpl, "Data connector page"),
        ws_needs, ["workspace"], kind="connector-page")
    for r, meta in find(pairs, lambda r: r["type"].endswith("alertRules")):
        rid = re.search(r"'([a-z-]+)'\)\]$", r["properties"]["enabled"]).group(1)
        name = r["properties"]["displayName"]
        tpl = content_template(flat([(r, meta)]), name, enable_rule=rid)
        add(f"rule-{rid}", "rule", name, r["properties"]["description"], tpl, content_form(tpl, name), ws_needs, ["workspace", "enableRule"],
            kind="analytics-rule", ruleId=rid, ruleName=r["name"].split("/")[-1].rstrip("')]"))
    for r, meta in find(pairs, lambda r: r["type"].endswith("savedSearches") and "/Abstract_" in r["name"]):
        sname = re.search(r"/(Abstract_[A-Za-z]+)'\)\]$", r["name"]).group(1)
        hid = "hunt-" + slug(sname.split("_", 1)[1])
        name = r["properties"]["displayName"]
        tpl = content_template(with_parser([(r, meta)]), name)
        add(hid, "hunting", name, "A hunting query, saved in the workspace under Hunting." + (" Installs the parser it calls with it." if "ASim_AbstractEvent'" in json.dumps(tpl) else ""),
            tpl, content_form(tpl, name), ws_needs, ["workspace"], kind="hunting-query", savedSearch=sname)
    wbs = find(pairs, lambda r: r["type"] == "Microsoft.Insights/workbooks")
    tpl = content_template(with_parser(wbs), "The four Abstract workbooks")
    add("workbook", "content", "Workbooks Abstract Security for Microsoft Sentinel (all four)",
        "The four Abstract workbooks, linked to each other: Operations, Detection & Response, Cost & Value, and Discovery & Assessment. "
        "Installs the parser the first two call.", tpl, content_form(tpl, "The four Abstract workbooks"), ws_needs, ["workspace"], kind="workbook")
    for r, meta in wbs:
        title = r["properties"]["displayName"]
        short = title.split(": ", 1)[-1]
        one = content_template(with_parser([(r, meta)]), title)
        # The piece id is in public addresses; the solution names no Discovery feature (test_sentinel_no_discovery.py), so the
        # Discovery & Assessment workbook's piece is workbook-assessment, as suite.py names it inside.
        wid = re.sub(r"[^a-z0-9]+", "-", short.lower()).strip("-").replace("discovery-assessment", "assessment")
        add("workbook-" + wid, "content", f"Workbook {short}",
            f"The Abstract {short} workbook on its own. Links to the other three open only once they are installed too.",
            one, content_form(one, title), ws_needs, ["workspace"], kind="workbook")
    api = find(pairs, lambda r: r["type"] == "Microsoft.Resources/deployments" and r["name"] == "abstract-api-connector")
    tpl = content_template(flat(api), "The Abstract API connector")
    add("api-connector", "content", "Data connector Abstract Security (API connector)",
        "The codeless connector that polls the Abstract API into AbstractInsights_CL, AbstractRules_CL, AbstractVolume_CL and "
        "AbstractMttx_CL. After it installs, open Data connectors, pick Abstract Security (API connector) and add your Abstract "
        "vendor account and API key.", tpl, content_form(tpl, "The Abstract API connector"), ws_needs, ["workspace"], kind="api-connector")
    connector = find(pairs, lambda r: r["type"] == "Microsoft.Resources/deployments" and r["name"] == "abstract-playbook-connector")
    tpl = content_template(flat(connector), "The Abstract Security API connector")
    add("playbook-connector", "playbook", "Abstract Security API connector",
        "The Logic Apps custom connector the three playbooks call the Abstract API through.", tpl, content_form(tpl, "The Abstract API connector"),
        "A resource group. No workspace needed.", ["location", "abstractBaseUrl"], kind="connector")
    for key, pname in bf.PLAYBOOKS:
        pb = find(pairs, lambda r, k=key: r["type"] == "Microsoft.Resources/deployments" and r["name"] == f"abstract-playbook-{k}")
        tpl = playbook_access(content_template(flat(connector + pb), pname), key, pname)
        add(f"playbook-{key}", "playbook", f"Playbook {pname}",
            f"The Logic App {pname} with its Microsoft Sentinel and Abstract connections, and the Abstract API connector it needs. "
            "Its managed identity gets Microsoft Sentinel Responder on the workspace. With the Key Vault secret URI of the Abstract API key "
            "(a vault in this resource group), the deployment also sets the key on its Abstract connection, abstractsecurity-" + pname
            + ", and gives the identity Key Vault Secrets User on that secret.",
            tpl, content_form(tpl, pname), ws_needs + " Owner, or User Access Administrator, on the resource group for the role grants.",
            ["workspace", "abstractVendorAccountId", "keyVaultSecretUri", "grantPlaybookRoles"], kind="playbook", playbook=pname)
    # Content hub sets
    for opt, entry in HUB.items():
        ids = entry.get("contentIds") or []
        if not ids:
            continue
        title = f"Microsoft Content hub solutions for {label_of(opt)}"
        tpl = hub_piece(opt, ids, entry["solutions"])
        add(f"hub-{opt}", "hub", f"Content hub solutions for {label_of(opt)}",
            f"Installs {len(ids)} Microsoft Content hub solution{'s' if len(ids) > 1 else ''} whose content reads {label_of(opt)} data: "
            + ", ".join(entry["solutions"]) + ".", tpl, hub_form(title),
            ws_needs + " Owner, or User Access Administrator, on the resource group.", ["workspaceName"], option=opt, solutions=entry["solutions"])
    # the Abstract destination
    add("abstract-destination", "abstract", "Abstract destination (Azure Sentinel Destination)",
        "Creates the Azure Sentinel Destination in Abstract for one Data Collection Rule, through the Abstract API, with no routes. "
        "Run it once for each rule Abstract sends to.", destination_piece(), destination_form("The Abstract destination"),
        "The Data Collection Rule and endpoint, with Monitoring Metrics Publisher on the rule for the app Abstract signs in as (Abstract "
        "checks the connection before it saves, so allow the grant time to take effect), the Abstract API key in a Key Vault in this "
        "resource group (Azure RBAC), and Owner or User Access Administrator on the resource group.",
        ["dataCollectionRuleName", "destinationName", "abstractVendorAccountId", "abstractClientId", "apiKeyVaultName"], kind="destination")

    disc: list[dict] = []
    files[DOUT / "inventory-workbook" / "azuredeploy.json"] = json.dumps(inventory_workbook(), indent=2) + "\n"
    files[DOUT / "inventory-workbook" / "createUiDefinition.json"] = json.dumps(inventory_form("The Sentinel inventory workbook"), indent=2) + "\n"
    rel_t = "_pieces/azure-destination-sentinel-discovery/inventory-workbook/azuredeploy.json"
    rel_f = "_pieces/azure-destination-sentinel-discovery/inventory-workbook/createUiDefinition.json"
    disc.append({"id": "inventory-workbook", "group": "discovery", "label": "Sentinel inventory workbook",
                 "what": "Saves the Sentinel inventory workbook, pointed at one workspace. It reads the workspace only.",
                 "needs": "A Log Analytics workspace with Microsoft Sentinel.", "inputs": ["workspaceName"],
                 "template": rel_t, "form": rel_f, "deployment": "abstract-piece-inventory-workbook", "button": button(rel_t, rel_f)})
    rel_t = "azure-destination-sentinel-discovery/azuredeploy.json"
    rel_f = "azure-destination-sentinel-discovery/createUiDefinition.json"
    discovery = {"id": "discovery", "group": "discovery", "label": "Sentinel Discovery",
                 "what": "Runs the read-only Sentinel inventory inside Azure and writes the report to a storage account in this resource group.",
                 "needs": "Reader roles on the workspace and its subscription; Owner or User Access Administrator on this resource group.",
                 "inputs": ["workspaceName"], "template": rel_t, "form": rel_f, "deployment": "azure-destination-sentinel-discovery",
                 "button": button(rel_t, rel_f)}
    disc.insert(0, discovery)   # on the Discovery page only: the solution's guide and catalog name no Discovery

    head = {"description": "Generated by tools/sentinel-solution/pieces/build_pieces.py. Every piece of Abstract Security for Microsoft Sentinel as its "
                           "own Deploy to Azure template. Do not edit."}
    sol_cat = dict(head, groups=GROUPS, pieces=pieces)
    disc_cat = dict(head, pieces=disc)
    files[OUT / "catalog.json"] = json.dumps(sol_cat, indent=1) + "\n"
    files[DOUT / "catalog.json"] = json.dumps(disc_cat, indent=1) + "\n"
    return files, sol_cat, disc_cat


GROUPS = [
    {"id": "vendor", "label": "One vendor's Data Collection Rule"},
    {"id": "family", "label": "One family rule"},
    {"id": "rule", "label": "Analytics rules"},
    {"id": "hunting", "label": "Hunting queries"},
    {"id": "content", "label": "Parser, workbook and data connector page"},
    {"id": "playbook", "label": "Playbooks and the Abstract API connector"},
    {"id": "hub", "label": "Microsoft Content hub solutions"},
    {"id": "abstract", "label": "The Abstract destination"},
]


def main(argv: list[str]) -> int:
    check = "--check" in argv
    files, sol, _ = build()
    stale = []
    for path, text in files.items():
        if check:
            if not path.is_file() or path.read_text() != text:
                stale.append(str(path.relative_to(REPO)))
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    for root in (OUT, DOUT):
        for p in root.rglob("*.json") if root.exists() else []:
            if p not in files:
                if check:
                    stale.append(f"{p.relative_to(REPO)} (not built any more)")
                else:
                    p.unlink()
        for d in sorted((x for x in root.iterdir() if x.is_dir()), reverse=True) if root.exists() and not check else []:
            if not any(d.iterdir()):
                d.rmdir()
    if check and stale:
        print("pieces out of date; run python tools/sentinel-solution/pieces/build_pieces.py:\n  " + "\n  ".join(stale))
        return 1
    print(f"{len(sol['pieces'])} pieces, {len(files)} files" + (" (up to date)" if check else " written"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
