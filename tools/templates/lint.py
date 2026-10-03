"""Run each cloud's linters on every template and report findings by template and check."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import sentinel
from .model import Template, load_all

GUARD_RULES = Path(__file__).parent / "guard" / "abstract.guard"
ARM_TTK = "/opt/arm-ttk/arm-ttk/arm-ttk.psd1"  # default; the ARM_TTK_PSD1 env var overrides it
ARM_TTK_ENV = "ARM_TTK_PSD1"

# Passed to every Test-AzTemplate run. This rule is time-relative: it compares each apiVersion with
# the age of the newest one Microsoft publishes, so a template that passes today fails in N days with
# no change to it. A check like that cannot gate a PR; apiVersion currency is reviewed deliberately.
ALWAYS_SKIPPED_ARM_TTK = ["apiVersions Should Be Recent"]

# These write .terraform/ and .terraform.lock.hcl into the folder they run in, so run() runs them
# in a throwaway copy: the source tree stays exactly as committed and publish never meets them.
TERRAFORM_CHECKS = {"terraform-fmt", "terraform-init", "terraform-validate", "tflint"}
_COPY_IGNORE = shutil.ignore_patterns(".terraform", "*.tfstate*")


@dataclass
class Finding:
    template: str
    check: str
    output: str


def _pwsh_quote(value: str) -> str:
    """Escape a value for embedding in a PowerShell single-quoted string: '' is a literal '."""
    return str(value).replace("'", "''")


def _arm_ttk_skips(t: Template) -> list[str]:
    """Test names from the template's `arm-ttk:<test name>` lint_skip entries."""
    return [s["check"].split(":", 1)[1] for s in t.raw.get("lint_skip", [])
            if s["check"].startswith("arm-ttk:")]


def _arm_ttk(folder: Path, skip: list[str] = ()) -> list[str]:
    module_path = _pwsh_quote(os.environ.get(ARM_TTK_ENV) or ARM_TTK)
    folder_path = _pwsh_quote(folder)
    skips = ",".join(f"'{_pwsh_quote(n)}'" for n in [*ALWAYS_SKIPPED_ARM_TTK, *skip])
    script = (f"Import-Module '{module_path}'; "
              f"$r = Test-AzTemplate -TemplatePath '{folder_path}' -File azuredeploy.json -Skip {skips}; "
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
            cmds.append(("arm-ttk", _arm_ttk(d, _arm_ttk_skips(t)), d))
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
        for sh in sorted(d.rglob("*.sh")):
            rel = sh.relative_to(d).as_posix()
            cmds.append((f"shellcheck:{rel}", ["shellcheck", "-S", "warning", rel], d))
    if honour_skips:
        skipped = {s["check"] for s in t.raw.get("lint_skip", [])}
        cmds = [c for c in cmds if c[0] not in skipped and c[0].split(":")[0] not in skipped]
    return cmds


def _terraform_copy(t: Template, tmp: Path) -> Path:
    """Copy the template folder, and its cloud's shared `_` folders beside it, into tmp with the
    same relative layout (so a `../_modules/x` module source still resolves); return the copy."""
    cloud_dir = t.path.parent
    for shared in sorted(cloud_dir.iterdir()):
        if shared.is_dir() and shared.name.startswith("_"):
            shutil.copytree(shared, tmp / cloud_dir.name / shared.name, symlinks=True, ignore=_COPY_IGNORE)
    dest = tmp / cloud_dir.name / t.path.name
    shutil.copytree(t.path, dest, symlinks=True, ignore=_COPY_IGNORE)
    return dest


def _run_template(t: Template, tmp: Path) -> list[Finding]:
    findings: list[Finding] = []
    copy: Path | None = None
    for name, argv, cwd in commands(t):
        if name in TERRAFORM_CHECKS:
            if copy is None:
                copy = _terraform_copy(t, tmp)
            cwd = copy / cwd.relative_to(t.path)
        try:
            r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
        except FileNotFoundError:
            findings.append(Finding(f"{t.cloud}/{t.id}", name, f"{argv[0]} is not installed"))
            continue
        if r.returncode != 0:
            findings.append(Finding(f"{t.cloud}/{t.id}", name, (r.stdout + r.stderr).strip()))
    return findings


def _shared_scripts(root: Path) -> list[Finding]:
    """Shellcheck every *.sh under templates/<cloud>/_modules once; they belong to no template."""
    findings: list[Finding] = []
    for cloud_dir in sorted(p for p in root.glob("*") if p.is_dir()):
        modules = cloud_dir / "_modules"
        for sh in sorted(modules.rglob("*.sh")) if modules.is_dir() else []:
            rel = sh.relative_to(modules).as_posix()
            label = f"{cloud_dir.name}/_modules"
            argv = ["shellcheck", "-S", "warning", rel]
            try:
                r = subprocess.run(argv, cwd=modules, capture_output=True, text=True)
            except FileNotFoundError:
                findings.append(Finding(label, f"shellcheck:{rel}", "shellcheck is not installed"))
                continue
            if r.returncode != 0:
                findings.append(Finding(label, f"shellcheck:{rel}", (r.stdout + r.stderr).strip()))
    return findings


def _sentinel_columns(root: Path) -> list[Finding]:
    modules = root / "azure" / "_modules" / "sentinel"
    if not modules.is_dir():
        return []
    problems = sentinel.column_problems(modules)
    return [Finding("azure/_modules", "sentinel-columns", "\n".join(problems))] if problems else []


def run(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for t in load_all(root):
        with tempfile.TemporaryDirectory(prefix="abstract-lint-") as tmp:
            findings += _run_template(t, Path(tmp))
    return findings + _shared_scripts(root) + _sentinel_columns(root)
