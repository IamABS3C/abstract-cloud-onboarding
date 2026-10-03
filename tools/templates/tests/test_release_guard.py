"""Review I9: pnpm deploy:infra, pnpm deploy:web and `pnpm --filter @onboarding/infra run
deploy` all reached a real deploy command with no RELEASE_PAUSED check -- only `pnpm release`
(scripts/release.sh) had one. scripts/require-release-unpaused.sh is the one guard every deploy
entry point calls first. These tests never invoke pnpm/cdk/tsx for real; they inspect the
package.json scripts (static, safe) and exercise the guard script directly against a disposable
tmp git repository (also safe -- it only ever reads a RELEASE_PAUSED file and exits).
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
GUARD = REPO / "scripts" / "require-release-unpaused.sh"


def _run_guard(cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(GUARD)], cwd=cwd, capture_output=True, text=True)


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root


def test_guard_exits_1_with_the_release_paused_text(git_repo):
    (git_repo / "RELEASE_PAUSED").write_text("Paused for testing.\n")
    r = _run_guard(git_repo)
    assert r.returncode == 1
    assert "RELEASE STOPPED" in r.stderr
    assert "Paused for testing." in r.stderr


def test_guard_passes_when_not_paused(git_repo):
    r = _run_guard(git_repo)
    assert r.returncode == 0
    assert r.stderr == ""


def test_guard_resolves_repo_root_via_git_not_cwd(git_repo):
    """Invoked from a subdirectory (as app/infra's scripts do, cwd=app/infra), the guard must
    still find RELEASE_PAUSED at the repo root, not look for one next to cwd."""
    (git_repo / "RELEASE_PAUSED").write_text("Paused for testing.\n")
    sub = git_repo / "app" / "infra"
    sub.mkdir(parents=True)
    r = _run_guard(sub)
    assert r.returncode == 1
    assert "RELEASE STOPPED" in r.stderr


def _script(pkg: dict, name: str) -> str:
    return pkg["scripts"][name]


def test_app_infra_deploy_scripts_call_the_guard_before_the_real_command():
    pkg = json.loads((REPO / "app" / "infra" / "package.json").read_text())
    deploy = _script(pkg, "deploy")
    deploy_web = _script(pkg, "deploy-web")
    assert "require-release-unpaused.sh" in deploy
    assert deploy.index("require-release-unpaused.sh") < deploy.index("cdk deploy")
    assert "require-release-unpaused.sh" in deploy_web
    assert deploy_web.index("require-release-unpaused.sh") < deploy_web.index("deploy-web.ts")


def test_root_deploy_scripts_call_the_guard_before_anything_else():
    pkg = json.loads((REPO / "package.json").read_text())
    deploy_infra = _script(pkg, "deploy:infra")
    deploy_web = _script(pkg, "deploy:web")
    # deploy:infra runs `pnpm catalog` (writes local files, not a deploy) before the infra
    # package's own deploy script -- the guard must come before even that, so a paused repo
    # "exits immediately" is true rather than "exits after writing the catalog".
    assert "require-release-unpaused.sh" in deploy_infra
    assert deploy_infra.index("require-release-unpaused.sh") < deploy_infra.index("pnpm catalog")
    assert "require-release-unpaused.sh" in deploy_web
    assert deploy_web.index("require-release-unpaused.sh") < deploy_web.index("deploy-web")
