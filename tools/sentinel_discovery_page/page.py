"""The Sentinel Discovery page: docs/public/sentinel-discovery/index.html, its downloads and its pictures.

    python -m tools.sentinel_discovery_page.page

One read-only inventory of a Microsoft Sentinel workspace, two ways to run it: the Deploy to Azure form (it deploys
templates/azure/azure-destination-sentinel-discovery) and the installer abstract-sentinel at its Discovery section, started
with one line in PowerShell or Bash. The page has a title and one sentence, two method cards, that method's numbered steps (each
with a short why, actions, downloads, Done when and a closed More detail), Check it worked, and a closed Reference.

It reuses the Sentinel playbook's look: the kit's two sheets through tools.sentinel_walkthrough.page.kit_css(), its
page.css, its fonts and its wording gate. A command block is printed only when tools/sentinel-discovery/proof.json holds
a passing run of the exact text; a method whose blocks have no proof is left off the page.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import quote

import yaml

from tools.sentinel_discovery_page import blocks as B, files as F
from tools.sentinel_walkthrough import page as W
from tools.templates import homes

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = F.OUT
SHOTS = HERE / "shots"   # captured for this page
E = html.escape
PUBLIC_SITE = homes.guide_site("sentinel-discovery")  # tools/templates/homes.json
ALLOWED_HOSTS = W.ALLOWED_HOSTS
MIRROR = "".join(homes.raw_folder_parts("templates/azure/azure-destination-sentinel-discovery"))
DEPLOY_BUTTON = ("https://portal.azure.com/#create/Microsoft.Template/uri/" + quote(MIRROR + "azuredeploy.json", safe="")
                 + "/createUIDefinitionUri/" + quote(MIRROR + "createUiDefinition.json", safe=""))
TITLE = "Sentinel Discovery"
LEDE = ("An inventory of one Microsoft Sentinel workspace, its tables and volumes, connectors, collection rules, agents, detections and settings, "
        "written to files you keep. It reads, and changes nothing.")
# Words this page must not use, beyond the playbook's own gate: internal names and other pipeline vendors.
INTERNAL = re.compile(r"\blanes?\b|catch-all|data plane|\bproof\b|\bpassed\b|\bscratch\b|Edge Delta|Tenzir|Observo|Calyptia|"
                      r"Fluent ?Bit|Fluentd|Vector\.dev|Logstash|Kafka|Splunk|Sumo Logic|Datadog", re.I)

METHODS = [   # value, hash, card title, card line
    ("form", "deploy-to-azure", "Deploy to Azure", "Most teams. A portal form with help on every field. Nothing to install, and the report lands in a storage account you own."),
    ("installer", "installer", "Guided installer (abstract-sentinel)", "One line in Azure Cloud Shell, PowerShell or Bash, opens the installer at its Discovery section: "
     "the inventory, the SOC assessment, the report and the export, each with a preview before any change."),
]
METHOD_BLOCKS = {"form": [], "installer": ["installer-bash", "installer-ps"]}
# Links to the methods the earlier page offered: each now opens the method that replaced it.
OLD_HASHES = {"azure-cli": "deploy-to-azure", "powershell": "installer", "menu-cli": "installer", "menu-powershell": "installer"}
INST = "installer"
PIECES = json.loads((REPO / "templates/azure/_pieces/azure-destination-sentinel-discovery/catalog.json").read_text())
_WB = next(p for p in PIECES["pieces"] if p["id"] == "inventory-workbook")
ASSESS_BTN = next(p["button"] for p in json.loads((REPO / "templates/azure/_pieces/azure-destination-sentinel-solution/catalog.json").read_text())["pieces"] if p["id"] == "workbook-assessment")
PIECE_BTN = (f'<a class="btn ghost deploybtn" href="{html.escape(_WB["button"])}" target="_blank" rel="noopener">Deploy the workbook to Azure</a> '
             "opens a short portal form that saves it on the workspace you pick; or paste it by hand:")


def tpl() -> dict:
    return yaml.safe_load((F.TEMPLATE / "template.yml").read_text())


# ---------------------------------------------------------------------------------------------------------------------
# small pieces
# ---------------------------------------------------------------------------------------------------------------------
def where(*segs: str) -> str:
    """A click path as the kit's chips; the separator is drawn, never typed."""
    return ('<span class="where inl">' + '<span class="sep" aria-hidden="true"></span>'.join(f"<span>{s}</span>" for s in segs) + "</span>")


class Ctx:
    def __init__(self, draft: bool = False):
        self.draft = draft   # a local preview only: prints blocks that have no run yet; build() never writes it to OUT
        self.proof = B.load_proof()
        self.shots: dict[str, Path] = {}
        self.methods = [mm for mm in METHODS if all(B.proven(b, self.proof) for b in METHOD_BLOCKS[mm[0]])]
        self.hidden = [mm[0] for mm in METHODS if mm not in self.methods]

    def block(self, bid: str) -> str:
        b = B.BLOCKS[bid]
        if b["method"] in self.hidden:   # a method left off the page: its blocks are never printed
            return ""
        if not B.proven(bid, self.proof) and not self.draft:
            raise SystemExit(f"block {bid} has no passing run in {B.PROOF.relative_to(REPO)}; run tools.sentinel_discovery_page.lab")
        return W.code(b["code"], b["shell"])

    def fig(self, name: str, caption: str) -> str:
        src = SHOTS / name
        if not src.is_file():
            return ""
        self.shots[name] = src
        return (f'<figure class="shot"><button class="zoom" type="button" data-src="shots/{E(name)}" aria-label="{E(caption)}">'
                f'<img src="shots/{E(name)}" alt="{E(caption)}" loading="lazy"></button><figcaption>{E(caption)}</figcaption></figure>')


def dls(names: list[str]) -> str:
    rows = []
    for n in names:
        what = "Every file on this page in one folder, sentinel-discovery." if n == F.ZIP else F.FILES[n][1]
        rows.append(f'<li><a class="dl" href="files/{E(n)}" download>{E(n)}</a><span>{E(what)}</span></li>')
    return '<div class="files"><p class="fh"><b>Downloads</b></p><ul class="dls">' + "".join(rows) + "</ul></div>"


def acts(items: list[str]) -> str:
    return '<ol class="qacts">' + "".join(f"<li>{x}</li>" for x in items) + "</ol>"


# ---------------------------------------------------------------------------------------------------------------------
# the steps: id, methods, title, why, body(ctx), done when, more(ctx)
# ---------------------------------------------------------------------------------------------------------------------
def roles_deploy() -> str:
    return W.table(["Role", "Where", "Why"], [
        ["Owner, or Contributor plus Role Based Access Control Administrator", "The resource group you deploy into, and the workspace's resource group",
         "Create the resources, and give the discovery identity its read roles."],
        ["The same", "The workspace's subscription, when you keep Reader on the workspace's subscription ticked",
         "Give the identity Reader there, so it can list collection rules, endpoints, workbooks and playbooks."],
    ])


def roles_script() -> str:
    return W.table(["Role", "Where", "Why"], [
        ["Microsoft Sentinel Reader", "The workspace's resource group", "Read rules, connectors, content and settings."],
        ["Log Analytics Reader", "The workspace's resource group", "Run the read queries on the workspace's tables."],
        ["Reader", "Each subscription with collection rules, endpoints, workbooks or the sending servers", "List those resources. Without it they are recorded as not read."],
        ["Global Reader in Microsoft Entra ID (optional)", "The tenant", "Licence counts and the app-registration setting. Leave it out with -SkipEntra."],
    ])


def step_before(ctx: Ctx) -> dict:
    return {"id": "before", "m": f"form {INST}", "title": "Check who can run it",
            "why": "The inventory changes nothing, but the account that starts it needs the roles below.",
            "body": (f'<div data-m="form">{roles_deploy()}<p>The subscription must have the <code>Microsoft.ContainerInstance</code> '
                     "resource provider registered: the two scripts run in short-lived containers.</p></div>"
                     f'<div data-m="{INST}">{roles_script()}<p>That is enough to run the inventory in Cloud Shell. To run it inside Azure instead, you also need '
                     "Owner, or Contributor plus Role Based Access Control Administrator, on a resource group for the run. The installer's Setup checks "
                     "list the roles you hold. If a role is missing, the inventory keeps going and names the role that would fill the gap.</p></div>"),
            "done": ('<span data-m="form">You hold Owner, or Contributor plus Role Based Access Control Administrator, on both resource groups.</span>'
                     f'<span data-m="{INST}">You hold Microsoft Sentinel Reader and Log Analytics Reader on the workspace\'s resource group.</span>'),
            "more": ("<p>The template gives its own identity Reader, Microsoft Sentinel Reader and Log Analytics Reader on the workspace's resource group, "
                     "Storage Blob Data Contributor on the output container alone, and, when you leave it on, Reader on the workspace's subscription. "
                     "The identity cannot hold a Microsoft Entra role, so the template run leaves out the licence counts and the app-registration setting.</p>"
                     "<p>Every permission, and why it is needed, is in the Reference.</p>")}


def step_form_deploy(ctx: Ctx) -> dict:
    shots = (ctx.fig("form-trust.webp", "The prompt the portal shows before the form. Select Yes, I trust the authors.")
             + ctx.fig("form-basics.webp", "Basics: a resource group for the discovery, the region and the setup depth.")
             + ctx.fig("form-workspace.webp", "Workspace: the Sentinel workspace to read, picked from this subscription.")
             + ctx.fig("form-read.webp", "What to read: the look-back window, and two boxes that leave out the text of your rules and queries.")
             + ctx.fig("form-output.webp", "Output: the inventory workbook, opening the report, Reader on the subscription, and sending a copy to Abstract, which is off."))
    body = (f'<p><a class="btn" href="{E(DEPLOY_BUTTON)}" target="_blank" rel="noopener">Deploy to Azure</a></p>'
            + acts(["Select <b>Deploy to Azure</b> above. The portal opens the form in a new tab.",
                    "The portal asks <b>Do you trust the authors code?</b> Select <b>Yes, I trust the authors</b>. The form then shows its own tabs and help.",
                    "<b>Basics</b>: choose the subscription. Under <b>Resource group</b>, select <b>Create new</b> and name a group for the discovery, for example <code>sentinel-discovery</code>. A group of its own makes cleanup one step. Choose a region.",
                    "<b>Workspace</b>: pick the workspace under <b>Workspace to read</b>. If it is not listed, choose <b>Another subscription</b> and pick the subscription, the resource group and the workspace.",
                    "<b>What to read</b>: keep the 30-day <b>Look-back window</b>. To leave the text of your own queries out of the files, tick <b>Leave out analytics rule KQL</b> and <b>Leave out function and hunting KQL</b>.",
                    "<b>Output</b>: keep <b>Install the inventory workbook</b>, <b>Let me open the report</b> and <b>Reader on the workspace's subscription</b> ticked. Leave <b>Send a copy to Abstract</b> clear unless you agreed to send it.",
                    "<b>Run</b>: there is nothing to set.",
                    "<b>Review + create</b>: wait for validation to pass, then select <b>Create</b>."])
            + (f'<div class="figs">{shots}</div>' if shots else ""))
    return {"id": "form-deploy", "m": "form", "title": "Deploy with the form",
            "why": "The form creates an identity, a storage account and two short scripts in your subscription, and runs the inventory from there.",
            "body": body,
            "done": "The deployment shows <b>Your deployment is complete</b>. Expect 5 to 15 minutes; most of it is waiting for the role assignments to take effect.",
            "more": ("<p>Behind the button is the same <code>azuredeploy.json</code> and <code>createUiDefinition.json</code> you can download here. "
                     "The button loads them from Abstract's public template repository; nothing is fetched while the deployment runs.</p>"
                     "<p>With <b>Setup depth</b> at <b>Show every setting</b>, the form also shows the sender breakdown window, the number of tables to profile, the storage account name, the role wait and how long Azure keeps the script logs.</p>"
                     "<p>To run the inventory again later, deploy again with the same values. Each run writes a new folder.</p>"),
            "downloads": ["azuredeploy.json", "createUiDefinition.json"]}


def step_outputs(ctx: Ctx) -> dict:
    out_shot = ctx.fig("deploy-outputs.webp", "The deployment's Outputs: areas read, read errors and the address of the report.")
    return {"id": "outputs", "m": "form", "title": "Read the outputs",
            "why": "The outputs say how much of the workspace was read and where the report is.",
            "body": (f'<div data-m="form">{acts(["In the finished deployment, select " + where("Outputs") + "."])}</div>'
                     + (f'<div class="figs" data-m="form">{out_shot}</div>' if out_shot else "")),
            "done": "<code>areasRead</code> shows how many areas were read completely, and <code>reportBlobUrl</code> ends in <code>report.html</code>.",
            "more": ("<p><code>readErrors</code> counts the reads that failed and <code>readsRefused</code> the ones refused for a missing role. The portal shows a 0 in these as an empty box. "
                     "Each one is listed, with the role that would grant it, in <code>read_errors.csv</code> next to the report.</p>"
                     "<p>Every output is described in the Reference.</p>")}


def step_report(ctx: Ctx) -> dict:
    s1 = ctx.fig("storage-run.webp", "The run's folder in the storage account: the report, the zip, the CSV files and the read errors.")
    s2 = ctx.fig("report.webp", "The report opens in any browser and needs no network access.")
    return {"id": "report", "m": "form", "title": "Open the report",
            "why": "report.html is the inventory in one self-contained page; the zip beside it holds the same data as CSV files.",
            "body": (f'<div data-m="form">' + acts([
                "Open the storage account named in the outputs, then " + where("Containers", "sentinel-discovery", "runs") + ", your workspace, and the run's timestamp.",
                "If the portal says you lack permission, set <b>Authentication method</b> to <b>Microsoft Entra user account</b> at the top of the container.",
                "Select <code>report.html</code>, then <b>Download</b>, and open the file in a browser."]) + "</div>"
                     + (f'<div class="figs">{s1}{s2}</div>' if s1 or s2 else "")),
            "done": "<code>report.html</code> opens and names your workspace at the top.",
            "more": run_folder_table()}


def run_folder_table() -> str:
    return ("<p>Each run writes one folder, <code>runs/&lt;workspace&gt;/&lt;timestamp&gt;</code>, in the container <code>sentinel-discovery</code>:</p>"
            + W.table(["File", "What it holds"], [
                ["<code>report.html</code>", "The report: workspace at a glance, every table with its volume, plan and list cost, connectors, collection rules, agents, CEF and Syslog senders, detections and what reads each table, and what could not be read."],
                ["<code>inventory.zip</code>", "Every file below in one zip. This is the file to send if you choose to."],
                ["<code>csv/*.csv</code>", "One file per area, with fixed column names."],
                ["<code>summary.json</code>", "Totals, the status of each area, and the API versions used."],
                ["<code>read_errors.csv</code>", "Everything that could not be read, why, and the role that would grant it."],
                ["<code>prices.json</code>, <code>report.log</code>", "The list prices the report used, and the report script's log."],
            ]) + "<p>Shared-key access is off on the storage account, so you need a blob data role on the container to open the files. "
                 "<b>Let me open the report</b> gives you Storage Blob Data Reader there.</p>")


def tabs(panes: list[tuple[str, str]]) -> str:
    """Two ways to start the same thing, as tabs: the first is open."""
    bar = "".join(f'<button type="button" role="tab" data-i="{i}" aria-selected="{str(i == 0).lower()}">{E(t)}</button>' for i, (t, _) in enumerate(panes))
    body = "".join(f'<div class="pane" data-i="{i}"{"" if i == 0 else " hidden"}>{h}</div>' for i, (_, h) in enumerate(panes))
    return f'<div class="mtabs"><div class="tabs" role="tablist">{bar}</div>{body}</div>'


def figs(*items: str) -> str:
    got = "".join(x for x in items if x)
    return f'<div class="figs">{got}</div>' if got else ""


def step_inst_start(ctx: Ctx) -> dict:
    start = ctx.fig("installer-start.webp", "abstract-sentinel opened at Discovery, with the same items from PowerShell and from Bash.")
    return {"id": "inst-start", "m": INST, "title": "Start abstract-sentinel at Discovery",
            "why": "One line installs abstract-sentinel in your Cloud Shell and opens its Discovery section.",
            "body": ("<p>In the Azure portal, select <b>Cloud Shell</b> in the top bar. Run the line for the shell you chose:</p>"
                     + tabs([("PowerShell", ctx.block("installer-ps")), ("Bash", ctx.block("installer-bash"))])
                     + acts(["Press <b>S</b> for Settings. Pick the <b>Subscription</b>, the <b>Resource group</b> of your Sentinel workspace and the <b>Workspace</b>. Press <b>W</b> to save, then <b>B</b> to go back."])
                     + figs(start)),
            "done": "The Discovery section lists its six items, from Run the inventory here to Sentinel inventory workbook, and the line above it names your workspace.",
            "more": ("<p>Cloud Shell is already signed in. On your own machine, sign in to Azure before you start (<code>az login</code>, or "
                     "<code>Connect-AzAccount</code> in PowerShell). Once installed, the tool starts as <code>abstract-sentinel</code>; "
                     "<code>abstract-sentinel help</code> lists every command and option.</p>"
                     "<p>Every menu item is also a command, for a script or a pipeline: <code>abstract-sentinel discovery inventory --workspace &lt;name&gt;</code> "
                     "runs the inventory here, and <code>abstract-sentinel discovery deploy</code> runs it inside Azure. "
                     "<code>--what-if</code> previews, <code>--non-interactive</code> and <code>--yes</code> run without questions.</p>"
                     "<p><b>Microsoft Defender incidents.</b> <code>abstract-sentinel diagnose --defender</code> lists the latest Defender incidents and alerts that name Abstract. "
                     "It reads them and changes nothing. It signs in as the Abstract app, which needs two Microsoft Graph application permissions with admin consent: "
                     "<code>SecurityIncident.Read.All</code> and <code>SecurityAlert.Read.All</code>. It needs nothing wider.</p>")}


def step_inst_inventory(ctx: Ctx) -> dict:
    run = ctx.fig("installer-inventory.webp", "Run the inventory here: the window it reads, the folder it writes and how many files are in it.")
    wi = ctx.fig("installer-azure-what-if.webp", "Run the inventory inside Azure: the preview lists what the run would create before anything changes.")
    return {"id": "inst-inventory", "m": INST, "title": "Run the inventory",
            "why": "The inventory reads the workspace and changes nothing in it. Run it in Cloud Shell, or inside Azure for an HTML report as well.",
            "body": (acts(["Choose <b>1</b>, <b>Run the inventory here</b>, then <b>Run</b>. It takes a few minutes and writes one folder of CSV files, with <code>summary.json</code> and <code>read_errors.csv</code>.",
                           "For the HTML report of the inventory, run it inside Azure instead, in a resource group of its own. Leave the menu with <b>Q</b> and run <code>abstract-sentinel discovery deploy --resource-group sentinel-discovery "
                           "--workspace-group &lt;the workspace's group&gt; --workspace &lt;name&gt;</code>. Read the preview, then confirm. The run takes 5 to 15 minutes.",
                           "To download that report, run <code>abstract-sentinel discovery report --resource-group sentinel-discovery</code>."])
                     + figs(run, wi)),
            "done": "The installer prints OK, with the number of files and the folder it wrote.",
            "more": ("<p>The CSV files are the same from both ways. The run inside Azure keeps them in a storage account you own, with <code>report.html</code> beside them.</p>"
                     "<p>When you are done with a run inside Azure, run <code>abstract-sentinel discovery remove --resource-group sentinel-discovery</code>. It previews, asks you to type the group's name, then removes the identity's roles "
                     "and deletes that resource group. It refuses a group that holds anything else.</p>")}


def step_inst_assessment(ctx: Ctx) -> dict:
    run = ctx.fig("installer-assessment.webp", "Run the SOC assessment queries: each query with the rows it returned. A query with no rows says what that means.")
    cmp = ctx.fig("installer-compare.webp", "The comparison report's View what it does: what it reads, where it writes assessment.html and assessment.json, and what it needs.")
    return {"id": "inst-assessment", "m": INST, "title": "Run the assessment and open the report",
            "why": "The assessment queries score the workspace: rules, incidents, cost, data that arrives unparsed, and gaps in collection.",
            "body": (acts(["Choose <b>2</b>, <b>Run the SOC assessment queries</b>, then <b>Run</b>. Like the inventory, they read and change nothing, and take about 2 to 4 minutes. Each query writes a JSON file, "
                           "and a CSV file when it returned rows, to an assessment folder.",
                           *comparison_actions()])
                     + figs(run, cmp)),
            "done": "The installer prints each query with its rows, then the compare folder that holds assessment.html and assessment.json.",
            "more": ("<p>The file names say what each query covers: <code>a-</code> for the inventory, the scorecard and Source coverage (<code>a-cov-</code>), <code>d-</code> for detections, <code>c-</code> for cost, <code>o-</code> for operations.</p>"
                     + comparison_detail())}


def comparison_actions() -> list[str]:
    """The comparison report, in this one place: what to choose, what it needs and where its files are. Nothing else on the page says it.
    Written for abstract-sentinel 1.2.0, measured over five runs on the lab workspace (compare 103 to 535 s, assessment 135 to 248 s)."""
    return ["Choose <b>3</b>, <b>Assessment and comparison report (HTML and JSON)</b>, then <b>Run</b>. From a command line, run "
            "<code>abstract-sentinel discovery compare</code>. It takes about 2 to 4 minutes, longer on a busy workspace.",
            "Wait for the installer to print the folder it wrote: <code>abstract-sentinel-discovery/compare-&lt;date and time&gt;</code>.",
            "Open the files: in Cloud Shell, select " + where("Manage files", "Download") + " and enter the path the installer printed."]


def comparison_detail() -> str:
    return ("<p>The report puts the assessment beside the inventory, as <code>assessment.html</code> to read and <code>assessment.json</code> to keep or send. "
            "It reads the same queries as the four workbooks, with the analytics rules, hunting queries and automation rules. "
            "Its Source coverage section holds what the next step shows in the workbook, and adds the analytics rules and hunting queries that read each source.</p>"
            "<p>It needs Python 3.9 or later, which Cloud Shell has, and the Azure CLI signed in with its log-analytics and resource-graph extensions. A missing extension does not stop the report: the Azure CLI may add it on its own, and otherwise the warning gives the <code>az extension add</code> command to run. "
            "Without Python the installer says how to get it, then still runs and saves every assessment query; run the item again once Python is installed.</p>"
            "<p>The folder <code>abstract-sentinel-discovery</code> is under the folder you give with <code>--report-dir</code>, or else in the folder you started the installer from.</p>")


def step_coverage(ctx: Ctx) -> dict:
    shots = (ctx.fig("coverage-cards.webp", "Source coverage: how many sources use generic ingestion, their volume, the share of rows left unparsed, and a card for each source with its value score.")
             + ctx.fig("coverage-table.webp", "The same sources as a table, ranked, with the unparsed share, and the users and hosts each one touches.")
             + ctx.fig("coverage-gaps.webp", "Collection gaps: sources that send part of their events, and hosts that send no logs."))
    return {"id": "coverage", "m": f"form {INST}", "title": "Read your source coverage",
            "why": "Source coverage shows the sources that reach Sentinel with no vendor connector, how much of their data is parsed, and what is missing.",
            "body": (acts(["Open the workbook <b>Abstract Security for Microsoft Sentinel: Discovery &amp; Assessment</b>. If you do not have it: "
                           f'<a class="btn ghost deploybtn" href="{E(ASSESS_BTN)}" target="_blank" rel="noopener">Deploy the workbook to Azure</a> It works on any Sentinel workspace, with or without Abstract.',
                           "At the top, set <b>Workspace</b> and <b>Time range</b>.",
                           "Select the tab <b>Source coverage</b>.",
                           "Start with the cards. The higher the score, the more there is to gain: it adds up the source's volume (35), the share of its rows that is unparsed (35), and the users and hosts it touches (30).",
                           "Read <b>Collection gaps</b>. A source that sends allowed traffic and no blocked traffic, or a host that sends no logs, is a blind spot to fix at the source.",
                           "Read <b>Custom tables on the retired HTTP Data Collector API</b>. Plan to move each table it lists."])
                     + f'<div class="figs">{shots}</div>'),
            "done": "The tab lists your sources, or says that no source uses generic ingestion.",
            "more": ("<p><b>Generic ingestion</b> means CEF in CommonSecurityLog, Syslog, forwarded Windows events in WindowsEvent, and custom tables. Each source is named by the vendor and product its own rows carry.</p>"
                     "<p><b>Unparsed</b> means the user, the action and the outcome are all empty, so rules that need them cannot match. <b>Event types unknown</b> means the action is not parsed, so the tab cannot tell which kinds of events arrive.</p>"
                     "<p><b>Joins your identity and asset data</b> shows whether a source's users and hosts match your sign-in, asset or watchlist data.</p>"
                     "<p>For tables nobody queries, and gaps against MITRE ATT&amp;CK, see SOC optimization in the Defender portal. Data stored twice is on the Cost &amp; Value workbook, tab Duplicate data.</p>"
                     "<p>The workbook's other tabs are Inventory, SOC scorecard and Portability.</p>" + figs(ctx.fig("scorecard.webp", "The same workbook, tab SOC scorecard: each check with its value, its score and the next step.")))}


def step_inst_export(ctx: Ctx) -> dict:
    s = ctx.fig("installer-export.webp", "Export the Discovery results: the tool names the zip it wrote.")
    return {"id": "inst-export", "m": INST, "title": "Export the results",
            "why": "One zip holds the inventory and the assessment, ready to keep or to send.",
            "body": acts(["Choose <b>4</b>, <b>Export the Discovery results</b>, then <b>Run</b>. It names the zip it wrote.",
                          "In Cloud Shell, select " + where("Manage files", "Download") + " and enter that name."]) + figs(s),
            "done": "The zip is on your machine.",
            "more": "<p>Each run keeps its own folder, named with its date and time, so an earlier one stays until you delete it. The zip takes every run in the folder.</p>"}


def step_workbook(ctx: Ctx) -> dict:
    s = ctx.fig("workbook.webp", "The inventory workbook the template installs, on its Tables and volume tab.")
    return {"id": "workbook", "m": f"form {INST}", "title": "Open the inventory workbook (optional)",
            "why": "The workbook shows volumes, cost, connectors, collection rules and agents live in Sentinel, and can be installed on its own.",
            "body": (f'<div data-m="form"><p><b>Installed by the template.</b> With <b>Install the inventory workbook</b> on (the default), open the discovery '
                     "resource group, select the Azure Workbook resource <b>Sentinel inventory (&lt;workspace&gt;)</b>, then " + where("Workbook") + " in its menu. "
                     "It is attached to your workspace and reads from it. Being in the discovery resource group, it is not listed under My workbooks in Microsoft Sentinel.</p></div>"
                     f'<div data-m="{INST}"><p><b>From the installer.</b> In Discovery, choose <b>6</b>, <b>Sentinel inventory workbook</b>, then <b>Create</b>. It saves the workbook, pointed at your workspace, '
                     "in the workspace's resource group, under Workbooks, My workbooks.</p></div>"
                     "<p><b>On its own, on any workspace.</b> " + PIECE_BTN + "</p>"
                     + acts(["To install it on its own, on any workspace: in Microsoft Sentinel select " + where("Workbooks", "Add workbook", "Edit", "Advanced editor") + ".",
                             "Choose <b>Gallery Template</b>, paste the contents of <code>Sentinel-Inventory-Workbook.json</code>, and select <b>Apply</b>, then <b>Save</b>."])
                     + (f'<div class="figs">{s}</div>' if s else "")),
            "done": "The workbook opens on your workspace and its grids fill.",
            "more": ("<p>Saving a workbook needs the Workbook Contributor role. Each grid has Export to Excel.</p>"
                     "<p>The workbook covers volumes and list cost per table, benefits applied, connectors and health, collection rules, agents, CEF and Syslog senders, "
                     "rule health, Sentinel workbooks, playbooks and the data lake marker. The inventory itself also reads the Content hub list, the full analytics rule list, "
                     "workspace functions and parsers, hunting queries, UEBA settings, the table breakdowns and which detection reads which table.</p>"
                     "<p><code>queries.kql</code> holds the same reads as queries to paste into Logs and Resource Graph one at a time, for a team that runs no script.</p>"),
            "downloads": ["Sentinel-Inventory-Workbook.json", "queries.kql"]}


def step_send(ctx: Ctx) -> dict:
    return {"id": "send", "m": f"form {INST}", "title": "Send it to Abstract (optional)",
            "why": "Abstract turns the inventory into a discovery report and a source list. Nothing is sent unless you choose to.",
            "body": ('<div data-m="form"><p>Choose one:</p><ul class="qacts">'
                     "<li>Download <code>inventory.zip</code> and <code>report.html</code> from the run's folder and send them the way you agreed with Abstract.</li>"
                     "<li>Deploy again with <b>Send a copy to Abstract</b> on and the SAS URL Abstract gave you. "
                     "The run then uploads the same two files to that address over HTTPS.</li></ul></div>"
                     f'<div data-m="{INST}">{acts(["Send the zip from Export the way you agreed with Abstract."])}</div>'),
            "done": "Abstract confirms it has the files, or you kept them.",
            "more": what_leaves()}


def what_leaves() -> str:
    return ("<p>With <b>Send a copy to Abstract</b> off, the default, nothing leaves your tenant. With it on, exactly two files go, over HTTPS, "
            "to the SAS URL you entered: <code>inventory.zip</code> and <code>report.html</code>.</p>"
            "<p>They hold Azure resource names and IDs, table volumes, computer names and IP addresses from Heartbeat, device vendor and product names, "
            "and the KQL text of rules, functions and hunting queries unless you left it out. They hold no log records, no watchlist items, no names "
            "or e-mail addresses of the people who created content, and no credentials or connector secrets; key vaults are listed by name.</p>"
            "<p>The SAS URL needs write permission on Abstract's container and nothing else, and reaches the script as a secure value.</p>")


STEPS = [step_before, step_form_deploy, step_outputs, step_report, step_inst_start, step_inst_inventory, step_inst_assessment, step_coverage, step_inst_export,
         step_workbook, step_send]


# ---------------------------------------------------------------------------------------------------------------------
# reference
# ---------------------------------------------------------------------------------------------------------------------
FORM_FIELD = {   # parameter -> where the form sets it (createUiDefinition.json)
    "location": "Basics: Region", "workspaceName": "Workspace: Workspace to read",
    "workspaceResourceGroup": "Workspace: picked with the workspace, or Workspace resource group",
    "workspaceSubscriptionId": "Workspace: picked with the workspace, or Workspace subscription",
    "days": "What to read: Look-back window", "skipRuleQueryText": "What to read: Leave out analytics rule KQL",
    "skipContentQueryText": "What to read: Leave out function and hunting KQL",
    "deviceDays": "What to read: More settings, Sender breakdown window", "profileTopTables": "What to read: More settings, Tables to profile",
    "deployWorkbook": "Output: Install the inventory workbook", "grantDeployerBlobRead": "Output: Let me open the report",
    "assignSubscriptionReader": "Output: Reader on the workspace's subscription", "sendToAbstract": "Output: Send a copy to Abstract",
    "abstractSasUrl": "Output: Abstract SAS URL", "storageAccountName": "Output: More settings, Report storage account name",
    "rbacWaitMinutes": "Run: More settings, Wait for role assignments", "scriptRetention": "Run: More settings, Keep script logs for",
    "tags": "Run: More settings, Tags", "forceUpdateTag": "",
}
DEFAULT_TEXT = {"location": "the resource group's region", "workspaceResourceGroup": "this resource group",
                "workspaceSubscriptionId": "this subscription", "forceUpdateTag": "the time of the deployment", "abstractSasUrl": "empty"}
OUTPUTS = {
    "identityPrincipalId": "Object ID of the discovery identity. Use it to list or remove its role assignments.",
    "storageAccountName": "The storage account that holds the output.",
    "containerName": "The container, sentinel-discovery.",
    "runPrefix": "This run's folder in the container: runs/<workspace>/<timestamp>.",
    "reportBlobUrl": "The address of report.html. Opening it needs a blob data role on the container.",
    "areasRead": "How many inventory areas were read completely, as \"N of M\".",
    "readErrors": "How many reads failed. Each one is in read_errors.csv with the reason and the role that would grant it.",
    "readsRefused": "How many of those were refused for a missing role, after one retry.",
    "pricesLive": "true when the report read current list prices from the Azure Retail Prices API; false when it used the dated prices built into it.",
    "sentToAbstract": "true when the two files were sent to Abstract.",
    "listCostPerMonthNow": "The workspace's monthly cost at list price for its current volume, in US dollars. An estimate, not an invoice.",
    "workbookId": "Resource ID of the inventory workbook; empty when the workbook is off.",
}


def ref_parameters(t: dict) -> str:
    rows = []
    for p in t["parameters"]:
        d = p.get("default", DEFAULT_TEXT.get(p["name"], "required" if p.get("required") else ""))
        d = DEFAULT_TEXT.get(p["name"], d)
        dv = {True: "true", False: "false"}.get(d, d) if not isinstance(d, dict) else "{}"
        dv = "empty" if dv == "" else dv
        rows.append([f'<code>{E(p["name"])}</code><br><span class="muted small">{E(p["type"])}</span>',
                     E(FORM_FIELD.get(p["name"]) or "Not on the form"), f"<code>{E(str(dv))}</code>", E(p["description"])])
    return W.table(["Parameter", "On the form", "Default", "What it does"], rows, cls="stack wrapcode")


def ref_outputs(t: dict) -> str:
    assert set(t["outputs"]) == set(OUTPUTS), set(t["outputs"]) ^ set(OUTPUTS)
    return W.table(["Output", "What it is"], [[f"<code>{E(o)}</code>", E(OUTPUTS[o])] for o in t["outputs"]], cls="stack wrapcode")


def ref_permissions(t: dict) -> str:
    rows = [[E(p["role"]), E(p["where"]), E(p["why"])] for p in t["permissions"]]
    return ("<p><b>The Deploy to Azure form, and Run the inventory inside Azure.</b> You deploy; the template's own identity reads.</p>"
            + W.table(["Role", "Where", "Why"], rows)
            + "<p><b>Reader on the subscription is optional.</b> It lets the identity list data collection rules, endpoints, Sentinel workbooks and playbooks across the "
              "workspace's subscription. Turn it off (<b>Reader on the workspace's subscription</b>, or <code>assignSubscriptionReader=false</code>) when you "
              "cannot grant a role at subscription level: the deployment then needs no subscription-level permission, and those areas are recorded as not read.</p>"
            + "<p><b>Run the inventory here, in the installer.</b> It runs as you, with your roles; it creates no identity and assigns no role.</p>" + roles_script()
            + "<p>Besides Azure Resource Manager, Resource Graph and Log Analytics, the script reads exactly two Microsoft Graph endpoints, "
              "<code>subscribedSkus</code> and <code>policies/authorizationPolicy</code>. It reads counts from them, and no user names.</p>")


def ref_creates(t: dict) -> str:
    return ('<div class="qcols"><div class="qcol add"><p class="vh">The template creates</p><ul>' + "".join(f"<li>{E(x)}</li>" for x in t["creates"]) + "</ul></div>"
            '<div class="qcol keep"><p class="vh">Never touched</p><ul>' + "".join(f"<li>{E(x)}</li>" for x in t["never_touches"]) + "</ul></div></div>"
            "<p>Run the inventory here creates nothing in Azure. It writes one folder in your Cloud Shell home.</p>")


def ref_cost(t: dict) -> str:
    return (f"<p>{E(t['cost'])}</p>"
            "<p><b>Run time.</b> The form takes 5 to 15 minutes, most of it waiting for the role assignments to take effect "
            "and for the containers to start. Run the inventory here takes a few minutes; the table breakdowns and the CEF and Syslog breakdown take "
            "longest on a busy workspace.</p>"
            "<p>Azure keeps the deployment script resources and their logs for <code>scriptRetention</code> (one day by default) after a run, "
            "and removes the containers once the scripts succeed.</p>")


def ref_cleanup(ctx: Ctx) -> str:
    return ("<p><b>Deploy to Azure form.</b> Deleting the resource group alone would leave the identity's role assignments on the "
            "workspace's resource group and subscription. <code>teardown.sh</code>, in the zip, removes those and then deletes the discovery "
            "resource group with every report in it. It never touches the workspace or anything else in the workspace's resource group, "
            "but it deletes the <b>whole</b> discovery resource group: run it on a group that holds nothing but the discovery.</p>"
            "<p>From the <code>sentinel-discovery</code> folder, see what it would remove. This changes nothing:</p>" + ctx.block("cleanup-preview")
            + "<p>Then remove it:</p>" + ctx.block("cleanup")
            + "<p>Run it in a shell with the Azure CLI, signed in to the discovery subscription. Cloud Shell (Bash) works. It looks for the identity's role assignments in that "
              "subscription: when the workspace is in another subscription, also remove the identity's roles on the workspace's resource group there, in "
              + where("Access control (IAM)", "Role assignments") + ".</p>"
              "<p><b>A workbook installed on its own.</b> In Microsoft Sentinel, open " + where("Workbooks", "My workbooks") + ", select it, and delete it.</p>"
              "<p><b>The installer.</b> For a run inside Azure, run <code>abstract-sentinel discovery remove --resource-group sentinel-discovery</code>. A run here created nothing in Azure: "
              "delete its folder from Cloud Shell when you no longer need it.</p>")


def ref_files() -> str:
    rows = [[f'<a class="dl" href="files/{E(n)}" download>{E(n)}</a><br><span class="muted small">{(F.OUT / "files" / n).stat().st_size:,} bytes</span>',
             E(what), E(used)] for n, (_s, what, used) in F.FILES.items()]
    return (f'<p><a class="btn" href="files/{F.ZIP}" download>Download every file as one zip</a></p>'
            + W.table(["File", "What it is", "Used by"], rows, cls="stack wrapcode"))


def ref_reads() -> str:
    return ("<ul>"
            "<li>Workspace settings: pricing tier and commitment level, Sentinel pricing, daily cap, retention, dedicated cluster, linked services, and the other workspaces you can see.</li>"
            "<li>Every table: billable and free GB over the window, plan (Analytics, Basic, Auxiliary), retention, and whether it is a classic or a DCR-based table.</li>"
            "<li>Data connectors, codeless connector definitions and Content Hub solutions, with a last-data time and, where available, health.</li>"
            "<li>Data collection rules (every dataflow, source, endpoint and associated machine), and the agents with their last heartbeat.</li>"
            "<li>CEF and Syslog senders for one day: vendor, product, sending device, collector and facility.</li>"
            "<li>Analytics rules, functions and parsers, hunting and saved queries, workbooks, summary rules, and the tables each one reads.</li>"
            "<li>UEBA and Sentinel settings, data export rules, watchlist definitions (never their items), automation rules and playbooks.</li>"
            "<li>Benefits already applied to your bill, Microsoft's SOC optimization recommendations, and whether the Sentinel data lake is onboarded.</li>"
            "<li>What decides how the Abstract templates are set up: locks, policy assignments, Defender plans, private link scopes, key vault names, and what you may deploy.</li>"
            "</ul><p>An area that finds nothing still writes one row that says which kind of nothing it is: none, not enabled, or not readable.</p>")


def ref_deploy() -> str:
    rows = [[f"<b>{E(p['label'])}</b>", E(p["what"]), E(p["needs"]),
             f'<a class="btn ghost deploybtn" href="{E(p["button"])}" target="_blank" rel="noopener">Deploy to Azure</a>'] for p in PIECES["pieces"]]
    return W.table(["Item", "What it deploys", "What it needs", ""], rows, cls="stack wrapcode")


def ref_earlier() -> str:
    return ("<p>This page used to offer four more ways to run the inventory. Links to them open the method that replaced them.</p>"
            + W.table(["Earlier", "Now"], [
                ["Azure CLI (<code>az deployment group create</code> with <code>azuredeploy.json</code>)",
                 "The same template behind the Deploy to Azure form. <code>azuredeploy.json</code> and <code>parameters.example.json</code> are still in the files."],
                ["PowerShell script <code>Get-SentinelInventory.ps1</code>", "Run the inventory here, in the installer, runs this script for you. The script is still in the files."],
                ["<code>abstract-discovery-menu.sh</code> and <code>abstract-discovery-menu.ps1</code>",
                 "Hand-offs: each installs abstract-sentinel when it is missing and opens its menu, passing on the options the earlier menu took."]]))


TROUBLE = [
    ("The form is a plain list of parameters, with no tabs", "The portal asked whether you trust the authors' code and the answer was No. Close the page, select Deploy to Azure again, and choose Yes, I trust the authors."),
    ("The deployment fails part way", "Open the failed deployment, select Redeploy and use the same values. What already succeeded stays as it is."),
    ("The deployment is refused when it assigns a role", "You need Owner, or Contributor plus Role Based Access Control Administrator, on the workspace's resource group. Without a right at subscription level, clear Reader on the workspace's subscription on the Output tab and deploy again."),
    ("The scripts cannot start", "The subscription needs the resource provider Microsoft.ContainerInstance registered: Subscriptions › your subscription › Resource providers. An Azure Policy can also deny container instances; ask for an exemption on the discovery resource group."),
    ("Some areas read as not read, or refused", "The identity or your account lacks a role. read_errors.csv names each area and the role that would fill it. Grant the role and run the inventory again."),
    ("The portal says you cannot open the report", "Set Authentication method to Microsoft Entra user account at the top of the container. If it still refuses, you need Storage Blob Data Reader on the container."),
    ("A query of the assessment shows 0 rows", "The line says what the 0 means, for example that no source of that kind sends data in the range. Use a longer window with --days."),
    ("Source coverage says no source uses generic ingestion", "In the time range you chose, nothing arrived in CommonSecurityLog, Syslog, WindowsEvent or a custom table. Choose a longer time range at the top of the workbook."),
]


def reference(ctx: Ctx) -> str:
    t = tpl()
    groups = [("r-reads", "What it reads", "Every area of the inventory.", ref_reads()),
              ("r-parameters", "Every parameter", "Each parameter of the template, where the form sets it, and its default.", ref_parameters(t)),
              ("r-outputs", "Every output", "What the deployment returns.", ref_outputs(t)),
              ("r-permissions", "Permissions", "Who needs which role, where, and why; the subscription Reader option.", ref_permissions(t)),
              ("r-creates", "What it creates and never touches", "The resources in your subscription, and what the inventory leaves alone.", ref_creates(t)),
              ("r-leaves", "What leaves your tenant", "Nothing, unless you turn on sending a copy to Abstract.", what_leaves()),
              ("r-output", "The output files", "What each run writes to the storage account.", run_folder_table()),
              ("r-cost", "Cost and run time", "Storage, two short containers per run, and the query charges to know about.", ref_cost(t)),
              ("r-trouble", "When something stops", "What you see, why, and what to do.", W.table(["What you see", "Why, and what to do"], [[W.et(a), W.et(b)] for a, b in TROUBLE])),
              ("r-cleanup", "Cleanup", "Removing what the template created.", ref_cleanup(ctx)),
              ("r-files", "Every file", "Each download, what it is and which method uses it.", ref_files()),
              ("r-deploy", "Deploy to Azure buttons", "Discovery itself, and the inventory workbook on its own.", ref_deploy()),
              ("r-earlier", "Earlier methods and menus", "What became of the Azure CLI, the PowerShell script and the two Discovery menus.", ref_earlier())]
    body = "".join(W.expander(f"<span>{E(title)}</span>", f'<p class="muted">{E(line)}</p>' + inner, eid=gid) for gid, title, line, inner in groups)
    return ('<section class="refsec" id="reference"><details class="refall"><summary><span class="sh">Reference</span>'
            '<span class="refline">Every parameter, output and permission, what leaves your tenant, cost and run time, cleanup and every file. Closed until you need it.</span></summary>'
            f'<div class="refbody">{body}</div></details></section>')


# ---------------------------------------------------------------------------------------------------------------------
# the page
# ---------------------------------------------------------------------------------------------------------------------
def visible_methods(step: dict, ctx: Ctx) -> str:
    return " ".join(x for x in step["m"].split() if x not in ctx.hidden)


def filter_hidden(fragment: str, ctx: Ctx) -> str:
    """Drop every block that names only hidden methods, and the hidden ones from a block's list."""
    def fix(mt):
        keep = " ".join(x for x in mt.group(1).split() if x not in ctx.hidden)
        return f'data-m="{keep}"'
    out = re.sub(r'data-m="([^"]*)"', fix, fragment)
    return re.sub(r'<(div|span) data-m="">.*?</\1>', "", out, flags=re.S)


def render(ctx: Ctx) -> str:
    default = ctx.methods[0][0]
    steps = [fn(ctx) for fn in STEPS]
    steps = [s for s in steps if visible_methods(s, ctx)]
    order = [s for s in steps if default in s["m"].split()]
    lis, rail = [], []
    for s in steps:
        ms = visible_methods(s, ctx)
        hid = "" if default in ms.split() else " hidden"
        n = str(order.index(s) + 1) if s in order else ""
        why = f'<p class="fwhy">{E(s["why"])}</p>'
        head = (f'<div class="fhead"><span class="fnum" aria-hidden="true">{n}</span><div class="ftit"><h3>{E(s["title"])}</h3>{why}</div>'
                f'<label class="fdone"><input type="checkbox" data-tick="s-{s["id"]}"><span>Done</span></label></div>')
        body = s["body"] + (dls(s["downloads"]) if s.get("downloads") else "") + W.done(s["done"])
        more = f'<details class="more"><summary>More detail</summary><div class="qmb">{s["more"]}</div></details>'
        nav = '<p class="fnav"><a class="nextlink" href="#check">Next: <span>Check it worked</span></a><a class="totop" href="#top">Back to the top</a></p>'
        lis.append(f'<li class="fstep" id="s-{s["id"]}" data-m="{ms}"{hid}>{head}<div class="fbody">{body}</div>{more}{nav}</li>')
        rail.append(f'<li data-step="s-{s["id"]}" data-m="{ms}"{hid}><input type="checkbox" data-tick="s-{s["id"]}" aria-label="{E(s["title"])} done">'
                    f'<a href="#s-{s["id"]}"><b>{n}</b><span>{E(s["title"])}</span></a></li>')
    rail.append(f'<li class="rx rcheck"><a href="#check"><b id="railcheck">{len(order) + 1}</b><span>Check it worked</span></a></li>')
    rail.append('<li class="rx"><a href="#reference"><b></b><span>Reference</span></a></li>')
    cards = "".join(
        f'<label class="card"><input type="radio" name="method" value="{v}" data-hash="{h}"{" checked" if v == default else ""}>'
        f'<span class="ct">{E(t)}{"<em class=\"rec\">Recommended</em>" if v == "form" else ""}</span><span class="cl">{E(line)}</span>'
        f'<span class="cc"><b>{len([s for s in steps if v in s["m"].split()]) + 1}</b> steps</span></label>'
        for v, h, t, line in ctx.methods)
    chooser = ('<section class="chooser" id="chooser" aria-label="How you run it"><h3 class="chh">Choose how you <span class="bar">run it</span></h3>'
               f'<div class="cards dcards" role="radiogroup" aria-label="How you run it">{cards}</div>'
               '<p class="chlead">Both methods run the same inventory, which reads the workspace and changes nothing in it. The form deploys it into your subscription and writes an HTML report to a storage account; '
               "the installer runs it in Cloud Shell, or inside Azure like the form, and adds the SOC assessment and one export.</p></section>")
    check = ('<section class="check" id="check"><p class="kicker">The last step</p>'
             f'<div class="chead"><span class="fnum" id="checknum" aria-hidden="true">{len(order) + 1}</span><h2 class="sh">Check it <span class="bar">worked</span></h2></div>'
             '<ul class="donelist">'
             '<li data-m="form">The deployment succeeded, and its output <code>areasRead</code> shows the areas read completely.</li>'
             '<li data-m="form"><code>readErrors</code> is 0 or an empty box, or every read it counts is listed in <code>read_errors.csv</code> with the role that would grant it.</li>'
             '<li data-m="form"><code>report.html</code> opens from the run\'s folder and names your workspace.</li>'
             '<li data-m="installer">The installer printed OK for the inventory, with the folder it wrote.</li>'
             '<li data-m="installer"><code>read_errors.csv</code> in the run\'s folder is empty, or lists each read that failed with the role that would grant it.</li>'
             '<li data-m="installer">Export named the zip it wrote.</li>'
             "<li>Nothing in the workspace changed.</li></ul>"
             '<p class="muted">On a workspace created in the last day, most areas are empty until it has run for a full day. That is not an error.</p></section>')
    flow = (f'<div class="wrap flowgrid" id="steps"><nav class="rail" aria-label="Your steps"><p class="railh">Your steps</p><ol>{"".join(rail)}</ol></nav>'
            f'<div class="fmain"><ol class="flow">{"".join(lis)}</ol>{check}{reference(ctx)}</div></div>')
    css = W.kit_css() + (W.HERE / "page.css").read_text() + (HERE / "page.css").read_text() + (W.HERE / "printbook.css").read_text()
    pb_btn, pb_panel = W.printbook(printbook_cfg(ctx))
    head = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{E(TITLE)}</title>"
            f'<meta name="description" content="{E(LEDE)}">'
            f'<style>{css}</style></head>')
    top = ('<body><div class="ann">Sentinel Discovery · <b>Pick how you run it, then follow its steps</b> · <a href="#steps">Go to the steps</a></div>'
           f'<header class="top"><div class="wrap topin"><a class="brand" href="#top" aria-label="Back to the top">{W._logo("white")}</a>'
           '<span class="for">Microsoft Sentinel</span><div class="topact"><a class="btn ghost" href="#reference">Reference</a>' + pb_btn + '</div></div></header><main id="top">')
    hero = ('<section class="hero onehero"><div class="wrap"><p class="eyebrow">Inventory · Microsoft Sentinel</p>'
            f'<h2>Sentinel <span class="bar">Discovery</span></h2><p class="lede">{E(LEDE)}</p></div></section>')
    foot = ('</main><dialog id="lightbox"><button class="close" type="button">Close</button><img alt=""></dialog>'
            '<footer class="foot"><div class="wrap">Abstract Security · Sentinel Discovery</div></footer>'
            + pb_panel +
            f'<script type="application/json" id="old-hashes">{json.dumps(OLD_HASHES)}</script>'
            f'<script>{(HERE / "page.js").read_text()}{(W.HERE / "printbook.js").read_text()}</script></body></html>')
    return W.customer_words(filter_hidden(head + top + hero + f'<div class="wrap pickwrap">{chooser}</div>' + flow + foot, ctx))


PDF_DIR = "pdf"
PDF_ALL = "sentinel-discovery-both-methods.pdf"
PRINT_SECTIONS = [("ref", "Reference", "Every parameter, output and permission, cost, cleanup and every file.",
                   ["r-reads", "r-parameters", "r-outputs", "r-permissions", "r-creates", "r-leaves", "r-output", "r-cost", "r-trouble", "r-cleanup", "r-files", "r-earlier"]),
                  ("one", "Deploy one item", "The Deploy to Azure buttons: Discovery itself, and the inventory workbook on its own.", ["r-deploy"])]


def ready_pdfs(ctx: Ctx) -> list[tuple[str, str, list[str], list[str]]]:
    out = [(f"sentinel-discovery-{h}.pdf", t, [h], []) for _v, h, t, _l in ctx.methods]
    return out + ([(PDF_ALL, "Both methods", [h for _v, h, _t, _l in ctx.methods], [])] if len(ctx.methods) > 1 else [])


def printbook_cfg(ctx: Ctx) -> dict:
    return {"title": TITLE, "eyebrow": "Inventory · Microsoft Sentinel", "lede": LEDE, "site": PUBLIC_SITE,
            "methods": [{"id": h, "key": v, "label": t, "line": line} for v, h, t, line in ctx.methods],
            "sections": [{"id": i, "label": t, "line": line, "ids": ids} for i, t, line, ids in PRINT_SECTIONS],
            "pdfs": [(lab, f"{PDF_DIR}/{f}") for f, lab, _m, _s in ready_pdfs(ctx)],
            "flow": "#steps .flow", "check": "#check", "marker": "[data-m]"}


def gate(page: str) -> list[str]:
    text = W.visible_text(page)
    hits = W.gate(page)
    hits += [text[max(0, mt.start() - 60):mt.end() + 40].replace("\n", " ") for mt in INTERNAL.finditer(text)]
    return hits


def build(out: Path = OUT, strict: bool = True, draft: bool = False) -> dict:
    if draft and out.resolve() == OUT.resolve():
        raise SystemExit("a draft is a preview: pass --out <somewhere else>")
    out.mkdir(parents=True, exist_ok=True)
    names = F.write(out)
    ctx = Ctx(draft)
    page = render(ctx)
    hits = gate(page)
    if hits and strict:
        raise SystemExit("house wording gate:\n  " + "\n  ".join(dict.fromkeys(hits)))
    (out / "index.html").write_text(page)
    shots = out / "shots"
    if shots.exists():
        shutil.rmtree(shots)
    if ctx.shots:
        shots.mkdir()
        for name, src in ctx.shots.items():
            shutil.copyfile(src, shots / name)
    (out / "fonts").mkdir(exist_ok=True)
    for f in [*W.MONO_FILES.values(), *W.BARLOW_FILES.values(), *W.FONT_LICENCES]:   # every font beside the page, as the playbook
        shutil.copyfile(W.KIT / "fonts" / f, out / "fonts" / f)
    return {"methods": [mm[0] for mm in ctx.methods], "hidden": ctx.hidden, "files": names, "shots": sorted(ctx.shots), "gate": hits,
            "bytes": len(page.encode())}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--loose", action="store_true", help="write the page even when the wording gate finds something, and list it")
    ap.add_argument("--draft", action="store_true", help="preview with blocks that have no run yet (never into the committed folder)")
    a = ap.parse_args(argv)
    print(json.dumps(build(a.out, strict=not a.loose, draft=a.draft), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
