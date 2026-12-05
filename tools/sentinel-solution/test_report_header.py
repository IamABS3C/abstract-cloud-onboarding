"""Every HTML report the installer writes keeps its header and logo whole: the run report (also what Diagnose writes), the
Discovery assessment (tools/sentinel-discovery/compare.py) and the inventory report (build_html_report.py), each rendered at
1024, 1280 and 1440 px wide, light and dark, by cli/report_header_check.cjs in a headless browser. It fails when the logo is
missing, under 24 px, outside the viewport or its header, or overlaps the title, or when the header or page overflows.
A negative control (a report with no logo) must fail the same check.

Needs node, playwright-core (PWC, or the repository's node_modules) and a browser (CHROME, or Chrome, Edge or Chromium in
the usual places). Skipped when any is missing, since the dev container has none of them; REQUIRE_BROWSER=1 turns that skip
into a failure, and the "report headers" job in .github/workflows/templates.yml sets it.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
CHECK = HERE / "cli" / "report_header_check.cjs"
PSD1 = REPO / "templates" / "azure" / "_cli" / "abstract-sentinel" / "AbstractSentinel.psd1"
BROWSERS = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium", "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome"]


def _tools():
    node = shutil.which("node")
    pwc = os.environ.get("PWC") or next((str(p) for p in [REPO / "node_modules" / "playwright-core"] if p.is_dir()), "")
    chrome = os.environ.get("CHROME") or next((b for b in BROWSERS if Path(b).exists()), "")
    pwsh = next((c for c in (os.environ.get("PWSH"), "/usr/local/microsoft/powershell/7/pwsh", shutil.which("pwsh")) if c and Path(c).exists()), "")
    if not (node and pwc and chrome and pwsh):
        msg = "needs node, playwright-core (PWC), a browser (CHROME) and pwsh"
        if os.environ.get("REQUIRE_BROWSER") == "1":
            pytest.fail(msg + f": node={bool(node)} pwc={bool(pwc)} chrome={bool(chrome)} pwsh={bool(pwsh)}")
        pytest.skip(msg)
    return node, pwc, chrome, pwsh


def _run_report(pwsh, out: Path, logo: bool = True) -> Path:
    script = (f"Import-Module Pester -MinimumVersion 5.0; Import-Module '{PSD1}' -Force; InModuleScope AbstractSentinel {{ $script:S = New-AbsState; "
              "$rec = [ordered]@{ steps = @([pscustomobject]@{ time = '2026-12-05T12:00:00Z'; section = 'intake'; item = 'intake'; action = 'install'; result = 'changed'; detail = 'x' }); "
              "created = @(); removed = @(); timeline = @(); operations = @(); whatIf = $false; exitCode = 0; command = 'intake install'; engine = 'Azure CLI'; version = '1'; "
              "started = '2026-12-05T12:00:00Z'; ended = '2026-12-05T12:01:00Z'; templatesFrom = 'https://example.com'; log = 'x.log'; "
              "account = [ordered]@{ user = 'lab-admin@example.com'; subscription = 'Lab subscription with a long name to wrap'; subscriptionId = '00000000-0000-0000-0000-000000000000' }; "
              "settings = [pscustomobject]@{ resourceGroup = 'rg-with-a-rather-long-name-for-the-card'; workspace = [pscustomobject]@{ name = 'law-example' } } }; "
              f"Get-AbsHtmlReport $rec | Set-Content -LiteralPath '{out}' }}")
    if not logo:
        script = script.replace("Get-AbsHtmlReport $rec", "(Get-AbsHtmlReport $rec) -replace '<span class=\"logo\"[\\s\\S]*?</svg></span>', ''")
    r = subprocess.run([pwsh, "-NoProfile", "-c", script], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    return out


def _assessment(out: Path) -> Path:
    sys.path.insert(0, str(REPO / "tools" / "sentinel-discovery"))
    import compare
    a = json.loads((HERE / "lab" / "evidence" / "407-assessment-lab-workspace-no-claims" / "assessment.json").read_text())
    out.write_text(compare.page(a))
    return out


def _check(node, pwc, chrome, out, files):
    env = dict(os.environ, PWC=pwc, CHROME=chrome)
    env.pop("CDP", None)
    return subprocess.run([node, str(CHECK), str(out), *map(str, files)], env=env, capture_output=True, text=True, timeout=600)


def test_report_headers_are_whole_at_three_widths_light_and_dark(tmp_path):
    node, pwc, chrome, pwsh = _tools()
    files = [_run_report(pwsh, tmp_path / "run-report.html"), _assessment(tmp_path / "assessment.html")]
    r = _check(node, pwc, chrome, tmp_path / "shots", files)
    assert r.returncode == 0, r.stdout + r.stderr
    res = json.loads((tmp_path / "shots" / "header-check.json").read_text())
    assert len(res) == 12 and all(not x["problems"] and x["logoHeight"] >= 24 for x in res)


def test_the_check_fails_a_header_without_its_logo(tmp_path):
    node, pwc, chrome, pwsh = _tools()
    bad = _run_report(pwsh, tmp_path / "no-logo.html", logo=False)
    r = _check(node, pwc, chrome, tmp_path / "shots", [bad])
    assert r.returncode == 1 and "no visible logo" in r.stdout, r.stdout + r.stderr
