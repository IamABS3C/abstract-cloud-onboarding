"""The guided menu installers (menu/build_menus.py): current with their sources, lint-clean, the help lists every option,
the menu renders as recorded, colour falls back cleanly, and scripted non-interactive runs (against a stand-in for the
Azure CLI, menu/tests/fake_az.py) send Azure exactly what the choices say and never write a secret to the log or a
command line.

  python tools/sentinel-solution/test_menus.py --record   rewrite the menu snapshots after a deliberate change
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
MENU = HERE / "menu"
sys.path.insert(0, str(MENU))
import build_menus as bm  # noqa: E402

SH = bm.OUTPUTS["sentinel-menu.sh"]
DSH = bm.OUTPUTS["discovery-menu.sh"]
PS = bm.OUTPUTS["sentinel-menu.ps1"]
DPS = bm.OUTPUTS["discovery-menu.ps1"]
FIX = MENU / "tests" / "fixtures"
FAKE = MENU / "tests" / "fake_az.py"
PWSH = os.environ.get("PWSH") or shutil.which("pwsh")


def need(tool):
    if not tool or not shutil.which(tool):
        if os.environ.get("REQUIRE_TOOLS") == "1":
            pytest.fail(f"{tool} is required (REQUIRE_TOOLS=1)")
        pytest.skip(f"{tool} not installed")
    return tool


def test_scripts_are_current():
    r = subprocess.run([sys.executable, str(MENU / "build_menus.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_menus_offer_every_vendor_family_and_piece_of_the_form():
    d = bm.data()
    text = SH.read_text()
    for v in d["vendors"]:
        assert f"'{v['option']}|" in text
    for p in json.loads((bm.bp.OUT / "catalog.json").read_text())["pieces"]:
        assert f"'{p['id']}|{p['group']}|" in text
        assert f'"id": "{p["id"]}"' in PS.read_text()
    choices = {c["value"] for c in d["choices"]}
    assert choices == {v for v, _l, _t in bm.bf.CHOICES} - {"custom"}


@pytest.mark.parametrize("script", [SH, DSH], ids=lambda p: p.name)
def test_bash_parses_and_help_lists_every_option(script):
    assert subprocess.run(["bash", "-n", str(script)]).returncode == 0
    r = subprocess.run(["bash", str(script), "--help"], capture_output=True, text=True)
    assert r.returncode == 0
    parsed = set(re.findall(r"^\s+(--[a-z-]+)\)", script.read_text(), re.M))
    assert parsed and all(o in r.stdout for o in parsed), sorted(o for o in parsed if o not in r.stdout)


@pytest.mark.tools
@pytest.mark.parametrize("script", [SH, DSH], ids=lambda p: p.name)
def test_shellcheck(script):
    need("shellcheck")
    r = subprocess.run(["shellcheck", "-S", "warning", str(script)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


def _pwsh():
    if not PWSH or subprocess.run([PWSH, "-NoProfile", "-c", "exit 0"], capture_output=True).returncode != 0:
        if os.environ.get("REQUIRE_TOOLS") == "1":
            pytest.fail("pwsh is required (REQUIRE_TOOLS=1)")
        pytest.skip("pwsh not installed or not working (set PWSH to a working pwsh)")
    return PWSH


@pytest.mark.tools
@pytest.mark.parametrize("script", [PS, DPS], ids=lambda p: p.name)
def test_powershell_parses_and_passes_psscriptanalyzer(script):
    pwsh = _pwsh()
    r = subprocess.run([pwsh, "-NoProfile", "-c", f"$t=$null;$e=$null;[System.Management.Automation.Language.Parser]::ParseFile('{script}',[ref]$t,[ref]$e)|Out-Null;$e.Count"],
                       capture_output=True, text=True)
    assert r.stdout.strip() == "0", r.stdout + r.stderr
    r = subprocess.run([pwsh, "-NoProfile", "-c", "if (-not (Get-Module -ListAvailable PSScriptAnalyzer)) { 'missing'; exit }; "
                        f"@(Invoke-ScriptAnalyzer -Path '{script}' -Severity Warning,Error | ForEach-Object {{ $_.RuleName + ' ' + $_.Line }}) -join [char]10"],
                       capture_output=True, text=True)
    if r.stdout.strip() == "missing":
        pytest.skip("PSScriptAnalyzer not installed")
    assert r.stdout.strip() == "", r.stdout


@pytest.mark.tools
@pytest.mark.parametrize("script", [PS, DPS], ids=lambda p: p.name)
def test_powershell_parameters_are_documented(script):
    pwsh = _pwsh()
    r = subprocess.run([pwsh, "-NoProfile", "-c", f"(Get-Command '{script}').Parameters.Keys -join ','"], capture_output=True, text=True)
    names = set(r.stdout.strip().split(",")) - {"Verbose", "Debug", "ErrorAction", "WarningAction", "InformationAction", "ProgressAction",
                                                 "ErrorVariable", "WarningVariable", "InformationVariable", "OutVariable", "OutBuffer", "PipelineVariable"}
    assert "Action" in names and "NonInteractive" in names and "Yes" in names
    text = script.read_text()
    assert ".SYNOPSIS" in text and ".EXAMPLE" in text and "-NonInteractive" in text


def _render(cmd, stdin="0\n", env_extra=None, tmp=None):
    env = dict(os.environ, NO_COLOR="1", TERM="xterm-256color")
    env.update(env_extra or {})
    r = subprocess.run(cmd, input=stdin, capture_output=True, text=True, env=env, cwd=tmp, timeout=120)
    lines = [re.sub(r"Log file: .*", "Log file: <log>", ln).rstrip() for ln in r.stdout.splitlines()]
    return r, "\n".join(lines) + "\n"


SNAPS = {"sentinel-menu.sh.txt": lambda t: ["bash", str(SH), "--log", str(t / "x.log")],
         "discovery-menu.sh.txt": lambda t: ["bash", str(DSH), "--log", str(t / "x.log")]}


@pytest.mark.parametrize("name", list(SNAPS))
def test_menu_rendering_matches_the_snapshot(name, tmp_path):
    r, text = _render(SNAPS[name](tmp_path), tmp=tmp_path)
    assert r.returncode == 0, r.stderr
    assert "\x1b[" not in r.stdout, "NO_COLOR must turn colour off"
    assert text == (FIX / name).read_text()


@pytest.mark.parametrize("script", [SH, DSH], ids=lambda p: p.name)
def test_colour_is_brand_pink_on_a_terminal_and_off_otherwise(script, tmp_path):
    src = script.read_text()
    assert "38;2;255;33;107m" in src   # #FF216B as ANSI truecolor
    r, _ = _render(["bash", str(script), "--log", str(tmp_path / "x.log")], env_extra={"NO_COLOR": "", "TERM": "dumb"}, tmp=tmp_path)
    assert "\x1b[" not in r.stdout   # a dumb terminal, and a pipe, get plain text


@pytest.mark.tools
def test_powershell_menu_rendering_matches_the_snapshot(tmp_path):
    pwsh = _pwsh()
    r, text = _render([pwsh, "-NoProfile", "-File", str(PS), "-LogFile", str(tmp_path / "x.log")], tmp=tmp_path)
    assert r.returncode == 0, r.stderr
    assert "\x1b[" not in r.stdout
    assert text == (FIX / "sentinel-menu.ps1.txt").read_text()


# ---------------------------------------------------------------------------------------------------------------------
# Scripted runs against the stand-in Azure CLI
# ---------------------------------------------------------------------------------------------------------------------
def _fake(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    (bindir / "az").write_text(f"#!/bin/sh\nexec {sys.executable} {FAKE} \"$@\"\n")
    (bindir / "az").chmod(0o755)
    rec = tmp_path / "calls.jsonl"
    rec.write_text("")
    return {"PATH": f"{bindir}:{os.environ['PATH']}", "FAKE_AZ_RECORD": str(rec)}, rec


def _run(tmp_path, *args):
    env, rec = _fake(tmp_path)
    log = tmp_path / "menu.log"
    r = subprocess.run(["bash", str(SH), "--non-interactive", "--log", str(log), *args], capture_output=True, text=True,
                       env=dict(os.environ, NO_COLOR="1", **env), cwd=tmp_path, timeout=300)
    calls = [json.loads(ln) for ln in rec.read_text().splitlines() if ln.strip()]
    return r, calls, log.read_text()


def test_scripted_full_deployment_sends_the_choices(tmp_path):
    r, calls, log = _run(tmp_path, "--yes", "--action", "deploy", "--resource-group", "rg-menu", "--workspace", "ws-menu",
                         "--vendors", "okta,crowdstrike-fdr", "--store-once", "--asim", "Authentication,Dns", "--content-hub")
    assert r.returncode == 0, r.stdout + r.stderr
    create = [c for c in calls if c["argv"][:3] == ["deployment", "group", "create"]]
    assert len(create) == 1
    p = {k: v["value"] for k, v in create[0]["file"]["parameters"].items()}
    assert p["nativeVendors"] == ["okta", "crowdstrike-fdr"]
    assert p["laneFamilies"] == ["endpoint"]          # crowdstrike-fdr runs only on its family rule, so its family is added
    assert p["excludeAsimFromAbstractTable"] is True and p["enableAsim"] is True and p["asimSchemas"] == ["Authentication", "Dns"]
    assert p["installContentHubSolutions"] is True and p["createWorkspace"] is False and p["workspaceName"] == "ws-menu"
    assert p["deployDataPlane"] is True and p["deployContent"] is True and p["tags"] == {"abstract-created-by": "abstract-sentinel-menu"}
    assert "--template-file" in create[0]["argv"]
    assert any(c["argv"][:3] == ["deployment", "group", "what-if"] for c in calls)   # previewed before the change


def test_non_interactive_change_needs_yes(tmp_path):
    r, calls, log = _run(tmp_path, "--action", "deploy", "--resource-group", "rg-menu", "--workspace", "ws-menu", "--choice", "content")
    assert r.returncode == 5
    assert not [c for c in calls if c["argv"][:3] == ["deployment", "group", "create"]]
    assert "add --yes" in r.stderr


def test_what_if_only_changes_nothing(tmp_path):
    r, calls, _ = _run(tmp_path, "--yes", "--what-if-only", "--action", "deploy", "--resource-group", "rg-menu", "--workspace", "ws-menu")
    assert r.returncode == 0
    assert not [c for c in calls if c["argv"][:3] == ["deployment", "group", "create"]]


def test_unknown_vendor_is_refused_with_what_to_do(tmp_path):
    r, calls, _ = _run(tmp_path, "--yes", "--action", "deploy", "--resource-group", "rg-menu", "--workspace", "ws-menu", "--vendors", "nope")
    assert r.returncode == 2 and "--list vendors" in r.stderr
    assert not [c for c in calls if c["argv"][:2] == ["deployment", "group"]]


def test_piece_deploys_its_own_template_and_never_logs_a_secret(tmp_path):
    secret = "S3cret-Value-Never-Logged"
    r, calls, log = _run(tmp_path, "--yes", "--action", "piece", "--piece", "abstract-destination", "--resource-group", "rg-menu",
                         "--param", "destinationName=sentinel-lab", "--param", "abstractVendorAccountId=Vend0r", "--param", "abstractClientId=c1",
                         "--param", "apiKeyVaultName=kv1", "--param", f"abstractClientSecret={secret}")
    assert r.returncode == 0, r.stdout + r.stderr
    create = [c for c in calls if c["argv"][:3] == ["deployment", "group", "create"]][0]
    assert create["argv"][create["argv"].index("--template-file") + 1].endswith("_pieces/azure-destination-sentinel-solution/abstract-destination/azuredeploy.json")
    assert create["argv"][create["argv"].index("-n") + 1] == "abstract-piece-abstract-destination"
    assert create["file"]["parameters"]["abstractClientSecret"]["value"] == secret   # reached Azure through the private file
    assert secret not in log and secret not in r.stdout + r.stderr
    assert all(secret not in " ".join(c["argv"]) for c in calls)                    # never on a command line
    assert "(hidden)" in log
    assert not list(tmp_path.glob("abstract-params.*"))


def test_rule_piece_installs_off_unless_asked(tmp_path):
    r, calls, _ = _run(tmp_path, "--yes", "--action", "piece", "--piece", "rule-high-or-critical", "--resource-group", "rg-menu", "--workspace", "ws-menu")
    assert r.returncode == 0, r.stdout + r.stderr
    p = [c for c in calls if c["argv"][:3] == ["deployment", "group", "create"]][0]["file"]["parameters"]
    assert p["workspace"]["value"] == "ws-menu" and p.get("enableRule", {"value": False})["value"] is False


def record():
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        for name, cmd in SNAPS.items():
            _r, text = _render(cmd(t), tmp=t)
            (FIX / name).write_text(text)
        if PWSH:
            _r, text = _render([PWSH, "-NoProfile", "-File", str(PS), "-LogFile", str(t / "x.log")], tmp=t)
            (FIX / "sentinel-menu.ps1.txt").write_text(text)
    print("snapshots written")


if __name__ == "__main__" and "--record" in sys.argv:
    record()
