"""abstract-sentinel, the combined installer (cli/build_cli.py): the build is current, the manifest lists every file and
template with its sha256, every published file is on the publish allowlist, customer-facing words follow the house rules,
every action and option of the four old menus has a command here, the Pester suite passes, PSScriptAnalyzer and shellcheck
report nothing, and the two one-line starts install from a web address, refuse a tampered file and start the tool.

  python -m pytest tools/sentinel-solution/test_cli.py -q
  REQUIRE_TOOLS=1 makes a missing pwsh, Pester, PSScriptAnalyzer or shellcheck a failure instead of a skip; with it, the
  pinned Pester and PSScriptAnalyzer are saved from PSGallery into a temporary folder when they are not installed.
"""
import functools
import hashlib
import http.server
import json
import os
import re
import shutil
import socketserver
import subprocess
import sys
import threading
from pathlib import Path, PurePosixPath

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE / "cli"))
sys.path.insert(0, str(REPO))
import build_cli as bc  # noqa: E402

OUT = bc.OUT
AZURE = bc.AZURE
MANIFEST = json.loads((OUT / "manifest.json").read_text())
PSM1 = OUT / "AbstractSentinel.psm1"
PESTER = ("Pester", "5.7.1")
ANALYZER = ("PSScriptAnalyzer", "1.25.0")


def _required(what):
    if os.environ.get("REQUIRE_TOOLS") == "1":
        pytest.fail(f"{what} is required (REQUIRE_TOOLS=1)")
    pytest.skip(f"{what} not available")


@functools.lru_cache(maxsize=1)
def _pwsh_path():
    for cand in (os.environ.get("PWSH"), "/usr/local/microsoft/powershell/7/pwsh", shutil.which("pwsh")):
        if cand and Path(cand).exists() and subprocess.run([cand, "-NoProfile", "-c", "exit 0"], capture_output=True).returncode == 0:
            return cand
    return None


def pwsh():
    p = _pwsh_path()
    if not p:
        _required("pwsh (set PWSH to a working pwsh)")
    return p


@pytest.fixture(scope="session")
def ps_modules(tmp_path_factory):
    """A PSModulePath that has the pinned Pester and PSScriptAnalyzer: installed ones, or saved into a temp folder in CI."""
    p = pwsh()
    extra = tmp_path_factory.mktemp("psmodules")
    env = dict(os.environ)
    for name, ver in (PESTER, ANALYZER):
        have = subprocess.run([p, "-NoProfile", "-c", f"[bool](Get-Module -ListAvailable {name} | Where-Object Version -eq '{ver}')"],
                              capture_output=True, text=True).stdout.strip()
        if have == "True":
            continue
        if os.environ.get("REQUIRE_TOOLS") != "1":
            pytest.skip(f"{name} {ver} not installed")
        r = subprocess.run([p, "-NoProfile", "-c", f"Save-Module -Name {name} -RequiredVersion {ver} -Repository PSGallery -Path '{extra}' -Force"],
                           capture_output=True, text=True, timeout=600)
        assert r.returncode == 0, r.stdout + r.stderr
    env["PSModulePath"] = str(extra) + os.pathsep + env.get("PSModulePath", "")
    return env


def test_build_is_current():
    r = subprocess.run([sys.executable, str(HERE / "cli" / "build_cli.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_banner_is_the_official_logo_and_each_layout_fits_its_width():
    """banner.json is rendered from the official SVGs (their sha256 recorded), the module carries it, and each layout's art
    plus its fixed text fits the window widths that pick it: A at 110 or more, B from 90 to 109, C under 90."""
    data = json.loads((HERE / "cli" / "banner" / "banner.json").read_text())
    for svg, sha in data["sources"].items():
        assert hashlib.sha256((HERE / "brand" / "assets" / svg).read_bytes()).hexdigest() == sha, f"{svg} changed: run banner/make_banner.py"
    lay = data["layouts"]
    assert {k: v["source"] for k, v in lay.items()} == {"A": "abstract-logo-white.svg", "B": "official-mark.svg", "C": "official-mark.svg"}
    width = {k: max(len(r) for r in v["rows"]) for k, v in lay.items()}
    assert width["A"] <= 110
    assert width["B"] + 3 + len("SECURITY FOR MICROSOFT SENTINEL") < 90
    assert width["C"] + 3 + len("abstract  Security for Microsoft Sentinel") < 90
    for v in lay.values():   # ASCII art: printable ASCII only, each ink character with a colour
        assert all(c[0] == " " or (32 < ord(c[0]) < 127 and c[1]) for r in v["rows"] for c in r)
    psm1 = (OUT / "AbstractSentinel.psm1").read_text()
    assert "$script:BannerArt = @{" in psm1 and "$script:BannerArt256 = @{" in psm1 and "@@BANNERART@@" not in psm1
    plain = psm1.split("$script:BannerArtPlain = @{", 1)[1].split("$script:BannerArtWidth", 1)[0]
    assert "`e" not in plain and "\x1b" not in plain and "#" in plain   # the no-colour art: the same characters, no escape code


def test_banner_json_matches_the_svgs_when_the_renderer_is_here():
    if not shutil.which("rsvg-convert"):
        pytest.skip("rsvg-convert is not installed")
    pytest.importorskip("PIL")
    r = subprocess.run([sys.executable, str(HERE / "cli" / "banner" / "make_banner.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_manifest_lists_every_file_and_template_with_its_sha256():
    for f in MANIFEST["files"]:
        assert hashlib.sha256((OUT / f["path"]).read_bytes()).hexdigest() == f["sha256"], f["path"]
    names = {f["path"] for f in MANIFEST["files"]}
    assert names == {p.name for p in OUT.iterdir()} - {"manifest.json"}
    items = MANIFEST["items"]
    assert len({i["id"] for i in items}) == len(items)
    for i in items:
        if i["kind"] == "template":
            assert hashlib.sha256((AZURE / i["template"]).read_bytes()).hexdigest() == i["sha256"], i["id"]
    pieces = json.loads((AZURE / "_pieces/azure-destination-sentinel-solution/catalog.json").read_text())["pieces"]
    ids = {i["id"] for i in items}
    missing = [p["id"] for p in pieces if p["id"] not in ids]
    assert not missing, f"catalog pieces with no item: {missing}"
    sections = {i["section"] for i in items}
    assert sections == {"identity", "workspace", "intake", "content", "playbooks", "abstract", "discovery"}
    print(f"\n{len(items)} items, {sum(i['kind'] == 'template' for i in items)} templates, all sha256 match")


def test_every_published_file_is_on_the_publish_allowlist():
    from tools.templates import publish
    assert "_cli" in publish.SHARED_DIRS
    globs = publish.SHARED_GLOBS["_cli"]
    for p in OUT.iterdir():
        assert publish._allowed(PurePosixPath("abstract-sentinel") / p.name, set(), globs, globs, set()), p.name
    assert not publish._allowed(PurePosixPath("abstract-sentinel/notes.txt"), set(), globs, globs, set())


def test_public_address_comes_from_the_one_base_setting():
    """Every public address the tool uses is built from tools/templates/homes.json (the destinations repository), never
    written into the sources: the one-line starts, the manifest and every file the installer fetches sit below one base."""
    from tools.templates import homes
    assert bc.RAW_PATH.startswith(f"/{homes.DESTINATIONS}/{homes.BRANCH}/")
    for rel in ("_cli/abstract-sentinel/install.sh", "_cli/abstract-sentinel/manifest.json",
                "azure-destination-sentinel-solution/azuredeploy.json", "azure-destination-sentinel-discovery/azuredeploy.json",
                "_pieces/azure-destination-sentinel-solution/catalog.json"):
        assert bc.RAW_HOST + bc.RAW_PATH + "/" + rel == homes.raw_file("templates/azure/" + rel), rel
    assert MANIFEST["raw"] == {"host": bc.RAW_HOST, "path": bc.RAW_PATH}
    for f in [*(HERE / "cli" / "src").rglob("*.ps1"), *(HERE / "cli" / "src").rglob("*.sh"), HERE / "cli" / "build_cli.py"]:
        assert "abstract-cloud-templates" not in f.read_text() and "absec-destinations" not in f.read_text(), f.name
    for name in ("AbstractSentinel.psm1", "install.ps1", "install.sh"):
        assert bc.RAW_PATH in (OUT / name).read_text(), name


def test_published_files_name_no_folder_of_the_public_repository():
    """The publisher refuses a link to a folder of the public repository: the address is built from two parts."""
    from tools.templates import homes
    for p in OUT.iterdir():
        text = p.read_text()
        for repo in (homes.DESTINATIONS, homes.ONBOARDING):
            assert f"github.com/{repo}/tree" not in text, p.name
            assert f"raw.githubusercontent.com/{repo}" not in text, p.name
        assert "/Users/" not in text, p.name


def _strings(text):
    for i, line in enumerate(text.split("\n"), 1):
        if line.strip().startswith("#"):
            continue
        for a, b in re.findall(r"'([^']{3,})'|\"([^\"]{3,})\"", line):
            yield i, a or b


def test_customer_facing_words():
    """No 'lane', 'catch-all', 'data plane', 'only', 'first' or 'best', and no other pipeline vendor, in anything a customer
    reads: the menu and messages, the manifest's labels and texts. Real content names are kept as Sentinel shows them."""
    bad = []
    for s in bc.visible_strings(MANIFEST):
        x = s
        for n in bc.KEPT_NAMES:
            x = x.replace(n, "")
        if bc.BANNED.search(x.replace("read-only", "")) or bc.OTHER_VENDORS.search(x):
            bad.append(("manifest", s[:120]))
    for name in ("AbstractSentinel.psm1", "install.ps1", "install.sh"):
        for i, s in _strings((OUT / name).read_text()):
            if bc.BANNED.search(s.replace("read-only", "")) or bc.OTHER_VENDORS.search(s):
                bad.append((f"{name}:{i}", s[:120]))
    assert not bad, bad
    # the check itself catches a planted word
    assert bc.BANNED.search("Abstract is the best") and bc.BANNED.search("a lane") and bc.OTHER_VENDORS.search("like Cribl")


def _old_menu_surface():
    """Every action and option of the four menus abstract-sentinel replaced, frozen when their sources were removed."""
    d = json.loads((HERE / "cli" / "tests" / "old-menu-surface.json").read_text())
    return {tuple(a) for a in d["actions"]}, set(d["options"])


def test_every_old_menu_action_and_option_has_a_command():
    actions, flags = _old_menu_surface()
    text = PSM1.read_text()
    known = set(re.findall(r"'([a-z][a-z-]*)'", text[text.index("$script:ValueFlags"):text.index("function ConvertFrom-AbsArgs")]))
    # PowerShell-only names of the old menus that are this tool's own options under another spelling
    known |= set(re.findall(r"'([a-z][a-z-]*)'", text[text.index("$script:SwitchFlags"):text.index("function ConvertFrom-AbsArgs")]))
    missing = sorted(f for f in flags if f not in known)
    assert not missing, f"old options with no equivalent: {missing}"
    p = pwsh()
    script = ["$m = Import-Module '%s' -PassThru" % (OUT / "AbstractSentinel.psd1")]
    for menu, a in sorted(actions):
        extra = "'--piece','rule-finding'," if a == "piece" else ""
        script.append(f"& $m {{ $x = Convert-AbsLegacy (ConvertFrom-AbsArgs @('--action','{a}',{extra}'--yes')) '{menu}'; '{menu}:{a}=' + $x.Command }}")
    r = subprocess.run([p, "-NoProfile", "-c", "; ".join(script)], capture_output=True, text=True)
    mapped = dict(line.split("=", 1) for line in r.stdout.split() if "=" in line)
    assert r.returncode == 0, r.stderr
    unmapped = [f"{m}:{a}" for m, a in actions if not mapped.get(f"{m}:{a}")]
    assert not unmapped, unmapped
    print(f"\nold menu actions mapped: {len(actions) - len(unmapped)} of {len(actions)}; options: {len(flags) - len(missing)} of {len(flags)}")


@pytest.mark.tools
def test_pester_suite(ps_modules):
    p = pwsh()
    cmd = (f"Import-Module Pester -RequiredVersion {PESTER[1]}; $c = New-PesterConfiguration; $c.Run.Path = '{HERE / 'cli' / 'tests'}'; "
           "$c.Run.PassThru = $true; $c.Output.Verbosity = 'None'; $r = Invoke-Pester -Configuration $c; "
           "'PESTER passed=' + $r.PassedCount + ' failed=' + $r.FailedCount + ' skipped=' + $r.SkippedCount; "
           "$r.Failed | ForEach-Object { 'FAILED ' + $_.ExpandedPath + ': ' + $_.ErrorRecord[0].Exception.Message }")
    env = dict(ps_modules, NO_COLOR="1")
    r = subprocess.run([p, "-NoProfile", "-c", cmd], capture_output=True, text=True, timeout=900, env=env)
    line = next((x for x in r.stdout.splitlines() if x.startswith("PESTER ")), "")
    print("\n" + line)
    assert re.search(r"failed=0 ", line + " "), r.stdout[-4000:] + r.stderr[-2000:]
    assert int(re.search(r"passed=(\d+)", line).group(1)) >= 27


@pytest.mark.tools
def test_psscriptanalyzer_reports_nothing(ps_modules):
    p = pwsh()
    files = [OUT / "AbstractSentinel.psm1", OUT / "install.ps1", HERE / "cli" / "tests" / "AbstractSentinel.Tests.ps1"]
    cmd = (f"Import-Module PSScriptAnalyzer -RequiredVersion {ANALYZER[1]}; "
           + "; ".join(f"Invoke-ScriptAnalyzer -Path '{f}' | ForEach-Object {{ '{f.name}:' + $_.Line + ' ' + $_.Severity + ' ' + $_.RuleName }}" for f in files[:2]))
    r = subprocess.run([p, "-NoProfile", "-c", cmd], capture_output=True, text=True, timeout=600, env=ps_modules)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "", r.stdout


@pytest.mark.tools
def test_shellcheck_install_sh():
    if not shutil.which("shellcheck"):
        _required("shellcheck")
    r = subprocess.run(["shellcheck", str(OUT / "install.sh")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture()
def served(tmp_path):
    """templates/azure (or a tampered copy of it) served over HTTP on 127.0.0.1, the way the public repository serves it."""
    servers = []

    def serve(root: Path) -> str:
        handler = functools.partial(_Quiet, directory=str(root))
        srv = socketserver.TCPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return f"http://127.0.0.1:{srv.server_address[1]}"
    yield serve
    for s in servers:
        s.shutdown()
        s.server_close()


def _env(home: Path, base: str, **extra) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("ABSTRACT_SENTINEL")}
    env.update(HOME=str(home), ABSTRACT_SENTINEL_BASE=base, ABSTRACT_SENTINEL_HOME=str(home / ".abstract-sentinel"), NO_COLOR="1",
               PSModulePath="", ABSTRACT_SENTINEL_NO_TTY="1")
    env.update(extra)
    return env


@pytest.mark.tools
def test_one_line_starts_install_verify_and_start(served, tmp_path):
    p = pwsh()
    base = served(AZURE)
    home = tmp_path / "home"
    home.mkdir()
    env = _env(home, base, ABSTRACT_SENTINEL_ARGS="version")
    r = subprocess.run([p, "-NoProfile", "-c", f"irm {base}/_cli/abstract-sentinel/install.ps1 | iex"], capture_output=True, text=True, env=env, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"abstract-sentinel {bc.VERSION}" in r.stdout and "every file matched its sha256" in r.stdout, r.stdout
    mod = home / ".local/share/powershell/Modules/AbstractSentinel" / bc.VERSION
    assert (mod / "AbstractSentinel.psm1").is_file() and (mod / "install-source.txt").read_text().strip() == base
    launcher = home / ".local/bin/abstract-sentinel"
    r = subprocess.run([str(launcher), "list", "families"], capture_output=True, text=True, env=dict(env, PATH=str(Path(p).parent) + os.pathsep + env["PATH"]), timeout=120)
    assert r.returncode == 0 and "saas" in r.stdout, r.stdout + r.stderr
    # the Bash start: curl | bash, with PowerShell already present, hands off to install.ps1 and starts the tool
    home2 = tmp_path / "home2"
    home2.mkdir()
    env2 = _env(home2, base, ABSTRACT_SENTINEL_ARGS="version", ABSTRACT_SENTINEL_PWSH=p)
    r = subprocess.run(["bash", "-c", f"curl -sL {base}/_cli/abstract-sentinel/install.sh | bash"], capture_output=True, text=True, env=env2, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"abstract-sentinel {bc.VERSION}" in r.stdout and (home2 / ".local/share/powershell/Modules/AbstractSentinel" / bc.VERSION).is_dir()


@pytest.mark.tools
def test_one_line_start_refuses_a_tampered_file(served, tmp_path):
    p = pwsh()
    copy = tmp_path / "azure"
    shutil.copytree(OUT, copy / "_cli" / "abstract-sentinel")
    with open(copy / "_cli/abstract-sentinel/AbstractSentinel.psm1", "a") as f:
        f.write("\n# changed after the manifest was built\n")
    base = served(copy)
    home = tmp_path / "home"
    home.mkdir()
    r = subprocess.run([p, "-NoProfile", "-c", f"irm {base}/_cli/abstract-sentinel/install.ps1 | iex"], capture_output=True, text=True,
                       env=_env(home, base, ABSTRACT_SENTINEL_NO_START="1"), timeout=300)
    assert "does not match the manifest" in (r.stdout + r.stderr)
    assert not (home / ".local/share/powershell/Modules/AbstractSentinel").exists()


# ---------------------------------------------------------------------------------------------------------------------
# The four old menu scripts, kept by name: each installs abstract-sentinel and hands its options over
# ---------------------------------------------------------------------------------------------------------------------
@pytest.mark.skipif(not bc.RETIRED, reason="the old menus are not retired yet")
@pytest.mark.parametrize("path", list(bc.LEGACY), ids=lambda p: p.name)
def test_old_menu_names_hand_over_to_abstract_sentinel(path):
    text = path.read_text()
    menu = bc.LEGACY[path][1]
    assert f"--legacy-menu {menu}" in text or f"-LegacyMenu '{menu}'" in text
    assert bc.RAW_PATH in text and "abstract-cloud-templates" not in text.replace(bc.RAW_PATH, "")
    if path.suffix == ".sh":
        assert subprocess.run(["bash", "-n", str(path)]).returncode == 0
        if shutil.which("shellcheck"):
            r = subprocess.run(["shellcheck", str(path)], capture_output=True, text=True)
            assert r.returncode == 0, r.stdout
    else:
        r = subprocess.run([pwsh(), "-NoProfile", "-c", f"$t=$null;$e=$null;[System.Management.Automation.Language.Parser]::ParseFile('{path}',[ref]$t,[ref]$e)|Out-Null;$e.Count"],
                           capture_output=True, text=True)
        assert r.stdout.strip() == "0", r.stdout + r.stderr


@pytest.mark.tools
@pytest.mark.skipif(not bc.RETIRED, reason="the old menus are not retired yet")
@pytest.mark.parametrize("name", ["abstract-sentinel-menu.sh", "abstract-sentinel-menu.ps1"])
def test_an_old_menu_command_still_works(name, tmp_path):
    """The guide's scripted form, run from a copy of the template folders: installs the tool and answers the old --list."""
    p = pwsh()
    home = tmp_path / "home"
    home.mkdir()
    env = _env(home, "", ABSTRACT_SENTINEL_PWSH=p, PATH=str(Path(p).parent) + os.pathsep + os.environ["PATH"])
    env.pop("ABSTRACT_SENTINEL_BASE")
    script = bc.bp.SOLUTION / "scripts" / name
    cmd = ["bash", str(script), "--list", "vendors"] if name.endswith(".sh") else [p, "-NoProfile", "-File", str(script), "-List", "vendors"]
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "okta" in r.stdout and "cisco-umbrella" in r.stdout, r.stdout
