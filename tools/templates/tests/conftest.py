import os
import shutil
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "templates"


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """A fresh copy of the fixture templates, safe to edit in a test."""
    dest = tmp_path / "templates"
    shutil.copytree(FIXTURES, dest)
    return dest


def need(*tools: str) -> None:
    """Skip when a CLI is missing, unless CI demands every tool (REQUIRE_TOOLS=1)."""
    missing = [t for t in tools if shutil.which(t) is None]
    if missing:
        if os.environ.get("REQUIRE_TOOLS") == "1":
            pytest.fail(f"required tool(s) missing: {', '.join(missing)}")
        pytest.skip(f"missing tool(s): {', '.join(missing)}")
