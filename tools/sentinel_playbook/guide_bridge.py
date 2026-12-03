"""Carry the Sentinel customer guide's steps into the playbook through a committed snapshot.

refresh(guide_dir) imports the guide's build.py by path, calls its part functions with PUBLIC=1 (plain download links), and
writes guide_parts.json plus the screenshots, diagrams and download files those parts reference next to this module.
guide_parts() reads that JSON only, so CI and every test never touch the guide's folder. Run it with
`python -m tools.sentinel_playbook.build --refresh-guide` (GUIDE_DIR names the guide folder)."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import sys
from pathlib import Path

from .views import PAGE_SHOTS, SHOT_NAMES

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DEFAULT_GUIDE_DIR = Path.home() / "Documents/GitHub/abstract-customer-os/report-output/sentinel-destination-2026-11-07/guide"
SNAPSHOT = "guide_parts.json"
PARTS = ["foundation", "okta", "firewalls", "syslog", "cloudtrail", "crowdstrike", "asim", "findings", "lake", "content"]

# The guide's tab ids -> the playbook's ids. Section ids inside the Sources view keep the guide's names (okta, findings...).
HREF_MAP = {"foundation": "build", "verify": "prove", "fix": "prove", "start": "start"}
# Link text naming a guide tab -> the playbook tab it now points at.
LINK_TEXT = {"Foundation": "Build", "Abstract solution": "Content", "Verify": "Prove"}


def _load_guide(guide_dir: Path):
    """Import the guide's build.py by path. PUBLIC must be set first: the guide reads it at import time."""
    os.environ["PUBLIC"] = "1"
    os.environ["TEMPLATES_REPO"] = str(REPO)
    os.environ.pop("DRAFT", None)
    spec = importlib.util.spec_from_file_location("sentinel_guide_build", guide_dir / "build.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sentinel_guide_build"] = mod
    spec.loader.exec_module(mod)
    return mod


# Assets the views own, not the guide: a refresh copies the guide's set and must not delete these (they are in no guide part).
VIEW_SHOTS = frozenset(f"{n}.webp" for n in SHOT_NAMES + PAGE_SHOTS)
# The push connector form is written by tools/sentinel_wizards/forms.py, not by the guide: a refresh must keep it. The guided
# installer is a copy of the solution's scripts/Install-AbstractSentinel.ps1 (tools/templates/tests/test_sentinel_guide.py).
VIEW_FILES = frozenset({"connect-abstract.sh", "abstract-sentinel-push-connector.json", "abstract-sentinel-push-connector.form.json",
                        "Install-AbstractSentinel.ps1"})


def _copy_set(names: set[str], src_dirs: list[Path], dest: Path, keep: frozenset[str] = frozenset()) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for old in dest.iterdir():
        if old.name not in names and old.name not in keep:
            old.unlink()
    for n in sorted(names):
        src = next((d / n for d in src_dirs if (d / n).is_file()), None)
        if src is None:
            raise FileNotFoundError(f"{n} is not in {[str(d) for d in src_dirs]}")
        shutil.copyfile(src, dest / n)


# The solution no longer deploys Discovery: the guide's sentences about it are cut from the snapshot (exact text, so a
# changed guide fails the cut instead of carrying Discovery back in).
DISCOVERY_CUTS = {
    "foundation": [('<tr><th scope=row>Sentinel Discovery run (optional)</th><td>See the <a href="#discovery">Discovery report</a> tab</td></tr>', "")],
    "content": [(" Cost &amp; volume), Sentinel Discovery</td>", " Cost &amp; volume)</td>"),
                (", the workbook's Overview counts your events, and the Sentinel Discovery workbook lists your tables.</p>",
                 ", and the workbook's Overview counts your events.</p>")],
}


def _cut_discovery(name: str, body: str) -> str:
    for old, new in DISCOVERY_CUTS.get(name, []):
        if old not in body:
            raise SystemExit(f"guide part {name}: the Discovery text to cut has changed: {old[:60]}")
        body = body.replace(old, new)
    return body


def refresh(guide_dir: Path | str = DEFAULT_GUIDE_DIR, dest: Path | str = HERE) -> dict:
    guide_dir, dest = Path(guide_dir), Path(dest)
    g = _load_guide(guide_dir)
    parts = {}
    for name in PARTS:
        p = getattr(g, name)()
        parts[name] = {k: p[k] for k in ("id", "tab", "title", "lede", "body", "toc")}
        parts[name]["toc"] = [list(t) for t in parts[name]["toc"]]
        parts[name]["body"] = _cut_discovery(name, parts[name]["body"])
    if g.MISSING:
        raise SystemExit(f"the guide is missing screenshots: {sorted(set(g.MISSING))}")
    blob = "".join(p["body"] for p in parts.values())
    shots = {Path(r).name for r in re.findall(r'(?:src|data-src)="shots/([^"]+)"', blob)}
    diagrams = {Path(r).name for r in re.findall(r'(?:src|data-src)="diagrams/([^"]+)"', blob)}
    files = {Path(r).name for r in re.findall(r'href="files/([^"]+)"', blob)}
    dest.mkdir(parents=True, exist_ok=True)
    _copy_set(shots, [guide_dir / "dist/shots", guide_dir / "dist-public/shots"], dest / "shots", VIEW_SHOTS)
    _copy_set(diagrams, [guide_dir / "dist/diagrams", guide_dir / "dist-public/diagrams"], dest / "diagrams")
    _copy_set(files, [guide_dir / "dist-public/files"], dest / "files", VIEW_FILES)
    (dest / SNAPSHOT).write_text(json.dumps(parts, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return parts


def _rename_foundation(html: str) -> str:
    """The playbook has no Foundation tab: its steps are the Build view. Visible prose only; ids such as foundation-s1 stay."""
    html = html.replace('<p class="kicker">Foundation</p>', '<p class="kicker">Build</p>')
    html = html.replace("what Foundation installed", "what the Build deployment installed")
    return re.sub(r"\bFoundation (step|deployment)\b", r"Build \1", html)


def _relink(html: str) -> str:
    """Point the guide's #tab links at the playbook's ids and rename the tabs they name."""
    html = re.sub(r'href="#([a-z0-9-]+)"', lambda m: f'href="#{HREF_MAP.get(m.group(1), m.group(1))}"', html)
    for old, new in LINK_TEXT.items():
        html = html.replace(f">{old}</a>", f">{new}</a>")
    return _rename_foundation(html)


HEAD_RE = re.compile(r'(<section class="part" id="[a-z-]+">)<p class="kicker">[^<]*</p><h3>[^<]*</h3>')


def without_part_title(html: str) -> str:
    """Drop a part's own kicker and h3 (first part only) when the view already shows the same title above it."""
    return HEAD_RE.sub(r"\1", html, count=1)


# Internal names the visible text must not carry. The snapshot names one automation rule by an internal product name.
INTERNAL_RENAMES = {"<i>Run ASTRO Verdict</i>": "the <i>Verdict</i> rule", "Run ASTRO Verdict": "the Verdict rule"}


def _public_names(html: str) -> str:
    for old, new in INTERNAL_RENAMES.items():
        html = html.replace(old, new)
    return html


def guide_parts() -> dict[str, dict]:
    raw = json.loads((HERE / SNAPSHOT).read_text(encoding="utf-8"))
    return {k: {**p, "lede": _rename_foundation(p["lede"]), "body": _public_names(_relink(p["body"])), "toc": [tuple(t) for t in p["toc"]]} for k, p in raw.items()}

