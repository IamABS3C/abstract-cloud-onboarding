"""The Launchpad's home page rendered nothing: its intent picker read ICON[...], a name defined only
inside another function, so the page threw before drawing (found 2026-10-07 in a headless browser)."""
from pathlib import Path

PAGE = Path(__file__).resolve().parents[3] / "tools" / "launchpad" / "static" / "index.html"


def test_the_intent_picker_uses_the_icon_table_that_exists_where_it_runs():
    text = PAGE.read_text()
    assert "const ICONS = {" in text
    assert "${ICON[i.icon]" not in text
    assert "${ICONS[i.icon]" in text
