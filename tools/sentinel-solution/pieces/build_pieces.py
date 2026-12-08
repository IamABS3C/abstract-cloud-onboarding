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
- the Defender XDR custom detections (PREVIEW): four of the analytics rules in Defender form (defender_detections.py). Listed in
  the catalog's `preview`, apart from `pieces`, so no guide, button list or group of items offers them;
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
sys.path.insert(0, str(HERE.parent))
import content_text as ct  # noqa: E402
import defender_detections as dd  # noqa: E402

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

# Descriptions of parameters the content pack and the Content hub module leave undescribed.
PIECE_PARAMS = {
    "verdictConfidenceThreshold": ("Sets the lowest ASTRO confidence, 1 to 100, at which the playbook records the verdict and "
                                   "acts on it. Keep the default, 80, until you have reviewed the verdicts for a while, so that weak "
                                   "verdicts change nothing. A confidence of 0 is never acted on."),
    "verdictCloseBenign": ("Lets the playbook close an incident whose verdict is benign or a false positive at or above the "
                           "threshold. Keep the default, false, until the verdicts have been reviewed, so that no real incident is "
                           "closed by mistake. Off, the playbook comments instead."),
}
HUB_PARAMS = {
    "location": "Sets the region of the deployment script and its identity. Keep the default, the resource group's region, so that the script runs beside the workspace.",
    "workspaceLocation": "Gives the workspace's region. Keep it equal to the workspace's real region, because each solution package is deployed there. The default is the resource group's region.",
    "tags": ("Adds tags to the identity and the deployment script this template creates. We recommend the tags your policy "
             "requires, so that Azure Policy does not deny the deployment."),
    "azCliVersion": "Sets the Azure CLI image the deployment script runs on. Keep the default, so that every rerun installs with the same tooling.",
}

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
           "toolTip": "Picks the Log Analytics workspace that runs Microsoft Sentinel. It must be in the resource group chosen above, because the template deploys there. The deployment adds to the workspace and changes nothing else in it.",
           "resourceType": "Microsoft.OperationalInsights/workspaces",
           "options": {"filter": {"subscription": "onBasics", "location": "all"}}}
REGION_NOTE = info("regionNote", "Region: choose the region of your Microsoft Sentinel workspace. Azure refuses a Data Collection Rule or endpoint in another region.")
WS_NOTE = info("wsNote", "Choose the resource group that holds your Microsoft Sentinel workspace, then pick the workspace. "
                         "The deployment adds to that workspace and changes nothing else in it. A rerun updates what it "
                         "added, and never deletes. Remove items with the installer's remove command, abstract-sentinel remove.")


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
    p["name"]["metadata"]["description"] = (f"Names the new Data Collection Rule. Keep the default, {rule_name}, and the same "
                                            "name on reruns, so the rule keeps its immutable ID. Abstract sends to it through "
                                            "its own Azure Sentinel Destination, which needs that ID.")
    p["location"]["defaultValue"] = "[resourceGroup().location]"
    p["location"]["metadata"] = {"description": "Sets the rule's region. It must be the region of the workspace and the "
                                                 "Data Collection Endpoint, because Azure refuses a rule in another region. "
                                                 "The default is the resource group's region."}
    p["mainRuleName"]["defaultValue"] = "abstract-dcr"
    p["mainRuleName"]["metadata"]["description"] = ("Names your main Abstract Data Collection Rule. It is written as the "
                                                    "abstract-main-rule tag on this rule and changes nothing on the main rule. "
                                                    "Keep the main rule's real name, so that the tag points at the right rule. "
                                                    "The default is abstract-dcr.")
    p["dataCollectionEndpointName"]["defaultValue"] = "abstract-dce"
    p["dataCollectionEndpointName"]["metadata"]["description"] = ("Names the Data Collection Endpoint the Abstract deployment created, in "
                                                                  "this resource group. The new rule receives on it. Keep the "
                                                                  "default unless that deployment used another name, "
                                                                  "because the rule must use the endpoint Abstract posts to. "
                                                                  "The default is abstract-dce.")
    p["workspaceName"]["metadata"]["description"] = ("Names the Microsoft Sentinel workspace, in this resource group, that the rule writes to. "
                                                     "We recommend the workspace the Abstract deployment uses, so that the events land beside the others.")
    p["principalId"]["metadata"]["description"] = (
        "Takes the Object ID of the Abstract app's service principal, not its client ID. The deployment grants it Monitoring "
        "Metrics Publisher on this rule and nowhere else, which is all the Logs Ingestion API needs. Left empty, the grant is "
        "skipped and Abstract gets HTTP 403 from this rule until you grant it. We recommend copying it from Entra ID > "
        "Enterprise applications > the app > Overview, so that the grant reaches the right identity.")
    p["tags"]["metadata"]["description"] = (
        "Adds tags to the rule and the tables it creates. The tags abstract-lane-family and abstract-main-rule are always "
        "added. We recommend the tags your policy requires, so that Azure Policy does not deny the deployment.")
    p["enableDcrErrorLogs"]["metadata"]["description"] = (
        "Sends this rule's ingestion errors to DCRLogErrors through a diagnostic setting on the rule. Keep it on, because "
        "Azure accepts events before it checks them, and the health rule Ingestion errors reads that table. You pay for "
        "the error rows alone.")
    t["metadata"] = {"description": title}
    outputs = sorted({f["outputStream"] for f in flows if f["outputStream"] != STREAM})
    return {"template": t, "flows": flows, "flowsByMode": by_mode, "tables": [x["name"] for x in tables], "outputStreams": outputs}


def rule_form(title: str, rule_name: str, streams: list[str] | None = None, family: str | None = None) -> dict:
    # Round 7 (lab evidence 570-b8): a vendor piece next to a rule that already routes the vendor (the main rule, or its
    # family rule) would store the vendor's events twice when Abstract sends to both. The form reads both rules and stops.
    checks = []
    if streams and family:
        rg_dcr = "concat(resourceGroup().id, '/providers/Microsoft.Insights/dataCollectionRules/{0}?api-version=2023-03-11')"
        names = ["mainNow"] + ([] if family == "main" else ["familyNow"])   # a main-rule vendor has no family rule
        checks = [{"name": "mainNow", "type": "Microsoft.Solutions.ArmApiControl",
                   "request": {"method": "GET", "path": "[" + rg_dcr.format("abstract-dcr") + "]"}}]
        if family != "main":
            checks.append({"name": "familyNow", "type": "Microsoft.Solutions.ArmApiControl",
                           "request": {"method": "GET", "path": "[" + rg_dcr.format(f"abstract-dcr-{family}") + "]"}})
        # Review finding 1.5: a rule not there yet answers 404 with no properties; every level is coalesced.
        routed = "or(" + ", ".join(f"contains(string({bf.dig(f'basics({chr(39)}{n}{chr(39)})', ['properties', 'dataFlows'])}), '{st}')"
                                   for n in names for st in streams) + ")"
        checks.append({"name": "doubleRouteBlock", "type": "Microsoft.Common.TextBox", "label": "Vendor already routed",
                       "toolTip": "The main rule or the family rule here already routes this vendor.",
                       "placeholder": "The main rule or the family rule already routes this vendor",
                       "visible": f"[{routed}]",
                       # arm-ttk "Textboxes Are Well Formed" wants a regex in one validation; nothing typed can pass it.
                       "constraints": {"required": True, "validations": [{"regex": "^.{0,0}$", "message": "Nothing to type here."},
                                                                        {"isValid": "[equals(1, 2)]", "message":
                           (f"abstract-dcr or abstract-dcr-{family}" if family != "main" else "abstract-dcr") + " already routes this vendor. A second rule stores its "
                           "events twice when Abstract sends to both. Use that rule, or remove the vendor from it before you deploy this one."}]}})
    basics = [WS_NOTE, REGION_NOTE, WS_PICK, *checks,
              text_box("dce", "Data Collection Endpoint", "Names the endpoint the Abstract deployment created in this resource group. The new rule receives on it. Keep abstract-dce unless that deployment used another name.", "abstract-dce", True,
                       "^[A-Za-z0-9][A-Za-z0-9-]{1,62}[A-Za-z0-9]$", "Use 3 to 64 letters, digits or hyphens."),
              text_box("ruleName", "Name of the new rule", "Names the Data Collection Rule this template creates. Keep the name on reruns, so the rule keeps its immutable ID. Abstract sends to it through its own Azure Sentinel Destination.", rule_name, True,
                       "^[A-Za-z0-9][A-Za-z0-9-_]{1,62}[A-Za-z0-9]$", "Use 3 to 64 letters, digits, hyphens or underscores."),
              text_box("principalId", "Abstract app Object ID (optional)",
                       "Takes the Object ID of the app Abstract signs in as: Entra ID > Enterprise applications > the app > "
                       "Object ID, not the client ID. The deployment grants it Monitoring Metrics Publisher on this rule and "
                       "nothing else. Empty skips the grant, and Abstract gets HTTP 403 until you grant it.", "", False,
                       "^$|^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", "Paste an Object ID (a GUID), or leave it empty."),
              check_box("errors", "Send this rule's ingestion errors to DCRLogErrors", "Adds a diagnostic setting that writes the rule's refused events to DCRLogErrors. Keep it ticked, because Azure accepts events before it checks them and the health rule Ingestion errors reads that table. You pay for the error rows alone.", True),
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
        params["workspace"]["metadata"] = {"description": "Names the Microsoft Sentinel workspace, in this resource group, that the item is installed into. We recommend the workspace Abstract sends to, so that the item reads Abstract's tables."}
    for loc in ("workspaceLocation", "location"):
        if loc in params:
            params[loc]["defaultValue"] = "[resourceGroup().location]"
            params[loc]["metadata"] = {"description": "Sets the region of what this template creates. Keep the workspace's region, so that the item sits with its workspace. The default is the resource group's region."}
    if "parserNativeVendors" in params:
        params["parserNativeVendors"]["metadata"] = {"description": (
            "Lists the vendor tables Abstract fills in this workspace, by option name, for example [\"okta\",\"csl-cef\"]. "
            "The query then reads them too. We recommend the same list as the Abstract deployment's nativeVendors, because a vendor "
            "left out is missed. The default is none.")}
    if "parserReadsAsim" in params:
        params["parserReadsAsim"]["metadata"] = {"description": ("Says whether Abstract also writes Microsoft's ASim tables in this workspace. "
                                                               "We recommend matching the Abstract deployment's enableAsim, so that the parser "
                                                               "reads exactly the tables it fills. The default is false.")}
    if "enabledNativeVendors" in params:
        params["enabledNativeVendors"]["metadata"] = {"description": "Lists the vendor tables Abstract fills, by option name, as for parserNativeVendors. The query reads each one listed. We recommend the same list as the Abstract deployment's nativeVendors, so that no vendor table is missed."}
    if enable_rule:
        params["enableRule"] = {"type": "bool", "defaultValue": False,
                                "metadata": {"description": ("Turns the rule on. The default, false, installs it off so you can review "
                                                             "it before it runs. A rerun of this template resets the rule's enabled state from "
                                                             "this value, so a change made in Microsoft Sentinel > Analytics is overwritten. We recommend leaving "
                                                             "it off until you have reviewed the rule, so that it raises no incidents by surprise.")}}
    for name in ("verdictConfidenceThreshold", "verdictCloseBenign"):
        if name in params:
            params[name]["metadata"] = {"description": PIECE_PARAMS[name]}
    t = {"$schema": SCHEMA, "contentVersion": "1.0.0.0", "metadata": {"description": title}, "parameters": params,
         "variables": variables, "resources": resources}
    if "workspaceLocation" in params and "location" not in params:   # one region parameter, named as the portal form expects
        params["location"] = params.pop("workspaceLocation")
        t = json.loads(json.dumps(t).replace("parameters('workspaceLocation')", "parameters('location')"))
    if not variables:
        t.pop("variables")
    return t


ITEMS = json.loads((Path(__file__).resolve().parents[3] / "templates/azure/azure-destination-sentinel-solution/content/items.json").read_text())["items"]


RULE_ON = bf.dig("steps('options').ruleNow", ["properties", "enabled"], "bool('false')")


def content_form(t: dict, title: str, rule_name: str | None = None, playbook: str | None = None) -> dict:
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
        els.append(check_box("enableRule", "Turn the rule on now", "Turns the rule on as it installs. Leave it off to review the "
                             "rule, then enable it under Microsoft Sentinel > Analytics. A rule that is on in the workspace "
                             "now stays on: this form never turns a rule off.", False))
        # Round 7 (lab evidence 570-b9): the piece turned off a rule the full deployment had turned on. The form reads the
        # rule and keeps it on; turning a rule off is done in Sentinel.
        rule_id = rule_name or ""
        els.append({"name": "ruleNow", "type": "Microsoft.Solutions.ArmApiControl",
                    "request": {"method": "GET", "path": f"[concat(basics('workspace').id, '/providers/Microsoft.SecurityInsights/alertRules/{rule_id}?api-version=2024-09-01')]"}})
        els.append({"name": "ruleOnNow", "type": "Microsoft.Common.InfoBox",
                    "visible": f"[equals({RULE_ON}, true)]",
                    "options": {"icon": "Info", "text": "This rule is on in the workspace now, so it stays on."}})
        out["enableRule"] = f"[or(steps('options').enableRule, equals({RULE_ON}, true))]"
    if "parserNativeVendors" in p or "enabledNativeVendors" in p:
        els.append({"name": "vendors", "type": "Microsoft.Common.DropDown", "label": "Vendor tables Abstract fills here",
                    "toolTip": "Lists the vendor tables Abstract fills in this workspace, so the query reads them too. Pick the same "
                               "vendors as the Abstract deployment, because one left out is missed. None reads "
                               "AbstractEventLogs_CL and the ASim tables alone.",
                    "multiselect": True, "selectAll": True, "defaultValue": [],
                    "constraints": {"allowedValues": [{"label": label_of(o), "value": o} for o in options()], "required": False}})
        for name in ("parserNativeVendors", "enabledNativeVendors"):
            if name in p:
                out[name] = "[coalesce(steps('options').vendors, parse('[]'))]"
    if "parserReadsAsim" in p:
        els.append(check_box("asim", "Abstract also writes Microsoft's ASim tables here", "Tick it when the Abstract deployment "
                             "writes Microsoft's ASIM tables, so the query reads them too. A wrong answer misses those events.", False))
        out["parserReadsAsim"] = "[steps('options').asim]"
    if "abstractVendorAccountId" in p:
        els += [text_box("vendorAccount", "Abstract vendor account ID", "Takes your Abstract vendor account ID, which selects "
                         "your tenant in Abstract. Leave it empty to set it later under Logic app > Parameters. Until then "
                         "the playbook's Abstract calls fail.", "",
                         False, "^[A-Za-z0-9_-]{0,64}$", "Letters, digits, hyphens or underscores."),
                text_box("secretUri", "Key Vault secret URI of the Abstract API key (optional)",
                         "Takes the URI of the secret that holds the key, for example "
                         "https://<vault>.vault.azure.net/secrets/abstract-api-key?api-version=7.4. "
                         + ("The vault must be in this resource group with Azure Resource Manager for template deployment on; "
                            "the deployment then sets the key on the playbook's Abstract connection from it. " if "grantPlaybookRoles" in p else
                            "The playbook calls Abstract when it is set, but never reads the secret: put the key on its Abstract "
                            "connection too. ")
                         + "Empty keeps the URI the installed playbook has, or, on a new install, leaves the key for later.", "", False,
                         "^$|^https://.+/secrets/.+$", "Paste the secret's URI, or leave it empty.")]
        # Round 7 (lab evidence 570-b11): the piece wrote an empty secret URI over the one the playbook had. Empty boxes
        # now keep what the installed playbook has, and an existing Abstract connection keeps its key.
        wf = f"concat(resourceGroup().id, '/providers/Microsoft.Logic/workflows/{playbook}?api-version=2019-05-01')"
        conn = f"concat(resourceGroup().id, '/providers/Microsoft.Web/connections/abstractsecurity-{playbook}?api-version=2016-06-01')"
        els += [{"name": "pbNow", "type": "Microsoft.Solutions.ArmApiControl", "request": {"method": "GET", "path": f"[{wf}]"}},
                {"name": "connNow", "type": "Microsoft.Solutions.ArmApiControl", "request": {"method": "GET", "path": f"[{conn}]"}},
                {"name": "apiKey", "type": "Microsoft.Common.PasswordBox", "label": {"password": "Abstract API key (optional)",
                                                                                    "confirmPassword": "Confirm the key"},
                 "toolTip": "Sets the key on the playbook's Abstract connection in the same write that creates it. Leave it "
                            "empty to keep the key an existing connection has, or to set it later on the connection.",
                 "constraints": {"required": False}, "options": {"hideConfirmation": False}},
                {"name": "pbKept", "type": "Microsoft.Common.InfoBox",
                 "visible": "[not(empty(coalesce(steps('options').pbNow.name, '')))]",
                 "options": {"icon": "Info", "text": "This playbook is installed already. Empty boxes keep its vendor account ID, "
                                                     "its secret URI and its connection's key."}}]
        cur = lambda k: bf.dig("steps('options').pbNow", ["properties", "parameters", k, "value"])  # noqa: E731
        out["abstractVendorAccountId"] = (f"[if(empty(coalesce(steps('options').vendorAccount, '')), "
                                          f"{cur('abstractVendorAccountId')}, steps('options').vendorAccount)]")
        out["keyVaultSecretUri"] = (f"[if(empty(coalesce(steps('options').secretUri, '')), "
                                    f"{cur('keyVaultSecretUri')}, steps('options').secretUri)]")
        out["abstractApiKey"] = "[coalesce(steps('options').apiKey, '')]"
        for k, dflt in (("verdictConfidenceThreshold", "80"), ("verdictCloseBenign", "false"), ("lookbackHours", "24")):
            if k in p:   # not asked in this form: keep the installed playbook's value, or the template default
                out[k] = f"[if(empty(string({cur(k)})), {dflt}, {cur(k)})]"
        out["keepAbstractConnections"] = ("[and(empty(coalesce(steps('options').apiKey, '')), "
                                         f"empty({out['keyVaultSecretUri'][1:-1]}), "
                                         "not(empty(coalesce(steps('options').connNow.name, ''))))]")
    if "grantPlaybookRoles" in p:
        els.append(check_box("grantRoles", "Grant the playbook's roles",
                             "Grants the playbook's managed identity Microsoft Sentinel Responder on the workspace and, with a "
                             "secret URI, Key Vault Secrets User on that secret. It needs Owner or User Access Administrator. "
                             "Clear it when the identity already holds them, because a second assignment fails with "
                             "RoleAssignmentExists.", True))
        out["grantPlaybookRoles"] = "[steps('options').grantRoles]"
    if "abstractBaseUrl" in p:
        els.append(text_box("baseUrl", "Abstract API address", "Sets the Abstract API address the connector calls. Keep the "
                            "default unless Abstract gives you another environment, so the calls reach your tenant.",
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
    p["workspaceName"]["metadata"] = {"description": "Names the Microsoft Sentinel workspace, in this resource group, that the solutions are installed into. We recommend the workspace Abstract fills, so that the solutions read Abstract's tables."}
    for name, text in HUB_PARAMS.items():
        p[name]["metadata"] = {"description": text}
    t["metadata"] = {"description": f"Installs the Microsoft Content hub solutions for {label_of(option)}: {', '.join(names)}."}
    return t


def playbook_access(t: dict, key: str, pname: str) -> dict:
    """What the universal template gives a playbook beyond its content, cut from the same compiled modules
    (playbook-grants.bicep; the key is written with the connection, as content.json does):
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
        "the playbook's Abstract connection from it. Empty: the playbook adds an incident comment that no key is set and calls nothing.")}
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
    # Round 7: the key goes on the Abstract connection in the same write that creates it (the universal template's
    # playbook-connections module is gone, lab evidence 550): the playbook's own deployment takes it as abstractApiKey, from
    # the Key Vault secret when keyVaultSecretUri is given, or else from this template's abstractApiKey.
    kv_ref = ("createObject('reference', createObject('keyVault', createObject('id', resourceId('Microsoft.KeyVault/vaults', "
              "variables('playbookKeyVaultName'))), 'secretName', variables('playbookKeySecretName')))")
    for r in t["resources"]:
        if r["type"] == "Microsoft.Resources/deployments" and r["name"] == deployment:
            r["properties"]["parameters"]["abstractApiKey"] = (
                f"[if(variables('playbookKeyGiven'), {kv_ref}, createObject('value', parameters('abstractApiKey')))]")
            # Review finding 1.4: with a Key Vault secret the key is written again, so a rotated secret reaches the
            # connection; keeping the connection applies only when no key source is given.
            r["properties"]["parameters"]["keepAbstractConnection"] = {
                # keepAbstractConnectionsFor names playbooks the same way as in the universal template (review finding 1.2).
                "value": (f"[and(or(parameters('keepAbstractConnections'), contains(parameters('keepAbstractConnectionsFor'), "
                          f"'{r['properties']['parameters']['PlaybookName']['value']}')), not(variables('playbookKeyGiven')), "
                          "empty(parameters('abstractApiKey')))]")}
    return t


def hub_form(title: str) -> dict:
    basics = [WS_NOTE, WS_PICK,
              info("hubNote", "A deployment script installs the solutions as a managed identity this deployment creates and grants Microsoft Sentinel "
                              "Contributor on this resource group. You need Owner, or User Access Administrator, on the resource group. "
                              "Azure Policy can block deployment scripts. A solution already installed at the catalog's version is left alone.")]
    out = {"workspaceName": "[basics('workspace').name]", "workspaceLocation": "[basics('workspace').location]",
           "location": "[location()]"}
    return ui(basics, [], out, title)


def destination_piece() -> dict:
    inner = module("abstract-sentinel-destination")
    params = {
        "location": {"type": "string", "defaultValue": "[resourceGroup().location]",
                     "metadata": {"description": "Sets the region of the deployment script and its identity. Keep the default, the resource group's region, so that the script runs beside the rule."}},
        "dataCollectionRuleName": {"type": "string", "defaultValue": "abstract-dcr",
                                   "metadata": {"description": "Names the Data Collection Rule Abstract sends to, in this resource group. The destination gets its immutable ID. Keep the default unless the rule has another name, so that the destination gets the right ID. The default is abstract-dcr."}},
        "dataCollectionEndpointName": {"type": "string", "defaultValue": "abstract-dce",
                                       "metadata": {"description": "Names the Data Collection Endpoint the rule uses, in this resource group. The destination gets its URL. Keep the default unless the endpoint has another name, so that Abstract posts to the right URL. The default is abstract-dce."}},
        "destinationName": {"type": "string", "metadata": {"description": "Names the destination in Abstract, for example sentinel-prod. A destination of that name is updated in place. We recommend the same name on every rerun, so that the same destination is updated. A new name creates a second destination."}},
        "abstractVendorAccountId": {"type": "string", "metadata": {"description": "Takes your Abstract vendor account ID, which selects your tenant. The Abstract API refuses calls without it. We recommend copying it from your account settings in Abstract, so that the calls reach the right tenant."}},
        "abstractBaseUrl": {"type": "string", "defaultValue": "https://api.abstractsecurity.app", "metadata": {"description": "Sets the Abstract API address. Keep the default unless Abstract gives you another environment, so the calls reach your tenant."}},
        "abstractIntegrationId": {"type": "string", "defaultValue": "default.azure_sentinel_destination.0_1_1",
                                  "metadata": {"description": "Sets the Azure Sentinel Destination integration version for a new destination. Keep the pinned default, so a rerun is repeatable. An update never changes an existing destination's version."}},
        "abstractDestinationActive": {"type": "bool", "defaultValue": True, "metadata": {"description": "Sets whether a new destination starts switched on. Keep the default, true, so that data flows once you add a route. An existing destination keeps its state."}},
        "abstractClientId": {"type": "string", "metadata": {"description": "Takes the Application (client) ID of the app Abstract signs in as. It is not the Object ID. We recommend copying it from Entra ID > App registrations > the app > Overview, so that it matches the app granted on the rule."}},
        "apiKeyVaultName": {"type": "string", "metadata": {"description": "Names the Key Vault, in this resource group, that holds the Abstract API key. The script identity gets Key Vault Secrets User on that secret alone. The vault must use Azure RBAC. We recommend the vault the Abstract deployment made, so that one key serves the destinations and the playbooks."}},
        "apiKeySecretName": {"type": "string", "defaultValue": "abstract-api-key", "metadata": {"description": "Names the secret that holds the Abstract API key. Keep the default, abstract-api-key, so that it matches the secret the Abstract deployment wrote."}},
        "clientSecretVaultName": {"type": "string", "defaultValue": "",
                                  "metadata": {"description": "Names the Key Vault, in this resource group, that holds the app's client secret. Leave it empty to give abstractClientSecret instead. We recommend a vault, so that the secret is never typed by hand."}},
        "clientSecretName": {"type": "string", "defaultValue": "", "metadata": {"description": "Names the secret in that vault that holds the app's client secret. We recommend the name the app script used, abstract-sentinel-client-secret, so that the script finds it."}},
        "abstractClientSecret": {"type": "securestring", "defaultValue": "",
                                 "metadata": {"description": "Takes the app's client secret when it is not in Key Vault. It is a secure parameter and never appears in the deployment's history. We recommend the Key Vault option instead, so that the secret is never typed again."}},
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
            "metadata": {"description": "Creates the Azure Sentinel Destination in Abstract for one Data Collection Rule, through the Abstract API. It creates no routes."},
            "parameters": params, "resources": [nested],
            "outputs": {"destinations": {"type": "array", "value": "[reference('abstract-sentinel-destination').outputs.destinations.value]"}}}


def destination_form(title: str) -> dict:
    guid = "^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
    basics = [info("destNote", "Creates one Azure Sentinel Destination in Abstract for one Data Collection Rule. A deployment script reads the "
                               "Abstract API key from Key Vault and calls the Abstract API. It creates no routes. A destination of "
                               "the same name is updated in place. Azure Policy can block deployment scripts."),
              text_box("ruleName", "Data Collection Rule", "Names the Data Collection Rule Abstract sends to, in this resource group. The destination gets its immutable ID.", "abstract-dcr", True),
              text_box("dce", "Data Collection Endpoint", "Names the Data Collection Endpoint the rule uses, in this resource group. The destination gets its URL.", "abstract-dce", True),
              text_box("destName", "Destination name in Abstract", "Names the destination in Abstract. A destination of this name is updated in place, so keep it for reruns. A new name creates a second one.", "", True)]
    steps = [{"name": "abstract", "label": "Abstract", "elements": [
        text_box("vendorAccount", "Abstract vendor account ID", "Takes your Abstract vendor account ID, which selects your tenant. The Abstract API refuses calls without it.", "", True,
                 "^[A-Za-z0-9_-]{1,64}$", "Letters, digits, hyphens or underscores."),
        text_box("baseUrl", "Abstract API address", "Sets the Abstract API address. Keep the default unless Abstract gives you another environment, so the calls reach your tenant.", "https://api.abstractsecurity.app", True,
                 "^https://[^\\s]+$", "Use an https:// address."),
        text_box("vault", "Key Vault with the Abstract API key", "Names the vault, in this resource group, that holds the Abstract API key. It must use Azure RBAC, because an access-policy vault ignores the role the script needs.", "", True),
        text_box("secret", "API key secret name", "Names the secret that holds the Abstract API key. The script identity gets Key Vault Secrets User on it alone.", "abstract-api-key", True)]},
        {"name": "app", "label": "Abstract app", "elements": [
            text_box("clientId", "Application (client) ID", "Takes the Application (client) ID of the app Abstract signs in as, not its Object ID.", "", True, guid, "Paste a client ID (a GUID)."),
            text_box("secretVault", "Key Vault with the client secret (optional)", "Names the vault, in this resource group, that holds the app's client secret. Leave it empty to type the secret below instead.", ""),
            text_box("secretName", "Client secret name in that vault", "Names the secret in that vault that holds the app's client secret. The script identity gets Key Vault Secrets User on it alone.", "", False),
            {"name": "clientSecret", "type": "Microsoft.Common.PasswordBox", "label": {"password": "Client secret", "confirmPassword": "Confirm the client secret"},
             "toolTip": "Takes the app's client secret when it is not in Key Vault. It never appears in the deployment's history.",
             "constraints": {"required": False, "regex": "^.{0,256}$", "validationMessage": "Up to 256 characters."}, "options": {"hideConfirmation": False}}]}]
    out = {"location": "[location()]", "dataCollectionRuleName": "[basics('ruleName')]", "dataCollectionEndpointName": "[basics('dce')]",
           "destinationName": "[basics('destName')]", "abstractVendorAccountId": "[steps('abstract').vendorAccount]",
           "abstractBaseUrl": "[steps('abstract').baseUrl]", "apiKeyVaultName": "[steps('abstract').vault]",
           "apiKeySecretName": "[steps('abstract').secret]", "abstractClientId": "[steps('app').clientId]",
           "clientSecretVaultName": "[steps('app').secretVault]", "clientSecretName": "[steps('app').secretName]",
           "abstractClientSecret": "[steps('app').clientSecret]"}
    return ui(basics, steps, out, title)


# ---------------------------------------------------------------------------------------------------------------------
# PREVIEW: the Defender XDR custom detections
# ---------------------------------------------------------------------------------------------------------------------
def detections_form(title: str) -> dict:
    vendors = {"name": "vendors", "type": "Microsoft.Common.DropDown", "label": "Vendor tables Abstract fills here",
               "toolTip": "Lists the vendor tables Abstract fills in this workspace, so the queries read them too. Pick the same vendors "
                          "as the Abstract deployment, because one left out is missed. None reads AbstractEventLogs_CL and the ASim "
                          "tables alone.",
               "multiselect": True, "selectAll": True, "defaultValue": [],
               "constraints": {"allowedValues": [{"label": label_of(o), "value": o} for o in options()], "required": False}}
    basics = [info("previewNote", dd.WHAT, "Warning"), info("needsNote", "Needs: " + dd.NEEDS),
              info("differentNote", dd.DIFFERENT), info("rerunNote", dd.RERUN)]
    picked = "[coalesce(steps('options').vendors, parse('[]'))]"
    return ui(basics, [{"name": "options", "label": "Options", "elements": [vendors]}],
              {"parserNativeVendors": picked, "enabledNativeVendors": picked}, title)


# ---------------------------------------------------------------------------------------------------------------------
# Sentinel Discovery: the inventory workbook
# ---------------------------------------------------------------------------------------------------------------------
def inventory_workbook() -> dict:
    data = (DISCOVERY / "payload" / "workbook.json").read_text()
    wsid = "[resourceId(parameters('workspaceResourceGroup'), 'Microsoft.OperationalInsights/workspaces', parameters('workspaceName'))]"
    return {"$schema": SCHEMA, "contentVersion": "1.0.0.0",
            "metadata": {"description": "Saves the Sentinel inventory workbook for one workspace. It reads the workspace and changes nothing in it."},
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
    basics = [info("wbNote", "Saves the Sentinel inventory workbook in this resource group, pointed at the workspace you pick. It reads the workspace and changes nothing in it."),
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

    dcr_needs = ("The Abstract Azure resources in this resource group: the workspace with Microsoft Sentinel, the endpoint abstract-dce "
                 "and the table AbstractEventLogs_CL. Deploy the Azure resources, or everything, once before this piece.")
    # vendors
    for opt in options():
        fam = family_of(opt)
        name = f"abstract-dcr-{opt}"
        title = f"Abstract Security for Microsoft Sentinel: a Data Collection Rule for {label_of(opt)}"
        got = rule_piece(f"vendor-{opt}", [opt], fam, name, title)
        tables = ", ".join(sorted({s.split("-", 1)[1] for s in got["outputStreams"]}))
        extra_note = next((l.get("optIn") for l in lanes_of(opt) if l.get("optIn")), "")
        add(f"vendor-{opt}", "vendor", label_of(opt),
            f"Creates the Data Collection Rule {name} for {label_of(opt)} on the existing endpoint. It writes the matching "
            f"Abstract events into {tables}" + (f", creates {', '.join(got['tables'])} if missing," if got["tables"] else "")
            + " and, given principalId, grants the Abstract app Monitoring Metrics Publisher on the rule. Abstract needs its own Azure Sentinel Destination for this rule. A rerun updates the rule in place "
            "and never deletes a table. Remove it with the installer's remove command, abstract-sentinel remove."
            + (f" {extra_note}" if extra_note else ""),
            got["template"], rule_form(title, name, sorted(got["outputStreams"]), fam), dcr_needs,
            ["workspaceName", "dataCollectionEndpointName", "name", "principalId"], option=opt, family=fam, rule=name, tables=sorted({s.split("-", 1)[1] for s in got["outputStreams"]}),
            createsTables=got["tables"], flows=got["flows"])
    # families
    for fam in [f for f in FAMILY_ORDER if f != "main"]:
        vendors = [o for o in options() if family_of(o) == fam]
        name = f"abstract-dcr-{fam}"
        title = f"Abstract Security for Microsoft Sentinel: the {fam} family rule"
        got = rule_piece(f"family-{fam}", vendors, fam, name, title)
        add(f"family-{fam}", "family", f"Family rule {fam}: {FAMILY_TEXT.get(fam, fam)}",
            f"Creates the family rule {name} for every vendor of the family: {', '.join(label_of(v) for v in vendors)}. Each "
            "goes into its own table" + (f", and creates {', '.join(got['tables'])} if missing" if got["tables"] else "") + ". It is the same rule the full deployment makes for this family, and needs its own Azure Sentinel "
            "Destination in Abstract. A rerun updates the rule in place and never deletes a table. Remove it with the installer's "
            "remove command, abstract-sentinel remove.",
            got["template"], rule_form(title, name), dcr_needs, ["workspaceName", "dataCollectionEndpointName", "name", "principalId"],
            family=fam, rule=name, vendors=vendors, tables=sorted({s.split("-", 1)[1] for s in got["outputStreams"]}),
            createsTables=got["tables"], flows=got["flows"])
    # content
    pairs = content_items()
    parser = find(pairs, lambda r: r["type"].endswith("savedSearches") and r["name"].endswith("/ASim_AbstractEvent')]"))[0]
    ws_needs = "A Log Analytics workspace with Microsoft Sentinel, in this resource group."

    def flat(ps):
        return [x for p in ps for x in p if x]

    def with_parser(ps):
        return flat([parser] + ps) if calls_parser(flat(ps)) else flat(ps)

    tpl = content_template(flat([parser]), "The ASim_AbstractEvent parser")
    add("parser", "content", "Parser ASim_AbstractEvent", "Installs the workspace function ASim_AbstractEvent, which reads every "
        "Abstract event wherever the routes stored it and gives it ASIM column names. The hunting queries and workbooks that "
        "call it install it with them. Set the vendor tables and ASIM answers to match the Abstract deployment, or the "
        "parser misses events.", tpl, content_form(tpl, "Parser ASim_AbstractEvent"), ws_needs, ["workspace"], kind="parser")
    conn = find(pairs, lambda r: "dataConnectorDefinitions" in r["type"])
    tpl = content_template(flat(conn), "The Abstract Security data connector page")
    add("data-connector", "content", "Data connector page Abstract Security",
        "Installs the Abstract Security page under Microsoft Sentinel > Data connectors. Its status counts Abstract rows in "
        "the Abstract, ASim and vendor tables. It collects nothing and has no ingestion cost.", tpl, content_form(tpl, "Data connector page"),
        ws_needs, ["workspace"], kind="connector-page")
    for r, meta in find(pairs, lambda r: r["type"].endswith("alertRules")):
        rid = re.search(r"'([a-z-]+)'\)\]$", r["properties"]["enabled"]).group(1)
        name = r["properties"]["displayName"]
        tpl = content_template(flat([(r, meta)]), name, enable_rule=rid)
        it = next(x for x in ITEMS["analyticsRules"] if x["id"] == rid)
        facts = (f" Severity {it['severity']}. MITRE: {it['mitre']}. Runs every {it['frequency'].replace('PT', '').lower()}, "
                 f"reads {', '.join(it['tables'])}.")
        add(f"rule-{rid}", "rule", name, f"{ct.RULES[rid]}{facts} {ct.RULE_PIECE}", tpl, content_form(tpl, name, rule_name=r["name"].split("/")[-1].rstrip("')]")), ws_needs, ["workspace", "enableRule"],
            kind="analytics-rule", ruleId=rid, ruleName=r["name"].split("/")[-1].rstrip("')]"))
    for r, meta in find(pairs, lambda r: r["type"].endswith("savedSearches") and "/Abstract_" in r["name"]):
        sname = re.search(r"/(Abstract_[A-Za-z]+)'\)\]$", r["name"]).group(1)
        hid = "hunt-" + slug(sname.split("_", 1)[1])
        name = r["properties"]["displayName"]
        tpl = content_template(with_parser([(r, meta)]), name)
        add(hid, "hunting", name, ct.HUNTING[sname] + " Saved under Microsoft Sentinel > Hunting > Queries." + (" Installs the parser it calls with it." if "ASim_AbstractEvent'" in json.dumps(tpl) else ""),
            tpl, content_form(tpl, name), ws_needs, ["workspace"], kind="hunting-query", savedSearch=sname)
    wbs = find(pairs, lambda r: r["type"] == "Microsoft.Insights/workbooks")
    tpl = content_template(with_parser(wbs), "The four Abstract workbooks")
    add("workbook", "content", "Workbooks Abstract Security for Microsoft Sentinel (all four)",
        "Installs the four Abstract workbooks, linked to each other: Operations, Detection & Response, Cost & Value, and "
        "Discovery & Assessment. It also installs the parser that Operations and Detection & Response read. A workbook "
        "queries data when opened and costs nothing otherwise.", tpl, content_form(tpl, "The four Abstract workbooks"), ws_needs, ["workspace"], kind="workbook")
    for r, meta in wbs:
        title = r["properties"]["displayName"]
        short = title.split(": ", 1)[-1]
        one = content_template(with_parser([(r, meta)]), title)
        # The piece id is in public addresses; the solution names no Discovery feature (test_sentinel_no_discovery.py), so the
        # Discovery & Assessment workbook's piece is workbook-assessment, as suite.py names it inside.
        wid = re.sub(r"[^a-z0-9]+", "-", short.lower()).strip("-").replace("discovery-assessment", "assessment")
        add("workbook-" + wid, "content", f"Workbook {short}",
            ct.TEMPLATES["workbook:" + ct.WORKBOOK_NAMES[title]] + " Tabs: "
            + ", ".join(next(w["tabs"] for w in ITEMS["workbooks"] if w["name"] == title))
            + ". Its links to the other three workbooks open once they are installed too.",
            one, content_form(one, title), ws_needs, ["workspace"], kind="workbook")
    api = find(pairs, lambda r: r["type"] == "Microsoft.Resources/deployments" and r["name"] == "abstract-api-connector")
    tpl = content_template(flat(api), "The Abstract API connector")
    add("api-connector", "content", "Data connector Abstract Security (API connector)",
        "Installs the codeless connector that polls the Abstract API into AbstractInsights_CL, AbstractRules_CL, "
        "AbstractVolume_CL and AbstractMttx_CL. Microsoft runs the poller, so there is nothing to host. After it installs, "
        "open Data connectors, pick Abstract Security (API connector) and add your Abstract vendor account and API key.", tpl, content_form(tpl, "The Abstract API connector"), ws_needs, ["workspace"], kind="api-connector")
    connector = find(pairs, lambda r: r["type"] == "Microsoft.Resources/deployments" and r["name"] == "abstract-playbook-connector")
    tpl = content_template(flat(connector), "The Abstract Security API connector")
    add("playbook-connector", "playbook", "Abstract Security API connector",
        "Installs the Abstract Security API custom connector, which the three playbooks call Abstract through. It holds no "
        "key: each playbook's connection carries it.", tpl, content_form(tpl, "The Abstract API connector"),
        "A resource group. It needs no workspace.", ["location", "abstractBaseUrl"], kind="connector")
    for key, pname in bf.PLAYBOOKS:
        pb = find(pairs, lambda r, k=key: r["type"] == "Microsoft.Resources/deployments" and r["name"] == f"abstract-playbook-{k}")
        tpl = playbook_access(content_template(flat(connector + pb), pname), key, pname)
        add(f"playbook-{key}", "playbook", f"Playbook {pname}",
            f"Installs the Logic App {pname} with its Microsoft Sentinel and Abstract connections, and the Abstract API connector "
            "it needs. " + ct.TEMPLATES["playbook:" + pname].split(". ", 1)[1].split(" Its managed identity")[0] + " "
            "Its managed identity gets Microsoft Sentinel Responder on the workspace (grantPlaybookRoles). With the Key Vault "
            "secret URI of the Abstract API key (a vault in this resource group), the deployment sets the key on its Abstract "
            "connection, abstractsecurity-" + pname + ", and gives the identity Key Vault Secrets User on that secret; "
            "abstractApiKey sets a key directly instead. On a rerun the portal form keeps the installed playbook's values when its "
            "boxes are empty; called directly, an empty keyVaultSecretUri replaces the one the playbook has.",
            tpl, content_form(tpl, pname, playbook=pname), ws_needs + " Owner, or User Access Administrator, on the resource group for the role grants.",
            ["workspace", "abstractVendorAccountId", "keyVaultSecretUri", "grantPlaybookRoles", "abstractApiKey", "keepAbstractConnections"],
            kind="playbook", playbook=pname)
    # Content hub sets
    for opt, entry in HUB.items():
        ids = entry.get("contentIds") or []
        if not ids:
            continue
        title = f"Microsoft Content hub solutions for {label_of(opt)}"
        tpl = hub_piece(opt, ids, entry["solutions"])
        add(f"hub-{opt}", "hub", f"Content hub solutions for {label_of(opt)}",
            f"Installs the Microsoft Content hub solutions whose content reads {label_of(opt)} data. "
            "They are " + ", ".join(n for n, i in bf.hub_solutions(opt) if i in ids) + ". "
            "They add connector pages, rule templates, hunting queries, workbooks and parsers, but no rule, table or polling "
            "connector, so Abstract stays the one path for that data. A solution already installed at the catalog's version "
            "is left alone.", tpl, hub_form(title),
            ws_needs + " Owner, or User Access Administrator, on the resource group.", ["workspaceName"], option=opt, solutions=entry["solutions"])
    # the Abstract destination
    add("abstract-destination", "abstract", "Abstract destination (Azure Sentinel Destination)",
        "Creates the Azure Sentinel Destination in Abstract for one Data Collection Rule, through the Abstract API, with no routes. "
        "Run it once for each rule Abstract sends to. A destination of the same name is updated in place and keeps its "
        "active state.", destination_piece(), destination_form("The Abstract destination"),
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
                 "what": "Saves the Sentinel inventory workbook, pointed at one workspace. It reads the workspace and changes nothing in it.",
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
    # PREVIEW items, apart from `pieces`: what reads `pieces` (the guides, the button lists) never offers them.
    listed = len(pieces)
    add(dd.ID, "preview", dd.LABEL, f"{dd.WHAT} {dd.DIFFERENT} {dd.RERUN}", dd.template(CONTENT), detections_form(dd.LABEL), dd.NEEDS,
        ["parserNativeVendors"], kind="custom-detections", detections=dd.detections(CONTENT))
    preview = pieces[listed:]
    del pieces[listed:]
    sol_cat = dict(head, groups=GROUPS, pieces=pieces, preview=preview)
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
