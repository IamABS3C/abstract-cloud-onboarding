"""The round 6 option matrix: a remove command that exits 0 having removed nothing has not exercised its delete path."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("option_matrix", Path(__file__).resolve().parent / "lab" / "r6" / "option_matrix.py")
om = importlib.util.module_from_spec(spec)
spec.loader.exec_module(om)

HEAD = "# abstract-sentinel round 6, engine cli, tenant acme (x), 2026-12-05T00:00:00Z\n# resource group rg (scratch), workspace ws\n"


def record(cmd, removed):
    return (f"\n$ abstract-sentinel {cmd}\nsome output\n# exit code 0\n# run record abstract-sentinel-1.json:\n"
            f'{{\n "engine": "Azure CLI",\n "command": "x",\n "exitCode": 0,\n "steps": [],\n "created": [],\n "removed": {removed}\n}}\n')


def test_a_remove_that_removed_nothing_is_not_exercised(tmp_path, monkeypatch):
    (tmp_path / "590-r6-cli-acme-x.txt").write_text(HEAD + record("intake remove --items intake --yes", "[]")
                                                    + record("uninstall --tables --yes", '[\n  {"kind": "deployment-stack", "id": "s"}\n ]'))
    monkeypatch.setattr(om, "EVIDENCE", tmp_path)
    opts = {"cmd:intake remove": "", "cmd:uninstall": "", "flag:--tables": ""}
    hits = om.exercised(opts)
    assert "cmd:intake remove" not in hits
    assert hits["cmd:uninstall"][0][1] == 0
