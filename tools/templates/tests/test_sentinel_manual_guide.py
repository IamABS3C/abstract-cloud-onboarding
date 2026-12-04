"""The manual Sentinel guide (docs/public/sentinel-manual): every Azure step has Portal, Azure CLI and PowerShell tabs, each
with its own "Done when"; every image and download the page names exists; the wording gates pass; each tab's label matches
the proof file; the Check Point rule is the template's own rule, not a hand-written one."""
import json
import re
from pathlib import Path

import pytest

from tools.sentinel_guides import lanes, manual, manual_files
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
    built = set(manual_files.build(tmp_path)) | set(manual.PLAYBOOK_FILES) | set(lanes.build_files(tmp_path))
    on_disk = {str(p.relative_to(OUT / "files")) for p in (OUT / "files").rglob("*") if p.is_file()}
    assert built <= on_disk, built - on_disk
    text = "\n".join(s.get(k, "") for s in manual.steps() for k in ("az", "ps", "portal", "intro"))
    named = set(re.findall(r'(?<![$\w}.-])[A-Za-z][\w.-]*\.(?:json|kql|txt)', text))
    named = {n for n in named if not n.startswith("playbook-$") and "$" not in n}
    assert named <= on_disk, named - on_disk


def test_settings_script_is_the_templates_byte_for_byte():
    assert (OUT / "files/get-abstract-settings.sh").read_bytes() == manual_files.SETTINGS_SCRIPT.read_bytes()


def test_every_catalog_lane_has_a_file_that_matches_the_catalog():
    """One file per nativeVendors option, covering every lane of both catalogs; each lane's own dataflow is the catalog's (the
    first of an option verbatim; a sibling flow of the same option carries the catalog's selection, which the template narrows
    so the option's flows do not overlap); and every rule in a file is what the template builds for Check Point plus that option."""
    cat = lanes.catalog()
    order = json.loads((lanes.CONTENT / "lane-precedence.json").read_text())["order"]
    assert [l["name"] for l in cat] == order
    files = {p.name: json.loads(p.read_text()) for p in (OUT / "files/lanes").glob("*.dataflow.json")}
    assert set(files) == {f"{o['option']}.dataflow.json" for o in lanes.options()}
    covered = []
    for name, f in files.items():
        mine = [l for l in cat if l["option"] == f["option"]]
        covered += [l["name"] for l in mine]
        assert [d["outputStream"] for d in f["laneDataFlows"]] == [l["outputStream"] for l in mine], name
        assert f["laneDataFlows"][0]["transformKql"] == mine[0]["transformKql"], name
        for d, l in zip(f["laneDataFlows"], mine):
            assert d["transformKql"] == l["transformKql"] or l["selectKql"] in d["transformKql"], (name, l["name"])
            assert d["streams"] == ["Custom-AbstractEventLogs_CL"]
        assert f["selectKql"] == [l["selectKql"] for l in mine]
        want = manual_files.compiled_rules(lanes.params_for(f["option"]))
        assert {r["name"]: r["dataFlows"] for r in f["rules"]} == {n: [lanes._strip(x) for x in r["dataFlows"]] for n, r in want.items()}, name
        assert [t["name"] for t in f["tables"]] == [t["name"] for l in mine if "table" in l for t in [l["table"]]], name
        assert f == json.loads(json.dumps(lanes.lane_file(f["option"]))), f"{name} is stale: rebuild the guide"
    assert sorted(covered) == sorted(order)


def test_lane_recipe_only_needs_the_dataflows_replaced():
    """The guide's recipe copies the Check Point template and replaces only dataFlows; that holds because every rule the
    template builds has the same stream declaration and workspace destination as the Check Point rule."""
    base = manual_files.checkpoint_rule()["properties"]
    for o in lanes.options():
        for n, r in manual_files.compiled_rules(lanes.params_for(o["option"])).items():
            assert r["streamDeclarations"] == base["streamDeclarations"], (o["option"], n)
            assert r["destinations"] == base["destinations"], (o["option"], n)
            assert all(f["streams"] == ["Custom-AbstractEventLogs_CL"] for f in r["dataFlows"])
            assert len(r["dataFlows"]) <= 20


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
    """Two dataflows, as the template builds them for the Check Point values (csl-cef, store once, no ASIM): the catch-all that
    drops what the lane takes, and the csl-cef lane unchanged. The stored file must equal what armeval computes now."""
    rule = manual_files.checkpoint_rule()["properties"]
    flows = rule["dataFlows"]
    lane = manual_files.cef_lane()
    assert [f["outputStream"] for f in flows] == ["Custom-AbstractEventLogs_CL", "Microsoft-CommonSecurityLog"]
    assert flows[1]["transformKql"] == lane["transformKql"]
    assert "CollectorHostName = 'Abstract'" in flows[1]["transformKql"]
    assert flows[0]["transformKql"].startswith(f"source\n| extend _lane = (({lane['selectKql']}))\n| where not(_lane)\n| project-away _lane\n")
    assert "ASim" not in json.dumps(rule)
    assert rule == manual_files.compiled_rules(manual_files.CHECKPOINT_PARAMS)["abstract-dcr"], \
        "stale: python -m tools.sentinel_guides.manual_files --refresh-rule"
    tpl = manual_files.checkpoint_template()
    assert tpl["resources"][0]["properties"]["dataFlows"] == flows
    assert "__" not in json.dumps(tpl)


def test_same_check_point_values_as_the_template_guide():
    from tools.sentinel_guides import arm
    vals = {n: v for n, v, _ in arm.CHECKPOINT}
    desc = json.loads(manual_files.RULE_FILE.read_text())["description"]
    for k in ("nativeVendors", "enableAsim", "excludeAsimFromAbstractTable"):
        assert k in desc
    assert vals["nativeVendors"] == manual_files.CHECKPOINT_PARAMS["nativeVendors"] == ["csl-cef"]
    assert vals.get("enableAsim", False) is manual_files.CHECKPOINT_PARAMS["enableAsim"] is False
    assert "asimSchemas" not in vals
    assert vals["excludeAsimFromAbstractTable"] is manual_files.CHECKPOINT_PARAMS["excludeAsimFromAbstractTable"] is True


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


# PowerShell blocks whose text is unchanged but whose proof no longer holds, so the guide labels them "From Microsoft Learn":
# the rule block ran in Cloud Shell against the earlier three-dataflow rule file, and local pwsh cannot run it again.
# 2026-12-04: the rule block re-ran on the two-dataflow file (capture-1203 ps-proof.json). Round 3 rebuilt the playbook block on
# the Abstract connector; its CLI form re-ran in the lab, the PowerShell form did not (it needs an interactive Connect-AzAccount).
PS_NOT_REPROVEN: set[str] = {"content-playbooks"}


def test_every_cli_and_powershell_block_ran():
    proof = json.loads(manual.PROOF.read_text())
    for s in manual.steps():
        if s["id"] in manual.ABSTRACT_ONLY:
            continue
        assert manual.label("az", s["id"]) == manual.LAB, s["id"]
        want = manual.LEARN if s["id"] in PS_NOT_REPROVEN else manual.LAB
        assert manual.label("ps", s["id"]) == want, s["id"]
    assert set(proof["powershell"]["not_reproven"]) == PS_NOT_REPROVEN
    # The portal rule tab ran with the earlier file too; only its JSON View picture was retaken.
    assert manual.label("portal", "rule") == manual.LEARN and proof["portal"]["not_reproven"] == ["rule"]


def test_page_is_current(html):
    assert (OUT / "index.html").read_text() == html, "rebuild: python -m tools.sentinel_guides.manual --out docs/public/sentinel-manual"


def test_content_files_carry_the_check_point_vendor_list():
    """The parser and rules read the lane tables named in their vendor list; an empty list reads none of them."""
    files = REPO / "docs/public/sentinel-manual/files"
    for name in ["ASim_AbstractEvent.kql", "rule-high-or-critical.json", "rule-finding.json", "rule-data-stopped.json",
                 "rule-new-source.json", "rule-repeated-auth-failures.json"]:
        text = (files / name).read_text()
        assert "dynamic([])" not in text, name
        assert 'csl-cef' in text, name
