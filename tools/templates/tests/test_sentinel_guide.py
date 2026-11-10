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
