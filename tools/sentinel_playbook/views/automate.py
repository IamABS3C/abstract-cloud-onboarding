"""Automate: deploy the solution from the command line with the plan's parameters file, read the outputs the destination needs,
and the two other ways in: the Codeless Connector Framework push connector and the Logs Ingestion API directly.
Facts on the push connector come from tools/sentinel-ccf/ASSESSMENT.md (lab, 2026-11-08). The Terraform section is filled here;
the connect script section is filled here and cites proof.json's connect_script_live (lab, 2026-11-11).
The push connector section shows the package's own connector page (shots ccf-*, lab 2026-11-08, scrubbed) and installs the package that
files/abstract-sentinel-push-connector.json ships, byte for byte tools/sentinel-ccf/push/mainTemplate.json. The Logs Ingestion API
section's test snippets are snippets/send-test-event.{sh,ps1}, run against the lab on 2026-11-11 (proof.json ingestion_api_test_event)."""
from __future__ import annotations

from html import escape as e

from pathlib import Path
from urllib.parse import quote

from ..guide_content import DEPLOY_SOLUTION
from ..shell import Edition, View
from . import Ctx
from ._html import beside, code, section, shot, steps
from .build import CONNECT_CMD

SNIPPETS = Path(__file__).resolve().parent.parent / "snippets"
PUSH_FILE = "abstract-sentinel-push-connector.json"
# The push connector package, served by the public mirror next to the guide (docs/sentinel-guide/files/), opened in the portal
# with its generated form (tools/sentinel_wizards/forms.py): a live list of the Sentinel workspaces, region read from the pick.
# Its address comes from tools/templates/homes.json through the wizard export, as the Builder tab builds it.
PUSH_FORM = "abstract-sentinel-push-connector.form.json"


def _push_link() -> str:
    from tools.sentinel_wizards.export import raw
    return ("https://portal.azure.com/#create/Microsoft.Template/uri/" + quote(raw("docs/sentinel-guide/files/" + PUSH_FILE), safe="")
            + "/createUIDefinitionUri/" + quote(raw("docs/sentinel-guide/files/" + PUSH_FORM), safe=""))


def _data_plane_link() -> str:
    """The data-plane-only template (endpoint, rule, table, role), exactly as its README generates the link (tools/templates/links.py,
    at the template's public home in tools/templates/homes.json)."""
    from tools.templates import links
    from tools.templates.model import load_template
    return links.deploy_to_azure(load_template(Path(__file__).resolve().parents[3] / "templates/azure/azure-destination-sentinel"))


DEPLOY_PUSH = _push_link()
DEPLOY_DATA_PLANE = _data_plane_link()
INGEST_URL = "POST {dataCollectionEndpointUrl}/dataCollectionRules/{dataCollectionRuleImmutableId}/streams/Custom-AbstractEventLogs_CL?api-version=2023-01-01"
TUTORIAL = "https://learn.microsoft.com/azure/azure-monitor/logs/tutorial-logs-ingestion-code#troubleshooting"

# Connector page field -> Abstract destination field. The connector page names are as captured (shot ccf-values).
PUSH_VALUES = [
    ("Tenant ID (Directory ID)", "tenant_id"),
    ("Client ID (Entra application ID)", "client_id"),
    ("Client secret", "client_secret: shown once, copy it before you leave the page"),
    ("Data Collection Endpoint URI", "data_collection_endpoint"),
    ("DCR Immutable ID", "data_collection_rule_id"),
    ("Log Stream Name", "log_stream_name: Custom-AbstractEventLogs_CL"),
]
# What the push path does not give you, from tools/sentinel-ccf/ASSESSMENT.md (lab, 2026-11-08) and Microsoft's push connector page.
PUSH_LIMITS = [
    ("Preview, Azure portal only", "Microsoft documents that the Deploy step needs the Microsoft Sentinel experience in the Azure portal, "
     "and that experience is supported until 31 March 2027. Abstract has not run it from the Defender portal."),
    ("Routes fixed in the package", "Deploy takes no parameters. Every lane in the package is created, and every event that goes to an ASIM, "
     "Okta or CEF table is also kept in the Abstract table, so it is stored twice. The one-deploy solution has a switch for each."),
    ("One secret, no rotation", "The portal creates the secret with an expiry it sets. Rotate it in Entra and enter the new one in Abstract."),
    ("No DCR error log", "The portal creates the rule without the diagnostic setting the one-deploy solution adds, so rows Azure refuses are not "
     "recorded in DCRLogErrors."),
]

C = "var(--mute)"
NAME = "azure-destination-sentinel-solution"

WHAT_IF = (f"az deployment group what-if \\\n  --resource-group <resource-group> --name {NAME} \\\n"
           "  --template-file azuredeploy.json \\\n  --parameters @plan.parameters.json \\\n"
           "  --parameters workspaceName=<workspace> principalId=<abstract-app-object-id>")
CREATE = WHAT_IF.replace("what-if", "create", 1)
BICEP = CREATE.replace("azuredeploy.json", "main.bicep")
OUTPUTS = f"az deployment group show \\\n  --resource-group <resource-group> --name {NAME} \\\n  --query properties.outputs"
DEPLOY_SH = "./deploy.sh <resource-group> --parameters @plan.parameters.json\n./deploy.sh <resource-group> --yes --parameters @plan.parameters.json"

TF_INIT = "cd templates/azure/azure-destination-sentinel-solution/terraform\nterraform init"
TF_PLAN = ("terraform plan \\\n  -var resource_group_name=<resource-group> \\\n  -var workspaceName=<workspace> \\\n"
           "  -var principalId=<abstract-app-object-id> \\\n  -var 'nativeVendors=[\"okta\"]'")
TF_APPLY = TF_PLAN.replace("terraform plan", "terraform apply", 1)

DESTINATION = [
    ("dataCollectionEndpointUrl", "Output of the deployment"),
    ("dataCollectionRuleImmutableId", "Output of the deployment"),
    ("logStreamName", "Output of the deployment: Custom-AbstractEventLogs_CL"),
    ("Client ID, secret, tenant ID", "The Abstract app's Entra registration"),
]


def view(edition: Edition, ctx: Ctx) -> View:
    cli = steps([
        ("Export the plan", 'On the <a href="#plan">Plan</a> tab, select <b>Download parameters</b>. It saves <code>plan.parameters.json</code>.', None),
        ("Preview the change", "<code>what-if</code> shows what the deployment would create or change, and changes nothing.", None),
        ("Deploy", "<code>create</code> runs the same deployment. A second <code>--parameters</code> adds the values the plan does not set.", None),
        ("Read the outputs", "The deployment's outputs carry the values the Abstract destination needs.", None),
    ])
    cmds = (code(WHAT_IF, "Azure CLI · preview") + code(CREATE, "Azure CLI · deploy the ARM template")
            + code(BICEP, "Azure CLI · or deploy the Bicep source") + code(OUTPUTS, "Azure CLI · read the outputs"))
    script = (
        '<p class="fine">The template folder also carries <code>deploy.sh</code>, which runs the preview, and the deployment with <code>--yes</code>. '
        "It runs from its own folder, so put <code>plan.parameters.json</code> next to it. "
        "On a new workspace with ASIM on, Azure can refuse the first rule with <code>InvalidOutputTable</code> while Microsoft Sentinel creates the ASIM "
        "tables; the script then waits 3 minutes and deploys once more.</p>" + code(DEPLOY_SH, "Shell")
    )
    dest_rows = "".join(f"<tr><th scope=\"row\"><code>{e(k)}</code></th><td>{e(v)}</td></tr>" for k, v in DESTINATION)
    dest = (f'<div class="tblwrap"><table class="tbl"><thead><tr><th>Destination field</th><th>Where it comes from</th></tr></thead>'
            f'<tbody>{dest_rows}</tbody></table></div>'
            '<p class="fine">The Abstract app needs <b>Monitoring Metrics Publisher</b> on the Data Collection Rule only: all the Logs Ingestion API needs. '
            'It cannot read data or change the rule. The deployment grants it when <code>principalId</code> is set.</p>')
    facts = ctx.proof["facts"]
    flows, years = facts["ccf_push_dataflows"]["value"], facts["ccf_push_secret_years"]["value"]
    ways = (
        '<div class="choose ways">'
        '<div class="opt rec"><span class="badge">Default</span><h4>One-deploy solution</h4><code>azuredeploy.json · main.bicep</code>'
        '<div class="gc"><div class="g"><b>Gives you</b>The data plane and the Abstract content in one deployment, every route a parameter, '
        'from the portal form or the command line, with DCR error logging on.</div>'
        '<div class="c"><b>Costs you</b>An Entra app for Abstract, created by you or by the app template.</div></div>'
        '<div class="lights"><span>Bicep</span><span>ARM</span><span>az CLI</span></div>'
        f'<div class="acts"><a class="cta" href="{e(DEPLOY_SOLUTION)}" target="_blank" rel="noopener">Deploy to Azure <i>→</i></a>'
        '<a class="cta ghost" href="#automate-cli">Command line <i>↓</i></a></div></div>'
        '<div class="opt"><h4>Codeless Connector push</h4><code>Content hub data connector</code>'
        '<div class="gc"><div class="g"><b>Gives you</b>One Deploy click on the connector page. In Abstract\'s lab it created the Entra app and secret, '
        f'the endpoint, a rule with {e(str(flows))} dataflows, the tables and the role.</div>'
        '<div class="c"><b>Costs you</b>Preview, deployed from Microsoft Sentinel in the Azure portal. The routes are set when the package is built, '
        f'not at Deploy, and the secret the portal creates lasts {e(str(years))} years.</div></div>'
        '<div class="lights"><span>Azure portal</span><span>Preview</span></div>'
        f'<div class="acts"><a class="cta" href="{e(DEPLOY_PUSH)}" target="_blank" rel="noopener">Install the connector <i>→</i></a>'
        '<a class="cta ghost" href="#automate-ccf">Steps <i>↓</i></a></div></div>'
        '<div class="opt"><h4>Logs Ingestion API</h4><code>DCE · DCR · stream</code>'
        '<div class="gc"><div class="g"><b>Gives you</b>The API the Abstract destination sends with: one endpoint, one rule, one stream, '
        'and the rule\'s dataflows decide each table.</div>'
        '<div class="c"><b>Costs you</b>You create and keep the endpoint, rule, tables and role yourself.</div></div>'
        '<div class="lights"><span>REST</span><span>Monitoring Metrics Publisher</span></div>'
        f'<div class="acts"><a class="cta" href="{e(DEPLOY_DATA_PLANE)}" target="_blank" rel="noopener">Deploy the data plane <i>→</i></a>'
        '<a class="cta ghost" href="#automate-api">Steps <i>↓</i></a></div></div>'
        '</div>'
    )
    tf_steps = steps([
        ("Initialise", "Downloads the <code>azurerm</code> provider. Sign in to Azure first (<code>az login</code>).", None),
        ("Plan", "Every variable is a parameter of the solution, by the same name. <code>resource_group_name</code> is the only one with no default: "
                 "the resource group must already exist.", None),
        ("Apply", "Terraform runs the solution's own <code>azuredeploy.json</code> as one deployment, so it deploys what the Deploy to Azure button does. "
                  "Anything without its own variable goes in <code>extra_parameters</code>, by its exact name.", None),
    ])
    tf_code = code(TF_INIT, "Shell") + code(TF_PLAN, "Terraform · preview") + code(TF_APPLY, "Terraform · deploy")
    tf_proof = ('<p class="fine"><b>What is proven.</b> <code>terraform test</code>, run offline with a mock provider, passes its 3 checks: the plan carries your choices '
                'into the template parameters, deploys the solution template, and lets <code>extra_parameters</code> override a variable. '
                'Run <code>plan</code> and read it before the first <code>apply</code>.</p>'
                + code("terraform init -backend=false\nterraform test", "Shell · offline check, no Azure login"))
    tf = section("automate-terraform", "Automate · Terraform", 'The same deployment, <span class="bar">from Terraform.</span>',
                 "A thin wrapper in the template's <code>terraform</code> folder. Terraform tracks the deployment; the resources are the template's.",
                 beside(tf_steps, tf_code) + tf_proof, C)
    connect_steps = steps([
        ("Read the outputs", "It runs <code>az deployment group show</code> and takes the Data Collection Endpoint, the Data Collection Rule ID, the log stream name and the tenant ID from the deployment. It finds the app's client ID from the deployment unless you pass <code>--client-id</code>.", None),
        ("Look the destination up", "It finds an existing destination by name, across every page of results. Two with the same name, or one that is not an Azure Sentinel Destination, stops the run before anything is written.", None),
        ("Create or update", "No match creates the destination; a match updates it in place, so a second run leaves one. An update keeps whether the destination is switched on or off.", None),
        ("Verify", "It reads the destination back and checks every value that is not a secret against the deployment. Abstract masks the secret, so that one cannot be read back.", None),
    ])
    connect_notes = (
        '<p class="fine"><b>Secrets.</b> The app\'s secret and the Abstract API key come from Key Vault (<code>--client-secret-uri</code>, <code>--api-key-uri</code>) '
        'or from the environment (<code>AZURE_CLIENT_SECRET</code>, <code>ABSTRACT_API_KEY</code>). They are held in shell variables and sent through a private '
        'temporary file that is removed on exit, never on a command line, and the script does not print them. <code>--api</code> must be https. '
        '<code>--dry-run</code> prints the plan and writes nothing, and it does not read the app\'s secret.</p>'
        f'<p class="fine"><b>What is proven.</b> {e(str(facts["connect_script_live"]["value"]))}, in Abstract\'s lab on 2026-11-11. '
        'The offline tests also cover a name that belongs to another kind of destination, an http API, and a duplicate name on a later page.</p>'
        '<p><a href="files/connect-abstract.sh" download>Download connect-abstract.sh</a></p>'
    )
    connect = section("automate-connect-section", "Automate · connect Abstract", 'Create the destination <span class="bar">from the outputs.</span>',
                      "One script turns the deployment's outputs into the Sentinel destination in Abstract. It is the alternative to copying the values by hand in "
                      "<a href=\"#build\">Build</a>, step 11.",
                      beside(connect_steps, code(CONNECT_CMD, "Shell")) + connect_notes, C)
    push_steps = steps([
        ("Install the package", 'Select <b>Install the connector</b>. On <b>Basics</b>, pick the workspace\'s subscription and resource group. On '
         '<b>Workspace</b>, pick it from the list, which shows only the workspaces in that group that run Microsoft Sentinel; its region is '
         'read from the pick. Then <b>Review + create</b> and <b>Create</b>. '
         'It adds the connector, its content and the lake table. It sends nothing and creates no app. '
         f'Or download <a href="files/{PUSH_FILE}" download>{PUSH_FILE}</a> and load it in <b>Deploy a custom template</b> › '
         '<b>Build your own template in the editor</b> › <b>Load file</b>.', "Deploy to Azure › Basics › Workspace › Review + create"),
        ("Open the connector page", "Microsoft Sentinel in the Azure portal, then <b>Data connectors</b>. Select "
         "<b>Abstract Security (Push, one-click lanes)</b> and <b>Open connector page</b>.",
         "Azure portal › Microsoft Sentinel › Configuration › Data connectors"),
        ("Deploy", "The person who clicks needs Application Developer in Entra ID, to create the app, and Owner or User Access Administrator, to grant "
         "its role on the rule. Select <b>Deploy Abstract Security push connector resources</b>, then <b>OK</b>. "
         "Close the notifications pane first: while it is open, the click does not raise the confirmation.", "Connector page › Configuration › 1"),
        ("Copy the values", "The page fills in the tenant, the new app\'s client ID and secret, the endpoint and the rule. "
         "Copy the secret now: the page shows it once.", "Connector page › Configuration › 2"),
        ("Create the destination in Abstract", 'Paste them into the Azure Sentinel destination, as in <a href="#foundation-s13">Build, step 13</a>. '
         'Then send one test event, <a href="#automate-api-test">below</a>, to see it land.', None),
    ])
    value_rows = "".join(f"<tr><th scope=\"row\">{e(k)}</th><td><code>{e(v.split(':')[0])}</code>{e(v[len(v.split(':')[0]):])}</td></tr>"
                         for k, v in PUSH_VALUES)
    push_values = (f'<div class="tblwrap"><table class="tbl"><thead><tr><th>On the connector page</th><th>In the Abstract destination</th></tr></thead>'
                   f'<tbody>{value_rows}</tbody></table></div>')
    limit_rows = "".join(f"<li><b>{e(k)}.</b> {e(v)}</li>" for k, v in PUSH_LIMITS)
    push_body = (
        f'<div class="acts"><a class="cta" href="{e(DEPLOY_PUSH)}" target="_blank" rel="noopener">Install the connector <i>→</i></a>'
        f'<a class="cta ghost" href="files/{PUSH_FILE}" download>Download the package <i>↓</i></a></div>'
        + beside(push_steps, shot(ctx.shots.get("ccf-connector"), "The Abstract push connector page before Deploy: prerequisites, the Deploy button and empty connection fields",
                                  "Example Azure tenant · the connector page before Deploy"))
        + '<div class="shots3">'
        + shot(ctx.shots.get("ccf-gallery"), "Microsoft Sentinel Data connectors with Abstract Security (Push, one-click lanes) listed",
               "Data connectors · the installed connector")
        + shot(ctx.shots.get("ccf-confirm"), "Microsoft's confirmation after Deploy: it creates a data collection endpoint if none exists",
               "Deploy › Microsoft's confirmation")
        + shot(ctx.shots.get("ccf-values"), "The connector page after Deploy: tenant ID, client ID and a masked secret filled in, with the secret's expiry date",
               "After Deploy · the values, secret masked")
        + '</div>' + push_values
        + f'<div class="keepnote"><b>Before you choose it</b><ul class="limits">{limit_rows}</ul></div>'
        + f'<p class="fine"><b>What is proven.</b> {e(str(facts["ccf_push_first_click"]["value"]))} '
          f'{e(str(facts["ccf_push_destination_call"]["value"]))}.</p>'
    )
    push = section("automate-ccf", "Automate · Codeless Connector push", 'One click <span class="bar">on the connector page.</span>',
                   "A Microsoft Sentinel data connector that builds the Azure side for you, app included. It writes the same stream the Abstract destination "
                   "sends, so nothing changes in Abstract.", push_body, C)

    send_sh = (SNIPPETS / "send-test-event.sh").read_text(encoding="utf-8")
    send_ps = (SNIPPETS / "send-test-event.ps1").read_text(encoding="utf-8")
    check = (SNIPPETS / "check-test-event.kql").read_text(encoding="utf-8")
    api_steps = steps([
        ("Create the endpoint, table and rule", 'Deploy the data plane on its own with <b>Deploy the data plane</b>, or build it by hand in the portal: '
         '<a href="#f-hand">Build › Without a template</a>. The table\'s columns come from '
         '<a href="files/all_fields.json" download>all_fields.json</a> and its transformation from '
         '<a href="files/all_fields.transform.txt" download>all_fields.transform.txt</a>.', None),
        ("Grant the role", "<b>Monitoring Metrics Publisher</b> on the rule, for the Abstract app. It is the only role sending needs. "
         "Azure can take up to 30 minutes to apply it.", "Data collection rule › Access control (IAM)"),
        ("Send one test event", "With the snippet below, as the Abstract app. <b>HTTP 204</b> means Azure accepted it.", None),
        ("See it land", "Run the query in the workspace\'s <b>Logs</b>. The first rows in a new table can take up to 15 minutes.", "Workspace › Logs"),
    ])
    api_ref = (f'<div class="tblwrap"><table class="tbl"><tbody>'
               f'<tr><th scope="row">Request</th><td><code class="brk">{e(INGEST_URL)}</code></td></tr>'
               '<tr><th scope="row">Token</th><td>Client credentials for the Abstract app, scope <code>https://monitor.azure.com/.default</code></td></tr>'
               '<tr><th scope="row">Body</th><td>A JSON array of records, at most 1 MB per call</td></tr>'
               '<tr><th scope="row">Success</th><td><code>204</code>, no body</td></tr>'
               '</tbody></table></div>')
    errors = [("403", "The app has no Monitoring Metrics Publisher on this rule yet, or the role has not applied. Wait up to 30 minutes."),
              ("413", "The call is over 1 MB. Send fewer records per call."),
              ("429", "Over the rule's limits. Wait for the time in the Retry-After header."),
              ("AADSTS7000215", "The secret is wrong. Often the secret's ID was pasted instead of its value."),
              ("No rows", "The first rows in a new table can take up to 15 minutes.")]
    err_rows = "".join(f'<tr><th scope="row"><code>{e(k)}</code></th><td>{e(v)}</td></tr>' for k, v in errors)
    api_test = (
        '<div id="automate-api-test">'
        + code(send_sh, "Bash · Azure Cloud Shell") + code(send_ps, "PowerShell · Azure Cloud Shell") + code(check, "KQL · the workspace's Logs")
        + f'<p class="fine"><b>What is proven.</b> {e(str(facts["ingestion_api_test_event"]["value"]))}.</p>'
        + f'<div class="tblwrap"><table class="tbl"><thead><tr><th>You see</th><th>What it means</th></tr></thead><tbody>{err_rows}</tbody></table></div>'
        + f'<p class="fine">Codes and limits as Microsoft documents them: <a href="{e(TUTORIAL)}" target="_blank" rel="noopener">Logs Ingestion API troubleshooting</a>. '
          'The secret is read at a prompt, so it is not in the shell history.</p></div>'
    )
    api_body = (
        f'<div class="acts"><a class="cta" href="{e(DEPLOY_DATA_PLANE)}" target="_blank" rel="noopener">Deploy the data plane <i>→</i></a>'
        '<a class="cta ghost" href="#f-hand">Build it by hand <i>→</i></a>'
        '<a class="cta ghost" href="files/all_fields.json" download>all_fields.json <i>↓</i></a></div>'
        + beside(api_steps, api_ref) + api_test
    )
    api = section("automate-api", "Automate · Logs Ingestion API", 'Build it yourself, <span class="bar">then test it.</span>',
                  "The API underneath every way in. The Abstract destination sends to one stream on one rule; the rule decides each table. "
                  "This path builds the Abstract table alone, so the ASIM, vendor and lake routes need the one-deploy solution or the connector.", api_body, C)

    body = (
        section("automate-ways", "Automate · three ways in", 'Choose how Azure <span class="bar">gets built.</span>',
                "Each way builds a Data Collection Rule that writes each event to its table through the Logs Ingestion API. The figures on the Start tab "
                "were measured on the one-deploy solution; the push connector's figures come from a separate test run.", ways, C)
        + section("automate-cli", "Automate · command line", 'Deploy your plan <span class="bar">from a shell.</span>',
                "The solution is one Bicep file, compiled to one ARM template. Your plan's parameters file sets its routes.",
                beside(cli, cmds) + script, C)
        + f'<div data-hook="automate-terraform">{tf}{ctx.slots.get("automate-terraform", "")}</div>'
        + section("automate-outputs", "Automate · outputs", 'The values the destination <span class="bar">needs.</span>', None,
                  beside(dest, shot(ctx.shots.get("ms-deploy-outputs"), "A deployment's outputs page",
                                    "Example Azure tenant · the deployment's Outputs")), C)
        + f'<div data-hook="automate-connect">{connect}{ctx.slots.get("automate-connect", "")}</div>'
        + push + api
    )
    return View("automate", "Automate", C, "Automate", 'Every click, <span class="bar">as code.</span>',
                "Three ways to build the Azure side, each with its own steps: the one-deploy solution from the command line, the Codeless Connector push "
                "connector, and the Logs Ingestion API directly.",
                [("automate-ways", "Three ways in"), ("automate-cli", "Command line"), ("automate-outputs", "Destination values"),
                 ("automate-connect-section", "Connect script"), ("automate-ccf", "Codeless Connector push"), ("automate-api", "Logs Ingestion API")], body)
