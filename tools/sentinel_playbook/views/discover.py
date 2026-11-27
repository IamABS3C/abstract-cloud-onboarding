"""Discover: run the read-only discovery, read its report, and load the report's tables.csv into the plan."""
from __future__ import annotations

from html import escape as e

from ..guide_content import DEPLOY_DISCOVERY, REPORT_FILES, REPORT_SHEETS
from ..shell import Edition, View
from . import Ctx
from ._html import section, shot, table

C = "var(--teal)"


def view(edition: Edition, ctx: Ctx) -> View:
    run = (
        '<div class="two">'
        '<div class="card"><p class="cl" style="--c:var(--teal)">On its own</p><h3>Deploy the discovery</h3>'
        '<p>The discovery runs from inside your subscription and only reads. It never changes workspace settings, tables, rules, connectors, '
        'data collection rules or anything in Entra ID. The report goes to a storage account you own.</p>'
        f'<a class="cta" href="{e(DEPLOY_DISCOVERY)}" target="_blank" rel="noopener">Deploy to Azure <i>→</i></a></div>'
        '<div class="card"><p class="cl" style="--c:var(--pink)">As part of the solution</p><h3>Tick one box</h3>'
        '<p>The discovery can also run with the solution deployment: tick <b>Sentinel Discovery run (optional)</b> on the form\'s Content tab, '
        'and the report lands in the solution\'s resource group.</p>'
        '</div></div>'
        '<p class="who"><b>Who</b> Your Azure administrator, with Owner, or Contributor plus Role Based Access Control Administrator, on the '
        'discovery\'s resource group, on the workspace\'s resource group, and on its subscription for the subscription read.</p>'
    )
    guide_steps = ctx.slots.get("discover-steps", "")
    files = table(["File", "What it is"], [[f"<code>{e(f)}</code>", e(t)] for f, t in REPORT_FILES])
    sheets = table(["Report sheet", "What it shows"], [[f"<b>{e(s)}</b>", e(t)] for s, t in REPORT_SHEETS])
    load = (
        '<div class="loader">'
        '<label class="drop" id="report-drop" for="report-file"><b>Load your discovery report</b><span>Drop <code>inventory.zip</code>, the report '
        'folder, or its <code>tables.csv</code> and <code>summary.json</code> here, or click to choose them.</span></label>'
        '<input type="file" id="report-file" accept=".zip,.csv,.json,application/zip,text/csv,application/json" multiple>'
        '<p class="fine"><button type="button" class="linkbtn" id="report-pick-folder">Choose the report folder instead</button></p>'
        '<input type="file" id="report-folder" webkitdirectory multiple hidden>'
        '<div id="report-status" class="status" aria-live="polite"><p>No report loaded. The plan shows example volumes, labelled example.</p></div>'
        '<p class="fine">The file is read in this browser and kept only in this browser. Nothing is uploaded.</p>'
        '</div>'
    )
    body = (
        section("discover-run", "01 · Discover", 'Measure the workspace <span class="bar">first.</span>',
                "A read-only inventory of your Sentinel workspace: tables and their volume, connectors, data collection rules, content, cost, "
                "and the tables each rule reads.", run, C)
        + section("discover-steps", "Run the discovery", "Four steps, <span class=\"bar\">one owner.</span>", None,
                  f'<div class="gd" data-hook="discover-steps">{guide_steps}</div>', C)
        + section("discover-report", "Read the report", 'What the report <span class="bar">holds.</span>',
                  "The deployment's output <code>reportBlobUrl</code> names the report. The run writes these files next to it:",
                  f'<div class="two">{files}{sheets}</div>'
                  + shot(ctx.shots.get("discover-report"), "The discovery report opened in a browser",
                         "The report opened from the storage account: measured and estimated figures are labelled", ), C)
        + section("discover-load", "Load your report", 'Plan from <span class="bar">your numbers.</span>',
                  "Load the report's <code>tables.csv</code> and the Plan tab estimates from your own volumes instead of the example.", load, C)
    )
    return View("discover", "Discover", C, "01 · Discover",
                'Know what you have <span class="bar">before you move it.</span>',
                "A read-only report of your workspace's tables, cost, connectors and content, to choose routes from measured data.",
                [("discover-run", "Run the discovery"), ("discover-steps", "Steps"), ("discover-report", "Read the report"),
                 ("discover-load", "Load your report")], body)
