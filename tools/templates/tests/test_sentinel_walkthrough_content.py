"""The vendor content the Sentinel playbook generates from tools/sentinel_walkthrough/data: what lights up per vendor,
the Content hub solutions each vendor option installs, the workbook tabs and the best-practice points."""
import json
import re
from pathlib import Path

from tools.sentinel_playbook import families
from tools.sentinel_walkthrough import page, vendor_content as vc

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "docs/public/sentinel-walkthrough"
PAGE = (OUT / "index.html").read_text()
WT = json.loads((OUT / "walkthrough.json").read_text())
FORMS = families._forms()


def test_every_vendor_option_has_an_entry_in_the_inventory():
    choices = [c["value"] for c in WT["questions"][1]["choices"] if c["value"] != "anything-else"]
    options = {r["vendor_option"] for r in vc.data()["records"]}
    assert set(choices) == set(FORMS.VENDOR_SOLUTIONS)
    missing = [o for o in choices if o not in options]
    assert missing == [], missing


def test_content_hub_solutions_read_our_data():
    """Each solution HUB_EXTRAS adds is in the Content hub catalog the inventory read and has at least one analytics rule
    whose verdict for that vendor option is yes or conditional."""
    sols = {s["contentId"]: s for s in vc.data()["solutions"].values()}
    for option, extras in FORMS.HUB_EXTRAS.items():
        for name, cid in extras:
            assert cid in sols and sols[cid]["in_catalog"], (option, name)
            rules = [r for r in vc.data()["records"] if r["kind"] == "analytics_rule" and r["vendor_option"] == option
                     and r.get("solution_contentId") == cid and r["satisfies_our_data"] in ("yes", "conditional") and not r.get("deprecated")]
            assert rules, (option, name)


def test_the_corrected_content_hub_ids():
    ids = {o: [i for _, i in FORMS.hub_solutions(o)] for o in FORMS.VENDOR_SOLUTIONS}
    assert "zscaler.zscaler_zia" in ids["zscaler-nss-web"]
    assert "azuresentinel.azure-sentinel-solution-sophosxgfirewall" in ids["syslog-appliances"]
    assert "veeamsoftware.azure-sentinel-solution-veeamapp" in ids["syslog-appliances"]
    hub = json.loads((REPO / "templates/azure/azure-destination-sentinel-solution/content/content-hub-solutions.json").read_text())["lanes"]
    assert hub["syslog-appliances"]["gap"] == ""
    proof = json.loads((REPO / "tools/sentinel-solution/lab/evidence/211-content-hub-vendor-sets.json").read_text())
    installed = {s["contentId"] for s in proof["contentHubSolutions"] if s["status"] == "installed"}
    want = {i for o in ("csl-cef", "csl-acs", "syslog-appliances") for i in hub[o]["contentIds"]}
    assert want <= installed and proof["workspace_dataConnectors_read_back"] == []


def test_what_lights_up_is_on_the_page_for_every_vendor_with_a_solution():
    for h in WT["content_hub"]:
        if h and h.get("solutions"):
            assert f'id="lights-{h["option"]}"' in PAGE, h["option"]
    assert "Abstract&#x27;s recommendation: start with the high-fidelity rules" in PAGE or "Abstract's recommendation: start with the high-fidelity rules" in PAGE
    pts = vc.best_practice()
    assert len(pts) == 13 and all(p["url"].startswith("https://learn.microsoft.com/") for p in pts)
    for p in pts:
        assert p["url"] in PAGE, p["n"]
    for pid in ("r-lights", "r-workbooks", "r-identities"):   # the parts this release added use no internal word
        part = PAGE.split(f'id="{pid}"', 1)[1].split('<details class="qgroup" id="r-', 1)[0]
        assert not re.search(r"\blanes?\b|catch-all|data plane", page.visible_text(part), re.I), pid


def test_the_four_workbooks_have_their_tabs_and_each_is_described():
    tabs = page.workbook_tabs()
    by_wb: dict[str, list[str]] = {}
    for t in tabs:
        by_wb.setdefault(t["workbook"], []).append(t["label"])
    assert by_wb == {
        "Operations": ["Data arriving", "Connectors & automation", "Abstract destination", "Abstract sources", "What Abstract delivered", "Compare workspaces"],
        "Detection & Response": ["Rules & MITRE", "Firing, silent, noisy", "MTTD & MTTR", "Automation & ASIM", "Abstract side", "Security activity",
                                 "Abstract detections"],
        "Cost & Value": ["Billable volume", "Plans & retention", "Duplicate data", "Automation cost", "Commitment tier", "Routing options", "Scenarios",
                         "Abstract and Sentinel"],
        "Discovery & Assessment": ["Inventory", "SOC scorecard", "Portability", "Source coverage"]}
    assert "Four workbooks, linked to each other" in PAGE and f"with {len(tabs)} tabs between them" in PAGE
    for t in tabs:
        assert t["what"], t["label"]
    # 2026-12-05 guides v2: the pictures of the earlier single, tabbed workbook are retired; the four workbooks' own (r5) stay
    for k in page.WB_SHOT.values():
        assert f"shots/workbook-abstract-{k}.webp" not in PAGE and not (OUT / "shots" / f"workbook-abstract-{k}.webp").exists()
    assert "workbook-checkpoint.webp" not in PAGE and "workbooks-azure-list.webp" not in PAGE
    for k in page.WB_SHOT_R5.values():
        assert f"shots/r5-{k}.webp" in PAGE
