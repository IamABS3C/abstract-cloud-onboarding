"""The Sentinel customer guide (docs/public/sentinel-guide) offers released files for download. Each copy must be
byte-identical to the template file it copies, or a customer loads an older template than the Deploy button opens.
The page is the Sentinel playbook, built in this repo by tools/sentinel_playbook (python -m tools.sentinel_playbook.build
--out docs/public/sentinel-guide); its download copies live in tools/sentinel_playbook/files. After any change to these
templates, refresh both copies of the files and rebuild; the PDF is printed by python -m tools.sentinel_playbook.print_pdf."""
import re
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
    "connect-abstract.sh": "templates/azure/azure-destination-sentinel-solution/scripts/connect-abstract.sh",
    "Install-AbstractSentinel.ps1": "templates/azure/azure-destination-sentinel-solution/scripts/Install-AbstractSentinel.ps1",
    "abstract-sentinel-push-connector.json": "tools/sentinel-ccf/push/mainTemplate.json",
    "abstract-sentinel-push-connector.form.json": "tools/sentinel-ccf/push/createUiDefinition.json",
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


def test_committed_page_is_a_fresh_build(tmp_path):
    """docs/public/sentinel-guide is the build output, never hand-edited: every file a build writes is committed byte for byte."""
    from tools.sentinel_playbook.build import build

    out = tmp_path / "site"
    build(out)
    built = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    assert built
    stale = [rel for rel in built if not (GUIDE / rel).is_file() or (GUIDE / rel).read_bytes() != (out / rel).read_bytes()]
    assert not stale, f"rebuild docs/public/sentinel-guide: {stale}"
    extra = sorted({p.relative_to(GUIDE).as_posix() for p in GUIDE.rglob("*") if p.is_file()} - set(built)
                   - {"files/Abstract-Sentinel-Playbook.pdf"})
    assert not extra, f"in the guide folder but not written by the build: {extra}"


def test_released_pdf_links_only_public_addresses():
    from tools.templates.publish import _LOCAL_HOST, pdf_link_targets

    uris = pdf_link_targets((GUIDE / "files" / "Abstract-Sentinel-Playbook.pdf").read_bytes())
    assert uris, "the PDF has no links: printed without its anchors?"
    assert not [u for u in uris if _LOCAL_HOST.match(u.strip()) or "localhost" in u.lower() or "127.0.0.1" in u]
    files = [u for u in uris if "/files/" in u]
    assert files and all(u.startswith("https://iamabs3c.github.io/abstract-cloud-templates/sentinel-guide/files/") for u in files), files


def test_public_page_source_carries_no_internal_record(tmp_path):
    """The page source is public: proof.json and prices.json reach it as projections, never with run ids, evidence paths or
    notes. The deny list is read from proof.json itself, so a new run id or path is covered without editing this test."""
    import json

    proof = json.loads((ROOT / "tools/sentinel_playbook/proof.json").read_text(encoding="utf-8"))
    deny = {"report-output", "abstract-customer-os", "evidence/", "/Users/", "sentinel-solution/lab"}
    for group in ("sources", "facts"):
        for entry in proof[group].values():
            deny |= {v for k, v in entry.items() if k in ("run", "evidence") and isinstance(v, str)}
            deny |= set(entry.get("also_evidence", []))
            deny |= set(re.findall(r"\b[a-z]+-?\d{4,}\b", entry.get("note") or ""))  # run ids named in notes: realfind-1958, prcsol1622
    deny = {d for d in deny if d}
    assert {"prc1622", "realfind-1958", "prcsol1622", "mrgsol1505"} <= deny
    for page in ((GUIDE / "index.html").read_text(encoding="utf-8"),):
        hits = sorted(d for d in deny if d in page)
        assert not hits, hits
    from tools.sentinel_playbook.build import page_data

    pub = page_data()["PROOF"]
    assert set(pub) == {"sources"}
    for sid, src in proof["sources"].items():
        assert {k: pub["sources"][sid][k] for k in ("table", "rows_sent", "rows_landed", "refused")} == \
            {k: src[k] for k in ("table", "rows_sent", "rows_landed", "refused")}
    assert pub["sources"]["aws-cloudtrail"]["rest_to_abstract"] is True
    assert pub["sources"]["user-changes"]["measured_on"] == "Oracle Cloud IAM user changes"
    assert page_data()["PRICES"]["source"].startswith("Azure retail prices API, eastus, retrieved 20")


def test_rest_to_abstract_flag_only_for_a_shortfall_the_evidence_sends_to_the_abstract_table():
    import json

    from tools.sentinel_playbook.build import public_proof

    pub = public_proof({"sources": {
        "a": {"rows_sent": 30, "rows_landed": 29, "note": "1 of the 30 landed in AbstractEventLogs_CL"},
        "b": {"rows_sent": 29, "rows_landed": 28, "rest_to": "CommonSecurityLog", "note": "1 line went to CommonSecurityLog; AbstractEventLogs_CL none"},
        "c": {"rows_sent": 6, "rows_landed": 6, "note": "covers Oracle Cloud IAM rows, AbstractEventLogs_CL not involved"},
        "d": {"rows_sent": 4, "rows_landed": 3},
    }})["sources"]
    assert pub["a"]["rest_to_abstract"] is True
    assert not any("rest_to_abstract" in pub[k] for k in "bcd")
    assert pub["b"]["rest_to"] == "CommonSecurityLog"
    real = public_proof(json.loads((ROOT / "tools/sentinel_playbook/proof.json").read_text()))["sources"]
    assert "rest_to_abstract" not in real["infoblox-dns"] and real["aws-cloudtrail"]["rest_to_abstract"] is True
    for s in ("zscaler", "netskope", "squid"):
        assert real[s]["basis"].startswith("Shared ASIM web route, proven in Abstract's lab on 4 events")


def test_connect_script_is_offered_and_proven():
    """The connect script is a download on the public page, a part of Automate, an alternative to Build step 11 and a line on
    Start, and the page says it was proven only because proof.json carries a fact that cites the lab record."""
    import json

    page = (GUIDE / "index.html").read_text(encoding="utf-8")
    assert 'href="files/connect-abstract.sh"' in page
    assert "files/connect-abstract.sh" in __import__("tools.templates.publish", fromlist=["x"]).DOCS_SITE_GLOBS["sentinel-guide"]
    assert "One script fills them in after the deployment" in page
    assert 'id="build-connect"' in page and "Connect Abstract with one script" in page
    assert 'data-hook="automate-connect"' in page and "automate-connect-section" in page
    fact = json.loads((ROOT / "tools/sentinel_playbook/proof.json").read_text())["facts"]["connect_script_live"]
    assert fact["evidence"].endswith("90-connect-proof.txt") and "201" in fact["value"]


def test_public_page_states_no_gaps():
    """Customer guides say what is supported, never what is not proven; scoping lives in proof.json's notes."""
    from tools.sentinel_playbook.wording import visible_text

    assert "not proven" not in visible_text((GUIDE / "index.html").read_text(encoding="utf-8")).lower()
