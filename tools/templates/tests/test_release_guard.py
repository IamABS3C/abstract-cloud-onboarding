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


# --- release.sh's public-bucket preflight: a stub `aws` on PATH, never AWS ---

PREFLIGHT = REPO / "scripts" / "public-bucket-preflight.sh"


def _preflight(tmp_path: Path, stdout: str = "", stderr: str = "", code: int = 0) -> subprocess.CompletedProcess:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "out").write_text(stdout)
    (bin_dir / "err").write_text(stderr)
    stub = bin_dir / "aws"
    stub.write_text(f'#!/usr/bin/env bash\ncat "{bin_dir}/out"; cat "{bin_dir}/err" >&2; exit {code}\n')
    stub.chmod(0o755)
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path)}
    return subprocess.run(["bash", str(PREFLIGHT), "123456789012"], capture_output=True, text=True, env=env)


def test_preflight_allows_an_account_that_does_not_block_public_policies(tmp_path):
    r = _preflight(tmp_path, stdout="False\tFalse\n")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "BlockPublicPolicy: False" in r.stdout


def test_preflight_allows_an_account_with_no_block_public_access_configuration(tmp_path):
    err = ("An error occurred (NoSuchPublicAccessBlockConfiguration) when calling the GetPublicAccessBlock "
           "operation: The public access block configuration was not found\n")
    r = _preflight(tmp_path, stderr=err, code=254)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "not configured" in r.stdout


@pytest.mark.parametrize("stdout,what", [("True\tFalse\n", "BlockPublicPolicy"), ("False\tTrue\n", "RestrictPublicBuckets"),
                                         ("True\tTrue\n", "BlockPublicPolicy")])
def test_preflight_refuses_an_account_that_blocks_public_access(tmp_path, stdout, what):
    # RestrictPublicBuckets alone also stops anonymous reads through a public bucket policy.
    r = _preflight(tmp_path, stdout=stdout)
    assert r.returncode == 1
    assert what in r.stdout


@pytest.mark.parametrize("stdout,stderr,code", [
    ("", "An error occurred (AccessDenied) when calling the GetPublicAccessBlock operation: Access Denied\n", 254),
    ("", "Error when retrieving token from sso: Token has expired and refresh failed\n", 255),
    ("", "", 1),
    ("None\n", "", 0),
    ("False\n", "", 0),
    ("None\tNone\n", "", 0),
    ("", "", 0),
])
def test_preflight_fails_closed_when_the_setting_cannot_be_read(tmp_path, stdout, stderr, code):
    """The old check read every failed lookup as "allowed"; a blocked bucket then surfaced only in e2e,
    after the deploy."""
    r = _preflight(tmp_path, stdout=stdout, stderr=stderr, code=code)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "could not" in r.stdout


def test_release_runs_the_preflight_before_the_stack_and_stops_on_it():
    text = (REPO / "scripts" / "release.sh").read_text()
    assert 'bash scripts/public-bucket-preflight.sh "$acct") || die' in text
    assert text.index("public-bucket-preflight.sh") < text.index("run deploy")
    assert "|| echo False" not in text


def test_release_publishes_the_public_repo_before_it_verifies_it():
    # One command ships: the public repo is published from this main, then verify-public waits out
    # GitHub's raw cache (its retry window) before anything is deployed.
    text = (REPO / "scripts" / "release.sh").read_text()
    assert "bash scripts/publish-mirror.sh --push" in text
    i = text.index("publish-mirror.sh --push")
    assert text.index("ci-verdict.sh") < i < text.index("catalog --verify-public") < text.index("run deploy")
    # Nothing public changes until every check that can stop the release has passed.
    assert text.index("public-bucket-preflight.sh") < i
    assert "publish-mirror.sh --push \\\n  || die" in text or "publish-mirror.sh --push || die" in text


def test_verify_public_waits_longer_than_the_raw_cache():
    import inspect
    from tools.templates import catalog
    sig = inspect.signature(catalog.verify_public)
    assert sig.parameters["rounds"].default * sig.parameters["wait"].default >= 300
