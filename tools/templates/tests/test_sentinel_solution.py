"""The Abstract Security for Microsoft Sentinel solution's own static checks (tools/sentinel-solution/test_solution.py),
run under the repo pytest so CI gates them. The az bicep build comparison inside it skips when az is missing."""
import importlib.util
import subprocess
import sys
from pathlib import Path

def pytest_main_exit(path):
    return subprocess.run([sys.executable, "-m", "pytest", "-q", str(path)], capture_output=True).returncode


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


def test_sentinel_lane_catalog():
    """The lane catalog: selection, Azure's transform limit, table contracts."""
    lanes = Path(__file__).resolve().parents[2] / "sentinel-solution" / "lanes" / "tests" / "test_lanes.py"
    rc = pytest_main_exit(lanes)
    assert rc == 0


def test_sentinel_discovery_template():
    """The discovery template's payload, route mapping and tier maths."""
    tests = Path(__file__).resolve().parents[2] / "sentinel-discovery-deploy" / "tests" / "test_discovery_template.py"
    assert pytest_main_exit(tests) == 0


def test_sentinel_brand_merged():
    tests = Path(__file__).resolve().parents[2] / "sentinel-solution" / "brand" / "tests" / "test_brand_merged.py"
    assert pytest_main_exit(tests) == 0
