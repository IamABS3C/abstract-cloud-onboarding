"""Assemble the one public mirror from templates/, public docs and generated READMEs, then check it.

What can reach the mirror is decided by three independent layers, each of which fails closed:

1. the source set is the git-tracked files under the published roots, never a filesystem walk, so
   an untracked or ignored file (a local .env, a terraform plan, credentials) cannot ship;
2. every tracked file must be on an ALLOWLIST (per cloud, from the layout in the part 1 spec §1)
   and must not match DENIED; anything else is refused by name before a single file is copied;
3. check_mirror scans what was built for private keys, service-account JSON, storage and Event
   Hubs keys, restricted customer names (the same list export/build-public.sh reads), and every
   other class build-public.sh's gate refuses: local paths, AWS and Slack tokens, bearer tokens,
   Notion ids, Abstract account ids, enrollment tokens and files over 90 MB.
"""
from __future__ import annotations

import fnmatch
import json
import os
import posixpath
import re
import shutil
import subprocess
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, unquote, urlparse

import yaml

from . import homes, links
from .check_links import broken
from .model import load_all

# Patterns a file or directory component must never match in the published mirror, matched
# case-insensitively (CI runs on Linux, where fnmatch is case-sensitive by default, and a
# differently-cased secret file is still a secret). "*.tfstate*" alone covers both a plain
# terraform.tfstate and a dash-suffixed remote-backend backup ("terraform.tfstate-21700000000").
# "internal" denies any internal/ folder wherever it appears. This is the second layer: the
# allowlist below already refuses most of these, and DENIED still refuses them if the allowlist
# is ever widened. AGENTS.md/CLAUDE.md/GEMINI.md are here because *.md is allowlisted: an AI
# working-notes file once leaked customer context into a public repository.
DENIED = ["*.tfvars", "*.tfstate*", ".terraform", "internal", "backend.tf",
          "*.pem", "*.key", ".env", ".env.*", ".DS_Store", "__pycache__", "*.pyc",
          "*.tfvars.json", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*", "id_ecdsa*", "*credentials*",
          "*.log", ".npmrc", ".terraformrc", "AGENTS.md", "CLAUDE.md", "GEMINI.md"]
ALLOWED = ["*.tfvars.example"]
ROOT_FILES = ["LICENSE", "SECURITY.md"]
SHARED_DIRS = ["_modules", "_snippets", "_pieces", "_cli"]

# The allowlist. A template folder publishes, at its top level, the exact names its cloud's layout
# lists (spec §1) plus the shared globs; below the top level (terraform/, diagrams/...) only the
# globs. JSON is allowed only by exact name. The template's declared abstract.parser path is
# allowed too. No dotfile anywhere. Shared folders and docs/public have their own globs.
TEMPLATE_FILES = {
    "azure": {"template.yml", "main.bicep", "azuredeploy.json", "createUiDefinition.json",
              "parameters.example.json", "deploy.sh", "README.md",
              "mainTemplate.json"},  # spec §2: the managed-app port is "arm (mainTemplate)"
    "aws": {"template.yml", "template.yaml", "parameters.example.json", "deploy.sh", "README.md"},
    "gcp": {"template.yml", "main.tf", "variables.tf", "outputs.tf", "terraform.tfvars.example",
            "backend.tf.example", "deploy.sh", "TUTORIAL.md", "README.md"},
}
TEMPLATE_FILES["azure"] |= {"uiFormDefinition.json", "bicepconfig.json", "diagram.spec.json"}
TEMPLATE_FILES["aws"] |= {"diagram.spec.json"}
TEMPLATE_FILES["gcp"] |= {"diagram.spec.json"}
TEMPLATE_GLOBS = ["*.tf", "*.bicep", "*.md", "*.drawio", "*.png", "*.svg",
                  "backend.tf.example", "*.tfvars.example",
                  "*.tftest.hcl"]  # terraform/tests/: `terraform test` files, plain HCL with no state
# Template subfolders that carry content of their own: below the top level, ONLY that folder's
# globs apply (a .bicep under scripts/ is refused). Other subfolders (terraform/, diagrams/) keep
# the template globs.
SUBDIR_GLOBS = {"examples": ["*.parameters.json"], "content": ["*.yaml", "*.yml", "*.json", "*.kql", "ReleaseNotes.md"],
                "scripts": ["*.sh", "*.ps1"],   # the Sentinel solution's guided installer is PowerShell
                # The Sentinel solution's preset forms, one per menu choice (the Builder's Deploy to Azure links open them).
                "forms": ["createUiDefinition.*.json"],
                # The discovery template's embedded kit: compiled into azuredeploy.json from these files.
                "payload": ["*.b64", "*.ps1", "manifest.json", "workbook.json"]}
# sentinel-app-logo.png: the Abstract logo the Sentinel solution's app script sets on the Entra app (loadFileAsBase64).
SHARED_GLOBS = {"_modules": ["*.bicep", "*.tf", "*.md", "*.sh", "*.kql", "*.json", "sentinel-app-logo.png"],  # azure snippets, gcp modules
                "_snippets": ["*.yaml", "*.md"],
                # One Deploy to Azure template per piece of a template (tools/sentinel-solution/pieces): <template>/<id>/azuredeploy.json
                # and createUiDefinition.json, and <template>/catalog.json. Outside the template folders, which arm-ttk tests whole.
                "_pieces": ["azuredeploy.json", "createUiDefinition.json", "catalog.json"],
                # abstract-sentinel, the Sentinel solution's installer (tools/sentinel-solution/cli/build_cli.py): the module, its two
                # one-line starts, the version manifest with every file's sha256, and the Discovery script and queries it runs;
                # since 1.2.0 also the assessment and comparison report (compare.py and the files it reads), by exact name.
                "_cli": ["AbstractSentinel.psm1", "AbstractSentinel.psd1", "install.ps1", "install.sh", "manifest.json", "assessment.kql",
                         "assessment.json", "Get-SentinelInventory.ps1", "compare.py", "suite_gate.py", "source_coverage.py",
                         "source-coverage.json", "microsoft-facts.json", "abstract-logo-black.svg", "abstract-logo-white.svg"]}               # aws CloudFormation fragments
DOCS_GLOBS = ["*.md", "*.png", "*.svg", "*.drawio"]
# The customer guides built as static pages (served by GitHub Pages from the mirror's docs/), by exact folder: the page,
# its WebP screenshots, and the released files it offers for download (tools/templates/tests/test_sentinel_guide.py
# keeps each one byte-identical to the template it copies). Each pattern is a path below the guide's folder and must match
# at its own depth, so shots/*.webp does not allow a WebP under shots/x/ and a name under files/ is allowed only there.
DOCS_SITE_GLOBS = {"sentinel-guide": ["index.html", "shots/*.webp",
                                      "files/abstract-sentinel-solution.json",
                                      "files/abstract-sentinel-solution.createUiDefinition.json",
                                      "files/all_fields.json", "files/all_fields.transform.txt",
                                      "files/connect-abstract.sh",
                                      "files/Install-AbstractSentinel.ps1",
                                      "files/abstract-sentinel-push-connector.json",
                                      "files/abstract-sentinel-push-connector.form.json",
                                      "files/Abstract-Sentinel-Playbook.pdf",
                                      "files/abstract-manual.zip", "files/abstract-manual/*"],
                   # The two standalone guides (tools/sentinel_guides): the manual one by hand, the ARM/Bicep one with the template.
                   "sentinel-manual": ["index.html", "shots/*.webp", "files/index.html", "files/*.json", "files/*.kql",
                                       "files/abstract-table.columns.txt", "files/get-abstract-settings.sh",
                                       "files/lanes/*.dataflow.json"],
                   "sentinel-arm": ["index.html", "shots/*.webp", "files/azuredeploy.json", "files/checkpoint.parameters.json",
                                    "files/connect-abstract.sh", "files/get-abstract-settings.sh"],
                   # The guided walkthrough's content model (tools/sentinel_walkthrough): the data a page renders, and its downloads.
                   "sentinel-walkthrough": ["walkthrough.json", "files/*.json", "files/*.kql", "files/*.sh", "files/*.ps1",
                                            "files/abstract-table.columns.txt", "files/lanes/*.dataflow.json", "files/asim/*.transform.kql",
                                            "files/tables/*.json", "files/tables/*.columns.txt", "files/rules/*.template.json",
                                            "files/parameters/*.json",
                                            # the setup playbook rendered from that model (tools/sentinel_walkthrough/page.py),
                                            # its ready-made PDFs (one per method and one with all), its pictures, the
                                            # per-vendor files and the zip of every file
                                            "index.html", "pdf/abstract-sentinel-*.pdf", "shots/*.webp", "shots/*.png",
                                            "files/abstract-sentinel-files.zip", "files/assembled/*/*.json", "files/assembled/*/*.kql",
                                            "files/assembled/*/rules/family/*.json",
                                            "fonts/*.woff2", "fonts/OFL-JetBrainsMono.txt", "fonts/OFL-Barlow.txt", "fonts/OFL-BarlowSemiCondensed.txt"],
                   # Sentinel Discovery, a package of its own (tools/sentinel_discovery_page): the page, its pictures and fonts,
                   # and its downloads (byte copies of the template and the script kit, and one zip of them).
                   "sentinel-discovery": ["index.html", "pdf/sentinel-discovery-*.pdf", "shots/*.webp", "files/*.json", "files/*.ps1", "files/*.kql", "files/*.sh",
                                          "files/sentinel-discovery.zip", "fonts/*.woff2", "fonts/OFL-JetBrainsMono.txt",
                                          "fonts/OFL-Barlow.txt", "fonts/OFL-BarlowSemiCondensed.txt"]}
# The one dotfile a template may publish: a Terraform root's committed provider lockfile, at the
# template's top level only (part 1D Ruling 2: reproducible provider selection for the customer).
TEMPLATE_DOTFILES = {"gcp": {".terraform.lock.hcl"}}
# Guided-setup tooling that publishes at the same path in the mirror, so a script that resolves
# the template folders relative to itself works in both trees (part 1D Ruling 1).
TOOL_ROOTS = {"tools/gcp-guided-setup": ["*.sh", "*.md", "*.py", "*.json"],   # sink_routes.py, permissions.py + .json
              "tools/aws-template-publisher": ["*.sh"]}   # discover.sh, which the AWS guide runs first, and publish.sh

# The public repository's .gitignore: a customer who clones it and fills in a template must not commit their values,
# Terraform's state (which can hold a key) or an exported Infrastructure Manager preview by accident.
PUBLIC_GITIGNORE = """# Your deployment values and Terraform's working files. The *.tfvars.example files are the templates.
*.tfvars
!*.tfvars.example
*.tfstate
*.tfstate.*
.terraform/
*.tfplan
# An exported Infrastructure Manager preview holds the deployment's inputs.
abstract-preview*
"""

# Written into every mirror build_mirror creates. An existing, non-empty --out is replaced only
# when it carries this marker, so a mistyped --out can never delete someone's folder. The marker
# is not counted in the returned file list; it does ship in the mirror (it holds no data).
MARKER = ".abstract-mirror"


class PublishError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


def _denied(name: str) -> bool:
    n = name.lower()
    return (any(fnmatch.fnmatch(n, p.lower()) for p in DENIED)
            and not any(fnmatch.fnmatch(n, p.lower()) for p in ALLOWED))


def _check_out_is_safe(repo_root: Path, out: Path) -> None:
    repo = repo_root.resolve()
    o = out.resolve()
    templates_dir = repo / "templates"
    docs_public_dir = repo / "docs" / "public"
    if repo.is_relative_to(o):
        raise PublishError([f"refusing to use {out} as the mirror output: it is the repo root "
                             "or an ancestor of it, and build_mirror deletes it"])
    if o.is_relative_to(templates_dir) or o.is_relative_to(docs_public_dir):
        raise PublishError([f"refusing to use {out} as the mirror output: it is inside "
                             f"{o.relative_to(repo)}, which build_mirror deletes and also publishes from"])
    if out.is_symlink():
        raise PublishError([f"refusing to use {out} as the mirror output: it is a symlink"])
    if out.exists() and not out.is_dir():
        raise PublishError([f"refusing to use {out} as the mirror output: it is not a folder"])
    if out.is_dir() and any(out.iterdir()):
        marker = out / MARKER
        if marker.is_symlink() or not marker.is_file():
            raise PublishError([f"refusing to use {out} as the mirror output: it is not empty and has no "
                                 f"{MARKER} marker, so it is not a previous mirror and build_mirror would delete it"])


def _tracked(repo_root: Path) -> list[str]:
    """Every path in the git index of repo_root, which must be the top of a git work tree."""
    try:
        top = subprocess.run(["git", "-C", str(repo_root), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True)
    except FileNotFoundError as e:
        raise PublishError(["refusing to publish: git is not installed, and publish reads only git-tracked files"]) from e
    if top.returncode != 0:
        # Git's own reason matters here: in a container running as root over a checkout owned
        # by another user it is "dubious ownership", which safe.directory fixes, not a missing repo.
        why = (top.stderr.strip().splitlines() or ["git rev-parse failed"])[0]
        raise PublishError([f"refusing to publish: git cannot read {repo_root} ({why}); "
                             "publish reads only git-tracked files"])
    if Path(top.stdout.strip()).resolve() != repo_root.resolve():
        raise PublishError([f"refusing to publish: {repo_root} is not the top of a git work tree, "
                             "and publish reads only git-tracked files"])
    r = subprocess.run(["git", "-C", str(repo_root), "ls-files", "-z", "--cached"], capture_output=True, check=True)
    return sorted({os.fsdecode(p) for p in r.stdout.split(b"\0") if p})


def _under(tracked: list[str], prefix: str) -> list[str]:
    return [p for p in tracked if p.startswith(prefix + "/")]


def _allowed(rel: PurePosixPath, exact: set[str], top_globs: list[str], globs: list[str],
             extra: set[str], subdirs: dict[str, list[str]] | None = None, by_path: bool = False) -> bool:
    if any(part.startswith(".") for part in rel.parts):
        return False
    if str(rel) in extra:
        return True
    name = rel.name
    if by_path and subdirs and len(rel.parts) >= 2 and rel.parts[0] in subdirs:
        sub = PurePosixPath(*rel.parts[1:])
        return any(len(PurePosixPath(g).parts) == len(sub.parts) and fnmatch.fnmatchcase(str(sub), g)
                   for g in subdirs[rel.parts[0]])
    if subdirs and len(rel.parts) >= 2 and rel.parts[0] in subdirs:
        return any(fnmatch.fnmatchcase(name, g) for g in subdirs[rel.parts[0]])
    if len(rel.parts) == 1 and (name in exact or any(fnmatch.fnmatchcase(name, g) for g in top_globs)):
        return True
    return any(fnmatch.fnmatchcase(name, g) for g in globs)


def _parser_path(t, problems: list[str]) -> set[str]:
    parser = ((t.raw.get("abstract") or {}).get("parser"))
    if not parser:
        return set()
    norm = posixpath.normpath(parser)
    if posixpath.isabs(norm) or norm == ".." or norm.startswith("../") or norm == ".":
        problems.append(f"{t.cloud}/{t.id}: abstract.parser {parser!r} is outside the template folder")
        return set()
    return {norm}


def _plan(repo_root: Path, tracked: list[str], src_prefix: str, dst_prefix: str,
          allowed, problems: list[str]) -> list[tuple[Path, str]]:
    """Return (source, mirror path) for each tracked file under src_prefix, and record a problem
    for every one that is a symlink, not a regular file, denied, or off the allowlist."""
    plan: list[tuple[Path, str]] = []
    for rel_repo in _under(tracked, src_prefix):
        src = repo_root / rel_repo
        rel = PurePosixPath(rel_repo).relative_to(src_prefix)
        if src.is_symlink():
            problems.append(f"refusing to publish symlink {rel_repo}")
        elif src.is_dir():
            problems.append(f"refusing to publish {rel_repo}: a nested repository or submodule, not a file")
        elif not src.is_file():
            problems.append(f"refusing to publish {rel_repo}: tracked but missing from the working tree")
        elif any(_denied(part) for part in PurePosixPath(rel_repo).parts):
            problems.append(f"refusing to publish {rel_repo}")
        elif not allowed(rel):
            problems.append(f"refusing to publish {rel_repo}: not on the publish allowlist")
        else:
            plan.append((src, f"{dst_prefix}/{rel}"))
    return plan


def _root_readme(templates, repo_root: Path) -> str:
    out = ["# Abstract cloud templates", "",
           "Deployment templates for sending AWS, Azure and Google Cloud logs to Abstract Security.", ""]
    for cloud in ("azure", "aws", "gcp"):
        group = sorted((t for t in templates if t.cloud == cloud), key=lambda t: (t.role, t.id))
        if not group:
            continue
        out += [f"## {dict(azure='Azure', aws='AWS', gcp='Google Cloud')[cloud]}", ""]
        if (repo_root / "docs" / "public" / cloud / "GUIDE.md").is_file():
            out += [f"**Start here: [the setup guide](docs/{cloud}/GUIDE.md).** A few questions lead to one plan, "
                    "in order, from checking what you have to cleaning it up.", ""]
        if (repo_root / "docs" / "public" / cloud / "STEP-BY-STEP.md").is_file():
            out += [f"Every step, written for the console, the command line and Infrastructure Manager, with the roles each "
                    f"needs and how to grant them: [step by step](docs/{cloud}/STEP-BY-STEP.md).", ""]
        out += ["| Template | Role | Summary |", "|---|---|---|"]
        out += [f"| [{t.title}]({links.repo_path(t)}/README.md) | {t.role} | {t.raw['summary']} |" for t in group]
        out.append("")
    return "\n".join(out)


def build_mirror(repo_root: Path, out: Path) -> list[str]:
    """Build the mirror at out and return the published files (the MARKER is not listed).
    Every check runs before out is touched; a refused build deletes and copies nothing."""
    _check_out_is_safe(repo_root, out)
    templates = load_all(repo_root / "templates")
    tracked = _tracked(repo_root)
    problems: list[str] = []
    plan: list[tuple[Path, str]] = []
    for t in templates:
        src = PurePosixPath(t.path.resolve().relative_to(repo_root.resolve()).as_posix())
        parser = _parser_path(t, problems)
        exact = TEMPLATE_FILES[t.cloud]
        dotfiles = TEMPLATE_DOTFILES.get(t.cloud, set())
        plan += _plan(repo_root, tracked, str(src), links.repo_path(t),
                      lambda rel, exact=exact, parser=parser, dotfiles=dotfiles:
                      (len(rel.parts) == 1 and rel.name in dotfiles)
                      or _allowed(rel, exact, TEMPLATE_GLOBS, TEMPLATE_GLOBS, parser, SUBDIR_GLOBS),
                      problems)
    for cloud in ("azure", "aws", "gcp"):
        for shared in SHARED_DIRS:
            prefix = f"templates/{cloud}/{shared}"
            globs = SHARED_GLOBS[shared]
            plan += _plan(repo_root, tracked, prefix, prefix,
                          lambda rel, globs=globs: _allowed(rel, set(), globs, globs, set()), problems)
    plan += _plan(repo_root, tracked, "docs/public", "docs",
                  lambda rel: _allowed(rel, set(), DOCS_GLOBS, DOCS_GLOBS, set(), DOCS_SITE_GLOBS, by_path=True), problems)
    for prefix, globs in TOOL_ROOTS.items():
        plan += _plan(repo_root, tracked, prefix, prefix,
                      lambda rel, globs=globs: _allowed(rel, set(), globs, globs, set()), problems)
    tracked_set = set(tracked)
    for name in ROOT_FILES:
        src = repo_root / name
        if name not in tracked_set:
            continue
        if src.is_symlink():
            problems.append(f"refusing to publish symlink {name}")
        elif src.is_file():
            plan.append((src, name))
    if problems:
        raise PublishError(problems)

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / MARKER).write_text("Built by `python -m tools.templates publish`. Safe to delete.\n", encoding="utf-8")
    files: list[str] = []
    for src, dst in plan:
        target = out / dst
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        files.append(dst)
    (out / "README.md").write_text(_root_readme(templates, repo_root), encoding="utf-8")
    files.append("README.md")
    (out / ".gitignore").write_text(PUBLIC_GITIGNORE, encoding="utf-8")
    files.append(".gitignore")
    return sorted(files)


def leak_name_patterns(repo_root: Path) -> str | None:
    """The restricted customer-name list, read from the same source of truth as
    export/build-public.sh: the LEAK_NAME_PATTERNS env var (a |-separated extended-regex
    alternation; the CI secret) wins; otherwise the file named by LEAK_NAMES_FILE, else
    <repo>/export/.public-deny-names (gitignored, never committed), one pattern per line.
    Blank lines are dropped (build-public.sh's `paste -sd'|'` would turn one into an empty
    alternative). None when there is no list; check_mirror then fails closed."""
    env = os.environ.get("LEAK_NAME_PATTERNS", "").strip()
    if env:
        return env
    f = Path(os.environ.get("LEAK_NAMES_FILE") or repo_root / "export" / ".public-deny-names")
    if f.is_file():
        lines = [line.strip() for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
        return "|".join(lines) or None
    return None


_URL = re.compile(r"https://[^\s)\"'<>\\]+")   # a backslash ends a URL: in JSON text a line break after one reads \n
_PRIVATE_KEY = re.compile(r"BEGIN [A-Z ]*PRIVATE KEY")
_SERVICE_ACCOUNT = re.compile(r'"type"\s*:\s*"service_account"')
# From the upstream ci/secrets-scan.sh: a real-shaped Event Hubs / Service Bus key or storage key.
# Placeholders (<your-key>) and ARM expressions ('[listKeys(...)]') never match the base64 run.
_SHARED_ACCESS_KEY = re.compile(r"SharedAccessKey=[A-Za-z0-9+/]{20,}")
_ACCOUNT_KEY = re.compile(r"AccountKey=[A-Za-z0-9+/]{40,}")
_BASE64 = re.compile(r"data:[a-zA-Z/+-]+;base64,[A-Za-z0-9+/=]+")

# The rest of export/build-public.sh's gate (section 4), so the Azure docs and templates that left
# that export for this one keep every class it refused. Like that gate, these run on text files
# only (grep -I) with base64 data: payloads stripped, and the matched value is never echoed.
# tools/ never publishes (apart from TOOL_ROOTS, which the same gate scans), so the account ids
# below never reach the mirror; test_publish keeps
# this list equal to build-public.sh's.
ABSTRACT_ACCOUNT_IDS = ("027053844615", "489287384955", "442767638729", "710271909689", "295850666816")
_TEXT_LEAKS = [
    (re.compile(re.escape("/" + "Users/")), "an absolute local path (/Users/...)"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "an AWS access key id"),
    (re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), "a Slack token"),
    (re.compile(r"Authorization:\s*Bearer\s+[A-Za-z0-9._-]{20,}", re.I), "a bearer token"),
    (re.compile(r"[0-9a-f]{8}-e2a2-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"), "a Notion object id"),
    (re.compile("|".join(ABSTRACT_ACCOUNT_IDS)), "an Abstract AWS account id"),
    (re.compile(r"enrollment token", re.I), "an enrollment token"),
]
MAX_FILE_BYTES = 90 * 1024 * 1024


# Payload files (*.b64) are opaque to a text scan: the discovery template ships its kit and report as base64 of a
# gzipped tar. They are decoded and unpacked (gzip, tar, zip, nested up to PAYLOAD_DEPTH) and every member, and every
# member name, goes through the same gates as a published file. A payload that will not decode or unpack fails closed.
PAYLOAD_SUFFIXES = (".b64",)
PAYLOAD_DEPTH = 4
PAYLOAD_MAX_BYTES = 256 * 1024 * 1024


def _unpack(label: str, data: bytes, depth: int, budget: list[int]) -> tuple[list[tuple[str, bytes]], list[str]]:
    """Leaves of an archive as (label, bytes), recursing through gzip, tar and zip; plus any reason it could not be read."""
    import gzip
    import io
    import tarfile
    import zipfile
    budget[0] -= len(data)
    if budget[0] < 0:
        return [], [f"{label}: payload unpacks to more than {PAYLOAD_MAX_BYTES // (1024 * 1024)} MB; refusing to call it clean"]
    if depth > PAYLOAD_DEPTH:
        return [], [f"{label}: payload nests deeper than {PAYLOAD_DEPTH} archives; refusing to call it clean"]
    try:
        if data[:2] == b"\x1f\x8b":
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as g:
                inner = g.read(PAYLOAD_MAX_BYTES + 1)
            return _unpack(label + "!gunzip", inner, depth + 1, budget)
        if data[:4] == b"PK\x03\x04":
            leaves, problems = [], []
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for info in z.infolist():
                    if info.is_dir():
                        continue
                    leaves.append((f"{label}!{info.filename} (member name)", info.filename.encode()))
                    sub, p = _unpack(f"{label}!{info.filename}", z.read(info), depth + 1, budget)
                    leaves += sub
                    problems += p
            return leaves, problems
        if len(data) >= 262 and data[257:262] == b"ustar":
            leaves, problems = [], []
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as t:
                for m in t.getmembers():
                    leaves.append((f"{label}!{m.name} (member name)", m.name.encode()))
                    if m.isfile():
                        sub, p = _unpack(f"{label}!{m.name}", t.extractfile(m).read(), depth + 1, budget)
                        leaves += sub
                        problems += p
            return leaves, problems
    except (OSError, EOFError, tarfile.TarError, zipfile.BadZipFile) as e:
        return [], [f"{label}: payload does not unpack ({type(e).__name__}); refusing to call it clean"]
    return [(label, data)], []


def _payload_leaves(rel: Path, data: bytes) -> tuple[list[tuple[str, bytes]], list[str]]:
    import base64
    import binascii
    try:
        raw = base64.b64decode(re.sub(rb"\s+", b"", data), validate=True)
    except (binascii.Error, ValueError):
        return [], [f"{rel}: payload is not valid base64; refusing to call it clean"]
    return _unpack(f"{rel}!b64", raw, 1, [PAYLOAD_MAX_BYTES])


def _scan(label, data: bytes, names) -> list[str]:
    """The content gates for one published file or one payload member. Values are never echoed."""
    problems: list[str] = []
    text = data.decode("utf-8", errors="replace")
    if b"\0" not in data:
        scrubbed = _BASE64.sub("<b64>", text)
        problems += [f"{label}: contains {what}" for rx, what in _TEXT_LEAKS if rx.search(scrubbed)]
    if _PRIVATE_KEY.search(text):
        problems.append(f"{label}: contains a private key")
    if _SERVICE_ACCOUNT.search(text):
        problems.append(f"{label}: contains a service account key (\"type\": \"service_account\")")
    if _SHARED_ACCESS_KEY.search(text):
        problems.append(f"{label}: contains a SharedAccessKey literal")
    if _ACCOUNT_KEY.search(text):
        problems.append(f"{label}: contains a storage AccountKey literal")
    # names only in text files (like grep -I), and never inside base64 data: payloads, where
    # random letters coincidentally spell a name. The name itself is never echoed.
    if names is not None and b"\0" not in data and names.search(_BASE64.sub("<b64>", text)):
        problems.append(f"{label}: contains a restricted customer name")
    return problems


def _pdf_text(path: Path) -> tuple[str, str | None]:
    """(text, None) read page by page with pypdf, or ("", why) when the text cannot be read, which fails closed."""
    try:
        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages), None
    except Exception as e:  # a corrupt, encrypted or unsupported PDF must never pass as clean
        return "", f"pypdf could not read this PDF ({type(e).__name__})"


_PDF_STREAM = re.compile(rb"stream\r?\n(.*?)\r?\n?endstream", re.S)
_PDF_URI_LITERAL = re.compile(rb"/URI\s*\(((?:\\.|[^\\)])*)\)", re.S)
_PDF_URI_HEX = re.compile(rb"/URI\s*<([0-9A-Fa-f\s]*)>")
_LOCAL_HOST = re.compile(r"^[a-z][a-z0-9+.-]*://(?:[^/@]*@)?(localhost|127(?:\.\d{1,3}){3}|0\.0\.0\.0|\[::1?\])(?::\d+)?(?:[/?#]|$)", re.I)


_LOCAL_ANYWHERE = re.compile(r"localhost|127\.0\.0\.1", re.I)


def pdf_link_targets(data: bytes) -> list[str]:
    """Every /URI a PDF's link annotations point at, from its plain objects and from its FlateDecode streams (object
    streams can hold the annotations compressed, out of reach of a byte search)."""
    import zlib

    chunks = [data]
    for m in _PDF_STREAM.finditer(data):
        try:
            chunks.append(zlib.decompressobj().decompress(m.group(1)))
        except zlib.error:
            continue  # not Flate (an image, a font): no annotation lives there
    out: list[str] = []
    for c in chunks:
        for m in _PDF_URI_LITERAL.finditer(c):
            out.append(re.sub(rb"\\(.)", rb"\1", m.group(1)).decode("latin-1"))
        for m in _PDF_URI_HEX.finditer(c):
            try:
                out.append(bytes.fromhex(re.sub(rb"\s+", b"", m.group(1)).decode()).decode("latin-1"))
            except ValueError:
                continue
    return out


def _pdf_link_problems(label, data: bytes) -> list[str]:
    """A PDF printed from a local server keeps that server in its links: a reader clicking one gets nothing, and the
    address says how the file was made. Only the host is named."""
    hosts = set()
    for u in pdf_link_targets(data):
        if m := _LOCAL_HOST.match(u.strip()):
            hosts.add(m.group(1).lower())
        elif m := _LOCAL_ANYWHERE.search(u):  # a local address further in, e.g. a redirect parameter
            hosts.add(m.group(0).lower())
    hosts = sorted(hosts)
    return [f"{label}: a link points at a local address ({h}); print the PDF against the public site" for h in hosts]


def _content_problems(out: Path, name_patterns: str | None) -> list[str]:
    problems: list[str] = []
    names = None
    if not name_patterns:
        problems.append("restricted-name check cannot run: no list (set LEAK_NAME_PATTERNS, or "
                        "export/.public-deny-names locally); refusing to call the mirror clean")
    else:
        try:
            # word-anchored like build-public.sh, but also at the start and end of a line
            names = re.compile(rf"(?<![A-Za-z0-9])(?:{name_patterns})(?![A-Za-z0-9])", re.IGNORECASE)
        except re.error:
            problems.append("restricted-name check cannot run: the list is not a valid regular expression")
    for f in sorted(out.rglob("*")):
        if f.is_symlink() or not f.is_file():
            continue
        rel = f.relative_to(out)
        if f.stat().st_size > MAX_FILE_BYTES:
            problems.append(f"{rel}: file over 90 MB")
            continue
        data = f.read_bytes()
        problems += _scan(rel, data, names)
        if f.suffix.lower() == ".pdf":
            # A PDF holds NUL bytes and compressed text, so the byte scan above cannot see a name or a path in it: read its text.
            text, why = _pdf_text(f)
            problems += [f"{rel}: {why}"] if why else _scan(f"{rel} (text)", text.encode("utf-8"), names)
            problems += _pdf_link_problems(rel, data)
        if f.suffix in PAYLOAD_SUFFIXES:
            leaves, unreadable = _payload_leaves(rel, data)
            problems += unreadable
            for label, member in leaves:
                problems += _scan(label, member, names)
    return problems


_TEMPLATE_URL_KEYS = {"templateurl"}


def _template_url_problems(rel: Path, text: str, suffix: str) -> list[str]:
    """A nested stack's TemplateURL must be an S3 https URL: CloudFormation refuses any other
    host, so a GitHub raw URL publishes a template that cannot deploy. Read structurally (YAML
    or JSON, CFN short-form tags included) so a URL on the line after its key is still seen."""
    from . import cfn_specialize
    try:
        doc = json.loads(text) if suffix == ".json" else cfn_specialize.load(text)
    except (ValueError, yaml.YAMLError):
        return []
    found: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(k, str) and k.lower() in _TEMPLATE_URL_KEYS and "raw.githubusercontent.com" in json.dumps(v, default=str):
                    found.append(f"{rel}: {k} loads a template from raw.githubusercontent.com, which "
                                 "CloudFormation refuses (a nested stack's TemplateURL must be an S3 https URL)")
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(doc)
    return found


def check_mirror(out: Path, name_patterns: str | None = None, repo: str | None = None) -> list[str]:
    """Every problem in a built mirror: broken or foreign links, and the content gates. With no
    name_patterns the restricted-name gate cannot run, and that is itself a problem (fail closed).
    repo is the public repository the build is for (the onboarding mirror by default). A link into the
    other public home in tools/templates/homes.json is that home's to check, when it is published."""
    repo = repo or links.MIRROR
    _, problems = broken(out)
    problems = [f"broken relative link: {p}" for p in problems]
    problems += _content_problems(out, name_patterns)
    for f in sorted(f for f in out.rglob("*") if f.suffix in (".yaml", ".yml", ".json") and f.is_file() and not f.is_symlink()):
        problems += _template_url_problems(f.relative_to(out), f.read_text(encoding="utf-8", errors="replace"), f.suffix)
    for md in sorted(f for f in out.rglob("*") if f.suffix in LINK_CHECKED and f.is_file() and not f.is_symlink()):
        for url in _URL.findall(md.read_text(encoding="utf-8", errors="replace")):
            rel = md.relative_to(out)
            url = re.split(r"&(?:quot|#x27|#39|lt|gt);", url)[0]   # an HTML page escapes the quote that ends a URL
            url = url.rstrip(".,;:\\")
            try:
                u = urlparse(url)
            except ValueError:
                # not a URL but a pattern or expression that starts like one (a form's validation
                # regex `https://[A-Za-z0-9.-]+/secrets/...`); never one of ours, unless it says so
                if re.match(r"https://(?:raw\.githubusercontent\.com|github\.com)/", url, re.I):
                    problems.append(f"{rel}: unreadable GitHub link: {url}")
                continue
            gh = _github_target(u)
            if gh is not None:
                problems += [f"{rel}: {p}" for p in _github_link_problems(out, url, *gh, mirror=repo)]
                continue
            if u.netloc == "shell.cloud.google.com":
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                if q.get("cloudshell_git_repo") != f"https://github.com/{links.MIRROR}":
                    problems.append(f"{rel}: Cloud Shell link clones {q.get('cloudshell_git_repo')}")
                if q.get("cloudshell_git_branch") != links.BRANCH:
                    problems.append(f"{rel}: Cloud Shell link has no cloudshell_git_branch={links.BRANCH}")
                ws = q.get("cloudshell_workspace", "")
                if not (out / ws / q.get("cloudshell_tutorial", "TUTORIAL.md")).is_file():
                    problems.append(f"{rel}: Cloud Shell link opens {ws}, which has no tutorial in the mirror")
            elif u.netloc == "portal.azure.com":
                for raw in re.findall(r"https%3A%2F%2Fraw\.githubusercontent\.com[^/]+", url):
                    target = unquote(raw)
                    prefix = f"https://raw.githubusercontent.com/{repo}/{links.BRANCH}/"
                    if _sibling_home(target, repo):
                        continue
                    if not target.startswith(prefix):
                        problems.append(f"{rel}: Deploy to Azure link loads {target}")
                    elif not (out / target[len(prefix):]).is_file():
                        problems.append(f"{rel}: Deploy to Azure link loads {target}, which is not in the mirror")
    return problems


# Every published text file is scanned for links, not only *.md: portal forms (JSON) once loaded
# their badge from, and linked a doc in, another repository, and passed.
LINK_CHECKED = {".md", ".json", ".yml", ".yaml", ".bicep", ".sh", ".kql", ".tf", ".html"}


def _github_target(u) -> tuple[str, str, list[str]] | None:
    """(kind, owner/repo, rest of the path) for a github.com or raw.githubusercontent.com URL."""
    if u.netloc not in ("github.com", "raw.githubusercontent.com"):
        return None
    parts = [p for p in u.path.split("/") if p]
    if len(parts) < 2:
        return None
    return ("raw" if u.netloc == "raw.githubusercontent.com" else "web", f"{parts[0]}/{parts[1]}", parts[2:])


def _sibling_home(url: str, repo: str) -> bool:
    """True for a raw or web URL, on BRANCH, into the OTHER public home named in homes.json."""
    for other in homes.known_repos() - {repo.lower()}:
        for host in ("https://raw.githubusercontent.com/", "https://github.com/"):
            if url.lower().startswith(f"{host}{other}/") or url.lower() == f"{host}{other}":
                return True
    return False


def _github_link_problems(out: Path, url: str, kind: str, repo: str, rest: list[str], mirror: str | None = None) -> list[str]:
    """A link into one of our repositories must be the mirror (compared by owner/repo, ignoring
    case, so a `-archive` sibling or a lowercased owner is still caught); a mirror link to a file
    must be on BRANCH and name something the mirror contains. Other owners are external links.
    A link into the other public home in homes.json (exact owner/repo) is left to that home's own check."""
    mirror = mirror or links.MIRROR
    owner = mirror.split("/")[0]
    if repo.split("/")[0].lower() != owner.lower():
        return []
    if repo.lower() in homes.known_repos() - {mirror.lower()}:
        branch = rest[1] if kind == "web" and len(rest) >= 2 and rest[0] in ("blob", "tree") else (rest[0] if kind == "raw" and rest else links.BRANCH)
        return [] if branch == links.BRANCH else [f"link into {repo} is not on {links.BRANCH}: {url}"]
    if repo.lower() != mirror.lower():
        return [f"{'raw link' if kind == 'raw' else 'link'} into another repository: {url}"]
    if kind == "raw":
        branch, path, want = (rest[0] if rest else ""), rest[1:], "file"
    elif len(rest) >= 2 and rest[0] in ("blob", "tree"):
        branch, path, want = rest[1], rest[2:], "file" if rest[0] == "blob" else "dir"
    else:
        return []                                  # the repository itself (clone URL, home page)
    if branch != links.BRANCH:
        return [f"mirror link {url} is not on {links.BRANCH}"]
    target = out.joinpath(*[unquote(p) for p in path])
    if not (target.is_file() if want == "file" else target.is_dir()):
        return [f"mirror link {url} names {'/'.join(path)}, which is not in the mirror"]
    return []
