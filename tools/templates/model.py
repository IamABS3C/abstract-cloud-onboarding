"""Load and validate templates: one folder per template, recognised by its template.yml."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import jsonschema
import yaml

from . import assemble

SCHEMA = json.loads((Path(__file__).parent / "schema" / "template.schema.json").read_text())

FORMATS_BY_CLOUD = {
    "azure": {"bicep", "arm", "portal-ui", "script", "terraform"},
    "aws": {"cloudformation", "launch-stack", "script", "terraform"},
    "gcp": {"terraform", "script", "cloud-shell"},
}

# Files a person writes. Generated files (azuredeploy.json, parameter examples, README.md, an
# assembled template.yaml) are checked by generate.py, not here. A template.yml with `assemble`
# does not author its template.yaml: generate writes it from the snippet (assemble.py).
AUTHORED_FILES = {
    "azure": {"bicep": ["main.bicep"], "portal-ui": [],
              "script": ["deploy.sh"], "terraform": ["terraform/main.tf", "terraform/variables.tf"]},
    "aws": {"cloudformation": ["template.yaml"], "script": ["deploy.sh"],
            "terraform": ["terraform/main.tf", "terraform/variables.tf"]},
    "gcp": {"terraform": ["main.tf", "variables.tf"], "script": ["deploy.sh"], "cloud-shell": ["TUTORIAL.md"]},
}

# An Azure portal form is bound to the template's deployment scope: a resource-group template
# uses createUiDefinition.json; every wider scope uses uiFormDefinition.json, whose
# outputs.kind and companion fields must match the scope (checked in params.portal_kind_problems).
PORTAL_FORM = {"resource-group": "createUiDefinition.json", "subscription": "uiFormDefinition.json",
               "management-group": "uiFormDefinition.json", "tenant": "uiFormDefinition.json"}
FORM_KIND = {"subscription": "Subscription", "management-group": "ManagementGroup", "tenant": "Tenant"}
FORM_KIND_FIELDS = {"Subscription": {"subscriptionId", "location", "parameters"},
                    "ManagementGroup": {"managementGroupId", "location", "parameters"},
                    "Tenant": {"location", "parameters"}}

# The pre-cutover, old-layout folders under templates/<cloud>/ that exist today and have no
# template.yml (enumerated 2026-10-02 with `find templates -mindepth 2 -maxdepth 2 -type d`,
# minus the three already-ported fixture-shaped templates). Parts 1B-1D port these clouds one at
# a time and shrink this list as each folder either becomes a real template.yml folder or is
# retired; part 1E requires the list empty. A folder here is silently skipped by load_all, same
# as today; a folder that is NEITHER in this list NOR a template.yml folder NOR a `_`-prefixed
# shared folder (_modules, _snippets) is a problem instead of vanishing silently (review I5).
LEGACY_DIRS = {
    ("gcp", "terraform"),
}


# Every ARM-TTK test a `lint_skip: arm-ttk:<name>` may name: the deploymentTemplate and AllFiles
# groups of the pinned module (.devcontainer/tools.lock, arm-ttk 0ec9a41), which are the groups
# `Test-AzTemplate -File azuredeploy.json` runs. Test-AzTemplate names a test after its file
# (testcases/<group>/<Name>.test.ps1, `_` and `-` read as spaces). Checked in, so validate gives the
# same answer with or without ARM-TTK installed; test_lint compares it with the module when present.
ARM_TTK_TESTS = frozenset({
    "adminPassword Should Not Be A Literal", "adminUsername Should Not Be A Literal",
    "apiVersions Should Be Recent", "apiVersions Should Be Recent In Reference Functions",
    "artifacts parameter", "CommandToExecute Must Use ProtectedSettings For Secrets",
    "DependsOn Best Practices", "Deployment Resources Must Not Be Debug",
    "DeploymentTemplate Must Not Contain Hardcoded Uri", "DeploymentTemplate Schema Is Correct",
    "Dynamic Variable References Should Not Use Concat", "IDs Should Be Derived From ResourceIDs",
    "JSONFiles Should Be Valid", "Location Should Not Be Hardcoded",
    "ManagedIdentityExtension must not be used", "Min And Max Value Are Numbers",
    "Outputs Must Not Contain Secrets", "Parameter Types Should Be Consistent",
    "Parameters Must Be Referenced", "Password params must be secure",
    "providers apiVersions Is Not Permitted", "ResourceIds should not contain",
    "Resources Should Have Location", "Resources Should Not Be Ambiguous",
    "Secure Params In Nested Deployments", "Secure String Parameters Cannot Have Default",
    "Template Should Not Contain Blanks", "URIs Should Be Properly Constructed",
    "Variables Must Be Referenced", "Virtual Machines Should Not Be Preview",
    "VM Images Should Use Latest Version", "VM Size Should Be A Parameter",
})


class ContractError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass
class Parameter:
    name: str
    type: str
    required: bool
    description: str
    example: object | None = None
    default: object | None = None
    find_it: str | None = None
    secret: bool = False


@dataclass
class Template:
    path: Path
    id: str
    cloud: str
    role: str
    title: str
    formats: list[str]
    parameters: list[Parameter]
    outputs: list[str]
    raw: dict = field(repr=False)
    # The generated template.yaml text when template.yml has `assemble`, computed once at load.
    assembled: str | None = field(default=None, repr=False)


def _strings(obj: object, prefix: str = ""):
    """Yield (path, value) for every string in nested dicts and lists; the path is slash-joined
    (the same shape as the schema errors), so it names the exact item."""
    if isinstance(obj, str):
        yield prefix, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(v, f"{prefix}/{k}" if prefix else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _strings(v, f"{prefix}/{i}" if prefix else str(i))


def _problems(folder: Path, data: object) -> tuple[list[str], str | None]:
    """(every problem, the assembled template.yaml text when template.yml has a clean `assemble`)."""
    where = f"{folder.parent.name}/{folder.name}"
    if not isinstance(data, dict):
        return [f"{where}: template.yml is not a mapping"], None
    out = [f"{where}: {'/'.join(map(str, e.path)) or '(root)'}: {e.message}"
           for e in sorted(jsonschema.Draft202012Validator(SCHEMA).iter_errors(data), key=lambda e: list(e.path))]
    if out:
        return out, None
    if data["id"] != folder.name:
        out.append(f"{where}: id {data['id']!r} must equal the folder name {folder.name!r}")
    cloud, role = data["id"].split("-")[0], data["id"].split("-")[1]
    if data["cloud"] != folder.parent.name or cloud != data["cloud"]:
        out.append(f"{where}: cloud {data['cloud']!r} must match the id and the parent folder {folder.parent.name!r}")
    if role != data["role"]:
        out.append(f"{where}: role {data['role']!r} must match the role in the id ({role!r})")
    if len(data["title"].split()) > 6:
        out.append(f"{where}: title must be six words at most: {data['title']!r}")
    if re.search(r"\babstract\b", data["title"], re.IGNORECASE):
        out.append(f"{where}: title must not contain 'Abstract': {data['title']!r}")
    if not data["title"][:1].isupper():
        out.append(f"{where}: title must start with a capital letter: {data['title']!r}")
    for f in data["formats"]:
        if f not in FORMATS_BY_CLOUD[data["cloud"]]:
            out.append(f"{where}: format {f!r} is not a {data['cloud']} format")
        for rel in AUTHORED_FILES[data["cloud"]].get(f, []):
            if f == "cloudformation" and rel == "template.yaml" and "assemble" in data:
                continue  # generated from the snippet; generate --check and validate own it
            if not (folder / rel).is_file():
                out.append(f"{where}: format {f!r} needs {rel}")
    if data["cloud"] == "azure" and "portal-ui" in data["formats"]:
        want = PORTAL_FORM.get(data["scope"])
        if want is None:
            out.append(f"{where}: scope {data['scope']} has no Azure portal form (portal-ui)")
        else:
            other = ({"createUiDefinition.json", "uiFormDefinition.json"} - {want}).pop()
            if not (folder / want).is_file():
                out.append(f"{where}: scope {data['scope']} needs {want}, not {other}")
            elif (folder / other).is_file():
                out.append(f"{where}: scope {data['scope']} needs {want}, not {other}")
    if "launch-stack" in data["formats"] and "cloudformation" not in data["formats"]:
        out.append(f"{where}: launch-stack needs the cloudformation format")
    if "arm" in data["formats"] and "bicep" not in data["formats"] and not (folder / "mainTemplate.json").is_file():
        out.append(f"{where}: arm needs the bicep format or an authored mainTemplate.json")
    if (folder / "main.bicep").is_file() and (folder / "mainTemplate.json").is_file():
        out.append(f"{where}: main.bicep and mainTemplate.json both exist (two sources for azuredeploy.json)")
    outputs = set(data["outputs"])
    for key, ref in (data.get("abstract") or {}).get("parameters_from_outputs", {}).items():
        if ref.split(".", 1)[1] not in outputs:
            out.append(f"{where}: abstract.parameters_from_outputs.{key} refers to {ref}, which is not in outputs")
    names = [p["name"] for p in data["parameters"]]
    for dup in {n for n in names if names.count(n) > 1}:
        out.append(f"{where}: parameter {dup!r} is declared twice")
    for p in data["parameters"]:
        if p.get("secret") or p.get("type") == "securestring":
            kind = "secret" if p.get("secret") else "securestring"
            for field in ("example", "default"):
                if p.get(field) is not None:
                    out.append(f"{where}: parameter {p['name']!r} is {kind} and must not carry "
                               f"a published {field} (it would publish the real value verbatim)")
    for i, skip in enumerate(data.get("lint_skip", [])):
        kind, _, rest = skip["check"].partition(":")
        if kind == "arm-ttk" and rest not in ARM_TTK_TESTS:
            out.append(f"{where}: lint_skip/{i}/check names {rest!r}, which is not an ARM-TTK test "
                       "(exact name, as in model.ARM_TTK_TESTS), so it would skip nothing")
        if kind == "shellcheck" and not (folder / rest).is_file():
            out.append(f"{where}: lint_skip/{i}/check {skip['check']!r} names no such script, so it would skip nothing")
    for path, text in _strings(data):
        if text.startswith("REVIEW:"):
            out.append(f"{where}: {path} still carries a scaffold placeholder: {text!r}")
    assembled = None
    if "assemble" in data:
        assembled, problems = assemble.build(where, folder, data["cloud"], data["formats"], data["assemble"],
                                             description=f"Abstract Security - {data['title']}. {data['summary']}")
        out += problems
    return out, assembled


def _build(folder: Path, data: dict, assembled: str | None) -> Template:
    params = [Parameter(name=p["name"], type=p["type"], required=p["required"], description=p["description"],
                        example=p.get("example"), default=p.get("default"), find_it=p.get("find_it"),
                        secret=p.get("secret", False)) for p in data["parameters"]]
    return Template(path=folder, id=data["id"], cloud=data["cloud"], role=data["role"], title=data["title"],
                    formats=list(data["formats"]), parameters=params, outputs=list(data["outputs"]), raw=data,
                    assembled=assembled)


def load_template(folder: Path) -> Template:
    try:
        data = yaml.safe_load((folder / "template.yml").read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ContractError([f"{folder.parent.name}/{folder.name}: template.yml is not valid YAML: {e}"]) from e
    problems, assembled = _problems(folder, data)
    if problems:
        raise ContractError(problems)
    return _build(folder, data, assembled)


def load_all(root: Path) -> list[Template]:
    templates, problems = [], []
    for yml in sorted(root.glob("*/*/template.yml")):
        try:
            templates.append(load_template(yml.parent))
        except ContractError as e:
            problems.extend(e.problems)
    for cloud_dir in sorted(p for p in root.glob("*") if p.is_dir()):
        for folder in sorted(p for p in cloud_dir.glob("*") if p.is_dir()):
            if (folder / "template.yml").is_file() or folder.name.startswith("_"):
                continue  # has a contract (already loaded above, or already reported there)
            if (cloud_dir.name, folder.name) in LEGACY_DIRS:
                continue
            problems.append(f"{cloud_dir.name}/{folder.name}: no template.yml, and not a known "
                            "pre-cutover folder (LEGACY_DIRS) or a shared `_` folder")
    ids = {t.id for t in templates}
    for t in templates:
        for dep in t.raw.get("depends_on", []):
            if dep not in ids:
                problems.append(f"{t.cloud}/{t.id}: depends_on {dep!r}, which is not a template")
    if problems:
        raise ContractError(problems)
    return templates
