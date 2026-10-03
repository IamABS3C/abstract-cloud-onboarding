"""Run each cloud's linters on every template and report findings by template and check."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from .model import Template, load_all

GUARD_RULES = Path(__file__).parent / "guard" / "abstract.guard"
ARM_TTK = "/opt/arm-ttk/arm-ttk/arm-ttk.psd1"


@dataclass
class Finding:
    template: str
    check: str
    output: str


def _pwsh_quote(value: str) -> str:
    """Escape a value for embedding in a PowerShell single-quoted string: '' is a literal '."""
    return str(value).replace("'", "''")


def _arm_ttk(folder: Path) -> list[str]:
    module_path = _pwsh_quote(ARM_TTK)
    folder_path = _pwsh_quote(folder)
    script = (f"Import-Module '{module_path}'; "
              f"$r = Test-AzTemplate -TemplatePath '{folder_path}' -File azuredeploy.json; "
              "$bad = $r | Where-Object { -not $_.Passed }; "
              "if ($bad) { $bad | ForEach-Object { $_.Name + ': ' + ($_.Errors -join '; ') }; exit 1 }")
    return ["pwsh", "-NoProfile", "-Command", script]


def commands(t: Template, honour_skips: bool = True) -> list[tuple[str, list[str], Path]]:
    d = t.path
    cmds: list[tuple[str, list[str], Path]] = []
    if t.cloud == "azure":
        if "bicep" in t.formats:
            cmds.append(("bicep-lint", ["az", "bicep", "lint", "--file", "main.bicep"], d))
        if "arm" in t.formats:
            cmds.append(("arm-ttk", _arm_ttk(d), d))
    if t.cloud == "aws" and "cloudformation" in t.formats:
        cmds.append(("cfn-lint", ["cfn-lint", "template.yaml"], d))
        cmds.append(("cfn-guard", ["cfn-guard", "validate", "--rules", str(GUARD_RULES),
                                   "--data", "template.yaml", "--show-summary", "fail"], d))
    tf_dir = d if t.cloud == "gcp" else d / "terraform"
    if "terraform" in t.formats:
        cmds += [("terraform-fmt", ["terraform", "fmt", "-check", "-recursive"], tf_dir),
                 ("terraform-init", ["terraform", "init", "-backend=false", "-input=false", "-no-color"], tf_dir),
                 ("terraform-validate", ["terraform", "validate", "-no-color"], tf_dir),
                 ("tflint", ["tflint", "--no-color"], tf_dir)]
    if "script" in t.formats:
        cmds.append(("shellcheck", ["shellcheck", "-S", "warning", "deploy.sh"], d))
    if honour_skips:
        skipped = {s["check"] for s in t.raw.get("lint_skip", [])}
        cmds = [c for c in cmds if c[0] not in skipped]
    return cmds


def run(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for t in load_all(root):
        for name, argv, cwd in commands(t):
            try:
                r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
            except FileNotFoundError:
                findings.append(Finding(f"{t.cloud}/{t.id}", name, f"{argv[0]} is not installed"))
                continue
            if r.returncode != 0:
                findings.append(Finding(f"{t.cloud}/{t.id}", name, (r.stdout + r.stderr).strip()))
    return findings
