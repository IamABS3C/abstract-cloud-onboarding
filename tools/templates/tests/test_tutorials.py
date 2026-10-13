"""Every Google Cloud Cloud Shell tutorial has one shape, and none of them dead-ends.

The shared sections are generated (generate._tutorial); this checks each tutorial carries every one
of them, in order, and has nothing left over from the old copies: no heredoc tfvars, no plan without an
apply, and no deploy-abstract-gcp.sh offered to customers.
"""
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
TUTORIALS = sorted((REPO / "templates" / "gcp").glob("gcp-*/TUTORIAL.md"))
# The Terraform path is three blocks since the 2026-10-12 page review (G4/G6), so each page says what goes in
# terraform.tfvars once the file exists; a page the guided script does not deploy opens with "needs" (G6).
ORDER = ["signin", "check", "deploy", "cleanup", "terraform", "tfapply", "tfremove", "references"]


@pytest.mark.parametrize("path", TUTORIALS, ids=lambda p: p.parent.name)
def test_tutorial_shape(path):
    text = path.read_text()
    found = re.findall(r"<!-- abstract:(\w+) -->", text)
    assert found in (ORDER, ["needs", *ORDER]), f"sections {found}, want {ORDER}"
    assert "## Verify" in text or "## Check it works" in text, "no hand-written verify section"
    assert not re.search(r"<<\s*'?EOF", text), "a heredoc is back"
    assert "deploy-abstract-gcp.sh" not in text, "deploy-abstract-gcp.sh is no longer offered to customers"
    plans, applies = text.count("terraform plan"), text.count("terraform apply")
    assert applies >= plans, "a terraform plan with no apply after it"


@pytest.mark.parametrize("path", TUTORIALS, ids=lambda p: p.parent.name)
def test_generated_sections_call_the_script_s_steps_script_steps(path):
    # A tutorial page has its own sections; "step 9" there reads as a section. The guided script's
    # steps are always "script step N", as in tools/guides/gcp.yml.
    generated = "\n".join(re.findall(r"<!-- abstract:\w+ -->(.*?)<!-- /abstract:\w+ -->", path.read_text(), re.S))
    bare = re.findall(r"(?<![Ss]cript )(?<!--)\b[Ss]teps? \d", generated)   # --step N is a command
    assert bare == [], bare
