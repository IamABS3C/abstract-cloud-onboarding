"""The data behind the Builder tab: tools.sentinel_wizards.export.dashboard_data() (tools/sentinel_wizards/CONTRACT.md).

The playbook never retypes a route, field, label or default; it renders what that function returns. Until the package exists the
only other source is the test fixture (tests/fixtures/wizard-data.json), and only when PB_WIZARD_FIXTURE=1 asks for it: a build
without the package fails instead of publishing the fixture's example routes."""
from __future__ import annotations

import json
import os
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent / "tests/fixtures/wizard-data.json"
SCHEMA = "abstract-sentinel-wizards/1"


def load(allow_fixture: bool | None = None) -> dict:
    if allow_fixture is None:
        allow_fixture = os.environ.get("PB_WIZARD_FIXTURE") == "1"
    try:
        from tools.sentinel_wizards.export import dashboard_data
    except ModuleNotFoundError as exc:
        if exc.name not in ("tools.sentinel_wizards", "tools.sentinel_wizards.export"):
            raise
        if not allow_fixture:
            raise RuntimeError("tools.sentinel_wizards.export is missing, so the Builder tab has no routes. "
                               "Set PB_WIZARD_FIXTURE=1 only for tests.") from exc
        return load_fixture()
    data = dashboard_data()
    if data.get("schema") != SCHEMA:
        raise ValueError(f"dashboard_data() schema is {data.get('schema')!r}, the Builder renders {SCHEMA!r}")
    return data


def load_fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def source() -> str:
    """'export' when the real package is importable, else 'fixture'."""
    try:
        import tools.sentinel_wizards.export  # noqa: F401
    except ModuleNotFoundError:
        return "fixture"
    return "export"
