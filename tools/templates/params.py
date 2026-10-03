"""Read each format's parameters and compare them with the template.yml contract."""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import hcl2
import yaml

from .model import Template


@dataclass(frozen=True)
class SourceParam:
    name: str
    type: str
    required: bool


_ARM = {"string": "string", "securestring": "securestring", "int": "int", "bool": "bool",
        "array": "array", "object": "object", "secureobject": "object"}


def from_arm(arm: dict) -> dict[str, SourceParam]:
    return {n: SourceParam(n, _ARM.get(str(p.get("type", "")).lower(), str(p.get("type", "")).lower()),
                           "defaultValue" not in p)
            for n, p in (arm.get("parameters") or {}).items()}


class _CfnLoader(yaml.SafeLoader):
    """Accept CloudFormation short-form tags (!Ref, !Sub, ...) without interpreting them."""


_CfnLoader.add_multi_constructor("!", lambda loader, suffix, node: None)


def _cfn_type(t: str) -> str:
    if t == "Number":
        return "int"
    # "in" rather than "startswith": an SSM-backed parameter type
    # (AWS::SSM::Parameter::Value<List<String>>) carries "List<" in the middle of the string,
    # not at the start, and is an array just like a plain List<String>/CommaDelimitedList.
    if "List<" in t or t == "CommaDelimitedList":
        return "array"
    return "string"


def from_cfn(path: Path) -> dict[str, SourceParam]:
    doc = yaml.load(path.read_text(encoding="utf-8"), Loader=_CfnLoader) or {}
    out = {}
    for n, p in (doc.get("Parameters") or {}).items():
        t = "securestring" if p.get("NoEcho") in (True, "true", "True") else _cfn_type(str(p.get("Type", "String")))
        out[n] = SourceParam(n, t, "Default" not in p)
    return out


def _tf_type(t: object) -> str:
    s = str(t or "string").replace("${", "").replace("}", "").strip()
    if s.startswith(("list", "set", "tuple")):
        return "array"
    if s.startswith(("map", "object")):
        return "object"
    return {"string": "string", "number": "int", "bool": "bool"}.get(s, "string")


def from_tf(folder: Path) -> dict[str, SourceParam]:
    out = {}
    for f in sorted(folder.glob("*.tf")):
        with f.open(encoding="utf-8") as fh:
            doc = hcl2.load(fh)
        for block in doc.get("variable", []):
            for name, body in block.items():
                t = "securestring" if body.get("sensitive") is True else _tf_type(body.get("type"))
                out[name] = SourceParam(name, t, "default" not in body)
    return out


def portal_outputs(path: Path) -> set[str]:
    return set(json.loads(path.read_text(encoding="utf-8"))["parameters"]["outputs"])


def arm_outputs(arm: dict) -> set[str]:
    return set((arm.get("outputs") or {}).keys())


def cfn_outputs(path: Path) -> set[str]:
    doc = yaml.load(path.read_text(encoding="utf-8"), Loader=_CfnLoader) or {}
    return set((doc.get("Outputs") or {}).keys())


def tf_outputs(folder: Path) -> set[str]:
    out: set[str] = set()
    for f in sorted(folder.glob("*.tf")):
        with f.open(encoding="utf-8") as fh:
            doc = hcl2.load(fh)
        for block in doc.get("output", []):
            out.update(block.keys())
    return out


def compile_bicep(path: Path) -> dict:
    r = subprocess.run(["az", "bicep", "build", "--file", str(path), "--stdout"],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def _compare(t: Template, source: dict[str, SourceParam], label: str) -> list[str]:
    where = f"{t.cloud}/{t.id}"
    declared = {p.name: p for p in t.parameters}
    out = []
    for n in sorted(set(source) - set(declared)):
        out.append(f"{where}: parameter {n!r} is in {label} but not declared in template.yml")
    for n in sorted(set(declared) - set(source)):
        out.append(f"{where}: parameter {n!r} is declared in template.yml but missing from {label}")
    for n in sorted(set(declared) & set(source)):
        d, s = declared[n], source[n]
        if d.required != s.required:
            out.append(f"{where}: parameter {n!r} is {'required' if d.required else 'optional'} in template.yml "
                       f"but {'required' if s.required else 'optional'} in {label}")
        if d.type != s.type:
            out.append(f"{where}: parameter {n!r} has type {d.type!r} in template.yml but {s.type!r} in {label}")
    return out


def _compare_outputs(t: Template, actual: set[str], label: str) -> list[str]:
    where = f"{t.cloud}/{t.id}"
    declared = set(t.outputs)
    out = []
    for n in sorted(actual - declared):
        out.append(f"{where}: {label} has output {n!r}, which is not declared in template.yml outputs")
    for n in sorted(declared - actual):
        out.append(f"{where}: template.yml declares output {n!r}, which is missing from {label}")
    return out


def check(t: Template, arm: dict | None = None) -> list[str]:
    where = f"{t.cloud}/{t.id}"
    out: list[str] = []
    if t.cloud == "azure":
        if "bicep" in t.formats:
            compiled = arm if arm is not None else compile_bicep(t.path / "main.bicep")
            out += _compare(t, from_arm(compiled), "main.bicep")
            out += _compare_outputs(t, arm_outputs(compiled), "main.bicep")
        if "portal-ui" in t.formats:
            ui = portal_outputs(t.path / "createUiDefinition.json")
            names = {p.name for p in t.parameters}
            for p in t.parameters:
                if p.required and p.name not in ui:
                    out.append(f"{where}: required parameter {p.name!r} is not an output of createUiDefinition.json")
            for n in sorted(ui - names):
                out.append(f"{where}: createUiDefinition.json outputs {n!r}, which is not a parameter")
    if t.cloud == "aws" and "cloudformation" in t.formats:
        out += _compare(t, from_cfn(t.path / "template.yaml"), "template.yaml")
        out += _compare_outputs(t, cfn_outputs(t.path / "template.yaml"), "template.yaml")
    if t.cloud == "gcp" and "terraform" in t.formats:
        out += _compare(t, from_tf(t.path), "variables.tf")
        out += _compare_outputs(t, tf_outputs(t.path), "outputs.tf")
    if "terraform" in t.formats and t.cloud != "gcp":
        out += _compare(t, from_tf(t.path / "terraform"), "terraform/variables.tf")
        out += _compare_outputs(t, tf_outputs(t.path / "terraform"), "terraform/outputs.tf")
    if "script" in t.formats:
        expected = "terraform.tfvars" if t.cloud == "gcp" else "parameters.example.json"
        if expected not in (t.path / "deploy.sh").read_text(encoding="utf-8"):
            out.append(f"{where}: deploy.sh must read {expected}")
    return out
