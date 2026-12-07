"""Where each published file lives in public, from homes.json: the onboarding repository or the destinations repository.

Every public URL a generator writes comes from here, so moving a kit to another repository is a change to homes.json
and a rebuild. The raw host and the repository path are two parts: raw_file() builds a URL for a FILE only, and
raw_folder_parts() hands a folder back as (host, path), never one string, because the publish gate refuses a bare raw
folder URL (a raw folder cannot be fetched).
"""
from __future__ import annotations

import fnmatch
import json
from pathlib import Path, PurePosixPath

CONFIG = json.loads((Path(__file__).parent / "homes.json").read_text(encoding="utf-8"))
RAW_HOST = CONFIG["raw_host"]
BRANCH = CONFIG["branch"]
HOMES = CONFIG["homes"]
ONBOARDING = HOMES["onboarding"]["repo"]
DESTINATIONS = HOMES["destinations"]["repo"]
_DEST = HOMES["destinations"]


def repo_of(home: str) -> str:
    return HOMES[home]["repo"]


def home_of_template(template_id: str) -> str:
    return "destinations" if template_id in _DEST["templates"] else "onboarding"


def template_folder(cloud: str, template_id: str) -> str:
    """The template's folder in its public repository."""
    if home_of_template(template_id) == "destinations":
        return f"{_DEST['templates'][template_id]}/{template_id}"
    return f"templates/{cloud}/{template_id}"


def _module_published(rel_in_modules: str) -> bool:
    """A glob ending in /** takes everything under that folder; any other glob matches a top-level file name."""
    for g in _DEST["shared_modules"]:
        if g.endswith("/**"):
            if rel_in_modules.startswith(g[:-2]):
                return True
        elif "/" not in rel_in_modules and fnmatch.fnmatchcase(rel_in_modules, g):
            return True
    return False


def destination_path(source_rel: str) -> str | None:
    """Where a source file (repo-relative, posix) is published in the destinations repository, or None when it is not."""
    p = PurePosixPath(source_rel).as_posix()
    if p.startswith("templates/"):
        parts = p.split("/")
        if len(parts) >= 3 and parts[2] in _DEST["templates"]:
            return f"{_DEST['templates'][parts[2]]}/{'/'.join(parts[2:])}"
    for src, dst in {**_DEST["shared"], **_DEST["guides"], **_DEST["docs"], **_DEST["brand"]}.items():
        if p == src:
            return dst
        if p.startswith(src + "/"):
            rest = p[len(src) + 1:]
            if src == "templates/azure/_modules" and not _module_published(rest):
                return None
            return f"{dst}/{rest}"
    return None


def public_path(source_rel: str) -> tuple[str, str]:
    """(home, path in that home's repository) for a source file: the destinations repository when homes.json maps it,
    otherwise the onboarding repository, where templates/ keeps its path and docs/public/ publishes as docs/."""
    d = destination_path(source_rel)
    if d is not None:
        return "destinations", d
    p = PurePosixPath(source_rel).as_posix()
    if p.startswith("docs/public/"):
        return "onboarding", "docs/" + p[len("docs/public/"):]
    return "onboarding", p


def raw_file(source_rel: str) -> str:
    """The public raw URL of one FILE, by its path in this repository."""
    home, path = public_path(source_rel)
    return f"{RAW_HOST}/{repo_of(home)}/{BRANCH}/{path}"


def raw_folder_parts(source_rel_folder: str) -> tuple[str, str]:
    """(host, '/owner/repo/branch/path/') for a FOLDER: two parts, joined only by the code that appends a file name."""
    home, path = public_path(source_rel_folder.rstrip("/"))
    return RAW_HOST, f"/{repo_of(home)}/{BRANCH}/{path}/"


def repo_url(home: str) -> str:
    return f"https://github.com/{repo_of(home)}"


def tree_url(source_rel_folder: str) -> str:
    home, path = public_path(source_rel_folder.rstrip("/"))
    return f"{repo_url(home)}/tree/{BRANCH}/{path}"


def blob_url(source_rel: str) -> str:
    home, path = public_path(source_rel)
    return f"{repo_url(home)}/blob/{BRANCH}/{path}"


def site_url(home: str) -> str:
    owner, repo = repo_of(home).split("/")
    return f"https://{owner.lower()}{CONFIG['pages_host_suffix']}/{repo}/"


def guide_site(folder: str) -> str:
    """The GitHub Pages address of a guide built under docs/public/<folder>/."""
    if folder in _DEST["site_pages"]:
        return site_url("destinations") + _DEST["site_pages"][folder]
    return site_url("onboarding") + folder + "/"


def known_repos() -> set[str]:
    return {h["repo"].lower() for h in HOMES.values()}


def hosted_logo_pattern(group: str | None = None) -> str:
    """A regular expression for the official lockup published in any template folder of either public home (the one
    GitHub URL a deployable file may carry). With group, the template folder is captured under that name."""
    import re as _re
    prefixes = {f"{ONBOARDING}/{BRANCH}/templates/azure"} | {f"{DESTINATIONS}/{BRANCH}/{p}" for p in set(_DEST["templates"].values())}
    alt = "|".join(sorted(_re.escape(p) for p in prefixes))
    folder = f"(?P<{group}>[a-z0-9-]+)" if group else "[a-z0-9-]+"
    return _re.escape(RAW_HOST) + f"/(?:{alt})/{folder}/abstract-logo-(?:white|black)\\.svg"


def any_home_raw_pattern() -> str:
    """A regular expression for a raw URL into either public home."""
    import re as _re
    return _re.escape(RAW_HOST) + "/(?:" + "|".join(sorted(_re.escape(h["repo"]) for h in HOMES.values())) + ")/"
