"""The Sentinel setup playbook (docs/public/sentinel-walkthrough/index.html, tools/sentinel_walkthrough/page.py).

The page is a fresh build of the model; every step and file of the model appears on it; no command block or query is
printed without proof (a lab record in the source guide, or a passing run in proof.json keyed by the printed text);
wording the house rules ban is absent; the quick start reads correctly with no choice made; page.js and model.py agree
on the parameters file and the form fields; the three older guides link to it."""
import copy
import html
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from tools.sentinel_walkthrough import blocks, model as m, page, page_text as T
from tools.templates import publish

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "docs/public/sentinel-walkthrough"
PAGE = (OUT / "index.html").read_text()
WT = json.loads((OUT / "walkthrough.json").read_text())
TEXT = page.visible_text(PAGE)


def test_the_page_is_a_fresh_build_of_the_model():
    ctx = page.Ctx(WT)
    assert page.render(ctx) == PAGE, "run: python -m tools.sentinel_walkthrough.page"


def test_the_model_has_the_three_template_opt_ins():
    opts = WT["default_answers"]["options"]
    assert (opts["appMode"], opts["installContentHub"], opts["createDestination"]) == ("Existing", False, False)
    params = {e["parameter"] for e in WT["param_map"]}
    assert {"appMode", "installContentHubSolutions", "createAbstractDestination"} <= params
    steps = {s["id"]: s for s in WT["steps"]}
    template = json.loads((OUT / "files/azuredeploy.json").read_text())
    for sid in ("app", "content-hub", "abstract-destination"):
        td = steps[sid]["template_does"]
        assert td and td["what"] and td["you_do"] and td["done_when"], sid
        assert {x["parameter"] for x in td["set"]} <= set(template["parameters"]), sid
        assert set(td["outputs"]) <= set(template["outputs"]), sid
        for meth in m.TEMPLATED:   # with the option on, a template method gets "the template does this"
            a = copy.deepcopy(WT["default_answers"])
            a.update(method=meth, sources=["csl-cef", m.CATCH_ALL])
            a["options"].update(appMode="CreateWithScript", installContentHub=True, createDestination=True)
            assert m.applies(td["applies_when"], a), (sid, meth)
        a = copy.deepcopy(WT["default_answers"])
        a.update(method="manual-cli", sources=["csl-cef", m.CATCH_ALL])
        a["options"].update(appMode="CreateWithScript", installContentHub=True, createDestination=True)
        assert not m.applies(td["applies_when"], a), sid
    assert [s for s in WT["steps"] if s["id"] not in ("app", "content-hub", "abstract-destination") and s["template_does"]] == []


def test_every_step_and_every_file_of_the_model_is_on_the_page():
    for s in WT["steps"]:
        assert f'id="q-{s["id"]}"' in PAGE, s["id"]                       # in the quick start
        assert html.escape(page.clean(page._title(s))) in PAGE, s["id"]
    for fid, meta in WT["files"].items():
        if meta.get("assembled"):
            assert html.escape(fid) in PAGE, fid
        else:
            assert f'href="files/{html.escape(fid)}"' in PAGE, fid
            assert (OUT / "files" / fid).is_file(), fid
    with zipfile.ZipFile(OUT / "files/abstract-sentinel-files.zip") as z:
        names = set(z.namelist())
    assert {f for f, meta in WT["files"].items() if not meta.get("assembled")} <= names


def test_every_chapter_and_quick_start_part_is_present_in_order():
    ids = re.findall(r'<section class="view" data-view="([a-z]+)"', PAGE)
    assert ids == ["quick"] + [c[0] for c in T.CHAPTERS]
    assert len(T.CHAPTERS) == 8 and T.CHAPTERS[0][0] == "arm"
    quick = re.findall(r'<section class="part" id="(q-[a-z]+)"', PAGE)
    assert quick == ["q-what", "q-need", "q-changes", "q-deploy", "q-steps", "q-routes", "q-docs", "q-check", "q-done"]
    for c in T.CHAPTERS:   # previous, quick start, next at the foot of every chapter; a chapters menu in the header
        view = PAGE.split(f'data-view="{c[0]}"', 1)[1].split('<section class="view"', 1)[0]
        assert 'class="pnav"' in view and 'class="pq" href="#quick"' in view, c[0]
    assert 'class="jumpnav"' in PAGE and 'id="backpill"' in PAGE


def test_no_block_or_query_is_printed_without_proof():
    proof = blocks.load_proof()
    printed = {html.unescape(x) for x in re.findall(r"<pre><code>(.*?)</code></pre>", PAGE, re.S)}
    known = {b["code"]: b for b in blocks.code_blocks(WT)}
    queries = {q["kql"]: q for q in blocks.queries(WT)}
    params_file = json.dumps(m.params_file(page.page_default(WT)), indent=2)
    for text in printed:
        if text in known:
            assert blocks.block_ok(known[text], proof), known[text]["id"]
        elif text in queries:
            assert blocks.query_ok(queries[text], proof), queries[text]["id"]
        else:
            assert text == params_file, f"a block the model does not hold: {text[:80]}"
    for b in known.values():   # and the other way: a block without proof is not on the page
        if not blocks.block_ok(b, proof):
            assert b["code"] not in printed, b["id"]
            assert b["kind"] == "powershell", f"{b['id']}: an Azure CLI block has no proof; run tools.sentinel_walkthrough.lab"
    assert all(blocks.query_ok(q, proof) for q in queries.values())
    for key, rec in proof["blocks"].items():
        assert rec["status"] == "passed" and "scratch" in rec["where"] or "temporary" in rec["where"], rec["id"]


def test_house_wording():
    assert page.gate(PAGE) == []
    for word in ("Run in the lab", "beats", "Cribl", "DataBahn", "Bindplane"):
        assert word.lower() not in TEXT.lower(), word
    assert not re.search(r"\b\d+ of \d+ (checks|tests|runs) passed", TEXT)
    assert not re.search(r"[§→↑›]", TEXT)
    fonts = set(re.findall(r'font-family:\s*([^;}]+)', PAGE)) | set(re.findall(r"family=([A-Za-z+]+)", PAGE))
    assert {f.replace("+", " ") for f in re.findall(r"family=([A-Za-z+]+)", PAGE)} == {"Barlow", "Barlow Semi Condensed", "JetBrains Mono"}, fonts
    assert "Caveat" not in re.sub(r"<style>.*?</style>", "", PAGE, flags=re.S)
    for name in re.findall(r'src="(shots/[^"]+)"', PAGE):
        assert (OUT / name).is_file(), name


def test_the_quick_start_reads_correctly_with_no_choice_made():
    """Before any script runs, the page hides exactly what the default choices (the form, Check Point) exclude."""
    default = page.page_default(WT)
    assert default["method"] == "template-portal" and default["sources"] == ["csl-cef", m.CATCH_ALL]
    for mt in re.finditer(r"<([a-z]+)\b[^>]*?\sdata-when='([^']*)'( hidden)?", PAGE):
        cond = json.loads(html.unescape(mt.group(2)))
        assert m.applies(cond, default) == (mt.group(3) is None), cond
    shown = [s["id"] for s in WT["steps"] if not re.search(rf'id="q-{s["id"]}"[^>]* hidden', PAGE)]
    assert shown == ["before", "app", "template-deploy", "template-outputs", "content-hub", "abstract-settings", "abstract-destination",
                     "abstract-route", "verify"]
    assert PAGE.count("<details open") == 0, "every expander starts closed"
    assert "localStorage" in PAGE and re.search(r"try \{ return JSON\.parse\(localStorage", PAGE)


def test_form_fields_and_settings_are_all_documented():
    ui = json.loads((OUT / "files/createUiDefinition.json").read_text())
    tabs = page.form_tabs(ui)
    assert [t["tab"] for t in tabs] == ["Basics"] + [s["label"] for s in ui["parameters"]["steps"]]
    n = 0
    for t in tabs:
        for f in t["fields"]:
            n += 1
            assert f["label"] and f["default"], (t["tab"], f["name"])
            assert html.escape(page.clean(f["label"])) in PAGE, f["label"]
    stats = json.loads((REPO / "tools/sentinel_walkthrough/page_stats.json").read_text())
    assert n == stats["fields"] and n > 80
    for name in json.loads((OUT / "files/azuredeploy.json").read_text())["parameters"]:
        assert f"<code>{name}</code>" in PAGE, name
    for o in json.loads((OUT / "files/azuredeploy.json").read_text())["outputs"]:
        assert f"<code>{o}</code>" in PAGE, o


def test_per_vendor_files_are_filled_and_published():
    for c in WT["questions"][1]["choices"]:
        d = OUT / "files/assembled" / (c["value"] if c["value"] != m.CATCH_ALL else page.NO_VENDOR)
        for fid, meta in WT["files"].items():
            if meta.get("page_fills"):
                assert "__ABSTRACT_" not in (d / fid).read_text(), (c["value"], fid)
        if c["value"] != m.CATCH_ALL:
            rule = d / (f"rules/family/abstract-dcr-{c['family']}.template.json" if c["family_only"] else "abstract-dcr.template.json")
            flows = json.loads(rule.read_text())["resources"][0]["properties"]["dataFlows"]
            assert flows and len(flows) <= WT["assembly"]["limits"]["dataflows_per_rule"], c["value"]
    allowed = publish.DOCS_SITE_GLOBS["sentinel-walkthrough"]
    import fnmatch
    for p in OUT.rglob("*"):
        if p.is_file():
            rel = p.relative_to(OUT).as_posix()
            assert any(fnmatch.fnmatch(rel, g) for g in allowed), f"{rel} is not in the publish allowlist"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_page_js_builds_the_same_parameters_file_and_form_rows_as_the_model(tmp_path):
    cases = []
    for method, sources, opts in [("template-portal", ["csl-cef"], {}), ("template-cli", ["okta", "crowdstrike-fdr"], {"appMode": "CreateWithScript"}),
                                  ("bicep", [], {"installContentHub": True, "createDestination": True}),
                                  ("template-powershell", ["cisco-umbrella", "csl-cef"], {"appMode": "CreateWithScript", "installContentHub": True})]:
        a = copy.deepcopy(WT["default_answers"])
        a.update(method=method, sources=sources + [m.CATCH_ALL])
        a["options"].update(opts)
        cases.append({"answers": a, "file": m.params_file(a), "rows": [list(r) for r in page.form_rows(WT, a)]})
    data = json.loads(re.search(r'<script type="application/json" id="wt-data">(.*?)</script>', PAGE, re.S).group(1))
    js = (REPO / "tools/sentinel_walkthrough/applies.js").read_text() + (REPO / "tools/sentinel_walkthrough/page.js").read_text()
    harness = """
const data = %s, cases = %s;
const el = () => ({ textContent: "", hidden: false, addEventListener() {}, querySelector: () => el(), querySelectorAll: () => [], classList: { toggle() {} }, setAttribute() {}, getAttribute: () => null, close() {} });
globalThis.window = globalThis; globalThis.location = { hash: "" }; globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
globalThis.document = { getElementById: (id) => id === "wt-data" ? { textContent: JSON.stringify(data) } : id === "formset" || id === "chooser" ? null : el(), querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, body: { classList: { toggle() {} } } };
globalThis.addEventListener = () => {}; globalThis.scrollTo = () => {};
%s
const out = cases.map((c) => { window.SentinelPlaybook.set(c.answers); return { file: window.SentinelPlaybook.paramsFile(), rows: window.SentinelPlaybook.formRows().slice(data.base_rows.length) }; });
console.log(JSON.stringify(out));
""" % (json.dumps(data), json.dumps(cases), js)
    f = tmp_path / "h.js"
    f.write_text(harness)
    got = json.loads(subprocess.run(["node", str(f)], check=True, capture_output=True, text=True).stdout)
    for c, g in zip(cases, got):
        assert g["file"] == c["file"], c["answers"]["method"]
        assert g["rows"] == c["rows"], c["answers"]["method"]


def test_the_older_guides_link_to_the_playbook():
    for folder in ("sentinel-arm", "sentinel-manual", "sentinel-guide"):
        head = (REPO / "docs/public" / folder / "index.html").read_text()
        i = head.find("../sentinel-walkthrough/")
        assert i != -1, folder
        assert i < head.find("<h2") or folder == "sentinel-guide", folder
