"""Build: choose how to deploy, then one linear route, then the checklist on Prove.

Routes: 1 the Deploy to Azure form (the guide's Foundation steps, carried over whole), 2 the guided installer
(Install-AbstractSentinel.ps1), 3 the command line (deploy.sh, Bicep, Terraform), 4 by hand in the portal (the guide's
Load-file and Without-a-template parts). Before them, the Abstract app: the app stays outside the solution, so it is
registered in the portal, created by the Graph template, or created by the installer. After them, what the deployment
creates (lab screenshots) and every Sentinel template with the one line that says when to use it."""
from __future__ import annotations

import re
from html import escape as e

from tools.templates import links
from tools.templates.model import load_template

from ..guide_bridge import guide_parts
from ..guide_content import (CLI_CLONE, INSTALLER, INSTALLER_CLONE, INSTALLER_EXIT_CODES, INSTALLER_FILES,
                             INSTALLER_LEVELS, INSTALLER_REPLAY, TEMPLATE_LABELS, analytics_rules)
from ..shell import Edition, View
from . import REPO, Ctx
from ._guide import fig, figs, gcode, kv, part, step, steps, then_verify

C = "var(--pink)"

CONNECT_CMD = ('bash connect-abstract.sh \\\n  --resource-group <resource-group> --deployment azure-destination-sentinel-solution \\\n'
               '  --name "Microsoft Sentinel" --vendor-account <abstract-instance-id> \\\n'
               '  --client-secret-uri <key-vault-secret-uri-of-the-app-secret> \\\n'
               '  --api-key-uri <key-vault-secret-uri-of-your-abstract-api-key>')
CONNECT_VALUES = [
    ("--resource-group", "The resource group the solution was deployed to."),
    ("--deployment", "The deployment's name. <code>azure-destination-sentinel-solution</code> if you used <code>deploy.sh</code>; "
                     "from the portal, the name under the resource group's Deployments."),
    ("--name", "What the destination is called in Abstract. Use the same name to update it later."),
    ("--vendor-account", "Your Abstract instance ID."),
    ("--client-secret-uri", "The Key Vault secret that holds the app's secret value. Or set <code>AZURE_CLIENT_SECRET</code> in the shell."),
    ("--api-key-uri", "The Key Vault secret that holds an Abstract API key. Or set <code>ABSTRACT_API_KEY</code> in the shell."),
    ("--client-id", "Optional. The app's Application (client) ID; left out, the script looks it up from the deployment."),
    ("--api", "Optional. Defaults to Abstract's production API; it must be https."),
    ("--inactive, --dry-run", "Optional. <code>--inactive</code> creates the destination switched off; <code>--dry-run</code> prints the plan and writes nothing."),
]


def connect_step() -> str:
    """The alternative to Build step 11 (and the steps that copy the values by hand). It carries no number, so no step is renumbered."""
    rows = "".join(f'<tr><th scope=row><code>{e(k)}</code></th><td>{v}</td></tr>' for k, v in CONNECT_VALUES)
    cmd = (f'<div class="code"><div class="code-h"><span>Shell · Azure Cloud Shell, or any shell signed in with az login</span>'
           f'<button type="button" class="copy" data-copy>Copy</button></div><pre><code>{e(CONNECT_CMD)}</code></pre></div>')
    return (
        '<li class="step alt" id="build-connect"><div class="stephead"><span class="num">11b</span><div class="sh">'
        '<h4>Connect Abstract with one script</h4><p class="who">Your Azure administrator or an Abstract implementation engineer, '
        'who can read the deployment and has an Abstract API key</p></div>'
        '<label class="mark"><input type="checkbox" data-step="build-connect"> Done</label></div>'
        '<p class="where" aria-label="Where"><span>Azure Cloud Shell (Bash)</span><span class="sep" aria-hidden="true">›</span>'
        '<span>or any shell with az signed in</span></p><div class="sbody">'
        '<p><b>An alternative to steps 11 to 13.</b> Either way is complete: do this, or copy the values by hand. The script reads the three '
        'outputs from the deployment and creates the Sentinel destination in Abstract, so no endpoint or rule ID is copied. '
        'Download <a href="files/connect-abstract.sh" download>connect-abstract.sh</a>, upload it to Cloud Shell, and run:</p>'
        + cmd +
        f'<div class="tbl"><table class="kv"><thead><tr><th>Flag</th><th>Value</th></tr></thead><tbody>{rows}</tbody></table></div>'
        '<p>Add <code>--dry-run</code> first to read the plan. A real run prints the plan, creates the destination, then reads it back and '
        'says the endpoint, rule ID, stream name, tenant ID and client ID match the deployment. The secret is masked by Abstract, so it is not read back.</p>'
        '<p class="done"><span class="tick" aria-hidden="true"></span><b>Done when</b> the script prints <code>read back: verified</code> and the '
        'destination appears under Pipelines › Integrations › Enabled in Abstract (under Available if you used <code>--inactive</code>).</p>'
        '<p class="fine"><b>Undo, or change a value.</b> Run it again with the same <code>--name</code>: it updates that destination in place, '
        'so there is still one. It refuses a name that belongs to anything other than an Azure Sentinel Destination. To remove the destination, delete it in Abstract.</p>'
        '</div></li>'
    )



AZURE = REPO / "templates/azure"
# Every Sentinel template folder, the solution first.
TEMPLATE_ORDER = ["azure-destination-sentinel-solution", "azure-destination-sentinel", "azure-destination-sentinel-app-by-graph",
                  "azure-destination-sentinel-app-by-script", "azure-destination-sentinel-discovery",
                  "azure-destination-sentinel-content-pack"]

# The snapshot's four parts, re-labelled as routes. (part id, kicker, title)
PART_HEADS = {
    "f-steps": ("Route 1 · Deploy to Azure", "Deploy with the portal form"),
    "f-register": ("The Abstract app · Entra admin center", "Register the app in Entra first"),
    "f-file": ("Route 4 · By hand in the portal", "Load the template file instead of the button"),
    "f-hand": ("Route 4 · By hand in the portal", "Without a template"),
}


def _split_parts(html: str) -> dict[str, str]:
    """The snapshot's Foundation body as {part id: its section}, each with the route kicker and title above."""
    out = {}
    for m in re.finditer(r'<section class="part" id="([a-z-]+)">.*?</section>(?=<section class="part"|$)', html, re.S):
        pid = m.group(1)
        kicker, title = PART_HEADS[pid]
        sec, n = re.subn(r'^(<section class="part" id="[a-z-]+">)<p class="kicker">[^<]*</p><h3>.*?</h3>',
                         lambda mm: f'{mm.group(1)}<p class="kicker">{e(kicker)}</p><h3>{e(title)}</h3>', m.group(0), count=1, flags=re.S)
        assert n == 1, f"{pid}: the snapshot part has no kicker and title"
        out[pid] = sec
    assert set(out) == set(PART_HEADS), sorted(out)
    return out


def _after(section_html: str, extra: str) -> str:
    """Put extra markup at the end of a part, inside its section."""
    assert section_html.endswith("</section>")
    return section_html[: -len("</section>")] + extra + "</section>"


ROUTES = [
    # (anchor, badge or "", title, label, use it when, what it needs)
    ("f-steps", "Start here", "Deploy to Azure", "Portal form",
     "You work in the Azure portal. The form reads your subscription, lists only workspaces that run Microsoft Sentinel and "
     "checks each choice before you deploy.",
     "An Azure administrator who can deploy to the resource group, and the Abstract app."),
    ("build-installer", "", "Guided installer", "Cloud Shell or PowerShell",
     "You want it checked first, values suggested from what the workspace already holds, a preview before anything changes, "
     "and a written record of every value Abstract needs. Run it again without prompts from its answers file.",
     "Azure Cloud Shell (PowerShell), or PowerShell 7.2 or later with the Azure CLI 2.60 or later signed in."),
    ("build-cli", "", "Command line", "deploy.sh · Bicep · Terraform",
     "You deploy from a pipeline or a shell, or keep the deployment in Terraform. The Plan tab exports the parameters file.",
     "A shell with the Azure CLI signed in, or Terraform with the azurerm provider."),
    ("f-file", "", "By hand in the portal", "Load file · no template",
     "The Deploy to Azure button cannot be used: load the template file instead. Where templates cannot be deployed at all, "
     "build the Abstract table by hand; the ASIM, vendor and lake routes then need the solution.",
     "An Azure administrator in the Azure portal."),
]


def choose_part() -> str:
    cards = []
    for anchor, badge, title, label, when, needs in ROUTES:
        b = f'<span class="badge">{e(badge)}</span>' if badge else ""
        cards.append(
            f'<div class="opt{" rec" if badge else ""}">{b}<h4>{e(title)}</h4><code>{e(label)}</code>'
            f'<div class="gc"><div class="g"><b>Use it when</b>{e(when)}</div><div class="c"><b>You need</b>{e(needs)}</div></div>'
            f'<div class="acts"><a class="cta ghost" href="#{e(anchor)}">The steps <i>↓</i></a></div></div>')
    inner = (
        '<p>Every route deploys the same template, Abstract Security for Microsoft Sentinel, and each ends at the same checklist on '
        'the Prove tab. Pick one and follow its numbered steps from start to finish. The Builder tab opens the same form with one '
        'choice already made.</p>'
        f'<div class="choose ways" style="grid-template-columns:repeat(2,1fr)">{"".join(cards)}</div>'
        '<p class="fine">Before any route, the Abstract app: it is the identity Abstract sends as, and the solution does not create '
        'it. <a href="#build-app">Four ways to make it</a>.</p>')
    return part("build-choose", "Build · start here", "Choose how to deploy",
                "Four routes to the same deployment. They differ in where you work and how much they decide for you.", inner)


def app_part() -> str:
    rows = [
        ("In the Deploy to Azure form", 'Step 3 of Route 1 registers it from the form: <b>Create new</b>, then <b>Change selection</b>. '
                                        '<a href="#foundation-s3">Route 1, step 3</a>.'),
        ("In the Entra admin center first", 'When the person deploying cannot register applications, your Entra ID administrator '
                                            'registers it and the form picks it. <a href="#f-register">The three steps</a>.'),
        ("With the guided installer", "It uses an existing app by its client ID, or creates one and puts its client secret in Key Vault. "
                                      '<a href="#installer-s5">Route 2, step 5</a>.'),
        ("With the Graph template, from the command line", "The <code>azure-destination-sentinel-app-by-graph</code> template creates the "
                                                           "app as the person deploying. Then deploy the solution with the same endpoint and "
                                                           'rule names. <a href="#build-templates">Every template</a>.'),
    ]
    inner = (kv(rows, ("Where", "How")) +
             '<p class="fine">Whichever way, the deployment grants the app one role, <b>Monitoring Metrics Publisher</b>, on the Data '
             'Collection Rules only. Abstract needs the app\'s Application (client) ID, a client secret value and the Directory (tenant) '
             'ID. The solution takes the app by the Object ID of its enterprise application (<code>principalId</code>), not by its client ID.</p>')
    return part("build-app", "Before you start", "The Abstract app",
                "The app registration Abstract signs in as to send data. The solution does not create it.", inner)


def installer_part() -> str:
    levels = kv([(n, d) for n, d in INSTALLER_LEVELS], ("Level", "What it asks"))
    files = kv([(f"{n}", d) for n, d in INSTALLER_FILES], ("File", "What it holds"))
    codes = kv(INSTALLER_EXIT_CODES, ("Exit code", "Meaning"))
    rules = ", ".join(f"<code>{e(i)}</code>" for i, _ in analytics_rules())
    items = [
        step("installer-s1", "1", "Check your access", "Your Azure administrator", ("Azure portal", "Cloud Shell", "PowerShell"),
             "<p>Open Azure Cloud Shell and choose <b>PowerShell</b>, or use PowerShell 7.2 or later with the Azure CLI 2.60 or later "
             "signed in (<code>az login</code>). The installer checks these itself and stops before it changes anything if one is missing.</p>"
             + kv([("Resources", "Contributor on the resource group"),
                   ("Role assignments", "Owner or User Access Administrator, for the role the app gets on each rule"),
                   ("Creating the app", "Application Administrator or equivalent in Entra ID, only if the installer creates the app")],
                  ("For", "Role")),
             "<code>az account show</code> names the subscription that holds your Sentinel workspace."),
        step("installer-s2", "2", "Get the template at the release", "Your Azure administrator", ("Cloud Shell (PowerShell)",),
             "<p>The installer reads the solution template from the folder above its own, so clone the template folder at the release "
             "this guide was written for, and run it from there:</p>" + gcode(INSTALLER_CLONE, "PowerShell · Azure Cloud Shell")
             + f'<p class="fine">To read the script before you run it, <a href="files/{e(INSTALLER)}" download>download {e(INSTALLER)}</a>. '
               "On its own it cannot deploy: run it from the cloned folder, or pass <code>-TemplateFolder</code> with a folder that holds "
               "<code>azuredeploy.json</code> and <code>content/</code>.</p>",
             "The prompt is in the <code>scripts</code> folder of the template."),
        step("installer-s3", "3", "Run it and choose a level", "Your Azure administrator", ("Cloud Shell (PowerShell)",),
             f"<p>Run <code>./{e(INSTALLER)}</code>. Add <code>-Level Quick</code>, <code>Standard</code> or <code>Advanced</code> to "
             "skip the question. Every prompt shows the template's own description of the value and the recommended value; Enter accepts it.</p>"
             + levels,
             "The installer shows the level you chose."),
        step("installer-s4", "4", "Read the checks and the suggestions", "Your Azure administrator", ("Cloud Shell (PowerShell)",),
             "<p>It checks the Azure CLI, your roles and the resource providers, then reads the workspace without changing it: the tables "
             "that hold data, the Data Collection Endpoints and Rules, and the analytics and automation rules that are on. It prints each "
             "suggestion with its reason, for example a lane family for a table the workspace already fills. Quick applies no suggestion "
             "for you: a change to billing or alerting needs your choice.</p>",
             "Preflight passes, and you have read each suggestion."),
        step("installer-s5", "5", "The Abstract app", "Your Azure administrator, or your Entra ID administrator", ("Cloud Shell (PowerShell)",),
             "<p>Give the client ID of an app you already registered, or let the installer create one. When it creates the app, it creates "
             "a client secret and puts it in Key Vault, new or existing. It never prints the secret and writes it to no file.</p>",
             "The installer names the app it will use."),
        step("installer-s6", "6", "Preview, then deploy", "Your Azure administrator", ("Cloud Shell (PowerShell)",),
             "<p>It runs <code>az deployment group what-if</code> with your choices and prints what would be created, changed or deleted, "
             "then asks before it deploys. Before a deployment that installs content, it reads the analytics and automation rules that "
             "are on in the workspace now and keeps them on. On a new workspace with ASIM on, Azure can refuse the first deployment with "
             "<code>InvalidOutputTable</code>; the installer waits three minutes and deploys once more.</p>"
             f"<p class=\"fine\">The analytics rules the template can turn on: {rules}.</p>",
             "The deployment succeeds."),
        step("installer-s7", "7", "Check the test event and keep the record", "Your Azure administrator", ("Cloud Shell (PowerShell)",),
             "<p>When it has a token, it sends one test event, looks for it in <code>AbstractEventLogs_CL</code> and checks "
             "<code>DCRLogErrors</code>, and prints each check as pass, fail or skipped with the reason. Then it writes these files to its "
             "output folder, <code>./abstract-sentinel-&lt;workspace&gt;-&lt;UTC time&gt;/</code> unless you pass <code>-OutputFolder</code>:</p>"
             + files,
             "The output folder holds the files. Hand <code>abstract-sentinel-summary.md</code> to Abstract."),
        step("installer-s8", "8", "Create the Abstract destination", "Your Azure administrator or an Abstract implementation engineer",
             ("Cloud Shell (PowerShell)",),
             "<p>In an interactive run the installer asks whether to create or update the Abstract destination now with "
             "<code>connect-abstract.sh</code>, from the deployment it just made. It needs an Abstract API key from Key Vault or the "
             "environment. Or run the script yourself later: "
             '<a href="#build-connect">Connect Abstract with one script</a>.</p>',
             "The destination appears under Pipelines › Integrations › Enabled in Abstract."),
        step("installer-s9", "9", "Run it again the same way", "Your Azure administrator or your pipeline", ("Cloud Shell (PowerShell)", "or a pipeline"),
             "<p>The answers file replays every choice. With <code>-NonInteractive</code> it asks nothing, and <code>-Yes</code> lets it "
             "deploy past the preview.</p>" + gcode(INSTALLER_REPLAY, "PowerShell") + codes,
             "The run exits with 0."),
    ]
    return part("build-installer", "Route 2 · Guided installer", "Deploy with the guided installer",
                "One PowerShell script that checks, suggests, previews, deploys, verifies and writes down every value Abstract needs. "
                "It deploys the same template as the form and carries no copy of it.", steps(items) + then_verify())


def cli_part() -> str:
    from .automate import BICEP, CREATE, DEPLOY_SH, OUTPUTS, TF_APPLY, TF_INIT, TF_PLAN, WHAT_IF

    keep = ", ".join(f'"{i}"' for i, _ in analytics_rules())
    items = [
        step("cli-s1", "1", "Get the template at the release", "Your Azure administrator", ("Any shell with the Azure CLI signed in",),
             gcode(CLI_CLONE, "Shell"), "The prompt is in the solution's folder."),
        step("cli-s2", "2", "Choose the values", "Your Azure administrator", ("Plan tab", "Download parameters"),
             '<p>On the <a href="#plan">Plan</a> tab select <b>Download parameters</b>, and put <code>plan.parameters.json</code> in the '
             "solution's folder. The guided installer's <code>abstract-sentinel-parameters.json</code> works the same way. Add "
             "<code>principalId</code>, the Object ID of the Abstract app's enterprise application.</p>"
             f"<p><b>List every analytics rule you want on.</b> Every deployment sets each rule on or off from "
             f"<code>enabledAnalyticsRules</code>, whose default is none, so a redeploy without the list turns rules off. "
             f"All six: <code>[{e(keep)}]</code>.</p>",
             "The parameters file is next to <code>deploy.sh</code>."),
        step("cli-s3", "3", "Preview the change", "Your Azure administrator", ("Shell",),
             "<p><code>deploy.sh</code> runs the preview, and checks that no lane family rule name is taken by a rule this solution did "
             "not make. Or run the what-if yourself.</p>" + gcode(DEPLOY_SH.splitlines()[0], "Shell · deploy.sh preview")
             + gcode(WHAT_IF, "Azure CLI · preview"),
             "The preview lists what would be created or changed, and nothing you did not expect."),
        step("cli-s4", "4", "Deploy", "Your Azure administrator", ("Shell",),
             "<p>Run the deployment with <code>--yes</code>. On a new workspace with ASIM on, Azure can refuse the first rule with "
             "<code>InvalidOutputTable</code>; <code>deploy.sh</code> waits three minutes and deploys once more. Deploy in Incremental "
             "mode only.</p>" + gcode(DEPLOY_SH.splitlines()[1], "Shell · deploy.sh") + gcode(CREATE, "Azure CLI · or the ARM template")
             + gcode(BICEP, "Azure CLI · or the Bicep source")
             + "<p>From Terraform, the <code>terraform</code> folder wraps the same deployment. Keep its state encrypted: the Abstract "
               'API key is written to it in plain text. <a href="#automate-terraform">Terraform</a>.</p>'
             + gcode(TF_INIT, "Shell · Terraform") + gcode(TF_PLAN, "Terraform · plan") + gcode(TF_APPLY, "Terraform · apply"),
             "The deployment succeeds."),
        step("cli-s5", "5", "Read the outputs", "Your Azure administrator", ("Shell",),
             "<p>The outputs carry the endpoint, the main rule's immutable ID and stream, and with lane families "
             "<code>laneDataCollectionRules</code>, one entry per family rule. Abstract needs one Sentinel destination per rule.</p>"
             + gcode(OUTPUTS, "Azure CLI · read the outputs"),
             "You have the endpoint, each rule's immutable ID and each stream name."),
        step("cli-s6", "6", "Create the Abstract destination", "Your Azure administrator or an Abstract implementation engineer", ("Shell",),
             '<p><code>connect-abstract.sh</code> reads the outputs and creates the destination: '
             '<a href="#build-connect">Connect Abstract with one script</a>. Or enter the values by hand: '
             '<a href="#foundation-s13">Route 1, step 13</a>.</p>',
             "The destination appears under Pipelines › Integrations › Enabled in Abstract."),
    ]
    return part("build-cli", "Route 3 · Command line", "Deploy from the command line",
                "The solution is one Bicep file compiled to one ARM template; <code>deploy.sh</code>, the Azure CLI and Terraform all "
                "deploy it from its folder.", steps(items) + then_verify())


def created_part() -> str:
    inner = (
        "<p>Seen after a deployment with the content on and five lane families. Each family rule sits on the same endpoint and carries "
        "the tags <code>abstract-lane-family</code> and <code>abstract-main-rule</code>.</p>"
        + figs(fig("ms-rg-resources", "The resource group: the endpoint abstract-dce, the main rule abstract-dcr and one rule per lane "
                                      "family (cloud, csl, endpoint, saas shown), the discovery storage account and the two workbooks"),
               fig("ms-rg-deployments", "The resource group's Deployments: the solution's deployment and one nested deployment per part "
                                        "(data plane, each family rule, content and the three playbooks), all Succeeded"),
               fig("ms-dce-overview", "The Data Collection Endpoint's Overview: Provisioning Status Succeeded, and the Logs Ingestion URL "
                                      "Abstract sends to"),
               fig("ms-dcr-main", "The main Data Collection Rule's Overview: its Immutable ID, which starts with dcr-, and its endpoint"),
               fig("ms-dcr-family", "A lane family rule, abstract-dcr-endpoint: its own Immutable ID, the same endpoint, and the tag "
                                    "abstract-lane-family : endpoint")))
    return part("build-created", "Build · what you get", "What the deployment creates",
                "The resources to look for after any route.", inner)


def templates_part() -> str:
    rows = []
    for tid in TEMPLATE_ORDER:
        t = load_template(AZURE / tid)
        button = links.azure_button(t)
        if button:
            how = f'<a href="{e(button)}" target="_blank" rel="noopener">Deploy to Azure</a>'
        elif "script" in t.formats and not t.raw.get("not_for_customers"):
            how = "Command line only"
        else:
            how = "No button"
        rows.append(f"<tr><th scope=row><b>{e(t.raw['title'])}</b><br><code>{e(tid)}</code></th>"
                    f"<td>{e(TEMPLATE_LABELS[tid])}</td><td>{how}</td></tr>")
    table = ('<div class="tbl"><table class="kv"><thead><tr><th>Template</th><th>When to use it</th><th>Deploy</th></tr></thead>'
             f'<tbody>{"".join(rows)}</tbody></table></div>')
    return part("build-templates", "Build · every template", "Which template is which",
                "The solution is the one to deploy. The others stay published because the solution is built from three of them, and each "
                "has one narrow use.", table)


def view(edition: Edition, ctx: Ctx) -> View:
    p = guide_parts()["foundation"]
    body_html, n = re.subn(r'(?=<li class="step" id="foundation-s12">)', lambda _m: connect_step(), p["body"], count=1)
    assert n == 1, "Build step 12 not found: the guide snapshot changed"
    parts = _split_parts(body_html)
    html = (choose_part() + app_part() + parts["f-register"]
            + _after(parts["f-steps"], then_verify())
            + installer_part() + cli_part()
            + parts["f-file"] + _after(parts["f-hand"], then_verify())
            + created_part() + templates_part())
    body = f'<section class="blk"><div class="wrap gd">{html}</div></section>'
    toc = [("build-choose", "Choose how to deploy"), ("build-app", "The Abstract app"), ("f-register", "Register the app first"),
           ("f-steps", "Route 1 · Deploy to Azure"), ("build-installer", "Route 2 · Guided installer"),
           ("build-cli", "Route 3 · Command line"), ("f-file", "Route 4 · Load the file"), ("f-hand", "Route 4 · Without a template"),
           ("build-created", "What the deployment creates"), ("build-templates", "Every template")]
    return View("build", "Build", C, "03 · Build", 'Choose a route, <span class="bar">then follow it.</span>', p["lede"], toc, body)
