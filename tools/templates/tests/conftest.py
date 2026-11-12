import os
import shutil
import subprocess
from pathlib import Path

import pytest

# The playbook's Builder tab renders tools.sentinel_wizards.export.dashboard_data(). Until that package exists, tests may use the
# contract-shaped fixture (tools/sentinel_playbook/tests/fixtures/wizard-data.json); a real build never does.
os.environ.setdefault("PB_WIZARD_FIXTURE", "1")

from tools.templates import generate

FIXTURES = Path(__file__).parent / "fixtures" / "templates"


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """A fresh copy of the fixture templates, safe to edit in a test."""
    dest = tmp_path / "templates"
    shutil.copytree(FIXTURES, dest)
    return dest


@pytest.fixture
def repo(tree: Path, tmp_path: Path, monkeypatch) -> Path:
    """A fresh tmp repository shaped like the real one: templates/, docs/public, LICENSE,
    SECURITY.md, and a stray internal/ folder that must never reach the mirror. compile_arm
    is monkeypatched so generating azuredeploy.json never needs a real `az` on PATH."""
    root = tmp_path / "repo"
    (root / "docs" / "public").mkdir(parents=True)
    (root / "docs" / "public" / "README.md").write_text("# Public docs\n")
    (root / "LICENSE").write_text("Apache-2.0\n")
    (root / "SECURITY.md").write_text("# Security\n")
    shutil.move(str(tree), root / "templates")
    (root / "internal").mkdir()
    (root / "internal" / "notes.md").write_text("internal only\n")
    monkeypatch.setattr(generate, "compile_arm", lambda t: (t.path / "azuredeploy.json").read_text())
    generate.run(root / "templates", check=False)
    # publish reads only git-tracked files, so the fixture repository is a real git work tree
    # with everything staged (ls-files reads the index; no commit is needed).
    git(root, "init", "-q")
    git(root, "add", "-A")
    return root


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t", *args],
                          check=True, capture_output=True, text=True)


def track(root: Path, *paths: Path) -> None:
    """Stage files planted after the fixture was built. -f because the real .gitignore ignores
    *.tfvars and *.tfstate, and the publisher must still refuse them when someone force-adds."""
    git(root, "add", "-f", *[str(p.relative_to(root)) for p in paths])


def need(*tools: str) -> None:
    """Skip when a CLI is missing, unless CI demands every tool (REQUIRE_TOOLS=1)."""
    missing = [t for t in tools if shutil.which(t) is None]
    if missing:
        if os.environ.get("REQUIRE_TOOLS") == "1":
            pytest.fail(f"required tool(s) missing: {', '.join(missing)}")
        pytest.skip(f"missing tool(s): {', '.join(missing)}")


def arm_ttk_module() -> str:
    """The ARM-TTK module lint will import: ARM_TTK_PSD1 when set, else lint.ARM_TTK, which is
    where .devcontainer/install-tools.sh puts the pinned checkout (/opt/arm-ttk/arm-ttk/arm-ttk.psd1)."""
    from tools.templates import lint
    return os.environ.get(lint.ARM_TTK_ENV) or lint.ARM_TTK


def need_arm_ttk() -> str:
    """need() for the ARM-TTK module, which is a file, not a CLI on PATH: skip when it is absent,
    unless CI demands every tool (REQUIRE_TOOLS=1), where a missing module fails the test."""
    need("pwsh")
    path = arm_ttk_module()
    if not Path(path).is_file():
        if os.environ.get("REQUIRE_TOOLS") == "1":
            pytest.fail(f"required ARM-TTK module missing: {path} (set ARM_TTK_PSD1, or install it there)")
        pytest.skip(f"ARM-TTK module missing: {path}")
    return path
