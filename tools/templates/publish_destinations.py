"""Build the destinations repository's published content (IamABS3C/absec-destinations) from this repository, then gate it.

    python -m tools.templates.publish_destinations --out DIR            # build into DIR (a fresh or marked folder)
    python -m tools.templates.publish_destinations --check-tree TREE    # run every gate over a whole checkout

What is published, and where, is tools/templates/homes.json. The same three layers as the onboarding mirror decide what can
leave (publish.py): git-tracked files only, each on the onboarding publish allowlist for its kind, then the content gates
(check_mirror: secrets, keys, local paths, restricted customer names, links, Deploy to Azure targets). This module adds:

- a refusal of any lab capture folder (capture-*/, and anything under a work/ folder), by path, before a file is copied;
- an internal-host gate (QA and lab hosts, tailnet names, localhost in a published link);
- a tenant gate: an Azure tenant or subscription GUID written as a value, and any Abstract vendor account id on the
  local list (LEAK_TENANT_IDS, or the file named by LEAK_TENANTS_FILE, else <repo>/export/.public-deny-tenants;
  gitignored, never committed);
- extra restricted names from LEAK_EXTRA_NAMES_FILE, joined to the onboarding list.

The build writes only destinations/** and shared/brand/** (the paths homes.json names). The repository's frame (README,
site/, .github/, shared/site-kit/, LICENSE, SECURITY.md, CHANGELOG.md) is kept in that repository and reviewed there;
scripts/publish-destinations.sh replaces only the built paths and then gates the WHOLE tree with --check-tree.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import posixpath
import re
import shutil
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from . import homes, links, publish
from .model import load_all

REPO = Path(__file__).resolve().parents[2]
MARKER = ".abstract-destinations-build"
BUILT_ROOTS = ("destinations", "shared/brand")
CAPTURE_DENY = ["capture-*", "work", "*.har", "*.trace", "screenshots-raw"]

VENDORS = {
    "destinations/microsoft-sentinel": {"name": "Microsoft Sentinel", "slug": "microsoft-sentinel"},
    "destinations/azure-event-hubs": {"name": "Azure Event Hubs", "slug": "azure-event-hubs"},
}

_GUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
# A GUID written as the VALUE of a tenant or subscription: a real directory or subscription id in a published file.
_TENANT_VALUE = re.compile(r"(?i)(?:tenant[_-]?id|subscription[_-]?id|--tenant|--subscription|/subscriptions/|/tenants/)"
                           r"[\"'\s:=/]{0,4}(" + _GUID + ")")
_PLACEHOLDER_GUIDS = re.compile(r"^(?:0{8}-0{4}-0{4}-0{4}-0{12}|1{8}-1{4}-1{4}-1{4}-1{12}|x{8}-x{4}-x{4}-x{4}-x{12})$", re.I)
# Hosts that never belong in a published file: the QA and lab environments, a tailnet, and loopback in a link.
_INTERNAL_HOSTS = [
    (re.compile(r"(?i)\b[a-z0-9.-]*abstractsecurity\.dev\b"), "an Abstract QA/dev host (abstractsecurity.dev)"),
    (re.compile(r"(?i)\bqa1\.[a-z0-9.-]+"), "a qa1 host"),
    (re.compile(r"(?i)\b[a-z0-9-]+\.[a-z0-9-]+\.ts\.net\b"), "a tailnet host (*.ts.net)"),
    (re.compile(r"(?i)https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0)(?::\d+)?/"), "a link to a local server"),
]
_TEXT_SUFFIXES = {".md", ".json", ".yml", ".yaml", ".bicep", ".sh", ".ps1", ".psm1", ".psd1", ".kql", ".tf", ".html", ".py",
                  ".txt", ".js", ".mjs", ".ts", ".astro", ".css", ".svg", ".hcl", ".drawio", ".mdx", ".toml"}


class DestinationsError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


def _capture_denied(rel_repo: str) -> bool:
    return any(fnmatch.fnmatch(part.lower(), p) for part in PurePosixPath(rel_repo).parts for p in CAPTURE_DENY)


def _plan(tracked, src_prefix: str, dst_prefix: str, allowed, problems, single: bool = False):
    if single:
        items = [src_prefix] if src_prefix in tracked else []
        if not items:
            problems.append(f"{src_prefix}: named in homes.json but not tracked")
        plan = []
        for rel_repo in items:
            if _capture_denied(rel_repo):
                problems.append(f"refusing to publish {rel_repo}: a lab capture path")
            else:
                plan.append((REPO_ROOT[0] / rel_repo, dst_prefix))
        return plan
    capt = [p for p in publish._under(tracked, src_prefix) if _capture_denied(p)]
    problems += [f"refusing to publish {p}: a lab capture path" for p in capt]
    keep = [p for p in tracked if p not in capt]
    return publish._plan(REPO_ROOT[0], keep, src_prefix, dst_prefix, allowed, problems)


REPO_ROOT = [REPO]


def plan_files(repo_root: Path) -> tuple[list[tuple[Path, str]], list]:
    REPO_ROOT[0] = repo_root
    tracked = publish._tracked(repo_root)
    problems: list[str] = []
    plan: list[tuple[Path, str]] = []
    dest = homes.HOMES["destinations"]
    templates = [t for t in load_all(repo_root / "templates") if homes.home_of_template(t.id) == "destinations"]
    missing = set(dest["templates"]) - {t.id for t in templates}
    problems += [f"homes.json names template {m}, which templates/ does not have" for m in sorted(missing)]
    for t in templates:
        src = t.path.resolve().relative_to(repo_root.resolve()).as_posix()
        exact = publish.TEMPLATE_FILES[t.cloud]
        parser = publish._parser_path(t, problems)
        plan += _plan(tracked, src, homes.template_folder(t.cloud, t.id),
                      lambda rel, exact=exact, parser=parser: publish._allowed(rel, exact, publish.TEMPLATE_GLOBS,
                                                                               publish.TEMPLATE_GLOBS, parser,
                                                                               publish.SUBDIR_GLOBS), problems)
    for src, dst in dest["shared"].items():
        kind = src.split("/")[2]                          # templates/azure/<_pieces|_modules>[/...]
        globs = publish.SHARED_GLOBS[kind]
        allowed = lambda rel, globs=globs: publish._allowed(rel, set(), globs, globs, set())  # noqa: E731
        # _modules is shared with the onboarding templates: only the files homes.json names for destinations go.
        subset = [p for p in tracked if not (kind == "_modules" and p.startswith(src + "/")
                                             and not homes._module_published(p[len(src) + 1:]))]
        plan += _plan(subset, src, dst, allowed, problems)
    for src, dst in dest["guides"].items():
        folder = src.rsplit("/", 1)[1]
        site = {folder: publish.DOCS_SITE_GLOBS[folder]}
        plan += _plan(tracked, src, dst,
                      lambda rel, site=site, folder=folder: publish._allowed(PurePosixPath(folder) / rel, set(), [], [],
                                                                            set(), site, by_path=True), problems)
    for src, dst in dest["docs"].items():
        plan += _plan(tracked, src, dst, None, problems, single=True)
    for src, dst in dest["brand"].items():
        plan += _plan(tracked, src, dst, lambda rel: publish._allowed(rel, set(), publish.DOCS_GLOBS, publish.DOCS_GLOBS, set()),
                      problems)
    return plan, templates, problems


_MD_LINK = re.compile(r"(\]\()([^)\s#]+)(#[^)\s]*)?(\))")


def relink(src_rel: str, dst_rel: str, text: str) -> str:
    """Re-point the relative links of a Markdown file published from src_rel to dst_rel."""
    def fix(m):
        link = m.group(2)
        if re.match(r"^[a-z][a-z0-9+.-]*:", link, re.I):
            return m.group(0)
        # The guide's links are written for where the onboarding mirror publishes it (docs/public/x -> docs/x), and a
        # link into templates/ there is a repository path here too.
        mirror_dir = posixpath.dirname("docs/" + src_rel[len("docs/public/"):] if src_rel.startswith("docs/public/") else src_rel)
        target = posixpath.normpath(posixpath.join(mirror_dir, link))
        if target.startswith("docs/"):
            target = "docs/public/" + target[len("docs/"):]
        home, path = homes.public_path(target)
        if home == "destinations":
            new = posixpath.relpath(path, posixpath.dirname(dst_rel))
        else:
            kind = "tree" if not posixpath.splitext(path)[1] else "blob"
            new = f"{homes.repo_url(home)}/{kind}/{homes.BRANCH}/{path}"
        return m.group(1) + new + (m.group(3) or "") + m.group(4)
    return _MD_LINK.sub(fix, text)


def _vendor_of(folder: str) -> str:
    for prefix in VENDORS:
        if folder.startswith(prefix + "/"):
            return prefix
    raise ValueError(f"{folder} is under no known destination")


def _choices(repo_root: Path) -> dict[str, tuple[str, str]]:
    """The preset menu choices, from the form builder (tools/sentinel-solution/form/build_forms.py CHOICES): id -> (label, text)."""
    import importlib.util
    path = repo_root / "tools" / "sentinel-solution" / "form" / "build_forms.py"
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location("build_forms_for_destinations", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return {v: (label, text) for v, label, text in mod.CHOICES}


def _presets(t, choices: dict[str, tuple[str, str]]) -> list[dict]:
    """The Sentinel solution's preset forms (forms/createUiDefinition.<id>.json), each with its own Deploy to Azure link,
    labelled with the menu choice it stands for, so a button names what it deploys."""
    out = []
    forms = t.path / "forms"
    if not forms.is_dir():
        return out
    order = list(choices)
    for f in sorted(forms.glob("createUiDefinition.*.json"),
                    key=lambda f: order.index(f.name[19:-5]) if f.name[19:-5] in order else 99):
        pid = f.name[len("createUiDefinition."):-len(".json")]
        if pid not in choices:
            raise DestinationsError([f"{t.id}: forms/{f.name} has no menu choice {pid!r} in build_forms.CHOICES"])
        label, text = choices[pid]
        url = ("https://portal.azure.com/#create/Microsoft.Template/uri/" + quote(links.raw_url(t, "azuredeploy.json"), safe="")
               + "/createUIDefinitionUri/" + quote(links.raw_url(t, f"forms/{f.name}"), safe=""))
        out.append({"id": pid, "label": label, "text": " ".join(text.split()), "deploy_to_azure": url})
    return out


def catalog(templates, repo_root: Path = REPO) -> dict:
    choices = _choices(repo_root)
    entries = []
    for t in sorted(templates, key=lambda x: x.id):
        folder = homes.template_folder(t.cloud, t.id)
        r = t.raw
        e = {"id": t.id, "title": t.title, "summary": " ".join(str(r.get("summary", "")).split()),
             "vendor": VENDORS[_vendor_of(folder)]["slug"], "role": t.role, "scope": r.get("scope"),
             "formats": list(t.formats), "folder": folder, "for_customers": not r.get("not_for_customers"),
             "links": links.public_links(t), "presets": _presets(t, choices) if not r.get("not_for_customers") else [],
             "site_guide": r.get("site_guide")}
        entries.append(e)
    return {"version": 1, "repo": homes.DESTINATIONS, "branch": homes.BRANCH, "templates": entries}


def _vendor_readme(prefix: str, entries: list[dict], guides: dict) -> str:
    v = VENDORS[prefix]
    out = [f"# {v['name']}", "",
           ("Deployment templates, guides and the guided installer" if prefix.endswith("microsoft-sentinel") else "Deployment templates")
           + f" for sending Abstract Security events to {v['name']}.",
           "Each template folder has its own README with every parameter, permission and output.", "",
           "## Templates", "", "| Template | What it sets up |", "|---|---|"]
    # GitHub shrinks an image in a table cell to the column's narrowest width, so the buttons go below the table.
    buttons = []
    for e in entries:
        rel = e["folder"][len(prefix) + 1:]
        note = "" if e["for_customers"] else " (build input, not deployed on its own)"
        out.append(f"| [{e['title']}]({rel}/README.md){note} | {e['summary']} |")
        if e["for_customers"] and "deploy_to_azure" in e["links"]:
            buttons.append(f'<a href="{e["links"]["deploy_to_azure"]}"><img src="https://aka.ms/deploytoazurebutton" '
                           f'alt="Deploy {e["title"]} to Azure" height="32"></a>&nbsp; **{e["title"]}**<br>')
    out.append("")
    if buttons:
        out += ["## Deploy to Azure", "", *buttons, ""]
    vg = {k: v2 for k, v2 in guides.items() if v2.startswith(prefix + "/")}
    if vg:
        out += ["## Guides", ""]
        for src, dst in sorted(vg.items(), key=lambda kv: kv[1]):
            rel = dst[len(prefix) + 1:]
            name = PurePosixPath(dst).name
            site = homes.guide_site(name) if name in homes.HOMES["destinations"]["site_pages"] else None
            label = {"sentinel-walkthrough": "Setup walkthrough", "sentinel-discovery": "Sentinel Discovery",
                     "sentinel-asim.md": "ASIM routes", "sentinel-destination-assurance.md": "Destination assurance"}.get(name, name)
            out.append(f"- **{label}**: " + (f"[read it on the site]({site}) · " if site else "") + f"[source]({rel})")
        out.append("")
    if prefix.endswith("microsoft-sentinel"):
        out += ["## Guided installer", "",
                "abstract-sentinel, the guided installer, walks through the same choices as the portal forms and runs the deployment for you. "
                "See [installer/README.md](installer/README.md).", ""]
    return "\n".join(out)


def _installer_readme() -> str:
    """How to start abstract-sentinel, the installer (tools/sentinel-solution/cli/build_cli.py), from its published home."""
    cli = "templates/azure/_cli/abstract-sentinel/"
    sh, ps1 = homes.raw_file(cli + "install.sh"), homes.raw_file(cli + "install.ps1")
    folder = homes.public_path(cli.rstrip("/"))[1]
    sol = homes.public_path("templates/azure/azure-destination-sentinel-solution")[1]
    disc = homes.public_path("templates/azure/azure-destination-sentinel-discovery")[1]
    rel = lambda p: os.path.relpath(p, "destinations/microsoft-sentinel/installer")  # noqa: E731
    return "\n".join([
        "# Guided installer", "",
        "abstract-sentinel is one PowerShell 7 tool for the Sentinel solution and Sentinel Discovery: a menu, or one command "
        "per choice. It asks the same questions as the portal forms and deploys the same templates. "
        "Run `abstract-sentinel help` after it starts for every command.", "",
        "## Start it", "",
        "Azure Cloud Shell (Bash) or any shell with the Azure CLI signed in (it installs PowerShell 7 for you when it is missing):",
        "", "```bash", f"curl -sL {sh} | bash", "```", "",
        "PowerShell 7.2 or later:", "", "```powershell", f"irm {ps1} | iex", "```", "",
        f"Files: [{rel(folder)}]({rel(folder)}). The older menu scripts in "
        f"[{rel(sol)}/scripts]({rel(sol)}/scripts) and [{rel(disc)}/scripts]({rel(disc)}/scripts) hand every option over to it.", ""])


def build(repo_root: Path, out: Path) -> list[str]:
    plan, templates, problems = plan_files(repo_root)
    if problems:
        raise DestinationsError(problems)
    if out.exists() and any(out.iterdir()) and not (out / MARKER).is_file():
        raise DestinationsError([f"refusing to use {out}: not empty and not a previous build ({MARKER} missing)"])
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / MARKER).write_text("Built by python -m tools.templates.publish_destinations. Safe to delete.\n", encoding="utf-8")
    files = []
    for src, dst in plan:
        target = out / dst
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        files.append(dst)
    # A Markdown guide that moved keeps working links: each relative link is re-pointed at where its target is published
    # (relative inside this repository, a GitHub URL when the target stays in the onboarding repository).
    for src_rel, dst_rel in homes.HOMES["destinations"]["docs"].items():
        if dst_rel.endswith(".md"):
            target = out / dst_rel
            target.write_text(relink(src_rel, dst_rel, target.read_text(encoding="utf-8")), encoding="utf-8")
    cat = catalog(templates, repo_root)
    (out / "destinations" / "catalog.json").write_text(json.dumps(cat, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    files.append("destinations/catalog.json")
    guides = {**homes.HOMES["destinations"]["guides"], **homes.HOMES["destinations"]["docs"]}
    for prefix in VENDORS:
        entries = [e for e in cat["templates"] if e["folder"].startswith(prefix + "/")]
        (out / prefix).mkdir(parents=True, exist_ok=True)
        (out / prefix / "README.md").write_text(_vendor_readme(prefix, entries, guides), encoding="utf-8")
        files.append(f"{prefix}/README.md")
    inst = out / "destinations/microsoft-sentinel/installer/README.md"
    inst.parent.mkdir(parents=True, exist_ok=True)
    inst.write_text(_installer_readme(), encoding="utf-8")
    files.append(str(inst.relative_to(out)))
    return sorted(files)


def _list_from(env: str, file_env: str, default: Path | None) -> str | None:
    v = os.environ.get(env, "").strip()
    if v:
        return v
    f = Path(os.environ[file_env]) if os.environ.get(file_env) else default
    if f is not None and f.is_file():
        lines = [x.strip() for x in f.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]
        return "|".join(lines) or None
    return None


def extra_problems(tree: Path, tenant_patterns: str | None) -> list[str]:
    """The gates this module adds over a whole tree. Values are never echoed, only the file and the class."""
    problems: list[str] = []
    tenants = re.compile(rf"(?<![A-Za-z0-9])(?:{tenant_patterns})(?![A-Za-z0-9])") if tenant_patterns else None
    if tenants is None:
        problems.append("tenant-id check cannot run: no list (set LEAK_TENANT_IDS or LEAK_TENANTS_FILE); refusing to call it clean")
    for f in sorted(tree.rglob("*")):
        rel = f.relative_to(tree)
        if any(p in (".git", "node_modules", "dist", ".astro") for p in rel.parts) or f.is_symlink() or not f.is_file():
            continue
        if _capture_denied(rel.as_posix()):
            problems.append(f"{rel}: a lab capture path")
            continue
        if f.suffix.lower() not in _TEXT_SUFFIXES and f.name not in ("LICENSE", "CODEOWNERS", ".gitignore"):
            continue
        text = publish._BASE64.sub("<b64>", f.read_text(encoding="utf-8", errors="replace"))
        problems += [f"{rel}: contains {what}" for rx, what in _INTERNAL_HOSTS if rx.search(text)]
        for m in _TENANT_VALUE.finditer(text):
            if not _PLACEHOLDER_GUIDS.match(m.group(1)):
                problems.append(f"{rel}: contains a tenant or subscription id written as a value")
                break
        if tenants is not None and tenants.search(text):
            problems.append(f"{rel}: contains an Abstract tenant id")
    return problems


def check_tree(tree: Path, repo_root: Path = REPO) -> list[str]:
    """Every gate over a whole destinations checkout (built content plus the repository's own frame)."""
    names = publish.leak_name_patterns(repo_root)
    extra = _list_from("LEAK_EXTRA_NAMES", "LEAK_EXTRA_NAMES_FILE", None)
    if names and extra:
        names = names + "|" + extra
    tenants = _list_from("LEAK_TENANT_IDS", "LEAK_TENANTS_FILE", repo_root / "export" / ".public-deny-tenants")
    scan = tree
    tmp = None
    if (tree / ".git").exists() or (tree / "site" / "node_modules").exists():
        # check_mirror walks everything under the folder: hand it a copy without .git and installed packages.
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="absec-dest-check-"))
        scan = tmp / "tree"
        shutil.copytree(tree, scan, ignore=shutil.ignore_patterns(".git", "node_modules", "dist", ".astro"))
    try:
        problems = publish.check_mirror(scan, names, repo=homes.DESTINATIONS)
        problems += extra_problems(scan, tenants)
    finally:
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", type=Path, default=REPO)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--check-tree", type=Path)
    a = ap.parse_args(argv)
    try:
        if a.out:
            files = build(a.repo, a.out)
            print(f"built {len(files)} files into {a.out}")
        if a.check_tree:
            problems = check_tree(a.check_tree, a.repo)
            if problems:
                print("\n".join(f"  {p}" for p in problems), file=sys.stderr)
                print(f"\n  GATE FAILED: {len(problems)} problem(s) in {a.check_tree}", file=sys.stderr)
                return 1
            print(f"gates passed over {a.check_tree}")
    except (DestinationsError, publish.PublishError) as e:
        print("\n".join(f"  {p}" for p in e.problems), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
