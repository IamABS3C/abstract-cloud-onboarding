"""The content model of the guided Microsoft Sentinel setup walkthrough (docs/public/sentinel-walkthrough).

    python -m tools.sentinel_walkthrough.model                     # writes walkthrough.json and files/
    python -m tools.sentinel_walkthrough.model --out DIR

A page (built separately) reads walkthrough.json: it asks the questions, evaluates each step's applies_when against the
answers (tools/sentinel_walkthrough/applies.js), shows one step per screen and offers the downloads the answers need.

Nothing here is typed from memory. The facts come from the files the template loads and the two existing guides:
  - the template: templates/azure/azure-destination-sentinel-solution (azuredeploy.json, createUiDefinition.json, its
    parameters' @description text, content/*.json, scripts/), and templates/azure/_modules/sentinel;
  - the step-by-step guide's steps and proven blocks: tools/sentinel_guides/manual.py, with their lab labels from
    manual_proof_ps.json (manual.label);
  - the template guide's commands and form clicks: tools/sentinel_guides/arm.py, read out of the HTML it renders;
  - the per-component blocks of tools/sentinel_playbook/manual_steps.py and their lab record manual_proof.json;
  - the lane catalogs and Content hub names: tools/sentinel_guides/lanes.py, tools/sentinel_playbook/families.py and
    tools/sentinel-solution/form/build_forms.py VENDOR_SOLUTIONS; what each lane gives: tools/sentinel_playbook/catalog.py;
  - the Abstract destination's field labels: abstract-integrations microsoft/azure_sentinel_destination/manifest.json
    (read only), snapshotted in destination_manifest.json beside this file.
Every file under files/ is generated from those sources. A block or click path written for this walkthrough, and not
copied from an existing guide, carries "verified": false.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import html
import json
import re
import shutil
import sys
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = REPO / "docs/public/sentinel-walkthrough"
SOLUTION = REPO / "templates/azure/azure-destination-sentinel-solution"
MODULES = REPO / "templates/azure/_modules/sentinel"
TEMPLATE = SOLUTION / "azuredeploy.json"
UI = SOLUTION / "createUiDefinition.json"
MANIFEST_SNAPSHOT = HERE / "destination_manifest.json"
MANIFEST_LIVE = Path.home() / "Documents/GitHub/abstract-integrations/microsoft/azure_sentinel_destination/manifest.json"

sys.path.insert(0, str(REPO / "tools/sentinel-solution/lanes/scripts"))
import dcr_model  # noqa: E402

from tools.sentinel_guides import arm, lanes, manual, manual_files  # noqa: E402
from tools.sentinel_playbook import catalog as pb_catalog  # noqa: E402
from tools.sentinel_playbook import families  # noqa: E402
from tools.sentinel_playbook import manual_steps as ms  # noqa: E402
from tools.sentinel_playbook import settings_ref  # noqa: E402
from tools.templates import homes  # noqa: E402

METHODS = ["template-portal", "template-cli", "template-powershell", "bicep", "manual-portal", "manual-cli", "manual-powershell", "menu-cli", "menu-powershell"]
MENU = ["menu-cli", "menu-powershell"]   # the installer abstract-sentinel (tools/sentinel-solution/cli), started from Bash or PowerShell
# The installer's one-line starts, from tools/templates/homes.json (the destinations repository), as
# tools/sentinel-solution/cli/build_cli.py publishes them.
CLI_START = "templates/azure/_cli/abstract-sentinel/"
MENU_LAUNCH = {
    "menu-cli": f"curl -sL {homes.raw_file(CLI_START + 'install.sh')} | bash",
    "menu-powershell": f"irm {homes.raw_file(CLI_START + 'install.ps1')} | iex",
}
CLI_SOURCE = "tools/sentinel-solution/cli/src (90-cli.ps1, the menu and the commands)"
CLI_SECTIONS = [("1", "Setup checks", "the PowerShell modules, az extensions and resource providers it needs, and your roles; it offers to install what is missing"),
                ("3", "Identity", "the Abstract app in Entra ID and its client secret"), ("4", "Workspace", "the resource group, the workspace and Microsoft Sentinel"),
                ("5", "Data intake", "everything in one deployment, the Data Collection Rules, one vendor or family rule, and the two data connector pages"),
                ("6", "Content", "the parser, the workbooks, the analytics rules, the hunting queries and the Content hub solutions"),
                ("7", "Playbooks", "the Key Vault, the playbooks, their automation rules, and a run on a sample incident"),
                ("8", "Abstract", "the Abstract API key in Key Vault and the Microsoft Sentinel destination in Abstract"),
                ("9", "", "the inventory and assessment of an existing Sentinel workspace, in a guide of its own that the Reference links"),
                ("A", "Azure resources", "pick lists of what exists, with create, view, update and delete"),
                ("F", "Where events go", "the table each event lands in, and the effect on volume"),
                ("V", "Installed versus the latest", "the version of each item, and an update for the ones behind"),
                ("Z", "Remove items", "deletes the items you pick, after a preview"),
                ("D", "Diagnose", "what is installed, data arriving, errors, rule health and playbook runs; changes nothing"),
                ("X", "Copy a diagnostic bundle", "one zip for support, with secrets removed"),
                ("R", "Reports", "the log, JSON record and HTML summary each run writes"), ("U", "Update this tool", "checks for a new version"),
                ("S", "Settings", "your choices, saved as a JSON file with no secrets; W saves them from any screen")]
MANUAL = ["manual-portal", "manual-cli", "manual-powershell"]
TEMPLATED = ["template-portal", "template-cli", "template-powershell", "bicep"]
PHASES = ["Prepare", "Azure resources", "Tables and mappings", "Data collection rules", "Content", "Connect Abstract", "Use it", "Verify"]
CATCH_ALL = "anything-else"
STREAM = "Custom-AbstractEventLogs_CL"
FAMILY_FILE = "rules/family/abstract-dcr-<family>.template.json"   # assembled: one per family rule
DESTINATION = ms.DESTINATION
LAKE_TABLE = pb_catalog.LAKE
NATIVE_TOKEN = "__ABSTRACT_NATIVE_VENDORS__"
ASIM_TOKEN = "__ABSTRACT_READ_ASIM__"
_SENTINEL = "@@NV@@"
LAB = manual.LAB
LEARN = manual.LEARN
APP_IDENTITY = "<app-creation-identity-resource-id>"
VENDOR_ACCOUNT = "<abstract-vendor-account-id>"
APP_CLIENT = "<abstract-app-client-id>"
NOT_RUN = "Not run"
NO_LABEL = "Not labelled in the source guide"


# =====================================================================================================================
# Reading the existing guides
# =====================================================================================================================
def _lis(h: str) -> list[str]:
    """The items of every <ol class="clicks"> in an HTML fragment, inline HTML kept (b, code, i)."""
    out = []
    for ol in re.findall(r'<ol class=.clicks.[^>]*>(.*?)</ol>', h, re.S):
        out += [x.strip() for x in re.findall(r"<li>(.*?)</li>", ol, re.S)]
    return out


def _codes(h: str) -> list[str]:
    return [html.unescape(c) for c in re.findall(r"<pre><code>(.*?)</code></pre>", h, re.S)]


def _shots(h: str, folder: str) -> list[dict]:
    return [{"path": f"{folder}/{src}", "caption": html.unescape(alt)}
            for src, alt in re.findall(r'<img src="(shots/[^"]+)" alt="([^"]*)"', h)]


@lru_cache(maxsize=1)
def _manual() -> dict:
    return {s["id"]: s for s in manual.steps()}


@lru_cache(maxsize=1)
def _manual_proof() -> dict:
    return json.loads(manual.PROOF.read_text())


def _raw_status(kind: str, sid: str) -> str:
    sect = {"portal": "portal", "az": "azure_cli", "ps": "powershell"}[kind]
    return _manual_proof().get(sect, {}).get("blocks", {}).get(sid, {}).get("status", "not recorded")


@lru_cache(maxsize=1)
def _components() -> dict:
    return {c["id"]: c for c in ms.COMPONENTS}


@lru_cache(maxsize=1)
def _component_proof() -> dict:
    return json.loads((REPO / "tools/sentinel_playbook/manual_proof.json").read_text())


@lru_cache(maxsize=1)
def _template() -> dict:
    return json.loads(TEMPLATE.read_text())


@lru_cache(maxsize=1)
def _arm_html() -> dict:
    t = _template()
    proof = json.loads(arm.PROOF.read_text())
    arm.PARAM_NAMES.clear()
    arm.PARAM_NAMES.update(t["parameters"])
    return {"s2": arm.s2_get(arm.template_facts(), proof), "s4": arm.s4_preview(proof), "s5": arm.s5_deploy(),
            "s6": arm.s6_settings(), "s7": arm.s7_outputs(t)}


@lru_cache(maxsize=1)
def _arm_proof() -> dict:
    return json.loads(arm.PROOF.read_text())


@lru_cache(maxsize=1)
def _form() -> dict:
    return {s.name: s for s in settings_ref.settings("azure-destination-sentinel-solution")}


def _desc(param: str) -> str:
    return _template()["parameters"][param].get("metadata", {}).get("description", "").strip()


def _first_sentence(text: str) -> str:
    m = re.match(r"(.+?\.)(\s|$)", text)
    return m.group(1) if m else text


# ---------------------------------------------------------------------------------------------------------------------
# Variant builders: one entry of a step's `do`
# ---------------------------------------------------------------------------------------------------------------------
def manual_variant(sid: str, kind: str) -> dict:
    """A tab of the step-by-step guide, unchanged: portal clicks or the CLI / PowerShell block, with its lab label."""
    s = _manual()[sid]
    if kind == "portal":
        return {"kind": "portal", "clicks": _lis(s["portal"]), "provenance": manual.label("portal", sid),
                "proof_status": _raw_status("portal", sid), "source": f"tools/sentinel_guides/manual.py step {sid}, Portal tab",
                "verified": True, "done_when": s["portal_done"]}
    key = {"az": "az", "ps": "ps"}[kind]
    return {"kind": "cli" if kind == "az" else "powershell", "shell": "bash" if kind == "az" else "pwsh", "code": s[key],
            "provenance": manual.label(kind, sid), "proof_status": _raw_status(kind, sid),
            "source": f"tools/sentinel_guides/manual.py step {sid}, {'Azure CLI' if kind == 'az' else 'PowerShell'} tab",
            "verified": True, "done_when": s[f"{key}_done"]}


def manual_trio(sid: str) -> dict:
    return {"manual-portal": manual_variant(sid, "portal"), "manual-cli": manual_variant(sid, "az"),
            "manual-powershell": manual_variant(sid, "ps")}


def component_variant(cid: str, kind: str, replace: tuple[str, str] | None = None) -> dict:
    """A form of a manual_steps component. The CLI and PowerShell blocks are taken without their own settings lines (which
    would reset the reader's session to placeholders mid-path) and run after this walkthrough's settings step, so they are
    marked verified false: the body is unchanged, but this form never ran as one block. `replace` changes one line."""
    c = _components()[cid]
    rec = _component_proof()["components"].get(cid, {})
    src = f"tools/sentinel_playbook/manual_steps.py component {cid}"
    if kind == "portal":
        return {"kind": "portal", "clicks": list(c["portal"]), "provenance": LEARN, "proof_status": "portal steps not run",
                "source": src + ", portal", "learn": _component_proof().get("portal_sources", {}),
                "verified": True, "done_when": c["done_when"]["portal"]["check"] + " " + c["done_when"]["portal"]["proves"]}
    pre = ms.PREAMBLE_AZ if kind == "az" else ms.PREAMBLE_PS
    block = c["az" if kind == "az" else "powershell"]
    assert block.startswith(pre), cid
    text = block[len(pre):].lstrip("\n")
    why = ("The component block without its own settings lines, after this walkthrough's settings step; the lines are unchanged "
           "but never ran in this form.")
    if replace:
        assert text.count(replace[0]) == 1, (cid, replace[0])
        text = text.replace(*replace)
        why += " One line changed: " + replace[1].strip()
    dw = c["done_when"]["az" if kind == "az" else "powershell"]
    return {"kind": "cli" if kind == "az" else "powershell", "shell": "bash" if kind == "az" else "pwsh", "code": text,
            "provenance": NOT_RUN, "verified": False, "why_unverified": why,
            "proof_status": (f"whole block, with its settings lines: block_exit {rec.get('block_exit')}" if kind == "az"
                             else str(rec.get("powershell", {}).get("status", ""))),
            "source": src + " (block body)",
            "done_when": f"<code>{html.escape(dw['check'])}</code>: {html.escape(dw['proves'])}"}


def arm_code(section: str, index: int) -> str:
    return _codes(_arm_html()[section])[index]


def arm_variant(kind: str, section: str, index: int, done: str, provenance: str, note: str = "") -> dict:
    return {"kind": kind, "shell": "bash" if kind == "cli" else "pwsh", "code": arm_code(section, index),
            "provenance": provenance, "source": f"tools/sentinel_guides/arm.py {section} code block {index + 1}",
            "verified": True, "done_when": done, **({"note": note} if note else {})}


def new_variant(kind: str, *, clicks=None, code=None, shell=None, source: str, done: str, why_new: str) -> dict:
    v = {"kind": kind, "provenance": NOT_RUN, "source": source, "verified": False, "why_unverified": why_new, "done_when": done}
    if clicks is not None:
        v["clicks"] = clicks
    if code is not None:
        v["code"] = code
        v["shell"] = shell or ("bash" if kind == "cli" else "pwsh")
    return v


# =====================================================================================================================
# Sources and lanes
# =====================================================================================================================
@lru_cache(maxsize=1)
def lane_rows() -> list[dict]:
    return lanes.options()


# These two map from the parsed Abstract fields: their transformations name event.original only as a fallback (DHCP, when
# message is empty) or for one vendor (User Management, oracle), so Store Raw Events is not needed for them.
RAW_NOT_NEEDED = {"asim-dhcp", "asim-user-management"}


def reads_raw(option: str) -> bool:
    return option not in RAW_NOT_NEEDED and any("event.original" in l["transformKql"] for l in lanes.catalog() if l["option"] == option)


def family_only_options() -> dict[str, str]:
    return {r["option"]: r["family"] for r in lane_rows() if r["familyOnly"]}


def table_options() -> dict[str, list[dict]]:
    """Options whose lanes need a _CL table that may not exist yet, with the table definitions."""
    return {r["option"]: r["newTables"] for r in lane_rows() if r["newTables"]}


# =====================================================================================================================
# Files
# =====================================================================================================================
FILE_TEXT: dict[str, dict] = {}   # id -> {category, what, portal, cli, generated_from, applies_when?, page_fills?}


def _reg(fid: str, category: str, what: str, portal: str, cli: str, generated_from: str, **extra):
    FILE_TEXT[fid] = {"category": category, "what": what, "where": {"portal": portal, "cli": cli},
                      "generated_from": generated_from, **extra}


def _tokenize(text: str, json_file: bool) -> str:
    """Put the content token back where build_downloads wrote the sentinel list."""
    probe = json.dumps([_SENTINEL], separators=(",", ":"))
    if json_file:
        return text.replace(json.dumps(probe)[1:-1], NATIVE_TOKEN)
    return text.replace(probe, NATIVE_TOKEN)


# Which content files carry the deployment's lane list, and which list (main.bicep: parserNativeVendors or
# enabledNativeVendors, read off content/content.json's resource expressions).
CONTENT_FILLS = {
    "ASim_AbstractEvent.kql": {NATIVE_TOKEN: "parserNativeVendors", ASIM_TOKEN: "parserReadsAsim"},
    "rule-high-or-critical.json": {NATIVE_TOKEN: "parserNativeVendors"},
    "rule-repeated-auth-failures.json": {NATIVE_TOKEN: "parserNativeVendors"},
    "rule-finding.json": {NATIVE_TOKEN: "parserNativeVendors"},
    "rule-data-stopped.json": {NATIVE_TOKEN: "enabledNativeVendors"},
    "rule-new-source.json": {NATIVE_TOKEN: "enabledNativeVendors"},
    "Abstract_SourcesOnlyInAbstractTable.kql": {NATIVE_TOKEN: "enabledNativeVendors"},
    "Abstract_SourcesOnlyInAbstractTable.savedsearch.json": {NATIVE_TOKEN: "enabledNativeVendors"},
    "data-connector.json": {NATIVE_TOKEN: "parserNativeVendors"},
}
RULE_ENABLE = {f"rule-{s}.json": s for s, _, _ in manual.RULES}


def dcr_template(flows: list[dict], rule_name: str) -> dict:
    """A one-resource ARM template holding one Data Collection Rule, the same shape as the step-by-step guide's
    abstract-dcr-checkpoint.template.json (manual_files.checkpoint_template), with these dataflows."""
    tpl = manual_files.checkpoint_template()
    tpl["parameters"]["dataCollectionRuleName"]["defaultValue"] = rule_name
    tpl["resources"][0]["properties"]["dataFlows"] = [
        {"streams": [STREAM], "destinations": [DESTINATION], "transformKql": f["transformKql"], "outputStream": f["outputStream"]}
        for f in flows]
    return tpl


def table_template(t: dict) -> dict:
    """A one-resource ARM template that creates a vendor _CL table on the Analytics plan, for the portal's Deploy a custom
    template page. Columns from the lane catalog's table definition."""
    return {
        "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
        "contentVersion": "1.0.0.0",
        "parameters": {"workspaceName": {"type": "string", "metadata": {"description": "The Microsoft Sentinel workspace, in this resource group."}}},
        "resources": [{"type": "Microsoft.OperationalInsights/workspaces/tables", "apiVersion": "2022-10-01",
                       "name": f"[concat(parameters('workspaceName'), '/{t['name']}')]",
                       "properties": {"plan": "Analytics", "schema": {"name": t["name"], "columns": t["columns"]}}}],
    }


def build_files(out: Path) -> None:
    """Writes every downloadable file under out (files/), each generated from the template sources or copied from them."""
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    FILE_TEXT.clear()
    tmp = out.parent / "_build"
    if tmp.exists():
        shutil.rmtree(tmp)

    # --- the step-by-step guide's files (manual_files.build): table, sample, transform, content, settings script ----
    manual_files.build(tmp / "mf")
    for n in ["abstract-table.sample.json", "abstract-table.transform.kql", "abstract-table.columns.txt", "abstract-table.json",
              "abstract-dcr-checkpoint.template.json", "get-abstract-settings.sh", *[f"{w}.json" for w in ms.WORKBOOK_FILES],
              *[f"{w}.meta.json" for w in ms.WORKBOOK_FILES], "automation-tag.json"]:
        shutil.copyfile(tmp / "mf" / n, out / n)
    # --- manual_steps.build_downloads: the rest of the content, with the lane list as a token -------------------------
    ms.build_downloads(tmp / "ms", vendors=[_SENTINEL])
    for n in ["Abstract_DailyValueSummary", "Abstract_HighRiskIdentities", "Abstract_RareProduct", "Abstract_SourcesOnlyInAbstractTable"]:
        for ext in (".kql", ".savedsearch.json"):
            f = n + ext
            (out / f).write_text(_tokenize((tmp / "ms" / f).read_text(), f.endswith(".json")))
    for f in ["data-connector.json", "automation-run-verdict.json", "automation-tune-at-source.json",
              "abstract-lake-table.json",
] + [f"rule-{s}.json" for s, _, _ in manual.RULES] + manual.PLAYBOOK_FILES:
        (out / f).write_text(_tokenize((tmp / "ms" / f).read_text(), f.endswith(".json")))
    # The parser with both tokens, as content/content.json carries it before the deployment fills it in.
    content = json.loads((SOLUTION / "content/content.json").read_text())
    (out / "ASim_AbstractEvent.kql").write_text(content["variables"]["parserQuery"])
    shutil.rmtree(tmp)

    # --- template, form, scripts: copied byte for byte -----------------------------------------------------------------
    for src in [TEMPLATE, UI, SOLUTION / "scripts/connect-abstract.sh", SOLUTION / "scripts/Install-AbstractSentinel.ps1",
                SOLUTION / "scripts/abstract-sentinel-menu.sh", SOLUTION / "scripts/abstract-sentinel-menu.ps1"]:
        shutil.copyfile(src, out / src.name)
    (out / "parameters").mkdir()
    shutil.copyfile(SOLUTION / "parameters.example.json", out / "parameters/parameters.example.json")
    (out / "parameters/checkpoint.parameters.json").write_text(json.dumps(arm.checkpoint_parameters(), indent=2) + "\n")

    # --- every lane option: the step-by-step guide's lane file (Check Point plus that option) --------------------------
    lanes.build_files(out)
    # --- vendor _CL tables a lane needs -------------------------------------------------------------------------------
    (out / "tables").mkdir()
    for option, tables in table_options().items():
        for t in tables:
            (out / f"tables/{t['name']}.columns.txt").write_text(" ".join(f"{c['name']}={c['type']}" for c in t["columns"]) + "\n")
            (out / f"tables/{t['name']}.json").write_text(json.dumps({"properties": {"plan": "Analytics", "schema": {"name": t["name"], "columns": t["columns"]}}}, indent=2) + "\n")
            (out / f"tables/{t['name']}.template.json").write_text(json.dumps(table_template(t), indent=2) + "\n")
    # --- ASIM routes -------------------------------------------------------------------------------------------------
    catalog_, order, routes, schema = dcr_model.load()
    (out / "asim").mkdir()
    for r in routes:
        (out / f"asim/{r['name']}.transform.kql").write_text(r["transformKql"].rstrip("\n") + "\n")
    # --- lake: the lake dataflow for the walkthrough's default lake answer -----------------------------------------------
    lake_flows = dcr_model.main_rule(schema, routes, [], lake_table=LAKE_TABLE, lake_categories=default_lake_categories())
    (out / "abstract-lake.transform.kql").write_text(lake_flows[-1]["transformKql"].rstrip("\n") + "\n")
    # --- rule templates ----------------------------------------------------------------------------------------------
    (out / "rules").mkdir()
    (out / "rules/dcr-shell.template.json").write_text(json.dumps(dcr_template([], "abstract-dcr"), indent=2) + "\n")
    default_rules = assemble_rules(params_for(default_answers()))
    (out / "rules/abstract-dcr.default.template.json").write_text(json.dumps(dcr_template(default_rules["abstract-dcr"], "abstract-dcr"), indent=2) + "\n")
    ordered_lanes = dcr_model.ordered(catalog_, order)
    for fam in dcr_model.family_order(catalog_):
        flows = dcr_model.lane_flows([l for l in ordered_lanes if l.get("family") == fam])
        (out / f"rules/abstract-dcr-{fam}.all-lanes.template.json").write_text(json.dumps(dcr_template(flows, f"abstract-dcr-{fam}"), indent=2) + "\n")
    _register_files(out)


def default_lake_categories() -> list[str]:
    return [question_by_id("lakeCategories")["default"][0]]


def _register_files(out: Path) -> None:
    sch = "templates/azure/_modules/sentinel/sentinel-destination.schema.json"
    dep = "Deploy a custom template › Build your own template in the editor › Load file › Save (the step-by-step guide's step 6 path)"
    _reg("abstract-table.sample.json", "portal-sample",
         "The sample file the portal's custom-log wizard builds AbstractEventLogs_CL from: the template's sample event plus id and type, so the wizard makes acs_id and acs_type.",
         "Log Analytics workspace › Settings › Tables › Create › New custom log (DCR-based) › Next › Upload sample file › Browse for files",
         "Not used: the Azure CLI creates the table from abstract-table.columns.txt.", "manual_files.table_sample() from templates/azure/_modules/sentinel/all_fields.json")
    _reg("abstract-table.transform.kql", "transform",
         "The catch-all transformation: every Abstract event into AbstractEventLogs_CL with the template's 75 columns. The portal wizard's transformation, and the default dataflow of the main rule when store-once, ASIM routes and the lake are off.",
         "Custom-log wizard › Transformation editor: replace the text with this file › Run › Apply",
         "Inside the main rule's first dataflow (transformKql); the assembled rule carries it.", sch + " transformKql")
    _reg("abstract-table.columns.txt", "schema", "The AbstractEventLogs_CL columns as name=type pairs, for az monitor log-analytics workspace table create --columns.",
         "Not used in the portal.", 'az monitor log-analytics workspace table create ... --columns $(cat "$DL/abstract-table.columns.txt")', sch + " tableColumns")
    _reg("abstract-table.json", "schema", "The Abstract table schema (AbstractEventLogs_CL, 75 columns) as a table body.",
         "Not used in the portal.", "PowerShell: New-AzOperationalInsightsTable -Column, read from properties.schema.columns", sch + " tableColumns")
    _reg("abstract-dcr-checkpoint.template.json", "rule-template",
         "The step-by-step guide's Check Point rule (nativeVendors [csl-cef], store-once on, ASIM off) as a one-resource ARM template. The lane files below describe their rules relative to it.",
         dep, 'az deployment group create -g "$RG" --template-file "$DL/abstract-dcr-checkpoint.template.json" --parameters workspaceName="$WS"',
         "tools/sentinel_guides/manual_files.py checkpoint_template()")
    _reg("get-abstract-settings.sh", "script",
         "Reads Azure, changes nothing there, and writes abstract-sentinel-settings.csv and .json: every Abstract destination field, its value and where it is in the Azure portal, one set of six rows per Data Collection Rule. Never reads or writes the client secret.",
         "Azure Cloud Shell (Bash) › Manage files › Upload", 'bash "$DL/get-abstract-settings.sh" --resource-group "$RG" --dce "$DCE" --dcr "$DCR" --app-name "$APP_NAME"',
         "templates/azure/azure-destination-sentinel-solution/scripts/get-abstract-settings.sh, byte for byte")
    _reg("connect-abstract.sh", "script",
         "Reads a template deployment's outputs and creates or updates the Azure Sentinel Destination through the Abstract API. Takes the Abstract API key and the client secret from Key Vault or environment variables, never from the command line.",
         "Azure Cloud Shell (Bash) › Manage files › Upload", "bash connect-abstract.sh --resource-group <resource-group> --deployment azure-destination-sentinel-solution --name \"Microsoft Sentinel\" --vendor-account <abstract-vendor-account-id> --dry-run",
         "templates/azure/azure-destination-sentinel-solution/scripts/connect-abstract.sh, byte for byte")
    _reg("abstract-sentinel-menu.sh", "script",
         "The earlier Bash menu's name, kept as a hand-off: it installs abstract-sentinel when it is missing and passes every option it took over to it.",
         "Not needed for a new setup: the step Start abstract-sentinel starts the installer in one line.", MENU_LAUNCH["menu-cli"],
         "templates/azure/azure-destination-sentinel-solution/scripts/abstract-sentinel-menu.sh, byte for byte")
    _reg("abstract-sentinel-menu.ps1", "script",
         "The earlier PowerShell menu's name, kept as a hand-off: it installs abstract-sentinel when it is missing and passes every parameter it took over to it.",
         "Not needed for a new setup: the step Start abstract-sentinel starts the installer in one line.", MENU_LAUNCH["menu-powershell"],
         "templates/azure/azure-destination-sentinel-solution/scripts/abstract-sentinel-menu.ps1, byte for byte")
    _reg("Install-AbstractSentinel.ps1", "script",
         "The solution's guided installer (PowerShell 7.2 with the Azure CLI signed in): it deploys azuredeploy.json, asking Quick, Standard or Advanced questions, previews with what-if, and writes the settings Abstract needs. Upload azuredeploy.json beside it in a folder named for the script's ../azuredeploy.json path.",
         "Azure Cloud Shell (PowerShell) › Manage files › Upload",
         "./Install-AbstractSentinel.ps1  |  ./Install-AbstractSentinel.ps1 -Level Advanced", "templates/azure/azure-destination-sentinel-solution/scripts/Install-AbstractSentinel.ps1, byte for byte")
    _reg("azuredeploy.json", "template", "The solution template, fully nested: every module and all Sentinel content inline.",
         "Deploy a custom template › Build your own template in the editor › Load file", "az deployment group create --template-file azuredeploy.json",
         "templates/azure/azure-destination-sentinel-solution/azuredeploy.json, byte for byte (built from main.bicep)")
    _reg("createUiDefinition.json", "template", "The portal form the Deploy to Azure button opens with the template: one tab per area, each field explained.",
         "Used by the Deploy to Azure button; no upload needed.", "Not used by the command line.",
         "templates/azure/azure-destination-sentinel-solution/createUiDefinition.json, byte for byte")
    _reg("parameters/parameters.example.json", "parameters", "The template folder's example parameters file: every parameter with an example value.",
         "Deploy a custom template › Edit parameters › Load file", "az deployment group create ... --parameters @parameters.example.json",
         "templates/azure/azure-destination-sentinel-solution/parameters.example.json, byte for byte")
    _reg("parameters/checkpoint.parameters.json", "parameters", "The template guide's Check Point parameters file: only the values that differ from the defaults.",
         "Deploy a custom template › Edit parameters › Load file", "az deployment group create ... --parameters @checkpoint.parameters.json  |  New-AzResourceGroupDeployment -TemplateParameterFile ./checkpoint.parameters.json",
         "tools/sentinel_guides/arm.py checkpoint_parameters()")
    _reg("ASim_AbstractEvent.kql", "parser",
         "The ASim_AbstractEvent workspace function: every Abstract event, wherever the rules stored it, with ASIM column names. Carries two tokens the page fills from the answers (page_fills).",
         "Microsoft Sentinel › Logs (KQL mode) › paste › Save › Save as function: ASim_AbstractEvent, Legacy category ASIM",
         'az monitor log-analytics workspace saved-search create ... --func-alias ASim_AbstractEvent --saved-query @"$DL/ASim_AbstractEvent.kql"',
         "content/content.json variables.parserQuery", page_fills=CONTENT_FILLS["ASim_AbstractEvent.kql"])
    for s, rid, title in manual.RULES:
        f = f"rule-{s}.json"
        _reg(f, "analytics-rule", f"The analytics rule {title}, as a Microsoft.SecurityInsights alertRules body. Ships with enabled false; the page sets it from the rules you turn on.",
             "No portal form takes the full body: Microsoft Sentinel › Configuration › Analytics lists it after the CLI or PowerShell step; Enable it there.",
             f'az rest --method put --url "$ARM$WS_ID/providers/Microsoft.SecurityInsights/alertRules/{rid}?api-version=2023-02-01-preview" --body @"$DL/{f}"',
             "tools/sentinel_playbook/manual_steps.py build_downloads() from content/content.json",
             **({"page_fills": CONTENT_FILLS[f]} if f in CONTENT_FILLS else {}), page_sets={"properties.enabled": f"'{s}' in options.enabledAnalyticsRules"})
    hunt = {"Abstract_DailyValueSummary": "Daily value & reduction summary", "Abstract_HighRiskIdentities": "High cumulative-risk identities",
            "Abstract_RareProduct": "Rare or newly-seen product activity", "Abstract_SourcesOnlyInAbstractTable": "Sources stored only in the Abstract table"}
    for n, title in hunt.items():
        extra = {"page_fills": CONTENT_FILLS[n + ".kql"]} if n + ".kql" in CONTENT_FILLS else {}
        _reg(f"{n}.kql", "hunting", f"The hunting query {n} ({title}): its KQL.",
             "Microsoft Sentinel › Threat management › Hunting › Queries › New query: paste the query",
             f'Read by the saved-search body {n}.savedsearch.json', "tools/sentinel_playbook/manual_steps.py build_downloads()", **extra)
        extra = {"page_fills": CONTENT_FILLS[n + ".savedsearch.json"]} if n + ".savedsearch.json" in CONTENT_FILLS else {}
        _reg(f"{n}.savedsearch.json", "hunting", f"The hunting query {n} as a saved-search body (category Hunting Queries, with its tactics tags).",
             "Not used in the portal: copy name, query and tags into New query.",
             f'az rest --method put --url "$ARM$WS_ID/savedSearches/{n}?api-version=2022-10-01" --body @"$DL/{n}.savedsearch.json"',
             "tools/sentinel_playbook/manual_steps.py build_downloads()", **extra)
    for w in ms.WORKBOOK_FILES:
        title = {"workbook-operations": "Operations", "workbook-detection-response": "Detection & Response", "workbook-cost-value": "Cost & Value",
                 "workbook-assessment": "Discovery & Assessment"}[w]
        _reg(f"{w}.json", "workbook", f"The {title} workbook (serialized data). Holds __WORKSPACE_RESOURCE_ID__, "
             "__SUBSCRIPTION_ID__ and __RESOURCE_GROUP__ (the links to the other three workbooks), which the guide's fill helper replaces.",
             "Not used in the portal: the links between the four workbooks need the names the command steps give them.",
             f'az monitor app-insights workbook create -n "$(jq -r .name {w}.meta.json)" ... --serialized-data @"$(fill {w}.json)"', "manual_files.build() (build_downloads)")
        _reg(f"{w}.meta.json", "workbook", "The workbook's resource name (a fixed ID the other three link to), display name, category and version.",
             "Not used in the portal.", f"jq -r .name,.displayName {w}.meta.json", "build_downloads()")
    _reg("data-connector.json", "data-connector",
         "The data connector tile Abstract Security, as a dataConnectorDefinitions body. Its status queries carry the lane-list token the page fills.",
         "No portal form: use the Azure CLI or PowerShell step. Microsoft Sentinel › Data connectors then lists it.",
         'az rest --method put --url "$SI/dataConnectorDefinitions/AbstractSecurityConnector?api-version=2022-09-01-preview" --body @"$DL/data-connector.json"',
         "build_downloads() from content/content.json", page_fills=CONTENT_FILLS["data-connector.json"])
    _reg("automation-tag.json", "automation-rule", "The automation rule Abstract Security - Label Abstract incidents (ships switched off).",
         "Microsoft Sentinel › Configuration › Automation › Create › Automation rule (fields from this file)",
         f'az rest --method put --url "$ARM$WS_ID/providers/Microsoft.SecurityInsights/automationRules/{manual.AUTOMATION_ID}?api-version=2023-02-01-preview" --body @"$(fill automation-tag.json)"',
         "build_downloads()")
    for n, what in [("automation-run-verdict.json", "Run ASTRO Verdict"), ("automation-tune-at-source.json", "Tune at source")]:
        _reg(n, "automation-rule", f"The automation rule that runs a playbook ({what}); installed with the playbooks' automation rules, switched off.",
             "Microsoft Sentinel › Configuration › Automation › Create › Automation rule: action Run playbook",
             f'az rest --method put --url "$SI/automationRules/<id>?api-version=2023-02-01-preview" --body @"$(fill {n})"', "build_downloads()")
    _reg("playbook-connector.json", "playbook", "The Abstract Security API custom connector Abstract-Security-API the three playbooks call: "
         "search events, ASTRO verdicts, tuning filters. API-key security on the Authorization header.",
         "No portal form loads a connector definition: use the Azure CLI or PowerShell step.",
         'az rest --method put --url "$RGP/Microsoft.Web/customApis/Abstract-Security-API?api-version=2016-06-01" --body @"$(fill playbook-connector.json)"',
         "build_downloads()")
    for p in ("Abstract-Enrich-Incident", "Abstract-Verdict", "Abstract-Tune-At-Source"):
        _reg(f"playbook-{p}.connection.json", "playbook", f"The Microsoft Sentinel API connection azuresentinel-{p} the playbook {p} signs in through (managed identity).",
             "No portal form loads it: use the Azure CLI or PowerShell step.",
             f'az rest --method put --url "$RGP/Microsoft.Web/connections/azuresentinel-{p}?api-version=2016-06-01" --body @"$(fill playbook-{p}.connection.json)"', "build_downloads()")
        _reg(f"playbook-{p}.workflow.json", "playbook", f"The Logic App {p}: its workflow definition, system-assigned identity and Abstract API parameters.",
             "No portal form loads a full Logic App definition: use the Azure CLI or PowerShell step.",
             f'az rest --method put --url "$RGP/Microsoft.Logic/workflows/{p}?api-version=2017-07-01" --body @"$(fill playbook-{p}.workflow.json)"', "build_downloads()")
    _reg("abstract-lake-table.json", "lake", "The data-lake table body (Auxiliary plan, 365 days total retention), with __LAKE_TABLE__ for its name.",
         "Log Analytics workspace › Tables › Create › New custom log (DCR-based): Table plan Auxiliary",
         'az rest --method put --url "$ARM$WS_ID/tables/$LAKE_TABLE?api-version=2025-07-01" --body @"$(fill abstract-lake-table.json)"', "build_downloads()")
    _reg("abstract-lake.transform.kql", "lake",
         f"The lake dataflow's transformation for the walkthrough's default lake answer (categories {default_lake_categories()}): the events of those categories into the lake table. The assembled main rule carries the one for your answers.",
         "Inside the main rule (assembled); not loaded on its own.", "Inside the main rule (assembled); not loaded on its own.",
         "tools/sentinel-solution/lanes/scripts/dcr_model.py main_rule (checked against the compiled template)")
    _reg("rules/dcr-shell.template.json", "rule-template",
         "The Data Collection Rule as a one-resource ARM template with an empty dataFlows array: the page puts the assembled dataflows of one rule in it and names the copy <rule>.template.json.",
         dep, 'az deployment group create -g "$RG" -n "<rule>" --template-file "<rule>.template.json" --parameters workspaceName="$WS" dataCollectionEndpointName="$DCE" dataCollectionRuleName="<rule>"',
         "tools/sentinel_walkthrough/model.py dcr_template() (same shape as manual_files.checkpoint_template)")
    _reg("rules/abstract-dcr.default.template.json", "rule-template",
         "The main rule for the walkthrough's default answers (no vendor lanes, ASIM and lake off): the catch-all into AbstractEventLogs_CL only.",
         dep, 'az deployment group create ... --template-file rules/abstract-dcr.default.template.json', "dcr_model.rules() for the default answers")
    _reg("abstract-dcr.template.json", "rule-template",
         "The main rule for your answers, assembled by the page from assembly (catch-all, ASIM routes, lake and the lanes on the main rule) into rules/dcr-shell.template.json.",
         dep, 'az deployment group create -g "$RG" -n abstract-dcr --template-file "$DL/abstract-dcr.template.json" --parameters workspaceName="$WS" dataCollectionEndpointName="$DCE" dataCollectionRuleName=abstract-dcr',
         "assembled by the page; reference: model.assemble_rules()", assembled=True)
    _reg(FAMILY_FILE, "rule-template",
         "One file per lane-family rule your answers create, rules/family/abstract-dcr-<family>.template.json, assembled by the page from the lanes of that family. Keep these files alone in rules/family/: the deploy loop reads every file there.",
         dep, 'az deployment group create -g "$RG" -n abstract-dcr-<family> --template-file "$DL/rules/family/abstract-dcr-<family>.template.json" ...',
         "assembled by the page; reference: model.assemble_rules()", assembled=True)
    _reg("abstract.parameters.json", "parameters", "The parameters file for your answers, assembled by the page from param_map.",
         "Deploy a custom template › Edit parameters › Load file", "az deployment group create ... --parameters @abstract.parameters.json  |  New-AzResourceGroupDeployment -TemplateParameterFile ./abstract.parameters.json",
         "assembled by the page; reference: model.params_file()", assembled=True)
    for r in lane_rows():
        o = r["option"]
        _reg(f"lanes/{o}.dataflow.json", "lane-dataflow",
             f"The {r['label']} lane ({o}): the dataflows of every rule the template builds for Check Point plus this option, which rules change, the tables to create, and laneDataFlows (the option on its own, as the catalog has it).",
             "Deploy a custom template: copy abstract-dcr-checkpoint.template.json and replace its dataFlows with a rule's dataFlows from this file (the step-by-step guide's Every vendor recipe)",
             "The step-by-step guide's Every vendor block reads it with jq", "tools/sentinel_guides/lanes.py lane_file() through tools/templates/armeval.py",
             applies_when={"sources": [o]})
    for option, tables in table_options().items():
        for t in tables:
            n = t["name"]
            _reg(f"tables/{n}.columns.txt", "table-definition", f"The {n} columns as name=type pairs, for az ... table create --columns.",
                 "Not used in the portal.", f'az monitor log-analytics workspace table create -g "$RG" --workspace-name "$WS" -n {n} --plan Analytics --columns $(cat "$DL/tables/{n}.columns.txt")',
                 "the lane catalog's table definition (content/native-*.json)", applies_when={"sources": [option]})
            _reg(f"tables/{n}.json", "table-definition", f"The {n} table body (plan Analytics, the columns Microsoft's connector uses).",
                 "Not used in the portal.", "PowerShell: New-AzOperationalInsightsTable -Column, read from properties.schema.columns",
                 "the lane catalog's table definition", applies_when={"sources": [option]})
            _reg(f"tables/{n}.template.json", "table-definition", f"A one-resource ARM template that creates {n} on the Analytics plan.",
                 dep, f'az deployment group create -g "$RG" --template-file "$DL/tables/{n}.template.json" --parameters workspaceName="$WS"',
                 "tools/sentinel_walkthrough/model.py table_template()", applies_when={"sources": [option]})
    for r in dcr_model.load()[2]:
        _reg(f"asim/{r['name']}.transform.kql", "asim-route",
             f"The ASIM route for {r['name']}: Abstract events of that schema into {r['table']}, before the template splices in the vendor-lane exclusion.",
             "Inside the main rule (assembled); not loaded on its own.", "Inside the main rule (assembled); not loaded on its own.",
             "templates/azure/_modules/sentinel/sentinel-asim-routes.generated.json",
             applies_when=asim_cond(r["name"]))
    for fam in dcr_model.family_order(dcr_model.load()[0]):
        _reg(f"rules/abstract-dcr-{fam}.all-lanes.template.json", "rule-template",
             f"The {fam} family rule with every lane of the family on, as a one-resource ARM template. The page assembles the rule for the lanes you chose.",
             dep, f"az deployment group create ... --template-file rules/abstract-dcr-{fam}.all-lanes.template.json --parameters dataCollectionRuleName=abstract-dcr-{fam}",
             "dcr_model.lane_flows() for the family's lanes")


# =====================================================================================================================
# Questions
# =====================================================================================================================
def _q(qid, label, kind, default, what, detail, parameters=(), choices=None, shown_when=None, default_source="template default"):
    q = {"id": qid, "label": label, "type": kind, "default": default, "default_source": default_source, "what": what,
         "detail": detail, "parameters": list(parameters)}
    if choices is not None:
        q["choices"] = choices
    if shown_when is not None:
        q["shown_when"] = shown_when
    return q


def _choice(value, label, what, detail=""):
    return {"value": value, "label": label, "what": what, **({"detail": detail} if detail else {})}


@lru_cache(maxsize=1)
def questions() -> list[dict]:
    t = _template()["parameters"]
    method_choices = [
        _choice("template-portal", "Deploy to Azure form", "The portal form opens with the template; you answer its tabs.",
                "The button in the template guide (docs/public/sentinel-arm, step 5a). Needs no command line."),
        _choice("template-cli", "Template with the Azure CLI", "az deployment group create with the template and a parameters file.",
                "The template guide's steps 4 and 5c."),
        _choice("template-powershell", "Template with Azure PowerShell", "New-AzResourceGroupDeployment with the template and a parameters file.",
                "The template guide's steps 4 and 5d."),
        _choice("bicep", "Bicep source", "Deploy main.bicep from a clone of the repository.", "The template guide's step 5e."),
        _choice("manual-portal", "By hand in the Azure portal", "Every resource created by hand in the portal.", "The step-by-step guide's Portal tabs."),
        _choice("manual-cli", "By hand with the Azure CLI", "Every resource created with az commands.", "The step-by-step guide's Azure CLI tabs."),
        _choice("manual-powershell", "By hand with Azure PowerShell", "Every resource created with Az cmdlets.", "The step-by-step guide's PowerShell tabs."),
    ]
    src_choices = []
    for r in lane_rows():
        sol = families.DISPLAY_NAMES.get(r["option"]) or r["solution"]
        detail = (f"Writes {', '.join(r['tables'])}. Lane family {r['family']}" + (" (always on its own family rule)" if r["familyOnly"] else "") + ". "
                  + (f"Microsoft Content hub solution: {sol}. " if sol else "No Microsoft Content hub solution: Microsoft's built-in ASIM parsers read this table. ")
                  + (f"Opt-in: {r['optIn']} " if r["optIn"] else "")
                  + ("Its dataflow rebuilds each row from the event's original record, so Store Raw Events must be On for its sources in Abstract." if reads_raw(r["option"]) else ""))
        src_choices.append({**_choice(r["option"], r["label"], f"Writes {', '.join(r['tables'])} so Microsoft's content for it works.", detail.strip()),
                            "tables": r["tables"], "family": r["family"], "family_only": r["familyOnly"], "lanes": r["lanes"],
                            "new_tables": [x["name"] for x in r["newTables"]], "solution": sol or None,
                            "store_raw_events": reads_raw(r["option"]), "catalog_default": r["default"], "opt_in": r["optIn"] or None})
    src_choices.append({**_choice(CATCH_ALL, "Anything else (AbstractEventLogs_CL)",
                                  "Every event no vendor lane takes lands in AbstractEventLogs_CL, the catch-all. Always on.",
                                  _manual()["table"]["why"]),
                        "tables": ["AbstractEventLogs_CL"], "family": "main", "family_only": False, "lanes": [], "new_tables": [],
                        "solution": None, "store_raw_events": False, "required": True})
    form = _form()
    lake_cats = [_choice(c, c, txt) for c, txt in families._forms().LAKE_CATEGORIES]
    rules = [_choice(s, title, f"Turn on {title}.") for s, _, title in manual.RULES]
    content_items = [
        ("connector", "deployDataConnectors", "Data connector tile"), ("parsers", "deployParsers", "ASim_AbstractEvent parser"),
        ("analytics-rules", "deployAnalyticsRules", "Analytics rules (6)"), ("hunting", "deployHuntingQueries", "Hunting queries (4)"),
        ("workbook", "deployWorkbooks", "Workbook: Abstract Security for Microsoft Sentinel"),
        ("automation-rule", "deployAutomationRules", "Automation rule: label Abstract incidents")]
    families_ = [f for f in families.ORDER if f != "main"]
    fam_text = lanes.family_text()
    qs = [
        _q("method", "How do you want to set it up?", "single", "template-portal",
           "The template deploys everything in one go; by hand you create each resource yourself.",
           "Both guides build the same resources. The template routes use azuredeploy.json (built from main.bicep); the by-hand routes "
           "follow the step-by-step guide.", choices=method_choices, default_source="walkthrough choice: the form needs no command line"),
        _q("sources", "Which sources or vendors will Abstract send?", "multi", [CATCH_ALL],
           "Pick the vendors whose Microsoft tables you want filled. Everything else goes to AbstractEventLogs_CL.",
           _desc("nativeVendors"), ["nativeVendors", "laneFamilies"], choices=src_choices,
           default_source="template default (nativeVendors empty); the catch-all is always on"),
        _q("workspace", "Log Analytics workspace", "single", "new", _first_sentence(_desc("createWorkspace")), _desc("createWorkspace"),
           ["createWorkspace", "workspaceName"], choices=[_choice("new", "Create new", "A new workspace with Microsoft Sentinel on."),
                                                           _choice("existing", "Use existing", "A workspace that already runs Microsoft Sentinel in this resource group.")]),
        _q("tablePlan", "Plan of AbstractEventLogs_CL (ingestion mode)", "single", t["customTablePlan"]["defaultValue"],
           _first_sentence(_desc("customTablePlan")), _desc("customTablePlan"), ["customTablePlan"],
           choices=[_choice(v, v, "See ingestion_modes.") for v in t["customTablePlan"]["allowedValues"]]),
        _q("storeOnce", "Store each event once", "bool", True, _first_sentence(_desc("excludeAsimFromAbstractTable")),
           _desc("excludeAsimFromAbstractTable"), ["excludeAsimFromAbstractTable"],
           default_source="both guides set it on (tools/sentinel_guides/arm.py CHECKPOINT); the template default is false"),
        _q("asim", "Write Microsoft's ASIM tables", "bool", False, _first_sentence(_desc("enableAsim")), _desc("enableAsim"), ["enableAsim"]),
        _q("asimSchemas", "ASIM schemas", "multi", ["*"], _first_sentence(_desc("asimSchemas")), _desc("asimSchemas"), ["asimSchemas"],
           choices=[_choice("*", "All eight", "Every schema below.")] + [_choice(r["name"], r["name"], f"Into {r['table']}.") for r in dcr_model.load()[2]],
           shown_when={"options.asim": [True]}),
        _q("excludeNativeVendorsFromAsim", "Store each vendor event once", "bool", True,
           _first_sentence(_desc("excludeNativeVendorsFromAsim")), _desc("excludeNativeVendorsFromAsim"), ["excludeNativeVendorsFromAsim"]),
        _q("lake", "Send chosen categories to a data-lake table", "bool", False, _first_sentence(_desc("lakeTableName")),
           _desc("lakeTableName"), ["lakeTableName"], default_source="template default (lakeTableName empty)"),
        _q("lakeCategories", "Event categories for the lake", "multi", ["network"], _first_sentence(_desc("lakeCategories")),
           _desc("lakeCategories"), ["lakeCategories"], choices=lake_cats, shown_when={"options.lake": [True]},
           default_source="the form's LAKE_CATEGORIES list names network as the usual lake candidate"),
        _q("laneFamilies", "Family rules", "multi", [], _first_sentence(_desc("laneFamilies")), _desc("laneFamilies"),
           ["laneFamilies"], choices=[_choice(f, f, fam_text[f]) for f in families_], shown_when={"sources": list(lanes.order_text().split(", "))}),
        _q("matchLaneKey", "Route by the name Abstract stamps (ext.abstract_lane)", "bool", False, _first_sentence(_desc("matchLaneKey")), _desc("matchLaneKey"),
           ["matchLaneKey"], shown_when={"sources": list(lanes.order_text().split(", "))}),
        _q("oktaDomain", "Okta domain", "text", "", _first_sentence(_desc("oktaDomain")), _desc("oktaDomain"), ["oktaDomain"],
           shown_when={"sources": ["okta"]}),
        _q("content", "Abstract content to install", "multi", [c for c, p, _ in content_items if t[p]["defaultValue"]],
           _first_sentence(_desc("deployContent")), _desc("deployContent"), [p for _, p, _ in content_items],
           choices=[_choice(c, lab, _first_sentence(_desc(p)), _desc(p)) for c, p, lab in content_items]),
        _q("enabledAnalyticsRules", "Analytics rules to turn on", "multi", list(t["enabledAnalyticsRules"]["defaultValue"]),
           _first_sentence(_desc("enabledAnalyticsRules")), _desc("enabledAnalyticsRules"), ["enabledAnalyticsRules"], choices=rules,
           shown_when={"options.content": ["analytics-rules"]}),
        _q("enableAutomationRules", "Turn the automation rules on", "bool", t["enableAutomationRules"]["defaultValue"],
           _first_sentence(_desc("enableAutomationRules")), _desc("enableAutomationRules"), ["enableAutomationRules"],
           shown_when={"options.content": ["automation-rule"]}),
        _q("playbooks", "Install the playbooks", "bool", False, _first_sentence(_desc("deployPlaybooks")), _desc("deployPlaybooks"),
           ["deployPlaybooks"], default_source="the template guide leaves them out of a first deployment (arm.py CHECKPOINT deployPlaybooks false); the template default is true"),
        _q("keyVaultMode", "Where the Abstract API key is kept", "single", t["keyVaultMode"]["defaultValue"], _first_sentence(_desc("keyVaultMode")),
           _desc("keyVaultMode"), ["keyVaultMode"],
           choices=[dict(_choice(v, v, "See detail."), **({"shown_when": {"method": ["template-portal"] + MANUAL},
                                                           "why_hidden": "A parameters file must not hold the key (abstractApiKey is a secure parameter), so the file-based template routes use None or Existing."}
                                                          if v == "Create" else {}))
                    for v in t["keyVaultMode"]["allowedValues"]],
           shown_when={"options.playbooks": [True]}),
        # The three template opt-ins: with one on, the template does a step the reader would otherwise do.
        _q("appMode", "Who registers the Abstract app", "single", t["appMode"]["defaultValue"], _first_sentence(_desc("appMode")), _desc("appMode"),
           ["appMode", "appManagedIdentityResourceId", "appDisplayName", "appKeyVaultMode", "appKeyVaultName", "appSecretName"],
           choices=[_choice("Existing", "I register it (or Abstract gave me one)", "You pass the app's service principal Object ID."),
                    _choice("CreateWithScript", "The template registers it", "A deployment script registers the app and stores its secret in Key Vault.")],
           shown_when=IS_TEMPLATE),
        _q("installContentHub", "Let the template install the Content hub solutions", "bool", t["installContentHubSolutions"]["defaultValue"],
           _first_sentence(_desc("installContentHubSolutions")), _desc("installContentHubSolutions"), ["installContentHubSolutions"],
           shown_when=IS_TEMPLATE),
        _q("createDestination", "Let the template create the Abstract destinations", "bool", t["createAbstractDestination"]["defaultValue"],
           _first_sentence(_desc("createAbstractDestination")), _desc("createAbstractDestination"),
           ["createAbstractDestination", "abstractDestinationName", "abstractDestinationActive", "abstractIntegrationId",
            "abstractClientId", "abstractClientSecret", "abstractClientSecretUri", "abstractVendorAccountId"],
           shown_when=IS_TEMPLATE),
    ]
    for q in qs:
        q["form"] = sorted({f for p in q["parameters"] if p in form for f in form[p].form})
    return qs


def question_by_id(qid: str) -> dict:
    return next(q for q in questions() if q["id"] == qid)


def default_answers() -> dict:
    qs = questions()
    return {"method": qs[0]["default"], "sources": list(qs[1]["default"]),
            "options": {q["id"]: copy.deepcopy(q["default"]) for q in qs[2:]}}


# =====================================================================================================================
# Answers -> template parameters (declared in walkthrough.json param_map; params_for executes the declaration)
# =====================================================================================================================
CONTENT_PARAMS = {"connector": "deployDataConnectors", "parsers": "deployParsers", "analytics-rules": "deployAnalyticsRules",
                  "hunting": "deployHuntingQueries", "workbook": "deployWorkbooks",
                  "automation-rule": "deployAutomationRules"}


def param_map() -> list[dict]:
    """How each template parameter follows from the answers. op: copy (the answer as it is), eq (answer == value),
    has (value in the answer list), lake_table (LAKE_TABLE when options.lake, else ''), if_lake (the answer when
    options.lake, else []), sources (sources minus anything-else), families (options.laneFamilies plus the family of each
    chosen family-only source, in family order)."""
    m = [
        {"parameter": "createWorkspace", "op": "eq", "from": "options.workspace", "value": "new"},
        {"parameter": "customTablePlan", "op": "copy", "from": "options.tablePlan"},
        {"parameter": "excludeAsimFromAbstractTable", "op": "copy", "from": "options.storeOnce"},
        {"parameter": "enableAsim", "op": "copy", "from": "options.asim"},
        {"parameter": "asimSchemas", "op": "copy", "from": "options.asimSchemas"},
        {"parameter": "excludeNativeVendorsFromAsim", "op": "copy", "from": "options.excludeNativeVendorsFromAsim"},
        {"parameter": "lakeTableName", "op": "lake_table", "from": "options.lake", "value": LAKE_TABLE},
        {"parameter": "lakeCategories", "op": "if_lake", "from": "options.lakeCategories"},
        {"parameter": "nativeVendors", "op": "sources", "from": "sources"},
        {"parameter": "laneFamilies", "op": "families", "from": "options.laneFamilies",
         "family_only": family_only_options(), "family_order": [f for f in families.ORDER if f != "main"]},
        {"parameter": "matchLaneKey", "op": "copy", "from": "options.matchLaneKey"},
        {"parameter": "oktaDomain", "op": "copy", "from": "options.oktaDomain"},
        *[{"parameter": p, "op": "has", "from": "options.content", "value": c} for c, p in CONTENT_PARAMS.items()],
        {"parameter": "enabledAnalyticsRules", "op": "copy", "from": "options.enabledAnalyticsRules"},
        {"parameter": "enableAutomationRules", "op": "copy", "from": "options.enableAutomationRules"},
        {"parameter": "deployPlaybooks", "op": "copy", "from": "options.playbooks"},
        {"parameter": "keyVaultMode", "op": "copy", "from": "options.keyVaultMode"},
        {"parameter": "appMode", "op": "copy", "from": "options.appMode"},
        {"parameter": "installContentHubSolutions", "op": "copy", "from": "options.installContentHub"},
        {"parameter": "createAbstractDestination", "op": "copy", "from": "options.createDestination"},
    ]
    form = _form()
    for e in m:
        f = form[e["parameter"]]
        e["form"] = f.form
        e["form_shown_when"] = f.shown_when
        e["form_advanced_only"] = f.advanced
        e["default"] = _template()["parameters"][e["parameter"]].get("defaultValue")
    return m


def _get(answers: dict, path: str):
    cur = answers
    for part in path.split("."):
        cur = cur.get(part) if isinstance(cur, dict) else None
    return cur


def params_for(answers: dict, pmap: list[dict] | None = None) -> dict:
    """Every mapped template parameter's value for these answers (reference implementation of param_map)."""
    out = {}
    for e in pmap or param_map():
        v = _get(answers, e["from"])
        op = e["op"]
        if op == "copy":
            out[e["parameter"]] = copy.deepcopy(v)
        elif op == "eq":
            out[e["parameter"]] = v == e["value"]
        elif op == "has":
            out[e["parameter"]] = e["value"] in (v or [])
        elif op == "lake_table":
            out[e["parameter"]] = e["value"] if v else ""
        elif op == "if_lake":
            out[e["parameter"]] = list(v or []) if _get(answers, "options.lake") else []
        elif op == "sources":
            out[e["parameter"]] = [s for s in v if s != CATCH_ALL]
        elif op == "families":
            forced = {e["family_only"][s] for s in answers["sources"] if s in e["family_only"]}
            want = set(v or []) | forced
            out[e["parameter"]] = [f for f in e["family_order"] if f in want]
        else:
            raise ValueError(op)
    return out


def params_file(answers: dict) -> dict:
    """The parameters file for these answers: only what differs from the template default, plus the two values the
    reader must type (workspaceName, principalId) as placeholders. No secure parameter is ever written."""
    p = {k: v for k, v in params_for(answers).items() if v != _template()["parameters"][k].get("defaultValue")}
    p["workspaceName"] = "<your-sentinel-workspace>" if answers["options"]["workspace"] == "existing" else ""
    p["principalId"] = arm.APP
    if not p["workspaceName"]:
        del p["workspaceName"]
    if answers["options"].get("appMode") == "CreateWithScript":   # the script's app gets the role; principalId is ignored
        del p["principalId"]
        p["appManagedIdentityResourceId"] = APP_IDENTITY
    if answers["options"].get("createDestination"):               # the key itself is typed at deploy time, never in the file
        p["abstractVendorAccountId"] = VENDOR_ACCOUNT
        if answers["options"].get("appMode") != "CreateWithScript":   # an app you registered: the template needs its client ID
            p["abstractClientId"] = APP_CLIENT
    return {"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#",
            "contentVersion": "1.0.0.0", "parameters": {k: {"value": v} for k, v in p.items()}}


# =====================================================================================================================
# Rule assembly
# =====================================================================================================================
@lru_cache(maxsize=1)
def assembly() -> dict:
    catalog_, order, routes, schema = dcr_model.load()
    keep = ("name", "option", "family", "familyOnly", "outputStream", "selectKql", "transformKql")
    return {
        "what": "Everything the page needs to build each Data Collection Rule for the answers, the way main.bicep builds it. "
                "Combining is not plain concatenation: see rule.",
        "rule": [
            "Turn the answers into template parameters with param_map.",
            "Enabled lanes: the lanes (in order) whose option is in nativeVendors. A lane whose family is in laneFamilies runs on "
            "abstract-dcr-<family>; every other lane runs on the main rule.",
            "Each lane on a rule after the first: replace the line '| where <its selectKql>\\n' in its transformKql with "
            "'| where (<its selectKql>) and not((<earlier selectKql>) or ...)\\n', listing every earlier lane of the same rule. "
            "With matchLaneKey the line becomes \"| where tostring(ext.abstract_lane) == '<lane>' or (not(tostring(ext.abstract_lane) in "
            "('<lane>', ...)) and <the condition above, or (<selectKql>) for the first lane>)\\n\". Then replace 'DomainName = \"\"' with "
            "'DomainName = \"<oktaDomain>\"'.",
            "Main rule, in this order: the catch-all into Custom-AbstractEventLogs_CL; one dataflow per enabled ASIM route; the "
            "lake dataflow when lakeTableName and lakeCategories are set; then the main rule's lanes.",
            "native = the main-rule lanes' selectKql, each in parentheses, joined with ' or ' (prefixed with the lane-key test "
            "when matchLaneKey), only when excludeNativeVendorsFromAsim is on and the main rule has lanes. An ASIM route then starts "
            "'source\\n| where not(<native>)\\n' followed by its transformKql minus its first line.",
            "The catch-all is schema.transformKql unless store-once with an ASIM route, the lake, or store-once with native is on. "
            "Then it is 'source', '| extend _lane = (<native>)' (when native), each enabled route's selectionKql, the lake lines, "
            "'| where not(<drops>)', '| project-away <temporary columns>', then schema.transformKql minus its first line. "
            "drops joins, with ' or ', the routes' selectedFlag test (store-once with routes), _lake (lake), _lane (store-once with native).",
            "Each family rule holds only its lanes (no catch-all), spliced as above. Rule names: dataCollectionRuleName "
            "(abstract-dcr) and abstract-dcr-<family>, families in family_order.",
            "Every dataflow gets streams [Custom-AbstractEventLogs_CL] and destinations [abstractSentinelWorkspace], and the rule "
            "goes into rules/dcr-shell.template.json's resources[0].properties.dataFlows.",
            "Refuse a rule over the limits: more than 20 dataflows, or a transformKql over 15,360 characters.",
        ],
        "reference": "tools/sentinel_walkthrough/model.py assemble_rules(), which runs tools/sentinel-solution/lanes/scripts/dcr_model.py "
                     "rules() on the parts below; tests compare it with tools/templates/armeval.py over `az bicep build` of main.bicep.",
        "limits": {"dataflows_per_rule": dcr_model.FLOWS, "transform_chars": dcr_model.LIMIT, "okta_domain_max": dcr_model.OKTA_DOMAIN_MAX},
        "lane_key": dcr_model.LANE_KEY,
        "family_order": dcr_model.family_order(catalog_),
        "order": order,
        "catalog": [{k: l[k] for k in keep if k in l} for l in catalog_],
        "routes": [{k: r[k] for k in ("name", "outputStream", "table", "transformKql", "selectionKql", "selectedFlag", "tempColumns")} for r in routes],
        "schema": {"transformKql": schema["transformKql"]},
        "stream": STREAM, "destination": DESTINATION, "shell_file": "rules/dcr-shell.template.json",
    }


def assemble_rules(params: dict, parts: dict | None = None) -> dict[str, list[dict]]:
    """{rule name: dataflows} for template parameters, from the assembly parts (walkthrough.json's, or this build's)."""
    a = parts or assembly()
    return dcr_model.rules(params, a["catalog"], a["order"], a["routes"], a["schema"])


def full_flows(flows: list[dict]) -> list[dict]:
    return [{"streams": [STREAM], "destinations": [DESTINATION], "transformKql": f["transformKql"], "outputStream": f["outputStream"]} for f in flows]


def rule_problems(rules: dict[str, list[dict]]) -> list[str]:
    out = []
    for name, flows in rules.items():
        if len(flows) > dcr_model.FLOWS:
            out.append(f"{name}: {len(flows)} dataflows, Azure allows {dcr_model.FLOWS}")
        out += [f"{name}: {f['outputStream']} is {len(f['transformKql'])} characters, Azure allows {dcr_model.LIMIT}"
                for f in flows if len(f["transformKql"]) > dcr_model.LIMIT]
    return out


# =====================================================================================================================
# Content tokens
# =====================================================================================================================
def content_values(params: dict, parts: dict | None = None) -> dict:
    """parserNativeVendors, enabledNativeVendors and parserReadsAsim, computed as main.bicep computes them."""
    a = parts or assembly()
    chosen = params.get("nativeVendors", [])
    by = {}
    for l in a["catalog"]:
        by.setdefault(l["name"], []).append(l)
    enabled = [l for n in a["order"] for l in by.get(n, []) if l.get("option", l["name"]) in chosen]
    fams = params.get("laneFamilies", [])
    main = [l for l in enabled if l.get("family", "main") not in fams]
    fam = [l for l in enabled if l.get("family", "main") in fams]
    schemas = params.get("asimSchemas", ["*"])
    asim_count = len([r for r in a["routes"] if "*" in schemas or r["name"] in schemas]) if params.get("enableAsim") else 0
    once = params.get("excludeAsimFromAbstractTable", False)
    parser = ([l["name"] for l in main] if once and params.get("excludeNativeVendorsFromAsim", True) else [])
    parser += [l["name"] for l in fam if l["name"] not in parser]
    return {"parserNativeVendors": parser, "enabledNativeVendors": [l["name"] for l in enabled],
            "parserReadsAsim": bool(params.get("enableAsim")) and once and asim_count > 0}


def fill_text(fid: str, text: str, values: dict, enabled_rules: list[str] | None = None) -> str:
    """A content file with its page_fills tokens replaced (and, for a rule file, enabled set). JSON files are filled on
    the parsed value, so the list's quotes are escaped as JSON requires."""
    fills = CONTENT_FILLS.get(fid, {})

    def rep(s: str) -> str:
        for token, src in fills.items():
            v = values[src]
            s = s.replace(token, ("true" if v else "false") if isinstance(v, bool) else json.dumps(v, separators=(",", ":")))
        return s
    if not fid.endswith(".json"):
        return rep(text)

    def walk(o):
        if isinstance(o, str):
            return rep(o)
        if isinstance(o, list):
            return [walk(x) for x in o]
        if isinstance(o, dict):
            return {k: walk(v) for k, v in o.items()}
        return o
    obj = walk(json.loads(text))
    if fid in RULE_ENABLE and enabled_rules is not None:
        obj["properties"]["enabled"] = RULE_ENABLE[fid] in enabled_rules
    return json.dumps(obj, indent=2)


# =====================================================================================================================
# Conditions
# =====================================================================================================================
def applies(cond, answers: dict) -> bool:
    """Evaluate a condition (format in README.md). Mirrors applies.js."""
    if cond is True or cond is None:
        return True
    if cond is False:
        return False
    if not isinstance(cond, dict) or len(cond) != 1:
        raise ValueError(f"bad condition {cond!r}")
    (k, v), = cond.items()
    if k == "all":
        return all(applies(c, answers) for c in v)
    if k == "any":
        return any(applies(c, answers) for c in v)
    if k == "not":
        return not applies(v, answers)
    if k == "nonempty":
        x = _get(answers, v)
        return bool(x)
    x = _get(answers, k)
    if isinstance(x, list):
        return any(i in v for i in x)
    return x in v


M = lambda *ms_: {"method": list(ms_)}  # noqa: E731
IS_MANUAL = M(*MANUAL)
IS_TEMPLATE = M(*TEMPLATED)
FILE_METHODS = ["template-cli", "template-powershell", "bicep"]


def needs_family_rule():
    return {"any": [{"sources": sorted(family_only_options())}, {"nonempty": "options.laneFamilies"}]}


def has_content(item: str):
    return {"options.content": [item]}


# =====================================================================================================================
# Steps
# =====================================================================================================================
def _dl(fid: str, why: str = "", applies_when=None) -> dict:
    d = {"file": fid}
    if why:
        d["note"] = why
    if applies_when is not None:
        d["applies_when"] = applies_when
    return d


def _shot(folder: str, name: str) -> dict:
    return {"path": f"{folder}/shots/{name}"}


def _first_shot(h: str, folder: str):
    s = _shots(h, folder)
    return s[0] if s else None


def steps() -> list[dict]:
    S: list[dict] = []
    m = _manual()
    arm_h = _arm_html()
    mirror = _arm_proof().get("mirror_note", "")

    def add(**kw):
        kw.setdefault("needs", [])
        kw.setdefault("downloads", [])
        kw.setdefault("advanced", "")
        kw.setdefault("sets", [])
        kw.setdefault("screenshots", [])
        kw["screenshot"] = kw["screenshots"][0] if kw["screenshots"] else None
        S.append(kw)

    # ------------------------------------------------------------------------------------------------- Prepare
    before = manual_trio("before")
    add(id="before", title="Before you start", phase="Prepare", applies_when=True,
        why="Sign in with the rights the setup needs, and start each command session from the same settings.",
        do={**before,
            "template-portal": before["manual-portal"],
            "template-cli": dict(before["manual-cli"], note="The settings block of the step-by-step guide; the app step below reads $APP_NAME and $KV from it."),
            "bicep": dict(before["manual-cli"], note="The settings block of the step-by-step guide; the app step below reads $APP_NAME and $KV from it."),
            "template-powershell": dict(before["manual-powershell"], note="The settings block of the step-by-step guide; the app step below reads $AppName and $Kv from it."),
            **{k: new_variant("portal", clicks=[
                "Open the Azure portal and select <b>Cloud Shell</b> in the top bar. Choose <b>" + ("Bash" if k == "menu-cli" else "PowerShell") + "</b>.",
                "Cloud Shell is signed in as you. On your own machine instead, sign in before you start with " + ("<code>az login</code>" if k == "menu-cli" else "<code>Connect-AzAccount</code>") + ".",
                "Check you hold Owner, or Contributor and User Access Administrator, on the resource group: section <b>1</b>, Setup checks, checks it for you."],
                source=CLI_SOURCE + ", section 1 Setup checks", done="Cloud Shell is open and signed in.",
                why_new="Written for the installer abstract-sentinel.") for k in MENU}},
        advanced=m["before"]["intro"])

    sec_rows = "".join(f"<li><b>{k}</b> {html.escape(t) + ': ' if t else ''}{html.escape(w)}.</li>" for k, t, w in CLI_SECTIONS)
    add(id="menu-get", title="Start abstract-sentinel", phase="Prepare", applies_when=M(*MENU), needs=["before"],
        why="One command installs abstract-sentinel for you and opens its main menu. "
            "The same tool runs from PowerShell 7 and from Bash; the Bash start installs PowerShell 7 for you when it is missing.",
        do={k: {"kind": "cli" if k == "menu-cli" else "powershell", "shell": "bash" if k == "menu-cli" else "pwsh", "code": MENU_LAUNCH[k],
                "provenance": NOT_RUN, "verified": False, "source": "tools/sentinel-solution/cli/build_cli.py (the two starts) and " + CLI_SOURCE,
                "why_unverified": "Run end to end with the installer in a test subscription, not from this page.",
                "done_when": "the Abstract Security banner shows, and under it the main menu, from 1. Setup checks to U. Update this tool."} for k in MENU},
        screenshots=[{"path": W_SHOT + "installer-start.webp", "caption": "After the one-line start: the Abstract Security banner, the account, subscription and workspace in use, and the main menu."}],
        advanced=("<p>What each line of the menu holds:</p><ul>" + sec_rows + "</ul>"
                  "<p>Every menu choice is also a command, for a pipeline or a second run: <code>abstract-sentinel help</code> lists them. Options: "
                  "<code>--what-if</code> previews and stops before any change; <code>--non-interactive</code> never asks (a change without "
                  "<code>--yes</code> stops); <code>--no-color</code>; <code>--no-update-check</code>; <code>--engine az</code> uses Az PowerShell "
                  "instead of the Azure CLI, with the same template files.</p>"
                  "<p>Once installed, start it again any time with <code>abstract-sentinel</code>, from Bash or PowerShell.</p>"))

    menu_settings = [
        "Press <b>S</b>. Settings lists every choice on its own line, with its current value.",
        "Pick <b>Subscription</b>, then <b>Resource group</b>, <b>Region</b> and <b>Workspace</b>. Each opens a list of what you have in Azure, with <b>Create new</b>.",
        "Pick <b>Vendor tables</b> and tick the vendors Abstract will send. A vendor that needs its own rule ticks its family for you.",
        "Leave <b>Fallback table</b> at <b>When no other table takes the event (recommended)</b>, so each event is stored once.",
        "Pick <b>Key Vault</b> and choose or name the vault that will hold the app's client secret and your Abstract API key.",
        "Pick <b>Abstract account</b> and enter your Abstract vendor account ID and a name for the destination.",
        "Press <b>W</b> to save. The file is <code>./abstract-sentinel.settings.json</code>. It holds your choices and names, never a secret."]
    add(id="menu-settings", title="Choose your settings and save them", phase="Prepare", applies_when=M(*MENU), needs=["menu-get"],
        why="The settings file holds every choice the deployment needs, so a later run, or a command in a pipeline, deploys the same thing.",
        do={k: new_variant("portal", clicks=menu_settings, source=CLI_SOURCE + " (Settings: answer, save, export and import ARM parameters)",
                           done="the tool prints Saved, with the name of the settings file.", why_new="Written for the installer abstract-sentinel.") for k in MENU},
        screenshots=[{"path": W_SHOT + "installer-settings.webp", "caption": "Settings: one line for each choice, with its current value. S opens it from any screen, and W saves it."}],
        advanced="<p>The choices are the same as the Deploy to Azure form's, with the same defaults. The settings file is plain JSON: keep it with your "
                 "change records, or check it in next to your other deployment files. Pass it to any command with <code>--settings ./abstract-sentinel.settings.json</code>.</p>"
                 "<p><b>X</b> in Settings exports the same choices as an ARM parameters file and <b>I</b> imports one, so the form, the template and the installer stay in step. "
                 "From a command: <code>abstract-sentinel settings export-arm --out abstract-sentinel.parameters.json</code>.</p>")

    s2 = arm_h["s2"]
    add(id="get-template", title="Get the template", phase="Prepare", applies_when=M(*FILE_METHODS),
        why="The command routes deploy azuredeploy.json, or main.bicep from a clone of the repository.",
        do={"template-cli": new_variant("files", clicks=["Download azuredeploy.json below and keep it next to your parameters file."],
                                        source="tools/sentinel_guides/arm.py s2 (Download azuredeploy.json)", done="azuredeploy.json is on disk.",
                                        why_new="Click wording condensed from the template guide's step 2."),
            "template-powershell": new_variant("files", clicks=["Download azuredeploy.json below and keep it next to your parameters file."],
                                               source="tools/sentinel_guides/arm.py s2", done="azuredeploy.json is on disk.",
                                               why_new="Click wording condensed from the template guide's step 2."),
            "bicep": arm_variant("cli", "s2", 2, "you have a clone with main.bicep.", NO_LABEL)},
        downloads=[_dl("azuredeploy.json", applies_when=M("template-cli", "template-powershell"))],
        advanced=("<p>The published copy the --template-uri commands use:</p><pre><code>" + html.escape(arm_code("s2", 0)) + "</code></pre>"
                  f"<p>{html.escape(mirror)}</p><p>Compare the Bicep build with the file:</p><pre><code>" + html.escape(arm_code("s2", 3)) + "</code></pre>"))

    # The resource group and workspace, then the Key Vault, then the app that writes its secret into the vault: the order the
    # PowerShell proof (capture-1203 ps-proof.json) found a new resource group needs.
    add(id="workspace", title=m["workspace"]["title"], phase="Prepare", applies_when={"all": [IS_MANUAL, {"options.workspace": ["new"]}]},
        needs=["before"], why=m["workspace"]["why"], do=manual_trio("workspace"), screenshots=_shots(m["workspace"]["portal"], "sentinel-manual"),
        sets=["createWorkspace", "workspaceName", "workspaceRetentionDays"])
    kv_cond = {"all": [{"options.playbooks": [True]}, {"any": [
        {"all": [IS_MANUAL, {"options.keyVaultMode": ["Create", "Existing"]}]},
        {"all": [M(*FILE_METHODS), {"options.keyVaultMode": ["Existing"]}]}]}]}
    add(id="keyvault", title="Key Vault and the Abstract API key", phase="Prepare", applies_when=kv_cond, needs=["before"],
        why="The vault keeps the Abstract API key. Each playbook's Abstract connection is given the key from it, and the key is never written to a file or a command line.",
        do={"manual-portal": component_variant("keyvault", "portal"),
            "manual-cli": component_variant("keyvault", "az"), "template-cli": component_variant("keyvault", "az"), "bicep": component_variant("keyvault", "az"),
            "manual-powershell": component_variant("keyvault", "ps"), "template-powershell": component_variant("keyvault", "ps")},
        sets=["keyVaultMode", "keyVaultSecretUri", "keyVaultName"],
        advanced="".join(f"<p>{html.escape(n)}</p>" for n in _components()["keyvault"]["notes"]) + f"<p>{html.escape(_desc('keyVaultMode'))}</p>")

    app = manual_trio("app")
    obj_id = ("The deployment also asks for the Object ID of the app's service principal (principalId). Find it here: Entra ID › Enterprise applications › "
              "the app › Overview › Object ID. It is not the Application (client) ID.")
    add(id="app", title="Register the Abstract app in Entra and create its secret", phase="Prepare", applies_when=True, needs=["before"],
        why=m["app"]["why"],
        do={**app, "template-portal": app["manual-portal"], "template-cli": app["manual-cli"], "bicep": app["manual-cli"],
            "template-powershell": app["manual-powershell"],
            **{k: new_variant("portal", clicks=[
                "On the main menu choose <b>7</b>, Playbooks, then <b>Key Vault for the Abstract API key</b>, then <b>Create</b>. The app's client secret is stored in this vault. Skip this when the vault exists.",
                "Go back to the main menu with <b>M</b>. Choose <b>3</b>, Identity, then <b>Entra app registration for Abstract</b>, then <b>Create</b>.",
                "Read the preview: the app, its service principal and a client secret valid for one year. Confirm it."],
                source=CLI_SOURCE + " (Install-AbsVault, Install-AbsApp)", done="the tool prints Registered, with the app's client ID, and that the client secret is stored in Key Vault.",
                why_new="Written for the installer abstract-sentinel.") for k in MENU}},
        screenshots=_shots(m["app"]["portal"], "sentinel-manual"), sets=["principalId"],
        advanced="".join(f"<p>{n}</p>" for n in m["app"].get("notes", [])) + f"<p>{obj_id}</p>",
        done_extra={"methods": TEMPLATED, "text": obj_id})

    menu_items = [
        "On the main menu choose <b>5</b>, Data intake, then <b>Everything in one deployment</b>, then <b>Create (install, after a preview)</b>. "
        "When the resource group does not exist yet, the tool asks to create it.",
        "Read the preview. It lists what Azure would create, change or leave alone. Nothing has changed yet.",
        "Confirm. The tool deploys the same template as the Deploy to Azure form. A new workspace takes up to about 25 minutes.",
        "To do the same from a command, preview it: <code>abstract-sentinel deploy --items solution --settings ./abstract-sentinel.settings.json --what-if</code>. "
        "The preview stops when the resource group does not exist yet: create it with <code>az group create --name &lt;group&gt; --location &lt;region&gt;</code>. "
        "Then run the command again without <code>--what-if</code>."]
    add(id="menu-deploy", title="Preview the changes, then deploy", phase="Azure resources", applies_when=M(*MENU), needs=["menu-settings", "app"],
        why="abstract-sentinel shows Azure's what-if preview before every change and deploys the same template as the Deploy to Azure form.",
        do={k: new_variant("portal", clicks=menu_items, source=CLI_SOURCE, done="the tool prints OK for each part of the deployment. If it stops part way, run the same command again.",
                           why_new="Written for the installer abstract-sentinel.") for k in MENU},
        sets=[e["parameter"] for e in param_map()],
        screenshots=[{"path": W_SHOT + "installer-what-if.webp", "caption": "The preview lists what the deployment would create, change or leave alone. Nothing has changed yet."}],
        advanced=("<p>The other lines of Data intake, Content and Playbooks add one item at a time: a vendor or family rule, an analytics rule, a hunting query, a workbook, a playbook. "
                  "A rerun changes what its preview lists and removes nothing.</p><p>Every change is previewed and asks; "
                  "<code>--non-interactive</code> with <code>--yes</code> runs it unattended in a pipeline.</p>"))

    # appMode CreateWithScript: the identity the deployment script registers the app as. Shown only with that option.
    is_cws = {"all": [IS_TEMPLATE, {"options.appMode": ["CreateWithScript"]}]}
    mi_form = " › ".join(_form()["appManagedIdentityResourceId"].form[:1]) if _form()["appManagedIdentityResourceId"].form else "appManagedIdentityResourceId"
    mi_portal = new_variant("portal", clicks=[
        "Create a resource › search <b>User Assigned Managed Identity</b> › <b>Create</b>. Basics: your subscription, the resource group you deploy to, Name <code>abstract-app-creator</code>, your region › <b>Review + create</b> › <b>Create</b>.",
        "The portal cannot give a managed identity a Microsoft Graph application permission: a Global Administrator or Privileged Role Administrator opens Azure Cloud Shell (Bash), sets <code>RG=&lt;resource-group&gt;</code> and <code>LOCATION=&lt;region&gt;</code> to the identity's resource group and region, and runs the Azure CLI block below, which also creates the identity when you skipped the portal Create.",
        "Managed Identities › <code>abstract-app-creator</code> › <b>Settings</b> › <b>Properties</b> › copy <b>Resource ID</b>: the deployment asks for it (" + html.escape(mi_form) + ").",
        "To check the grant: Microsoft Entra ID › <b>Enterprise applications</b> › <b>All applications</b>, Application type <b>Managed Identities</b> › <code>abstract-app-creator</code> › <b>Security</b> › <b>Permissions</b> lists Microsoft Graph, Application.ReadWrite.All, with admin consent."],
        source="capture-1203 shots.json managed_identity.portal (lab portal, 2026-12-03)",
        done="you have the identity's Resource ID, and its Permissions page lists Application.ReadWrite.All.",
        why_new="Click paths read in the lab portal; the identity in the pictures was created with the Azure CLI block.")
    mi_portal["also"] = "template-cli"
    mi_cli = {"kind": "cli", "shell": "bash", "code": IDENTITY_PREPARE, "provenance": NOT_RUN, "verified": False,
              "source": "the app step's template_does prepare block (capture-1203 ps-proof.json not_guide_blocks)",
              "why_unverified": "Proven by proof.json.", "done_when": "the last command prints the identity's Resource ID."}
    mi_ps = {"kind": "powershell", "shell": "pwsh", "code": IDENTITY_PREPARE_PS, "provenance": NOT_RUN, "verified": False,
             "source": "capture-1203 shots.json managed_identity.powershell_equivalent, as one block",
             "why_unverified": "Proven by proof.json.", "done_when": "the block prints 201, then the identity's Resource ID."}
    add(id="app-identity", title="Create the identity that registers the app", phase="Prepare", applies_when=is_cws, needs=["before"],
        why=("With Register the Abstract app (appMode CreateWithScript), a deployment script registers the app. It runs as a user-assigned "
             "managed identity you create yourself, and that identity needs the Microsoft Graph application permission Application.ReadWrite.All "
             "with admin consent."),
        do={"template-portal": mi_portal, "template-cli": mi_cli, "bicep": mi_cli, "template-powershell": mi_ps},
        screenshots=[{"path": W_SHOT + "mi-create.webp", "caption": "Create a user-assigned managed identity: subscription, resource group, name and region."},
                     {"path": W_SHOT + "mi-overview.webp", "caption": "The identity's Overview: its Object (principal) ID. Properties holds the Resource ID the deployment asks for."},
                     {"path": W_SHOT + "mi-enterprise-apps-filter.webp", "caption": "Enterprise applications filtered to Managed Identities: the identity is listed there."},
                     {"path": W_SHOT + "mi-permissions.webp", "caption": "The identity's Permissions: Microsoft Graph Application.ReadWrite.All, Application, admin consent."}],
        sets=["appManagedIdentityResourceId"],
        advanced=(f"<p><b>Who grants it.</b> Giving a Microsoft Graph application permission to a service principal is an app role assignment. "
                  f"A Global Administrator can make it, and Privileged Role Administrator is the least privileged Microsoft Entra role Microsoft lists for "
                  f"Microsoft Graph app roles (<a href=\"{GRAPH_ROLE_URL}\">Grant an appRoleAssignment to a service principal</a>). The portal has no page "
                  f"for it, so it is a Graph call (<a href=\"{MI_ROLE_URL}\">Assign a managed identity to an application role</a>).</p>"
                  f"<p><b>Why it is tier-0.</b> Application.ReadWrite.All lets the identity create and change any application and service principal in the "
                  f"tenant, including adding a credential to it (<a href=\"{GRAPH_PERMS_URL}\">Microsoft Graph permissions reference</a>). Whoever can run code "
                  f"as this identity can act as any app, so keep it in a resource group that administrators alone can change, and remove the permission once "
                  f"the deployment has registered the app.</p>"
                  "<p><b>Where the Resource ID comes from.</b> Managed Identities › the identity › Settings › Properties › Resource ID, or the last line of "
                  "the command block. It has the form /subscriptions/…/resourceGroups/…/providers/Microsoft.ManagedIdentity/userAssignedIdentities/abstract-app-creator.</p>"
                  "<p><b>Afterwards.</b> The step Remove the identity's Graph permission, after the deployment, takes the permission away. Keep the identity "
                  "itself if you may redeploy with Register the Abstract app; grant the permission again before that run.</p>"))

    # ------------------------------------------------------------------------------------- Azure resources
    add(id="dce", title=m["dce"]["title"], phase="Azure resources", applies_when=IS_MANUAL, needs=["before"], why=m["dce"]["why"],
        do=manual_trio("dce"), screenshots=_shots(m["dce"]["portal"], "sentinel-manual"), sets=["dataCollectionEndpointName"])

    # template routes: parameters, preview, deploy, outputs
    add(id="template-parameters", title="Write the parameters file", phase="Azure resources", applies_when=M(*FILE_METHODS), needs=["app"],
        why="The parameters file holds every choice in one place, so the preview, the deployment and any redeploy use the same values.",
        do={k: new_variant("files", clicks=["Download abstract.parameters.json below: the page builds it from your answers (only values that differ from the template's defaults).",
                                            "Replace the values in angle brackets: your workspace name, and the app's service principal Object ID."],
                           source="tools/sentinel_guides/arm.py s3 (the Check Point file), generalised by param_map",
                           done="abstract.parameters.json has your workspace name and the app's Object ID in place of the placeholders.",
                           why_new="The parameters file is assembled from the answers; the template guide's file is for Check Point only.") for k in FILE_METHODS},
        downloads=[_dl("abstract.parameters.json"), _dl("parameters/checkpoint.parameters.json", "The template guide's worked example."),
                   _dl("parameters/parameters.example.json", "Every parameter with an example value.")],
        sets=[e["parameter"] for e in param_map()],
        advanced=("<p>Every other parameter keeps its default. Three you may need: existingWorkspaceLocation when the workspace is in another region, "
                  "dataCollectionEndpointName and dataCollectionRuleName when abstract-dce or abstract-dcr already exist for something else, and tags.</p>"))
    add(id="template-preview", title="Preview the changes", phase="Azure resources", applies_when=M(*FILE_METHODS), needs=["template-parameters", "get-template"],
        why="What-if lists what the deployment would create, change or leave alone, and changes nothing.",
        do={"template-cli": dict(arm_variant("cli", "s4", 0, "the list shows Create or Modify for abstract-dce, abstract-dcr and AbstractEventLogs_CL, and no Delete.", LAB),
                                 note="Replace checkpoint.parameters.json with abstract.parameters.json."),
            "template-powershell": dict(arm_variant("powershell", "s4", 1, "the list shows Create or Modify for abstract-dce, abstract-dcr and AbstractEventLogs_CL, and no Delete.", LEARN),
                                        note="Replace checkpoint.parameters.json with abstract.parameters.json."),
            "bicep": dict(arm_variant("cli", "s5", 4, "the what-if lists Create or Modify and no Delete, then the deployment reports Succeeded.", NO_LABEL),
                          note="This block runs the what-if and then the deployment; stop after the what-if to preview only. Replace checkpoint.parameters.json with abstract.parameters.json.")},
        advanced="<p>From the published file instead (see the mirror note in Get the template):</p><pre><code>" + html.escape(arm_code("s4", 2)) + "</code></pre>")
    add(id="template-deploy", title="Deploy the template", phase="Azure resources", applies_when=IS_TEMPLATE, needs=["app"],
        why="One deployment creates the data plane (workspace, endpoint, rule, tables, role) and installs the content you chose. Always incremental: complete mode deletes every other resource in the resource group.",
        do={"template-portal": new_variant("portal", clicks=[
                "Select <b>Deploy to Azure</b> below. The portal opens the form in a new tab.",
                "The portal asks <b>Do you trust the authors code?</b> Select <b>Yes, I trust the authors</b>. The form then shows its tabs and fills its lists from your subscription.",
                "<b>Basics</b>: choose the subscription, the resource group and the region. Keep <b>Azure resources + content (recommended)</b> and <b>Recommended settings</b>. Under <b>Log Analytics workspace</b>, choose <b>Create new</b>, or <b>Use existing</b> and pick your Sentinel workspace.",
                "<b>Abstract app</b>: keep <b>Pick or register</b>. Choose <b>Select existing</b>, then <b>Change selection</b>, and pick the app you registered by its name.",
                "<b>Data collection</b>: keep <b>Create new</b> for the endpoint and the rule, and <b>When no other table takes the event (recommended)</b> for the fallback table.",
                "<b>ASIM</b> and <b>Data lake</b>: leave both off, unless your team uses Microsoft's ASIM content or wants high-volume categories on the data lake plan.",
                "<b>Vendor tables</b>: pick each vendor Abstract will send. When the form asks for a family rule, tick the family it names.",
                "<b>Content</b>: leave every item ticked. Under <b>Turn these rules on</b>, pick the rules to run from the start. You can turn rules on later too.",
                "<b>Playbooks</b>: leave the playbooks ticked. To have them work at once, choose a Key Vault under <b>Store my Abstract API key now</b> and enter the key there. <b>Later</b> installs them without a key.",
                "<b>What gets installed</b>: read the list of rules, hunting queries, workbooks, playbooks and automation rules.",
                "<b>Review + create</b>: wait for validation to pass, read the summary, then select <b>Create</b>."],
                source="templates/azure/azure-destination-sentinel-solution/createUiDefinition.json, tab by tab",
                done="the deployment page says Your deployment is complete. A new workspace takes up to about 25 minutes. If it fails part way, select <b>Redeploy</b> and use the same values.",
                why_new="Written from the form's own labels."),
            "template-cli": dict(arm_variant("cli", "s5", 0, 'the command prints "provisioningState": "Succeeded".',
                                             LAB if _arm_proof().get("deployment", {}).get("provisioningState") == "Succeeded" else NO_LABEL),
                                 note="Replace checkpoint.parameters.json with abstract.parameters.json."),
            "template-powershell": dict(arm_variant("powershell", "s5", 2, "the cmdlet prints ProvisioningState : Succeeded.", LEARN),
                                        note="Replace checkpoint.parameters.json with abstract.parameters.json."),
            "bicep": dict(arm_variant("cli", "s5", 4, "the deployment reports Succeeded.", NO_LABEL), note="Replace checkpoint.parameters.json with abstract.parameters.json.")},
        downloads=[_dl("createUiDefinition.json", "The form the button opens; nothing to upload.", M("template-portal")),
                   _dl("Install-AbstractSentinel.ps1", "Another PowerShell route: the guided installer asks its own questions and deploys the same template.", M("template-powershell"))],
        sets=[e["parameter"] for e in param_map()],
        deploy_button=arm.DEPLOY_BUTTON,
        advanced="<p>" + html.escape(_desc("abstractApiKey")) + "</p>")
    S[-1]["needs_by_method"] = {k: ["template-parameters", "template-preview"] for k in FILE_METHODS}
    s7 = arm_h["s7"]
    add(id="template-outputs", title="Read the deployment outputs", phase="Azure resources", applies_when=IS_TEMPLATE, needs=["template-deploy"],
        why="The outputs hold every value the Abstract destination needs except the client secret, and except the client ID when you registered the app yourself and gave no abstractClientId.",
        do={"template-portal": {"kind": "portal", "clicks": _lis(s7)[:3], "source": "tools/sentinel_guides/arm.py s7, Portal tab",
                                "provenance": NO_LABEL, "verified": True,
                                "done_when": "the Outputs page lists abstractDestination and dataCollectionRuleImmutableId."},
            "template-cli": arm_variant("cli", "s7", 0, "the command prints tenant_id, data_collection_endpoint, data_collection_rule_id and log_stream_name.", NO_LABEL),
            "bicep": arm_variant("cli", "s7", 0, "the command prints tenant_id, data_collection_endpoint, data_collection_rule_id and log_stream_name.", NO_LABEL),
            "template-powershell": arm_variant("powershell", "s7", 1, "the cmdlet prints the four values.", LEARN)},
        screenshots=[{"path": W_SHOT + "deploy-outputs.webp", "caption": "The deployment's Outputs: the rule ID, the endpoint and the stream name, each with a copy button. An empty box is an output this deployment did not need."},
                     {"path": W_SHOT + "dcr-overview.webp", "caption": "Monitor, Data Collection Rules, abstract-dcr, Overview: the Immutable ID is the output dataCollectionRuleImmutableId."}],
        advanced="".join(f"<p><code>{html.escape(n)}</code>: {html.escape(t)}</p>" for n, t in arm.OUTPUT_USE.items()))

    # ------------------------------------------------------------------------------------ Tables and mappings
    tbl = manual_trio("table")
    add(id="app-identity-remove", title="Remove the identity's Graph permission", phase="Azure resources", applies_when=is_cws,
        needs=["template-outputs"],
        why=("Once the deployment has registered the app, the identity no longer needs Application.ReadWrite.All. Remove it, so no "
             "identity holds a permission that can add a credential to any app."),
        do={"template-portal": dict(new_variant("portal", clicks=[
                "The portal cannot remove an app role assignment from a managed identity: in Azure Cloud Shell (Bash), as a Global Administrator or Privileged Role Administrator, set <code>RG=&lt;resource-group&gt;</code> to the identity's resource group and run the Azure CLI block below.",
                "To check: Microsoft Entra ID › <b>Enterprise applications</b>, Application type <b>Managed Identities</b> › <code>abstract-app-creator</code> › <b>Security</b> › <b>Permissions</b> lists no Microsoft Graph permission."],
                source="capture-1203 shots.json managed_identity.portal", done="the identity's Permissions page lists no Microsoft Graph permission.",
                why_new="The portal shows the permission but has no remove action for a managed identity."), also="template-cli"),
            "template-cli": {"kind": "cli", "shell": "bash", "code": IDENTITY_REVOKE, "provenance": NOT_RUN, "verified": False,
                             "source": "written for this walkthrough; run in the lab (proof.json)", "why_unverified": "Proven by proof.json.",
                             "done_when": "the last command prints 0."},
            "template-powershell": {"kind": "powershell", "shell": "pwsh", "code": IDENTITY_REVOKE_PS, "provenance": NOT_RUN, "verified": False,
                                    "source": "written for this walkthrough; run in the lab (proof.json)", "why_unverified": "Proven by proof.json.",
                                    "done_when": "the last line prints 0."}},
        advanced=("<p>To delete the identity too: Managed Identities › <code>abstract-app-creator</code> › <b>Delete</b>. A later deployment with "
                  "Register the Abstract app needs it again, with the permission.</p>"))
    S[-1]["do"]["bicep"] = S[-1]["do"]["template-cli"]
    add(id="table", title=m["table"]["title"], phase="Tables and mappings", applies_when=IS_MANUAL, needs=["dce"], why=m["table"]["why"],
        do=tbl, screenshots=_shots(m["table"]["portal"], "sentinel-manual"),
        downloads=[_dl("abstract-table.sample.json", applies_when=M("manual-portal")), _dl("abstract-table.transform.kql", applies_when=M("manual-portal")),
                   _dl("abstract-table.columns.txt", applies_when=M("manual-cli")), _dl("abstract-table.json", applies_when=M("manual-powershell"))],
        sets=["customTablePlan", "customTableRetentionDays"],
        advanced="".join(f"<p>{html.escape(n)}</p>" for n in _components()["table"]["notes"]) + f"<p>{html.escape(_desc('customTablePlan'))}</p>")
    tab_opts = sorted(table_options())
    add(id="vendor-tables", title="Create the vendor tables your lanes write", phase="Tables and mappings",
        applies_when={"all": [IS_MANUAL, {"sources": tab_opts}]}, needs=["dce"],
        why="These lanes write a custom table Microsoft's connector would otherwise create. Create it before the rule, or the rule deployment stops with InvalidOutputTable.",
        do={"manual-portal": new_variant("portal", clicks=[
                "Search for <b>Deploy a custom template</b> › <b>Build your own template in the editor</b>.",
                "<b>Load file</b> › <code>tables/&lt;table&gt;.template.json</code> › <b>Save</b>.",
                "Resource group: the workspace's. Workspace Name: your workspace. <b>Review + create</b> › <b>Create</b>. Repeat for each table file."],
                source="tools/sentinel_guides/manual.py step rule (Deploy a custom template path), with a table template",
                done="Log Analytics workspace › Tables lists each table with plan Analytics.",
                why_new="The step-by-step guide uses this path for the rule; the table templates are new and were not deployed in the lab."),
            "manual-cli": new_variant("cli", code='for f in "$DL"/tables/*.columns.txt; do\n  t=$(basename "$f" .columns.txt)\n'
                                       '  az monitor log-analytics workspace table create -g "$RG" --workspace-name "$WS" -n "$t" \\\n'
                                       '    --columns $(cat "$f") --plan Analytics -o none\ndone',
                                       source="tools/sentinel_guides/manual.py step table (Azure CLI) and the Every vendor block's table loop",
                                       done='<code>az monitor log-analytics workspace table show -g "$RG" --workspace-name "$WS" -n &lt;table&gt; --query plan -o tsv</code> prints <code>Analytics</code>.',
                                       why_new="Same command as the proven AbstractEventLogs_CL block, looped over the table files; this loop was not run."),
            "manual-powershell": new_variant("powershell", code='foreach ($f in Get-ChildItem "$Dl/tables" -Filter *.json | Where-Object Name -notlike \'*.template.json\') {\n'
                                              '  $t = Get-Content -Raw $f.FullName | ConvertFrom-Json\n  $cols = @{}\n'
                                              '  foreach ($c in $t.properties.schema.columns) { $cols[$c.name] = $c.type }\n'
                                              '  New-AzOperationalInsightsTable -ResourceGroupName $Rg -WorkspaceName $Ws -TableName $t.properties.schema.name -Column $cols -Plan Analytics | Out-Null\n}',
                                              source="tools/sentinel_guides/manual.py step table (PowerShell), looped over the table files",
                                              done="<code>(Get-AzOperationalInsightsTable -ResourceGroupName $Rg -WorkspaceName $Ws -TableName &lt;table&gt;).Plan</code> prints <code>Analytics</code>.",
                                              why_new="Same cmdlet as the proven AbstractEventLogs_CL block, looped over the table files; this loop was not run.")},
        downloads=[_dl(f"tables/{t['name']}.{ext}", applies_when={"sources": [o]}) for o, ts in table_options().items() for t in ts
                   for ext, meth in (("template.json", None), ("columns.txt", None), ("json", None))])
    for d in S[-1]["downloads"]:
        ext = d["file"].rsplit("/", 1)[1].split(".", 1)[1]
        meth = {"template.json": "manual-portal", "columns.txt": "manual-cli", "json": "manual-powershell"}[ext]
        d["applies_when"] = {"all": [d["applies_when"], M(meth)]}
    lake_c = _components()["lake"]
    add(id="lake-table", title="Data lake table (Auxiliary plan)", phase="Tables and mappings", applies_when={"all": [IS_MANUAL, {"options.lake": [True]}]},
        needs=["before"], why=_first_sentence(_desc("lakeTableName")) + " Create the table before the rule that writes it.",
        do={"manual-portal": component_variant("lake", "portal"),
            "manual-cli": component_variant("lake", "az", ('--body @"$(fill abstract-lake-table.json)"',
                                                           '--body "$(sed "s|__LAKE_TABLE__|$LAKE_TABLE|g" "$(fill abstract-lake-table.json)")"')),
            "manual-powershell": component_variant("lake", "ps", ("-Payload (Get-Content -Raw (Fill 'abstract-lake-table.json'))",
                                                                  "-Payload ((Get-Content -Raw (Fill 'abstract-lake-table.json')).Replace('__LAKE_TABLE__', $LakeTable))"))},
        downloads=[_dl("abstract-lake-table.json")], sets=["lakeTableName", "lakeRetentionDays"],
        advanced="".join(f"<p>{html.escape(n)}</p>" for n in lake_c["notes"]) + f"<p>{html.escape(_desc('lakeRetentionDays'))}</p>"
                 "<p>The settings step's fill helper does not know __LAKE_TABLE__, so this block replaces it with the table name itself.</p>")
    add(id="content-hub", title="Install the Microsoft Content hub solutions for your vendors", phase="Tables and mappings",
        applies_when={"sources": [r["option"] for r in lane_rows() if families.DISPLAY_NAMES.get(r["option"]) or r["solution"]]},
        needs=["before"],
        why="A vendor lane fills the table a Microsoft solution reads; installing the solution gives you its rules, workbooks and parsers on Abstract's rows. Use the lane instead of, not as well as, Microsoft's own connector for that vendor, or every event arrives twice.",
        do={"*": new_variant("portal", clicks=["Microsoft Sentinel › <b>Content hub</b>: search for each solution the page lists for your vendors (content_hub), select it, then <b>Install</b>.",
                                               "Do not connect the solution's own data connector for a vendor Abstract sends: the lane already fills its table."],
                             source="tools/sentinel_guides/arm.py s10 (\"Install the vendor's solution from Microsoft Sentinel › Content hub\") and the nativeVendors @description",
                             done="Content hub shows each solution as Installed.",
                             why_new="The guides name the Content hub step in one sentence; these clicks spell it out and were not captured."),
            **{k: new_variant("portal", clicks=[
                "On the main menu choose <b>6</b>, Content, then <b>Content hub solutions for</b> your vendor, then <b>Create</b>. Or run <code>abstract-sentinel content install --items hub</code>, which takes every vendor in your settings.",
                "Read the preview and confirm it.",
                "Do not connect the solution's own data connector for a vendor Abstract sends: the lane already fills its table."],
                source=CLI_SOURCE + " (items hub-<vendor>)", done="Content hub shows each solution as Installed.", why_new="Written for the installer abstract-sentinel.") for k in MENU}},
        advanced=(f"<p>{html.escape(_desc('nativeVendors'))}</p>"
                  f"<p>{html.escape(HUB_DEPRECATED)}</p>"))

    # ------------------------------------------------------------------------------------ Data collection rules
    rule_portal_clicks = ["Search for <b>Deploy a custom template</b> › <b>Build your own template in the editor</b>.",
                          "<b>Load file</b> › <code>abstract-dcr.template.json</code> (built by the page for your answers) › <b>Save</b>.",
                          "Resource group: the workspace's. Workspace Name: your workspace. Keep <code>abstract-dce</code>, <code>abstract-dcr</code> and Location as they are.",
                          "<b>Review + create</b> › <b>Create</b>.",
                          "Open the rule: Monitor › Data Collection Rules › <code>abstract-dcr</code> › Overview › <b>JSON View</b>."]
    rule_az = 'az deployment group create -g "$RG" -n abstract-dcr --template-file "$DL/abstract-dcr.template.json" \\\n  --parameters workspaceName="$WS" dataCollectionEndpointName="$DCE" dataCollectionRuleName="$DCR" -o none'
    rule_ps = 'New-AzResourceGroupDeployment -ResourceGroupName $Rg -Name abstract-dcr -TemplateFile "$Dl/abstract-dcr.template.json" `\n  -workspaceName $Ws -dataCollectionEndpointName $Dce -dataCollectionRuleName $Dcr | Out-Null'
    why_new_rule = "The step-by-step guide's step 6 block with the Check Point file replaced by the rule the page assembles; this form was not run."
    add(id="rule-main", title="Data Collection Rule abstract-dcr", phase="Data collection rules", applies_when=IS_MANUAL,
        needs=["table", "dce"],
        why="The rule decides where each event is stored: the catch-all into AbstractEventLogs_CL, the ASIM routes, the lake and the vendor lanes on the main rule. The portal has no form for a rule with several dataflows, so every route deploys a one-resource template.",
        do={"manual-portal": new_variant("portal", clicks=rule_portal_clicks, source="tools/sentinel_guides/manual.py step rule (Portal), file name changed",
                                         done="The JSON View lists one dataflow per output stream the page shows for abstract-dcr.",
                                         why_new="The Portal tab of step 6 is marked not re-proven in manual_proof_ps.json; here it loads the assembled file."),
            "manual-cli": new_variant("cli", code=rule_az, source="tools/sentinel_guides/manual.py step rule (Azure CLI)",
                                      done='<code>az monitor data-collection rule show -g "$RG" -n "$DCR" --query "dataFlows[].outputStream" -o tsv</code> lists the output streams the page shows for abstract-dcr.',
                                      why_new=why_new_rule),
            "manual-powershell": new_variant("powershell", code=rule_ps, source="tools/sentinel_guides/manual.py step rule (PowerShell)",
                                             done="<code>(Get-AzDataCollectionRule -ResourceGroupName $Rg -Name $Dcr).DataFlow.OutputStream</code> lists the output streams the page shows for abstract-dcr.",
                                             why_new=why_new_rule)},
        downloads=[_dl("abstract-dcr.template.json", "Built by the page from assembly."), _dl("rules/dcr-shell.template.json", "The empty shell the page fills."),
                   _dl("abstract-table.transform.kql", "The catch-all part."),
                   _dl("rules/abstract-dcr.default.template.json", "The main rule with no lanes, ASIM or lake: what the page builds for the default answers."),
                   *[_dl(f"asim/{r['name']}.transform.kql", "An ASIM route part.", asim_cond(r["name"])) for r in dcr_model.load()[2]],
                   _dl("abstract-lake.transform.kql", "The lake part, for the default categories.", {"options.lake": [True]}),
                   *[_dl(f"lanes/{r['option']}.dataflow.json", "The dataflow that fills this vendor's table.", {"sources": [r["option"]]}) for r in lane_rows()],
                   _dl("abstract-dcr-checkpoint.template.json", "The step-by-step guide's Check Point rule, which the lane files refer to.", {"sources": [r["option"] for r in lane_rows()]})],
        screenshots=_shots(m["rule"]["portal"], "sentinel-manual"),
        sets=["dataCollectionRuleName", "enableAsim", "asimSchemas", "excludeAsimFromAbstractTable", "lakeTableName", "lakeCategories",
              "nativeVendors", "matchLaneKey", "oktaDomain", "excludeNativeVendorsFromAsim"],
        advanced="".join(f"<p>{n}</p>" for n in m["rule"]["notes"][:5]) +
                 "<p>The Check Point worked example, as the step-by-step guide runs it:</p><pre><code>" + html.escape(m["rule"]["az"]) + "</code></pre>")
    fam_az = ('for f in "$DL"/rules/family/*.template.json; do\n  r=$(basename "$f" .template.json)\n'
              '  az deployment group create -g "$RG" -n "$r" --template-file "$f" \\\n'
              '    --parameters workspaceName="$WS" dataCollectionEndpointName="$DCE" dataCollectionRuleName="$r" -o none\ndone')
    fam_ps = ('foreach ($f in Get-ChildItem "$Dl/rules/family" -Filter "*.template.json") {\n  $r = $f.Name -replace \'\\.template\\.json$\', \'\'\n'
              '  New-AzResourceGroupDeployment -ResourceGroupName $Rg -Name $r -TemplateFile $f.FullName `\n'
              '    -workspaceName $Ws -dataCollectionEndpointName $Dce -dataCollectionRuleName $r | Out-Null\n}')
    add(id="rule-family", title="Lane family rules abstract-dcr-<family>", phase="Data collection rules",
        applies_when={"all": [IS_MANUAL, needs_family_rule()]}, needs=["rule-main"],
        why="A lane family runs on a rule of its own on the same endpoint. A family rule has no catch-all, so it keeps only what its lanes take, and it is a separate Abstract destination.",
        do={"manual-portal": new_variant("portal", clicks=[c.replace("abstract-dcr.template.json", "rules/family/abstract-dcr-&lt;family&gt;.template.json")
                                                           .replace("Keep <code>abstract-dce</code>, <code>abstract-dcr</code> and Location as they are.",
                                                                    "Keep <code>abstract-dce</code> and Location; Data Collection Rule Name: <code>abstract-dcr-&lt;family&gt;</code>.")
                                                           for c in rule_portal_clicks[:4]],
                                         source="tools/sentinel_guides/manual.py step rule (Portal), once per family file",
                                         done="Monitor › Data Collection Rules lists each abstract-dcr-&lt;family&gt;.", why_new=why_new_rule),
            "manual-cli": new_variant("cli", code=fam_az, source="tools/sentinel_guides/manual.py step rule (Azure CLI), looped over the family files",
                                      done='<code>az monitor data-collection rule list -g "$RG" --query "[?starts_with(name, \'abstract-dcr-\')].name" -o tsv</code> lists each family rule.',
                                      why_new=why_new_rule),
            "manual-powershell": new_variant("powershell", code=fam_ps, source="tools/sentinel_guides/manual.py step rule (PowerShell), looped over the family files",
                                             done="<code>Get-AzDataCollectionRule -ResourceGroupName $Rg | Where-Object Name -like 'abstract-dcr-*'</code> lists each family rule.",
                                             why_new=why_new_rule)},
        downloads=[_dl(FAMILY_FILE, "One per family rule, built by the page."),
                   *[_dl(f"rules/abstract-dcr-{f}.all-lanes.template.json", "Every lane of the family, for reference.",
                         {"any": [{"options.laneFamilies": [f]}, {"sources": [o for o, fam in family_only_options().items() if fam == f] or ["-"]}]})
                     for f in dcr_model.family_order(dcr_model.load()[0])]],
        sets=["laneFamilies"],
        advanced=lanes.families_html() + "<p>" + html.escape(_desc("laneFamilies")) + "</p>")
    errors = manual_trio("errors")
    add(id="rule-errors", title=m["errors"]["title"], phase="Data collection rules", applies_when=IS_MANUAL, needs=["rule-main"],
        why=m["errors"]["why"], do=errors, screenshots=_shots(m["errors"]["portal"], "sentinel-manual"), sets=["enableDcrErrorLogs"],
        advanced="<p>For each lane family rule, run this step again with <code>DCR=abstract-dcr-&lt;family&gt;</code> (PowerShell: <code>$Dcr</code>), "
                 "after the settings block.</p>")
    add(id="rule-role", title=m["role"]["title"], phase="Data collection rules", applies_when=IS_MANUAL, needs=["rule-main", "app"],
        why=m["role"]["why"], do=manual_trio("role"), screenshots=_shots(m["role"]["portal"], "sentinel-manual"), sets=["principalId"],
        advanced="<p>For each lane family rule, run this step again with <code>DCR=abstract-dcr-&lt;family&gt;</code> (PowerShell: <code>$Dcr</code>).</p>")

    # ------------------------------------------------------------------------------------------------ Content
    def manual_content(sid, item, files, sets, extra_cond=None):
        cond = {"all": [IS_MANUAL, has_content(item)] + ([extra_cond] if extra_cond else [])}
        add(id=sid, title=m[sid]["title"].replace("Optional: ", ""), phase="Content", applies_when=cond, needs=["rule-main"],
            why=m[sid]["why"], do=manual_trio(sid), downloads=[_dl(f) for f in files], sets=sets,
            screenshots=_shots(m[sid]["portal"], "sentinel-manual"),
            advanced="".join(f"<p>{n}</p>" for n in m[sid].get("notes", [])) + (m[sid].get("intro", "") or ""))
    add(id="content-shell", title="Open Cloud Shell for the content steps", phase="Content", applies_when=M("manual-portal"), needs=["rule-main"],
        why="Four of the steps that follow have no portal form. Each is one command block, and all of them read the settings you enter here.",
        do={"manual-portal": new_variant("portal", clicks=[
                "In the Azure portal, select <b>Cloud Shell</b> in the top bar and choose <b>Bash</b>.",
                "Select <b>Manage files</b>, then <b>Upload</b>, and choose <code>abstract-sentinel-files.zip</code>. Then run <code>unzip abstract-sentinel-files.zip</code>.",
                "With a vendor table, run <code>cp -r abstract-manual/assembled/&lt;your vendor&gt;/. abstract-manual/</code>. The folder names are the vendors' short names, for example <code>csl-cef</code> for CEF sources.",
                "Copy the block below, replace each value in angle brackets, and run it. Cloud Shell forgets these settings when it closes: run the block again in a new session."],
                source="tools/sentinel_guides/manual.py step before, Azure CLI tab (the settings block)", done="<code>az account show --query name -o tsv</code> prints your subscription's name, and <code>ls abstract-manual</code> lists the files.",
                why_new="The settings block is the by-hand guide's own; the Cloud Shell clicks are new."),
            "manual-cli": before["manual-cli"]})
    S[-1]["do"]["manual-portal"]["also"] = "manual-cli"
    manual_content("content-parser", "parsers", ["ASim_AbstractEvent.kql"], ["deployParsers"])
    manual_content("content-rules", "analytics-rules", [f"rule-{s}.json" for s, _, _ in manual.RULES], ["deployAnalyticsRules", "enabledAnalyticsRules"])
    hunt_az = _manual_body_lines("content", "az", "for q in Abstract_RareProduct", 3)
    hunt_ps = _manual_body_lines("content", "powershell", "foreach ($q in 'Abstract_RareProduct'", 6)
    add(id="content-hunting", title="Hunting queries", phase="Content", applies_when={"all": [IS_MANUAL, has_content("hunting")]}, needs=["rule-main"],
        why=_first_sentence(_desc("deployHuntingQueries")),
        do={"manual-portal": new_variant("portal", clicks=[c for c in _components()["content"]["portal"] if c.startswith("Hunting")],
                                         source="tools/sentinel_playbook/manual_steps.py component content, portal (Learn-sourced)",
                                         done="Microsoft Sentinel › Hunting › Queries lists the four Abstract queries.",
                                         why_new="The per-component portal line, not run in the lab."),
            "manual-cli": new_variant("cli", code=_AZ_WS() + "\n" + hunt_az, source="tools/sentinel_playbook/manual_steps.py component content (Azure CLI), hunting lines",
                                      done='<code>az monitor log-analytics workspace saved-search list -g "$RG" --workspace-name "$WS" --query "length([?category==\'Hunting Queries\'])"</code> prints 4.',
                                      why_new="Lines taken unchanged from the content block, which ran in the lab as a whole; not run on their own."),
            "manual-powershell": new_variant("powershell", code=_PS_WS() + "\n" + hunt_ps, source="tools/sentinel_playbook/manual_steps.py component content (PowerShell), hunting lines",
                                             done="Microsoft Sentinel › Hunting › Queries lists the four Abstract queries.",
                                             why_new="Lines taken unchanged from the content block (sourced from Microsoft Learn); not run on their own.")},
        downloads=[_dl(f"{n}{ext}") for n in ["Abstract_RareProduct", "Abstract_HighRiskIdentities", "Abstract_DailyValueSummary", "Abstract_SourcesOnlyInAbstractTable"]
                   for ext in (".kql", ".savedsearch.json")], sets=["deployHuntingQueries"])
    manual_content("content-workbook", "workbook", [f for w in ms.WORKBOOK_FILES for f in (f"{w}.json", f"{w}.meta.json")], ["deployWorkbooks"])
    conn_az = _manual_body_lines("content", "az", "az rest --method put --url \"$SI/dataConnectorDefinitions", 2)
    conn_ps = _manual_body_lines("content", "powershell", "Invoke-AzRestMethod -Method PUT -Path \"$Si/dataConnectorDefinitions", 1)
    add(id="content-connector", title="Data connector tile Abstract Security", phase="Content",
        applies_when={"all": [IS_MANUAL, has_content("connector")]}, needs=["rule-main"], why=_first_sentence(_desc("deployDataConnectors")),
        do={"manual-portal": new_variant("portal", clicks=[c for c in _components()["content"]["portal"] if c.startswith("Data connector")],
                                         source="tools/sentinel_playbook/manual_steps.py component content, portal",
                                         done="Run the Azure CLI or PowerShell form; Data connectors then lists Abstract Security.",
                                         why_new="There is no portal form; this line says so."),
            "manual-cli": new_variant("cli", code=_AZ_WS() + '\nSI="$ARM$WS_ID/providers/Microsoft.SecurityInsights"\n' + conn_az,
                                      source="tools/sentinel_playbook/manual_steps.py component content (Azure CLI), connector lines",
                                      done='<code>az rest --method get --url "$SI/dataConnectorDefinitions/AbstractSecurityConnector?api-version=2022-09-01-preview" --query kind -o tsv</code> prints <code>Customizable</code>.',
                                      why_new="Lines taken unchanged from the content block, which ran in the lab as a whole; not run on their own."),
            "manual-powershell": new_variant("powershell", code=_PS_WS() + '\n$Si = "$WsId/providers/Microsoft.SecurityInsights"\n' + conn_ps,
                                             source="tools/sentinel_playbook/manual_steps.py component content (PowerShell), connector line",
                                             done="Microsoft Sentinel › Data connectors lists Abstract Security.",
                                             why_new="Line taken unchanged from the content block (sourced from Microsoft Learn); not run on its own.")},
        downloads=[_dl("data-connector.json")], sets=["deployDataConnectors"])
    manual_content("content-automation", "automation-rule", ["automation-tag.json"], ["deployAutomationRules", "enableAutomationRules"])
    S[-1]["needs"].append("content-rules")
    S[-1]["applies_when"]["all"].append(has_content("analytics-rules"))
    add(id="content-playbooks", title=m["content-playbooks"]["title"].replace("Optional: ", ""), phase="Content",
        applies_when={"all": [IS_MANUAL, {"options.playbooks": [True]}]}, needs=["rule-main"], why=m["content-playbooks"]["why"],
        do={k: dict(v, note=("Set KV_SECRET_URI (PowerShell: $KvSecretUri) to the value the Key Vault step set, or leave it empty; "
                              "the block sets it, as a placeholder, near the top.")) if k != "manual-portal" else v
            for k, v in manual_trio("content-playbooks").items()}, downloads=[_dl(f) for f in manual.PLAYBOOK_FILES] +
        [_dl("automation-run-verdict.json", "The automation rules that run Verdict and Tune at source (deployPlaybookAutomationRules)."), _dl("automation-tune-at-source.json")],
        sets=["deployPlaybooks", "keyVaultSecretUri", "abstractVendorAccountId", "abstractBaseUrl", "grantPlaybookRoles"],
        advanced="".join(f"<p>{n}</p>" for n in m["content-playbooks"].get("notes", [])) + m["content-playbooks"].get("intro", "")
                 + "".join(f"<p>{html.escape(n)}</p>" for n in _components()["playbooks"]["notes"]))

    # -------------------------------------------------------------------------------------- Connect Abstract
    dest = m["destination"]
    s6 = arm_h["s6"]
    add(id="abstract-settings", title="Write the Abstract settings file", phase="Connect Abstract", applies_when=True,
        needs=["rule-role"],
        why="Abstract needs six values from Azure to send to each rule. The settings script writes them, with where each one is in the portal, "
            "to abstract-sentinel-settings.csv and .json; it changes nothing in Azure, and never reads or writes the client secret.",
        do={**manual_trio("destination"),
            "template-portal": dict(manual_variant("destination", "portal"), note="Use the deployment's Outputs page for the endpoint and the rule ID."),
            "template-cli": arm_variant("cli", "s6", 0, "the script ends with Wrote ./abstract-sentinel-settings.csv and ./abstract-sentinel-settings.json; with lane families it reports one destination per rule.", LAB),
            "bicep": arm_variant("cli", "s6", 0, "the script ends with Wrote ./abstract-sentinel-settings.csv and ./abstract-sentinel-settings.json; with lane families it reports one destination per rule.", LAB),
            "template-powershell": arm_variant("powershell", "s7", 1, "the cmdlet prints tenant_id, data_collection_endpoint, data_collection_rule_id and log_stream_name.", LEARN),
            **{k: new_variant("portal", clicks=["On the main menu choose <b>8</b>, Abstract, then <b>5</b>, <b>Destination values sheet (CSV and JSON)</b>, then <b>Run</b>. From a command line, run <code>abstract-sentinel abstract fields</code>.",
                                                 "The tool prints the values for each Data Collection Rule and writes them to <code>abstract-sentinel-destination-fields.csv</code> and <code>.json</code> in the report folder. The client secret is never printed: the sheet names the Key Vault secret that holds it."],
                              source=CLI_SOURCE + " (Export-AbsDestinationSheet)", done="the tool prints Wrote, with the file names and how many destinations you need.",
                              why_new="Written for the installer abstract-sentinel.") for k in MENU}},
        downloads=[_dl("get-abstract-settings.sh", applies_when={"method": ["manual-cli", "template-cli", "bicep"]})],
        screenshots=_shots(dest["portal"], "sentinel-manual"),
        advanced="<p>Each family rule has its own rule ID and needs its own destination. The other five values are the same.</p>")
    S[-1]["needs_by_method"] = {**{k: ["template-outputs"] for k in TEMPLATED}, **{k: ["menu-deploy"] for k in MENU}}
    console = _lis(m["route"]["intro"])
    dest_intro = re.search(r"<p>In Abstract: (.*?)</p>", dest["intro"], re.S).group(1)
    add(id="abstract-destination", title="Create the Azure Sentinel Destination in Abstract", phase="Connect Abstract", applies_when=True,
        needs=["abstract-settings"],
        why="A destination in Abstract holds the values of one rule, and Abstract sends to that rule through it. Each Data Collection Rule is one destination: abstract-dcr, and one per lane family rule.",
        do={"*": {"kind": "abstract-console", "clicks": [f"In Abstract: {s.strip()}" if i == 0 else s.strip()
                                                         for i, s in enumerate(re.split(r"(?<=\.) ", dest_intro))],
                  "provenance": manual.label("portal", "destination"), "proof_status": _raw_status("portal", "destination"),
                  "source": "tools/sentinel_guides/manual.py step destination (intro)", "verified": True,
                  "done_when": "<b>Validate</b> passes, and Abstract lists the destination under Pipelines › Integrations."}},
        downloads=[_dl("connect-abstract.sh", "Creates the destination through the Abstract API from the deployment's outputs.", IS_TEMPLATE)])
    for k in MENU:
        S[-1]["do"][k] = new_variant("portal", clicks=[
            "On the main menu choose <b>8</b>, Abstract, then <b>Abstract API key in Key Vault</b>, then <b>Create</b>. Paste your Abstract API key when it asks. The key is not shown.",
            "Go back, choose <b>Microsoft Sentinel destination in Abstract</b>, then <b>Create</b>.",
            "Read the preview: one destination for the main rule and, with family rules, one for each family rule, named as the template names them (<code>sentinel-&lt;workspace&gt;</code>, and <code>sentinel-&lt;workspace&gt;-cloud</code> for the cloud family rule). Each shows its name, the endpoint, its rule ID and the stream. Confirm it.",
            "Run it again at any time: it updates the same destinations and makes no new ones. Destinations the template already made (createAbstractDestination) are updated too, not made again, and Remove leaves them."],
            source=CLI_SOURCE + " (Install-AbsKey, Install-AbsDestination)", done="the tool prints Created destination for each rule, and that the tenant, client ID, endpoint, rule ID and stream match.",
            why_new="Written for the installer abstract-sentinel.")
    raw = [r["option"] for r in lane_rows() if reads_raw(r["option"])]
    add(id="abstract-route", title="Route your sources to the destination", phase="Connect Abstract", applies_when=True, needs=["abstract-destination"],
        why=m["route"]["why"].replace("The Check Point dataflow rebuilds", "A vendor lane rebuilds"),
        do={"*": new_variant("abstract-console", clicks=[
                c.replace("your Check Point source", "each source whose lane reads the original record (store_raw_events)")
                 .replace("from the Check Point source to <b>Microsoft Sentinel</b>", "from each source to the destination of the rule its lane runs on") for c in console],
                source="tools/sentinel_guides/manual.py step route, generalised from Check Point",
                done="Each route appears between a source and its destination.",
                why_new="The step-by-step guide's two clicks name Check Point; here they name every chosen source.")},
        store_raw_events=raw,
        advanced=("<p>Send each source to one rule, not to two.</p><p>" + html.escape(_desc("matchLaneKey")) + "</p>"))

    # ------------------------------------------------------------------------------------------------ Use it
    used = TEMPLATED + MENU
    add(id="use-rules", title="Turn on the analytics rules", phase="Use it", applies_when=M(*used), needs=["abstract-route"],
        why="The rules install switched off, so nothing raises an incident until you choose to.",
        do={"*": new_variant("portal", clicks=[
            "Microsoft Sentinel › <b>Analytics</b> › <b>Active rules</b>. Search for <code>Abstract Security</code>.",
            "Tick the three health rules: <b>Data stopped arriving</b>, <b>New source seen</b> and <b>Ingestion errors</b>. Select <b>Enable</b>.",
            "For detections, tick <b>Finding</b> when you send Abstract findings to Sentinel (the vendor table ASIM Alert), or <b>High or Critical event</b> when you do not. With both on, one event can raise two incidents.",
            "Tick <b>Repeated auth failures followed by success</b> when sign-in events reach Sentinel. Select <b>Enable</b>."],
            source="content/items.json analyticsRules; form/help_text.py enabledAnalyticsRules", done="the rules you chose show Enabled.", why_new="Written from the rules' own names.")},
        advanced="<p>A later deployment sets each rule on or off from the form or from the parameter <code>enabledAnalyticsRules</code>. Choose the same rules there, or the next deployment turns yours off.</p>" + f"<p>{DEFENDER_NOTE}</p>")
    add(id="use-workbooks", title="Open the workbooks", phase="Use it", applies_when=M(*used), needs=["abstract-route"],
        why="Four workbooks show whether data arrives, what your rules do, what the workspace costs and what is in it.",
        do={"*": new_variant("portal", clicks=[
            "Microsoft Sentinel › <b>Workbooks</b> › <b>My workbooks</b>. Select <b>Abstract Security for Microsoft Sentinel: Operations</b>, then <b>View saved workbook</b>.",
            "Set <b>Workspace</b> and <b>Time range</b> at the top. They apply to every tile.",
            "The row of links under the title opens the other three: <b>Detection & Response</b>, <b>Cost & Value</b> and <b>Discovery & Assessment</b>.".replace("&", "&amp;")],
            source="content/items.json workbooks", done="Operations opens on its tab Data arriving and lists your tables.", why_new="Written from the workbooks' own names.")},
        advanced=f"<p>Every tab of the four workbooks is described in the Reference, under Workbooks and reports.</p><p>{DEFENDER_NOTE}</p>")
    add(id="api-connector", title="Connect the Abstract API connector (optional)", phase="Use it", applies_when=True, needs=["abstract-route"],
        why="The connector brings Abstract's insights, rules, hourly volume and mean times into Sentinel, where the Detection &amp; Response workbook shows them beside your own.",
        do={"*": new_variant("portal", clicks=[
            "Have your Abstract vendor account ID and an Abstract API key ready.",
            "Microsoft Sentinel › <b>Data connectors</b>. Search for <code>Abstract</code>, select <b>Abstract Security (API connector)</b>, then <b>Open connector page</b>.",
            "Select <b>Add Abstract account</b>. A pane opens on the right.",
            "Leave <b>Abstract API base URL</b> empty, unless Abstract gave you another address. Empty uses <code>https://api.abstractsecurity.app</code>.",
            "Enter your <b>Vendor account id</b> and <b>API key</b>.",
            "Select <b>Connect</b>."],
            source="tools/sentinel-ccf/api_connector.py (the connector page and its Connect pane)",
            done="the connector page lists four addresses under Endpoint, and a few minutes later <code>AbstractInsights_CL | take 5</code> in Logs returns rows.",
            why_new="Written from the connector's own labels; Connect ran in the portal (lab/r7/api-connector-connect-followup.md).")},
        advanced=("<p>Microsoft runs the connection, so there is nothing to host. It reads insights every 15 minutes, and the rule list, hourly volume and mean times every 60 minutes. "
                  "New rows can take a few minutes to show.</p>"
                  "<p>Connect creates its own Data Collection Rule and endpoint in the resource group: <code>Microsoft-Sentinel-Abstract-Api-DCR-&lt;id&gt;</code> and <code>ASI-&lt;workspace id&gt;</code>. "
                  "Leave both in place. The four tables are <code>AbstractInsights_CL</code>, <code>AbstractRules_CL</code>, <code>AbstractVolume_CL</code> and <code>AbstractMttx_CL</code>, billed as Analytics data.</p>"
                  "<p>If the connector page is not listed, deploy it with the button Abstract Security (API connector), in the Reference under Deploy one item.</p>"))
    add(id="use-playbooks", title="Run a playbook on an incident (optional)", phase="Use it", applies_when=True, needs=["abstract-route"],
        why="Each playbook adds what Abstract knows to the incident, or tunes a noisy address at the source.",
        do={"*": new_variant("portal", clicks=[
            "Microsoft Sentinel › <b>Settings</b> › <b>Settings</b> › <b>Playbook permissions</b> › <b>Configure permissions</b>. Tick the resource group of the playbooks, then select <b>Apply</b>. Wait about ten minutes.",
            "Microsoft Sentinel › <b>Incidents</b>. Open an incident from an Abstract rule, then select <b>Incident actions</b> and <b>Run playbook</b>.",
            "Select <b>Run</b> beside <b>Abstract-Enrich-Incident</b>. It adds the matching Abstract events to the incident as a comment.",
            "Select <b>Activity log</b> on the incident and read the comment."],
            source="content/items.json playbooks; playbooks/build_playbooks.py", done="the incident has a comment that starts with Abstract Security.", why_new="Written from the playbooks' own names.")},
        advanced=("<p><b>Abstract-Enrich-Incident</b> searches Abstract for events from the last 24 hours that share an IP address, account or host with the incident, and adds up to 25 of them.</p>"
                  "<p><b>Abstract-Verdict</b> asks ASTRO for a verdict on the Abstract insight behind the incident. At 80 percent confidence or more it labels the incident and can raise its severity; below that it comments and changes nothing.</p>"
                  "<p><b>Abstract-Tune-At-Source</b> runs on incidents closed as a false positive or benign positive, from two rules: High or Critical event, and Repeated auth failures followed by success. "
                  "Their alerts carry the source address it needs. It creates a tuning filter in Abstract for that address, or reuses the one it made before. The filter changes nothing until you attach it to a rule in Abstract: open the rule, then <b>Tuning filters</b>.</p>"
                  f"<p>{DEFENDER_NOTE}</p>"
                  "<p>A comment that the key is missing means the playbooks were installed without an Abstract API key. Deploy again with the key in a Key Vault.</p>"
                  "<p>To have Verdict and Tune at source run on their own, deploy with <b>Automation rules that run Verdict and Tune at source</b> on (Playbooks tab), and turn the automation rules on (Content tab).</p>"))

    # ------------------------------------------------------------------------------------------------ Verify
    chk = m["check"]
    add(id="menu-diagnose", title="Run Diagnose", phase="Verify", applies_when=M(*MENU), needs=["abstract-route"],
        why="Diagnose reads every part and reports what is installed, whether data is arriving, ingestion errors, rule health and playbook runs. It changes nothing.",
        do={k: new_variant("portal", clicks=[
            "Choose <b>D</b>, Diagnose, on the main menu. Or run <code>abstract-sentinel diagnose</code>.",
            "Read each section: OK, CHECK (something to look at, with what to do) or a failure with its reason.",
            "Run it again once Abstract has been sending for a few minutes: the data and ingestion-error checks read the last hour and the last day."],
            source=CLI_SOURCE + " (D Diagnose)", done="each section reads OK, or names what to do next.",
            why_new="Written for the installer abstract-sentinel.") for k in MENU},
        advanced=("<p><b>Microsoft Defender incidents.</b> <code>abstract-sentinel diagnose --defender</code> also lists the latest Defender incidents and alerts that name Abstract. It reads them and changes nothing.</p>"
                  "<ol><li>Microsoft Entra admin center › App registrations › the Abstract app › API permissions › <b>Add a permission</b> › <b>Microsoft Graph</b> › <b>Application permissions</b>.</li>"
                  "<li>Tick <b>SecurityIncident.Read.All</b> and <b>SecurityAlert.Read.All</b>. Both read; the option needs nothing wider. Select <b>Add permissions</b>.</li>"
                  "<li>Select <b>Grant admin consent</b>. This needs an administrator who can consent for the tenant.</li>"
                  "<li>Run the command. The tool signs in as the Abstract app with the client secret it keeps in Key Vault.</li></ol>"
                  "<p>Without the client secret at hand, the tool opens a Microsoft sign-in instead and asks you for the same two permissions.</p>"),
        screenshots=[{"path": W_SHOT + "installer-diagnose.webp", "caption": "Diagnose, part of its output: the rule and the tables it writes, the data of the last 24 hours, ingestion errors and the analytics rules. CHECK marks something to look at."}])
    add(id="menu-report", title="Keep the run report", phase="Verify", applies_when=M(*MENU), needs=["menu-diagnose"],
        why="Every run writes a log, a JSON record and an HTML summary, with secrets removed, so you can show what was done.",
        do={k: new_variant("portal", clicks=[
            "Choose <b>R</b>, Reports, on the main menu: it lists the recent runs.",
            "The files are in <code>./abstract-sentinel-reports</code> (or the folder you passed with <code>--report-dir</code>). The last line of every run names its HTML report.",
            "In Cloud Shell, select <b>Manage files</b>, then <b>Download</b>, and enter the report's path. Open it in any browser."],
            source=CLI_SOURCE + " (R Reports, 80-report.ps1)", done="the HTML report opens and names the run, the account and the workspace.",
            why_new="Written for the installer abstract-sentinel.") for k in MENU},
        screenshots=[{"path": W_SHOT + "installer-report.webp", "caption": "A run's HTML report: the result at the top, then each step with its time and outcome."}])
    add(id="verify", title="Check it worked", phase="Verify", applies_when=True, needs=["abstract-route"],
        why="Query each table your answers write for Abstract's rows, and DCRLogErrors for rows Azure refused.",
        do={"*": {"kind": "portal", "clicks": _lis(chk["portal"]), "provenance": manual.label("portal", "check"),
                  "proof_status": _raw_status("portal", "check"), "source": "tools/sentinel_guides/manual.py step check, Portal tab",
                  "verified": True, "done_when": "Each table query returns Abstract rows; <code>DCRLogErrors</code> returns no rows."}},
        queries=verify_queries(), screenshots=_shots(chk["portal"], "sentinel-manual"),
        advanced="".join(f"<p>{n}</p>" for n in chk.get("notes", [])))
    for s in S:   # the pictures captured for this guide (capture-1203), on the step they belong to
        for name, cap in EXTRA_SHOTS.get(s["id"], []):
            s["screenshots"].append({"path": W_SHOT + name, "caption": cap})
        s["screenshot"] = s["screenshots"][0] if s["screenshots"] else None
        if s["id"] in ("content-rules", "content-workbook"):
            s["advanced"] = (s.get("advanced") or "") + f"<p>{DEFENDER_NOTE}</p>"
    does = template_does()
    for s in S:
        assert s["phase"] in PHASES, s["id"]
        s.setdefault("needs_by_method", {})
        s["template_does"] = does.get(s["id"])
        for meth, v in s["do"].items():
            if v.get("clicks") and any(DEFERS.search(c) for c in v["clicks"]):
                also = {"manual-portal": "manual-cli", "template-portal": "template-cli"}.get(meth)
                if also and also in s["do"]:
                    v["also"] = also
        s["done_when"] = {meth: v["done_when"] for meth, v in s["do"].items()}
        for v in s["do"].values():   # the click paths of each click, as lists: the page draws them as chips
            if v.get("clicks"):
                v["paths"] = [click_paths(c) for c in v["clicks"]]
    return S


DEFERS = re.compile(r"Azure CLI or PowerShell|PowerShell form", re.I)


def asim_cond(name: str) -> dict:
    return {"all": [{"options.asim": [True]}, {"options.asimSchemas": ["*", name]}]}


def _AZ_WS() -> str:
    return manual.AZ_WS


def _PS_WS() -> str:
    return manual.PS_WS


def _manual_body_lines(cid: str, kind: str, start: str, count: int) -> str:
    """`count` lines of a manual_steps block, starting at the line that begins with `start`, unchanged."""
    block = _components()[cid]["az" if kind == "az" else "powershell"].splitlines()
    i = next(n for n, l in enumerate(block) if l.startswith(start))
    return "\n".join(block[i:i + count])


def _readme_line(n: int) -> str:
    return (SOLUTION / "README.md").read_text().splitlines()[n - 1].lstrip("- ").strip()


IDENTITY_PREPARE = """MI=abstract-app-creator
az identity create -g "$RG" -n "$MI" -l "$LOCATION" -o none
MI_OID=$(az identity show -g "$RG" -n "$MI" --query principalId -o tsv)
GRAPH_OID=$(az ad sp show --id 00000003-0000-0000-c000-000000000000 --query id -o tsv)
# Application.ReadWrite.All is the Microsoft Graph app role 1bfefb4e-e0b5-418b-a88f-73c46d2cc8e9. Granting it needs a
# Global Administrator or Privileged Role Administrator. Allow a minute after the identity is created.
az rest --method post --url "https://graph.microsoft.com/v1.0/servicePrincipals/$MI_OID/appRoleAssignments" \\
  --headers Content-Type=application/json \\
  --body "{\\"principalId\\":\\"$MI_OID\\",\\"resourceId\\":\\"$GRAPH_OID\\",\\"appRoleId\\":\\"1bfefb4e-e0b5-418b-a88f-73c46d2cc8e9\\"}" -o none
az identity show -g "$RG" -n "$MI" --query id -o tsv      # the Resource ID the template asks for"""


# appMode CreateWithScript: the identity the deployment script registers the app as (create and grant, then remove the
# grant after onboarding). Each block is printed only with a passing run in proof.json.
IDENTITY_PREPARE_PS = """$Mi = 'abstract-app-creator'
New-AzUserAssignedIdentity -ResourceGroupName $Rg -Name $Mi -Location $Location | Out-Null
$MiOid = (Get-AzUserAssignedIdentity -ResourceGroupName $Rg -Name $Mi).PrincipalId
$GraphOid = (Get-AzADServicePrincipal -ApplicationId 00000003-0000-0000-c000-000000000000).Id
# Application.ReadWrite.All is the Microsoft Graph app role 1bfefb4e-e0b5-418b-a88f-73c46d2cc8e9. Granting it needs a
# Global Administrator or Privileged Role Administrator. Graph knows a new identity a minute or so after it is created,
# so the grant is retried while Graph answers 404.
$Body = @{ principalId = $MiOid; resourceId = $GraphOid; appRoleId = '1bfefb4e-e0b5-418b-a88f-73c46d2cc8e9' } | ConvertTo-Json
foreach ($i in 1..12) {
  $r = Invoke-AzRestMethod -Method POST -Uri "https://graph.microsoft.com/v1.0/servicePrincipals/$MiOid/appRoleAssignments" -Payload $Body
  if ($r.StatusCode -ne 404) { break }; Start-Sleep 15 }
$r.StatusCode                                                          # 201: granted
(Get-AzUserAssignedIdentity -ResourceGroupName $Rg -Name $Mi).Id      # the Resource ID the template asks for"""

IDENTITY_REVOKE = """MI_OID=$(az identity show -g "$RG" -n abstract-app-creator --query principalId -o tsv)
URL="https://graph.microsoft.com/v1.0/servicePrincipals/$MI_OID/appRoleAssignments"
for A in $(az rest --method get --url "$URL" --query "value[?appRoleId=='1bfefb4e-e0b5-418b-a88f-73c46d2cc8e9'].id" -o tsv); do
  az rest --method delete --url "$URL/$A"
done
az rest --method get --url "$URL" --query "length(value)"      # 0: the identity holds no Microsoft Graph permission"""

IDENTITY_REVOKE_PS = """$MiOid = (Get-AzUserAssignedIdentity -ResourceGroupName $Rg -Name 'abstract-app-creator').PrincipalId
$Url = "https://graph.microsoft.com/v1.0/servicePrincipals/$MiOid/appRoleAssignments"
((Invoke-AzRestMethod -Uri $Url).Content | ConvertFrom-Json).value |
  Where-Object appRoleId -eq '1bfefb4e-e0b5-418b-a88f-73c46d2cc8e9' |
  ForEach-Object { Invoke-AzRestMethod -Method DELETE -Uri "$Url/$($_.id)" | Out-Null }
@(((Invoke-AzRestMethod -Uri $Url).Content | ConvertFrom-Json).value).Count      # 0: the identity holds no Microsoft Graph permission"""

# Pictures captured for this guide in the lab portal on 2026-12-03 (capture-1203 shots.json, OCR-checked), by step. The
# captions describe what each shows without quoting the content names, which this release renamed.
EXTRA_SHOTS = {
    "app": [("entra-enterprise-app-overview.webp", "Enterprise applications › the same app › Overview: the Object ID the deployment asks for."),
            ("installer-app.webp", "The preview before the tool registers the app: the app, its service principal and a client secret kept in Key Vault.")],
    "content-hub": [("contenthub-installed.webp", "Content hub: the Abstract packages and the Microsoft solutions, each with its status."),
                    ("contenthub-abstract.webp", "The Abstract package selected in Content hub: its provider, its version and what it holds."),
                    ("contenthub-cef-details.webp", "A Microsoft solution's detail pane in Content hub: publisher, version and what it holds."),
                    ("contenthub-cef-manage.webp", "Manage on that solution: the content items it installed, including its data connector pages."),
                    ("connector-cef-ama.webp", "A Microsoft data connector installed from Content hub stays Disconnected, with no Data Collection Rule: installing a solution does not switch collection on. The rows in its graph are the ones Abstract sent.")],
    "content-connector": [("connector-list.webp", "Data connectors: the two Abstract pages at the top."),
                          ("connector-abstract.webp", "The Abstract Security page once data arrives: Connected, the last log received and the rows received per day.")],
    "content-workbook": [("r5-wb-operations-data-arriving.webp", "Operations, tab Data arriving, over the last 7 days: billable volume, last record and trend per table."),
                         ("r5-wb-detection-firing.webp", "Detection & Response, tab Firing, silent, noisy: every enabled rule with its alerts and how its incidents were closed."),
                         ("r5-wb-cost-billable-volume.webp", "Cost & Value, tab Billable volume: billable GB per table, read from the workspace or modelled at a price you set."),
                         ("wb-assessment-scorecard.webp", "Discovery & Assessment, tab SOC scorecard: each check with its value, score and next step."),
                         ("wb-source-coverage.webp", "Discovery & Assessment, tab Source coverage: each source on generic ingestion, how much of it is unparsed, and the users and hosts it touches.")],
    "use-workbooks": [("r5-wb-operations-data-arriving.webp", "Operations opens on Data arriving: volume, last record and trend for each table. The links under the title open the other three workbooks."),
                      ("r5-wb-detection-firing.webp", "Detection & Response, tab Firing, silent, noisy: every enabled rule with its alerts and how its incidents were closed."),
                      ("r5-wb-cost-billable-volume.webp", "Cost & Value, tab Billable volume: billable GB per table, read from the workspace or modelled at a price you set."),
                      ("wb-assessment-scorecard.webp", "Discovery & Assessment, tab SOC scorecard: each check with its value, score and next step."),
                      ("wb-source-coverage.webp", "Discovery & Assessment, tab Source coverage: each source on generic ingestion, how much of it is unparsed, and the users and hosts it touches.")],
    "use-rules": [("analytics-rules.webp", "Analytics, Active rules: the Abstract rules after a deployment with two health rules turned on. Tick a rule, then select Enable."),
                  ("analytics-rule-detail.webp", "A rule's detail: severity, description, MITRE tactic and the rule query.")],
    "api-connector": [("api-connector-page.webp", "The Abstract Security (API connector) page before you connect: Disconnected, no endpoints, and the button Add Abstract account."),
                      ("api-connector-pane.webp", "The Add Abstract account pane: the base URL, which can stay empty, the vendor account id and the API key, with Connect at the bottom."),
                      ("r5-connector-api.webp", "The same page once connected: the four Abstract addresses it reads, and the rows received.")],
    "abstract-settings": [("installer-abstract.webp", "Installer, 8, Abstract: the key, the destination, and the Destination values sheet.")],
    "use-playbooks": [("playbook-comment.webp", "An incident's activity log after ASTRO Verdict ran: the playbook's comment with the verdict and its confidence, and the labels it added.")],
    "content-rules": [("analytics-rules.webp", "Analytics, Active rules: the Abstract rules, two of them turned on."),
                      ("analytics-rule-detail.webp", "An Abstract rule's detail: severity, source Content hub, description, MITRE tactic and the rule query.")],
    "content-hunting": [("hunting-queries.webp", "Hunting › Queries filtered to Abstract: the Abstract hunting queries. Hunting lists each one twice, the installed query and its Content hub template.")],
    "content-playbooks": [("playbooks-logic-apps.webp", "Logic apps in the resource group: Abstract-Enrich-Incident, Abstract-Tune-At-Source and Abstract-Verdict, enabled.")],
    "verify": [("logs-abstracteventlogs.webp", "Logs: AbstractEventLogs_CL rows."),
               ("logs-commonsecuritylog.webp", "Logs: CommonSecurityLog rows Abstract sent (CollectorHostName Abstract)."),
               ("logs-syslog.webp", "Logs: Syslog rows Abstract sent (CollectorHostName Abstract)."),
               ("logs-securityevent.webp", "Logs: SecurityEvent rows Abstract sent (SourceSystem Abstract)."),
               ("logs-oktav2.webp", "Logs: OktaV2_CL rows."),
               ("playbook-run-history.webp", "A playbook's Run history: the run on an incident shows Succeeded.")],
}

DEFENDER_URL = "https://learn.microsoft.com/en-us/azure/sentinel/microsoft-sentinel-defender-portal"
DEFENDER_NOTE = ("On a tenant whose Microsoft Sentinel has moved to the Defender portal, Workbooks open there under Dashboards &amp; reports › "
                 "Workbooks, and Analytics under Investigation &amp; response › Detection › Analytics "
                 f'(<a href="{DEFENDER_URL}">Microsoft Sentinel in the Microsoft Defender portal</a>). When the Azure portal says "This page has been moved to the Defender portal", select the link under it.')
HUB_DEPRECATED = ("Content hub labels a package installed outside its catalog as Deprecated, and the Abstract package shows that label; "
                  "it is supported.")
GRAPH_ROLE_URL = "https://learn.microsoft.com/en-us/graph/api/serviceprincipal-post-approleassignments"
MI_ROLE_URL = "https://learn.microsoft.com/en-us/entra/identity/managed-identities-azure-resources/assign-app-role-managed-identity-azure-cli"
GRAPH_PERMS_URL = "https://learn.microsoft.com/en-us/graph/permissions-reference#applicationreadwriteall"
W_SHOT = "sentinel-walkthrough-src/"   # pictures captured for this guide, in tools/sentinel_walkthrough/shots


def template_does() -> dict:
    """The three template opt-ins (appMode CreateWithScript, installContentHubSolutions, createAbstractDestination):
    for a template method with the option on, the step is done by the deployment. Each entry: applies_when, what (the
    template's part), you_do (what is left to the reader), set (parameter -> value, with the form field), outputs,
    done_when, optional prepare (a command block the reader runs first)."""
    form = _form()

    def setp(param, value, note=""):
        f = form[param]
        return {"parameter": param, "value": value, "form": f.form, "form_shown_when": f.shown_when, **({"note": note} if note else {})}

    hub_lanes = [r["option"] for r in lane_rows() if families.DISPLAY_NAMES.get(r["option"]) or r["solution"]]
    return {
        "app": {
            "applies_when": {"all": [IS_TEMPLATE, {"options.appMode": ["CreateWithScript"]}]},
            "title": "The template registers the Abstract app",
            "main": "appMode",
            "what": ("The deployment registers the app and its service principal, stores a client secret in a Key Vault in the resource group, "
                     "and grants the app Monitoring Metrics Publisher on every Data Collection Rule it creates. You do not register an app or copy an Object ID."),
            "you_do": ["Create a user-assigned managed identity and grant it the Microsoft Graph application permission Application.ReadWrite.All, in the step "
                       "Create the identity that registers the app. A Global Administrator or Privileged Role Administrator grants it once. The identity can add a credential to any app, so remove the permission after onboarding.",
                       "Give the deployment the identity's Resource ID: Managed Identities, the identity, Properties, Resource ID."],
            "set": [setp("appMode", "CreateWithScript", "On the form: Create it with a deployment script."),
                    setp("appManagedIdentityResourceId", APP_IDENTITY),
                    setp("appDisplayName", _template()["parameters"]["appDisplayName"]["defaultValue"], "Keep the name: a redeploy finds the app by it."),
                    setp("appKeyVaultMode", "Create", "Keeps the client secret in a new Key Vault; the deployment outputs its address, never its value.")],
            "outputs": ["abstractAppClientId", "abstractAppPrincipalId", "abstractClientSecretUri"],
            "done_when": "the deployment's outputs list abstractAppClientId and abstractClientSecretUri, and Microsoft Entra ID, App registrations shows the app.",
            "needs": ["Microsoft.ContainerInstance and Microsoft.Storage registered on the subscription: deployment scripts run in a container with a storage account Azure creates in the resource group."],
        },
        "content-hub": {
            "applies_when": {"all": [IS_TEMPLATE, {"options.installContentHub": [True]}, {"sources": hub_lanes}]},
            "title": "The template installs the Content hub solutions",
            "main": "installContentHubSolutions",
            "what": ("The deployment installs, from Content hub, the Microsoft solution of every vendor you selected and the solutions whose "
                     "analytics rules read that vendor's table, after the tables exist: their connector pages, analytics rule templates, hunting "
                     "queries, workbooks and parsers. It creates no Data Collection Rule, table or polling connector, so Abstract stays the one path for that data."),
            "you_do": ["Do not connect the solution's own data connector for a vendor Abstract sends."],
            "set": [setp("installContentHubSolutions", True)],
            "outputs": ["contentHubSolutions", "contentHubSkippedLanes"],
            "done_when": "Microsoft Sentinel, Content hub shows each solution as Installed, and the output contentHubSolutions lists each one with status installed.",
            "needs": ["Owner, or User Access Administrator with Contributor, on the resource group: the deployment grants its install identity Microsoft Sentinel Contributor there.",
                      "Vendors with a solution that is not in the Content hub catalog (AWS VPC Flow Logs) and the three ASIM routes are listed in the output contentHubSkippedLanes; their other solutions still install.",
                      "A selected vendor's solution that is installed at an older version is reinstalled at Content hub's current version."],
        },
        "abstract-destination": {
            "applies_when": {"all": [IS_TEMPLATE, {"options.createDestination": [True]}]},
            "title": "The template creates the Abstract destinations",
            "main": "createAbstractDestination",
            "what": ("The deployment creates one Azure Sentinel Destination in Abstract for the main Data Collection Rule and one for each family rule, "
                     "each with the tenant ID, the app's client ID and secret, the endpoint, the rule ID and the stream. It uses the Abstract API key "
                     "the deployment stores in Key Vault. It creates no routes."),
            "you_do": ["Have your Abstract API key and vendor account ID ready: the form asks for them on the Abstract app tab, under Also create the Abstract destinations, with the Azure resources (no playbooks needed); from a shell, pass the key at deploy time as the secure parameter abstractApiKey.",
                       "When you registered the app yourself, also give its client secret (abstractClientSecret) or the Key Vault secret that holds it (abstractClientSecretUri, a vault in this resource group with Azure RBAC). The form takes the Application (client) ID from the app you pick; with an Object ID it asks for it (abstractClientId).",
                       "Route your sources to each destination in Abstract afterwards."],
            "set": [setp("keyVaultMode", "Create", "Or Existing with keyVaultName, a vault with Azure RBAC (the form refuses an access-policy vault). The key is stored once and serves the destinations and, if installed, the playbooks."),
                    setp("abstractVendorAccountId", VENDOR_ACCOUNT),
                    setp("createAbstractDestination", True),
                    setp("abstractClientId", APP_CLIENT, "When you registered the app yourself: Microsoft Entra ID, App registrations, the app, Overview, Application (client) ID."),
                    setp("abstractDestinationName", "", "Empty gives sentinel-<workspace name>. Keep the name: a redeploy finds the destination by it.")],
            "outputs": ["abstractDestinations", "abstractApiKeySecretUri"],
            "done_when": "the output abstractDestinations lists one destination per rule, and Abstract lists each one under Pipelines, Integrations.",
            "needs": ["The data plane in the same deployment, and the app: the template registering it (with its client secret in Key Vault), the app picked in the form, or its Object ID with its client ID and secret.",
                      "The form keeps Create disabled until all of that is given: with Skip, no app picked, no vendor account ID, no client ID or secret, a client secret vault not in this resource group or not on Azure RBAC, or an access-policy vault for the key.",
                      "A rerun with the same destination name updates that destination in place: its fields are written again and a new family rule gets its own destination."],
        },
    }


def verify_queries() -> list[dict]:
    """DCRLogErrors from the step-by-step guide, then one query per table group of the data connector tile's status query
    (content/content.json connectorBase), with the tile's own Abstract-row filter. The token is filled with
    enabledNativeVendors (every lane deployed), so a lane's table is checked whether or not store-once is on."""
    out = [{"tables": ["DCRLogErrors"], "kql": manual.KQL_ERRORS, "applies_when": True, "expect": "no rows",
            "source": "tools/sentinel_guides/manual.py KQL_ERRORS", "verified": True}]
    base = json.loads((SOLUTION / "content/content.json").read_text())["variables"]["connectorBase"]
    segs = re.findall(r"\((?:union isfuzzy=true )?([A-Za-z0-9_, ]+?)(?: \| where (.+?))? \| project TimeGenerated\)", base)
    lanes_by_table = {}
    for r in lane_rows():
        for t in r["tables"]:
            lanes_by_table.setdefault(t, []).append(r["option"])
    for tables, cond in segs:
        tl = [t.strip() for t in tables.split(",")]
        opts = sorted({o for t in tl for o in lanes_by_table.get(t, [])})
        if tl == ["AbstractEventLogs_CL"]:
            when, opts = True, []
        elif not opts:
            continue
        else:
            when = {"sources": opts}
        row_marker = bool(re.search(r"AbstractEventId|CollectorHostName == 'Abstract'|SourceSystem == 'Abstract'", cond))
        src = ("union isfuzzy=true " + ", ".join(tl)) if len(tl) > 1 else tl[0]
        kql = f"{src}\n| where TimeGenerated > ago(1d)" + (f"\n| where {cond}" if cond else "") + "\n| summarize Rows = count() by Type"
        q = {"tables": tl, "kql": kql, "applies_when": when, "expect": "rows",
             "source": "content/content.json variables.connectorBase (the data connector tile's status query)", "verified": False,
             "row_marker": row_marker or tl == ["AbstractEventLogs_CL"]}
        if NATIVE_TOKEN in kql:
            q["page_fills"] = {NATIVE_TOKEN: "enabledNativeVendors"}
        if not q["row_marker"]:
            q["note"] = ("This table has no column that marks Abstract's rows; the tile's query checks that the lane is deployed. "
                         "Rows from Microsoft's own connector for this vendor are counted too.")
        out.append(q)
    return out


# =====================================================================================================================
# Content hub, ingestion modes, connectors, Abstract side
# =====================================================================================================================
def content_hub() -> tuple[list[dict], list[dict]]:
    vs_mod = families._forms()
    vs = vs_mod.VENDOR_SOLUTIONS
    gives = {}
    for s in pb_catalog.SOURCES:
        for o in s.options:
            if o.lane:
                gives.setdefault(o.lane, []).append({"source": s.name, "table": o.table, "gives": o.gives, "lights": list(o.lights)})
    dup = next(s for s in re.split(r"(?<=\.) ", _desc("nativeVendors")) if "arrives twice" in s)
    entries, gaps = [], []
    for r in lane_rows():
        o = r["option"]
        meta = vs[o]
        name = families.DISPLAY_NAMES.get(o) or meta.get("solution") or None
        hub = vs_mod.hub_solutions(o)
        sols = ([name] if name and o in families.DISPLAY_NAMES else [n for n, _ in hub])
        e = {"option": o, "label": meta["label"], "tables": r["tables"], "solutions": sols,
             "content_id": meta.get("contentId") or None, "content_ids": [i for _, i in hub if i],
             "name_source": "tools/sentinel_playbook/families.py DISPLAY_NAMES" if o in families.DISPLAY_NAMES else "build_forms.py VENDOR_SOLUTIONS",
             "gives": gives.get(o) or None, "gives_source": "tools/sentinel_playbook/catalog.py SOURCES (options with this lane)" if o in gives else None,
             "duplicate_warning": dup if name else None}
        if not name:
            gaps.append({"where": f"content_hub.{o}.solutions", "what": "No Content hub solution named in the repo for this lane; VENDOR_SOLUTIONS leaves it empty "
                         "and lanes.py says Microsoft's built-in ASIM parsers read the table."})
        if name and not e["content_id"]:
            gaps.append({"where": f"content_hub.{o}.content_id", "what": f"No contentId recorded for '{name}'"
                         + (" (build_forms.py: no Content hub package for it in the catalog read)" if o in ("aws-vpcflow",) else "") + "."})
        missing = [n for n, i in vs_mod.hub_solutions(o) if not i]
        if missing and name and e["content_id"]:
            gaps.append({"where": f"content_hub.{o}.content_ids", "what": f"No contentId recorded for {', '.join(missing)}."})
        if not e["gives"]:
            gaps.append({"where": f"content_hub.{o}.gives", "what": "What installing the solution gives (connector page, analytics rules, workbooks, parsers) is not recorded in the repo for this lane."})
        entries.append(e)
    return entries, gaps


def _cost_sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=\.) ", text) if re.search(r"\b(bill|billed|cost|costs|price|cheap|charged|free|allowance|limit|allowed|at most|cannot|only)\b", s, re.I)]


def ingestion_modes() -> list[dict]:
    t = _template()["parameters"]
    form = _form()
    out = []

    def how(param, manual_step, manual_note):
        f = form[param].form
        return {"template-portal": ("Form: " + " / ".join(f)) if f else settings_ref.NO_FORM,
                "template-cli": f'parameters file: "{param}": {{"value": ...}}', "template-powershell": f'parameters file: "{param}": {{"value": ...}}',
                "bicep": f'parameters file: "{param}": {{"value": ...}}',
                "manual-portal": f"step {manual_step}: {manual_note}", "manual-cli": f"step {manual_step}: {manual_note}",
                "manual-powershell": f"step {manual_step}: {manual_note}",
                **{k: ("abstract-sentinel's Data lake question in section 2, Settings" if param in ("lakeTableName", "lakeCategories") else
                       "not asked by abstract-sentinel, which keeps the template default; set it with --param solution.<name>=<value> or a parameters file imported in section 2") for k in MENU}}
    for v in t["customTablePlan"]["allowedValues"]:
        out.append({"id": f"table-plan-{v.lower()}", "what": f"AbstractEventLogs_CL on table plan {v}", "parameter": "customTablePlan", "value": v,
                    "stated": _desc("customTablePlan"),
                    "cost_or_limit": [s for s in _cost_sentences(_desc("customTablePlan")) if v in s] or "not stated",
                    "how": how("customTablePlan", "table", _components()["table"]["notes"][0])})
    for p, step in [("customTableRetentionDays", "table"), ("workspaceRetentionDays", "workspace"), ("lakeTableName", "lake-table"),
                    ("lakeCategories", "rule-main"), ("lakeRetentionDays", "lake-table")]:
        out.append({"id": p, "what": _first_sentence(_desc(p)), "parameter": p, "default": t[p].get("defaultValue"),
                    "limits": {k: t[p][k] for k in ("minValue", "maxValue") if k in t[p]},
                    "stated": _desc(p), "cost_or_limit": _cost_sentences(_desc(p)) or "not stated",
                    "how": how(p, step, "see the step's More detail")})
    return out


def connectors() -> list[dict]:
    return [
        {"id": "abstract-tile", "what": "The Abstract data connector tile, Abstract Security, that this solution installs. "
                                       "It does not collect anything: its status counts Abstract rows in the tables the routes write.",
         "stated": _desc("deployDataConnectors"),
         "install": {"template-portal": "Form: " + " / ".join(_form()["deployDataConnectors"].form), "template-cli": "deployDataConnectors true (default)",
                     "template-powershell": "deployDataConnectors true (default)", "bicep": "deployDataConnectors true (default)",
                     "manual-portal": "step content-connector", "manual-cli": "step content-connector", "manual-powershell": "step content-connector"},
         "file": "data-connector.json"},
        {"id": "microsoft-vendor-connectors", "what": "Microsoft's own data connectors, installed with a vendor's Content hub solution. "
                                                      "For a vendor Abstract sends through a lane, do not connect them as well.",
         "stated": next(s for s in re.split(r"(?<=\.) ", _desc("nativeVendors")) if "arrives twice" in s),
         "install": {k: "step content-hub (install the solution; leave its connector unconnected)" for k in METHODS}},
        {"id": "abstract-destination", "what": "The Azure Sentinel Destination in the Abstract console: the integration that sends Abstract's events to a "
                                               "Data Collection Rule. One per rule.",
         "install": {k: "steps abstract-settings, abstract-destination and abstract-route" for k in METHODS}},
    ]


def manifest() -> dict:
    snap = json.loads(MANIFEST_SNAPSHOT.read_text())
    return snap


def abstract_side() -> dict:
    snap = manifest()
    where = {"client_id": "Microsoft Entra admin center › App registrations › the app › Overview › Application (client) ID",
             "client_secret": "The value stored when the secret was created (Key Vault › Objects › Secrets › abstract-sentinel-client-secret › Show Secret Value)",
             "tenant_id": "Microsoft Entra admin center › Overview › Tenant ID",
             "data_collection_rule_id": "Monitor › Data Collection Rules › the rule › Overview › JSON View › immutableId (starts with dcr-); template output dataCollectionRuleImmutableId",
             "data_collection_endpoint": "Monitor › Data Collection Endpoints › abstract-dce › Overview › Logs Ingestion; template output dataCollectionEndpointUrl",
             "log_stream_name": "Custom-AbstractEventLogs_CL; template output logStreamName"}
    fields = []
    for st in snap["manifest"]["configuration"]:
        for f in st["fields"]:
            fields.append({"step": st["label"], "label": f["label"], "key": f["key"], "type": f["type"], "mandatory": f["mandatory"],
                           "description": f["description"], "where_in_azure": where[f["key"]]})
    return {
        "integration": snap["manifest"]["name"], "manifest": {"id": snap["manifest"]["id"], **{k: snap[k] for k in ("version", "sha256", "read_on")}},
        "console_path": "Pipelines › Integrations › Available › Azure Sentinel Destination",
        "fields": fields,
        "destinations": "One destination per Data Collection Rule: abstract-dcr, and abstract-dcr-<family> for each lane family rule. "
                        "Each gets the same client ID, secret, tenant ID, endpoint and stream name, and its own rule ID.",
        "routing": "Route each source to the destination of the rule its lane runs on; a source with no lane goes to abstract-dcr. "
                   + _readme_line(66),
        "store_raw_events": [r["option"] for r in lane_rows() if reads_raw(r["option"])],
        "lane_key": _desc("matchLaneKey"),
    }


def refresh_manifest() -> Path:
    raw = MANIFEST_LIVE.read_bytes()
    m = json.loads(raw)
    MANIFEST_SNAPSHOT.write_text(json.dumps({
        "path": "abstract-integrations/microsoft/azure_sentinel_destination/manifest.json", "version": m.get("version"),
        "sha256": hashlib.sha256(raw).hexdigest(), "read_on": __import__("datetime").date.today().isoformat(),
        "manifest": m}, indent=2) + "\n")
    return MANIFEST_SNAPSHOT


# =====================================================================================================================
# Build
# =====================================================================================================================
COPIED = {"template", "script"}   # copied byte for byte: their markers are their own


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


_SEP = "\x01"
_SEG = r"(?:\((?:client|IAM|principal|tenant|US|Preview)\)|<b>[^<]*</b>|<code>[^<]*</code>|<i>[^<]*</i>|&[a-z#0-9]+;|\.(?=[\w<])|[^\x01<>:;,().&])+"
PATH_RX = re.compile(_SEG + "(?:" + _SEP + _SEG + ")+")


def mark_paths(text: str) -> str:
    """A click path is typed 'A › B › C' (or 'A > B > C' in the template's descriptions): mark its separators."""
    return text.replace(" › ", _SEP).replace(" > ", _SEP).replace(" &gt; ", _SEP)


def split_path(run: str) -> tuple[str, list[str]]:
    """(the words before the path, its segments). The first segment starts at its first bold or code name when it has one."""
    segs = [x.strip() for x in run.split(_SEP)]
    lead = ""
    mt = re.search(r"<(b|code)>", segs[0])
    if mt and mt.start() > 0:
        lead, segs[0] = segs[0][:mt.start()], segs[0][mt.start():]
    elif not mt and re.match(r"[a-z]", segs[0]) and len(segs) > 1:   # words that end a sentence, not a place in the portal
        lead, segs = segs[0] + ", then ", segs[1:]
    return lead, segs


# A click path names places in the portal. Words of the sentence around it are not part of it: "Logs › Functions lists X" is the
# path Logs › Functions, then "lists X"; "You find it under Monitor › Data Collection Rules" starts at Monitor.
TAIL_RX = re.compile(r"\s+(?=(?:lists?|shows?|opens?|after|and reopen|and in|for rules|is reset|in Abstract|copy)\b)")
HEAD_RX = re.compile(r"^(?P<lead>.*\b(?:under|in|from|with|checking|check|for|to)\s+)(?=(?:<[bi]>|<code>)?(?:Log Analytics|Microsoft|Monitor\b|Key vaults?\b|Logic app|Pipelines|Content hub|"
                     r"Automation\b|Data Collection Rules|Entra|Resource groups|Dashboards|Investigation|Analytics\b|this group|AbstractEventLogs))", re.S)


def trim_path(segs: list[str]) -> tuple[str, list[str], str]:
    """(words before, the path's own names, words after) for the segments of a path."""
    head = tail = ""
    mt = HEAD_RX.match(segs[0])
    if mt:
        head, segs = mt.group("lead"), [segs[0][mt.end("lead"):]] + segs[1:]
    parts = TAIL_RX.split(segs[-1], maxsplit=1)
    if len(parts) == 2 and parts[0].strip():
        segs, tail = segs[:-1] + [parts[0]], " " + parts[1]
    return head, segs, tail


def click_paths(text: str) -> list[list[str]]:
    """Every click path in a click, as a list of its segments (plain text)."""
    return [[re.sub(r"<[^>]+>", "", html.unescape(x)) for x in trim_path(split_path(mt.group(0))[1])[1]] for mt in PATH_RX.finditer(mark_paths(text))]


def unverified(model: dict) -> list[str]:
    out = []
    for s in model["steps"]:
        for meth, v in s["do"].items():
            if not v.get("verified", True):
                out.append(f"steps.{s['id']}.do.{meth}")
        prep = (s.get("template_does") or {}).get("prepare")
        if prep and not prep.get("verified", True):
            out.append(f"steps.{s['id']}.template_does.prepare")
        for q in s.get("queries", []):
            if q.get("verified") is False:
                out.append(f"steps.{s['id']}.queries.{'+'.join(q['tables'])}")
    return out


def build(out: Path = OUT) -> Path:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    build_files(out / "files")
    S = steps()
    files = {}
    for fid, meta in sorted(FILE_TEXT.items()):
        p = out / "files" / fid
        entry = dict(meta)
        if meta.get("assembled"):
            entry.update({"sha256": None, "bytes": None})
        else:
            assert p.is_file(), fid
            text = p.read_bytes()
            marks = [] if meta["category"] in COPIED else sorted(set(re.findall(r"__[A-Z][A-Z_]+__", text.decode("utf-8", "replace"))) - set(meta.get("page_fills", {})))
            entry.update({"sha256": hashlib.sha256(text).hexdigest(), "bytes": len(text), "shell_placeholders": marks})
        entry["used_by"] = [s["id"] for s in S if any(d["file"] == fid for d in s["downloads"])]
        files[fid] = entry
    hub, gaps = content_hub()
    model = {
        "schema_version": 1,
        "title": "Set up Abstract in Microsoft Sentinel",
        "generated_by": "python -m tools.sentinel_walkthrough.model",
        "methods": METHODS, "method_groups": {"manual": MANUAL, "template": TEMPLATED, "menu": MENU}, "phases": PHASES,
        "questions": questions(), "default_answers": default_answers(), "param_map": param_map(),
        "steps": S, "files": files, "assembly": assembly(),
        "content_fills": {"tokens": {NATIVE_TOKEN: "compact JSON array of lane names", ASIM_TOKEN: "true or false"},
                          "values": {"parserNativeVendors": "main.bicep parserNativeVendors: the main rule's lanes when store-once and excludeNativeVendorsFromAsim are both on, plus every family rule's lanes (lane names, precedence order)",
                                     "enabledNativeVendors": "every enabled lane name, precedence order",
                                     "parserReadsAsim": "enableAsim and store-once and at least one ASIM route"},
                          "json_files": "Replace inside the parsed JSON strings, then serialise with two-space indentation.",
                          "rule_files": "Also set properties.enabled to whether the rule's id is in options.enabledAnalyticsRules."},
        "content_hub": hub, "ingestion_modes": ingestion_modes(), "connectors": connectors(), "abstract_side": abstract_side(),
        "proof": {"template_mirror": _arm_proof().get("mirror_note"), "manual_guide": "tools/sentinel_guides/manual_proof_ps.json",
                  "template_guide": "tools/sentinel_guides/arm_proof.json", "components": "tools/sentinel_playbook/manual_proof.json"},
    }
    model["gaps"] = gaps
    model["unverified"] = unverified(model)
    (out / "walkthrough.json").write_text(json.dumps(model, indent=2, ensure_ascii=False) + "\n")
    return out / "walkthrough.json"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the Sentinel walkthrough content model.")
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--refresh-manifest", action="store_true", help="re-read the destination manifest (read only) into destination_manifest.json")
    a = ap.parse_args(argv)
    if a.refresh_manifest:
        print(refresh_manifest())
    print(build(a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
