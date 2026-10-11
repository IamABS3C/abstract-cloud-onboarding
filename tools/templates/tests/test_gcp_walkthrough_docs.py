"""The Cloud Shell walkthrough links Google's own documentation for what each of its pages does, and
only pages from the reviewed list (tools/guides/references/google.json)."""
import re
from pathlib import Path

from tools.templates import references

REPO = Path(__file__).resolve().parents[3]
WALKTHROUGH = REPO / "tools" / "gcp-guided-setup" / "WALKTHROUGH.md"
LINK = re.compile(r"\[([^\]]+)\]\((https://[^)\s]+)\)")
# The closing page only congratulates; every other page does something Google documents.
NO_DOCS = {"Done"}


def _sections(text: str) -> dict[str, str]:
    parts = re.split(r"^## (.+)$", text, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))


def test_every_step_page_has_a_google_documentation_line():
    sections = _sections(WALKTHROUGH.read_text(encoding="utf-8"))
    assert {"Check first", "Clean up"} <= set(sections)
    assert sum(1 for h in sections if h.startswith("Script step ")) == 10
    missing = []
    for heading, body in sections.items():
        if heading in NO_DOCS:
            continue
        lines = [ln for ln in body.splitlines() if ln.startswith("Google documentation: ")]
        if len(lines) != 1 or not LINK.search(lines[0]):
            missing.append(heading)
    assert missing == [], f"no single 'Google documentation:' line with a link: {missing}"


def test_every_documentation_link_is_a_reviewed_page_under_its_own_title():
    text = WALKTHROUGH.read_text(encoding="utf-8")
    by_url = {e["url"]: e for e in references.load()}
    policed = [u for u in references.urls(text) if references.is_policed(u)]
    assert policed, "the walkthrough links no documentation"
    assert [u for u in policed if u not in by_url] == []
    wrong = [(t, u) for t, u in LINK.findall(text) if u in by_url and t != by_url[u]["title"]]
    assert wrong == [], "link text must be the page title, as in the reviewed list"
