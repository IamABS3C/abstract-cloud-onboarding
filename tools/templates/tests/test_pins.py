"""Review I10: requirements.txt had three unpinned ranges (pyyaml>=6.0, jsonschema>=4.0,
pytest>=8,<9) that let a new release silently change what CI installs, and
.devcontainer/install-tools.sh cloned ARM-TTK from the floating `master` branch even though
tools.lock records a specific commit (0ec9a41) and doctor.sh checks the installed commit against
it -- so a rebuild could silently pick up a different ARM-TTK than the one being checked for.
"""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def _requirements() -> list[str]:
    lines = (REPO / "requirements.txt").read_text().splitlines()
    return [line.strip() for line in lines if line.strip() and not line.strip().startswith("#")]


def test_every_requirement_is_pinned_with_exact_version():
    lines = _requirements()
    assert lines, "requirements.txt is empty"
    for line in lines:
        assert re.match(r"^[A-Za-z0-9_.-]+==[A-Za-z0-9_.!+-]+$", line), \
            f"{line!r} is not pinned with =="


def test_cfn_lint_pin_is_unchanged():
    # Explicitly named in the review: keep this exact pin, don't let a version-sync pass move it.
    assert "cfn-lint==1.57.1" in _requirements()


def _armttk_ref() -> str:
    text = (REPO / ".devcontainer" / "install-tools.sh").read_text()
    m = re.search(r'^ARMTTK_REF=(\S+)$', text, re.MULTILINE)
    assert m, "ARMTTK_REF= not found in install-tools.sh"
    return m.group(1)


def _tools_lock_armttk_short_sha() -> str:
    text = (REPO / ".devcontainer" / "tools.lock").read_text()
    m = re.search(r"^arm-ttk\s+(\S+)$", text, re.MULTILINE)
    assert m, "arm-ttk line not found in tools.lock"
    return m.group(1)


def test_install_tools_pins_arm_ttk_to_a_full_sha():
    ref = _armttk_ref()
    assert re.fullmatch(r"[0-9a-f]{40}", ref), f"ARMTTK_REF={ref!r} is not a full 40-char SHA"
    assert ref != "master"


def test_arm_ttk_full_sha_matches_the_short_sha_recorded_in_tools_lock():
    short = _tools_lock_armttk_short_sha()
    full = _armttk_ref()
    assert full.startswith(short), f"install-tools.sh pins {full!r}, tools.lock records {short!r}"


def test_every_workflow_declares_read_only_contents_permissions():
    """Final review minor: templates.yml (and devcontainer.yml) had no `permissions:` block, so the
    token's scope was whatever the repository default happens to be. Declare it per workflow."""
    import yaml
    workflows = sorted((REPO / ".github" / "workflows").glob("*.yml"))
    assert workflows
    for wf in workflows:
        perms = yaml.safe_load(wf.read_text()).get("permissions")
        assert perms == {"contents": "read"}, f"{wf.name}: permissions is {perms!r}"
