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


# The report made by the public 1.2.0 installer on the lab workspace (2026-12-08): the Phased plan's "Move first" column
# printed the JSON of a dict for steps 2 and 3. Every cell, list item and paragraph must read as words.
INSTALLER_120 = HERE.parents[0] / "sentinel-solution" / "lab" / "evidence" / "613-assessment-installer-1-2-0-lab-workspace" / "assessment.json"
RAW = re.compile(r"""\{["']|\[["']|\{\}|\[\]|\bNone\b""")


def _texts(page):
    """The text of every td, li and p in the page, with entities decoded."""
    from html.parser import HTMLParser

    class P(HTMLParser):
        def __init__(self):
            super().__init__()
            self.out, self.open = [], []

        def handle_starttag(self, tag, attrs):
            if tag in ("td", "li", "p", "h3"):
                self.open.append([tag, ""])

        def handle_endtag(self, tag):
            if self.open and self.open[-1][0] == tag:
                self.out.append(tuple(self.open.pop()))

        def handle_data(self, d):
            for o in self.open:
                o[1] += d

    p = P()
    p.feed(page)
    return p.out


def test_no_raw_dict_list_or_repr_in_the_page():
    for path in (INSTALLER_120, LAB):
        page = compare.page(json.loads(path.read_text()))
        texts = _texts(page)
        assert len(texts) > 50
        bad = [(t, c[:120]) for t, c in texts if RAW.search(c)]
        assert not bad, (path.parent.name, bad)


def test_phased_plan_move_first_reads_as_words():
    a = json.loads(INSTALLER_120.read_text())
    page = compare.page(a)
    plan = page.split("<h3>Phased plan</h3>", 1)[1].split("</table>", 1)[0]
    assert "6 custom rules, 4 hunting queries and 3 automation rules <span class='lab measured'>Measured</span>" in plan
    assert "No playbooks and 1 Microsoft-only rule stays <span class='lab measured'>Measured</span>" in plan
    assert "Nothing: every table and rule stays where it is." in plan
    # The JSON keeps its structure: the installer and anything reading assessment.json see the same keys.
    assert a["phased"][1]["move_first"] == {"custom_rules": 6, "hunting_queries": 4, "automation_rules": 3, "label": "Measured"}


def test_empty_and_missing_values_read_as_words():
    """Values a run can leave empty print words, not None: a control that could not run, a classic table with no plan or
    retention, a source whose unparsed share has no data, and a step count with no data."""
    a = json.loads(INSTALLER_120.read_text())
    c = a["source_coverage"]
    c["empty_controls"]["a-cov-data"] = {"control": "x", "result": None, "error": "failed"}
    c["classic_tables"]["tables"] = [{"table": "Old_CL", "plan": None, "retention_days": None}]
    a["phased"][2]["move_first"]["playbooks"] = None
    page = compare.page(a)
    assert "a-cov-data: the control could not run" in page and "<td>Old_CL</td><td>not stated</td><td>not stated</td>" in page
    assert "Playbooks: no data and 1 Microsoft-only rule stays" in page
    bad = [(t, x[:120]) for t, x in _texts(page) if RAW.search(x)]
    assert not bad, bad
    # The recommended next steps' "why" line, built in source_coverage.assess: an empty unparsed share was "None% unparsed".
    import source_coverage as sc
    rows = json.loads((HERE.parents[0] / "sentinel-solution" / "lab" / "evidence" / "456-installer-assessment-lab-workspace"
                       / "a-cov-data.json").read_text())
    for r in rows:
        r["Unparsed %"] = "None"
    why = [r["why"] for r in sc.assess(rows, [], [], [], [], [], [], [])["recommended_next_steps"]]
    assert why and all("unparsed share: no data" in w and "None" not in w for w in why), why


# 1.2.1: --price-per-gb, --reduction-pct and --keep-pct were accepted and never reached a query. compare.py updated its own
# copy of the catalog's defaults, while suite_gate.fill read another copy, so every figure stayed at 4.3, 30 and 20.
OPTION_USES = {"PricePerGB": {"c-vol-kpi", "c-vol-tables", "c-dup-within", "c-tier", "c-routing", "c-scenarios", "c-compare"},
               "ReductionPct": {"c-scenarios"}, "KeepPct": {"c-scenarios"}}


def _filled(overrides):
    """Each entry's query, filled as run_catalog fills it, by entry id."""
    rid = "/subscriptions/s/resourceGroups/g/providers/Microsoft.OperationalInsights/workspaces/w"
    calls = {}
    import types
    fake = types.SimpleNamespace(la=lambda ws, q, days: calls.__setitem__(len(calls), q) or ([], None, 0),
                                 arg=lambda sub, q: calls.__setitem__(len(calls), q) or ([], None),
                                 arm=lambda r, spec: calls.__setitem__(len(calls), json.dumps(spec)) or ([], None),
                                 fill=compare.gate.fill)
    real = compare.gate
    compare.gate = fake
    try:
        compare.run_catalog("ws", rid, 7, overrides)
    finally:
        compare.gate = real
    ids = [e["id"] for e in compare.CATALOG["entries"] if e["engine"] in ("la", "arg", "arm")]
    return dict(zip(ids, calls.values()))


def test_each_report_option_reaches_the_queries_that_use_it():
    base = _filled({})
    for opt, value in (("PricePerGB", "9.87"), ("ReductionPct", "55"), ("KeepPct", "7")):
        changed = _filled({opt: value})
        moved = {i for i in base if base[i] != changed[i]}
        assert moved == OPTION_USES[opt], (opt, sorted(moved))
        for i in moved:
            assert f"'{value}'" in changed[i], (opt, i)
    # A run with options leaves the next run's defaults alone (the catalog is not changed in place).
    assert _filled({}) == base
    assert compare.CATALOG["defaults"]["PricePerGB"] == "4.3"


def test_report_says_which_price_and_rates_it_used():
    a = json.loads(LAB.read_text())
    a["parameters"] = compare.parameters({"PricePerGB": "9.87"})
    assert a["parameters"]["PricePerGB"] == {"value": "9.87", "label": "Modelled", "source": "entered by you"}
    assert a["parameters"]["ReductionPct"]["source"] == "the report's default" and a["parameters"]["ReductionPct"]["value"] == "30"
    assert compare.parameters({})["PricePerGB"]["source"] == "Azure Retail Prices API, eastus, the report's default"
    page = compare.page(a)
    assert "USD 9.87 a GB into Analytics (entered by you)" in page
    assert "30% reduction (the report's default)" in page and "20% of raw events kept (the report's default)" in page


def test_report_options_must_be_numbers():
    import pytest
    for bad in ("4.3')", "abc", "-1", "101"):
        with pytest.raises(SystemExit):
            compare.parse_args(["--workspace-resource", "x", "--reduction-pct", bad])
    with pytest.raises(SystemExit):
        compare.parse_args(["--workspace-resource", "x", "--price-per-gb", "4.3') | take 1 //"])
    assert compare.parse_args(["--workspace-resource", "x", "--price-per-gb", "5.1"]).price_per_gb == "5.1"


def test_both_logos_draw_the_same_size_and_headings_keep_with_their_table():
    """1.2.1: at the same 40 px box the white lockup (790x150, drawn to its edges) drew about 1.9 times the black one
    (1505x457 with a margin round the drawing). Measured by rendering both at 400 px in headless Chrome: the black
    drawing is x 100..1204, y 86..298 of a 1317x400 box; the white one fills its 2107x400 box. The white logo is drawn at
    the black drawing's height, padded to the black box. In print a heading sat alone at the foot of a page (3 of 14
    pages on the 1.2.0 lab report); h2 to h4 now keep with what follows, and table rows and cards are not split."""
    page = compare.page(A)
    assert "header .logo.logo-dark{height:21.2px;padding:8.6px 11.3px 10.2px 10px;box-sizing:content-box}" in page
    black_ink_h = (298 - 86) / 400 * 40
    assert abs(black_ink_h - 21.2) < 0.1
    assert ':root[data-theme="dark"] header .logo-dark{display:block}' in page
    assert "h2,h3,h4{break-after:avoid;page-break-after:avoid}" in page
    assert "@media print{table{display:table;overflow:visible}tr,.card{break-inside:avoid;page-break-inside:avoid}}" in page
