"""python -m tools.templates {validate,generate,lint,publish}: one entry point for people and CI."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import generate, lint, params, publish, references, scaffold
from .model import ContractError, load_all

REPO = Path(__file__).resolve().parents[2]


def _fail(problems: list[str]) -> int:
    for p in problems:
        print(p)
    print(f"{len(problems)} problem(s)")
    return 1


def _scaffold(a: argparse.Namespace) -> int:
    import yaml

    if len(a.args) != 2 or sum(bool(x) for x in (a.arm, a.tf, a.cfn)) != 1 or not (a.catalog or a.tf) or not a.out:
        return _fail(["usage: scaffold <cloud> <new-id> (--arm <compiled.json> | --tf <folder> | --cfn <template.yaml>) "
                       "--catalog <old-id> [--corpus <node.yml>] [--formats a,b] [--depends-on x,y] --out <folder>"])
    cloud, new_id = a.args
    target = a.out / "template.yml"
    if target.exists():
        return _fail([f"refusing to overwrite {target}"])
    catalog = a.catalog_file or a.repo / "app" / "catalog" / "entries.yml"
    entries = yaml.safe_load(catalog.read_text(encoding="utf-8"))["entries"]
    entry = next((e for e in entries if e["id"] == a.catalog), None)
    if entry is None and a.catalog:
        return _fail([f"no catalog entry with id {a.catalog!r} in {catalog}"])
    corpus = yaml.safe_load(a.corpus.read_text(encoding="utf-8")) if a.corpus else None
    formats = a.formats.split(",") if a.formats else None
    depends = [x for x in (a.depends_on or "").split(",") if x]
    if a.tf:
        text = scaffold.draft_tf(cloud, new_id, a.tf, entry, formats=formats, depends_on=depends)
    else:
        arm = json.loads(a.arm.read_text(encoding="utf-8")) if a.arm else None
        cfn = params._cfn_doc(a.cfn.read_text(encoding="utf-8")) if a.cfn else None
        text = scaffold.draft(cloud, new_id, arm, entry, corpus, formats=formats, depends_on=depends, cfn=cfn)
    a.out.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"wrote {target}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.templates")
    ap.add_argument("command", choices=["validate", "generate", "lint", "publish", "scaffold", "catalog"])
    ap.add_argument("args", nargs="*", help="scaffold: <cloud> <new-id>")
    ap.add_argument("--repo", type=Path, default=REPO,
                     help="repository root; --root defaults to <repo>/templates, and publish refuses any other --root")
    ap.add_argument("--root", type=Path, default=None, help="defaults to <repo>/templates")
    ap.add_argument("--check", action="store_true", help="generate: report stale files, write nothing")
    ap.add_argument("--no-compile", action="store_true", help="validate: use committed azuredeploy.json, not az bicep")
    ap.add_argument("--out", type=Path, help="publish: where to build the mirror; scaffold: the template folder")
    ap.add_argument("--verify-public", action="store_true",
                    help="catalog: fetch every public button target anonymously and compare it with this commit")
    ap.add_argument("--arm", type=Path, help="scaffold: the compiled ARM template")
    ap.add_argument("--tf", type=Path, help="scaffold: a Terraform root folder (instead of --arm)")
    ap.add_argument("--cfn", type=Path, help="scaffold: a CloudFormation template.yaml (for an assembled "
                    "template, its generated or specialized one)")
    ap.add_argument("--catalog", help="scaffold: the old catalog entry id")
    ap.add_argument("--catalog-file", type=Path, help="scaffold: defaults to <repo>/app/catalog/entries.yml")
    ap.add_argument("--corpus", type=Path, help="scaffold: the corpus node file (optional)")
    ap.add_argument("--formats", help="scaffold: comma-separated formats")
    ap.add_argument("--depends-on", help="scaffold: comma-separated template ids")
    a = ap.parse_args(argv)
    if a.command == "scaffold":
        return _scaffold(a)
    if a.root is None:
        a.root = a.repo / "templates"
    a.root = a.root.resolve()   # a relative --root once made ARM-TTK miss every template and exit 0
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
        problems += [f"{references.PATH.name}: {p}" for p in references.problems(references.load())]
        problems += references.template_problems(templates, references.index())
        from . import steps
        problems += [f"tools/guides/steps/{c}.yml: {p}" for c, d in steps.load_all().items() for p in steps.problems(d)]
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
        findings = lint.run(a.root, report=print)
        if findings:
            return _fail([f"{f.template} {f.check}:\n{f.output}" for f in findings])
        print(f"{len(templates)} template(s) lint clean")
        return 0
    if a.command == "catalog":
        import tempfile

        from . import catalog
        mirror = Path(tempfile.mkdtemp(prefix="abstract-catalog-")) / "mirror"
        try:
            pub = catalog.build(a.repo, a.repo / "app" / "web" / "public" / "catalog", a.repo / "app" / ".build" / "data",
                                a.repo / "app" / ".build" / "launch", mirror)
        except catalog.CatalogError as e:
            return _fail(e.problems)
        launch = sum(1 for t in pub["templates"] if t["launch_stack_key"])
        print(f"catalog: {len(pub['templates'])} template(s), {launch} Launch Stack, commit {pub['source']['commit']}")
        if a.verify_public:
            problems = catalog.verify_tree(mirror) or catalog.verify_public(mirror, pub)
            if problems:
                return _fail(problems + ["the public mirror is not this commit: republish it, then release again"])
            print("every public button target matches this commit")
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
