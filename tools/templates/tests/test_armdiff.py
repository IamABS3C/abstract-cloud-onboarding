import json
import subprocess
import sys
from pathlib import Path

from tools.templates import armdiff

REPO = Path(__file__).resolve().parents[3]


def doc(generator, default="a"):
    return {"metadata": {"_generator": {"name": "bicep", "version": generator}},
            "parameters": {"p": {"type": "string", "defaultValue": default}}}


def run(tmp_path, a, b):
    (tmp_path / "a.json").write_text(json.dumps(a))
    (tmp_path / "b.json").write_text(json.dumps(b))
    return subprocess.run([sys.executable, "-m", "tools.templates.armdiff", str(tmp_path / "a.json"), str(tmp_path / "b.json")],
                          cwd=REPO, capture_output=True, text=True)


def test_generator_stamp_is_ignored():
    assert armdiff.equal_ignoring_generator(doc("0.1"), doc("0.2"))
    assert armdiff.equal_ignoring_generator(doc("0.1"), {"parameters": doc("0.2")["parameters"]})


def test_a_changed_default_is_a_difference():
    assert not armdiff.equal_ignoring_generator(doc("0.1", "a"), doc("0.1", "b"))


def test_cli_exit_zero_when_equal(tmp_path):
    r = run(tmp_path, doc("0.1"), doc("0.2"))
    assert r.returncode == 0 and "identical ignoring metadata._generator" in r.stdout


def test_cli_exit_one_and_a_diff_naming_the_key(tmp_path):
    r = run(tmp_path, doc("0.1", "a"), doc("0.1", "b"))
    assert r.returncode == 1 and "defaultValue" in r.stdout and r.stdout.count("--- old") == 1


def nested(generator, default="a"):
    inner = {"metadata": {"_generator": {"name": "bicep", "version": generator}},
             "parameters": {"q": {"type": "string", "defaultValue": default}}}
    return {**doc(generator), "resources": [{"type": "Microsoft.Resources/deployments",
                                             "properties": {"template": inner}}]}


def test_generator_stamps_inside_nested_module_templates_are_ignored():
    assert armdiff.equal_ignoring_generator(nested("0.44.1.10279"), nested("0.47.16"))


def test_a_change_inside_a_nested_template_is_still_a_difference():
    assert not armdiff.equal_ignoring_generator(nested("0.1", "a"), nested("0.1", "b"))


def test_wrong_argument_count_prints_usage_and_exits_2(tmp_path):
    r = subprocess.run([sys.executable, "-m", "tools.templates.armdiff", "only-one.json"],
                       cwd=REPO, capture_output=True, text=True)
    assert r.returncode == 2 and "usage:" in r.stderr and "Traceback" not in r.stderr


def test_a_missing_file_is_reported_without_a_traceback(tmp_path):
    (tmp_path / "a.json").write_text("{}")
    r = subprocess.run([sys.executable, "-m", "tools.templates.armdiff", str(tmp_path / "a.json"),
                        str(tmp_path / "missing.json")], cwd=REPO, capture_output=True, text=True)
    assert r.returncode == 2 and "missing.json" in r.stderr and "Traceback" not in r.stderr
