"""The Abstract Security for Microsoft Sentinel solution's own static checks (tools/sentinel-solution/test_solution.py),
run under the repo pytest so CI gates them. The az bicep build comparison inside it skips when az is missing."""
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "sentinel-solution" / "test_solution.py"


def test_sentinel_solution_static_checks(capsys):
    spec = importlib.util.spec_from_file_location("sentinel_solution_checks", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rc = mod.main()
    out = capsys.readouterr().out
    assert rc == 0, "\n".join(line for line in out.splitlines() if line.startswith("FAIL")) or out


def test_sentinel_solution_forms():
    """The guided portal form (createUiDefinition, and uiFormDefinition + installer for the Template Spec fallback)."""
    form = Path(__file__).resolve().parents[2] / "sentinel-solution" / "form" / "tests" / "test_forms.py"
    spec = importlib.util.spec_from_file_location("sentinel_forms_checks", form)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.main() == 0
