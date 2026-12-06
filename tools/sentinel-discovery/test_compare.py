"""compare.py: the assessment page and JSON, checked on the real lab output (lab/evidence/407, captured from the lab workspace after the claims list was removed, 2026-12-05)."""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compare  # noqa: E402

LAB = HERE.parents[0] / "sentinel-solution" / "lab" / "evidence" / "407-assessment-lab-workspace-no-claims" / "assessment.json"
A = json.loads(LAB.read_text())


def test_every_number_is_labelled():
    def walk(o):
        if isinstance(o, dict):
            if "value" in o and isinstance(o["value"], (int, float)) and not isinstance(o["value"], bool):
                assert o.get("label"), o
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk({k: v for k, v in A.items() if k not in ("duplication", "microsoft_facts")})
    assert all(r["label"] in ("Measured", "Modelled") or r["label"].startswith("No source") for r in A["comparison"])


def test_page_renders_brand_and_labels():
    page = compare.page(A)
    # The official lockups inline at 40 px (round 6: the 28 px remote image was too small), black for light, white for dark.
    for name in ("abstract-logo-black.svg", "abstract-logo-white.svg"):
        body = (compare.ASSETS / name).read_text().strip().split(">", 1)[1]
        assert body[:200] in page, name
    assert "header .logo{height:40px" in page and "#FF216B" in page and "Barlow" in page
    assert page.count("Measured") > 5 and "Modelled" in page
    for bad in (r"\blanes?\b", r"catch-all", r"data plane", r"\bthe only\b", r"lock-?in", r"Azure Sentinel(?! Destination)"):
        assert not re.search(bad, page), bad


def test_no_claims_column_or_list():
    # Matt Herbert, 2026-12-05: the assessment lists no Abstract claims; the four-role view is measured and modelled numbers.
    assert "abstract_breadth" not in A
    page = compare.page(A)
    assert "What Abstract adds" not in page and "(claims)" not in page
    for c in compare.FACTS["abstract_claims"]:
        assert c["shipped_text"] not in page, c["id"]


def test_four_roles_and_four_scenarios():
    assert {r["role"] for r in A["comparison"]} == {"Data pipeline", "Detections", "SIEM storage", "SOC automation"}
    assert len(A["scenarios"]) == 5 and len(A["phased"]) == 3
    assert A["errors"] == {}


def test_output_names_no_other_vendor_and_no_tenant():
    """What the installer shows: the HTML and the JSON (table names in routing rows are data and are skipped)."""
    sys.path.insert(0, str(HERE.parents[0] / "sentinel-solution" / "content" / "workbooks" / "tests"))
    from test_suite import OTHER_VENDORS
    data = {k: v for k, v in A.items() if k not in ("routing", "workspace")}
    data["routing"] = [{k: v for k, v in r.items() if k != "tables"} for r in A["routing"]]
    for text in (json.dumps(data), re.sub(r"<[^>]+>", " ", compare.page(A))):
        for v in OTHER_VENDORS:
            assert not re.search(rf"\b{re.escape(v)}\b", text), v
        assert not re.search(r"(?i)\bacme\b|k5ZkaL1zrx|IXu3wzoGTW", text)
