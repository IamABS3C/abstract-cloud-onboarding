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
        assert f'href="#s-{s["id"]}"' in PAGE and f'id="s-{s["id"]}"' in PAGE, s["id"]   # and in a chapter, linked from it
    for fid, meta in WT["files"].items():
        if meta.get("assembled"):
            assert html.escape(fid) in PAGE, fid
        else:
            assert f'href="files/{html.escape(fid)}"' in PAGE, fid
            assert (OUT / "files" / fid).is_file(), fid
    with zipfile.ZipFile(OUT / "files/abstract-sentinel-files.zip") as z:
        names = set(z.namelist())
    assert {f"{page.FOLDER}/{f}" for f, meta in WT["files"].items() if not meta.get("assembled")} <= names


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
    # Barlow and Barlow Semi Condensed from Google Fonts; JetBrains Mono NL (no ligatures) from the files beside the page
    assert {f.replace("+", " ") for f in re.findall(r"family=([A-Za-z+]+)", PAGE)} == {"Barlow", "Barlow Semi Condensed"}, fonts
    assert '--mono:"JetBrains Mono NL"' in PAGE and PAGE.count("@font-face") == 3
    for f in page.MONO_FILES.values():
        assert f"url(fonts/{f})" in PAGE and (OUT / "fonts" / f).is_file(), f
    assert "Caveat" not in PAGE and 'data-theme="dark"' not in PAGE
    assert not re.search(r"#007a52|#3bf0b5", PAGE, re.I) and page.TEAL_TEXT in PAGE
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
        a["options"]["workspace"] = "existing" if method == "template-cli" else "new"
        cases.append({"answers": a, "file": m.params_file(a), "rows": [list(r) for r in page.form_rows(WT, a)], "base": page.base_rows(a)})
    data = json.loads(re.search(r'<script type="application/json" id="wt-data">(.*?)</script>', PAGE, re.S).group(1))
    js = (REPO / "tools/sentinel_walkthrough/applies.js").read_text() + (REPO / "tools/sentinel_walkthrough/page.js").read_text()
    harness = """
const data = %s, cases = %s;
const el = () => ({ textContent: "", hidden: false, addEventListener() {}, querySelector: () => el(), querySelectorAll: () => [], classList: { toggle() {} }, setAttribute() {}, getAttribute: () => null, close() {} });
globalThis.window = globalThis; globalThis.location = { hash: "" }; globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
globalThis.document = { getElementById: (id) => id === "wt-data" ? { textContent: JSON.stringify(data) } : id === "formset" || id === "chooser" ? null : el(), querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, body: { classList: { toggle() {} } } };
globalThis.addEventListener = () => {}; globalThis.scrollTo = () => {};
%s
const out = cases.map((c) => { window.SentinelPlaybook.set(c.answers); return { file: window.SentinelPlaybook.paramsFile(), rows: window.SentinelPlaybook.formRows(), base: window.SentinelPlaybook.baseRows() }; });
console.log(JSON.stringify(out));
""" % (json.dumps(data), json.dumps(cases), js)
    f = tmp_path / "h.js"
    f.write_text(harness)
    got = json.loads(subprocess.run(["node", str(f)], check=True, capture_output=True, text=True).stdout)
    for c, g in zip(cases, got):
        assert g["file"] == c["file"], c["answers"]["method"]
        assert g["rows"] == c["rows"], c["answers"]["method"]
        assert g["base"] == c["base"], c["answers"]["method"]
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
QUICK = PAGE.split('data-view="arm"', 1)[0]
QUICK_TEXT = page.visible_text(QUICK.split('id="view-quick"', 1)[1])


def test_no_reference_to_a_step_or_component_by_number():
    assert not re.search(r"\b(step|component)s? \d", TEXT, re.I)
    assert not re.search(r"\b5[ab]\b|command routes", TEXT)


def test_the_rail_the_badge_and_the_step_list_number_the_same_stages():
    rail = re.findall(r'class="hstep"[^>]*?( hidden)?><b>(\d)</b><span>([^<]+)</span>', QUICK)
    stages = re.findall(r'<li class="qs"[^>]*?( hidden)?><details><summary><span class="qn">(\d)</span><span class="qb"><span class="qt">([^<]+)</span>', QUICK)
    assert [(h, n, t) for h, n, t in rail] == [(h, n, t) for h, n, t in stages] and len(rail) == len(page.STAGES)
    visible = [n for h, n, _ in rail if not h]
    assert visible == [str(i) for i in range(1, len(visible) + 1)]
    assert re.search(r'id="stagecount">(\d)<', QUICK).group(1) == str(len(visible))


def test_headlines_name_their_section():
    heads = [re.sub(r"<[^>]+>", "", h) for h in re.findall(r'<section class="part" id="q-[a-z]+"><p class="kicker">[^<]*</p><h3>(.*?)</h3>', QUICK)]
    assert heads == ["What this does", "What you need", "What changes", "How to deploy", "The steps", "Routes",
                     "Microsoft&#x27;s documentation, and how this differs", "Check and keep current", "Done when"] or \
        [html.unescape(h) for h in heads] == ["What this does", "What you need", "What changes", "How to deploy", "The steps", "Routes",
                                              "Microsoft's documentation, and how this differs", "Check and keep current", "Done when"]
    kickers = re.findall(r'<section class="part" id="q-[a-z]+"><p class="kicker">([^<]*)</p>', QUICK)
    assert kickers == [f"Quick start · {i} of 9" for i in range(1, 10)]
    assert QUICK.count(html.escape(T.WHAT)) == 1                       # the hero lede is not repeated
    assert "<pre>" not in QUICK.split('id="q-check"', 1)[1].split('id="q-done"', 1)[0]   # Verify's queries are linked, not reprinted


def test_the_quick_start_uses_the_readers_words():
    assert not re.search(r"\blanes?\b|catch-all|data plane", QUICK_TEXT, re.I)
    assert "A family rule is a second Data Collection Rule" in QUICK_TEXT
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
    before = QUICK.split('id="q-before"', 1)[1].split("</li><li class=\"qstep\"", 1)[0]
    assert 'href="files/abstract-sentinel-files.zip"' in before and f"./{page.FOLDER}" in before
    assert f"DL=./{page.FOLDER} " in html.unescape(PAGE)                  # the commands read the same folder
    assert 'href="files/createUiDefinition.json"' not in QUICK              # a form user needs no form file
    settings = QUICK.split('id="q-abstract-settings"', 1)[1].split('id="q-abstract-destination"', 1)[0]
    assert "Collect the six destination values" in settings and settings.count("<b>") >= 8 and "You have all six values." in settings
    for label in ("Client ID", "Client Secret Value", "Application Tenant ID", "Data Collection Rule ID", "Data Collection Endpoint", "Log Stream Name"):
        assert f"<b>{label}</b>" in settings, label
    app = QUICK.split('id="q-app"', 1)[1].split('id="q-keyvault"', 1)[0]
    assert "Enterprise applications" in app and "Object ID" in app


def test_css_rules_of_the_look():
    css = (REPO / "tools/sentinel_walkthrough/page.css").read_text()
    assert ".view>.hero h2,.view>.hero.start h2,.part>h3,.view>.hero h2 .bar{line-height:1.06}" in css
    assert ".facts.big6 .big,.facts .big{color:var(--ink)}" in css
    assert all(float(x) >= 11 for x in re.findall(r"(?:font(?:-size)?:[^;}]*?)(\d+(?:\.\d+)?)px", css)), "nothing under 11px"
    for rule in (".tabs-main a b{font-size:11px;color:var(--nmute)}", ".pick em,.st .tag{font-size:11px}", 'font-feature-settings:"calt" 0'):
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
    arm_part = PAGE.split('id="arm-optins"', 1)[1].split('id="arm-creates"', 1)[0]
    assert "takes you from an empty resource group" not in PAGE and "run twice on a new workspace" in arm_part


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
    assert html.unescape(page.hub_by(ctx, appliances)) == "ISC Bind: the template, when you choose it; Sophos XG Firewall, Veeam App: you, from Content hub"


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
    assert dest["not_proven"] == ["update of an existing destination on a rerun"]
    steps = {s["id"]: s for s in WT["steps"]}
    assert "one for each family rule" in steps["abstract-destination"]["template_does"]["what"] and "designed to" not in TEXT


# ---------------------------------------------------------------------------------------------------------------------
# Public site, scenarios, destinations, field text (owner's additions, 2026-12-03)
# ---------------------------------------------------------------------------------------------------------------------
def test_every_link_is_relative_or_on_an_allowed_public_host():
    from urllib.parse import urlparse, unquote
    refs = re.findall(r'(?:href|src)="([^"]+)"', PAGE) + re.findall(r"url\(([^)]+)\)", PAGE)
    assert len(refs) > 500
    mirror = "https://raw.githubusercontent.com/IamABS3C/abstract-cloud-templates/main/"
    for r in refs:
        r = html.unescape(r)
        if r.startswith("#"):
            continue
        u = urlparse(r)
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
    for r in {html.unescape(x).split("#")[0] for x in refs if not urlparse(html.unescape(x)).scheme and not x.startswith("#")}:
        assert any(fnmatch.fnmatch(unquote(r), g) for g in allowed), f"{r} would not be published"


def test_scenarios_and_destination_count_are_on_the_page():
    arm_view = PAGE.split('data-view="arm"', 1)[1].split('data-view="sources"', 1)[0]
    for sid, title, short, points in T.SCENARIOS:
        assert f'id="sc-{sid}"' in arm_view and html.escape(title) in arm_view, sid
        assert len(points) >= 2
    assert len(T.SCENARIOS) == 8 and 'href="#arm-scenarios"' in QUICK and 'href="#connect-count"' in QUICK
    connect = PAGE.split('id="connect-count"', 1)[1].split('id="connect-settings"', 1)[0]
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
    form = PAGE.split('id="arm-form"', 1)[1].split('id="arm-commands"', 1)[0]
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
    connect = page.visible_text(PAGE.split('id="connect-count"', 1)[1].split('id="connect-settings"', 1)[0])
    assert "checked when the template is built" in connect and "not counted at deployment" in connect
    only = [c["label"] for c in WT["questions"][1]["choices"] if c.get("family_only")]
    assert len(only) == 6 and all(x in connect for x in only) and "or the deployment stops" in connect
    assert T.RAW_NOT_NEEDED["asim-user-management"] != T.RAW_NOT_NEEDED["asim-dhcp"] and "Oracle" in T.RAW_NOT_NEEDED["asim-user-management"]
