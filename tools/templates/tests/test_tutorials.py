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
ORDER = ["signin", "check", "deploy", "cleanup", "terraform"]


@pytest.mark.parametrize("path", TUTORIALS, ids=lambda p: p.parent.name)
def test_tutorial_shape(path):
    text = path.read_text()
    found = re.findall(r"<!-- abstract:(\w+) -->", text)
    assert found == ORDER, f"sections {found}, want {ORDER}"
    assert "## Verify" in text or "## Check it works" in text, "no hand-written verify section"
    assert not re.search(r"<<\s*'?EOF", text), "a heredoc is back"
    assert "deploy-abstract-gcp.sh" not in text, "deploy-abstract-gcp.sh is no longer offered to customers"
    plans, applies = text.count("terraform plan"), text.count("terraform apply")
    assert applies >= plans, "a terraform plan with no apply after it"
