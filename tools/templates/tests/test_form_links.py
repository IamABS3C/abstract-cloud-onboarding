"""Portal forms link only into the mirror, and every mirror path they name exists.

Forms are authored JSON, not compiled into ARM, so the Bicep-metadata 1E ruling does not cover them.
Six forms once loaded the portal badge from another repository, and one linked a doc path that 404s
there. A mirror URL resolves once the mirror is published (1E); this test pins each one to a file
that publish will place at that path."""
import re
from pathlib import Path

from tools.templates import links

REPO = Path(__file__).resolve().parents[3]
AZURE = REPO / "templates" / "azure"
# A backslash ends a URL too: in the JSON text an <img src="..."> attribute closes with an escaped quote (\").
URL = re.compile(r"https://(?:raw\.githubusercontent\.com|github\.com)/([^/\s\"')\\]+/[^/\s\"')\\]+)/([^\s\"')\\]+)")
FORMS = sorted([*AZURE.rglob("createUiDefinition.json"), *AZURE.rglob("uiFormDefinition.json")])


def _source(mirror_path: str) -> Path:
    # publish places docs/public/<x> at docs/<x>; everything else at the same path
    return REPO / "docs" / "public" / mirror_path[len("docs/"):] if mirror_path.startswith("docs/") else REPO / mirror_path


def test_forms_link_only_into_the_mirror_and_the_targets_exist():
    assert FORMS
    problems = []
    for f in FORMS:
        for repo, rest in URL.findall(f.read_text(encoding="utf-8")):
            if repo != links.MIRROR:
                problems.append(f"{f.relative_to(AZURE)}: link into {repo}")
                continue
            path = re.sub(rf"^(?:blob/)?{links.BRANCH}/", "", rest)
            if not _source(path).is_file():
                problems.append(f"{f.relative_to(AZURE)}: {path} is not a file publish will ship")
    assert problems == []


def test_the_portal_badge_is_carried_in_this_repository():
    badge = REPO / "docs" / "public" / "brand" / "portal-badge.png"
    assert badge.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
