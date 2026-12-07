"""Build the onboarding app's data from the same gated mirror the public repo is published from.

  public.json, zips/, diagrams/      -> the web app's static files (no sign-in)
  staff.json                         -> the private bucket, served by the API after sign-in
  templates/aws/<id>/template.yaml   -> the public Launch Stack bucket

Every file is copied out of a mirror that passed check_mirror, so nothing reaches a customer
that the public repository would refuse.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import time
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import unquote

from . import guides, links, publish, steps
from .model import load_all

PUBLIC_FIELDS = ("id", "title", "cloud", "role", "scope", "summary", "when_to_use", "when_not_to_use", "cost",
                 "formats", "depends_on", "creates", "never_touches", "permissions", "prerequisites", "outputs",
                 "verify", "abstract")
SHARED = {"azure": "_modules", "aws": "_snippets", "gcp": "_modules"}
_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
_FORM_SPLIT = re.compile(r"/(?:uri|uiFormDefinitionUri|createUIDefinitionUri)/")


class CatalogError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


def _commit(repo_root: Path) -> str:
    r = subprocess.run(["git", "-C", str(repo_root), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() or "uncommitted"


def _zip(mirror: Path, t, dest: Path) -> dict:
    """The template folder plus its cloud's shared folder, laid out as templates/<cloud>/ so a
    ../_modules reference resolves. Fixed timestamps and order: the same input, the same bytes."""
    base = mirror / "templates" / t.cloud
    files = sorted(p for p in (base / t.id).rglob("*") if p.is_file())
    shared = base / SHARED[t.cloud]
    if shared.is_dir():
        files += sorted(p for p in shared.rglob("*") if p.is_file())
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            info = zipfile.ZipInfo(p.relative_to(base).as_posix(), _ZIP_TIME)
            info.external_attr = (0o755 if p.suffix == ".sh" else 0o644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, p.read_bytes())
    data = dest.read_bytes()
    return {"path": f"zips/{t.id}.zip", "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def _title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def names(text: str, template_id: str) -> bool:
    """Whether a note names this template. A bare substring test listed azure-destination-sentinel's
    notes under every azure-destination-sentinel-app-* too, so the id must stand alone: not run into
    another id character on either side. A trailing '.', '/' or backtick still counts as a mention."""
    return re.search(rf"(?<![A-Za-z0-9_-]){re.escape(template_id)}(?![A-Za-z0-9_-])", text) is not None


def _staff(repo_root: Path, templates) -> dict:
    tracked = set(publish._tracked(repo_root))
    notes = []
    for rel in sorted(p for p in tracked if p.startswith("internal/") and p.endswith(".md")):
        text = (repo_root / rel).read_text(encoding="utf-8", errors="replace")
        notes.append({"path": rel, "title": _title(text, Path(rel).stem), "text": text})
    scenarios_file = repo_root / "tools" / "launchpad" / "data" / "scenarios.json"
    scenarios = json.loads(scenarios_file.read_text())["scenarios"] if scenarios_file.is_file() else []
    return {
        "templates": {t.id: {"live_test": t.raw["live_test"], "lint_skip": t.raw.get("lint_skip", []),
                             "notes": [n["path"] for n in notes if names(n["text"], t.id)]} for t in templates},
        "notes": notes,
        "scenarios": scenarios,
    }


def build(repo_root: Path, site_out: Path, data_out: Path, launch_out: Path, mirror: Path) -> dict:
    try:
        publish.build_mirror(repo_root, mirror)
    except publish.PublishError as e:
        raise CatalogError(e.problems) from e
    problems = publish.check_mirror(mirror, publish.leak_name_patterns(repo_root))
    if problems:
        raise CatalogError(problems)
    templates = load_all(repo_root / "templates")
    for d in (site_out, launch_out):
        if d.exists():
            shutil.rmtree(d)
    site_out.mkdir(parents=True)
    launch_out.mkdir(parents=True)
    data_out.mkdir(parents=True, exist_ok=True)
    entries = []
    for t in sorted(templates, key=lambda x: (x.cloud, x.id)):
        e = {k: t.raw[k] for k in PUBLIC_FIELDS if k in t.raw}
        e["parameters"] = [{"name": p.name, "type": p.type, "required": p.required, "description": p.description,
                            "default": p.default, "example": p.example, "find_it": p.find_it, "secret": p.secret}
                           for p in t.parameters]
        e["links"] = links.public_links(t)
        folder = mirror / links.repo_path(t)
        e["diagram"] = None
        if (folder / "diagram.png").is_file():
            e["diagram"] = f"diagrams/{t.id}.png"
            (site_out / "diagrams").mkdir(exist_ok=True)
            shutil.copyfile(folder / "diagram.png", site_out / e["diagram"])
        e["zip"] = _zip(mirror, t, site_out / "zips" / f"{t.id}.zip")
        e["launch_stack_key"] = links.launch_stack_key(t)
        if e["launch_stack_key"]:
            target = launch_out / e["launch_stack_key"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(mirror / e["launch_stack_key"], target)
        entries.append(e)
    # A nesting master (multiple sources) looks for its children at <base>/<id>.yaml, so each child it
    # depends on is also copied flat under the nested prefix its TemplateBaseUrl defaults to.
    by_id = {t.id: t for t in templates}
    for t in templates:
        if links.launch_stack_key(t) and t.raw.get("depends_on"):
            for dep in t.raw["depends_on"]:
                target = launch_out / links.NESTED_PREFIX / f"{dep}.yaml"
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(mirror / links.repo_path(by_id[dep], "template.yaml"), target)
    public = {"version": 1, "source": {"repo": links.MIRROR, "commit": _commit(repo_root)}, "templates": entries}
    (site_out / "public.json").write_text(json.dumps(public, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
    public = json.loads((site_out / "public.json").read_text(encoding="utf-8"))
    (data_out / "staff.json").write_text(json.dumps(_staff(repo_root, templates), indent=1) + "\n", encoding="utf-8")
    # The app's /setup pages read the same guide data as docs/<cloud>/GUIDE.md.
    folder = repo_root / "tools" / "guides"
    # Each step's documentation ids become {title, url}, so the app needs no copy of the reviewed list.
    found = {c: guides.with_doc_links(g) for c, g in (guides.load_all(folder) if folder.is_dir() else {}).items()}
    (site_out / "guides.json").write_text(json.dumps({"version": 1, "guides": found}, indent=1, sort_keys=True) + "\n",
                                          encoding="utf-8")
    # The step-by-step page reads tools/guides/steps/<cloud>.yml, with the roles from permissions.json attached.
    sfolder = folder / "steps"
    walked = {c: steps.with_links(d) for c, d in (steps.load_all(sfolder) if sfolder.is_dir() else {}).items()}
    (site_out / "steps.json").write_text(json.dumps({"version": 1, "guides": walked}, indent=1, sort_keys=True) + "\n",
                                         encoding="utf-8")
    return public


def _targets(e: dict) -> list[str]:
    out = []
    if "deploy_to_azure" in e["links"]:
        out += [unquote(part) for part in _FORM_SPLIT.split(e["links"]["deploy_to_azure"])[1:]]
    if "cloud_shell" in e["links"]:
        out.append(f"https://raw.githubusercontent.com/{links.MIRROR}/{links.BRANCH}/templates/{e['cloud']}/{e['id']}/TUTORIAL.md")
    return out


def _fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=30) as r:  # anonymous, like a customer's browser
        return r.read()


def git_blob_sha(data: bytes) -> str:
    """The id git gives a file's content, which the GitHub tree API reports for every file."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 - git's object id, not security


def _fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:  # anonymous: the mirror is public
        return json.loads(r.read())


def verify_tree(mirror: Path, fetch_json=_fetch_json, sleep=time.sleep, rounds: int = 20, wait: int = 30) -> list[str]:
    """Every file of the public mirror on main, compared by git blob id with the mirror built from this
    commit: what Open in Cloud Shell clones is the whole repository, not only the file a button names.
    Added, removed and changed files are all findings. Retried, since a push takes a moment to land."""
    local = {p.relative_to(mirror).as_posix(): git_blob_sha(p.read_bytes())
             for p in mirror.rglob("*") if p.is_file() and p.name != publish.MARKER}
    url = f"https://api.github.com/repos/{links.MIRROR}/git/trees/{links.BRANCH}?recursive=1"
    problems: list[str] = []
    for i in range(rounds):
        try:
            listing = fetch_json(url)
        except Exception as ex:  # noqa: BLE001 - any failure to fetch is a finding
            problems = [f"{url}: could not be fetched ({ex})"]
        else:
            if listing.get("truncated"):
                return ["the public mirror's file listing came back truncated, so it cannot be compared"]
            remote = {e["path"]: e["sha"] for e in listing.get("tree", []) if e.get("type") == "blob"}
            problems = sorted(
                [f"{p}: differs from the file built from this commit" for p in local.keys() & remote.keys() if local[p] != remote[p]]
                + [f"{p}: missing from the public mirror" for p in local.keys() - remote.keys()]
                + [f"{p}: in the public mirror but not built from this commit" for p in remote.keys() - local.keys()])
        if not problems:
            return []
        if i < rounds - 1:
            sleep(wait)
    return problems


def verify_public(mirror: Path, public: dict, fetch=_fetch, sleep=time.sleep, rounds: int = 20, wait: int = 30) -> list[str]:
    """Every file a public button opens, fetched anonymously, must equal the file built from this
    commit. raw.githubusercontent.com caches for about five minutes, so mismatches are retried."""
    # A destination kit's buttons open the destinations repository, which its own publish verifies (homes.json).
    own = f"https://raw.githubusercontent.com/{links.MIRROR}/{links.BRANCH}/"
    pending = {u: mirror / u.split(f"/{links.BRANCH}/", 1)[1] for e in public["templates"] for u in _targets(e) if u.startswith(own)}
    problems: dict[str, str] = {}
    for i in range(rounds):
        problems = {}
        for url, local in pending.items():
            try:
                got = fetch(url)
            except Exception as ex:  # noqa: BLE001 - any failure to fetch is a finding, named with its URL
                problems[url] = f"{url}: could not be fetched ({ex})"
                continue
            if got != local.read_bytes():
                problems[url] = f"{url}: differs from the file built from this commit"
        if not problems:
            return []
        pending = {u: pending[u] for u in problems}
        if i < rounds - 1:
            sleep(wait)
    return sorted(problems.values())
