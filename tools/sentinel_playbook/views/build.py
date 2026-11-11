"""Build: the guide's Foundation, carried over whole. Prerequisites, the one deployment's form tabs, connecting Abstract, and the
Register-first and Load-file alternatives."""
from __future__ import annotations

import re
from html import escape as e

from ..guide_bridge import guide_parts, without_part_title
from ..shell import Edition, View
from . import Ctx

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


def view(edition: Edition, ctx: Ctx) -> View:
    p = guide_parts()["foundation"]
    html, n = re.subn(r'(?=<li class="step" id="foundation-s12">)', lambda _m: connect_step(), without_part_title(p["body"]), count=1)
    assert n == 1, "Build step 12 not found: the guide snapshot changed"
    body = f'<section class="blk"><div class="wrap gd">{html}</div></section>'
    return View("build", "Build", C, "03 · Build", 'Set up once, <span class="bar">per workspace.</span>', p["lede"], list(p["toc"]), body)
