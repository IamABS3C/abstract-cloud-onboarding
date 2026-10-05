import os
import subprocess
import sys
from pathlib import Path

import yaml

from tools.templates import __main__ as cli_main
from tools.templates import lint, params
from tools.templates.tests.conftest import need

REPO = Path(__file__).resolve().parents[3]


def cli(*args, cwd=REPO):
    """Run the CLI as a subprocess. `cwd` defaults to the real repo; when it is anything
    else, PYTHONPATH is set so `-m tools.templates` can still be found (cwd is normally
    what makes the package importable for `-m`, and a test must be free to point cwd at
    an empty tmp directory without losing that)."""
    env = dict(os.environ)
    if cwd != REPO:
        env["PYTHONPATH"] = os.pathsep.join([str(REPO), env.get("PYTHONPATH", "")]).rstrip(os.pathsep)
    return subprocess.run([sys.executable, "-m", "tools.templates", *args], cwd=cwd,
                          capture_output=True, text=True, env=env)


def test_validate_clean_tree(tree):
    r = cli("validate", "--root", str(tree), "--no-compile")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "4 template(s) valid" in r.stdout


def test_validate_reports_problem_and_exits_1(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["id"] = "aws-source-wrong"
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    r = cli("validate", "--root", str(tree), "--no-compile")
    assert r.returncode == 1 and "aws-source-fixture-bucket" in r.stdout


def test_empty_templates_dir_is_valid(tmp_path):
    (tmp_path / "templates").mkdir()
    r = cli("validate", "--root", str(tmp_path / "templates"), "--no-compile")
    assert r.returncode == 0 and "0 template(s) valid" in r.stdout


def test_validate_reports_bicep_build_failure(tree, monkeypatch, capsys):
    """params.compile_bicep is only reached when --no-compile is absent; a real `az`
    failure there must not escape as a traceback (the review finding this fixes)."""

    def boom(path):
        raise subprocess.CalledProcessError(1, ["az", "bicep", "build"],
                                            output="", stderr="ERROR: bad resource\nmore detail\n")

    monkeypatch.setattr(params, "compile_bicep", boom)
    rc = cli_main.main(["validate", "--root", str(tree)])
    out = capsys.readouterr().out
    assert rc == 1
    assert "azure/azure-source-fixture-hub: bicep build failed: ERROR: bad resource" in out


def test_publish_refuses_foreign_root_and_deletes_nothing(tmp_path):
    """A --root that isn't <repo>/templates must never reach build_mirror: the repo root
    it would mirror from (and check --out safety against) would be wrong. Runs with cwd
    pointed at an empty tmp directory and --out "." so a regression reproduces the exact
    reported failure (shutil.rmtree(cwd)) instead of only ever touching tmp_path."""
    work = tmp_path / "cwd"
    work.mkdir()
    (work / "sentinel.txt").write_text("keep me\n")
    foreign = tmp_path / "foreign" / "templates"
    foreign.mkdir(parents=True)
    (foreign / "sentinel.txt").write_text("keep me too\n")

    r = cli("publish", "--root", str(foreign), "--out", ".", cwd=work)

    assert r.returncode == 1, r.stdout + r.stderr
    assert "refusing to publish" in r.stdout
    assert (work / "sentinel.txt").is_file()
    assert (foreign / "sentinel.txt").is_file()


def test_publish_default_root_via_repo_option(repo, tmp_path, monkeypatch):
    """--repo lets the CLI build the mirror from a tmp repository (not the real one on
    disk) with --root left at its default, which is the only way to point the CLI at a
    fixture repo like the `repo` fixture at all. The fixture repo carries no restricted-name
    list, so a synthetic one is supplied the same way CI supplies the real one: the env var."""
    monkeypatch.setenv("LEAK_NAME_PATTERNS", "zqxsyntheticcorp")
    out = tmp_path / "mirror"
    r = cli("publish", "--repo", str(repo), "--out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "mirror built at" in r.stdout
    assert (out / "README.md").is_file()


def test_generate_check_clean_when_fresh(tree):
    need("az")
    cli("generate", "--root", str(tree))
    r = cli("generate", "--root", str(tree), "--check")
    assert r.returncode == 0 and "0 file(s) stale" in r.stdout


def test_generate_check_reports_stale_file(tree):
    need("az")
    cli("generate", "--root", str(tree))
    readme = tree / "aws" / "aws-source-fixture-bucket" / "README.md"
    readme.write_text(readme.read_text() + "hand edit\n")
    r = cli("generate", "--root", str(tree), "--check")
    assert r.returncode == 1
    assert "aws/aws-source-fixture-bucket/README.md" in r.stdout


def test_lint_resolves_a_relative_root_before_linting(tree, monkeypatch, capsys):
    """A relative --root reached ARM-TTK as a relative -TemplatePath, which it could not find,
    and the old wrapper then exited 0 on every template."""
    seen = []
    monkeypatch.setattr(lint, "run", lambda root, **kw: seen.append(root) or [])
    monkeypatch.chdir(tree.parent)
    assert cli_main.main(["lint", "--root", tree.name]) == 0
    assert seen == [tree.resolve()] and seen[0].is_absolute()


def test_lint_reports_finding_and_exits_1(tree, monkeypatch, capsys):
    monkeypatch.setattr(lint, "run",
                        lambda root, **kw: [lint.Finding("aws/aws-source-fixture-bucket", "cfn-lint", "some lint error")])
    rc = cli_main.main(["lint", "--root", str(tree)])
    out = capsys.readouterr().out
    assert rc == 1
    assert "aws/aws-source-fixture-bucket cfn-lint" in out
    assert "some lint error" in out
