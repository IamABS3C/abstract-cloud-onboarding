"""Assemble the one public mirror from templates/, public docs and generated READMEs, then check it."""
from __future__ import annotations

import fnmatch
import re
import shutil
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import links
from .check_links import broken
from .model import load_all

# Patterns a file or directory component must never match in the published mirror, matched
# case-insensitively (CI runs on Linux, where fnmatch is case-sensitive by default, and a
# differently-cased secret file is still a secret). "*.tfstate*" alone covers both a plain
# terraform.tfstate and a dash-suffixed remote-backend backup ("terraform.tfstate-21700000000");
# the narrower "*.tfstate"/"*.tfstate.*" patterns it used to sit beside are redundant and dropped.
# "internal" denies any internal/ folder wherever it appears, not only at the repo root (which
# build_mirror never walks).
DENIED = ["*.tfvars", "*.tfstate*", ".terraform", "internal", "backend.tf",
          "*.pem", "*.key", ".env", ".DS_Store", "__pycache__", "*.pyc"]
ALLOWED = ["*.tfvars.example"]
ROOT_FILES = ["LICENSE", "SECURITY.md"]
SHARED_DIRS = ["_modules", "_snippets"]


class PublishError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


def _denied(name: str) -> bool:
    n = name.lower()
    return (any(fnmatch.fnmatch(n, p.lower()) for p in DENIED)
            and not any(fnmatch.fnmatch(n, p.lower()) for p in ALLOWED))


def _walk(src: Path):
    """Yield every path under src, never descending into a symlinked directory."""
    for p in sorted(src.iterdir()):
        yield p
        if p.is_dir() and not p.is_symlink():
            yield from _walk(p)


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


def _copy_tree(src: Path, dst: Path, rel_base: Path, files: list[str], problems: list[str]) -> None:
    for p in _walk(src):
        rel = p.relative_to(rel_base)
        if p.is_symlink():
            problems.append(f"refusing to publish symlink {rel}")
            continue
        if any(_denied(part) for part in rel.parts):
            if p.is_file() or p.name in (".terraform", "internal"):
                problems.append(f"refusing to publish {rel}")
            continue
        if p.is_file():
            target = dst / p.relative_to(src)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)
            files.append(str(rel))


def _root_readme(templates) -> str:
    out = ["# Abstract cloud templates", "",
           "Deployment templates for sending AWS, Azure and Google Cloud logs to Abstract Security.", ""]
    for cloud in ("azure", "aws", "gcp"):
        group = sorted((t for t in templates if t.cloud == cloud), key=lambda t: (t.role, t.id))
        if not group:
            continue
        out += [f"## {dict(azure='Azure', aws='AWS', gcp='Google Cloud')[cloud]}", "",
                "| Template | Role | Summary |", "|---|---|---|"]
        out += [f"| [{t.title}]({links.repo_path(t)}/README.md) | {t.role} | {t.raw['summary']} |" for t in group]
        out.append("")
    return "\n".join(out)


def build_mirror(repo_root: Path, out: Path) -> list[str]:
    _check_out_is_safe(repo_root, out)
    templates = load_all(repo_root / "templates")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    files: list[str] = []
    problems: list[str] = []
    for t in templates:
        _copy_tree(t.path, out / links.repo_path(t), repo_root, files, problems)
    for cloud in ("azure", "aws", "gcp"):
        for shared in SHARED_DIRS:
            d = repo_root / "templates" / cloud / shared
            if d.is_dir():
                _copy_tree(d, out / "templates" / cloud / shared, repo_root, files, problems)
    if (repo_root / "docs" / "public").is_dir():
        _copy_tree(repo_root / "docs" / "public", out / "docs", repo_root, files, problems)
    for name in ROOT_FILES:
        src = repo_root / name
        if src.is_symlink():
            problems.append(f"refusing to publish symlink {name}")
        elif src.is_file():
            shutil.copy2(src, out / name)
            files.append(name)
    (out / "README.md").write_text(_root_readme(templates), encoding="utf-8")
    files.append("README.md")
    if problems:
        raise PublishError(problems)
    return sorted(files)


_URL = re.compile(r"https://[^\s)\"'<>]+")


def check_mirror(out: Path) -> list[str]:
    _, problems = broken(out)
    problems = [f"broken relative link: {p}" for p in problems]
    for md in sorted(out.rglob("*.md")):
        for url in _URL.findall(md.read_text(encoding="utf-8")):
            rel = md.relative_to(out)
            u = urlparse(url)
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
                    prefix = f"https://raw.githubusercontent.com/{links.MIRROR}/{links.BRANCH}/"
                    if not target.startswith(prefix):
                        problems.append(f"{rel}: Deploy to Azure link loads {target}")
                    elif not (out / target[len(prefix):]).is_file():
                        problems.append(f"{rel}: Deploy to Azure link loads {target}, which is not in the mirror")
            elif u.netloc == "raw.githubusercontent.com" and "/IamABS3C/" in url and links.MIRROR not in url:
                problems.append(f"{rel}: raw link into another repository: {url}")
            elif u.netloc == "github.com" and "/IamABS3C/" in url and links.MIRROR not in url:
                problems.append(f"{rel}: link into another repository: {url}")
    return problems
