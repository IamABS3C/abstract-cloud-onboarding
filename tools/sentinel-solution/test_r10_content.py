"""Round 10 (installer 1.2.0): what a customer reads in the solution's form, workbooks, rules and playbooks says what the
product does and nothing about how this repository is run. Each test failed on main 6b86c4cb before its fix."""
import json
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SOL = REPO / "templates/azure/azure-destination-sentinel-solution"
WB = HERE / "content" / "workbooks"
CONTENT = json.loads((SOL / "content" / "content.json").read_text())
FORM = (SOL / "createUiDefinition.json").read_text()


def tracked():
    out = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True).stdout.split()
    return [REPO / p for p in out if "/lab/" not in p and not p.endswith((".png", ".webp", ".pdf", ".jpg"))]


def test_api_connector_text_says_it_creates_the_tables_and_connect_makes_the_rule():
    """Since #113 the API connector deploys the four tables only; the portal's Connect makes its own rule and endpoint."""
    old = re.compile(r"four Abstract\*_CL tables, a Data Collection Rule and an endpoint")
    hits = [str(p.relative_to(REPO)) for p in tracked() if p.is_file() and old.search(p.read_text(errors="replace"))]
    assert not hits, hits
    tip = re.search(r'"toolTip": "(Installs the Abstract Security \(API connector\)[^"]+)"', FORM).group(1)
    assert "four Abstract*_CL tables." in tip and "Connect" in tip and "makes its own rule and endpoint" in tip, tip


def _items(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _items(v)
    elif isinstance(node, list):
        for v in node:
            yield from _items(v)


def test_source_coverage_intro_follows_show_guidance_and_names_the_installer_step():
    wb = json.loads((WB / "abstract-assessment.json").read_text())
    g = next(i for i in _items(wb) if i.get("name") == "g-coverage")
    vis = {v["parameterName"]: v["value"] for v in g.get("conditionalVisibilities", [])}
    assert vis.get("Guidance") == "Yes", g.get("conditionalVisibilities")
    text = g["content"]["json"]
    assert "compare.py" not in text and "checkout" not in text
    assert "abstract-sentinel, writes" in text and "Python 3.9" in text


INTERNAL = re.compile(r"(?i)facts file|in this repository|this repository|repository checkout|compare\.py|suite\.py|\bround \d+\b|"
                      r"review finding|\bevidence \d{2,}|lab evidence|\bthe lab\b")


def _visible(node, out):
    if isinstance(node, dict):
        if node.get("type") == 1 and isinstance(node.get("content"), dict) and "json" in node["content"]:
            out.append(node["content"]["json"])
        for k in ("title", "noDataMessage", "linkLabel", "label", "description", "query"):
            if isinstance(node.get(k), str):
                out.append(node[k])
        for v in node.values():
            _visible(v, out)
    elif isinstance(node, list):
        for v in node:
            _visible(v, out)
    return out


def test_no_internal_wording_in_what_a_customer_reads():
    """Workbook text and queries, analytics rule queries and descriptions, the portal form: nothing that only makes sense
    inside this repository (the facts file, a round, a review finding, an evidence number, the lab)."""
    bad = []
    for f in sorted(WB.glob("abstract-*.json")):
        bad += [(f.name, s[:160]) for s in _visible(json.loads(f.read_text()), []) if INTERNAL.search(s)]
    def strings(n):
        if isinstance(n, dict):
            for v in n.values():
                yield from strings(v)
        elif isinstance(n, list):
            for v in n:
                yield from strings(v)
        elif isinstance(n, str):
            yield n
    # The content template holds the rule queries and workbooks in its variables: every string in it is shipped.
    bad += [("content.json", INTERNAL.search(s).group(0)) for s in strings(CONTENT) if INTERNAL.search(s)]
    for m in re.finditer(r'"(?:text|label|toolTip|infoMessages?)": "([^"]*)"', FORM):
        if INTERNAL.search(m.group(1)):
            bad.append(("createUiDefinition", m.group(1)[:160]))
    assert not bad, bad


def test_automation_rule_list_keeps_the_product_name_capitalised():
    assert "from the abstract analytics rules" not in FORM
    assert "from the Abstract analytics rules" in FORM


def test_verdict_comment_leaves_out_recommended_actions_when_there_are_none():
    s = json.dumps(CONTENT)
    assert "<p><b>Recommended actions:</b></p><pre>@{string(" not in s
    assert "empty(coalesce(body('Get_verdict')?['recommended_actions']" in s


def test_the_automation_role_text_says_what_the_form_and_a_command_line_each_do():
    """Measured on the lab (round 10, abs-r10-v120n): with deployPlaybookAutomationRules on and no role, the nested
    deployment abstract-sentinel-playbook-automation failed with Missing required permissions and everything else was
    created; the form leaves the two rules out (build_forms.py). 1.1.0's text said the template does not grant the role."""
    yml = (SOL / "template.yml").read_text()
    arm = json.loads((SOL / "azuredeploy.json").read_text())
    assert "the template does not grant it" not in yml
    desc = arm["parameters"]["deployPlaybookAutomationRules"]["metadata"]["description"]
    for text in (desc, re.sub(r"\s+", " ", yml)):
        assert "portal form leaves" in text and "ends Failed" in text and "grantSentinelAutomationRole" in text
