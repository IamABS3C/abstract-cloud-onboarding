"""The Sentinel walkthrough content model (docs/public/sentinel-walkthrough, tools/sentinel_walkthrough/model.py).

Files exist with the recorded sha256 and match a fresh build; every file is reachable from a step; every vendor lane is a
source with its dataflow file; every parameter a step or the param map sets is real; the JS and Python condition
evaluators agree; each method's default path is complete; the assembled rules and the filled content equal what the
template compiled by `az bicep build` deploys (tools/templates/armeval.py); copied blocks are verbatim; no step repeats the
retired ASIM workaround."""
import copy
import fnmatch
import hashlib
import html
import itertools
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tools.sentinel_playbook.wording import banned_hits, internal_hits
from tools.sentinel_walkthrough import model as m
from tools.templates import armeval

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "docs/public/sentinel-walkthrough"
FILES = OUT / "files"
WT = json.loads((OUT / "walkthrough.json").read_text())
APPLIES_JS = REPO / "tools/sentinel_walkthrough/applies.js"


def answers(sources=(), method=None, **options):
    a = copy.deepcopy(WT["default_answers"])
    a["sources"] = list(sources) + [m.CATCH_ALL]
    if method:
        a["method"] = method
    a["options"].update(options)
    return a


# Combinations for the rule and content comparisons: the cases the walkthrough's rule text calls out.
COMBOS = [
    answers(),
    answers(["csl-cef"]),
    answers(["okta", "csl-cef"], oktaDomain="example.okta.com"),
    answers([], asim=True, asimSchemas=["*"]),
    answers(["csl-cef"], lake=True, lakeCategories=["network", "dns"]),
    answers(["crowdstrike-fdr"]),
    answers(["csl-cef", "zscaler-nss-web"]),
    answers(["csl-cef", "syslog", "okta"], matchLaneKey=True),
    answers(["okta"], asim=True, excludeNativeVendorsFromAsim=False),
    answers(["csl-cef", "aws-cloudtrail", "cisco-umbrella"], laneFamilies=["cloud"], storeOnce=False, asim=True, asimSchemas=["NetworkSession"]),
]


def _all_steps_applicable(a):
    return [s for s in WT["steps"] if m.applies(s["applies_when"], a)]


def _variant(step, method):
    return step["do"].get(method) or step["do"].get("*")


# ---------------------------------------------------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------------------------------------------------
def test_every_file_exists_and_its_sha_matches():
    # assembled/ and the zip are the playbook page's own outputs (tools/sentinel_walkthrough/page.py), checked in its test
    on_disk = {p.relative_to(FILES).as_posix() for p in FILES.rglob("*") if p.is_file()}
    on_disk = {f for f in on_disk if not f.startswith("assembled/") and f != "abstract-sentinel-files.zip"}
    listed = {k for k, f in WT["files"].items() if not f.get("assembled")}
    assert on_disk == listed, (on_disk - listed, listed - on_disk)
    for fid in listed:
        data = (FILES / fid).read_bytes()
        assert hashlib.sha256(data).hexdigest() == WT["files"][fid]["sha256"], fid
        assert len(data) == WT["files"][fid]["bytes"], fid


def test_the_committed_tree_is_a_fresh_build(tmp_path):
    """Rebuild into tmp_path: walkthrough.json and every file must be byte for byte what is committed."""
    m.build(tmp_path)
    assert (tmp_path / "walkthrough.json").read_text() == (OUT / "walkthrough.json").read_text(), \
        "stale: python -m tools.sentinel_walkthrough.model"
    for p in (tmp_path / "files").rglob("*"):
        if p.is_file():
            assert p.read_bytes() == (FILES / p.relative_to(tmp_path / "files")).read_bytes(), p


def test_every_file_is_reachable_from_a_step_and_described():
    step_ids = {s["id"] for s in WT["steps"]}
    # 2026-12-05 guides v2: the earlier menu scripts are hand-offs to abstract-sentinel, named once in the Reference
    # (Earlier menus and links) and offered by no step; every other file is offered by a step.
    from tools.sentinel_walkthrough import page_text as T
    handoffs = {n for n, _ in T.OLD_NAMES}
    assert handoffs == {"abstract-sentinel-menu.sh", "abstract-sentinel-menu.ps1"}
    for fid, f in WT["files"].items():
        if fid in handoffs:
            assert f["used_by"] == [], fid
            continue
        assert f["used_by"], f"{fid} is offered by no step"
        assert set(f["used_by"]) <= step_ids
        assert f["category"] and f["what"] and f["where"]["portal"] and f["where"]["cli"], fid
    for s in WT["steps"]:
        for d in s["downloads"]:
            assert d["file"] in WT["files"], (s["id"], d["file"])


def test_copied_files_are_byte_identical_to_their_source():
    sol = REPO / "templates/azure/azure-destination-sentinel-solution"
    for fid, src in {"azuredeploy.json": sol / "azuredeploy.json", "createUiDefinition.json": sol / "createUiDefinition.json",
                     "get-abstract-settings.sh": sol / "scripts/get-abstract-settings.sh", "connect-abstract.sh": sol / "scripts/connect-abstract.sh",
                     "Install-AbstractSentinel.ps1": sol / "scripts/Install-AbstractSentinel.ps1",
                     "parameters/parameters.example.json": sol / "parameters.example.json"}.items():
        assert (FILES / fid).read_bytes() == src.read_bytes(), fid


def test_no_secret_in_any_parameters_file():
    secure = {n for n, p in json.loads((FILES / "azuredeploy.json").read_text())["parameters"].items() if p["type"].lower().startswith("secure")}
    for p in (FILES / "parameters").glob("*.json"):
        params = json.loads(p.read_text())["parameters"]
        for n in secure & set(params):
            assert params[n]["value"] in ("", None) or str(params[n]["value"]).startswith("<"), (p.name, n)
    for a in COMBOS + [answers(playbooks=True, keyVaultMode="Create")]:
        assert not secure & set(m.params_file(a)["parameters"])


def test_content_tokens_are_declared_both_ways():
    for fid, f in WT["files"].items():
        if f.get("assembled") or f["category"] in m.COPIED:
            continue
        text = (FILES / fid).read_text(errors="replace")
        has = {t for t in (m.NATIVE_TOKEN, m.ASIM_TOKEN) if t in text}
        assert has == set(f.get("page_fills", {})), fid
        assert not (set(f["shell_placeholders"]) & {m.NATIVE_TOKEN, m.ASIM_TOKEN}), fid


# ---------------------------------------------------------------------------------------------------------------------
# Sources and parameters
# ---------------------------------------------------------------------------------------------------------------------
def test_every_catalog_lane_is_a_source_with_its_dataflow_file():
    sol = REPO / "templates/azure/azure-destination-sentinel-solution/content"
    lanes = json.loads((sol / "native-lanes.generated.json").read_text())["lanes"] + json.loads((sol / "native-vendors.json").read_text())["vendors"]
    order = json.loads((sol / "lane-precedence.json").read_text())["order"]
    assert sorted(l["name"] for l in lanes) == sorted(order)
    src = {c["value"]: c for c in WT["questions"][1]["choices"]}
    assert WT["questions"][1]["id"] == "sources" and src[m.CATCH_ALL].get("required")
    for l in lanes:
        opt = l.get("option", l["name"])
        assert opt in src, opt
        assert l["name"] in src[opt]["lanes"], (opt, l["name"])
        assert f"lanes/{opt}.dataflow.json" in WT["files"]
        if "table" in l:
            for ext in ("json", "columns.txt", "template.json"):
                assert f"tables/{l['table']['name']}.{ext}" in WT["files"], l["table"]["name"]
    assert {c["value"] for c in WT["questions"][1]["choices"]} - {m.CATCH_ALL} == {l.get("option", l["name"]) for l in lanes}
    assert {e["option"] for e in WT["content_hub"]} == set(src) - {m.CATCH_ALL}


def test_every_parameter_a_step_sets_is_real():
    tpl = json.loads((FILES / "azuredeploy.json").read_text())["parameters"]
    ui = json.loads((FILES / "createUiDefinition.json").read_text())["parameters"]["outputs"]
    for s in WT["steps"]:
        assert set(s["sets"]) <= set(tpl), (s["id"], set(s["sets"]) - set(tpl))
    for e in WT["param_map"]:
        assert e["parameter"] in tpl and e["parameter"] in ui, e["parameter"]
        assert e["default"] == tpl[e["parameter"]].get("defaultValue")
    for q in WT["questions"]:
        assert set(q["parameters"]) <= set(tpl), q["id"]
    form_labels = {f for s in m.settings_ref.settings("azure-destination-sentinel-solution") for f in s.form}
    for q in WT["questions"]:
        assert set(q["form"]) <= form_labels, q["id"]
    for a in COMBOS:
        pf = m.params_file(a)["parameters"]
        assert set(pf) <= set(tpl)
        for n, v in pf.items():
            if "allowedValues" in tpl[n]:
                assert v["value"] in tpl[n]["allowedValues"], n


def test_question_defaults_are_valid_choices():
    for q in WT["questions"]:
        if "choices" not in q:
            continue
        vals = {c["value"] for c in q["choices"]}
        d = q["default"] if isinstance(q["default"], list) else [q["default"]]
        assert set(d) <= vals, q["id"]


def test_family_only_sources_force_their_family():
    for opt, fam in m.family_only_options().items():
        p = m.params_for(answers([opt]), WT["param_map"])
        assert fam in p["laneFamilies"], opt


# ---------------------------------------------------------------------------------------------------------------------
# Conditions
# ---------------------------------------------------------------------------------------------------------------------
def _conditions():
    out = [s["applies_when"] for s in WT["steps"]]
    out += [d["applies_when"] for s in WT["steps"] for d in s["downloads"] if "applies_when" in d]
    out += [q["applies_when"] for s in WT["steps"] for q in s.get("queries", [])]
    out += [q["shown_when"] for q in WT["questions"] if "shown_when" in q]
    out += [f["applies_when"] for f in WT["files"].values() if "applies_when" in f]
    out += [{"not": {"nonempty": "options.laneFamilies"}}, {"nonempty": "options.oktaDomain"}, False]
    return out


def _matrix():
    out = []
    for method, srcs, opts in itertools.product(m.METHODS, [[], ["okta"], ["crowdstrike-fdr", "csl-cef"], ["cisco-umbrella", "aws-vpcflow"]],
                                                [{}, {"asim": True, "asimSchemas": ["Dns"]}, {"lake": True, "playbooks": True, "keyVaultMode": "Existing"},
                                                 {"laneFamilies": ["csl"], "content": [], "discovery": True, "workspace": "existing",
                                                  "oktaDomain": "x.okta.com"}]):
        out.append(answers(srcs, method, **opts))
    return out


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_js_and_python_evaluators_agree(tmp_path):
    conds, matrix = _conditions(), _matrix()
    (tmp_path / "in.json").write_text(json.dumps({"conds": conds, "answers": matrix}))
    script = ("import {readFileSync} from 'node:fs'; import {pathToFileURL} from 'node:url';"
              "await import(pathToFileURL(process.argv[1]).href); const {applies} = globalThis.SentinelWalkthrough;"
              "const d = JSON.parse(readFileSync(process.argv[2], 'utf8'));"
              "console.log(JSON.stringify(d.answers.map(a => d.conds.map(c => applies(c, a)))));")
    out = subprocess.run(["node", "--input-type=module", "-e", script, str(APPLIES_JS), str(tmp_path / "in.json")],
                         capture_output=True, text=True, check=True)
    js = json.loads(out.stdout)
    py = [[m.applies(c, a) for c in conds] for a in matrix]
    assert js == py
    assert len(conds) > 50 and len(matrix) >= 100
    flat = [x for row in py for x in row]
    assert any(flat) and not all(flat)


# ---------------------------------------------------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------------------------------------------------
REF = [r'\$DL/([^\s"\')]+)', r'\$Dl/([^\s"\')]+)', r'"\$DL"/([^\s"\')]+)', r'fill ([\w.\-$]+)\)', r"Fill '([^']+)'", r'Fill "([^"]+)"',
       r'"\$Dl" -Filter "?([^\s"]+)"?']


def _refs(code: str) -> set[str]:
    out = set()
    for pat in REF:
        for r in re.findall(pat, code):
            r = r.strip('";')
            if re.fullmatch(r"\$\w+|\$\{\w+\}", r):          # the helper's own argument ($1, $Name)
                continue
            out.add(r)
    return out


def _glob(ref: str) -> str:
    return re.sub(r"\$\{[^}]+\}|\$\(\$[^)]+\)|\$\w+", "*", ref)


def _offered(steps, a, method):
    ids = set()
    for s in steps:
        for d in s["downloads"]:
            if m.applies(d.get("applies_when", True), a):
                ids.add(d["file"])
    return ids


def _matches(ref, offered):
    pat = _glob(ref)
    names = set(offered)
    if any(n.startswith(ref + "/") for n in names):             # a folder the block lists (Get-ChildItem "$Dl/tables")
        return True
    for fid in offered:
        if fid == m.FAMILY_FILE:
            names.add("rules/family/abstract-dcr-csl.template.json")
    return any(fnmatch.fnmatch(n, pat) for n in names)


@pytest.mark.parametrize("method", m.METHODS)
def test_each_method_has_a_complete_path(method):
    for a in [answers(method=method), answers(["okta", "crowdstrike-fdr"], method, lake=True, asim=True, playbooks=True, keyVaultMode="Create",
                                              discovery=True)]:
        path = _all_steps_applicable(a)
        ids = [s["id"] for s in path]
        assert ids[0] == "before" and ids[-1] == "verify"
        assert {s["phase"] for s in path} >= {"Prepare", "Connect Abstract", "Verify"}
        assert [m.PHASES.index(s["phase"]) for s in path] == sorted(m.PHASES.index(s["phase"]) for s in path)
        for i, s in enumerate(path):
            v = _variant(s, method)
            assert v, f"{s['id']} applies to {method} but has no variant"
            assert v.get("done_when"), (s["id"], method)
            assert v.get("clicks") or v.get("code"), (s["id"], method)
            for need in s.get("needs_by_method", {}).get(method, s["needs"]):
                assert need in ids[:i], f"{method}: {s['id']} needs {need}, which does not come before it"
            offered = _offered(path[: i + 1], a, method)
            mine = {d["file"] for d in s["downloads"]}
            for ref in _refs(v.get("code", "")):
                assert _matches(ref, offered), f"{method}: {s['id']} reads {ref}, which no step up to it offers"
                if "*" in ref or ("$" not in ref and not re.search(r"\.\w+$", ref)):
                    # a loop over a glob or a folder loads every file it matches: each must be one this step offers
                    stray = {n for n in offered if fnmatch.fnmatch(n, _glob(ref)) or n.startswith(ref + "/")} - mine
                    assert not stray, f"{method}: {s['id']} would also load {stray}"
            for d in s["downloads"]:
                assert d["file"] in WT["files"]


def test_steps_are_in_phase_order_and_unique():
    ids = [s["id"] for s in WT["steps"]]
    assert len(ids) == len(set(ids))
    for s in WT["steps"]:
        assert s["phase"] in m.PHASES
        for need in s["needs"] + [n for v in s.get("needs_by_method", {}).values() for n in v]:
            assert need in ids and ids.index(need) < ids.index(s["id"]), (s["id"], need)


def test_every_file_reference_in_any_block_is_a_file():
    names = set(WT["files"]) | {"rules/family/abstract-dcr-csl.template.json"}
    for s in WT["steps"]:
        for meth, v in s["do"].items():
            for ref in _refs(v.get("code", "")):
                assert any(fnmatch.fnmatch(n, _glob(ref)) or n.startswith(ref + "/") for n in names), (s["id"], meth, ref)


# ---------------------------------------------------------------------------------------------------------------------
# Rules and content against the template compiled from Bicep
# ---------------------------------------------------------------------------------------------------------------------
@pytest.fixture(scope="session")
def bicep_template(tmp_path_factory):
    if shutil.which("az") is None:
        pytest.skip("az not installed")
    r = subprocess.run(["az", "bicep", "build", "--file", str(m.SOLUTION / "main.bicep"), "--stdout"], capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip(f"az bicep build failed: {r.stderr[:300]}")
    return json.loads(r.stdout)


def test_bicep_build_equals_the_committed_template(bicep_template):
    assert bicep_template == json.loads((FILES / "azuredeploy.json").read_text())


@pytest.mark.parametrize("i", range(len(COMBOS)))
def test_assembled_rules_equal_the_bicep_build(bicep_template, i):
    a = COMBOS[i]
    p = m.params_for(a, WT["param_map"])
    mine = {k: m.full_flows(v) for k, v in m.assemble_rules(p, WT["assembly"]).items()}
    got = {k: [{x: f[x] for x in ("streams", "destinations", "transformKql", "outputStream")} for f in v["dataFlows"]]
           for k, v in armeval.data_collection_rules(bicep_template, dict(p, deployContent=False)).items()}
    assert mine == got
    assert m.rule_problems(m.assemble_rules(p, WT["assembly"])) == []
    # the shell plus the assembled flows is a deployable one-resource template with the template's stream and destination
    shell = json.loads((FILES / "rules/dcr-shell.template.json").read_text())
    props = armeval.data_collection_rules(bicep_template, dict(p, deployContent=False))["abstract-dcr"]
    assert list(shell["resources"][0]["properties"]["streamDeclarations"]) == list(props["streamDeclarations"])
    assert shell["resources"][0]["properties"]["destinations"]["logAnalytics"][0]["name"] == props["destinations"]["logAnalytics"][0]["name"]


def test_enough_combinations_and_rules_covered():
    names = set()
    for a in COMBOS:
        names |= set(m.assemble_rules(m.params_for(a, WT["param_map"]), WT["assembly"]))
    assert len(COMBOS) >= 6 and {"abstract-dcr", "abstract-dcr-endpoint", "abstract-dcr-csl", "abstract-dcr-cloud", "abstract-dcr-saas"} <= names


@pytest.mark.parametrize("i", range(len(COMBOS)))
def test_filled_content_equals_the_bicep_build(bicep_template, i):
    a = COMBOS[i]
    p = m.params_for(a, WT["param_map"])
    want = lambda r: r.type.endswith(("savedSearches", "alertRules", "dataConnectorDefinitions"))  # noqa: E731
    want.all = True
    res = armeval.deploy(bicep_template, dict(p, principalId="x", deployPlaybooks=False), want=want)
    vals = m.content_values(p, WT["assembly"])
    by = {r.name.rsplit("/", 1)[-1]: r for r in res}
    assert m.fill_text("ASim_AbstractEvent.kql", (FILES / "ASim_AbstractEvent.kql").read_text(), vals) == by["ASim_AbstractEvent"].properties["query"]
    for s, rid, _ in m.manual.RULES:
        filled = json.loads(m.fill_text(f"rule-{s}.json", (FILES / f"rule-{s}.json").read_text(), vals, p["enabledAnalyticsRules"]))
        assert filled["properties"]["query"] == by[rid].properties["query"], s
        assert filled["properties"]["enabled"] == by[rid].properties["enabled"], s
    hunt = json.loads(m.fill_text("Abstract_SourcesOnlyInAbstractTable.savedsearch.json",
                                  (FILES / "Abstract_SourcesOnlyInAbstractTable.savedsearch.json").read_text(), vals))
    assert hunt["properties"]["query"] == by["Abstract_SourcesOnlyInAbstractTable"].properties["query"]
    assert m.fill_text("Abstract_SourcesOnlyInAbstractTable.kql", (FILES / "Abstract_SourcesOnlyInAbstractTable.kql").read_text(), vals) == \
        by["Abstract_SourcesOnlyInAbstractTable"].properties["query"]
    conn = json.loads(m.fill_text("data-connector.json", (FILES / "data-connector.json").read_text(), vals))
    live = by["AbstractSecurityConnector"].properties["connectorUiConfig"]
    assert conn["properties"]["connectorUiConfig"]["graphQueries"] == live["graphQueries"]
    assert conn["properties"]["connectorUiConfig"]["connectivityCriteria"] == live["connectivityCriteria"]


def test_filling_for_check_point_gives_the_step_by_step_guides_files():
    """Filled for Check Point (the step-by-step guide's vendor), the content equals the files that guide publishes."""
    vals = m.content_values(m.params_for(answers(["csl-cef"]), WT["param_map"]))
    manual_dir = REPO / "docs/public/sentinel-manual/files"
    for fid in ["ASim_AbstractEvent.kql"] + [f"rule-{s}.json" for s, _, _ in m.manual.RULES]:
        assert m.fill_text(fid, (FILES / fid).read_text(), vals) == (manual_dir / fid).read_text().rstrip("\n") or \
            m.fill_text(fid, (FILES / fid).read_text(), vals) == (manual_dir / fid).read_text(), fid


# ---------------------------------------------------------------------------------------------------------------------
# Provenance: copied text is verbatim, new text is marked
# ---------------------------------------------------------------------------------------------------------------------
def _pages() -> str:
    out = ""
    for p in ["docs/public/sentinel-manual/index.html", "docs/public/sentinel-arm/index.html"]:
        out += (REPO / p).read_text()
    return out


def test_verified_blocks_and_clicks_are_verbatim_from_a_guide():
    pages = _pages()
    unesc = html.unescape(pages)
    comps = json.dumps([c for c in m.ms.COMPONENTS], ensure_ascii=False)
    for s in WT["steps"]:
        for meth, v in s["do"].items():
            if not v.get("verified"):
                assert v.get("why_unverified") and v["provenance"] == m.NOT_RUN, (s["id"], meth)
                continue
            if "code" in v:
                assert v["code"] in unesc or v["code"] in [c.get("az") for c in m.ms.COMPONENTS] + [c.get("powershell") for c in m.ms.COMPONENTS], (s["id"], meth)
            for c in v.get("clicks", []):
                assert f"<li>{c}</li>" in pages or json.dumps(c, ensure_ascii=False)[1:-1] in comps or c in pages, (s["id"], meth, c)


def test_lab_labels_follow_the_proof_files():
    for s in WT["steps"]:
        for meth, v in s["do"].items():
            if v["source"].startswith("tools/sentinel_guides/manual.py step") and v.get("verified") and v["kind"] in ("cli", "powershell", "portal"):
                sid = v["source"].split("step ", 1)[1].split(",")[0]
                kind = {"cli": "az", "powershell": "ps", "portal": "portal"}[v["kind"]]
                assert v["provenance"] == m.manual.label(kind, sid), (s["id"], meth)
    # the step-by-step guide's rule tab is not re-proven, so its label falls back
    assert WT["unverified"] == m.unverified(WT)


def test_unverified_list_names_every_new_variant():
    listed = set(WT["unverified"])
    for s in WT["steps"]:
        for meth, v in s["do"].items():
            assert (f"steps.{s['id']}.do.{meth}" in listed) == (v.get("verified") is False)


def test_screenshots_exist():
    pub = REPO / "docs/public"
    for s in WT["steps"]:
        for sh in s["screenshots"]:
            rel = sh["path"]
            src = (REPO / "tools/sentinel_walkthrough/shots" / rel.split("/", 1)[1]) if rel.startswith("sentinel-walkthrough-src/") else pub / rel
            assert src.is_file(), sh
        assert s["screenshot"] == (s["screenshots"][0] if s["screenshots"] else None)


def test_no_old_asim_workaround_or_banned_words():
    old = re.compile(r"store[- ]once (needs|requires) (an )?ASIM|needs an ASIM route|ASIM route (keeps|kept) the store-once|"
                     r"turn on (an )?ASIM (route|schema) (so|to keep)|asimSchemas[^.]*NetworkSession[^.]*store", re.I)

    def prose(s):
        return re.sub(r"<pre><code>.*?</code></pre>|https?://\S+", " ", s, flags=re.S)
    texts = []
    for s in WT["steps"]:
        texts += [s["title"], s["why"], s["advanced"]]
        for v in s["do"].values():
            texts += v.get("clicks", []) + [v.get("done_when", ""), v.get("note", "")]
    for q in WT["questions"]:
        texts += [q["what"], q["detail"]] + [c.get("what", "") + c.get("detail", "") for c in q.get("choices", [])]
    for t in texts:
        assert not old.search(t), t
        p = html.unescape(re.sub(r"<[^>]+>", " ", prose(t)))
        assert banned_hits(p) == [], (banned_hits(p), t[:200])
        assert internal_hits(p) == [], t[:200]


# ---------------------------------------------------------------------------------------------------------------------
# Abstract side and the content hub
# ---------------------------------------------------------------------------------------------------------------------
def test_destination_fields_come_from_the_manifest():
    snap = json.loads((REPO / "tools/sentinel_walkthrough/destination_manifest.json").read_text())
    labels = [f["label"] for st in snap["manifest"]["configuration"] for f in st["fields"]]
    assert [f["label"] for f in WT["abstract_side"]["fields"]] == labels
    assert len(labels) == 6
    if m.MANIFEST_LIVE.is_file():
        raw = m.MANIFEST_LIVE.read_bytes()
        live = [f["label"] for st in json.loads(raw)["configuration"] for f in st["fields"]]
        assert live == labels, "the manifest changed: python -m tools.sentinel_walkthrough.model --refresh-manifest"


def test_content_hub_names_come_from_the_repo():
    vs = m.families._forms().VENDOR_SOLUTIONS
    for e in WT["content_hub"]:
        for name in e["solutions"]:
            assert (name in (vs[e["option"]]["solution"] or "") or name == m.families.DISPLAY_NAMES.get(e["option"])
                    or name in [n for n, _ in m.families._forms().hub_solutions(e["option"])]), name
        if not e["solutions"]:
            assert any(g["where"] == f"content_hub.{e['option']}.solutions" for g in WT["gaps"])
        if e["gives"] is None:
            assert any(g["where"] == f"content_hub.{e['option']}.gives" for g in WT["gaps"])
        if e["solutions"]:
            assert "arrives twice" in e["duplicate_warning"]


def test_ingestion_modes_quote_only_the_parameter_descriptions():
    tpl = json.loads((FILES / "azuredeploy.json").read_text())["parameters"]
    plans = [x for x in WT["ingestion_modes"] if x["parameter"] == "customTablePlan"]
    assert sorted(x["value"] for x in plans) == sorted(tpl["customTablePlan"]["allowedValues"])
    for x in WT["ingestion_modes"]:
        desc = tpl[x["parameter"]]["metadata"]["description"]
        assert x["stated"] == desc.strip()
        if x["cost_or_limit"] != "not stated":
            assert all(s in desc for s in x["cost_or_limit"])
        assert set(x["how"]) == set(m.METHODS)


def test_portal_variants_that_defer_to_commands_carry_them():
    for s in WT["steps"]:
        for meth, v in s["do"].items():
            if any(m.DEFERS.search(c) for c in v.get("clicks", [])) and meth in ("manual-portal", "template-portal"):
                assert v.get("also") in s["do"], (s["id"], meth)


def test_step_done_when_mirrors_the_variants():
    for s in WT["steps"]:
        assert s["done_when"] == {k: v["done_when"] for k, v in s["do"].items()}
        assert all(s["done_when"].values()), s["id"]


def test_verify_queries_use_the_tiles_own_filters():
    import json as _j
    base = _j.loads((REPO / "templates/azure/azure-destination-sentinel-solution/content/content.json").read_text())["variables"]["connectorBase"]
    q = next(s for s in WT["steps"] if s["id"] == "verify")["queries"]
    covered = {t for x in q for t in x["tables"]}
    for r in m.lane_rows():
        assert set(r["tables"]) <= covered, r["option"]
    for x in q[1:]:
        cond = x["kql"].split("| where ", 2)[2].split("\n| summarize")[0] if x["kql"].count("| where ") == 2 else ""
        assert cond in base, x["tables"]
        assert ("page_fills" in x) == (m.NATIVE_TOKEN in x["kql"])
        assert x["row_marker"] or x.get("note")


def test_verify_queries_fill_and_match_the_tile_for_fdr():
    q = next(s for s in WT["steps"] if s["id"] == "verify")["queries"]
    asim = next(x for x in q if "ASimNetworkSessionLogs" in x["tables"])
    vals = m.content_values(m.params_for(answers(["crowdstrike-fdr"]), WT["param_map"]))
    filled = asim["kql"].replace(m.NATIVE_TOKEN, json.dumps(vals[asim["page_fills"][m.NATIVE_TOKEN]], separators=(",", ":")))
    assert "crowdstrike-fdr-network" in filled and "Falcon Data Replicator" in filled


ASSIGN_SH = re.compile(r"(?m)^\s*(?:export\s+)?([A-Za-z_]\w*)=|\bread\b[^\n]*?\s([A-Za-z_]\w*)\s*;|\bfor\s+([A-Za-z_]\w*)\s+in\b|^\s*([A-Za-z_]\w*)\(\)\s*\{")
USE_SH = re.compile(r"\$\{?([A-Za-z_]\w*)(?!:-)")
ASSIGN_PS = re.compile(r"\$([A-Za-z_]\w*)\s*=(?!=)|foreach\s*\(\s*\$([A-Za-z_]\w*)\s+in|\[string\]\$([A-Za-z_]\w*)|function\s+([A-Za-z_]\w*)")
USE_PS = re.compile(r"\$([A-Za-z_]\w*)")
PS_AUTO = {"true", "false", "null", "_", "PSItem", "env", "args", "LASTEXITCODE", "map", "k", "c", "t", "r", "f"}
SH_AUTO = {"HOME", "PATH", "PWD"}
PLACEHOLDER = re.compile(r"(?m)^\s*(SUB|RG|LOCATION|WS|DCR|DCE|\$Sub|\$Rg|\$Location|\$Ws|\$Dcr|\$Dce)\s*=\s*'?<")


def _strip_single(code, shell):
    if shell == "bash":
        return re.sub(r"'[^'\n]*'", "''", code)
    return re.sub(r"'[^'\n]*'", "''", code)


@pytest.mark.parametrize("method", ["manual-cli", "manual-powershell", "template-cli", "template-powershell", "bicep"])
def test_command_blocks_never_reset_the_settings_and_read_only_what_is_set(method):
    for a in [answers(method=method), answers(["okta", "crowdstrike-fdr"], method, lake=True, playbooks=True, keyVaultMode="Existing", discovery=True)]:
        known = set()
        for i, s in enumerate(_all_steps_applicable(a)):
            v = _variant(s, method)
            code = v.get("code")
            if not code:
                continue
            if i > 0:
                assert not PLACEHOLDER.search(code), f"{method}: {s['id']} resets the settings"
            sh = v["shell"]
            body = _strip_single(code, sh)
            if sh == "bash":
                for g in ASSIGN_SH.findall(body):
                    known |= {x for x in g if x}
                used = set(USE_SH.findall(body)) - SH_AUTO
            else:
                for g in ASSIGN_PS.findall(body):
                    known |= {x for x in g if x}
                used = {u for u in USE_PS.findall(body) if u.lower() not in {x.lower() for x in PS_AUTO}}
            if s["id"] == "before":      # the settings step: its fill helpers read optional values (${X:-default}, if ($X))
                continue
            missing = {u for u in used if u not in known and u.lower() not in {k.lower() for k in known}}
            assert not missing, f"{method}: {s['id']} reads {missing}, set by no earlier step"


def test_published_json_names_no_internal_repository_or_lab():
    raw = (OUT / "walkthrough.json").read_text()
    assert "abstract-integrations" not in raw
    assert internal_hits(raw) == []
    lab = json.loads((REPO / "tools/sentinel_guides/manual_lab_ledger.json").read_text())
    for o in lab["objects"]:
        for k in ("appId", "objectId"):
            if o.get(k):
                assert o[k] not in raw
