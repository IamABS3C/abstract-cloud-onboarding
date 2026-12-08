"""Round 10 (installer 1.2.0): a version is not published until its tag, its release asset and its manifest agree, main
never names a version whose release is missing, a published version never changes, and 1.1.0's update finds and installs
1.2.0. Each test failed on main 6b86c4cb (the release check did not exist; publish-destinations.sh moved main first)."""
import functools
import hashlib
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import threading
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE / "cli"))
import build_cli as bc  # noqa: E402
import release_check as rc  # noqa: E402

SCRIPT = (REPO / "scripts" / "publish-destinations.sh").read_text()
RELEASING = (REPO / "docs" / "RELEASING.md").read_text()
V110 = "6b86c4cb"   # main at 1.1.0's release: the installer files of abstract-sentinel-v1.1.0
# The release asset manifest.json.sha256 of abstract-sentinel-v1.1.0 (gh release view, 2026-12-08).
V110_MANIFEST_SHA256 = "3e3c872f08652543c55422eae4ca9ad20095232518bb0d8d37152f9ae1531e44"


def _fetch_1_1_0(dest: Path):
    """1.1.0's installer files: from this repository's history when the clone has it, else from the published tag (CI
    checks out one commit). Either way the manifest must be the released one."""
    import urllib.request
    have = subprocess.run(["git", "cat-file", "-e", f"{V110}^{{commit}}"], cwd=REPO, capture_output=True).returncode == 0
    if have:
        names = subprocess.run(["git", "ls-tree", "--name-only", f"{V110}:templates/azure/_cli/abstract-sentinel"], cwd=REPO,
                               capture_output=True, text=True, check=True).stdout.split()
        for f in names:
            (dest / f).write_bytes(subprocess.run(["git", "show", f"{V110}:templates/azure/_cli/abstract-sentinel/{f}"], cwd=REPO,
                                                  capture_output=True, check=True).stdout)
        return
    base = f"{bc.RAW_HOST}/{bc.MIRROR}/abstract-sentinel-v1.1.0/{bc.RAW_SUBPATH}/_cli/abstract-sentinel/"
    try:
        man = urllib.request.urlopen(base + "manifest.json", timeout=60).read()
    except OSError as e:
        if os.environ.get("REQUIRE_TOOLS") == "1":
            pytest.fail(f"1.1.0 is neither in this clone nor reachable at its tag: {e}")
        pytest.skip(f"1.1.0 not reachable: {e}")
    (dest / "manifest.json").write_bytes(man)
    for f in json.loads(man)["files"]:
        (dest / f["path"]).write_bytes(urllib.request.urlopen(base + f["path"], timeout=60).read())


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture()
def public(tmp_path, monkeypatch):
    """A stand-in for the destinations repository: raw files by ref, and release assets, served on 127.0.0.1."""
    root = tmp_path / "public"
    root.mkdir()
    srv = socketserver.TCPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    monkeypatch.setenv("ABSTRACT_RELEASE_RAW_BASE", base + "/raw")
    monkeypatch.setenv("ABSTRACT_RELEASE_DOWNLOAD_BASE", base + "/dl")

    class P:
        def put(self, ref, name, data):
            f = root / "raw" / bc.MIRROR / ref / bc.RAW_SUBPATH / "_cli" / "abstract-sentinel" / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)

        def asset(self, version, data):
            f = root / "dl" / bc.MIRROR / "releases" / "download" / rc.tag_of(version) / "manifest.json.sha256"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
    yield P()
    srv.shutdown()
    srv.server_close()


def _manifest(version):
    return json.dumps({"name": "abstract-sentinel", "version": version}, indent=1).encode()


def _sum(data):
    return (hashlib.sha256(data).hexdigest() + "  manifest.json\n").encode()


def test_a_missing_tag_names_the_next_commands(public):
    p = rc.check("9.9.9")
    assert p and "tag abstract-sentinel-v9.9.9" in p[0] and "release_cli.py --publish" in p[0]


def test_a_tag_without_its_release_asset_names_the_release_command(public):
    public.put(rc.tag_of("9.9.9"), "manifest.json", _manifest("9.9.9"))
    p = rc.check("9.9.9")
    assert p and "no asset manifest.json.sha256" in p[0] and p[0].endswith(rc.RELEASE_CMD)


def test_an_asset_that_does_not_match_the_tag_says_bump_the_version(public):
    public.put(rc.tag_of("9.9.9"), "manifest.json", _manifest("9.9.9"))
    public.asset("9.9.9", _sum(b"something else"))
    p = rc.check("9.9.9")
    assert p and "does not match" in p[0] and "bump" in p[0]


def test_a_complete_release_passes(public):
    m = _manifest("9.9.9")
    public.put(rc.tag_of("9.9.9"), "manifest.json", m)
    public.asset("9.9.9", _sum(m))
    assert rc.check("9.9.9") == []


def test_published_reads_the_version_main_serves_and_checks_that_release(public):
    public.put("main", "install.sh", f'RAW_PATH="/{bc.MIRROR}/abstract-sentinel-v9.9.8/x"\n'.encode())
    v, p = rc.published(0)
    assert v == "9.9.8" and p and "release_cli.py --publish" in p[0]
    r = subprocess.run([sys.executable, str(HERE / "cli" / "release_check.py"), "published"], capture_output=True, text=True,
                       env=dict(os.environ))
    assert r.returncode == 1 and "RELEASE CHECK FAILED for abstract-sentinel 9.9.8" in r.stderr


def test_state_new_tagged_released_and_changed(public):
    built = (bc.OUT / "manifest.json").read_bytes()
    assert rc.state() == "new"
    public.put(bc.RELEASE_TAG, "manifest.json", built)
    assert rc.state() == "tagged"
    public.asset(bc.VERSION, _sum(built))
    assert rc.state() == "released"
    public.put(bc.RELEASE_TAG, "manifest.json", built + b" ")
    assert rc.state() == "changed"
    r = subprocess.run([sys.executable, str(HERE / "cli" / "release_check.py"), "state"], capture_output=True, text=True, env=dict(os.environ))
    assert r.returncode == 1 and "bump" in r.stderr


def _after(text, first, then):
    assert first in text and then in text, (first, then)
    return text.index(first) < text.index(then)


def test_publish_tags_and_releases_before_main_moves_and_checks_after():
    """The window between a new install.sh on main and its release is closed: the tag is pushed alone, the release is made
    (asking, as release_cli.py does) and checked, and only then does main move; after the push, the check reads main."""
    assert _after(SCRIPT, "release_check.py state", 'push -q origin "refs/tags/$itag"')
    assert _after(SCRIPT, 'push -q origin "refs/tags/$itag"', "release_cli.py --publish")
    assert _after(SCRIPT, "release_cli.py --publish", 'release_check.py check "$iver"')
    assert _after(SCRIPT, 'release_check.py check "$iver"', "push -q origin main")
    assert _after(SCRIPT, "push -q origin main", "release_check.py published --wait")
    assert "main not moved" in SCRIPT
    assert "release_cli.py --publish --yes" not in SCRIPT     # creating the release stays a typed confirmation


def test_releasing_md_has_the_installer_release_in_order():
    sec = RELEASING[RELEASING.index("does this in order"):]
    steps = ["release_check.py state", "abstract-sentinel-v", "release_cli.py --publish", "release_check.py check", "Only then is `main` pushed",
             "release_check.py published"]
    pos = [sec.index(s) for s in steps]
    assert pos == sorted(pos), steps


def test_release_notes_come_from_the_changelog():
    import release_cli
    notes = release_cli.notes(bc.VERSION)
    assert notes.startswith(f"abstract-sentinel {bc.VERSION}") and "comparison report" in notes


def _pwsh():
    for c in (os.environ.get("PWSH"), "/usr/local/microsoft/powershell/7/pwsh", shutil.which("pwsh")):
        if c and Path(c).exists():
            return c
    if os.environ.get("REQUIRE_TOOLS") == "1":
        pytest.fail("pwsh is required (REQUIRE_TOOLS=1)")
    pytest.skip("pwsh not available")


@pytest.mark.tools
def test_update_from_1_1_0_finds_and_installs_this_version(tmp_path):
    """1.1.0's own code, installed from 1.1.0's files, updates from a base that serves this build (a folder, as the existing
    update tests do), and the new version is installed beside it with every file it lists."""
    p = _pwsh()
    old = tmp_path / "base-110" / "_cli" / "abstract-sentinel"
    old.mkdir(parents=True)
    _fetch_1_1_0(old)
    assert hashlib.sha256((old / "manifest.json").read_bytes()).hexdigest() == V110_MANIFEST_SHA256
    new = tmp_path / "base-new"
    shutil.copytree(bc.OUT, new / "_cli" / "abstract-sentinel")
    home = tmp_path / "home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("ABSTRACT_SENTINEL")}
    env.update(HOME=str(home), ABSTRACT_SENTINEL_HOME=str(home / ".abstract-sentinel"), PSModulePath="", NO_COLOR="1",
               ABSTRACT_SENTINEL_NO_TTY="1", ABSTRACT_SENTINEL_NO_START="1", ABSTRACT_SENTINEL_BASE=str(tmp_path / "base-110"))
    r = subprocess.run([p, "-NoProfile", "-File", str(old / "install.ps1")], capture_output=True, text=True, env=env, timeout=300)
    assert r.returncode == 0 and "Installed abstract-sentinel 1.1.0" in r.stdout, r.stdout + r.stderr
    launch = home / ".abstract-sentinel" / "launch.ps1"
    env.pop("ABSTRACT_SENTINEL_BASE")
    r = subprocess.run([p, "-NoProfile", "-File", str(launch), "update", "--yes", "--non-interactive", "--base", str(new),
                        "--report-dir", str(tmp_path / "reports")], capture_output=True, text=True, env=env, timeout=300)
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert f"Version {bc.VERSION} is available" in out and f"Installed {bc.VERSION}" in out, out
    dest = home / ".local/share/powershell/Modules/AbstractSentinel" / bc.VERSION
    for f in json.loads((bc.OUT / "manifest.json").read_text())["files"]:
        assert hashlib.sha256((dest / f["path"]).read_bytes()).hexdigest() == f["sha256"], f["path"]
    r = subprocess.run([p, "-NoProfile", "-File", str(launch), "version"], capture_output=True, text=True, env=env, timeout=120)
    assert f"abstract-sentinel {bc.VERSION}" in r.stdout, r.stdout + r.stderr
