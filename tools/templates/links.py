"""Every public link a template exposes points at the one mirror, on main."""
from __future__ import annotations

from urllib.parse import quote

from .model import PORTAL_FORM, Template

MIRROR = "IamABS3C/abstract-cloud-templates"
BRANCH = "main"


def repo_path(t: Template, file: str = "") -> str:
    return f"templates/{t.cloud}/{t.id}" + (f"/{file}" if file else "")


def raw_url(t: Template, file: str) -> str:
    return f"https://raw.githubusercontent.com/{MIRROR}/{BRANCH}/{repo_path(t, file)}"


def deploy_to_azure(t: Template) -> str:
    url = "https://portal.azure.com/#create/Microsoft.Template/uri/" + quote(raw_url(t, "azuredeploy.json"), safe="")
    if "portal-ui" in t.formats:
        form = PORTAL_FORM[t.raw["scope"]]
        seg = "/uiFormDefinitionUri/" if form == "uiFormDefinition.json" else "/createUIDefinitionUri/"
        url += seg + quote(raw_url(t, form), safe="")
    return url


def cloud_shell(t: Template) -> str:
    return ("https://shell.cloud.google.com/cloudshell/editor"
            f"?cloudshell_git_repo=https://github.com/{MIRROR}"
            f"&cloudshell_git_branch={BRANCH}"
            f"&cloudshell_workspace={repo_path(t)}"
            "&cloudshell_tutorial=TUTORIAL.md")


def azure_button(t: Template) -> str | None:
    """Deploy to Azure, when the template has one. A tenant-scope deployment from a plain
    template-URI button is unproven, so at tenant scope it needs a declared portal form."""
    if t.cloud != "azure":
        return None
    if "portal-ui" in t.formats or ("arm" in t.formats and t.raw["scope"] != "tenant"):
        return deploy_to_azure(t)
    return None


def public_links(t: Template) -> dict[str, str]:
    out = {"repo": f"https://github.com/{MIRROR}/tree/{BRANCH}/{repo_path(t)}"}
    if (u := azure_button(t)) is not None:
        out["deploy_to_azure"] = u
    if "cloud-shell" in t.formats:
        out["cloud_shell"] = cloud_shell(t)
    return out


def launch_stack_key(t: Template) -> str | None:
    """The object key a Launch Stack button opens, in the public Launch Stack bucket."""
    return repo_path(t, "template.yaml") if "launch-stack" in t.formats else None
