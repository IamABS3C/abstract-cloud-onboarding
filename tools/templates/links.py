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
