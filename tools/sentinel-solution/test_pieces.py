"""The per-piece Deploy to Azure templates (pieces/build_pieces.py): every button's template exists, parses, is current with
the files it is cut from, is on the publish allowlist and git-tracked, and deploys what the universal template would.

arm-ttk runs on every piece folder when pwsh and the module are there (ARM_TTK_PSD1, as tools/templates/lint.py), and is
required in CI (REQUIRE_TOOLS=1). Its skips are the repo's own (apiVersions Should Be Recent; Template Should Not Contain
Blanks and DeploymentTemplate Must Not Contain Hardcoded Uri, as the universal template's lint_skip) plus two that read
the Sentinel content wrongly, each with its reason in PIECE_SKIPS.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE / "pieces"))
from tools.templates import armeval, publish  # noqa: E402
import build_pieces as bp  # noqa: E402

AZURE = REPO / "templates" / "azure"
CATALOG = json.loads((bp.OUT / "catalog.json").read_text())
DISC_CATALOG = json.loads((bp.DOUT / "catalog.json").read_text())
PIECES = CATALOG["pieces"]
PREVIEW = CATALOG["preview"]   # optional PREVIEW items, offered by their own address alone (test_defender_detections_r10.py)
ALL = PIECES + PREVIEW + [p for p in DISC_CATALOG["pieces"] if p["id"] not in {x["id"] for x in PIECES}]
PIECE_SKIPS = {
    # Sentinel content carries string properties whose names end in Id and that are not Azure resource ids: the metadata
    # source sourceId (the package id), the rules' custom detail AbstractInsightId, a Logic App's operationId.
    "IDs Should Be Derived From ResourceIDs": "content property names, not resource ids",
    # The Content hub and destination pieces carry the universal template's compiled modules unchanged, API versions included.
    "apiVersions Should Be Recent In Reference Functions": "the universal template's modules, unchanged",
}
# For one piece: no Azure resource, so no region to ask for or to pass on.
ONE_PIECE_SKIPS = {("defender-detections", "Location Should Be In Outputs")}


def test_generated_files_are_current():
    r = subprocess.run([sys.executable, str(HERE / "pieces" / "build_pieces.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("piece", ALL, ids=lambda p: p["id"])
def test_every_button_template_exists_parses_and_is_published(piece):
    tracked = set(subprocess.run(["git", "-C", str(REPO), "ls-files"], capture_output=True, text=True, check=True).stdout.split())
    for key in ("template", "form"):
        rel = piece[key]
        path = AZURE / rel
        assert path.is_file(), rel
        json.loads(path.read_text())
        assert f"templates/azure/{rel}" in tracked, f"{rel} is not committed, so the mirror would not publish it"
        if not rel.startswith("_pieces/"):   # Discovery's button opens the Discovery template itself
            top, rest = rel.split("/", 1)
            assert (AZURE / top / "template.yml").is_file() and rest in publish.TEMPLATE_FILES["azure"], rel
            continue
        rest = rel.split("/", 1)[1]
        assert publish._allowed(PurePosixPath(rest), set(), publish.SHARED_GLOBS["_pieces"], publish.SHARED_GLOBS["_pieces"], set()), \
            f"{rel} is not on the publish allowlist"
        assert "_pieces" in publish.SHARED_DIRS
    # the button opens exactly these two files from the public repository
    b = piece["button"]
    assert b.startswith("https://portal.azure.com/#create/Microsoft.Template/uri/")
    tpl, form = b.split("/uri/", 1)[1].split("/createUIDefinitionUri/")
    assert unquote(tpl) == bp.RAW + piece["template"] and unquote(form) == bp.RAW + piece["form"]


@pytest.mark.parametrize("piece", PIECES + PREVIEW, ids=lambda p: p["id"])
def test_form_sets_every_parameter_without_a_default(piece):
    t = json.loads((AZURE / piece["template"]).read_text())
    ui = json.loads((AZURE / piece["form"]).read_text())["parameters"]
    outs = set(ui["outputs"])
    assert outs <= set(t["parameters"]), outs - set(t["parameters"])
    need = {k for k, v in t["parameters"].items() if "defaultValue" not in v}
    assert need <= outs, need - outs
    for k, v in t["parameters"].items():
        if v["type"].lower() == "securestring":
            assert v.get("defaultValue", "") == "", f"{k}: a secure parameter must not carry a value"


@pytest.mark.parametrize("piece", [p for p in PIECES if p["group"] in ("vendor", "family")], ids=lambda p: p["id"])
def test_rule_piece_deploys_what_the_universal_template_would(piece):
    """Evaluate the piece itself and compare its rule with the family rule azuredeploy.json makes for the same choice."""
    t = json.loads((AZURE / piece["template"]).read_text())
    assert t["parameters"]["fallbackTable"]["defaultValue"] == "whenNeeded"
    for mode in bp.FALLBACK_MODES:   # each fallback table choice deploys what the universal template would with it
        got = armeval.data_collection_rules(t, {"workspaceName": "ws", "fallbackTable": mode})
        rule = got[piece["rule"]]
        want, _tables = bp.evaluated_rule(piece.get("vendors") or [piece["option"]], piece["family"], mode)
        assert [(f["outputStream"], f["transformKql"]) for f in rule["dataFlows"]] == \
            [(f["outputStream"], f["transformKql"]) for f in want["dataFlows"]], mode
        assert len(rule["dataFlows"]) <= 20
        assert all(len(f["transformKql"]) <= 15360 for f in rule["dataFlows"])
        assert rule["streamDeclarations"]["Custom-AbstractEventLogs_CL"]["columns"] == want["streamDeclarations"]["Custom-AbstractEventLogs_CL"]["columns"]
        fallback = [f for f in rule["dataFlows"] if f["outputStream"] == "Custom-AbstractEventLogs_CL"]
        assert len(fallback) == (0 if mode == "off" else 1), (mode, len(fallback))


def test_every_item_of_the_universal_content_has_a_piece():
    kinds = {p.get("kind") for p in PIECES}
    assert {"parser", "connector-page", "analytics-rule", "hunting-query", "workbook", "playbook", "connector", "destination"} <= kinds
    content = json.loads((bp.SOLUTION / "content" / "content.json").read_text())
    rules = [r for r in content["resources"] if r["type"].endswith("alertRules")]
    hunts = [r for r in content["resources"] if r["type"].endswith("savedSearches") and "/Abstract_" in r["name"]]
    assert len([p for p in PIECES if p.get("kind") == "analytics-rule"]) == len(rules)
    assert len([p for p in PIECES if p.get("kind") == "hunting-query"]) == len(hunts)
    assert {p["option"] for p in PIECES if p["group"] == "vendor"} == set(bp.options())
    assert {p["family"] for p in PIECES if p["group"] == "family"} == set(bp.FAMILY_ORDER) - {"main"}


def test_items_that_call_the_parser_bring_it():
    seen = 0
    for p in PIECES:
        if p.get("kind") in ("hunting-query", "workbook"):
            t = json.loads((AZURE / p["template"]).read_text())
            mine = [r for r in t["resources"] if not r["name"].endswith("/ASim_AbstractEvent')]")]
            has = len(mine) < len(t["resources"])
            assert has == bp.calls_parser(mine), p["id"]
            seen += has
    # three hunting queries call it, and of the workbook pieces: all four together, Operations and Detection & Response
    # (Cost & Value and Discovery & Assessment run on any workspace); Sources stored only in the Abstract table does not
    assert seen == 6


def _arm_ttk():
    module = os.environ.get("ARM_TTK_PSD1", "/opt/arm-ttk/arm-ttk/arm-ttk.psd1")
    if not shutil.which("pwsh") or not Path(module).is_file():
        if os.environ.get("REQUIRE_TOOLS") == "1":
            pytest.fail("pwsh and arm-ttk are required (REQUIRE_TOOLS=1)")
        pytest.skip("pwsh or arm-ttk not installed")
    return module


@pytest.mark.tools
def test_arm_ttk_passes_on_every_piece():
    module = _arm_ttk()
    skips = ",".join(f"'{s}'" for s in ["apiVersions Should Be Recent", "Template Should Not Contain Blanks",
                                         "DeploymentTemplate Must Not Contain Hardcoded Uri", *PIECE_SKIPS])
    roots = ",".join(f"'{r}'" for r in (bp.OUT, bp.DOUT))
    script = (f"Import-Module '{module}'; $n=0; $t=0; $bad=@(); foreach ($root in @({roots})) {{ foreach ($d in (Get-ChildItem $root -Directory)) {{ "
              f"$r = @(Test-AzTemplate -TemplatePath $d.FullName -Skip {skips}); $n++; $t += $r.Count; "
              "foreach ($x in $r) { if (-not $x.Passed) { $bad += ($d.Name + ': ' + $x.Name) } } } }; "
              "'folders ' + $n + ' tests ' + $t; $bad")
    r = subprocess.run(["pwsh", "-NoProfile", "-Command", script], capture_output=True, text=True, timeout=1800)
    lines = r.stdout.strip().splitlines()
    assert lines and lines[0].startswith("folders "), r.stdout + r.stderr
    n = int(lines[0].split()[1])
    assert n == len(list(bp.OUT.iterdir())) - 1 + len(list(bp.DOUT.iterdir())) - 1   # every folder, catalog.json aside
    got = set(lines[1:])
    waived = {f"{piece}: {check}" for piece, check in ONE_PIECE_SKIPS}
    assert got == waived, "\n".join(sorted(got ^ waived))      # a skip that is no longer needed fails too
