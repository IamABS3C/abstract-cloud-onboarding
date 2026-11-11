"""The Sentinel customer guide (docs/public/sentinel-guide) offers released files for download. Each copy must be
byte-identical to the template file it copies, or a customer loads an older template than the Deploy button opens.
The page is built outside this repo (abstract-customer-os report-output, guide/build.py with PUBLIC=1); rebuild it
after any change to these templates."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
GUIDE = ROOT / "docs" / "public" / "sentinel-guide"
COPIES = {
    "abstract-sentinel-solution.json": "templates/azure/azure-destination-sentinel-solution/azuredeploy.json",
    "abstract-sentinel-solution.createUiDefinition.json": "templates/azure/azure-destination-sentinel-solution/createUiDefinition.json",
    "abstract-sentinel-discovery.json": "templates/azure/azure-destination-sentinel-discovery/azuredeploy.json",
    "all_fields.json": "templates/azure/_modules/sentinel/all_fields.json",
    "all_fields.transform.txt": "templates/azure/_modules/sentinel/all_fields.transform.kql",
}


@pytest.mark.parametrize("copy,source", sorted(COPIES.items()))
def test_download_matches_template(copy, source):
    assert (GUIDE / "files" / copy).read_bytes() == (ROOT / source).read_bytes(), \
        f"docs/public/sentinel-guide/files/{copy} differs from {source}: rebuild the guide"


def test_page_uses_only_files_it_ships():
    import re
    page = (GUIDE / "index.html").read_text(encoding="utf-8")
    for ref in set(re.findall(r'(?:src|href)="((?:shots|diagrams|files)/[^"]+)"', page)):
        assert (GUIDE / ref).is_file(), f"index.html references {ref}, which is not in the guide folder"


def test_page_offers_the_released_pdf():
    page = (GUIDE / "index.html").read_text(encoding="utf-8")
    assert 'href="files/Abstract-Sentinel-Playbook.pdf"' in page
    assert (GUIDE / "files" / "Abstract-Sentinel-Playbook.pdf").read_bytes()[:5] == b"%PDF-"


def test_every_file_in_the_guide_is_on_the_publish_allowlist():
    """The folder replaces what GitHub Pages serves, so a file the page does not need, or one the mirror would refuse
    (which fails the publish), is a defect: the build output and DOCS_SITE_GLOBS must name exactly the same files."""
    from pathlib import PurePosixPath

    from tools.templates import publish

    files = [p for p in GUIDE.rglob("*") if p.is_file()]
    assert files, "the guide folder is empty"
    refused = [str(p.relative_to(ROOT)) for p in files
               if not publish._allowed(PurePosixPath("sentinel-guide") / p.relative_to(GUIDE).as_posix(), set(), publish.DOCS_GLOBS,
                                       publish.DOCS_GLOBS, set(), publish.DOCS_SITE_GLOBS, by_path=True)]
    assert not refused, f"not on DOCS_SITE_GLOBS: {refused}"


def test_allowlist_does_not_reach_below_its_folders():
    from pathlib import PurePosixPath as P

    from tools.templates import publish

    def ok(rel):
        return publish._allowed(P(rel), set(), publish.DOCS_GLOBS, publish.DOCS_GLOBS, set(), publish.DOCS_SITE_GLOBS, by_path=True)

    assert ok("sentinel-guide/shots/ms-iam-role.webp") and ok("sentinel-guide/files/Abstract-Sentinel-Playbook.pdf")
    assert not ok("sentinel-guide/shots/x/ms-iam-role.webp")      # one folder deeper
    assert not ok("sentinel-guide/diagrams/a.webp")                # a folder the page does not use
    assert not ok("sentinel-guide/files/other.pdf")                # a name that is not offered
    assert not ok("sentinel-guide/abstract-sentinel-solution.json")  # offered only under files/
