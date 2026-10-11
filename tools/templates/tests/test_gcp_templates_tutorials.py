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
             (GCP / "gcp-foundation-logging-project" / "template.yml").read_text(encoding="utf-8")]
    for text in texts:
        assert "cannot publish to Pub/Sub" not in text
    billing = re.search(r'variable "billing_account_id" \{.*?\n\}', texts[1], re.S).group(0)
    assert "Globally unique" not in billing   # that text belongs to project_id
