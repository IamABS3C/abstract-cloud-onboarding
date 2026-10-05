"""Guards for the Google Cloud templates: the move changed no Terraform, no state key moved, no
published page tells a customer to run a command that loses events or replaces an IAM policy, and
every declared parser passes the ACS field gate."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import hcl2
import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
GCP = REPO / "templates" / "gcp"
BASELINE = REPO / "internal" / "migration" / "gcp-baseline" / "baseline.json"

# Old folder (deployments/<NN> or modules/<m>, under the retired templates/gcp/terraform) -> the
# folder under templates/gcp it moved to. The baseline was captured at 21fb5bf, before the move.
MOVED = {
    "deployments/01-logging-project": "gcp-foundation-logging-project",
    "deployments/02-audit-logs-organization": "gcp-source-audit-logs-organization",
    "deployments/02-audit-logs-folder": "gcp-source-audit-logs-folder",
    "deployments/02-audit-logs-project": "gcp-source-audit-logs-project",
    "deployments/03-data-access": "gcp-foundation-data-access-audit-logs",
    "deployments/04-workspace": "gcp-source-google-workspace-logs",
    "deployments/05-health-alerts": "gcp-monitoring-pipeline-health-alerts",
    "deployments/06-scc-findings": "gcp-source-security-command-center-findings",
    "deployments/07-asset-inventory": "gcp-source-asset-and-iam-changes",
    "deployments/08-bucket-logs": "gcp-source-cloud-storage-bucket-logs",
    "deployments/09-log-archive": "gcp-archive-log-bucket",
    "deployments/10-billing-account": "gcp-source-billing-account-logs",
    "deployments/11-network-threats": "gcp-source-network-threat-logs",
    **{f"modules/{m}": f"_modules/{m}" for m in (
        "archive", "asset-inventory", "audit-config", "bootstrap", "gcs-notifications",
        "log-export", "monitoring", "scc", "workspace")},
}

# Spec part 1D Global Constraints: the backend prefix of every root, and the remote_state_prefix
# default of the roots that read 02-audit-logs-organization's state. These never change: a changed
# prefix points a customer's next plan at an empty state and re-creates everything.
STATE_PREFIX = {
    "gcp-foundation-logging-project": "06-bootstrap",
    "gcp-source-audit-logs-organization": "01-organization",
    "gcp-source-audit-logs-folder": "02-folder",
    "gcp-source-audit-logs-project": "03-project-pilot",
    "gcp-foundation-data-access-audit-logs": "05-audit-config",
    "gcp-source-google-workspace-logs": "04-workspace",
    "gcp-monitoring-pipeline-health-alerts": "10-monitoring",
    "gcp-source-security-command-center-findings": "07-scc-findings",
    "gcp-source-asset-and-iam-changes": "11-asset-inventory",
    "gcp-source-cloud-storage-bucket-logs": "09-gcs-notifications",
    "gcp-archive-log-bucket": "08-gcs-archive",
    "gcp-source-billing-account-logs": "10-billing-account",
    "gcp-source-network-threat-logs": "11-network-threats",
}
REMOTE_STATE_PREFIX = {
    "gcp-source-security-command-center-findings": "01-organization",
    "gcp-source-asset-and-iam-changes": "01-organization",
    "gcp-archive-log-bucket": "01-organization",
}


def normalize(folder: Path) -> dict:
    """Every top-level block of every *.tf in folder, merged by block type and sorted, with a
    module's relative `source` dropped (the one thing the move is allowed to change)."""
    merged: dict[str, list] = {}
    for f in sorted(folder.glob("*.tf")):
        with f.open(encoding="utf-8") as fh:
            doc = hcl2.load(fh)
        for kind, blocks in doc.items():
            for block in blocks:
                if kind == "module":
                    block = {name: {k: v for k, v in body.items()
                                    if not (k == "source" and str(v).startswith("."))}
                             for name, body in block.items()}
                merged.setdefault(kind, []).append(block)
    return {k: sorted(v, key=lambda b: json.dumps(b, sort_keys=True)) for k, v in sorted(merged.items())}


def capture(old_root: Path) -> dict:
    """The baseline: normalize() of every moved folder, at its OLD path."""
    return {old: normalize(old_root / old) for old in MOVED}


@pytest.mark.parametrize("old", sorted(MOVED))
def test_hcl_moved_unchanged(old):
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    new = GCP / MOVED[old]
    assert new.is_dir(), f"{old} should now be at templates/gcp/{MOVED[old]}"
    # json round-trip so tuples and lists compare the same way as the stored baseline
    assert json.loads(json.dumps(normalize(new))) == baseline[old], (
        f"templates/gcp/{MOVED[old]}: resources, module arguments, variables or outputs differ from "
        f"{old} before the move (only module `source` may change)")


def test_every_module_call_resolves_to_modules():
    for new in MOVED.values():
        if new.startswith("_modules"):
            continue
        for f in (GCP / new).glob("*.tf"):
            for src in re.findall(r'source\s*=\s*"(\.[^"]*)"', f.read_text(encoding="utf-8")):
                assert src.startswith("../_modules/"), f"{f.relative_to(REPO)}: module source {src}"
                assert (f.parent / src).is_dir(), f"{f.relative_to(REPO)}: {src} does not exist"


def _backend_prefix(folder: Path) -> str | None:
    f = folder / "backend.tf.example"
    m = re.search(r'^\s*prefix\s*=\s*"([^"]+)"', f.read_text(encoding="utf-8"), re.M) if f.is_file() else None
    return m.group(1) if m else None


def _variable_default(folder: Path, name: str) -> object:
    for f in sorted(folder.glob("*.tf")):
        with f.open(encoding="utf-8") as fh:
            for block in hcl2.load(fh).get("variable", []):
                if name in block:
                    return block[name].get("default")
    return None


def test_state_keys_unchanged():
    roots = sorted(p.name for p in GCP.iterdir() if (p / "template.yml").is_file() and (p / "main.tf").is_file())
    assert sorted(STATE_PREFIX) == roots, "every Terraform root needs its state prefix pinned here"
    for root, prefix in STATE_PREFIX.items():
        assert _backend_prefix(GCP / root) == prefix, f"{root}: backend.tf.example prefix must stay {prefix!r}"
    for root, prefix in REMOTE_STATE_PREFIX.items():
        assert _variable_default(GCP / root, "remote_state_prefix") == prefix, (
            f"{root}: remote_state_prefix default must stay {prefix!r}")


# ── Commands a published page must never tell a customer to run ──────────────────────────────

# Abstract reads these subscriptions. Pulling from one with --auto-ack deletes events before
# Abstract reads them; pulling WITHOUT it hides them from Abstract until the ack deadline. Any pull
# must target a throwaway probe subscription (abstract-probe-*) or a dead-letter subscription.
_PULL = re.compile(r"gcloud\s+(?:beta\s+)?pubsub\s+subscriptions\s+pull\s+(?:--\S+\s+)*([^\s-][^\s]*)")


def _logical_lines(text: str) -> list[str]:
    return text.replace("\\\n", " ").splitlines()


def harmful(text: str) -> list[str]:
    out = []
    lines = _logical_lines(text)
    for i, line in enumerate(lines):
        if "subscriptions pull" in line:
            m = _PULL.search(line)
            sub = m.group(1).strip("\"'") if m else ""
            if not any(k in sub.lower() for k in ("probe", "dead-letter", "deadletter", "dlq")):
                out.append(f"line {i + 1}: pulls from {sub or 'a subscription'} (pull only from a probe "
                           "or dead-letter subscription, never one Abstract reads)")
        if re.search(r"\bset-iam-policy\b", line):
            window = "\n".join(lines[max(0, i - 15):i + 1])
            if "get-iam-policy" not in window or "etag" not in window:
                out.append(f"line {i + 1}: set-iam-policy without get-iam-policy and the etag before it")
    return out


def _published_text_files() -> list[Path]:
    roots = [GCP, REPO / "tools" / "gcp-guided-setup", REPO / "docs" / "public" / "gcp"]
    files = []
    for root in roots:
        if root.is_dir():
            files += [f for f in root.rglob("*") if f.suffix in (".md", ".sh", ".yml", ".tf", ".example")
                      and ".terraform" not in f.parts]
    return sorted(files)


def test_harmful_command_detector_catches_the_review_cases():
    assert harmful("gcloud pubsub subscriptions pull abstract-audit-logs-sub --limit=5 --auto-ack")
    assert harmful("gcloud pubsub subscriptions pull \\\n  abstract-audit-logs-sub --project=p --auto-ack")
    assert harmful("gcloud pubsub subscriptions pull --project=p abstract-billing-audit-logs-sub --auto-ack")
    assert harmful("gcloud organizations set-iam-policy $ORG_ID policy.json")
    assert not harmful("gcloud pubsub subscriptions pull abstract-probe-$$ --limit=5 --auto-ack")
    assert harmful("gcloud pubsub subscriptions pull abstract-audit-logs-sub --limit=5")   # hides events
    assert harmful('gcloud pubsub subscriptions pull "$SUB" --project="$P" --limit=50 --format=json')
    assert not harmful('gcloud pubsub subscriptions pull "$probe_sub" --limit=50 --auto-ack')
    assert not harmful("gcloud pubsub subscriptions pull DLQ_SUB_NAME --limit=1")
    assert not harmful("gcloud organizations get-iam-policy $ORG_ID --format=json > p.json  # keeps the etag\n"
                       "gcloud organizations set-iam-policy $ORG_ID p.json")


def test_no_harmful_commands():
    files = _published_text_files()
    assert files, "no published GCP files found"
    problems = [f"{f.relative_to(REPO)}: {p}" for f in files for p in harmful(f.read_text(encoding="utf-8"))]
    assert problems == []


# ── Parsers ──────────────────────────────────────────────────────────────────────────────────

ACS_GATE_ENV = "ACS_FIELD_GATE"   # path to check-acs-fields.py; the gate lives in a private repo


def _declared_parsers() -> list[Path]:
    out = []
    for yml in sorted(GCP.glob("*/template.yml")):
        parser = ((yaml.safe_load(yml.read_text(encoding="utf-8")).get("abstract") or {}).get("parser"))
        if parser:
            out.append(yml.parent / parser)
    return out


def test_declared_parsers_exist():
    for p in _declared_parsers():
        assert p.is_file(), f"{p.relative_to(REPO)} is declared as abstract.parser but does not exist"


# The gate classifies `resource` as phantom because ACS defines resource.{id,name,type} as members of
# a LIST, and the gate only knows leaf names. Appending a whole object to `resource` is the documented
# list idiom (the asset-inventory parser does exactly that). The waiver holds only while the parser
# writes `resource` through that idiom and never as a scalar leaf.
_LIST_APPEND = re.compile(r"-\s*append:\s*\n\s+field:\s*resource\s*\n\s+copy_from:")
_SCALAR_RESOURCE = re.compile(r"field:\s*resource\.[a-z_]+")


def gate_waiver(text: str, phantoms: set[str]) -> bool:
    return phantoms == {"resource"} and bool(_LIST_APPEND.search(text)) and not _SCALAR_RESOURCE.search(text)


def test_gate_waiver_holds_only_for_the_list_append_idiom():
    good = "  - append:\n      field: resource\n      copy_from: _temp.resource\n"
    assert gate_waiver(good, {"resource"})
    assert not gate_waiver(good + "  - set:\n      field: resource.name\n", {"resource"})
    assert not gate_waiver(good, {"resource", "event.kind"})
    assert not gate_waiver("  - set:\n      field: resource\n", {"resource"})


@pytest.mark.parametrize("parser", _declared_parsers(), ids=lambda p: p.parent.parent.name)
def test_parsers_pass_the_acs_field_gate(parser, tmp_path):
    gate = os.environ.get(ACS_GATE_ENV)
    if not gate or not Path(gate).is_file():
        pytest.skip(f"set {ACS_GATE_ENV} to check-acs-fields.py to run the ACS field gate")
    # the gate reads an integration folder: <dir>/pipelines/*.yml
    (tmp_path / "pipelines").mkdir()
    (tmp_path / "pipelines" / parser.name).write_text(parser.read_text(encoding="utf-8"), encoding="utf-8")
    r = subprocess.run([sys.executable, gate, str(tmp_path)], capture_output=True, text=True)
    if r.returncode == 0:
        return
    m = re.search(r"PHANTOM:\[([^\]]*)\]", r.stdout)
    phantoms = {x.strip().strip("'\"") for x in m.group(1).split(",")} if m else set()
    assert gate_waiver(parser.read_text(encoding="utf-8"), phantoms), r.stdout + r.stderr
