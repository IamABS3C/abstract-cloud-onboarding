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


# --- release.sh's CI decision (final review): fed canned `gh run list` JSON, never GitHub ---

VERDICT = REPO / "scripts" / "ci-verdict.sh"
EXPECTED = ["gate", "templates"]


def _run(workflow: str, status: str = "completed", conclusion: str = "success") -> dict:
    return {"workflowName": workflow, "status": status, "conclusion": conclusion}


def _verdict(runs, expected=EXPECTED) -> subprocess.CompletedProcess:
    data = runs if isinstance(runs, str) else json.dumps(runs)
    return subprocess.run(["bash", str(VERDICT), *expected], input=data, capture_output=True, text=True)


@pytest.mark.parametrize("runs", [
    [_run("gate"), _run("templates")],
    [_run("gate"), _run("templates"), _run("dev container")],
])
def test_ci_verdict_is_success_only_when_every_expected_workflow_ran_and_every_run_succeeded(runs):
    r = _verdict(runs)
    assert (r.returncode, r.stdout.strip()) == (0, "success"), r.stdout + r.stderr


@pytest.mark.parametrize("runs,why", [
    ([_run("gate"), _run("templates", "in_progress", "")], "CI still running: templates"),
    ([_run("gate"), _run("templates", "queued", "")], "CI still running: templates"),
    # the exact shape the final review fed the old filter, which answered "success"
    ([{"status": "completed", "conclusion": "success"}, {"status": "in_progress", "conclusion": ""}], "CI still running"),
    ([_run("gate")], "did not run: templates"),
    ([], "no CI runs"),
    ([_run("gate"), _run("templates", conclusion="failure")], "templates=failure"),
    ([_run("gate"), _run("templates", conclusion="cancelled")], "templates=cancelled"),
    ([_run("gate"), _run("templates"), _run("dev container", conclusion="failure")], "dev container=failure"),
    ([_run("gate"), _run("templates"), _run("templates", conclusion="failure")], "templates=failure"),
])
def test_ci_verdict_refuses_anything_short_of_complete_green(runs, why):
    r = _verdict(runs)
    assert r.returncode == 1, r.stdout + r.stderr
    assert why in r.stdout


@pytest.mark.parametrize("bad", ["", "not json", '{"workflowName": "gate"}'])
def test_ci_verdict_fails_closed_on_unreadable_input(bad):
    assert _verdict(bad).returncode != 0


def test_ci_verdict_needs_the_expected_workflow_names():
    assert _verdict([_run("gate")], expected=[]).returncode == 2


def test_release_pipes_gh_run_list_into_the_verdict_for_gate_and_templates():
    text = (REPO / "scripts" / "release.sh").read_text()
    call = next(l for l in text.splitlines() if "gh run list" in l)
    block = text[text.index(call):text.index("CI success")]
    assert "--json workflowName,status,conclusion" in block
    assert "scripts/ci-verdict.sh gate templates" in block
    assert "die" in block


def test_the_expected_workflows_exist_and_run_on_pushes_to_main():
    import yaml
    names = {}
    for wf in (REPO / ".github" / "workflows").glob("*.yml"):
        doc = yaml.safe_load(wf.read_text())
        on = doc.get(True) or doc.get("on")             # YAML 1.1 reads a bare `on` key as True
        names[doc["name"]] = "main" in ((on or {}).get("push") or {}).get("branches", [])
    for name in EXPECTED:
        assert names.get(name) is True, f"workflow {name!r} missing or not run on pushes to main: {names}"
