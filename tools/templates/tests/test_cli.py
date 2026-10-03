import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[3]


def cli(*args):
    return subprocess.run([sys.executable, "-m", "tools.templates", *args], cwd=REPO, capture_output=True, text=True)


def test_validate_clean_tree(tree):
    r = cli("validate", "--root", str(tree), "--no-compile")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "3 template(s) valid" in r.stdout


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
