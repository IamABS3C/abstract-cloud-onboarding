"""The Google Cloud guide: a step that hands off to Terraform says so first, and why; the guided core never does.

Measured on a live run (2026-10-12): the network-threat tutorial's sudden "Set these in terraform.tfvars" block,
mid-guide, read as part of the guided script. Now a step that uses Terraform opens with "This step uses Terraform,
because ...", then where to run it and its commands, before any tfvars. The script steps (1 to 10) never mention
tfvars. The templates the extended GCP Pub/Sub parser keeps are planned and open with a note; a template Abstract does
not keep at all would open with a warning and offer no Connect Abstract step.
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
    for s in [*G.get("before", []), *G.get("after", [])]:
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


def test_templates_the_extended_parser_keeps_are_planned_and_open_with_the_note():
    # Until 2026-10-19 these three were "not collected": listed, never planned, opening with a warning. Measured on an
    # Abstract test tenant, the extended GCP Pub/Sub parser keeps them, so they are planned, each opens with a note
    # saying what its configuration needs, and its tutorial has a Connect Abstract step.
    three = {"gcp-source-network-threat-logs", "gcp-source-security-command-center-findings",
             "gcp-source-asset-and-iam-changes"}
    assert not G.get("not_collected")
    assert three <= {s.get("template") for _, s in _steps()}
    for tid in three:
        folder = REPO / "templates" / "gcp" / tid
        body = (folder / "TUTORIAL.md").read_text(encoding="utf-8").split("</walkthrough-tutorial-duration>", 1)[1].lstrip()
        first = " ".join(body.split("\n\n", 1)[0].split())
        assert body.startswith("> [!NOTE]") and "extended GCP Pub/Sub parser" in first, tid
        assert "not in the managed integration yet" in first and "Cloud Audit Logs only" in first, tid
        assert "Connect Abstract.**" in body, tid
        readme = (folder / "README.md").read_text(encoding="utf-8").split("-->", 1)[1].lstrip()
        assert readme.startswith("> [!NOTE]") and "extended GCP Pub/Sub parser" in readme.split("\n\n", 1)[0], tid
        assert "[!WARNING]" not in readme.split("\n\n", 1)[0], tid
    page = (REPO / "docs" / "public" / "gcp" / "GUIDE.md").read_text(encoding="utf-8")
    assert "Not collected by Abstract yet" not in page and "FILTERS.md, Where each source is turned on" in page


def test_a_template_abstract_does_not_keep_still_warns_and_offers_no_connect_step():
    # The mechanism stays for the next such template: a warning, no Connect Abstract step.
    import copy

    from tools.templates import generate
    from tools.templates.model import load_all
    t = copy.deepcopy(next(t for t in load_all(REPO / "templates") if t.id == "gcp-source-network-threat-logs"))
    t.raw.pop("abstract_requires")
    t.raw["not_kept_by_abstract"] = "Abstract does not keep these logs today."
    assert generate._connect(t, 4) == []
    assert generate._readme(t).split("-->", 1)[1].lstrip().startswith("> [!WARNING]")
