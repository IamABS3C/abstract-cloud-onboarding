#!/usr/bin/env python3
"""Write the customer-facing READMEs from the app catalog, so the template repos, the
consolidated repo and the Cloud Onboarding app say the same thing about every template.

Short by design: a picture, one line, the scope and a deploy button per template. The
detail lives on each template's page in the app and in the template's own docs.

  python3 app/catalog/build_catalog.py        # builds app/.build/data/catalog.json
  python3 export/gen_public_readmes.py        # writes export/public-README*.md
  python3 export/gen_public_readmes.py --check  # exits 1 if the committed READMEs are stale
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "app/.build/data/catalog.json"
APP = "https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/"
AZURE_BADGE = "https://aka.ms/deploytoazurebutton"
NAMES = {"aws": "AWS", "azure": "Azure", "gcp": "Google Cloud"}
REPOS = {"aws": "abstract-aws-templates", "azure": "abstract-azure-templates", "gcp": "abstract-gcp-templates"}
# Where each cloud's tree sits in the master, and so what to strip for its own flattened repo.
PREFIX = {"aws": "templates/aws/", "azure": "templates/azure/", "gcp": "templates/gcp/terraform/"}
# The shell example is the start-here template's own deploy command, paths made repo-relative.
START = {"aws": ("AWS CloudShell", "aws.s3-sqs.cloudformation"), "azure": ("Azure Cloud Shell", "azure.event-hub.source"), "gcp": ("Google Cloud Shell", "gcp.pubsub.audit-logs")}


def first_sentence(text: str) -> str:
    s = (text or "").strip().split(". ")[0].rstrip(".")
    return s + "." if s else ""


def diagram_name(e: dict) -> str | None:
    """The PNG each repo ships beside its README, under images/diagrams/."""
    d = e.get("diagram")
    return Path(d).with_suffix(".png").name if d else None


SHELL_BADGE = "https://gstatic.com/cloudssh/images/open-btn.svg"


def cloud_shell_url(e: dict) -> str | None:
    """A GCP template opens straight into Cloud Shell from its public repository, on its own
    tutorial. The template repositories are public, so no sign-in to the app is needed."""
    for f in e.get("formats") or []:
        path = (f or {}).get("path", "")
        if f.get("kind") == "terraform" and path.startswith(PREFIX["gcp"]):
            rel = path[len(PREFIX["gcp"]):]
            return ("https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/"
                    f"{REPOS['gcp']}&cloudshell_git_branch=main&cloudshell_workspace={rel}&cloudshell_tutorial=TUTORIAL.md")
    return None


def deploy_cell(e: dict) -> str:
    d = e.get("deploy") or {}
    if d.get("azure_portal"):
        return f"[![Deploy to Azure]({AZURE_BADGE})]({d['azure_portal']})"
    if e.get("cloud") == "gcp" and (url := cloud_shell_url(e)):
        return f"[![Open in Cloud Shell]({SHELL_BADGE})]({url})"
    label = "Launch Stack" if d.get("launch_stack") else "Deploy"
    return f"[{label}]({APP}{e['id']})"


def row(e: dict, img_prefix: str) -> str:
    img = diagram_name(e)
    pic = f'<img src="{img_prefix}{img}" width="180" alt="">' if img else ""
    return f"| {pic} | **{e['title']}** | {e['scope']} | {deploy_cell(e)} |"


# One order everywhere: what you set up first, then what sends logs, then everything else.
KINDS = [("foundation", "Set up first"), ("source", "Sources"), ("access", "Access"), ("destination", "Destinations"),
         ("monitoring", "Monitoring"), ("archive", "Archive")]


def table(entries: list[dict], img_prefix: str) -> list[str]:
    rows = ["| | Template | Scope | Deploy |", "|---|---|---|---|"]
    for kind, label in KINDS:
        group = [e for e in entries if e.get("category") == kind]
        if group:
            rows.append(f"| | **{label}** | | |")
            rows += [row(e, img_prefix) for e in group]
    return rows


def renamed(cloud: str) -> list[str]:
    """A folded note for anyone with an older copy, from the table in docs/NAMING.md."""
    rows = []
    for line in (ROOT / "docs/NAMING.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if len(cells) != 2 or cells[0] == cells[1] or not cells[0] or set(cells[0]) <= {"-", " "}:
            continue
        if (cloud == "gcp" and cells[0].startswith("deployments/")) or (cloud == "aws" and cells[0].endswith(".yaml")):
            rows.append(f"`{cells[0]}` → `{cells[1]}`  ")
    if not rows:
        return []
    what = "folders" if cloud == "gcp" else "files"
    note = ("Move your `backend.tf`, `terraform.tfvars`, `.terraform/` and any local state into the new folder before `plan`. "
            "State keys keep the old names, so remote state is still found.") if cloud == "gcp" else \
           "Deployed stacks are unaffected. Re-publish before updating a multi-source stack, since it loads the child templates by name."
    return ["<details><summary>Renamed " + what + " (for older copies)</summary>", "", *rows, "", note, "", "</details>", ""]


def cloud_readme(cloud: str, entries: list[dict]) -> str:
    name = NAMES[cloud]
    title, start = START[cloud]
    e0 = next(e for e in entries if e["id"] == start)
    cmd = (e0.get("deploy_command") or "").strip().replace(PREFIX[cloud], "")
    L = [
        f"# Abstract Security — {name} templates", "",
        f"Everything needed to send {name} logs to Abstract. Each template lists what it creates and what it never touches; "
        "you deploy it in your own account, with your own credentials.", "",
    ]
    if cloud == "gcp":
        L += ["## Guided setup (recommended)", "",
              "One walkthrough creates and checks everything, in order: project, permissions, pipeline, "
              "Data Access, Google Workspace and alerts. Nothing changes until you say yes.", "",
              "```bash", f"git clone https://github.com/IamABS3C/{REPOS[cloud]}.git && cd {REPOS[cloud]}",
              "cloudshell launch-tutorial WALKTHROUGH.md     # in Cloud Shell: opens the walkthrough beside the terminal",
              "./scripts/abstract-gcp-setup.sh               # anywhere with gcloud; add --check to verify only", "```", "",
              "## Templates", ""]
    L += [*table(entries, "images/diagrams/"), ""]
    if cloud == "azure":
        L += ["**Deploy to Azure** opens the portal with the template loaded. The other links open the template in Abstract Cloud Onboarding (sign-in required), which also has a one-click cloud shell option.", ""]
    elif cloud == "gcp":
        L += ["**Open in Cloud Shell** clones this repository into your own Cloud Shell and opens the template's step-by-step tutorial beside the terminal.", ""]
    else:
        L += ["**Launch Stack** and **Deploy** open the template in Abstract Cloud Onboarding (sign-in required): one click to the console or to a cloud shell with the template already downloaded. Without an account, use the commands below.", ""]
    L += [f"## Or from {title}", "", "```bash", f"git clone https://github.com/IamABS3C/{REPOS[cloud]}.git && cd {REPOS[cloud]}", cmd, "```", "",
          "Each template's parameters, permissions and checks are in the file itself and in `docs/`.", "", *renamed(cloud)]
    return "\n".join(L)


def all_readme(by: dict[str, list[dict]]) -> str:
    L = ["# Abstract Cloud Templates", "", "Every template for sending AWS, Azure and Google Cloud logs to Abstract, in one repository.", ""]
    for cloud in ("aws", "azure", "gcp"):
        L += [f"## {NAMES[cloud]}", "", *table(by[cloud], "assets/diagrams/"), ""]
    L += ["Templates live under `templates/<cloud>/`. Details for each are in Abstract Cloud Onboarding and in the template's own docs.", ""]
    return "\n".join(L)


def main() -> int:
    c = json.loads(CATALOG.read_text(encoding="utf-8"))
    by = {k: [e for e in c["entries"] if e["cloud"] == k] for k in NAMES}
    out = {f"public-README-{k}.md": cloud_readme(k, v) for k, v in by.items()}
    out["public-README.md"] = all_readme(by)
    stale = [n for n, t in out.items() if not (ROOT / "export" / n).is_file() or (ROOT / "export" / n).read_text(encoding="utf-8") != t]
    if "--check" in sys.argv:
        for n in stale:
            print(f"stale: export/{n}", file=sys.stderr)
        return 1 if stale else 0
    for n, t in out.items():
        (ROOT / "export" / n).write_text(t, encoding="utf-8")
        print(f"wrote export/{n} ({len(t.split())} words)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
