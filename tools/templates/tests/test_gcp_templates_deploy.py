"""deploy.sh in the Google Cloud templates: Terraform state never lives only in a temporary Cloud Shell.

terraform is stubbed; nothing touches Google Cloud.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

GCP = Path(__file__).resolve().parents[3] / "templates" / "gcp"
SCRIPTS = sorted(GCP.glob("gcp-*/deploy.sh"))


def test_every_gcp_deploy_script_is_the_same_script():
    # One script, copied into each folder; a fix to one is a fix to all thirteen.
    first = SCRIPTS[0].read_bytes()
    assert len(SCRIPTS) == 13
    for s in SCRIPTS:
        assert s.read_bytes() == first, s.parent.name


def run(tmp_path, *, cloud_shell, backend):
    folder = tmp_path / "t"
    folder.mkdir()
    shutil.copy(SCRIPTS[0], folder / "deploy.sh")
    (folder / "terraform.tfvars").write_text('log_project = "acme-security-logging"\n')
    if backend:
        (folder / "backend.tf").write_text("terraform {}\n")
    stub = tmp_path / "bin"
    stub.mkdir()
    (stub / "terraform").write_text(f'#!/usr/bin/env bash\necho "$*" >> {tmp_path / "calls"}\n')
    (stub / "terraform").chmod(0o755)
    env = {**os.environ, "PATH": f"{stub}:{os.environ['PATH']}"}
    env.pop("CLOUD_SHELL", None)
    if cloud_shell:
        env["CLOUD_SHELL"] = "true"
    r = subprocess.run(["bash", str(folder / "deploy.sh")], env=env, capture_output=True, text=True, timeout=60)
    calls = (tmp_path / "calls").read_text() if (tmp_path / "calls").exists() else ""
    return r, calls


def test_cloud_shell_without_a_backend_stops_before_terraform(tmp_path):
    r, calls = run(tmp_path, cloud_shell=True, backend=False)
    assert r.returncode != 0
    assert "backend.tf" in r.stderr and "TUTORIAL.md" in r.stderr
    assert calls == ""


@pytest.mark.parametrize("cloud_shell,backend", [(True, True), (False, False)])
def test_with_a_backend_or_outside_cloud_shell_it_plans(tmp_path, cloud_shell, backend):
    r, calls = run(tmp_path, cloud_shell=cloud_shell, backend=backend)
    assert r.returncode == 0, r.stderr
    assert "init" in calls and "plan" in calls


def test_the_readme_says_why_cloud_shell_needs_a_backend():
    for s in SCRIPTS:
        text = (s.parent / "README.md").read_text(encoding="utf-8")
        assert "./deploy.sh" in text and "backend.tf" in text, s.parent.name
