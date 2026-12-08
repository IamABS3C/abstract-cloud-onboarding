"""The Sentinel setup playbook (docs/public/sentinel-walkthrough/index.html, tools/sentinel_walkthrough/page.py).

The page is a fresh build of the model; every step and file of the model appears on it; no command block or query is
printed without proof (a lab record in the source guide, or a passing run in proof.json keyed by the printed text);
wording the house rules ban is absent; the one flow reads correctly with no choice made; each method card shows its own
continuous list of steps; everything the former chapters and quick start said is still on the page; page.js and
model.py agree on the parameters file, the form fields and the step list; the three older guides link to it."""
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



def _seen(x, quote=True):
    """Text as the page shows it: escaped, then the house wording (page.customer_words) applied, as the build does."""
    return page._words(html.escape(x, quote=quote))

def test_the_page_is_a_fresh_build_of_the_model():
    ctx = page.Ctx(WT)
    assert page.final(ctx) == PAGE, "run: python -m tools.sentinel_walkthrough.page"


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
        if s["id"] in page.PAGE_HIDDEN_STEPS:   # kept in the model, off the page until its PowerShell is proven
            assert f'id="s-{s["id"]}"' not in PAGE, s["id"]
            continue
        assert f'id="s-{s["id"]}"' in PAGE, s["id"]
        if s["id"] != "verify":   # each numbered step is in the rail, linked
            assert f'href="#s-{s["id"]}"' in PAGE and f'data-step="{s["id"]}"' in PAGE, s["id"]
    for fid, meta in WT["files"].items():
        if page.NO_PS.search(fid):   # a PowerShell file: in the zip, not offered on the page
            assert fid not in PAGE, fid
            continue
        if meta.get("assembled"):
            assert html.escape(fid) in PAGE, fid
        else:
            assert f'href="files/{html.escape(fid)}"' in PAGE, fid
            assert (OUT / "files" / fid).is_file(), fid
    with zipfile.ZipFile(OUT / "files/abstract-sentinel-files.zip") as z:
        names = set(z.namelist())
    assert {f"{page.FOLDER}/{f}" for f, meta in WT["files"].items() if not meta.get("assembled")} <= names


def test_one_flow_choose_then_steps_then_check_then_reference():
    """The order of the page: a short title and one sentence, the method cards, the steps, Check it worked, the Reference."""
    order = [PAGE.index(x) for x in ('class="hero onehero"', 'id="chooser"', 'id="steps"', 'class="flow"', 'id="check"', 'id="reference"', "</main>")]
    assert order == sorted(order)
    cards = re.findall(r'<label class="card"><input type="radio" name="method" value="([a-z-]+)" data-hash="([a-z-]+)"( checked)?>', PAGE)
    assert [(c, h) for c, h, _ in cards] == [(x[0], x[1]) for x in T.CARDS] and 4 <= len(cards) <= 9   # 9 with the two menu installers (round 4A)
    assert [c for c, _, chk in cards if chk] == ["template-portal"] and PAGE.count('class="rec"') == 1
    assert PAGE.index('class="rec"') < PAGE.index('value="template-cli"')                 # Recommended sits on the form's card
    best = {w[0]: w[2] for w in T.WAYS}
    for meth, _h, title, line in T.CARDS:                                                  # each card says what its way is best for
        assert line == best[meth] and html.escape(title) in PAGE and f'<span class="cl">{html.escape(line)}</span>' in PAGE, title
    opts = PAGE.split('id="options"', 1)[1].split("</details>", 1)[0]                     # the second row: one closed Options line
    for name in ('name="source"', 'name="workspace"', 'name="opt"'):
        assert name in opts, name
    assert re.search(r'<details class="opts" id="options"><summary><b>Options</b><span id="optsum">Vendors: CEF sources · Workspace: create a new one · The template also: nothing extra</span>', PAGE)
    assert '<details class="refall">' in PAGE and "<details open" not in PAGE             # the Reference is closed by default
    groups = re.findall(r'<details class="qgroup" id="(r-[a-z]+)">', PAGE)
    assert groups == [g[0] for g in page.REF_GROUPS + page.WEB_REF_GROUPS]   # the web-only groups (round 4A) come last
    assert 'class="rail"' in PAGE and PAGE.count('class="nextlink"') == len(WT["steps"]) - 1 - len(page.PAGE_HIDDEN_STEPS)


def test_no_block_or_query_is_printed_without_proof():
    proof = blocks.load_proof()
    # The Reference's full queries (Every query, in full) are the deployed content, shown as installed, not commands to run.
    printed = {html.unescape(x) for x in re.findall(r"<pre><code>(.*?)</code></pre>", re.sub(r'<div class="codewrap kqlref">.*?</pre></div>', "", PAGE, flags=re.S), re.S)}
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
    # Barlow, Barlow Semi Condensed and JetBrains Mono NL (no ligatures), all from the files beside the page (brand audit item 22)
    faces = set(re.findall(r'@font-face\{font-family:"([^"]+)"', PAGE))
    assert faces == {"Barlow", "Barlow Semi Condensed", "JetBrains Mono NL"}, faces
    assert "fonts.googleapis.com" not in PAGE and "fonts.gstatic.com" not in PAGE
    assert '--mono:"JetBrains Mono NL"' in PAGE and PAGE.count("@font-face") == len(page.MONO_FILES) + len(page.BARLOW_FILES)
    for f in [*page.MONO_FILES.values(), *page.BARLOW_FILES.values(), *page.FONT_LICENCES]:
        assert (OUT / "fonts" / f).is_file(), f
        if f.endswith(".woff2"):
            assert f"url(fonts/{f})" in PAGE, f
    assert "Caveat" not in PAGE and 'data-theme="dark"' not in PAGE
    assert not re.search(r"#007a52|#3bf0b5", PAGE, re.I) and page.TEAL_TEXT in PAGE
    for name in re.findall(r'src="(shots/[^"]+)"', PAGE):
        assert (OUT / name).is_file(), name


def test_the_page_reads_correctly_with_no_choice_made():
    """Before any script runs, the page hides exactly what the default choices (the form, CEF sources) exclude."""
    default = page.page_default(WT)
    assert default["method"] == "template-portal" and default["sources"] == ["csl-cef", m.CATCH_ALL]
    for mt in re.finditer(r"<([a-z]+)\b[^>]*?\sdata-when='([^']*)'( hidden)?", PAGE):
        cond = json.loads(html.unescape(mt.group(2)))
        assert m.applies(cond, default) == (mt.group(3) is None), cond
    shown = [s["id"] for s in WT["steps"] if re.search(rf'<li class="fstep" id="s-{s["id"]}"(?![^>]* hidden)', PAGE)]
    assert shown == page.flow_ids(WT, default) == ["before", "app", "template-deploy", "template-outputs", "content-hub", "abstract-settings", "abstract-destination",
                                                   "abstract-route", "use-rules", "use-workbooks", "api-connector", "use-playbooks"]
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
    assert n == stats["fields"] and n > 70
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
        a["options"]["workspace"] = "existing" if method == "template-cli" else "new"
        cases.append({"answers": a, "file": m.params_file(a), "rows": [list(r) for r in page.form_rows(WT, a)], "base": page.base_rows(a),
                      "flow": page.flow_ids(WT, a), "summary": page.options_summary(WT, a)})
    for meth in page.CARD_METHODS:   # and the step list of every card, at the defaults and with every vendor
        for srcs in (["csl-cef"], [c["value"] for c in WT["questions"][1]["choices"] if c["value"] != m.CATCH_ALL]):
            a = copy.deepcopy(page.page_default(WT))
            a.update(method=meth, sources=srcs + [m.CATCH_ALL])
            cases.append({"answers": a, "file": m.params_file(a), "rows": [list(r) for r in page.form_rows(WT, a)], "base": page.base_rows(a),
                          "flow": page.flow_ids(WT, a), "summary": page.options_summary(WT, a)})
    data = json.loads(re.search(r'<script type="application/json" id="wt-data">(.*?)</script>', PAGE, re.S).group(1))
    js = (REPO / "tools/sentinel_walkthrough/applies.js").read_text() + (REPO / "tools/sentinel_walkthrough/page.js").read_text()
    harness = """
const data = %s, cases = %s;
const el = () => ({ textContent: "", hidden: false, addEventListener() {}, querySelector: () => el(), querySelectorAll: () => [], classList: { toggle() {} }, setAttribute() {}, getAttribute: () => null, close() {} });
globalThis.window = globalThis; globalThis.location = { hash: "" }; globalThis.history = { replaceState() {} }; globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
globalThis.document = { getElementById: (id) => id === "wt-data" ? { textContent: JSON.stringify(data) } : null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, body: { classList: { toggle() {} } } };
globalThis.addEventListener = () => {}; globalThis.scrollTo = () => {};
%s
const out = cases.map((c) => { window.SentinelPlaybook.set(c.answers); return { file: window.SentinelPlaybook.paramsFile(), rows: window.SentinelPlaybook.formRows(), base: window.SentinelPlaybook.baseRows(), flow: window.SentinelPlaybook.flow(c.answers), summary: window.SentinelPlaybook.summary(c.answers) }; });
console.log(JSON.stringify(out));
""" % (json.dumps(data), json.dumps(cases), js)
    f = tmp_path / "h.js"
    f.write_text(harness)
    got = json.loads(subprocess.run(["node", str(f)], check=True, capture_output=True, text=True).stdout)
    for c, g in zip(cases, got):
        assert g["file"] == c["file"], c["answers"]["method"]
        assert g["rows"] == c["rows"], c["answers"]["method"]
        assert g["base"] == c["base"], c["answers"]["method"]
        assert g["flow"] == c["flow"], c["answers"]["method"]
        assert g["summary"] == c["summary"], c["answers"]["method"]
    existing = next(c for c in cases if c["answers"]["options"]["workspace"] == "existing")["file"]["parameters"]
    assert existing["createWorkspace"] == {"value": False} and existing["workspaceName"]["value"].startswith("<")


def test_the_older_guides_link_to_the_playbook():
    for folder in ("sentinel-arm", "sentinel-manual", "sentinel-guide"):
        head = (REPO / "docs/public" / folder / "index.html").read_text()
        i = head.find("../sentinel-walkthrough/")
        assert i != -1, folder
        assert i < head.find("<h2") or folder == "sentinel-guide", folder


# ---------------------------------------------------------------------------------------------------------------------
# The brand review's classes (2026-12-03): each one a check, so it cannot come back
# ---------------------------------------------------------------------------------------------------------------------
FLOW_HTML = PAGE.split('id="reference"', 1)[0]
# what the reader reads before opening anything: the chooser and each step without its More detail
STEP_HEADS = "".join(re.findall(r'<li class="fstep".*?(?=<details class="more">|<p class="fnav">)', PAGE, re.S))
QUICK_TEXT = page.visible_text(PAGE.split('id="chooser"', 1)[1].split('id="steps"', 1)[0] + STEP_HEADS)


def test_no_reference_to_a_step_or_component_by_number():
    assert not re.search(r"\b(step|component)s? \d", TEXT, re.I)
    assert not re.search(r"\b5[ab]\b|command routes", TEXT)


def test_the_steps_the_rail_and_the_card_count_number_the_same_list():
    nums = re.findall(r'<li class="fstep" id="s-([a-z-]+)"[^>]*?( hidden)?><div class="fhead"><span class="fnum" aria-hidden="true">(\d*)</span>', PAGE)
    rail = re.findall(r'<li data-step="([a-z-]+)"[^>]*?( hidden)?><input[^>]*><a href="#s-[a-z-]+"><b>(\d*)</b>', PAGE)
    assert [(i, h, n) for i, h, n in nums] == [(i, h, n) for i, h, n in rail]
    visible = [n for _, h, n in nums if not h]
    assert visible == [str(i) for i in range(1, len(visible) + 1)]
    count = re.search(r'data-count-for="template-portal">(\d+)<', PAGE).group(1)
    assert count == str(len(visible) + 1)                                # the card counts Check it worked too


def test_headlines_name_their_section():
    assert re.search(r'<h2>Abstract Security for <span class="bar">Microsoft Sentinel</span></h2>', PAGE)
    assert 'Choose how you <span class="bar">set it up</span>' in PAGE
    assert 'Check it <span class="bar">worked</span>' in PAGE and '<span class="sh">Reference</span>' in PAGE
    assert PAGE.count(_seen(T.WHAT)) == 1                        # the one sentence under the title is not repeated
    shown = re.sub(r"<script\b.*?</script>|<dialog id=\"pbpanel\".*?</dialog>", "", PAGE, flags=re.S)
    assert shown.count("<h2") == 2                                      # the title, then Check it worked (not the Export PDF panel)
    n = len(page.flow_ids(WT, page.page_default(WT)))                   # Check it worked is the last numbered step
    assert f'<span class="fnum" id="checknum" aria-hidden="true">{n + 1}</span>' in PAGE and f'<b id="railcheck">{n + 1}</b>' in PAGE


def test_the_flow_uses_the_readers_words():
    # A file name is printed as it is, lanes/<vendor>.dataflow.json included: it is the name of the file in the zip.
    words = page.visible_text(re.sub(r'<a class="dl"[^>]*>[^<]*</a>', " ", PAGE.split('id="chooser"', 1)[1].split('id="steps"', 1)[0] + STEP_HEADS))
    assert not re.search(r"\blanes?\b|catch-all|data plane", words, re.I)
    assert "A family rule is a second Data Collection Rule" in TEXT
    assert "CEF sources selected (for example Check Point" in QUICK_TEXT
    assert "Check Point beside it" not in TEXT


def test_click_paths_are_chips_and_never_typed():
    assert not re.search(r"\s>\s|›", TEXT)
    assert PAGE.count('class="where inl"') > 100
    steps = {s["id"]: s for s in WT["steps"]}
    for click, paths in zip(steps["app"]["do"]["manual-portal"]["clicks"], steps["app"]["do"]["manual-portal"]["paths"]):
        assert paths == m.click_paths(click)
    assert steps["app"]["do"]["manual-portal"]["paths"][0] == [["Entra ID", "App registrations", "New registration"]]
    assert '<span>Entra ID</span><span class="sep" aria-hidden="true"></span><span>App registrations</span>' in PAGE


def test_done_when_keeps_source_capitals():
    dones = re.findall(r'<p class="qdone"><b>Done when</b> (.*?)</p>', PAGE, re.S)
    assert len(dones) > 60
    for d in dones:
        first = "" if re.match(r"\s*(<span[^>]*>)*<code>", d) else re.sub(r"<[^>]+>", "", d).strip()[:1]
        assert not first.islower() or re.match(r"[a-z][\w-]*[._]", re.sub(r"<[^>]+>", "", d).strip()), d[:60]
    assert "Certificates &amp; secrets" in PAGE and "certificates &amp; secrets lists" not in PAGE


def test_the_files_have_one_home():
    with zipfile.ZipFile(OUT / "files/abstract-sentinel-files.zip") as z:
        assert {n.split("/", 1)[0] for n in z.namelist()} == {page.FOLDER}
    before = PAGE.split('id="s-before"', 1)[1].split('<li class="fstep"', 1)[0]
    assert 'href="files/abstract-sentinel-files.zip"' in before and f"./{page.FOLDER}" in before
    assert f"DL=./{page.FOLDER} " in html.unescape(PAGE)                  # the commands read the same folder
    assert 'href="files/createUiDefinition.json"' not in FLOW_HTML.split('id="check"', 1)[0]   # the steps never send a form user to the form file
    settings = PAGE.split('id="s-abstract-settings"', 1)[1].split('<details class="more">', 1)[0]
    assert "Collect the six destination values" in settings and settings.count("<b>") >= 8 and "You have all six values." in settings
    for label in ("Client ID", "Client Secret Value", "Application Tenant ID", "Data Collection Rule ID", "Data Collection Endpoint", "Log Stream Name"):
        assert f"<b>{label}</b>" in settings, label
    app = PAGE.split('id="s-app"', 1)[1].split('id="s-keyvault"', 1)[0]
    assert "Enterprise applications" in app and "Object ID" in app


def test_css_rules_of_the_look():
    css = (REPO / "tools/sentinel_walkthrough/page.css").read_text()
    assert ".onehero h2,.onehero h2 .bar,.chead h2,.chh,.refall>summary .sh{line-height:1.06}" in css
    assert ".facts.big6 .big,.facts .big{color:var(--ink)}" in css
    assert all(float(x) >= 11 for x in re.findall(r"(?:font(?:-size)?:[^;}]*?)(\d+(?:\.\d+)?)px", css)), "nothing under 11px"
    for rule in (".fnum{display:grid;place-items:center;width:72px;height:72px;background:var(--ink);color:#fff;font:800 44px/1 var(--display)}",
                 ".cards{display:grid;grid-template-columns:repeat(5,minmax(0,1fr))", ".pick em,.st .tag{font-size:11px}", 'font-feature-settings:"calt" 0'):
        assert rule in css, rule


# ---------------------------------------------------------------------------------------------------------------------
# The fact check's classes (2026-12-03): generated from the code, never typed
# ---------------------------------------------------------------------------------------------------------------------
TEMPLATE = json.loads((OUT / "files/azuredeploy.json").read_text())


def test_resource_counts_per_module_come_from_the_template():
    want = page.module_counts(TEMPLATE)
    shown = {html.unescape(n): int(c) for n, c in re.findall(r'<span>([^<]+)</span><span class="qcount">(\d+) resources', PAGE)}
    assert shown == want
    nested = {r["name"]: r for r in TEMPLATE["resources"] if r["type"] == "Microsoft.Resources/deployments"}
    assert want["abstract-sentinel-content-hub"] == len(nested["abstract-sentinel-content-hub"]["properties"]["template"]["resources"]) == 3
    assert want["abstract-sentinel-destination"] == len(nested["abstract-sentinel-destination"]["properties"]["template"]["resources"]) == 4
    creates = PAGE.split('id="arm-creates"', 1)[1].split('id="arm-outputs"', 1)[0]
    assert "unused-key-vault" not in creates and "abskvs-&lt;hash&gt;, or keyVaultName" in creates
    hub = creates.split("abstract-sentinel-content-hub</span>", 1)[1].split("</details>", 1)[0]
    assert "Installs the Microsoft solution of each selected vendor" in hub and "content package" not in hub


def test_form_defaults_are_read_from_the_form():
    ui = json.loads((OUT / "files/createUiDefinition.json").read_text())
    fields = {f["name"]: f for t in page.form_tabs(ui) for f in t["fields"]}
    assert fields["lakeCategories"]["default"] == "network"
    assert fields["asimSchemas"]["default"].startswith("AuditEvent") and fields["asimSchemas"]["default"].count(",") == 7
    for name, f in fields.items():
        assert f["default"].strip(" ,"), name
        assert not re.search(r"^[ ,]*$|, ,", f["default"]), (name, f["default"])
    assert not re.search(r'<td data-l="Default">(?:<code>)?[\s,]*(?:</code>)?</td>', PAGE)


def test_opt_in_parts_name_their_own_parameter():
    steps = {s["id"]: s for s in WT["steps"]}
    for sid, param in (("app", "appMode"), ("content-hub", "installContentHubSolutions"), ("abstract-destination", "createAbstractDestination")):
        assert steps[sid]["template_does"]["main"] == param and param in TEMPLATE["parameters"]
        head = PAGE.split(f'id="optin-{sid}"', 1)[1].split("</summary>", 1)[0]
        assert f'<span class="qcount">{param}</span>' in head, sid
    arm_part = PAGE.split('id="arm-optins"', 1)[1].split('id="r-vendors"', 1)[0]
    # Round 3: a new workspace no longer needs a second run (the template waits for Sentinel's tables).
    assert "takes you from an empty resource group" not in PAGE and "one deployment registers the app" in arm_part
    assert "run twice on a new workspace" not in PAGE


def test_installed_by_follows_the_content_hub_record():
    rec = json.loads(page.HUB_RECORD.read_text())["lanes"]
    ctx = page.Ctx(WT)
    for h in WT["content_hub"]:
        if not h or not h.get("solutions"):
            continue
        by = html.unescape(page.hub_by(ctx, h))
        ids, gap = rec[h["option"]]["contentIds"], rec[h["option"]]["gap"]
        assert ("the template" in by.lower()) == bool(ids), h["option"]
        assert ("you, from Content hub" in by or "You, from Content hub" in by) == bool(gap), h["option"]
        assert page.hub_by(ctx, h) in PAGE
    appliances = next(h for h in WT["content_hub"] if h and h["option"] == "syslog-appliances")
    assert html.unescape(page.hub_by(ctx, appliances)) == "The template, when you choose it"   # Sophos XG and Veeam now have ids


def test_no_stale_names_and_no_double_escaping():
    for word in ("Netskope", "abstract-dcr-main", "12.2", "12.4"):
        assert word not in TEXT, word
    assert "&lt;code&gt;" not in PAGE and "&amp;lt;" not in PAGE and "&lt;b&gt;" not in PAGE
    assert "abstract-dcr-<family>" not in re.sub(r"<(script|pre|code)\b.*?</\1>", "", PAGE, flags=re.S)   # always escaped in text
    assert "a minute or two" not in TEXT and "Allow up to 20 minutes" not in TEXT and "Validation sends one test record" not in TEXT
    choices = {c["value"]: c for c in WT["questions"][1]["choices"]}
    assert not choices["asim-dhcp"]["store_raw_events"] and not choices["asim-user-management"]["store_raw_events"]


def test_recorded_proofs_point_at_their_evidence():
    feats = json.loads((REPO / "tools/sentinel_walkthrough/proof.json").read_text())["features"]
    dest = feats["createAbstractDestination"]
    assert dest["status"] == "passed" and (REPO / dest["evidence"]).is_file()
    assert (REPO / dest["evidence_family_and_script"]).is_file()
    assert dest["not_proven"] == [] and (REPO / dest["evidence_rerun"]).is_file()   # the rerun update, lab evidence 210
    steps = {s["id"]: s for s in WT["steps"]}
    assert "one for each family rule" in steps["abstract-destination"]["template_does"]["what"] and "designed to" not in TEXT


# ---------------------------------------------------------------------------------------------------------------------
# Public site, scenarios, destinations, field text (owner's additions, 2026-12-03)
# ---------------------------------------------------------------------------------------------------------------------
def test_every_link_is_relative_or_on_an_allowed_public_host():
    from urllib.parse import urlparse, unquote
    css_page = re.sub(r"<pre>.*?</pre>", "", PAGE, flags=re.S)   # parse_url( in a query is KQL, not a CSS url()
    refs = re.findall(r'(?:href|src)="([^"]+)"', PAGE) + re.findall(r"url\(([^)]+)\)", css_page)
    assert len(refs) > 500
    from tools.templates import homes
    mirror = f"{homes.RAW_HOST}/{homes.DESTINATIONS}/{homes.BRANCH}/"   # the solution's public home (homes.json)
    for r in refs:
        r = html.unescape(r)
        if r.startswith("#"):
            continue
        u = urlparse(r)
        if not u.scheme and r == "../sentinel-discovery/":   # the one sibling package the Reference links
            assert (OUT.parent / "sentinel-discovery/index.html").is_file(), r
            continue
        if not u.scheme:
            assert not r.startswith(("/", "..", "~")) and "Users/" not in r, r
            target = OUT / unquote(r.split("#")[0])
            assert target.is_file(), f"{r} is not beside the page"
            continue
        assert u.scheme == "https" and u.netloc in page.ALLOWED_HOSTS, r
        if u.netloc == "portal.azure.com":   # the Deploy to Azure button loads the template and the form from the public mirror
            loaded = [unquote(x) for x in re.findall(r"https%3A%2F%2F[^/]+", r)]
            assert len(loaded) == 2 and all(x.startswith(mirror) for x in loaded), r
    for bad in ("claude.ai", "github.com/IamABS3C/abstract-cloud-onboarding", "localhost", "file://"):
        assert bad not in PAGE, bad
    allowed = publish.DOCS_SITE_GLOBS["sentinel-walkthrough"]
    import fnmatch
    for r in {html.unescape(x).split("#")[0] for x in refs if not urlparse(html.unescape(x)).scheme and not x.startswith("#")} - {"../sentinel-discovery/"}:
        assert any(fnmatch.fnmatch(unquote(r), g) for g in allowed), f"{r} would not be published"


def test_scenarios_and_destination_count_are_on_the_page():
    arm_view = PAGE.split('id="arm-scenarios"', 1)[1].split('id="r-microsoft"', 1)[0]
    for sid, title, short, points in T.SCENARIOS:
        assert f'id="sc-{sid}"' in arm_view and html.escape(title) in arm_view, sid
        assert len(points) >= 2
    assert len(T.SCENARIOS) == 8 and 'href="#arm-scenarios"' in FLOW_HTML and 'href="#connect-count"' in FLOW_HTML
    connect = PAGE.split('id="connect-count"', 1)[1].split('id="r-scenarios"', 1)[0]
    order = [e for e in WT["param_map"] if e["parameter"] == "laneFamilies"][0]["family_order"]
    rules = re.findall(r'<td data-l="Its rule"><code>([^<]+)</code>', connect)
    assert rules == ["abstract-dcr"] + [f"abstract-dcr-{f}" for f in order]
    for c in WT["questions"][1]["choices"]:   # every vendor is in the row of the rule it can run on
        if c["value"] != m.CATCH_ALL:
            assert html.escape(c["label"]) in connect, c["value"]
    lim = WT["assembly"]["limits"]
    assert f"{lim['dataflows_per_rule']} dataflows" in connect and f"{lim['transform_chars']:,} characters" in connect
    assert T.MS_LIMITS[1] in connect and "pipeline-vendors" not in PAGE
    assert "takes you from" not in TEXT


def test_each_form_field_reads_what_change_when_default_consequence():
    ui = json.loads((OUT / "files/createUiDefinition.json").read_text())
    for t in page.form_tabs(ui):
        for f in t["fields"]:
            assert f["what"] and f["when"] and f["consequence"] and f["default"], (t["tab"], f["name"])
            assert not f["name"].endswith("Block")
            assert not re.search(r"\blanes?\b|catch-all|\bdata plane\b", f["what"] + f["when"] + f["consequence"]), f["name"]
    form = PAGE.split('id="arm-form"', 1)[1].split('id="arm-first"', 1)[0]
    assert form.count("<b>When to change it</b>") == json.loads((REPO / "tools/sentinel_walkthrough/page_stats.json").read_text())["fields"]


def test_the_reasons_for_a_family_rule_match_the_code():
    """Row 46: the template counts dataflows at deployment, characters only when it is built. Row 47: a vendor that runs
    only on a family rule stops the deployment unless its family is chosen."""
    bicep = (REPO / "templates/azure/azure-destination-sentinel-solution/main.bicep").read_text()
    gen = (REPO / "tools/sentinel-solution/lanes/scripts/gen_lanes.py").read_text()
    assert "dataflows; Azure allows 20" in bicep and "more than 20 dataflows" in bicep     # counted at deployment
    assert "15360" not in bicep and "15,360" not in re.sub(r"@description\('.*?'\)", "", bicep, flags=re.S) and "LIMIT = 15360" in gen
    line = next(ln for ln in bicep.splitlines() if ln.startswith("var checkedNativeFlows"))
    assert "familyOnlyOff" in line and "fail(" in line                                      # the deployment stops
    connect = page.visible_text(PAGE.split('id="connect-count"', 1)[1].split('id="r-scenarios"', 1)[0])
    assert "checked when the template is built" in connect and "not counted at deployment" in connect
    only = [c["label"] for c in WT["questions"][1]["choices"] if c.get("family_only")]
    assert len(only) == 6 and all(x in connect for x in only) and "or the deployment stops" in connect
    assert T.RAW_NOT_NEEDED["asim-user-management"] != T.RAW_NOT_NEEDED["asim-dhcp"] and "Oracle" in T.RAW_NOT_NEEDED["asim-user-management"]


# ---------------------------------------------------------------------------------------------------------------------
# One guided flow (owner, 2026-12-03): pick a method at the top, then the steps for that method only
# ---------------------------------------------------------------------------------------------------------------------
EVERY_SOURCE = [c["value"] for c in WT["questions"][1]["choices"]]


def _answers(meth, sources=None, **opts):
    a = copy.deepcopy(page.page_default(WT))
    a["method"] = meth
    if sources is not None:
        a["sources"] = sources
    a["options"].update(opts)
    return a


def test_no_quick_start_or_full_playbook_toggles():
    text = TEXT.lower()
    for word in ("quick start", "full playbook", "chapter 0"):
        assert word not in text, word
    markup = PAGE.split("</head>", 1)[1]
    for cls in ('class="view"', "data-view=", 'class="wrap tabs-main"', "modebtn", 'class="jumpnav"', 'id="backpill"', 'id="view-quick"', 'class="stagenum"'):
        assert cls not in markup, cls


@pytest.mark.parametrize("meth", page.CARD_METHODS)
def test_each_method_shows_a_continuous_numbered_list(meth):
    """Rendered for a reader who picked this card: the shown steps are numbered 1 to N with no gap, and are exactly flow_ids."""
    a = _answers(meth)
    out = page.render(page.Ctx(WT, answers=a))
    shown = re.findall(r'<li class="fstep" id="s-([a-z-]+)"(?![^>]* hidden)[^>]*><div class="fhead"><span class="fnum" aria-hidden="true">(\d+)</span>', out)
    assert [i for i, _ in shown] == page.flow_ids(WT, a) and len(shown) >= 5
    assert [n for _, n in shown] == [str(i) for i in range(1, len(shown) + 1)]
    for sid, _ in shown:   # each shown step has a way through it for this method, not only a title
        li = out.split(f'id="s-{sid}"', 1)[1].split('<details class="more">', 1)[0].split('<p class="fnav">', 1)[0]
        body = li.split('<div class="fbody">', 1)[1]
        visible = re.sub(r"<(\w+)\b[^>]*\shidden[^>]*>.*?</\1>", "", body, flags=re.S)
        assert re.search(r"<li>|<pre>|<table|qdone", visible), (meth, sid)


def test_every_step_appears_under_at_least_one_method():
    variants = [dict(), dict(appMode="CreateWithScript", installContentHub=True, createDestination=True), dict(workspace="existing")]
    seen = set()
    for meth in page.CARD_METHODS:
        for srcs in (None, EVERY_SOURCE):
            for o in variants:
                seen |= set(page.flow_ids(WT, _answers(meth, srcs, **o)))
    assert seen | {"verify"} | page.PAGE_HIDDEN_STEPS == {s["id"] for s in WT["steps"]} and not seen & page.PAGE_HIDDEN_STEPS
    assert 'id="check"' in PAGE and 'id="s-verify"' in PAGE.split('id="check"', 1)[1]   # verify is Check it worked, after the last step


def test_each_step_comes_after_what_it_needs():
    for meth in page.CARD_METHODS:
        ids = page.flow_ids(WT, _answers(meth, EVERY_SOURCE))
        for s in WT["steps"]:
            if s["id"] not in ids:
                continue
            needs = (s.get("needs_by_method") or {}).get(meth, s.get("needs") or [])
            for n in needs:
                if n in ids:
                    assert ids.index(n) < ids.index(s["id"]), (meth, s["id"], n)


def test_a_link_can_open_a_method_and_old_anchors_still_land():
    js = (REPO / "tools/sentinel_walkthrough/page.js").read_text()
    assert "replaceState" in js and "byHash[h]" in js
    data = json.loads(re.search(r'<script type="application/json" id="wt-data">(.*?)</script>', PAGE, re.S).group(1))
    assert data["cards"] == {x[0]: x[1] for x in T.CARDS}
    # 2026-12-05 guides v2: the methods that lost their cards open the card that replaced them, by saved choice and by link
    assert data["old"] == T.OLD_METHODS and set(data["old"].values()) <= set(data["cards"])
    assert data["oldHash"] == T.OLD_HASHES and set(data["oldHash"].values()) <= set(data["cards"])
    assert "D.oldHash" in js
    for old, new in data["moved"].items():
        assert f'id="{new}"' in PAGE, (old, new)
        assert f'id="{old}"' not in PAGE, old


# Text the old page held that the one flow drops on purpose: navigation, chapter and stage framing, and four sentences
# whose only change is where they point. Every other fragment of the old page must still be on the page.
REMOVED = {
    # navigation and labels of the views, tabs and stages that no longer exist
    "Back to the quick start", "Quick start · Microsoft Sentinel", "If the template does this step", "If you do it yourself", "Sign in and settings",
    "Azure CLI and PowerShell", "Azure CLI · PowerShell · Bicep", "Form · Azure CLI · PowerShell · Bicep", "Form · Azure CLI · PowerShell · Bicep · Portal",
    "Portal · Azure CLI · PowerShell", "2 Write the parameters file", "3 Preview the changes", "4 Deploy the template", "Build the Azure side",
    "Data collection rules", "Each content item by hand is in", "After the Deploy to Azure form: collect the six values", "This step uses the Azure CLI.",
    "chapter 01, Deploy with ARM", "chapter 02, Sources and tables", "chapter 05, Connect Abstract", "Scenarios, in chapter 01",
    "How many destinations, in chapter 05", "Microsoft's documentation, and", "In Microsoft Sentinel, Logs.",
    # chapter and part ledes that framed the chapters
    "Every component created one at a time, in the Azure portal, with the Azure CLI or with Azure PowerShell.",
    "Every file in this guide with what it is and where it goes, and every setting of the template.",
    "Every vendor option, the Microsoft table it fills, its lane family and the Content hub solution that reads it.",
    "Get the template, write the parameters file, preview, deploy.", "One query for each table you chose, and the error table that shows rows Azure refused.",
    "Roles, the resource group and the Abstract app.", "The same content, created one item at a time.", "The same deployment by Azure CLI, PowerShell and Bicep",
    "The parser, analytics rules, workbooks, hunting queries, the data connector tile, the playbooks and the one API key they share.",
    "The settings file with where each value is in the portal, the destination three ways, and the routes.",
    # each quick start stage's Done when: the steps inside it carry their own
    "You are signed in with the rights the setup needs, and the Abstract app exists or the template is set to register it.",
    "The rule abstract-dcr exists with its tables, and you have the endpoint, the rule ID and the stream name.",
    "Microsoft Sentinel shows the Abstract parser, rules, hunting queries and workbooks you chose.",
    "Abstract shows the destination after Validate passes, and each source is routed to it.",
}
REMOVED_PREFIX = (   # long ledes, matched by their start
    "Storing each event once, Microsoft's ASIM tables, the data lake and table plans", "The Deploy to Azure form tab by tab with every field, the same deployment",
    "Quick start · ",
    # the one sentence about tabs that no longer exist; the sentence after it moved whole to Before you start, More detail
    "Each step opens to three tabs: the Azure portal, the Azure CLI and Azure PowerShell.",
    # the old chooser lead; its second and third sentences are kept whole under Options
    "Pick how you deploy and which vendors you send.",
)
PS_REMOVED = {   # pieces of PowerShell sentences, rows and Done whens split off by markup; off the page with PowerShell
    "), after the settings block.", "Data connectors then lists it", "No portal form takes the full body:", "The Az module, or Cloud Shell.",
    "Five lines print: the four values of the Azure CLI tab's files and the stream name. Take the secret value from Key Vault in the portal.",
    "prints a date one year from today, and", "prints today's date.", "Only with Run the Sentinel discovery inventory",
    "The read-only Sentinel inventory kit's script, which the by-hand discovery step runs as you.",
}
REWORDED = {   # old fragment -> the new one: only the pointer changed
    # round 4: the manual-guide picture was retaken on a lab whose rules were turned on
    "Analytics: the six Abstract rules, installed and Disabled.":
        "Analytics: the six Abstract rules, installed.",
    # round 4: running a playbook by hand also needs the role (Sentinel refused runPlaybook without it, lab evidence 241)
    # 2026-12-08: the form now skips the playbook automation rules without the role, and can grant it.
    "Only when the playbook automation rules are installed. Grant it about ten minutes before the deployment.":
        "Microsoft Sentinel, so it can start a playbook from an automation rule or when you run one on an incident. The form can grant it (Playbooks tab). Without it, the form leaves out the two playbook automation rules and says so. From a command line or the installer, the deployment ends Failed: the one part that fails is abstract-sentinel-playbook-automation, and everything else, the playbooks included, is created. Grant the role and deploy again, or deploy again with deployPlaybookAutomationRules set to false. Without it, running a playbook by hand stops with 'Missing required permissions for Microsoft Sentinel on the playbook resource'. A new grant takes about ten minutes to apply.",
    "With all three on, a deployment (run twice on a new workspace, as the last part of this chapter describes) registers the app, installs the solutions and creates the destinations, one for each rule. The identity that registers the app must exist first.":
        "With all three on, one deployment registers the app, installs the solutions and creates the destinations, one for each rule. Create the identity that registers the app before you deploy.",
    "Built from the choices at the top of the quick start. Replace each value in angle brackets.":
        "Built from your choices at the top of this page. Replace each value in angle brackets.",
    # 2026-12-08: the Reference has its own section on updating, removing and uninstalling, with what each keeps.
    "A redeploy deletes no Azure resource. Remove a family rule or a playbook you no longer want by hand. What a rerun writes again is listed under Scenarios, in chapter 01.":
        "To update, remove an item or uninstall, see Update, change or remove in the Reference. It says what each one keeps.",
}


def _fragments(doc: str) -> set[str]:
    t = re.sub(r"<(script|style)\b.*?</\1>", " ", doc, flags=re.S)
    return {re.sub(r"\s+", " ", html.unescape(x)).strip() for x in re.split(r"<[^>]+>", t)} - {""}


DISCOVERY_REMOVED = set(json.loads((REPO / "tools/templates/tests/fixtures/sentinel_walkthrough_discovery_removed.json")
                                   .read_text(encoding="utf-8"))["fragments"])


# 2026-12-04 renames (brand audit items 4, 5, 14, 16, the corrected Content hub names) and the three PowerShell fixes
# the Cloud Shell proof found: an old fragment counts as kept when its renamed text is on the page.
RENAMES = [
    ("Abstract Security (Security Data Pipeline)", "Abstract Security"),
    ("Abstract - Tag & prioritize Abstract-originated incidents", "Abstract Security - Label Abstract incidents"),
    ("Tag & prioritize Abstract-originated incidents", "Abstract Security - Label Abstract incidents"),
    ("Abstract - Daily value & reduction summary", "Abstract Security - Daily volume and aggregation summary"),
    ("Daily value & reduction summary", "Daily volume and aggregation summary"),
    ("Abstract - ", "Abstract Security - "),
    ("tag and prioritise Abstract incidents", "label Abstract incidents"), ("the tag-and-prioritise", "the labelling"),
    ("Zscaler Internet Access CCF", "Zscaler Internet Access"),
    ("-SignInName (Get-AzContext).Account.Id", "-ObjectId (Get-AzADUser -SignedIn).Id"),
    ("-Scope $WsId | Out-Null }", "-Scope $WsId -ObjectType ServicePrincipal | Out-Null }"),
    (".Outputs.abstractDestination.Value ", ".Outputs.abstractDestination.Value.ToString() "),
    ("the two workbooks", "the workbook"), ("the tag automation rule", "the label automation rule"), ("The tag automation rule", "The label automation rule"),
    ("ISC Bind: the template, when you choose it; Sophos XG Firewall, Veeam App: you, from Content hub", "The template, when you choose it"),
    ("Also install each selected vendor's Microsoft solution from Content hub", "Also install each selected vendor's Microsoft solutions from Content hub"),
    ("workbooks, with 4 hunting queries", "workbooks, linked to each other, and 4 hunting queries"),
    ("Vendors with no recorded Content hub solution (AWS VPC Flow Logs; Sophos XG and Veeam of the Syslog appliances; the three ASIM routes) are listed in the output contentHubSkippedLanes.",
     "Vendors with a solution that is not in the Content hub catalog (AWS VPC Flow Logs) and the three ASIM routes are listed in the output contentHubSkippedLanes; their other solutions still install."),
    ("The deployment installs, from Content hub, the Microsoft solution of every vendor you selected, after the tables exist: its connector page, analytics rule templates, hunting queries, workbooks and parsers. It creates no Data Collection Rule, table or polling connector, so Abstract stays the one path for that data.",
     "The deployment installs, from Content hub, the Microsoft solution of every vendor you selected and the solutions whose analytics rules read that vendor's table, after the tables exist: their connector pages, analytics rule templates, hunting queries, workbooks and parsers. It creates no Data Collection Rule, table or polling connector, so Abstract stays the one path for that data."),
    ("Installed by default unless you clear it: the three playbooks (Logic Apps with a Sentinel connection) and the tag-and-prioritise automation rule (off).",
     "Installed by default unless you clear it: the three playbooks, Abstract Security - Enrich Incident (Logic App Abstract-Enrich-Incident), Abstract Security - ASTRO Verdict (Logic App Abstract-Verdict) and Abstract Security - Tune at Source (Logic App Abstract-Tune-At-Source), each with a Sentinel connection, and the automation rule Abstract Security - Label Abstract incidents (off)."),
]


# Pieces of renamed text that markup split into fragments, and lists that changed shape with the renames.
RENAMED_PIECES = {"Content hub solution",   # the column is now Content hub solutions, one per line
                  # the identity's command block moved to its own step, Create the identity that registers the app
                  "Create the identity and grant the permission once, from a shell where the settings of Before you start are set:",
                  "Create a user-assigned managed identity and grant it the Microsoft Graph application permission Application.ReadWrite.All. A Global Administrator or Privileged Role Administrator grants it once. The identity can add a credential to any app, so remove the permission after onboarding.",
                  # the workbook's eight tabs are now all named
                  "One workbook with tabs for overview, sources and coverage, data health, security activity, detections and response, and cost and volume.",
                  "' tile in Microsoft Sentinel", "The 'Abstract Security (Security Data Pipeline)", "You, from Content hub",
                  "Zscaler Internet Access CCF", "ISC Bind, Sophos XG Firewall, Veeam App with its own data connector",
                  "Installed by default unless you clear it: the three playbooks (Logic Apps with a Sentinel connection) and the tag-and-prioritise automation rule (off)."}
OLD_PS = re.compile(r"PowerShell|\.ps1\b|New-Az|Get-Az|\$Kv[A-Z]")


def renamed(f: str) -> str:
    for a, b in RENAMES:
        f = f.replace(a, b)
    return f


ROUND3_REWORDED = {   # 2026-12-04 round 3: replaced on purpose (one run on a new workspace, the retrying grant, the customer words)
    "A route into one of Microsoft Sentinel's own tables (CommonSecurityLog, the ASIM tables) needs that table to exist, and Microsoft Sentinel creates them shortly after it is switched on. On a new workspace, deploy, then deploy again with the same inputs once the tables exist: in the portal, open the deployment and select Redeploy. A rerun with the same inputs succeeds: the rule keeps its ID and the app script reuses its own app. With keyVaultMode Create or Existing it writes a new version of the key. If the first run reports InvalidOutputTable, that is this case.",
    "DCR_ID=$(az monitor data-collection rule show -g \"$RG\" -n \"$DCR\" --query id -o tsv) SP_OID=$(az ad sp list --display-name \"$APP_NAME\" --query \"[0].id\" -o tsv) az role assignment create --assignee-object-id \"$SP_OID\" --assignee-principal-type ServicePrincipal \\ --role \"Monitoring Metrics Publisher\" --scope \"$DCR_ID\" -o none",
    "Data Collection Rule, plus one per vendor family you split off",
    "This table has no column that marks Abstract's rows; the tile's query checks only that the vendor table route is deployed. Rows from Microsoft's own connector for this vendor are counted too.",
    "WS_ID=$(az monitor log-analytics workspace show -g \"$RG\" -n \"$WS\" --query id -o tsv) ASI_OID=$(az ad sp show --id 98785600-1bb7-4fb9-b9fa-19afe2c8a360 --query id -o tsv) # Azure Security Insights az role assignment create --assignee-object-id \"$ASI_OID\" --assignee-principal-type ServicePrincipal \\ --role \"Microsoft Sentinel Automation Contributor\" --scope \"/subscriptions/$SUB/resourceGroups/$RG\" -o none ABSTRACT_VENDOR_ACCOUNT_ID=<abstract-tenant-id>; KV_SECRET_URI=<secret-uri-or-empty> RGP=\"$ARM/subscriptions/$SUB/resourceGroups/$RG/providers\" for p in Abstract-Enrich-Incident Abstract-Verdict Abstract-Tune-At-Source; do az rest --method put --url \"$RGP/Microsoft.Web/connections/azuresentinel-$p?api-version=2016-06-01\" --body @\"$(fill playbook-$p.connection.json)\" -o none az rest --method put --url \"$RGP/Microsoft.Logic/workflows/$p?api-version=2017-07-01\" --body @\"$(fill playbook-$p.workflow.json)\" -o none PID_=$(az rest --method get --url \"$RGP/Microsoft.Logic/workflows/$p?api-version=2017-07-01\" --query identity.principalId -o tsv) az role assignment create --assignee-object-id \"$PID_\" --assignee-principal-type ServicePrincipal \\ --role \"Microsoft Sentinel Responder\" --scope \"$WS_ID\" -o none done",
    "with the list of your vendor table routes, for example",
    "workbooks, with 4 hunting queries",
}
ROUND6_FALLBACK = {   # 2026-12-05 round 6: the Store each event once checkbox became the Fallback table choice (whenNeeded)
    "(keep events a vendor table or ASim table stores out of AbstractEventLogs_CL)",
}
ROUND5_FOUR_WORKBOOKS = {   # 2026-12-05 round 5: the one tabbed workbook became four linked workbooks, each with its own file and fixed name
    ": Abstract Security for Microsoft Sentinel",
    ":paste the filled file, then",
    "A Sentinel workbook that charts what Abstract sends: volume by source, severity and findings.",
    "Display name, category and version of the Abstract workbook.",
    "My workbooks lists the workbook and it opens on your workspace.",
    "The Abstract workbook",
    "The display name to save the workbook as.",
    "The workbook Abstract Security for Microsoft Sentinel (serialized data). Holds __WORKSPACE_RESOURCE_ID__, which the guide's fill helper replaces.",
    'WS_ID=$(az monitor log-analytics workspace show -g "$RG" -n "$WS" --query id -o tsv) az monitor app-insights workbook create -g "$RG" -n "$(uuidgen | tr A-Z a-z)" -l "$LOCATION" --kind shared --category sentinel \\ --display-name "Abstract Security for Microsoft Sentinel" --version 1.0 --source-id "$WS_ID" \\ --serialized-data @"$(fill workbook-abstract.json)" -o none',
    "workbook-abstract.json",
    "workbook-abstract.meta.json",
}


def test_everything_the_chapters_and_quick_start_said_is_still_on_the_page():
    """Compares text, fragment by fragment, with the page as it was before the one flow. The quick start reworded a few
    terms (lane, catch-all, data plane) that the chapters kept, so both sides are compared through quick_terms. Round 3 put
    the same customer words on the whole page (page.CUSTOMER_WORDS), so both sides go through that pass too."""
    old = json.loads((REPO / "tools/templates/tests/fixtures/sentinel_playbook_text_before_one_flow.json").read_text())["fragments"]
    norm_a = lambda x: page.quick_terms(page.customer_words(html.escape(x, quote=False)))  # noqa: E731
    norm_b = lambda x: page.customer_words(page.quick_terms(html.escape(x, quote=False)))  # noqa: E731
    frags = _fragments(PAGE)
    new = {norm_a(x) for x in frags} | {norm_b(x) for x in frags}

    class _Norm:   # an old fragment is kept when it matches under either order of the two word passes
        def __call__(self, x):
            return norm_a(x)
    norm = _Norm()
    ps_blocks = {re.sub(r"\s+", " ", b["code"]).strip() for b in blocks.code_blocks(WT) if b["kind"] == "powershell"}
    hidden_steps = " ".join(re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", json.dumps(s)))) for s in WT["steps"] if s["id"] in page.PAGE_HIDDEN_STEPS)
    lost = []
    # The 2026-12-03 ARM form audit shortened the form's tooltips and the template's parameter descriptions to about 450
    # characters; the page quotes both, so their old long sentences are gone and their facts are in the shorter text,
    # an option's description or a line beside the control. Listed, not waived: a new loss still fails.
    audit = set(json.loads((REPO / "tools/templates/tests/fixtures/sentinel_playbook_text_audit_2026_12_03.json").read_text())["fragments"])
    # 2026-12-05 guides v2: four method cards; the folded-away methods' own text is listed in this fixture.
    audit |= set(json.loads((REPO / "tools/templates/tests/fixtures/sentinel_playbook_text_guides_v2.json").read_text())["fragments"])
    # Round 7 (2026-12-05) rewrote the same tooltips and descriptions as plain sentences; the replaced fragments are listed.
    audit |= set(json.loads((REPO / "tools/templates/tests/fixtures/sentinel_playbook_text_round7_2026_12_05.json").read_text())["fragments"])
    # 2026-12-08: the guides rewrite; the replaced fragments are listed.
    audit |= set(json.loads((REPO / "tools/templates/tests/fixtures/sentinel_playbook_text_guides_complete_2026_12_08.json").read_text())["fragments"])
    for f in old:
        if f in REMOVED or f in PS_REMOVED or f.startswith(REMOVED_PREFIX) or f in audit or f in ROUND3_REWORDED or f in ROUND5_FOUR_WORKBOOKS or f in ROUND6_FALLBACK:
            continue
        if re.search("discover", f, re.I) or f in DISCOVERY_REMOVED:   # Discovery left the solution and the guides
            continue
        # PowerShell wording from before the one flow that the PowerShell cards word differently now: exempt, as it was
        # while PowerShell was off the page; the shown blocks themselves are checked by
        # test_every_powershell_block_shown_has_a_proof_entry.
        if OLD_PS.search(f) or f in ps_blocks or f in hidden_steps or page.clean(f) != f:
            continue
        if f.startswith(("Read by: ", "The content package Abstract Security for Microsoft Sentinel: ")) and any(
                n.startswith(norm(renamed(f)).rstrip(".")[:40]) for n in new):   # the list of solutions or items grew
            continue
        if f in REWORDED:
            assert norm(REWORDED[f]) in new, f
            continue
        if f in RENAMED_PIECES:
            continue
        if not ({norm_a(f), norm_b(f), norm_a(renamed(f)), norm_b(renamed(f))} & new):
            lost.append(f)
    assert lost == [], f"{len(lost)} fragments of the old page are gone: {lost}"
    assert len(old) > 2000
    with_chapter = [x for x in REWORDED.values() if "chapter" in x]
    assert with_chapter == []


def test_the_quick_start_is_merged_into_the_flow():
    """No Quick start anywhere, and each part of it is at its new home in the one flow."""
    assert "quick start" not in PAGE.split("<style>", 1)[0].lower() + PAGE.split("</style>", 1)[1].split('<script type="application/json"', 1)[0].lower()
    assert "quick start" not in (REPO / "tools/sentinel_walkthrough/page.js").read_text().lower()

    def step(sid):
        return PAGE.split(f'<li class="fstep" id="s-{sid}"', 1)[1].split('<p class="fnav">', 1)[0]
    hero = PAGE.split('class="hero onehero"', 1)[1].split("</section>", 1)[0]
    assert _seen(T.WHAT) in hero                                                     # What this does: the sentence under the title
    assert _seen(T.WHAT_SHORT) in step("before")                                     # and its flow and diagram, in Before you start
    before = step("before").split('<details class="more">', 1)[0]
    for party, needs, who in T.NEED:                                                       # What you need: the first numbered step
        assert _seen(needs) in before, party
    assert re.search(r'<li class="fstep" id="s-before"[^>]*><div class="fhead"><span class="fnum" aria-hidden="true">1<', PAGE)
    deploy_more = step("template-deploy").split('<details class="more">', 1)[1]           # What changes: the deploy step, and the Reference
    ref = PAGE.split('id="reference"', 1)[1]
    for x in T.ADDED + T.KEPT:
        assert _seen(x) in deploy_more and _seen(x) in ref, x
    for meth, _h, title, line in T.CARDS:                                                  # How to deploy: the cards, each with its best for
        assert f'<span class="cl">{_seen(line)}</span>' in PAGE.split('id="chooser"', 1)[1].split('id="options"', 1)[0], meth
    route_more = step("abstract-route").split('<details class="more">', 1)[1]              # Routes and Microsoft's way: the Connect Abstract step
    assert ctx_phase("abstract-route") == "Connect Abstract"
    assert _seen(T.ONE_PATH) in route_more and "Microsoft's key pages" in route_more
    for _t, u in T.MS_PAGES:
        assert _seen(u) in route_more, u
    for c in WT["questions"][1]["choices"]:
        assert f"<span>{_seen(c['label'])}</span>" in route_more, c["value"]
    check = PAGE.split('id="check"', 1)[1].split('id="reference"', 1)[0]                  # Check and keep current, Done when: the last step
    for x in T.KEEP_CURRENT + T.DONE_WHEN:
        assert _seen(x) in check, x


def ctx_phase(sid):
    return next(s["phase"] for s in WT["steps"] if s["id"] == sid)


def test_every_conditional_block_shows_for_some_card():
    """Content behind a condition no card can meet would be on the page but unreachable."""
    vendors = [c["value"] for c in WT["questions"][1]["choices"]]
    grid = [_answers(meth, srcs, **o) for meth in page.CARD_METHODS for srcs in (None, vendors, [m.CATCH_ALL])
            for o in (dict(), dict(appMode="CreateWithScript", installContentHub=True, createDestination=True), dict(installContentHub=True, createDestination=True), dict(workspace="existing"))]
    conds = {html.unescape(c) for c in re.findall(r"data-when='([^']*)'", PAGE)}
    dead = [c for c in conds if not any(m.applies(json.loads(c), a) for a in grid)]
    assert dead == []


def test_every_powershell_block_shown_has_a_proof_entry():
    """PowerShell is back on the page (2026-12-04): each block printed has a passing run of its exact text in proof.json,
    and the two PowerShell methods have their cards. A block without one stays off; the guided installer script has none."""
    proof = blocks.load_proof()
    # The Reference's full queries (Every query, in full) are the deployed content, shown as installed, not commands to run.
    printed = {html.unescape(x) for x in re.findall(r"<pre><code>(.*?)</code></pre>", re.sub(r'<div class="codewrap kqlref">.*?</pre></div>', "", PAGE, flags=re.S), re.S)}
    ps = [b for b in blocks.code_blocks(WT) if b["kind"] == "powershell"]
    shown = [b for b in ps if b["code"] in printed]
    assert len(shown) >= 12, len(shown)   # four cards since 2026-12-05: the Azure PowerShell tab of Infrastructure as code
    for b in shown:
        rec = proof["blocks"].get(b["key"], {})
        assert rec.get("status") == "passed", b["id"]
    assert "template-powershell" in page.GROUP["template-cli"] and "menu-powershell" in page.GROUP["menu-cli"]   # tabs, not cards
    assert '<span class="lang">PowerShell</span>' in PAGE
    assert not re.search(r'href="files/Install-AbstractSentinel\.ps1"', PAGE)
