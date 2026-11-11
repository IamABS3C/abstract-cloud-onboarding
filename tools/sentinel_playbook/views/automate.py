"""Automate: deploy the solution from the command line with the plan's parameters file, read the outputs the destination needs,
and the two other ways in: the Codeless Connector Framework push connector and the Logs Ingestion API directly.
Facts on the push connector come from tools/sentinel-ccf/ASSESSMENT.md (lab, 2026-11-08). The Terraform section is filled here;
the connect script section is filled here and cites proof.json's connect_script_live (lab, 2026-11-11)."""
from __future__ import annotations

from html import escape as e

from ..shell import Edition, View
from . import Ctx
from ._html import beside, code, section, shot, steps
from .build import CONNECT_CMD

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
        '<div class="lights"><span>Bicep</span><span>ARM</span><span>az CLI</span></div></div>'
        '<div class="opt"><h4>Codeless Connector push</h4><code>Content hub data connector</code>'
        '<div class="gc"><div class="g"><b>Gives you</b>One Deploy click on the connector page. In Abstract\'s lab it created the Entra app and secret, '
        f'the endpoint, a rule with {e(str(flows))} dataflows, the tables and the role.</div>'
        '<div class="c"><b>Costs you</b>Preview, deployed from Microsoft Sentinel in the Azure portal. The routes are set when the package is built, '
        f'not at Deploy, and the secret the portal creates lasts {e(str(years))} years.</div></div>'
        '<div class="lights"><span>Azure portal</span><span>Preview</span></div></div>'
        '<div class="opt"><h4>Logs Ingestion API</h4><code>DCE · DCR · stream</code>'
        '<div class="gc"><div class="g"><b>Gives you</b>The API the Abstract destination sends with: one endpoint, one rule, one stream, '
        'and the rule\'s dataflows decide each table.</div>'
        '<div class="c"><b>Costs you</b>You create and keep the endpoint, rule, tables and role yourself.</div></div>'
        '<div class="lights"><span>REST</span><span>Monitoring Metrics Publisher</span></div></div>'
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
                '<b>Not proven:</b> it has not been applied in a lab. Run <code>plan</code> and read it before the first <code>apply</code>.</p>'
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
        'The offline tests also cover a name that belongs to another kind of destination, an http API, and a duplicate name on a later page. '
        '<b>Not proven:</b> a customer\'s own tenant, and a Key Vault behind a private endpoint.</p>'
        '<p><a href="files/connect-abstract.sh" download>Download connect-abstract.sh</a></p>'
    )
    connect = section("automate-connect-section", "Automate · connect Abstract", 'Create the destination <span class="bar">from the outputs.</span>',
                      "One script turns the deployment's outputs into the Sentinel destination in Abstract. It is the alternative to copying the values by hand in "
                      "<a href=\"#build\">Build</a>, step 11.",
                      beside(connect_steps, code(CONNECT_CMD, "Shell")) + connect_notes, C)
    body = (
        section("automate-cli", "Automate · command line", 'Deploy your plan <span class="bar">from a shell.</span>',
                "The solution is one Bicep file, compiled to one ARM template. Your plan's parameters file sets its routes.",
                beside(cli, cmds) + script, C)
        + f'<div data-hook="automate-terraform">{tf}{ctx.slots.get("automate-terraform", "")}</div>'
        + section("automate-outputs", "Automate · outputs", 'The values the destination <span class="bar">needs.</span>', None,
                  beside(dest, shot(ctx.shots.get("ms-deploy-outputs"), "A deployment's outputs page",
                                    "Example Azure tenant · the deployment's Outputs")), C)
        + f'<div data-hook="automate-connect">{connect}{ctx.slots.get("automate-connect", "")}</div>'
        + section("automate-ways", "Automate · three ways in", 'Choose how Azure <span class="bar">gets built.</span>',
                  "Each way builds a Data Collection Rule that writes each event to its table through the Logs Ingestion API. The figures on the Start tab were measured on the one-deploy solution; the push connector's figures below come from a separate lab run.", ways, C)
    )
    return View("automate", "Automate", C, "Automate", 'Every click, <span class="bar">as code.</span>',
                "The same deployment from the command line, with the parameters file from your plan, and the other ways to build the Azure side.",
                [("automate-cli", "Command line"), ("automate-outputs", "Destination values"), ("automate-connect-section", "Connect script"), ("automate-ways", "Three ways in")], body)
