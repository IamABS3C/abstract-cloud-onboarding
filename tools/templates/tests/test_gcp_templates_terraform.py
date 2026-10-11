"""Structural checks on the Google Cloud Terraform, read with python-hcl2. Nothing touches Google Cloud."""
import re
from pathlib import Path

import hcl2
import pytest

REPO = Path(__file__).resolve().parents[3]
GCP = REPO / "templates" / "gcp"
MODULES = GCP / "_modules"
ROOTS = sorted(p.parent for p in GCP.glob("gcp-*/main.tf"))


def hcl(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return hcl2.load(fh)


def blocks(folder: Path, kind: str) -> dict:
    """Every block of one kind in a folder's .tf files, as {type: {name: body}} for resources/data, or
    {name: body} for modules, variables and outputs."""
    out: dict = {}
    for f in sorted(folder.glob("*.tf")):
        for block in hcl(f).get(kind, []):
            for k, v in block.items():
                if kind in ("resource", "data"):
                    for name, body in v.items():
                        out.setdefault(k, {})[name] = body
                else:
                    out[k] = v
    return out


# ── F13: the sinks say who manages them ──────────────────────────────────────

MARKER = "managed-by: abstract-cloud-templates (terraform)"


@pytest.mark.parametrize("kind", ["google_logging_organization_sink", "google_logging_folder_sink",
                                  "google_logging_project_sink", "google_logging_billing_account_sink"])
def test_every_pubsub_sink_carries_the_terraform_marker(kind):
    # The guided setup reads this marker and prints the tfvars change instead of an out-of-band
    # `sinks update` that the next apply would silently revert.
    sink = blocks(MODULES / "log-export", "resource")[kind]["abstract"]
    assert sink.get("description") == MARKER, kind
