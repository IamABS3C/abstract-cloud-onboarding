"""Settings: every template setting (generated from the templates by settings_ref), then every component the solution
deploys, set up by hand three ways (portal, Azure CLI, Azure PowerShell) from manual_steps. The CLI blocks were run in the
lab (manual_proof.json); the PowerShell blocks are sourced from Microsoft Learn and say so."""
from __future__ import annotations

import json
from html import escape as e
from pathlib import Path

from .. import manual_steps as ms
from ..settings_ref import SENTINEL_TEMPLATES, TITLES, coverage, render_template
from ..shell import Edition, View
from . import Ctx
from ._guide import gcode
from ._html import section

C = "var(--pink)"
PROOF = Path(__file__).resolve().parent.parent / "manual_proof.json"
DOWNLOAD_DIR = "files/abstract-manual"
DOWNLOAD_ZIP = "files/abstract-manual.zip"


def _proof() -> dict:
    try:
        return json.loads(PROOF.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _settings_section() -> str:
    cov = coverage()
    nav = "".join(f'<a class="chip" href="#tpl-{e(f)}">{e(TITLES[f].split(" (")[0])} <b>{cov[f][1]}</b></a>' for f in SENTINEL_TEMPLATES)
    ways = (
        '<div class="ways">'
        '<div><h4>Portal form</h4><p>The <b>Where in the portal form</b> column names the tab and field. Settings marked '
        '<span class="b adv">Show every setting</span> appear after <b>Basics › How much to show › Show every setting</b>; '
        'hidden, they send their default.</p></div>'
        '<div><h4>Guided installer</h4><p>Run <code>./Install-AbstractSentinel.ps1</code> and choose <b>Advanced</b>: it asks every '
        'setting with the description shown here, and saves the answers to run again unattended.</p></div>'
        '<div><h4>Azure CLI</h4>' + gcode('az deployment group what-if -g <resource-group> \\\n  --template-uri <azuredeploy.json URL> \\\n'
                                          '  --parameters @parameters.json workspaceRetentionDays=180\n'
                                          '# "create" in place of "what-if" deploys', "Shell") + '</div>'
        '<div><h4>Azure PowerShell</h4>' + gcode('New-AzResourceGroupDeployment -ResourceGroupName <resource-group> `\n'
                                                 '  -TemplateUri <azuredeploy.json URL> `\n  -TemplateParameterFile ./parameters.json -WhatIf\n'
                                                 '# drop -WhatIf to deploy', "PowerShell") + '</div></div>'
        '<p class="fine">Start the parameters file from the template\'s <code>parameters.example.json</code>. Pass a secret (the Abstract API key, '
        'a SAS URL) from Key Vault or a prompt, never in a file you keep.</p>'
    )
    tpls = "".join(f'<details class="tplref"{" open" if i == 0 else ""}><summary>{e(TITLES[f])} · {cov[f][1]} settings</summary>'
                   f'{render_template(f)}</details>' for i, f in enumerate(SENTINEL_TEMPLATES))
    return f'<nav class="chips">{nav}</nav>{ways}{tpls}'


def _component(n: int, c: dict, proof: dict) -> str:
    sets = ", ".join(f'<a href="#set-{e(s)}"><code>{e(s)}</code></a>' for s in c["settings"]) or "None"
    creates = "".join(f"<li>{e(x)}</li>" for x in c["creates"])
    portal = "".join(f"<li>{e(s)}</li>" for s in c["portal"])
    dw = c["done_when"]

    def check(form: str) -> str:
        d = dw.get(form)
        if not d:
            return ""
        chk = gcode(d["check"], "Read it back") if form != "portal" else f'<p>{e(d["check"])}</p>'
        return f'<div class="donew"><b>Done when</b>{chk}<p>{e(d["proves"])}</p></div>'

    status = (proof.get("components") or {}).get(c["id"], {})
    az_tag = "Run in the lab" if status.get("block_exit") == 0 else "Not run"
    notes = "".join(f"<li>{e(x)}</li>" for x in c.get("notes", []))
    return (
        f'<article class="comp" id="manual-{e(c["id"])}"><h3><span class="num">{n}</span>{e(c["title"])}</h3>'
        f'<p class="sets"><b>Template settings</b> {sets}</p>'
        f'<details><summary>What the template creates</summary><ul>{creates}</ul></details>'
        '<div class="forms">'
        f'<details open><summary>Portal</summary><ol class="psteps">{portal}</ol>{check("portal")}</details>'
        f'<details><summary>Azure CLI <span class="b ok">{e(az_tag)}</span></summary>{gcode(c["az"], "Bash · Cloud Shell or Azure CLI")}{check("az")}</details>'
        f'<details><summary>Azure PowerShell <span class="b adv">From Microsoft Learn</span></summary>{gcode(c["powershell"], "PowerShell 7 · Az modules")}{check("powershell")}</details>'
        '</div>'
        + (f'<details><summary>Notes</summary><ul>{notes}</ul></details>' if notes else "")
        + "</article>"
    )


def _manual_section() -> str:
    proof = _proof()
    toc = "".join(f'<li><a href="#manual-{e(c["id"])}">{e(c["title"])}</a></li>' for c in ms.COMPONENTS)
    head = (
        '<p>Use this when a template cannot be deployed, or to see exactly what one does. Do the components in order: each block '
        'starts with the lookups it needs, so it also runs on its own. The CLI and PowerShell blocks load files from the '
        f'<a href="{DOWNLOAD_ZIP}" download>manual downloads (zip)</a>, generated from the template and filled in by the '
        '<code>fill</code> helper each block defines.</p>'
        '<p class="fine">Every Azure CLI block was run end to end in a scratch resource group in a test subscription. The PowerShell blocks use the cmdlets '
        'Microsoft Learn documents; where no cmdlet exists they call the same REST API the template uses with <code>Invoke-AzRestMethod</code>.</p>'
        f'<ol class="ctoc">{toc}</ol>'
    )
    return head + "".join(_component(i + 1, c, proof) for i, c in enumerate(ms.COMPONENTS))


def view(edition: Edition, ctx: Ctx) -> View:
    body = (
        section("setup-settings", "Settings · every template setting", 'Every setting, <span class="bar">where to set it.</span>',
                "Generated from the templates: where the Deploy to Azure form sets each one, its default and allowed values, and what it does.",
                _settings_section(), C)
        + section("setup-manual", "Settings · by hand", 'Every component, <span class="bar">three ways.</span>',
                  "The portal, the Azure CLI and Azure PowerShell, each with a read-back that proves the step worked.",
                  _manual_section(), C)
    )
    return View("setup", "Settings", C, "Settings · reference", 'Every setting. <span class="bar">Every step by hand.</span>',
                "The full reference behind the templates, and how to build each part without one.",
                [("setup-settings", "Every setting"), ("setup-manual", "By hand")], body)
