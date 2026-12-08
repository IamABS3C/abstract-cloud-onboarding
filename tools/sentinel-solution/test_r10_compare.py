"""Round 10 (installer 1.2.0): the assessment and comparison report ships with the installer. compare.py and what it reads
are files of the manifest, checked by sha256 like every other file, run from the folder they were installed into, with the
standard library only, and say nothing that belongs to this repository. Each test failed on main 6b86c4cb."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE / "cli"))
sys.path.insert(0, str(REPO))
import build_cli as bc  # noqa: E402

OUT = bc.OUT
MANIFEST = json.loads((OUT / "manifest.json").read_text())
LAB = HERE / "lab" / "evidence" / "451-assessment-with-source-coverage-lab-workspace" / "assessment.json"
BUNDLE = ["compare.py", "suite_gate.py", "source_coverage.py", "source-coverage.json", "microsoft-facts.json",
          "abstract-logo-black.svg", "abstract-logo-white.svg"]
# What only makes sense inside this repository or this company, in a file that is published.
INTERNAL = re.compile(r"(?i)tools/|/Users/|~/|\.claude|APIPhany|Notion|Linear AE|linear\.app|Matt\b|Herbert|\bround \d+\b|review finding|"
                      r"\bevidence \d{2,}|lab evidence|\bthe lab\b|lab workspace|INTEGRATION-INDEX|facts file|this repository|"
                      r"checkout|vendor-practices research|\bacme\b|\bqa1\b")


def test_the_report_files_are_in_the_manifest_with_their_sha256():
    files = {f["path"]: f["sha256"] for f in MANIFEST["files"]}
    for name in BUNDLE:
        assert name in files, name
        assert hashlib.sha256((OUT / name).read_bytes()).hexdigest() == files[name], name
    assert MANIFEST["compare"] == {"script": "compare.py", "files": BUNDLE, "python": "3.9"}


def test_the_report_files_are_on_the_publish_allowlist():
    from tools.templates import publish
    globs = publish.SHARED_GLOBS["_cli"]
    for name in BUNDLE:
        assert publish._allowed(PurePosixPath("abstract-sentinel") / name, set(), globs, globs, set()), name


@pytest.mark.parametrize("name", BUNDLE)
def test_no_internal_wording_in_a_shipped_report_file(name):
    text = (OUT / name).read_text()
    bad = sorted({m.group(0) for m in INTERNAL.finditer(text)})
    assert not bad, bad


def test_the_shipped_facts_are_the_microsoft_facts_alone():
    shipped = json.loads((OUT / "microsoft-facts.json").read_text())
    full = json.loads((HERE / "content" / "workbooks" / "facts" / "assessment-facts.json").read_text())
    assert set(shipped) == {"microsoft_facts"} and shipped["microsoft_facts"] == full["microsoft_facts"]


def _python():
    for p in ("/usr/bin/python3", shutil.which("python3")):
        if p and Path(p).exists():
            v = subprocess.run([p, "-c", "import sys; print(sys.version_info[:2] >= (3, 9))"], capture_output=True, text=True).stdout
            if v.strip() == "True":
                return p
    pytest.skip("no Python 3.9 or later")


def test_the_installed_copy_runs_alone_and_writes_the_same_page_as_the_repository(tmp_path):
    """Copied to a flat folder, run with -I (no site packages, no current folder on the path) by the oldest Python it
    supports where one is at hand: the page is the page the repository's compare.py writes for the same assessment."""
    flat = tmp_path / "installed"
    flat.mkdir()
    for name in BUNDLE + ["assessment.json"]:
        shutil.copy(OUT / name, flat / name)
    script = ("import json, sys; sys.path.insert(0, sys.argv[1]); import compare; "
              "print(compare.page(json.load(open(sys.argv[2]))), end='')")
    r = subprocess.run([_python(), "-I", "-B", "-c", script, str(flat), str(LAB)], capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    sys.path.insert(0, str(REPO / "tools" / "sentinel-discovery"))
    import compare
    assert r.stdout == compare.page(json.loads(LAB.read_text()))
    assert not list(flat.rglob("__pycache__"))


def test_the_report_names_no_repository_path():
    sys.path.insert(0, str(REPO / "tools" / "sentinel-discovery"))
    import compare
    params = {k: {"source": s} for k, s in zip(compare.CATALOG["defaults"], compare.PARAMETER_SOURCES)}
    assert not any("tools/" in p["source"] for p in params.values())
    assert "tools/" not in compare.METHOD["abstract_line"] and "INTEGRATION-INDEX" not in compare.METHOD["abstract_line"]


def test_the_installed_module_never_reads_the_repository():
    psm1 = (OUT / "AbstractSentinel.psm1").read_text()
    assert "tools/sentinel-discovery" not in psm1 and "a copy of this repository" not in psm1
    item = next(i for i in MANIFEST["items"] if i["id"] == "compare")
    assert "repository" not in item["what"] + item["needs"] and "Python 3.9" in item["needs"]


def test_the_destinations_gate_reads_python_files(tmp_path):
    from tools.templates import publish_destinations as pd
    (tmp_path / "x.py").write_text('SUB = "/subscriptions/12345678-1234-1234-1234-123456789abc"\n')
    problems = pd.extra_problems(tmp_path, "zzzz")
    assert any("x.py" in p and "subscription" in p for p in problems), problems


def test_az_is_found_by_path_so_windows_runs_az_cmd():
    """On Windows the Azure CLI is az.cmd, which subprocess does not find by the bare name: every call goes through the
    path shutil.which resolves."""
    for f in (REPO / "tools/sentinel-discovery/compare.py", HERE / "content/workbooks/suite_gate.py"):
        text = f.read_text()
        assert '["az"' not in text and "shutil.which(\"az\")" in text, f.name
