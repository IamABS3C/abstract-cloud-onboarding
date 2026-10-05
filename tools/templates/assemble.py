"""Assembled templates: `assemble: {from: _snippets/<file>, set: {<Param>: <value>}}` in an AWS
template.yml makes its template.yaml a GENERATED file, the snippet specialized for those values
(cfn_specialize). generate writes it, `generate --check` reports it stale, validate reads its
parameters and outputs from the assembly, never from what happens to be on disk.

`from` is relative to the template's cloud folder (templates/aws), and must resolve inside that
cloud's `_snippets/`. A problem here never stops a template from loading for a reason generate
could repair: a stale or hand-edited template.yaml is a generate/validate finding, not a contract
error, so one edit to a snippet cannot lock every template assembled from it out of `generate`.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from . import cfn_specialize


def source(folder: Path, spec: dict) -> Path:
    return folder.parent / spec["from"]


def label(spec: dict) -> str:
    return f"template.yaml (assembled from {spec['from']})"


def banner(folder: Path, spec: dict) -> str:
    fixed = ", ".join(f"{k}={v}" for k, v in spec["set"].items())
    where = f"templates/{folder.parent.name}/{spec['from']}"
    return (f"# Generated from {where} with {fixed} by `python -m tools.templates generate`. "
            "Do not edit: edit the source and run generate.\n"
            "# YAML comments do not survive generation: the source's comments, including the reason "
            "for each cfn-lint suppression, are in the source.\n")


def build(where: str, folder: Path, cloud: str, formats: list[str], spec: dict,
          description: str | None = None) -> tuple[str | None, list[str]]:
    """(the assembled template.yaml text, problems). The text is None whenever there is a problem.
    `description` replaces the source's top-level Description, which speaks for every variant
    ("pick the source with the SourceType parameter") and is what the CloudFormation console shows."""
    out: list[str] = []
    if cloud != "aws":
        out.append(f"{where}: assemble is for aws templates only (it generates a CloudFormation template.yaml)")
    if "cloudformation" not in formats:
        out.append(f"{where}: assemble generates template.yaml, which only the cloudformation format uses: "
                   "add cloudformation to formats or drop assemble")
    if out:
        return None, out
    snippets = folder.parent / "_snippets"
    src = source(folder, spec)
    if not src.resolve().is_relative_to(snippets.resolve()):
        return None, [f"{where}: assemble.from {spec['from']!r} resolves outside {folder.parent.name}/_snippets"]
    if not src.is_file():
        return None, [f"{where}: assemble.from {spec['from']!r} does not exist"]
    try:
        doc = cfn_specialize.load(src.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        return None, [f"{where}: assemble.from {spec['from']} is not valid YAML: {e}"]
    if not isinstance(doc, dict):
        return None, [f"{where}: assemble.from {spec['from']} is not a CloudFormation template (not a mapping)"]
    declared = doc.get("Parameters") or {}
    unknown = [k for k in spec["set"] if k not in declared]
    if unknown:
        return None, [f"{where}: assemble.set names {k!r}, which is not a parameter of {spec['from']}" for k in unknown]
    try:
        specialized = cfn_specialize.specialize(doc, dict(spec["set"]))
        if description:
            specialized["Description"] = description[:1024]   # CloudFormation's limit
        body = cfn_specialize.dump(specialized)
    except ValueError as e:
        return None, [f"{where}: assemble of {spec['from']} with {spec['set']}: {e}"]
    return banner(folder, spec) + body, []
