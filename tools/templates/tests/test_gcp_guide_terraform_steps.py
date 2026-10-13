"""The Google Cloud guide: a step that hands off to Terraform says so first, and why; the guided core never does.

Measured on a live run (2026-10-12): the network-threat tutorial's sudden "Set these in terraform.tfvars" block,
mid-guide, read as part of the guided script. Now a step that uses Terraform opens with "This step uses Terraform,
because ...", then where to run it and its commands, before any tfvars. The script steps (1 to 10) never mention
tfvars. And the templates whose records Abstract does not keep are listed, never planned, and open with a warning.
"""
import re
from pathlib import Path

from tools.templates import guides

REPO = Path(__file__).resolve().parents[3]
G = guides.load(REPO / "tools" / "guides" / "gcp.yml")
NOT_KEPT = ("Abstract does not keep these logs today. Deploying this template costs money in Google Cloud and adds "
            "nothing in Abstract until Abstract's Google Cloud integration supports these records.")


def _steps():
    for p in G["plans"]:
        for s in guides.resolve(G, p):
            yield p["id"], s
    for s in [*G["before"], *G["after"]]:
        yield "-", s


def test_a_step_that_uses_terraform_says_so_first_and_why():
    found = []
    for plan, s in _steps():
        text = f"{s.get('do', '')} {s.get('commands', '')}".lower()
        if s.get("template") and ("terraform" in text or "deploy.sh" in text) and "abstract-gcp-setup.sh" not in s.get("commands", ""):
            if not re.match(r"This step uses Terraform, because \S", " ".join(s["do"].split())):
                found.append((plan, s["template"]))
            assert f"templates/gcp/{s['template']}" in s.get("commands", ""), (plan, s["template"])   # where to run it
    assert found == []
    assert sum(1 for _, s in _steps() if " ".join(s.get("do", "").split()).startswith("This step uses Terraform")) >= 3


def test_the_guided_core_never_jumps_to_tfvars():
    for plan, s in _steps():
        if "abstract-gcp-setup.sh" in s.get("commands", ""):
            assert "tfvars" not in " ".join(str(v) for v in s.values()), (plan, s.get("commands"))


def test_templates_abstract_does_not_keep_are_listed_never_planned_and_open_with_the_warning():
    listed = {a["template"] for a in G["not_collected"]}
    assert listed == {"gcp-source-network-threat-logs", "gcp-source-security-command-center-findings",
                      "gcp-source-asset-and-iam-changes"}
    assert not listed & {s.get("template") for _, s in _steps()}
    for tid in listed:
        folder = REPO / "templates" / "gcp" / tid
        tut = folder / "TUTORIAL.md"
        body = tut.read_text(encoding="utf-8").split("</walkthrough-tutorial-duration>", 1)[1].lstrip()
        assert body.startswith("> [!WARNING]") and NOT_KEPT in " ".join(body.split("\n\n", 1)[0].split()), tid
        readme = (folder / "README.md").read_text(encoding="utf-8").split("-->", 1)[1].lstrip()
        assert readme.startswith("> [!WARNING]") and NOT_KEPT in readme.split("\n\n", 1)[0], tid
    page = (REPO / "docs" / "public" / "gcp" / "GUIDE.md").read_text(encoding="utf-8")
    assert "## Not collected by Abstract yet" in page and "FILTERS.md, Where each source is turned on" in page
