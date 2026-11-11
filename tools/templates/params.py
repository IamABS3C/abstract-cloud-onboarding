"""Read each format's parameters and compare them with the template.yml contract."""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import hcl2
import yaml

from . import assemble, sentinel
from .model import FORM_KIND, FORM_KIND_FIELDS, PORTAL_FORM, Template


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


def cfn_params(doc: dict) -> dict[str, SourceParam]:
    """Parameters of a CloudFormation document, read with either loader (_CfnLoader, or
    cfn_specialize.load): Type, NoEcho and the presence of Default are plain values in both."""
    out = {}
    for n, p in (doc.get("Parameters") or {}).items():
        t = "securestring" if p.get("NoEcho") in (True, "true", "True") else _cfn_type(str(p.get("Type", "String")))
        out[n] = SourceParam(n, t, "Default" not in p)
    return out


def _cfn_doc(text: str) -> dict:
    return yaml.load(text, Loader=_CfnLoader) or {}


def from_cfn(path: Path) -> dict[str, SourceParam]:
    return cfn_params(_cfn_doc(path.read_text(encoding="utf-8")))


TF_WRAPPER_VARIABLES = {"resource_group_name", "extra_parameters"}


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


def portal_form(t: Template) -> Path:
    return t.path / PORTAL_FORM[t.raw["scope"]]


def portal_outputs(path: Path) -> set[str]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if "view" in doc:                                   # uiFormDefinition
        return set(doc["view"]["outputs"]["parameters"])
    return set(doc["parameters"]["outputs"])            # createUiDefinition


def portal_kind_problems(t: Template) -> list[str]:
    path = portal_form(t)
    if path.name != "uiFormDefinition.json":
        return []
    doc = json.loads(path.read_text(encoding="utf-8"))
    outputs = doc["view"]["outputs"]
    want = FORM_KIND[t.raw["scope"]]
    out = []
    if outputs.get("kind") != want:
        out.append(f"{t.cloud}/{t.id}: uiFormDefinition.json outputs.kind is {outputs.get('kind')!r}, "
                   f"scope {t.raw['scope']} needs {want!r}")
    for field in sorted(FORM_KIND_FIELDS[want] - set(outputs)):
        out.append(f"{t.cloud}/{t.id}: uiFormDefinition.json outputs lacks {field!r}, which kind {want} requires")
    return out


def _find(obj: object, name: str) -> dict | None:
    if isinstance(obj, dict):
        if obj.get("name") == name:
            return obj
        obj = list(obj.values())
    if isinstance(obj, list):
        for v in obj:
            hit = _find(v, name)
            if hit is not None:
                return hit
    return None


def asim_problems(t: Template) -> list[str]:
    """A portal form's asimSchemas dropdown must offer exactly the ASIM mappings that exist, and every
    entry of its defaultValue (when it has one) must be one of them."""
    where = f"{t.cloud}/{t.id}"
    form = portal_form(t)
    element = _find(json.loads(form.read_text(encoding="utf-8")), "asimSchemas")
    if element is None:
        return []
    modules = t.path.parent / "_modules" / "sentinel"
    stems = set(sentinel.asim_stems(modules))
    offered = {v.get("value") for v in (element.get("constraints") or {}).get("allowedValues") or []}
    out = [f"{where}: {form.name} asimSchemas offers {x}, which has no _modules/sentinel/asim/{x}.kql"
           for x in sorted(offered - stems)]
    out += [f"{where}: {form.name} asimSchemas does not offer {x}, which has _modules/sentinel/asim/{x}.kql"
            for x in sorted(stems - offered)]
    default = element.get("defaultValue")
    if default is not None:
        entries = default if isinstance(default, list) else [default]
        # A multi-select default is either the value or the portal's {"value": ...} form (the solution's guided form).
        values = {str(e["value"]) if isinstance(e, dict) and "value" in e else str(e) for e in entries}
        out += [f"{where}: {form.name} asimSchemas defaultValue includes {x}, which is not an offered ASIM schema"
                for x in sorted(values - stems)]
    return out


def arm_outputs(arm: dict) -> set[str]:
    return set((arm.get("outputs") or {}).keys())


def cfn_outputs(path: Path) -> set[str]:
    return set((_cfn_doc(path.read_text(encoding="utf-8")).get("Outputs") or {}).keys())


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


_PLACEHOLDER = re.compile(r"<[^<>]+>")


def _safe_secret_entry(entry: object) -> bool:
    """A parameters-file entry that publishes no secret: a Key Vault reference, or a value that is
    wholly one <placeholder>."""
    if not isinstance(entry, dict):
        return False
    if set(entry) == {"reference"} and isinstance(entry["reference"], dict):
        return True
    value = entry.get("value")
    return set(entry) == {"value"} and isinstance(value, str) and bool(_PLACEHOLDER.fullmatch(value))


def _cfn_example(doc: object, label: str) -> tuple[dict[str, str], list[str]]:
    """({key: value}, problems) for an AWS CLI parameters file: a list of
    {"ParameterKey": str, "ParameterValue": str}, each key once. Anything else is refused, since a
    shape this does not read would check nothing (an Azure-shaped AWS example once passed unread)."""
    if not isinstance(doc, list):
        return {}, [f"{label} must be a list of {{\"ParameterKey\", \"ParameterValue\"}} (the AWS CLI parameters file)"]
    entries: dict[str, str] = {}
    out: list[str] = []
    for i, e in enumerate(doc):
        if not (isinstance(e, dict) and set(e) == {"ParameterKey", "ParameterValue"}
                and isinstance(e["ParameterKey"], str) and isinstance(e["ParameterValue"], str)):
            out.append(f"{label} entry {i} must be exactly {{\"ParameterKey\": <string>, \"ParameterValue\": <string>}}")
            continue
        if e["ParameterKey"] in entries:
            out.append(f"{label} sets {e['ParameterKey']!r} twice")
        entries[e["ParameterKey"]] = e["ParameterValue"]
    return entries, out


def check(t: Template, arm: dict | None = None) -> list[str]:
    where = f"{t.cloud}/{t.id}"
    out: list[str] = []
    if t.cloud == "azure":
        if "bicep" in t.formats or "arm" in t.formats:
            if arm is not None:
                compiled = arm
            elif "bicep" in t.formats:
                compiled = compile_bicep(t.path / "main.bicep")
            else:
                compiled = json.loads((t.path / "mainTemplate.json").read_text(encoding="utf-8"))
            label = "main.bicep" if "bicep" in t.formats else "mainTemplate.json"
            out += _compare(t, from_arm(compiled), label)
            out += _compare_outputs(t, arm_outputs(compiled), label)
        if "portal-ui" in t.formats:
            form = portal_form(t)
            ui = portal_outputs(form)
            out += portal_kind_problems(t)
            out += asim_problems(t)
            names = {p.name for p in t.parameters}
            for p in t.parameters:
                if p.required and p.name not in ui:
                    out.append(f"{where}: required parameter {p.name!r} is not an output of {form.name}")
            for n in sorted(ui - names):
                out.append(f"{where}: {form.name} outputs {n!r}, which is not a parameter")
    if t.cloud == "aws" and "cloudformation" in t.formats:
        spec = t.raw.get("assemble")
        if spec is not None:
            # the assembled document, exactly as generate writes it; never what is on disk, which
            # a hand edit (reported below) or a stale generate could make disagree
            doc, label = _cfn_doc(t.assembled), assemble.label(spec)
            on_disk = t.path / "template.yaml"
            if on_disk.is_file() and on_disk.read_text(encoding="utf-8") != t.assembled:
                out.append(f"{where}: template.yaml differs from its assembly of {spec['from']}; generate owns "
                           "it: edit the source, then run `python -m tools.templates generate`")
        else:
            doc, label = _cfn_doc((t.path / "template.yaml").read_text(encoding="utf-8")), "template.yaml"
        out += _compare(t, cfn_params(doc), label)
        out += _compare_outputs(t, set((doc.get("Outputs") or {}).keys()), label)
    if t.cloud == "gcp" and "terraform" in t.formats:
        out += _compare(t, from_tf(t.path), "variables.tf")
        out += _compare_outputs(t, tf_outputs(t.path), "outputs.tf")
    if "terraform" in t.formats and t.cloud != "gcp":
        # An Azure template's Terraform wraps its ARM template, so it also needs the resource group to deploy into and a
        # free-form map for parameters a customer adds later. Those two are the wrapper's own, not template parameters.
        wrapper = TF_WRAPPER_VARIABLES if t.cloud == "azure" else set()
        out += _compare(t, {n: v for n, v in from_tf(t.path / "terraform").items() if n not in wrapper},
                        "terraform/variables.tf")
        out += _compare_outputs(t, tf_outputs(t.path / "terraform"), "terraform/outputs.tf")
    for ex in sorted((t.path / "examples").glob("*.parameters.json")):
        try:
            doc = json.loads(ex.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            out.append(f"{where}: examples/{ex.name} is not strict JSON (JSONC comments are not allowed)")
            continue
        declared = {p.name for p in t.parameters}
        if t.cloud == "aws":
            entries, shape = _cfn_example(doc, f"{where}: examples/{ex.name}")
            out += shape
        elif isinstance(doc, dict) and isinstance(doc.get("parameters"), dict):
            entries = doc["parameters"]
        else:
            out.append(f"{where}: examples/{ex.name} must be an ARM parameters file: an object whose "
                       "\"parameters\" is an object of {\"<name>\": {\"value\": ...}}")
            continue
        for key in sorted(set(entries) - declared):
            out.append(f"{where}: examples/{ex.name} sets {key!r}, which is not a parameter")
        # Example profiles publish verbatim to the mirror, so they get the rule template.yml already
        # has for example/default: a secret is never written down, only referenced or left a hole.
        for p in t.parameters:
            if p.name not in entries or not (p.secret or p.type == "securestring"):
                continue
            kind = "secret" if p.secret else "securestring"
            if t.cloud == "aws":
                if not _PLACEHOLDER.fullmatch(entries[p.name]):
                    out.append(f"{where}: examples/{ex.name} sets {p.name!r}, which is {kind}: use a "
                               "<placeholder>, never a value")
            elif not _safe_secret_entry(entries[p.name]):
                out.append(f"{where}: examples/{ex.name} sets {p.name!r}, which is {kind}: use a Key Vault "
                           "reference ({\"reference\": {...}}) or a <placeholder>, never a value")
    if "script" in t.formats:
        # Terraform reads terraform.tfvars; CloudFormation and ARM read the parameters file. An AWS
        # template with Terraform and no CloudFormation is a Terraform template, like a GCP one.
        tf_only = t.cloud == "gcp" or (t.cloud == "aws" and "terraform" in t.formats
                                       and "cloudformation" not in t.formats)
        expected = "terraform.tfvars" if tf_only else "parameters.example.json"
        if expected not in (t.path / "deploy.sh").read_text(encoding="utf-8"):
            out.append(f"{where}: deploy.sh must read {expected}")
    return out
