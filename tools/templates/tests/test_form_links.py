"""Portal forms link only into a public home (the onboarding mirror or, for a destination kit, the destinations
repository; tools/templates/homes.json), and every path they name exists at its source.

Forms are authored JSON, not compiled into ARM, so the Bicep-metadata 1E ruling does not cover them.
Six forms once loaded the portal badge from another repository, and one linked a doc path that 404s
there. A mirror URL resolves once the mirror is published (1E); this test pins each one to a file
that publish will place at that path."""
import re
from pathlib import Path

from tools.templates import homes, links

REPO = Path(__file__).resolve().parents[3]
AZURE = REPO / "templates" / "azure"
# A backslash ends a URL too: in the JSON text an <img src="..."> attribute closes with an escaped quote (\").
URL = re.compile(r"https://(?:raw\.githubusercontent\.com|github\.com)/([^/\s\"')\\]+/[^/\s\"')\\]+)/([^\s\"')\\]+)")
FORMS = sorted([*AZURE.rglob("createUiDefinition.json"), *AZURE.rglob("uiFormDefinition.json")])


def _source(mirror_path: str) -> Path:
    # publish places docs/public/<x> at docs/<x>; everything else at the same path
    return REPO / "docs" / "public" / mirror_path[len("docs/"):] if mirror_path.startswith("docs/") else REPO / mirror_path


def _destination_source(path: str) -> Path | None:
    """The source file publish_destinations places at path in the destinations repository, or None."""
    tracked = [p.relative_to(REPO).as_posix() for p in (REPO / "templates").rglob("*") if p.is_file()]
    tracked += [p.relative_to(REPO).as_posix() for p in (REPO / "docs" / "public").rglob("*") if p.is_file()]
    for src in tracked:
        if homes.destination_path(src) == path:
            return REPO / src
    return None


def test_forms_link_only_into_the_mirror_and_the_targets_exist():
    assert FORMS
    problems = []
    for f in FORMS:
        for repo, rest in URL.findall(f.read_text(encoding="utf-8")):
            if repo not in (links.MIRROR, homes.DESTINATIONS):
                problems.append(f"{f.relative_to(AZURE)}: link into {repo}")
                continue
            path = re.sub(rf"^(?:blob/)?{links.BRANCH}/", "", rest)
            src = _destination_source(path) if repo == homes.DESTINATIONS else _source(path)
            if src is None or not src.is_file():
                problems.append(f"{f.relative_to(AZURE)}: {path} is not a file publish will ship")
    assert problems == []


def test_the_portal_badge_is_carried_in_this_repository():
    badge = REPO / "docs" / "public" / "brand" / "portal-badge.png"
    assert badge.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
