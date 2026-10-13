"""Hand-written and generated text in the Google Cloud template tutorials and descriptions."""
import re
import subprocess
from pathlib import Path

import hcl2
import yaml

REPO = Path(__file__).resolve().parents[3]
GCP = REPO / "templates" / "gcp"
WS = GCP / "gcp-source-google-workspace-logs" / "TUTORIAL.md"
ORG = GCP / "gcp-source-audit-logs-organization" / "TUTORIAL.md"


def test_the_workspace_deploy_block_runs_every_step_it_needs():
    # Step 7 alone dead-ends at "finish step 3 first" in a fresh session, and never reaches step 10, which
    # prints the values for Abstract and the key download.
    text = WS.read_text(encoding="utf-8")
    block = re.search(r"<!-- abstract:deploy -->(.*?)<!-- /abstract:deploy -->", text, re.S).group(1)
    steps = [int(n) for n in re.findall(r"abstract-gcp-setup\.sh --step (\d+)", block)]
    assert steps == [1, 3, 7, 10], steps


def test_the_workspace_key_is_written_outside_the_checkout():
    # A domain-wide-delegated key inside the git checkout is one `git add -A` from a commit.
    text = WS.read_text(encoding="utf-8")
    create = [line for line in text.splitlines() if "keys create" in line]
    assert create and all("~/abstract-keys/" in line for line in create), create
    assert "umask 077" in text
    assert "cloudshell download ~/abstract-keys/" in text


def test_key_files_are_ignored_by_git():
    for name in ("ws-key.json", "abstract-pubsub-key.json", "templates/gcp/gcp-source-google-workspace-logs/ws-key.json"):
        r = subprocess.run(["git", "check-ignore", "-q", "--no-index", name], cwd=REPO)
        assert r.returncode == 0, name


def test_the_org_probe_claims_only_what_it_proves():
    text = ORG.read_text(encoding="utf-8")
    assert "whole pipeline proven" not in text
    assert "90 minutes" not in text   # an Azure figure, in a Google Cloud page


def test_the_project_pilot_names_the_project_it_exports():
    # Defaulting to the logging project exported a project that runs no workload.
    with (GCP / "gcp-source-audit-logs-project" / "variables.tf").open(encoding="utf-8") as fh:
        variables = {k: v for b in hcl2.load(fh)["variable"] for k, v in b.items()}
    assert "default" not in variables["sink_project"]
    doc = yaml.safe_load((GCP / "gcp-source-audit-logs-project" / "template.yml").read_text(encoding="utf-8"))
    assert next(p for p in doc["parameters"] if p["name"] == "sink_project")["required"] is True


def test_billing_descriptions_match_what_was_measured():
    # docs/public/gcp/VERIFIED.md: the whole path deployed and delivered on a project with billing disabled.
    texts = [(GCP / "_modules" / "bootstrap" / "variables.tf").read_text(encoding="utf-8"),
             (GCP / "gcp-foundation-logging-project" / "variables.tf").read_text(encoding="utf-8"),
             (GCP / "gcp-foundation-logging-project" / "template.yml").read_text(encoding="utf-8"),
             (GCP / "gcp-foundation-logging-project" / "TUTORIAL.md").read_text(encoding="utf-8")]   # review G3
    for text in texts:
        assert "cannot publish to Pub/Sub" not in text
    billing = re.search(r'variable "billing_account_id" \{.*?\n\}', texts[1], re.S).group(0)
    assert "Globally unique" not in billing   # that text belongs to project_id


# ── Clean-up and sign-in blocks a reader copies whole ────────────────────────

_FENCE = re.compile(r"```(?:bash|sh|shell)\n(.*?)```", re.S)
TUTORIALS = sorted(GCP.glob("gcp-*/TUTORIAL.md"))


def _blocks():
    for t in TUTORIALS:
        for m in _FENCE.finditer(t.read_text(encoding="utf-8")):
            yield t.parent.name, m.group(1)


def test_no_tutorial_block_holds_both_the_dry_run_and_the_confirm():
    # The Copy button copies a whole block: one paste would delete before the reader read the list.
    found = []
    for where, block in _blocks():
        lines = [line for line in block.splitlines() if "--remove" in line]
        if any("--confirm" in line for line in lines) and any("--confirm" not in line for line in lines):
            found.append(where)
    assert found == []


def test_the_clean_up_is_a_dry_run_then_a_confirm():
    text = (GCP / "gcp-source-audit-logs-organization" / "TUTORIAL.md").read_text(encoding="utf-8")
    dry = text.index("--state ~/.abstract-gcp-setup.env --remove\n")
    right = text.index("When the list is right")
    confirm = text.index("--state ~/.abstract-gcp-setup.env --remove --confirm")
    assert dry < right < confirm


def test_no_tutorial_command_uses_the_answers_file_placeholder():
    # Pasted, <answers-file> is a shell redirection from a file named answers-file.
    assert [w for w, block in _blocks() if "<answers-file>" in block] == []


def test_every_tutorial_signs_in_with_one_command():
    for t in TUTORIALS:
        text = t.read_text(encoding="utf-8")
        block = re.search(r"<!-- abstract:signin -->(.*?)<!-- /abstract:signin -->", text, re.S)
        if block is None:
            continue
        commands = [line for b in _FENCE.findall(block.group(1)) for line in b.splitlines() if line.strip()]
        assert commands == ["gcloud auth login --update-adc"], (t.parent.name, commands)


# ── Workspace delegation asks only for what the integration requests ─────────

def test_workspace_delegation_prints_only_the_audit_scope():
    # Abstract's Google Workspace integration requests admin.reports.audit.readonly only.
    for p in [*(GCP / "_modules" / "workspace").glob("*"), *(GCP / "gcp-source-google-workspace-logs").glob("*")]:
        if p.suffix in (".tf", ".md", ".yml", ".example"):
            assert "admin.reports.usage.readonly" not in p.read_text(encoding="utf-8"), p.name
    assert "admin.reports.audit.readonly" in (GCP / "_modules" / "workspace" / "main.tf").read_text(encoding="utf-8")


# Round 2 m7: the state bucket defaults to the logging project, which the guided setup lets have no billing.
def test_every_terraform_step_1_says_the_state_project_needs_billing():
    tutorials = sorted(p for p in GCP.glob("*/TUTORIAL.md"))
    assert len(tutorials) >= 13
    for t in tutorials:
        text = t.read_text(encoding="utf-8")
        if "**1. Keep the state outside this session.**" not in text:
            continue
        step1 = " ".join(text.split("**1. Keep the state outside this session.**", 1)[1].split("**2.", 1)[0].split())
        assert "ask for billing" in step1 and "export STATE_PROJECT=" in step1, t.parent.name


def test_the_billing_hints_name_the_terraform_state_bucket():
    script = (REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh").read_text(encoding="utf-8")
    assert "or a Terraform state bucket" in script
    boot = (GCP / "_modules" / "bootstrap" / "variables.tf").read_text(encoding="utf-8")
    assert "Terraform state bucket" in boot
