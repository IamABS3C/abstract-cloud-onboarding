import os
import shutil
from pathlib import Path

import pytest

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
    return root


def need(*tools: str) -> None:
    """Skip when a CLI is missing, unless CI demands every tool (REQUIRE_TOOLS=1)."""
    missing = [t for t in tools if shutil.which(t) is None]
    if missing:
        if os.environ.get("REQUIRE_TOOLS") == "1":
            pytest.fail(f"required tool(s) missing: {', '.join(missing)}")
        pytest.skip(f"missing tool(s): {', '.join(missing)}")
