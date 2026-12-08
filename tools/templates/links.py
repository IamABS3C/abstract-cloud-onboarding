"""Every public link a template exposes points at its public home on main: the onboarding mirror, or the
destinations repository for a destination kit (tools/templates/homes.json says which)."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

from . import homes
from .model import PORTAL_FORM, Template

# The onboarding mirror (sources, access, foundation, monitoring). Destination kits publish to homes.DESTINATIONS.
MIRROR = homes.ONBOARDING
BRANCH = homes.BRANCH
# The onboarding app customers open without signing in. A plan's link is this, /setup/<cloud> and the
# answers that lead to the plan, so a page here and the app's plan page are the same plan.
APP_URL = "https://main.d3lmkfjwtkmxi3.amplifyapp.com"

# The public Launch Stack bucket. One file, read here, by the catalog and by the CDK stack that
# creates the bucket, so a README button can never point at a bucket the stack named differently.
LAUNCH = json.loads((Path(__file__).parent / "launch.json").read_text())
LAUNCH_BASE = f"https://{LAUNCH['bucket']}.s3.{LAUNCH['region']}.amazonaws.com"
NESTED_PREFIX = LAUNCH["nested_prefix"]
LAUNCH_BADGE = "https://s3.amazonaws.com/cloudformation-examples/cloudformation-launch-stack.png"


def repo_path(t: Template, file: str = "") -> str:
    """The template's path in the onboarding mirror's build (and in this repository)."""
    return f"templates/{t.cloud}/{t.id}" + (f"/{file}" if file else "")


def home_repo(t: Template) -> str:
    """owner/repo of the template's public home."""
    return homes.repo_of(homes.home_of_template(t.id))


def home_path(t: Template, file: str = "") -> str:
    """The template's path in its public home."""
    return homes.template_folder(t.cloud, t.id) + (f"/{file}" if file else "")


def raw_url(t: Template, file: str) -> str:
    return f"{homes.RAW_HOST}/{home_repo(t)}/{BRANCH}/{home_path(t, file)}"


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


def cloud_shell_walkthrough(path: str) -> str:
    """Open the mirror in Cloud Shell with a walkthrough that is not a template's TUTORIAL.md.
    The tutorial path is relative to the workspace, so the workspace is the walkthrough's folder."""
    folder, _, name = path.rpartition("/")
    return ("https://shell.cloud.google.com/cloudshell/editor"
            f"?cloudshell_git_repo=https://github.com/{MIRROR}"
            f"&cloudshell_git_branch={BRANCH}"
            f"&cloudshell_workspace={folder}"
            f"&cloudshell_tutorial={name}")


def azure_button(t: Template) -> str | None:
    """Deploy to Azure, when the template has one. A tenant-scope deployment from a plain
    template-URI button is unproven, so at tenant scope it needs a declared portal form."""
    if t.cloud != "azure" or t.raw.get("not_for_customers"):
        return None
    if "portal-ui" in t.formats or ("arm" in t.formats and t.raw["scope"] != "tenant"):
        return deploy_to_azure(t)
    return None


def public_links(t: Template) -> dict[str, str]:
    out = {"repo": f"https://github.com/{home_repo(t)}/tree/{BRANCH}/{home_path(t)}"}
    if (u := azure_button(t)) is not None:
        out["deploy_to_azure"] = u
    if "cloud-shell" in t.formats:
        out["cloud_shell"] = cloud_shell(t)
    return out


def launch_stack_key(t: Template) -> str | None:
    """The object key a Launch Stack button opens, in the public Launch Stack bucket."""
    return repo_path(t, "template.yaml") if "launch-stack" in t.formats else None


def launch_stack_url(t: Template, region: str | None = None) -> str | None:
    """The CloudFormation console's create-stack page, preloaded with the template's public copy."""
    key = launch_stack_key(t)
    if key is None:
        return None
    region = region or LAUNCH["region"]
    stack = f"abstract-{t.id.removeprefix('aws-')}"[:120]
    return (f"https://{region}.console.aws.amazon.com/cloudformation/home?region={region}"
            f"#/stacks/create/review?templateURL={quote(f'{LAUNCH_BASE}/{key}', safe='')}&stackName={stack}")
