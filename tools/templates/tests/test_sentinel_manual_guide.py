"""The manual Sentinel guide (docs/public/sentinel-manual): every Azure step has Portal, Azure CLI and PowerShell tabs, each
with its own "Done when"; every image and download the page names exists; the wording gates pass; each tab's label matches
the proof file; the Check Point rule is the template's own rule, not a hand-written one."""
import json
import re
from pathlib import Path

import pytest

from tools.sentinel_guides import manual, manual_files
from tools.sentinel_playbook.wording import banned_hits, internal_hits, visible_text

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "docs/public/sentinel-manual"


@pytest.fixture(scope="module")
def html() -> str:
    return manual.render()


def _sections(html: str) -> dict[str, str]:
    parts = re.split(r'(?=<section class="step" id=")', html)
    return {re.match(r'<section class="step" id="([^"]+)"', p).group(1): p for p in parts if p.startswith('<section class="step"')}


def test_step_order_and_app_anchor(html):
    ids = list(_sections(html))
    assert ids[:11] == ["before", "app", "workspace", "dce", "table", "rule", "errors", "role", "destination", "route", "check"]
    assert [i for i in ids if i.startswith("content-")] == ["content-parser", "content-rules", "content-workbook", "content-automation", "content-playbooks"]
    assert 'id="app"' in html   # the template guide links to ../sentinel-manual/#app


def test_every_azure_step_has_three_tabs_each_with_done_when(html):
    for sid, sec in _sections(html).items():
        if sid in manual.ABSTRACT_ONLY:
            assert "Done when" in sec, sid
            assert 'role="tab"' not in sec, f"{sid} happens only in Abstract and must not invent Azure tabs"
            continue
        labels = re.findall(r'<button type="button" role="tab"[^>]*>([^<]+)</button>', sec)
        assert labels == ["Portal", "Azure CLI", "PowerShell"], (sid, labels)
        assert sec.count('<div class="done"><b>Done when</b>') >= 3, sid


def test_every_step_tab_carries_a_truthful_label(html):
    proof = json.loads(manual.PROOF.read_text())
    for s in manual.steps():
        if s["id"] in manual.ABSTRACT_ONLY:
            continue
        for kind, key in (("az", "azure_cli"), ("ps", "powershell"), ("portal", "portal")):
            rec = proof[key]["blocks"].get(s["id"], {})
            want = manual.LAB if rec.get("status") == "pass" else manual.LEARN
            assert manual.label(kind, s["id"]) == want


def test_images_exist(html):
    srcs = re.findall(r'<img src="([^"]+)"', html)
    assert len(srcs) >= 25
    missing = [s for s in srcs if not (OUT / s).is_file()]
    assert not missing, missing


def test_downloads_exist(tmp_path):
    built = set(manual_files.build(tmp_path)) | set(manual.PLAYBOOK_FILES)
    on_disk = {p.name for p in (OUT / "files").iterdir()}
    assert built <= on_disk, built - on_disk
    text = "\n".join(s.get(k, "") for s in manual.steps() for k in ("az", "ps", "portal", "intro"))
    named = set(re.findall(r'(?<![$\w}.-])[A-Za-z][\w.-]*\.(?:json|kql|txt)', text))
    named = {n for n in named if not n.startswith("playbook-$") and "$" not in n}
    assert named <= on_disk, named - on_disk


def test_wording_gates(html):
    vis = visible_text(html)
    assert banned_hits(vis) == []
    assert internal_hits(vis) == []
    assert not re.search(r"\b(simply|just)\b", vis, re.I)


def test_no_secret_is_printed_or_stored():
    for s in manual.steps():
        for k in ("az", "ps"):
            t = s.get(k, "")
            for m in re.finditer(r"SecretText", t):
                assert "ConvertTo-SecureString $Cred.SecretText" in t[max(0, m.start() - 40):m.end()], "the secret may only go into Key Vault"
            assert "Write-Host $Cred" not in t
            assert not re.search(r"credential reset[^\n]*-o tsv\s*$", t, re.M), "a reset must not print the password"


def test_checkpoint_rule_is_the_templates_rule():
    """Three dataflows, as the template builds them for the template guide's Check Point values: the catch-all that leaves out what
    the lane and the ASIM route take, the NetworkSession route that leaves out the CEF lane, and the csl-cef lane unchanged."""
    rule = manual_files.checkpoint_rule()["properties"]
    flows = rule["dataFlows"]
    lane = manual_files.cef_lane()
    assert [f["outputStream"] for f in flows] == ["Custom-AbstractEventLogs_CL", "Microsoft-ASimNetworkSessionLogs", "Microsoft-CommonSecurityLog"]
    assert flows[2]["transformKql"] == lane["transformKql"]
    assert "CollectorHostName = 'Abstract'" in flows[2]["transformKql"]
    assert flows[1]["transformKql"].startswith(f"source\n| where not(({lane['selectKql']}))")
    assert f"| extend _lane = (({lane['selectKql']}))" in flows[0]["transformKql"] and "_lane" in flows[0]["transformKql"].split("| where not(")[1]
    tpl = manual_files.checkpoint_template()
    assert tpl["resources"][0]["properties"]["dataFlows"] == flows
    assert "__" not in json.dumps(tpl)


def test_same_check_point_values_as_the_template_guide():
    from tools.sentinel_guides import arm
    vals = {n: v for n, v, _ in arm.CHECKPOINT}
    desc = json.loads(manual_files.RULE_FILE.read_text())["description"]
    for k in ("nativeVendors", "enableAsim", "asimSchemas", "excludeAsimFromAbstractTable"):
        assert k in desc
    assert vals["nativeVendors"] == ["csl-cef"] and vals["enableAsim"] is True
    assert vals["asimSchemas"] == ["NetworkSession"] and vals["excludeAsimFromAbstractTable"] is True


def test_label_falls_back_when_a_block_changes(monkeypatch):
    real = manual.steps

    def edited():
        out = real()
        for s in out:
            if s["id"] == "dce":
                s["az"] += "  # edited"
        return out
    monkeypatch.setattr(manual, "steps", edited)
    assert manual.label("az", "dce") == manual.LEARN
    assert manual.label("ps", "dce") == manual.LAB


def test_every_cli_and_powershell_block_ran():
    for s in manual.steps():
        if s["id"] in manual.ABSTRACT_ONLY:
            continue
        assert manual.label("az", s["id"]) == manual.LAB, s["id"]
        assert manual.label("ps", s["id"]) == manual.LAB, s["id"]


def test_page_is_current(html):
    assert (OUT / "index.html").read_text() == html, "rebuild: python -m tools.sentinel_guides.manual --out docs/public/sentinel-manual"
