"""export/build-public.sh is not the publisher of abstract-cloud-templates (B8).

That repository is built by `python -m tools.templates publish`, whose allowlist is the boundary.
build-public.sh's all-cloud mode used to default its output to a clone of it and `--push` there
with a deny-list copy that bypasses the allowlist. It now refuses any output directory whose git
remotes (fetch or push, any remote) are links.MIRROR, and runs the release guard before it pushes.
These tests run the real script against scratch git repositories and never reach GitHub: every
refusal happens before the script copies, deletes or pushes anything.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from tools.templates import links

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "export" / "build-public.sh"
REFUSAL = "abstract-cloud-templates is built by python -m tools.templates publish"


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


def _scratch(tmp_path: Path, **remotes: str) -> Path:
    """A scratch git repository holding a sentinel file, with the given remote name=url pairs."""
    out = tmp_path / "out"
    out.mkdir()
    _git(out, "init", "-q")
    for name, url in remotes.items():
        _git(out, "remote", "add", name, url)
    (out / "SENTINEL").write_text("must survive a refusal\n")
    return out


def _run(*args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "LEAK_NAME_PATTERNS": os.environ.get("LEAK_NAME_PATTERNS") or "zqxsyntheticcorp"}
    return subprocess.run(["bash", str(SCRIPT), *args], cwd=REPO, capture_output=True, text=True, env=env,
                          timeout=600)


MIRROR_URLS = [
    f"https://github.com/{links.MIRROR}.git",
    f"https://github.com/{links.MIRROR}",
    f"https://github.com/{links.MIRROR}/",
    f"git@github.com:{links.MIRROR}.git",
    f"ssh://git@github.com/{links.MIRROR}.git",
    f"https://github.com/{links.MIRROR.lower()}.git",
]


@pytest.mark.parametrize("url", MIRROR_URLS)
@pytest.mark.parametrize("mode", [[], ["--cloud", "aws"], ["--cloud", "azure"]])
def test_an_output_whose_origin_is_the_mirror_is_refused_before_anything_is_touched(tmp_path, url, mode):
    out = _scratch(tmp_path, origin=url)
    r = _run(*mode, "--out", str(out))
    assert r.returncode == 1, r.stdout + r.stderr
    assert REFUSAL in r.stderr and links.MIRROR in r.stderr
    assert (out / "SENTINEL").is_file() and (out / ".git").is_dir()
    assert sorted(p.name for p in out.iterdir()) == [".git", "SENTINEL"]


def _local_remote(tmp_path: Path) -> str:
    """A bare repository on disk: a non-mirror remote that no regression could ever push to GitHub."""
    bare = tmp_path / "elsewhere.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    return str(bare)


def test_a_push_url_or_a_second_remote_pointing_at_the_mirror_is_refused(tmp_path):
    out = _scratch(tmp_path, origin=_local_remote(tmp_path))
    _git(out, "remote", "set-url", "--push", "origin", f"git@github.com:{links.MIRROR}.git")
    r = _run("--cloud", "azure", "--out", str(out), "--push")
    assert r.returncode == 1 and REFUSAL in r.stderr, r.stdout + r.stderr
    (tmp_path / "b").mkdir()
    out2 = _scratch(tmp_path / "b", origin=_local_remote(tmp_path / "b"),
                    mirror=f"https://github.com/{links.MIRROR}.git")
    r = _run("--cloud", "azure", "--out", str(out2))
    assert r.returncode == 1 and REFUSAL in r.stderr, r.stdout + r.stderr


def test_an_output_folder_not_yet_created_inside_a_mirror_clone_is_refused(tmp_path):
    clone = _scratch(tmp_path, origin=f"https://github.com/{links.MIRROR}.git")
    r = _run("--cloud", "azure", "--out", str(clone / "not" / "yet" / "here"))
    assert r.returncode == 1 and REFUSAL in r.stderr, r.stdout + r.stderr
    assert not (clone / "not").exists()


def test_an_output_whose_remote_is_another_repository_is_not_refused(tmp_path):
    # a sibling name must not match by prefix; no --push, and --cloud azure stops before any write
    out = _scratch(tmp_path, origin=f"https://github.com/{links.MIRROR}-archive.git")
    r = _run("--cloud", "azure", "--out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    assert REFUSAL not in r.stderr


def _scratch_master(tmp_path: Path, paused: bool) -> Path:
    """A throwaway master holding copies of build-public.sh and the two files it reads before it
    writes anything, so the release guard is exercised whatever the real checkout's pause state
    (RELEASE_PAUSED is removed by a PR one day) and --push can never run in the real checkout."""
    master = tmp_path / "master"
    for rel in ("export/build-public.sh", "scripts/require-release-unpaused.sh", "tools/templates/links.py"):
        (master / rel).parent.mkdir(parents=True, exist_ok=True)
        (master / rel).write_bytes((REPO / rel).read_bytes())
    _git(master, "init", "-q")
    if paused:
        (master / "RELEASE_PAUSED").write_text("Paused by the test.\n")
    return master


@pytest.mark.parametrize("cloud", ["aws", "azure"])
def test_push_runs_the_release_guard_before_anything_is_written(tmp_path, cloud):
    master = _scratch_master(tmp_path, paused=True)
    out = _scratch(tmp_path, origin=_local_remote(tmp_path))
    r = subprocess.run(["bash", str(master / "export" / "build-public.sh"), "--cloud", cloud, "--out", str(out),
                        "--push"], cwd=master, capture_output=True, text=True, timeout=120)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "RELEASE STOPPED" in r.stderr and "Paused by the test." in r.stderr
    assert sorted(p.name for p in out.iterdir()) == [".git", "SENTINEL"]


def test_push_passes_the_release_guard_when_the_master_is_not_paused(tmp_path):
    """Control: the guard reads the master the script lives in. Unpaused, --cloud azure --push gets
    past it to the azure short-circuit, which exits 0 before any write or push."""
    master = _scratch_master(tmp_path, paused=False)
    out = _scratch(tmp_path, origin=_local_remote(tmp_path))
    r = subprocess.run(["bash", str(master / "export" / "build-public.sh"), "--cloud", "azure", "--out", str(out),
                        "--push"], cwd=master, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "RELEASE STOPPED" not in r.stderr
    assert sorted(p.name for p in out.iterdir()) == [".git", "SENTINEL"]


def test_the_refusal_and_the_release_guard_come_before_the_staging_step_that_deletes_out():
    text = SCRIPT.read_text()
    staging = text.index('rm -rf "$OUT"; mkdir -p "$OUT"')
    assert text.index("refuse_mirror_out\n") < staging
    assert text.index("require-release-unpaused.sh") < staging
