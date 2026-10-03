"""python -m tools.templates {validate,generate,lint,publish}: one entry point for people and CI."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import generate, lint, params, publish
from .model import ContractError, load_all

REPO = Path(__file__).resolve().parents[2]


def _fail(problems: list[str]) -> int:
    for p in problems:
        print(p)
    print(f"{len(problems)} problem(s)")
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.templates")
    ap.add_argument("command", choices=["validate", "generate", "lint", "publish"])
    ap.add_argument("--repo", type=Path, default=REPO,
                     help="repository root; --root defaults to <repo>/templates, and publish refuses any other --root")
    ap.add_argument("--root", type=Path, default=None, help="defaults to <repo>/templates")
    ap.add_argument("--check", action="store_true", help="generate: report stale files, write nothing")
    ap.add_argument("--no-compile", action="store_true", help="validate: use committed azuredeploy.json, not az bicep")
    ap.add_argument("--out", type=Path, help="publish: where to build the mirror")
    a = ap.parse_args(argv)
    if a.root is None:
        a.root = a.repo / "templates"
    try:
        templates = load_all(a.root)
    except ContractError as e:
        return _fail(e.problems)

    if a.command == "validate":
        problems: list[str] = []
        for t in templates:
            arm = None
            if t.cloud == "azure" and a.no_compile and (t.path / "azuredeploy.json").is_file():
                arm = json.loads((t.path / "azuredeploy.json").read_text())
            try:
                problems += params.check(t, arm=arm)
            except subprocess.CalledProcessError as e:
                detail = (e.stderr or e.stdout or str(e)).strip()
                first_line = detail.splitlines()[0] if detail else str(e)
                problems.append(f"{t.cloud}/{t.id}: bicep build failed: {first_line}")
        if problems:
            return _fail(problems)
        print(f"{len(templates)} template(s) valid")
        return 0
    if a.command == "generate":
        changed = generate.run(a.root, check=a.check)
        if a.check and changed:
            return _fail([f"stale or missing generated file: {c}" for c in changed])
        print(f"{len(changed)} file(s) {'stale' if a.check else 'written'}")
        return 0
    if a.command == "lint":
        findings = lint.run(a.root)
        if findings:
            return _fail([f"{f.template} {f.check}:\n{f.output}" for f in findings])
        print(f"{len(templates)} template(s) lint clean")
        return 0
    expected_root = (a.repo / "templates").resolve()
    if a.root.resolve() != expected_root:
        return _fail([f"refusing to publish: --root {a.root} is not {expected_root} "
                       "(pass --repo to point at a different repository)"])
    out = a.out or Path("/tmp/abstract-cloud-templates")
    try:
        files = publish.build_mirror(a.repo, out)
    except publish.PublishError as e:
        return _fail(e.problems)
    problems = publish.check_mirror(out, publish.leak_name_patterns(a.repo))
    if problems:
        return _fail(problems)
    print(f"mirror built at {out}: {len(files)} file(s), every link resolves")
    return 0


if __name__ == "__main__":
    sys.exit(main())
