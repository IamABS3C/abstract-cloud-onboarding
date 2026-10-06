# Part 2 — Onboarding App on template.yml: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the frozen app (release `fbe01ae`) with one built from `template.yml`. It has public customer pages (no sign-in) and staff pages (Cognito), Deploy, Launch Stack and Download for every template, and a release that proves it end to end.

**Architecture:** A new `python -m tools.templates catalog` command builds the public mirror in a temp folder, then derives four artifacts from it:
- `public.json`, the zips and the diagrams, served as static files by the web app;
- `staff.json`, uploaded to the private bucket and served by the API after sign-in;
- the Launch Stack copies, synced to a new public-read bucket.

The existing Amplify + Cognito + one-Lambda + S3 stack is evolved in place. The presigned `/catalog`, `/files` and `/links` routes and the old `app/catalog` builder are deleted, along with the old `export/build-public.sh` exporter that depends on them.

**Tech Stack:** Python 3.12 (`tools/templates`, pytest); TypeScript (React 19 + Vite + react-router 8 web app, Node 22 Lambda, CDK v2, vitest); pnpm workspace; GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-10-05-part2-onboarding-app-design.md`

**Rulings made while planning (deviations from the spec, with reasons):**
1. **CI does not run the anonymous verify step (step 2) on PRs.** The public mirror reflects `main` at its last publish, so on any PR that changes a template, step 2 would always fail. Step 2 runs in `pnpm release`, where a mismatch correctly means "republish the mirror first". Cost if wrong: a stale mirror is caught at release, not at PR.
2. **The Internal tab is per template, plus a staff Notes page.** Measured on 2026-10-06: none of the 74 files under `internal/` names a new template id, so a per-template-only tab would be empty everywhere. Cost if wrong: one extra staff page.
3. **`export/build-public.sh`, `export/gen_public_readmes.py`, `export/selftest.sh` and `export/public-README.md` are deleted.** The two CI jobs that ran them are re-pointed at `python -m tools.templates publish`. The old exporter calls `app/catalog/build_catalog.py`, which the spec deletes, and it published the archived repos. Cost if wrong: none; the new publisher already has every content gate, and the self-test now plants its canaries against it.
4. **The orphaned bundles DynamoDB table is not deleted by this plan.** It is an AWS deletion, not code, and the new stack never references it. The repo owner deletes it by hand if it still exists. Cost if wrong: one idle table.

## Global Constraints

- Every template on `main` (42 today: Azure 13, AWS 16, GCP 13) gets a public page; never hardcode the count, derive it.
- Customers: no sign-in. Staff: the existing Cognito sign-in (invite only, TOTP MFA). Same Amplify app and URL `main.d3lmkfjwtkmxi3.amplifyapp.com`.
- Public routes never call the API. Nothing from `internal/`, `live_test` or `lint_skip` reaches `public.json`.
- Launch Stack only for templates whose `formats` include `launch-stack`. The bucket holds only those `template.yaml` files under `templates/aws/<id>/`, readable by anyone, listable by no one.
- The catalog refuses to build unless the mirror's content gates pass (`check_mirror` with the restricted-name list; it fails closed without the list).
- Web app stays React + Vite on the existing Parallax tokens, dark only. CSP stays `img-src 'self' data:`, so diagrams are served from the site itself.
- Commits: imperative one-sentence subject, **no `Co-Authored-By` trailer** (the repo owner's rule; every commit on `main` is clean).
- GitHub: `IamABS3C` only. Never push to the `AbstractSecurity` org.
- Never run `terraform apply`, `cdk deploy` or `pnpm release` from an agent. The repo owner runs releases.
- Python: run tests with a venv that has `requirements.txt` installed (system `python3` lacks `python-hcl2`): `python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt`, then `.venv/bin/python -m pytest`.

## Review Focus

1. **Deep links and downloads on Amplify.** A hard refresh on `/templates/<id>` must serve the app shell, and `/catalog/zips/<id>.zip` must serve the zip, not `index.html`. The SPA rewrite regex has no `zip` today. Pinned in Task 5 (stack test) and Task 7 (e2e).
2. **A template with no diagram or no Deploy button.** The page shows "No diagram yet" and only the actions its formats allow (Entra ID tenant scope and Sentinel-by-Graph have no Deploy to Azure). Pinned in Task 2 (`diagram: null`, no `deploy_to_azure`) and Task 1 (the README and the app use one rule).
3. **A signed-out visitor on a staff URL, or a site with no `config.json`.** Staff routes show the sign-in card; public pages still work when config fails to load. Pinned in Task 6 (`needsSignIn` test, App renders public routes without config).
4. **The mirror is behind `main`.** The release must stop before deploying, naming the file that differs, and must tolerate the ~5-minute raw.githubusercontent cache by retrying. Pinned in Task 2 (`verify_public` tests) and Task 7 (release wiring).
5. **A secret leaking through the Launch Stack bucket or the zips.** Only gated mirror files are copied, and the bucket listing must equal the local Launch set. Pinned in Task 2 (sources come only from the gated mirror) and Task 7 (e2e lists the bucket and compares).

---

## File map

| File | Change | Responsibility |
|---|---|---|
| `tools/templates/links.py` | modify | One rule for which public links a template has |
| `tools/templates/generate.py` | modify | README uses `links.azure_button` |
| `tools/templates/catalog.py` | create | Build public/staff/zips/diagrams/launch from the gated mirror; `verify_public` |
| `tools/templates/__main__.py` | modify | `catalog` command |
| `tools/templates/tests/test_links.py`, `test_catalog.py` | create | Tests |
| `app/catalog/`, `export/build-public.sh`, `export/gen_public_readmes.py`, `export/selftest.sh`, `export/public-README.md`, `tools/templates/tests/test_build_public.py` | delete | Superseded |
| `tools/templates/tests/test_publish.py` | modify | Drop the two tests that read `build-public.sh` |
| `.github/workflows/gate.yml`, `.github/workflows/templates.yml` | modify | Catalog step; self-test against the publisher |
| `package.json`, `.gitignore` | modify | `catalog` script; ignore generated catalog |
| `app/api/src/handler.ts`, `rules.ts`, `test/rules.test.ts`, `package.json` | modify | `/health`, `/me`, `/staff` only |
| `app/infra/lib/onboarding-stack.ts` | modify | Launch bucket, rewrite regex, outputs |
| `app/infra/test/stack.test.ts`, `app/infra/package.json` | create/modify | Stack assertions |
| `app/infra/scripts/deploy-web.ts`, `e2e.ts` | modify | Config + new proof |
| `app/web/src/**` | modify | Public + staff app on the new catalog |
| `scripts/release.sh`, `RELEASE_PAUSED`, `app/README.md` | modify/delete | Release on the new pipeline |

---

### Task 1: One rule for public links

**Files:**
- Modify: `tools/templates/links.py`
- Modify: `tools/templates/generate.py` (the `button` block in `_readme`, currently lines ~122-129)
- Test: `tools/templates/tests/test_links.py`

**Interfaces:**
- Produces: `links.azure_button(t: Template) -> str | None`, `links.public_links(t: Template) -> dict[str, str]` (keys `repo`, optional `deploy_to_azure`, optional `cloud_shell`), `links.launch_stack_key(t: Template) -> str | None`.

- [ ] **Step 1: Write the failing test**

```python
# tools/templates/tests/test_links.py
from pathlib import Path

from tools.templates import links
from tools.templates.model import load_all

FIXTURES = Path(__file__).parent / "fixtures" / "templates"


def _by_id():
    return {t.id: t for t in load_all(FIXTURES)}


def test_azure_button_follows_the_readme_rule():
    ts = _by_id()
    hub = ts["azure-source-fixture-hub"]
    assert links.azure_button(hub) == links.deploy_to_azure(hub)
    assert links.azure_button(ts["gcp-source-fixture-topic"]) is None


def test_azure_button_absent_at_tenant_scope_without_a_portal_form():
    t = _by_id()["azure-source-fixture-sub"]
    t.raw["scope"], t.formats = "tenant", ["bicep", "arm", "script"]
    assert links.azure_button(t) is None


def test_public_links_and_launch_stack_key():
    ts = _by_id()
    gcp = links.public_links(ts["gcp-source-fixture-topic"])
    assert gcp["repo"] == f"https://github.com/{links.MIRROR}/tree/main/templates/gcp/gcp-source-fixture-topic"
    assert gcp["cloud_shell"] == links.cloud_shell(ts["gcp-source-fixture-topic"])
    assert "deploy_to_azure" not in gcp
    aws = ts["aws-source-fixture-bucket"]
    assert links.launch_stack_key(aws) is None
    aws.formats = ["cloudformation", "launch-stack", "script"]
    assert links.launch_stack_key(aws) == "templates/aws/aws-source-fixture-bucket/template.yaml"
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `.venv/bin/python -m pytest tools/templates/tests/test_links.py -q`
Expected: FAIL, `AttributeError: module 'tools.templates.links' has no attribute 'azure_button'`.

- [ ] **Step 3: Implement**

Append to `tools/templates/links.py`:

```python
def azure_button(t: Template) -> str | None:
    """Deploy to Azure, when the template has one. A tenant-scope deployment from a plain
    template-URI button is unproven, so at tenant scope it needs a declared portal form."""
    if t.cloud != "azure":
        return None
    if "portal-ui" in t.formats or ("arm" in t.formats and t.raw["scope"] != "tenant"):
        return deploy_to_azure(t)
    return None


def public_links(t: Template) -> dict[str, str]:
    out = {"repo": f"https://github.com/{MIRROR}/tree/{BRANCH}/{repo_path(t)}"}
    if (u := azure_button(t)) is not None:
        out["deploy_to_azure"] = u
    if "cloud-shell" in t.formats:
        out["cloud_shell"] = cloud_shell(t)
    return out


def launch_stack_key(t: Template) -> str | None:
    """The object key a Launch Stack button opens, in the public Launch Stack bucket."""
    return repo_path(t, "template.yaml") if "launch-stack" in t.formats else None
```

In `tools/templates/generate.py` `_readme`, replace:

```python
    if "portal-ui" in t.formats or ("arm" in t.formats and r["scope"] != "tenant"):
        out += [f"[![Deploy to Azure](https://aka.ms/deploytoazurebutton)]({links.deploy_to_azure(t)})", ""]
        button = True
```

with:

```python
    if (azure := links.azure_button(t)) is not None:
        out += [f"[![Deploy to Azure](https://aka.ms/deploytoazurebutton)]({azure})", ""]
        button = True
```

Keep the comment above it.

- [ ] **Step 4: Run the tests, and confirm no README changed**

Run: `.venv/bin/python -m pytest tools/templates/tests/test_links.py tools/templates/tests/test_generate.py -q && .venv/bin/python -m tools.templates generate --check`
Expected: all pass; `0 file(s) stale`.

- [ ] **Step 5: Commit**

```bash
git add tools/templates/links.py tools/templates/generate.py tools/templates/tests/test_links.py
git commit -m "Give the README and the app one rule for a template's public links"
```

---

### Task 2: The catalog builder

**Files:**
- Create: `tools/templates/catalog.py`
- Modify: `tools/templates/__main__.py` (choices list, args, a `catalog` branch before the publish branch)
- Test: `tools/templates/tests/test_catalog.py`

**Interfaces:**
- Consumes: `links.public_links`, `links.launch_stack_key`, `links.repo_path`, `links.MIRROR`, `links.BRANCH` (Task 1); `publish.build_mirror(repo_root, out) -> list[str]`, `publish.check_mirror(out, patterns) -> list[str]`, `publish.leak_name_patterns(repo_root) -> str | None`, `publish.PublishError`; `model.load_all`.
- Produces:
  - `catalog.build(repo_root: Path, site_out: Path, data_out: Path, launch_out: Path, mirror: Path) -> dict` returns the public catalog dict.
  - It writes:
    - `site_out/public.json`, `site_out/zips/<id>.zip` and `site_out/diagrams/<id>.png`;
    - `data_out/staff.json`;
    - `launch_out/templates/aws/<id>/template.yaml`.
  - `catalog.verify_public(mirror: Path, public: dict, fetch=..., sleep=..., rounds=20, wait=30) -> list[str]`.
  - `catalog.CatalogError(problems)`.
  - CLI: `python -m tools.templates catalog [--verify-public]`, with defaults `app/web/public/catalog`, `app/.build/data`, `app/.build/launch`.
  - `public.json` shape: `{"version": 1, "source": {"repo", "commit"}, "templates": [ {id, title, cloud, role, scope, summary, when_to_use?, when_not_to_use?, cost?, formats, depends_on?, creates, never_touches, permissions, prerequisites?, parameters, outputs, verify?, abstract?, links, diagram, zip: {path, sha256, size}, launch_stack_key} ]}`.
  - `staff.json` shape: `{"templates": {id: {live_test, lint_skip, notes: [path]}}, "notes": [{path, title, text}], "scenarios": [...]}`.

- [ ] **Step 1: Write the failing tests**

```python
# tools/templates/tests/test_catalog.py
import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from tools.templates import catalog, links
from tools.templates.tests.conftest import track

NAMES = "zqxsyntheticcorp"


@pytest.fixture
def built(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("LEAK_NAME_PATTERNS", NAMES)

    def run():
        site, data, launch = tmp_path / "site", tmp_path / "data", tmp_path / "launch"
        pub = catalog.build(repo, site, data, launch, tmp_path / "mirror")
        return pub, site, data, launch
    return run


def test_every_template_is_public_without_staff_fields(built):
    pub, site, *_ = built()
    ids = {t["id"] for t in pub["templates"]}
    assert ids == {"aws-source-fixture-bucket", "azure-source-fixture-hub", "azure-source-fixture-sub", "gcp-source-fixture-topic"}
    on_disk = json.loads((site / "public.json").read_text())
    assert on_disk == pub
    for t in pub["templates"]:
        assert "live_test" not in t and "lint_skip" not in t
        assert t["links"]["repo"].startswith(f"https://github.com/{links.MIRROR}/tree/main/")
    hub = next(t for t in pub["templates"] if t["id"] == "azure-source-fixture-hub")
    assert "deploy_to_azure" in hub["links"] and hub["diagram"] is None and hub["launch_stack_key"] is None


def test_internal_text_never_reaches_public_json(repo, built):
    marker = "ZQX-INTERNAL-MARKER-41"
    note = repo / "internal" / "aws-note.md"
    note.write_text(f"# Field note\n\nOnly for staff: {marker} about aws-source-fixture-bucket.\n")
    track(repo, note)
    pub, site, data, _ = built()
    assert marker not in (site / "public.json").read_text()
    staff = json.loads((data / "staff.json").read_text())
    assert staff["templates"]["aws-source-fixture-bucket"]["notes"] == ["internal/aws-note.md"]
    assert staff["templates"]["aws-source-fixture-bucket"]["live_test"] == "static"
    assert any(n["path"] == "internal/aws-note.md" and marker in n["text"] and n["title"] == "Field note" for n in staff["notes"])


def test_zip_is_deterministic_and_carries_shared_modules(repo, built):
    mod = repo / "templates" / "gcp" / "_modules" / "topic" / "main.tf"
    mod.parent.mkdir(parents=True)
    mod.write_text('resource "null_resource" "x" {}\n')
    track(repo, mod)
    pub1, site, *_ = built()
    first = (site / "zips" / "gcp-source-fixture-topic.zip").read_bytes()
    pub2, site, *_ = built()
    assert (site / "zips" / "gcp-source-fixture-topic.zip").read_bytes() == first
    gcp = next(t for t in pub2["templates"] if t["id"] == "gcp-source-fixture-topic")
    assert gcp["zip"] == {"path": "zips/gcp-source-fixture-topic.zip", "sha256": hashlib.sha256(first).hexdigest(), "size": len(first)}
    names = zipfile.ZipFile(site / "zips" / "gcp-source-fixture-topic.zip").namelist()
    assert "gcp-source-fixture-topic/main.tf" in names and "_modules/topic/main.tf" in names
    assert not any(n.endswith(".tfvars") for n in names)


def test_diagram_and_launch_stack_copies(repo, built):
    aws = repo / "templates" / "aws" / "aws-source-fixture-bucket"
    (aws / "diagram.png").write_bytes(b"\x89PNG\r\n\x1a\nfixture")
    yml = aws / "template.yml"
    yml.write_text(yml.read_text().replace("formats: [cloudformation, script]", "formats: [cloudformation, launch-stack, script]"))
    track(repo, aws / "diagram.png", yml)
    pub, site, _, launch = built()
    t = next(x for x in pub["templates"] if x["id"] == "aws-source-fixture-bucket")
    assert t["diagram"] == "diagrams/aws-source-fixture-bucket.png"
    assert (site / t["diagram"]).read_bytes() == b"\x89PNG\r\n\x1a\nfixture"
    assert t["launch_stack_key"] == "templates/aws/aws-source-fixture-bucket/template.yaml"
    assert (launch / t["launch_stack_key"]).read_bytes() == (aws / "template.yaml").read_bytes()
    assert sorted(p.relative_to(launch).as_posix() for p in launch.rglob("*") if p.is_file()) == [t["launch_stack_key"]]


def test_refuses_without_the_restricted_name_list(repo, tmp_path, monkeypatch):
    monkeypatch.delenv("LEAK_NAME_PATTERNS", raising=False)
    monkeypatch.delenv("LEAK_NAMES_FILE", raising=False)
    with pytest.raises(catalog.CatalogError) as e:
        catalog.build(repo, tmp_path / "s", tmp_path / "d", tmp_path / "l", tmp_path / "m")
    assert any("restricted-name" in p for p in e.value.problems)
    assert not (tmp_path / "s" / "public.json").exists()


def test_verify_public_passes_when_raw_matches_and_retries_then_names_the_file(built, tmp_path):
    pub, *_ = built()
    mirror = tmp_path / "mirror"
    good = lambda url: (mirror / url.split("/main/", 1)[1]).read_bytes()
    assert catalog.verify_public(mirror, pub, fetch=good, sleep=lambda s: None) == []
    calls = []
    stale = lambda url: calls.append(url) or b"old"
    problems = catalog.verify_public(mirror, pub, fetch=stale, sleep=lambda s: None, rounds=2)
    assert problems and all("differs from the file built from this commit" in p for p in problems)
    assert any(p.startswith("https://raw.githubusercontent.com/") and "azuredeploy.json" in p for p in problems)
    assert any("TUTORIAL.md" in p for p in problems)
    assert len(calls) == 2 * len(problems)
```

- [ ] **Step 2: Run them to make sure they fail**

Run: `.venv/bin/python -m pytest tools/templates/tests/test_catalog.py -q`
Expected: FAIL, `ImportError: cannot import name 'catalog'`.

- [ ] **Step 3: Implement `tools/templates/catalog.py`**

```python
"""Build the onboarding app's data from the same gated mirror the public repo is published from.

  public.json, zips/, diagrams/  -> the web app's static files (no sign-in)
  staff.json                     -> the private bucket, served by the API after sign-in
  templates/aws/<id>/template.yaml -> the public Launch Stack bucket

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

from . import links, publish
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
                             "notes": [n["path"] for n in notes if t.id in n["text"]]} for t in templates},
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
    public = {"version": 1, "source": {"repo": links.MIRROR, "commit": _commit(repo_root)}, "templates": entries}
    (site_out / "public.json").write_text(json.dumps(public, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    public = json.loads((site_out / "public.json").read_text(encoding="utf-8"))
    (data_out / "staff.json").write_text(json.dumps(_staff(repo_root, templates), indent=1) + "\n", encoding="utf-8")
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


def verify_public(mirror: Path, public: dict, fetch=_fetch, sleep=time.sleep, rounds: int = 20, wait: int = 30) -> list[str]:
    """Every file a public button opens, fetched anonymously, must equal the file built from this
    commit. raw.githubusercontent.com caches for about five minutes, so mismatches are retried."""
    pending = {u: mirror / u.split(f"/{links.BRANCH}/", 1)[1] for e in public["templates"] for u in _targets(e)}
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
```

In `tools/templates/__main__.py`:
- Add `"catalog"` to `choices`.
- Add `ap.add_argument("--verify-public", action="store_true", help="catalog: fetch every public button target anonymously and compare")`.
- Before the line `expected_root = (a.repo / "templates").resolve()`, add:

```python
    if a.command == "catalog":
        import tempfile
        from . import catalog
        mirror = Path(tempfile.mkdtemp(prefix="abstract-catalog-")) / "mirror"
        try:
            pub = catalog.build(a.repo, a.repo / "app" / "web" / "public" / "catalog", a.repo / "app" / ".build" / "data",
                                a.repo / "app" / ".build" / "launch", mirror)
        except catalog.CatalogError as e:
            return _fail(e.problems)
        n = len(pub["templates"])
        print(f"catalog: {n} template(s), {sum(1 for t in pub['templates'] if t['launch_stack_key'])} Launch Stack, commit {pub['source']['commit']}")
        if a.verify_public:
            problems = catalog.verify_public(mirror, pub)
            if problems:
                return _fail(problems + ["the public mirror is not this commit: republish it, then release again"])
            print("every public button target matches this commit")
        return 0
```

- [ ] **Step 4: Run the tests**

Run: `.venv/bin/python -m pytest tools/templates/tests/test_catalog.py -q`
Expected: 6 passed.

- [ ] **Step 5: Build the real catalog and look at it**

Run: `.venv/bin/python -m tools.templates catalog && .venv/bin/python -c "import json;d=json.load(open('app/web/public/catalog/public.json'));print(len(d['templates']), sum(1 for t in d['templates'] if t['launch_stack_key']))"`
Expected: `catalog: 42 template(s), 12 Launch Stack, …`, then `42 12` (re-derive if the template count has changed; never hardcode it).

- [ ] **Step 6: Commit**

```bash
git add tools/templates/catalog.py tools/templates/__main__.py tools/templates/tests/test_catalog.py
git commit -m "Build the app's public and staff catalogs, zips, diagrams and Launch Stack copies from the gated mirror"
```

---

### Task 3: Retire the old catalog and exporter

**Files:**
- Delete: `app/catalog/` (whole folder), `export/build-public.sh`, `export/gen_public_readmes.py`, `export/selftest.sh`, `export/public-README.md`, `tools/templates/tests/test_build_public.py`
- Keep: `export/.public-deny-names` (untracked; the publisher reads it)
- Modify: `tools/templates/tests/test_publish.py`: delete `test_build_public_still_reads_the_same_name_sources`, `test_account_ids_match_build_public` and the `BUILD_PUBLIC = ...` constant. Keep every other test.
- Modify: `.github/workflows/gate.yml`, `.github/workflows/templates.yml`, `package.json`, `.gitignore`

- [ ] **Step 1: Delete and edit**

```bash
git rm -rq app/catalog export/build-public.sh export/gen_public_readmes.py export/selftest.sh export/public-README.md tools/templates/tests/test_build_public.py
```

`.gitignore`: under `# Onboarding app`, add `app/web/public/catalog/`.

`package.json` scripts:
- `"catalog": "python3 -m tools.templates catalog"`;
- `"deploy:infra": "bash scripts/require-release-unpaused.sh && pnpm catalog && pnpm --filter @onboarding/infra run deploy"` (unchanged text, new meaning).

`.github/workflows/gate.yml`:
- Delete the whole `export-gate` job.
- Replace the `gate-selftest` job body after `pip install` with:

```yaml
      # A gate that only ever reports success is indistinguishable from one that is broken. Plant a
      # canary of each class in a published template folder, stage it (the publisher reads only
      # git-tracked files), and require `python -m tools.templates publish` to REFUSE.
      - name: each canary must be blocked
        env:
          LEAK_NAME_PATTERNS: ${{ secrets.LEAK_NAME_PATTERNS }}
        run: |
          set -u
          : "${LEAK_NAME_PATTERNS:=canarycorp}"
          export LEAK_NAME_PATTERNS
          dir=templates/gcp/gcp-source-audit-logs-project
          fails=0
          canary() {
            desc="$1"; file="$dir/$2"; body="$3"
            printf '%s' "$body" > "$file"
            git add -f "$file"
            if python -m tools.templates publish --out "${RUNNER_TEMP}/ct" >/tmp/ct.log 2>&1; then
              echo "::error::canary NOT blocked: $desc"; fails=1
            else
              echo "blocked: $desc"
            fi
            git rm -q --cached -f "$file"; rm -f "$file"; rm -rf "${RUNNER_TEMP}/ct"
          }
          canary "restricted name in markdown" _canary.md "Rolled out for ${LEAK_NAME_PATTERNS%%|*} last quarter."
          canary "restricted name in svg text" _canary.svg "<svg><text>${LEAK_NAME_PATTERNS%%|*}</text></svg>"
          canary "private key" _canary.md '-----BEGIN RSA PRIVATE KEY-----
          NOTAREALKEY
          -----END RSA PRIVATE KEY-----'
          canary "service-account json" _canary.md '{"type": "service_account", "project_id": "x"}'
          canary "slack token" _canary.md 'token: xoxb-0000000000-aaaaaaaaaaaa'
          canary "absolute local path in svg" _canary.svg '<svg><text>/Users/someone/private/notes.txt</text></svg>'
          exit $fails

      - name: and a clean tree must still pass
        env:
          LEAK_NAME_PATTERNS: ${{ secrets.LEAK_NAME_PATTERNS }}
        run: |
          : "${LEAK_NAME_PATTERNS:=canarycorp}"
          export LEAK_NAME_PATTERNS
          python -m tools.templates publish --out "${RUNNER_TEMP}/clean"

      - name: no canary left behind
        run: |
          left=$(git status --porcelain | grep -i canary || true)
          if [ -n "$left" ]; then echo "::error::canary file left in the tree"; echo "$left"; exit 1; fi
          echo "working tree clean"
```

- In the `app` job, replace the two steps "catalog gate …" and "template-repo READMEs and the GCP walkthrough …" with:

```yaml
      - name: build the app catalog from template.yml (public, staff, zips, Launch Stack copies)
        env:
          LEAK_NAME_PATTERNS: ${{ secrets.LEAK_NAME_PATTERNS }}
        run: python -m tools.templates catalog
```

`.github/workflows/templates.yml` `runCmd`: after the `publish` line, add `python -m tools.templates.check_links /tmp/mirror`. Change the comment `the same repository secret export/build-public.sh's gate reads` to `the same repository secret the publisher's gate reads`.

- [ ] **Step 2: Run the whole Python suite and both entry points**

Run: `.venv/bin/python -m pytest -q && LEAK_NAME_PATTERNS=canarycorp .venv/bin/python -m tools.templates publish --out "$TMPDIR/m3" && LEAK_NAME_PATTERNS=canarycorp .venv/bin/python -m tools.templates catalog`
Expected: all pass, mirror built, `catalog: <n> template(s)`.

- [ ] **Step 3: Prove one canary is blocked locally (the CI self-test's logic)**

Run:

```bash
f=templates/gcp/gcp-source-audit-logs-project/_canary.md
printf 'token: xoxb-0000000000-aaaaaaaaaaaa' > $f && git add -f $f
LEAK_NAME_PATTERNS=canarycorp .venv/bin/python -m tools.templates publish --out "$TMPDIR/ct"; echo "exit=$?"
git rm -q --cached -f $f; rm -f $f; rm -rf "$TMPDIR/ct"
```

Expected: a line containing `a Slack token`, then `exit=1`.

- [ ] **Step 4: Commit**

```bash
git add -A app/catalog export tools/templates/tests .github package.json .gitignore
git commit -m "Retire the old catalog and exporter, and point the CI gates at the template publisher"
```

---

### Task 4: The API serves staff data only

**Files:**
- Modify: `app/api/src/handler.ts`, `app/api/src/rules.ts`, `app/api/test/rules.test.ts`, `app/api/package.json`

**Interfaces:**
- Produces: `GET /health` (no token), `GET /me`, `GET /staff` (returns `staff.json` from the data bucket, `cache-control: private, max-age=60`). Every other path is 404 `{"detail":"Not found"}`.

- [ ] **Step 1: Write the failing test**

Replace `app/api/test/rules.test.ts` with:

```ts
import { expect, it } from 'vitest';
import * as rules from '../src/rules';
import { RuleError, parseGroups, route } from '../src/rules';

it('parses groups in either claim shape', () => {
  expect(parseGroups('[security admin]')).toEqual(['security', 'admin']);
  expect(parseGroups(['a'])).toEqual(['a']);
  expect(parseGroups(undefined)).toEqual([]);
});

it('routes only health, me and staff', () => {
  expect(route('GET', '/health')).toBe('health');
  expect(route('GET', '/me/')).toBe('me');
  expect(route('GET', '/staff')).toBe('staff');
  for (const [m, p] of [['GET', '/catalog'], ['POST', '/files'], ['POST', '/links'], ['POST', '/staff'], ['GET', '/staff/x']] as const) {
    expect(route(m, p)).toBe(null);
  }
});

it('no presign helpers remain', () => {
  expect('checkPaths' in rules || 'pickFormat' in rules || 'launchStackUrl' in rules).toBe(false);
  expect(new RuleError(404, 'x').status).toBe(404);
});
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `pnpm --filter @onboarding/api test`
Expected: FAIL (`route` is not exported).

- [ ] **Step 3: Implement**

`app/api/src/rules.ts`:

```ts
// Pure rules for the API, unit-tested in test/rules.test.ts.

export interface Caller { email: string; groups: string[] }

export class RuleError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

/** Array claims arrive from the HTTP API JWT authorizer as "[a b]"; accept that or a real array. */
export function parseGroups(raw: unknown): string[] {
  if (Array.isArray(raw)) return raw.map(String);
  if (typeof raw !== 'string' || !raw) return [];
  return raw.replace(/^\[|\]$/g, '').split(/[\s,]+/).filter(Boolean);
}

/** The only three routes. Customers read the public catalog from the site, never from here. */
export function route(method: string, rawPath: string): 'health' | 'me' | 'staff' | null {
  const path = rawPath.replace(/\/+$/, '') || '/';
  if (method !== 'GET') return null;
  return path === '/health' ? 'health' : path === '/me' ? 'me' : path === '/staff' ? 'staff' : null;
}
```

`app/api/src/handler.ts`:

```ts
// The onboarding API: one Lambda behind an HTTP API with a Cognito JWT authorizer. It serves the
// staff catalog from a private bucket to signed-in staff. Customers never call it: the public
// catalog is a static file on the site. It deploys nothing, stores nothing, accepts no secret.
import type { APIGatewayProxyEventV2WithJWTAuthorizer, APIGatewayProxyResultV2 } from 'aws-lambda';
import { GetObjectCommand, S3Client } from '@aws-sdk/client-s3';
import { type Caller, RuleError, parseGroups, route } from './rules';

const s3 = new S3Client({});
const BUCKET = process.env.DATA_BUCKET!;

let cached: { at: number; raw: string } | null = null;
async function staff() {
  if (cached && Date.now() - cached.at < 60_000) return cached.raw;
  const r = await s3.send(new GetObjectCommand({ Bucket: BUCKET, Key: 'staff.json' }));
  cached = { at: Date.now(), raw: await r.Body!.transformToString() };
  return cached.raw;
}

const json = (status: number, body: unknown): APIGatewayProxyResultV2 => ({
  statusCode: status, headers: { 'content-type': 'application/json', 'cache-control': 'no-store' }, body: JSON.stringify(body),
});

function caller(ev: APIGatewayProxyEventV2WithJWTAuthorizer): Caller {
  const c = ev.requestContext.authorizer?.jwt?.claims ?? {};
  const email = String(c.email ?? '');
  if (!email) throw new RuleError(401, 'Sign in again.');
  return { email, groups: parseGroups(c['cognito:groups']) };
}

async function handle(ev: APIGatewayProxyEventV2WithJWTAuthorizer): Promise<APIGatewayProxyResultV2> {
  const r = route(ev.requestContext.http.method, ev.rawPath);
  if (r === 'health') return json(200, { ok: true });
  if (r === null) return json(404, { detail: 'Not found' });
  const who = caller(ev);
  if (r === 'me') return json(200, who);
  console.log(JSON.stringify({ level: 'info', event: 'staff', who: who.email }));
  return { statusCode: 200, headers: { 'content-type': 'application/json', 'cache-control': 'private, max-age=60' }, body: await staff() };
}

export async function handler(ev: APIGatewayProxyEventV2WithJWTAuthorizer): Promise<APIGatewayProxyResultV2> {
  try {
    return await handle(ev);
  } catch (e) {
    if (e instanceof RuleError) return json(e.status, { detail: e.message });
    console.error(JSON.stringify({ level: 'error', path: ev.rawPath, name: (e as Error).name, message: (e as Error).message }));
    return json(500, { detail: 'Something went wrong on our side. Try again.' });
  }
}
```

`app/api/package.json`: remove the `@aws-sdk/s3-request-presigner` dependency, then run `pnpm install` to update the lockfile.

- [ ] **Step 4: Run tests and typecheck**

Run: `pnpm --filter @onboarding/api test && pnpm --filter @onboarding/api typecheck`
Expected: 3 passed; no type errors.

- [ ] **Step 5: Commit**

```bash
git add app/api pnpm-lock.yaml
git commit -m "Serve only staff data from the API; customers read the public catalog from the site"
```

---

### Task 5: The stack — public Launch Stack bucket, zip downloads, config

**Files:**
- Modify: `app/infra/lib/onboarding-stack.ts`, `app/infra/package.json`, `app/infra/tsconfig.json`, `app/infra/scripts/deploy-web.ts`
- Create: `app/infra/test/stack.test.ts`

**Interfaces:**
- Consumes: `app/.build/launch/` (Task 2), `app/.build/data/staff.json` (Task 2).
- Produces: stack outputs `LaunchBucket`, `LaunchBucketUrl` (`https://<bucket regional domain>`); web `config.json` gains `launchBucketUrl`.

- [ ] **Step 1: Write the failing test**

```ts
// app/infra/test/stack.test.ts
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { App } from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import { beforeAll, expect, it } from 'vitest';
import { OnboardingStack } from '../lib/onboarding-stack';

let t: Template;
beforeAll(() => {
  for (const d of ['data', 'launch']) mkdirSync(join(import.meta.dirname, '../../.build', d), { recursive: true });
  t = Template.fromStack(new OnboardingStack(new App(), 'T', { env: { account: '111111111111', region: 'us-east-1' } }));
}, 120_000);

it('exactly one bucket is public, and only for GetObject under templates/', () => {
  t.resourcePropertiesCountIs('AWS::S3::BucketPolicy', { PolicyDocument: { Statement: Match.arrayWith([Match.objectLike({ Effect: 'Allow', Principal: { AWS: '*' } })]) } }, 1);
  t.hasResourceProperties('AWS::S3::BucketPolicy', { PolicyDocument: { Statement: Match.arrayWith([Match.objectLike({
    Effect: 'Allow', Principal: { AWS: '*' }, Action: 's3:GetObject', Resource: { 'Fn::Join': ['', [Match.anyValue(), '/templates/*']] },
  })]) } });
  t.resourcePropertiesCountIs('AWS::S3::Bucket', { PublicAccessBlockConfiguration: Match.objectLike({ BlockPublicPolicy: false }) }, 1);
  t.hasResourceProperties('AWS::S3::Bucket', { PublicAccessBlockConfiguration: { BlockPublicAcls: true, IgnorePublicAcls: true, BlockPublicPolicy: false, RestrictPublicBuckets: false } });
});

it('the data bucket stays fully private', () => {
  t.resourcePropertiesCountIs('AWS::S3::Bucket', { PublicAccessBlockConfiguration: { BlockPublicAcls: true, BlockPublicPolicy: true, IgnorePublicAcls: true, RestrictPublicBuckets: true } }, 1);
});

it('the SPA rewrite leaves zips alone, so downloads are not turned into index.html', () => {
  const app = Object.values(t.findResources('AWS::Amplify::App'))[0] as { Properties: { CustomRules: { Source: string }[] } };
  expect(app.Properties.CustomRules[0]!.Source).toContain('|zip)');
});

it('outputs the Launch Stack bucket URL', () => {
  t.hasOutput('LaunchBucketUrl', {});
  t.hasOutput('LaunchBucket', {});
});
```

`app/infra/package.json`: add `"test": "vitest run"` to scripts and `"vitest": "^5.0.2"` to devDependencies. Run `pnpm install`. `app/infra/tsconfig.json`: change `"include"` to `["bin", "lib", "scripts", "test"]`.

- [ ] **Step 2: Run it to make sure it fails**

Run: `pnpm --filter @onboarding/infra test`
Expected: FAIL (0 public bucket policies; no `LaunchBucketUrl` output).

- [ ] **Step 3: Implement**

In `onboarding-stack.ts`:
- Add `import * as iam from 'aws-cdk-lib/aws-iam';`.
- Change the custom rule's extension list to `(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json|webp|zip)`.
- Change the class comment's last line to: `The SPA shell and the public catalog are public; staff data comes from the API after sign-in.`
- After the `DataDeploy` block, add:

```ts
    // Launch Stack: CloudFormation only opens a template from S3, so the published AWS templates
    // whose formats include launch-stack are copied here. Readable by anyone under templates/,
    // listable by no one, written only by this deployment from the gated mirror build.
    const launch = new s3.Bucket(this, 'LaunchTemplates', {
      blockPublicAccess: new s3.BlockPublicAccess({ blockPublicAcls: true, ignorePublicAcls: true, blockPublicPolicy: false, restrictPublicBuckets: false }),
      objectOwnership: s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
      enforceSSL: true,
      encryption: s3.BucketEncryption.S3_MANAGED,
      versioned: true,
      removalPolicy: RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });
    launch.addToResourcePolicy(new iam.PolicyStatement({
      actions: ['s3:GetObject'], principals: [new iam.AnyPrincipal()], resources: [launch.arnForObjects('templates/*')],
    }));
    new s3deploy.BucketDeployment(this, 'LaunchDeploy', {
      sources: [s3deploy.Source.asset(join(import.meta.dirname, '../../.build/launch'))],
      destinationBucket: launch,
      prune: true,
      contentType: 'text/yaml',
    });
```

- Add the outputs:

```ts
    new CfnOutput(this, 'LaunchBucket', { value: launch.bucketName });
    new CfnOutput(this, 'LaunchBucketUrl', { value: `https://${launch.bucketRegionalDomainName}` });
```

In `deploy-web.ts`:
- Add `existsSync` to the `node:fs` import.
- Before `writeFileSync(join(web, 'public/config.json'), …)`, add:

```ts
if (!existsSync(join(web, 'public/catalog/public.json'))) {
  console.error('FAIL: app/web/public/catalog/public.json is missing. Run: pnpm catalog');
  process.exit(1);
}
```

- Add `launchBucketUrl: o.LaunchBucketUrl` to the `config` object.

- [ ] **Step 4: Run tests and typecheck**

Run: `pnpm --filter @onboarding/infra test && pnpm --filter @onboarding/infra typecheck`
Expected: 4 passed; no type errors.

- [ ] **Step 5: Commit**

```bash
git add app/infra pnpm-lock.yaml
git commit -m "Add the public Launch Stack bucket, serve zip downloads, and pass its URL to the web app"
```

---

### Task 6: The web app — public pages and staff pages

**Files:**
- Rewrite: `app/web/src/catalog.ts`, `app/web/src/api.ts`, `app/web/src/App.tsx`, `app/web/src/pages/Home.tsx`, `app/web/src/pages/Templates.tsx`, `app/web/src/pages/TemplateDetail.tsx`, `app/web/src/pages/Assurance.tsx`
- Create: `app/web/src/pages/UseCases.tsx`, `app/web/src/pages/Notes.tsx`, `app/web/test/catalog.test.ts`
- Modify: `app/web/src/ui.tsx` (remove `TierChip` and the `./catalog` import; `Header` takes `me: Me | null`), `app/web/src/auth.ts` (null-safe before init), `app/web/src/config.ts` (`launchBucketUrl`)
- Delete: `app/web/src/download.ts`, `app/web/src/pages/Guide.tsx`, `app/web/test/download.test.ts`

**Interfaces:**
- Consumes: `/catalog/public.json`, `/catalog/zips/<id>.zip`, `/catalog/diagrams/<id>.png` (Task 2), `GET /staff` (Task 4), `config.launchBucketUrl` (Task 5).
- Produces: routes `/`, `/templates`, `/templates/:id` (public); `/use-cases`, `/notes`, `/assurance` (staff).

- [ ] **Step 1: Write the failing test**

```ts
// app/web/test/catalog.test.ts
import { expect, it } from 'vitest';
import { type Template, filterTemplates, launchStackUrl, needsSignIn, roleName } from '../src/catalog';

const t = (id: string, cloud: Template['cloud'], role: string, title: string) => ({ id, cloud, role, title, summary: `${title} summary` }) as Template;
const all = [t('aws-source-a', 'aws', 'source', 'CloudTrail logs'), t('azure-foundation-b', 'azure', 'foundation', 'Event hub'), t('gcp-source-c', 'gcp', 'source', 'Audit logs')];

it('builds the CloudFormation Launch Stack URL from the public bucket', () => {
  expect(launchStackUrl('https://b.s3.us-east-1.amazonaws.com', 'templates/aws/aws-source-a/template.yaml', 'eu-west-1', 'aws-source-a'))
    .toBe('https://eu-west-1.console.aws.amazon.com/cloudformation/home?region=eu-west-1#/stacks/create/review?templateURL=https%3A%2F%2Fb.s3.us-east-1.amazonaws.com%2Ftemplates%2Faws%2Faws-source-a%2Ftemplate.yaml&stackName=abstract-source-a');
});

it('filters by cloud, role and text', () => {
  expect(filterTemplates(all, { cloud: 'all', role: '', q: '' }).map((x) => x.id)).toEqual(['aws-source-a', 'azure-foundation-b', 'gcp-source-c']);
  expect(filterTemplates(all, { cloud: 'gcp', role: '', q: '' }).map((x) => x.id)).toEqual(['gcp-source-c']);
  expect(filterTemplates(all, { cloud: 'all', role: 'source', q: 'cloudtrail' }).map((x) => x.id)).toEqual(['aws-source-a']);
  expect(roleName('foundation')).toBe('Set up first');
});

it('only staff pages need sign-in', () => {
  for (const p of ['/', '/templates', '/templates/aws-source-a']) expect(needsSignIn(p)).toBe(false);
  for (const p of ['/use-cases', '/notes', '/assurance', '/notes/']) expect(needsSignIn(p)).toBe(true);
});
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `pnpm --filter @onboarding/web test`
Expected: FAIL (`filterTemplates` is not exported).

- [ ] **Step 3: Write `catalog.ts`**

```ts
// The catalog as `python -m tools.templates catalog` writes it. public.json is a static file on
// this site (no sign-in); staff.json comes from the API after sign-in.

export type Cloud = 'aws' | 'azure' | 'gcp';
export interface Param { name: string; type: string; required: boolean; description: string; default?: unknown; example?: unknown; find_it?: string | null; secret: boolean }
export interface Permission { role: string; where: string; why: string }
export type VerifyStep = string | { check: string; command?: string; healthy?: string };
export interface Template {
  id: string; title: string; cloud: Cloud; role: string; scope: string; summary: string;
  when_to_use?: string; when_not_to_use?: string; cost?: string; formats: string[]; depends_on?: string[];
  creates: string[]; never_touches: string[]; permissions: Permission[]; prerequisites?: string[];
  parameters: Param[]; outputs: string[]; verify?: VerifyStep[]; abstract?: { integration: string };
  links: { repo: string; deploy_to_azure?: string; cloud_shell?: string };
  diagram: string | null; zip: { path: string; sha256: string; size: number }; launch_stack_key: string | null;
}
export interface PublicCatalog { version: 1; source: { repo: string; commit: string }; templates: Template[] }
export interface StaffTemplate { live_test: 'canary' | 'static'; lint_skip: { check: string; reason: string }[]; notes: string[] }
export interface Note { path: string; title: string; text: string }
export interface Scenario { id: string; title: string; category: string; difficulty: string; whenToUse: string; [k: string]: unknown }
export interface StaffCatalog { templates: Record<string, StaffTemplate>; notes: Note[]; scenarios: Scenario[] }

export const CLOUDS: { id: Cloud; label: string; badge: string; name: string }[] = [
  { id: 'aws', label: 'AWS', badge: 'AWS', name: 'Amazon Web Services' },
  { id: 'azure', label: 'Azure', badge: 'AZURE', name: 'Microsoft Azure' },
  { id: 'gcp', label: 'Google Cloud', badge: 'GCP', name: 'Google Cloud' },
];
/** One order everywhere: set up first, then sources, access, destinations, monitoring, archive. */
export const ROLES: { id: string; label: string }[] = [
  { id: 'foundation', label: 'Set up first' }, { id: 'source', label: 'Source' }, { id: 'access', label: 'Access' },
  { id: 'destination', label: 'Destination' }, { id: 'monitoring', label: 'Monitoring' }, { id: 'archive', label: 'Archive' },
];
export const roleRank = (r: string) => { const i = ROLES.findIndex((k) => k.id === r); return i < 0 ? 99 : i; };
export const roleName = (r: string) => ROLES.find((k) => k.id === r)?.label ?? r;
export const cloudName = (c: Cloud) => CLOUDS.find((x) => x.id === c)!.label;

export function filterTemplates(ts: Template[], f: { cloud: string; role: string; q: string }): Template[] {
  const q = f.q.trim().toLowerCase();
  return ts.filter((t) => (f.cloud === 'all' || t.cloud === f.cloud) && (!f.role || t.role === f.role)
    && (!q || `${t.title} ${t.summary} ${t.id}`.toLowerCase().includes(q)))
    .sort((a, b) => a.cloud.localeCompare(b.cloud) || roleRank(a.role) - roleRank(b.role) || a.title.localeCompare(b.title));
}

/** The CloudFormation console's create-stack page, preloaded with the public template copy. */
export function launchStackUrl(bucketUrl: string, key: string, region: string, id: string): string {
  const stackName = `abstract-${id.replace(/^aws-/, '')}`.slice(0, 120);
  return `https://${region}.console.aws.amazon.com/cloudformation/home?region=${region}#/stacks/create/review?templateURL=${encodeURIComponent(`${bucketUrl}/${key}`)}&stackName=${encodeURIComponent(stackName)}`;
}

export const STAFF_PATHS = ['/use-cases', '/notes', '/assurance'];
export const needsSignIn = (path: string) => STAFF_PATHS.includes(path.replace(/\/+$/, '') || '/');

let pub: Promise<PublicCatalog> | null = null;
export const loadPublic = () => (pub ??= fetch('/catalog/public.json', { cache: 'no-cache' })
  .then((r) => { if (!r.ok) throw new Error(`The template catalog did not load (HTTP ${r.status}).`); return r.json() as Promise<PublicCatalog>; })
  .catch((e) => { pub = null; throw e; }));
```

- [ ] **Step 4: Run the test**

Run: `pnpm --filter @onboarding/web test -- catalog`
Expected: 3 passed.

- [ ] **Step 5: Write the API client, config, auth and header changes**

`config.ts`:
- Change the interface to `export interface AppConfig { apiUrl: string; authority: string; clientId: string; domain: string; stage: string; launchBucketUrl: string }`.
- Change the last line to `export const config = (): AppConfig | null => cfg;`.

`auth.ts`:
- `currentUser`: first line `if (!um) return null;`.
- `signIn`: `export const signIn = (returnTo = location.pathname) => { if (!um) throw new Error('Sign-in is not configured on this site.'); return um.signinRedirect({ state: { returnTo } }); };`

`api.ts`:

```ts
import { currentUser, signIn } from './auth';
import type { StaffCatalog } from './catalog';
import { config } from './config';

export class ApiError extends Error { constructor(readonly status: number, message: string) { super(message); } }

async function call<T>(path: string): Promise<T> {
  const me = await currentUser();
  if (!me) { await signIn(); throw new ApiError(401, 'Signing in again.'); }
  const r = await fetch(`${config()!.apiUrl}${path}`, { headers: { authorization: `Bearer ${me.token}` } });
  if (r.status === 401) { await signIn(); throw new ApiError(401, 'Signing in again.'); }
  const j = await r.json().catch(() => ({ detail: `The API answered ${r.status} with no readable body.` }));
  if (!r.ok) throw new ApiError(r.status, (j as { detail?: string }).detail ?? `The API answered ${r.status}.`);
  return j as T;
}

let staffPromise: Promise<StaffCatalog> | null = null;
export const api = {
  staff: () => (staffPromise ??= call<StaffCatalog>('/staff').catch((e) => { staffPromise = null; throw e; })),
};
```

`ui.tsx`:
- Delete the `import { TIER, type Tier } from './catalog';` line and the `TierChip` function.
- Replace `Header` with:

```tsx
export function Header({ me, canSignIn }: { me: Me | null; canSignIn: boolean }) {
  const [open, setOpen] = useState(false);
  const nav: [string, string][] = [['/', 'Home'], ['/templates', 'Templates'], ...(me ? [['/use-cases', 'Use cases'], ['/notes', 'Notes'], ['/assurance', 'Assurance']] as [string, string][] : [])];
  return (
    <header className="hdr">
      <Link to="/" className="hdr__brand"><img src="/logo-mark.svg" alt="Abstract" />Cloud Onboarding</Link>
      <nav aria-label="Primary" className="hdr__nav">
        {nav.map(([to, label]) => <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => (isActive ? 'active' : '')}>{label}</NavLink>)}
      </nav>
      <div className="hdr__right">
        {me ? (
          <div className="menu">
            <button className="avatar" style={{ all: 'unset', cursor: 'pointer' }} aria-haspopup="menu" aria-expanded={open} aria-label={`Account: ${me.email}`} onClick={() => setOpen(!open)}>
              <span className="avatar">{initials(me.email)}</span>
            </button>
            {open && (
              <div className="menu__pop" role="menu">
                <span className="small muted" style={{ padding: '6px 8px' }}>{me.email}</span>
                <button role="menuitem" className="btn btn--tertiary" style={{ justifyContent: 'flex-start' }} onClick={() => signOut()}>Sign out</button>
              </div>
            )}
          </div>
        ) : canSignIn ? <button className="btn btn--tertiary btn--sm" onClick={() => signIn()}>Staff sign-in</button> : null}
      </div>
    </header>
  );
}
```

Add `signIn` to the `./auth` import in `ui.tsx` (`import { signIn, signOut, type Me } from './auth';`). Keep `initials` as it is.

- [ ] **Step 6: Write `App.tsx`**

```tsx
import { useEffect, useState } from 'react';
import { BrowserRouter, Route, Routes, useLocation, useNavigate } from 'react-router';
import { currentUser, handleCallback, initAuth, type Me } from './auth';
import { needsSignIn } from './catalog';
import { loadConfig } from './config';
import { Assurance } from './pages/Assurance';
import { Home } from './pages/Home';
import { Notes } from './pages/Notes';
import { SignIn } from './pages/SignIn';
import { TemplateDetail } from './pages/TemplateDetail';
import { Templates } from './pages/Templates';
import { UseCases } from './pages/UseCases';
import { Header, Loading } from './ui';

function Callback({ onDone }: { onDone: () => void }) {
  const nav = useNavigate();
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { handleCallback().then((to) => { onDone(); nav(to, { replace: true }); }, (e: Error) => setErr(e.message)); }, []);
  return err ? <div className="page"><div className="callout callout--error"><strong>Sign-in did not complete.</strong><span className="small">{err}</span><a href="/">Start again</a></div></div> : <Loading what="your session" />;
}

/** Public pages render for everyone; staff pages show the sign-in card until someone signs in. */
function Shell({ me, canSignIn }: { me: Me | null; canSignIn: boolean }) {
  const loc = useLocation();
  if (needsSignIn(loc.pathname) && !me) return canSignIn ? <SignIn /> : <div className="page"><h1 className="h1">Staff pages are not available on this site</h1><a href="/">Go home</a></div>;
  return (
    <div className="shell">
      <Header me={me} canSignIn={canSignIn} />
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/templates" element={<Templates />} />
        <Route path="/templates/:id" element={<TemplateDetail me={me} />} />
        <Route path="/use-cases" element={<UseCases />} />
        <Route path="/notes" element={<Notes />} />
        <Route path="/assurance" element={<Assurance />} />
        <Route path="*" element={<div className="page"><h1 className="h1">No such page</h1><a href="/">Go home</a></div>} />
      </Routes>
    </div>
  );
}

export function App() {
  const [boot, setBoot] = useState<{ me: Me | null; canSignIn: boolean } | null>(null);
  const refresh = () => currentUser().then((me) => setBoot({ me, canSignIn: true }));
  useEffect(() => {
    // A site without config.json still serves every public page; only staff sign-in needs it.
    loadConfig().then((c) => { initAuth(c); return location.pathname === '/auth/callback' ? setBoot({ me: null, canSignIn: true }) : refresh(); })
      .catch(() => setBoot({ me: null, canSignIn: false }));
  }, []);
  if (!boot) return <Loading what="Cloud Onboarding" />;
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/auth/callback" element={<Callback onDone={refresh} />} />
        <Route path="*" element={<Shell me={boot.me} canSignIn={boot.canSignIn} />} />
      </Routes>
    </BrowserRouter>
  );
}
```

In `SignIn.tsx`, change the heading text `Sign in to Cloud Onboarding` to `Staff sign-in`, and `Use the email your Abstract team invited.` to `For Abstract staff. Customers do not need an account: every template is public.`

- [ ] **Step 7: Write the public pages**

`pages/Home.tsx`:

```tsx
import { Link, useNavigate } from 'react-router';
import { CLOUDS, type Cloud, type Template, loadPublic, roleName } from '../catalog';
import { CloudBadge, Failure, Hero, Loading, useAsync } from '../ui';

const BLURB: Record<Cloud, string> = {
  aws: 'Any S3-delivered log through SQS — CloudTrail, VPC Flow Logs, load balancers, CloudFront, WAF — plus CloudWatch Logs, Kinesis and Security Lake.',
  azure: 'Event Hubs for every Azure log, every subscription by Azure Policy, Entra ID identity logs, health alerts, and the Sentinel destination.',
  gcp: 'All of Google Cloud through the Log Router, org-wide and future projects included, plus Workspace, Security Command Center and asset changes.',
};
// Where most onboardings begin, in the order they are deployed. Ids are template.yml ids.
const START: { id: string; why: string }[] = [
  { id: 'azure-foundation-event-hub', why: 'Every Azure path sends into this. Deploy it first.' },
  { id: 'azure-source-all-logs-management-group-policy', why: 'Then every subscription, including future ones, streams to it.' },
  { id: 'azure-source-entra-id-logs-tenant', why: 'Identity logs are tenant-wide and no policy covers them. Set once.' },
  { id: 'aws-source-cloudtrail-s3-sqs', why: 'Every AWS API call, through S3 and SQS.' },
  { id: 'gcp-source-audit-logs-organization', why: 'One organization sink sends all of Google Cloud.' },
];

function StartRow({ t, why }: { t: Template; why: string }) {
  const nav = useNavigate();
  return (
    <tr onClick={() => nav(`/templates/${t.id}`)}>
      <td><CloudBadge cloud={t.cloud} /></td>
      <td><Link to={`/templates/${t.id}`} className="name">{t.title}</Link><div className="sub">{why}</div></td>
      <td><span className="chip">{roleName(t.role)}</span></td>
      <td style={{ textAlign: 'right' }}><Link to={`/templates/${t.id}`} className="btn btn--secondary btn--sm">{t.links.deploy_to_azure ? 'Deploy to Azure' : t.launch_stack_key ? 'Launch Stack' : t.links.cloud_shell ? 'Open in Cloud Shell' : 'Deploy'}</Link></td>
    </tr>
  );
}

export function Home() {
  const cat = useAsync(() => loadPublic(), []);
  return (
    <main className="page">
      <Hero eyebrow="Cloud onboarding" title="Deploy Abstract into your cloud"
        lede="Pick a template, see what it builds and what it never touches, and deploy it in your own cloud with your own credentials." />
      {cat.loading ? <Loading what="the templates" /> : cat.error ? <Failure what="The templates" error={cat.error} retry={cat.reload} /> : <>
        <div className="grid" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
          {CLOUDS.map((c) => {
            const ts = cat.data!.templates.filter((t) => t.cloud === c.id);
            return (
              <Link key={c.id} to={`/templates?cloud=${c.id}`} className="card cloud">
                <span className="badge">{c.badge}</span>
                <div className="cloud__count"><span className="mono">{ts.length}</span><span className="muted">templates</span></div>
                <span className="cloud__name">{c.name}</span>
                <p className="small muted" style={{ fontSize: 13, lineHeight: '19px' }}>{BLURB[c.id]}</p>
              </Link>
            );
          })}
        </div>
        <section className="card" aria-labelledby="h-start">
          <div className="card__hd"><h2 id="h-start" className="card__title">Start here</h2><Link to="/templates" className="small" style={{ fontWeight: 600 }}>All {cat.data!.templates.length} templates</Link></div>
          <table className="tbl"><thead><tr><th>Cloud</th><th>Template</th><th>Kind</th><th aria-label="Deploy" /></tr></thead>
            <tbody>{START.map((s) => { const t = cat.data!.templates.find((x) => x.id === s.id); return t ? <StartRow key={s.id} t={t} why={s.why} /> : null; })}</tbody></table>
        </section>
        <div className="foot"><span>Every template is public in <a className="mono" href={`https://github.com/${cat.data!.source.repo}`}>{cat.data!.source.repo}</a> @ <span className="mono">{cat.data!.source.commit}</span></span><span>Nothing deploys from this site. Secrets never pass through it.</span></div>
      </>}
    </main>
  );
}
```

`pages/Templates.tsx`:

```tsx
import { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { CLOUDS, ROLES, filterTemplates, loadPublic, roleName } from '../catalog';
import { Chevron, Failure, Hero, Loading, useAsync } from '../ui';

export function Templates() {
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const cloud = sp.get('cloud') ?? 'all';
  const [role, setRole] = useState('');
  const [q, setQ] = useState('');
  const cat = useAsync(() => loadPublic(), []);
  const all = cat.data?.templates ?? [];
  const shown = filterTemplates(all, { cloud, role, q });
  return (
    <main className="page">
      <Hero eyebrow={`Templates · ${all.length}`} title="Every template, what it builds and what it needs" />
      {cat.loading ? <Loading what="the templates" /> : cat.error ? <Failure what="The templates" error={cat.error} retry={cat.reload} /> : <>
        <div className="row row--wrap" style={{ gap: 12 }}>
          <div role="tablist" aria-label="Cloud" className="seg">
            <button role="tab" aria-selected={cloud === 'all'} onClick={() => setSp({})}>All <span className="mono muted">{all.length}</span></button>
            {CLOUDS.map((c) => <button key={c.id} role="tab" aria-selected={cloud === c.id} onClick={() => setSp({ cloud: c.id })}>{c.label} <span className="mono">{all.filter((t) => t.cloud === c.id).length}</span></button>)}
          </div>
          <label className="row small muted">Kind <select className="select" value={role} onChange={(e) => setRole(e.target.value)}><option value="">Any kind</option>{ROLES.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}</select></label>
          <label className="search" style={{ marginLeft: 'auto', width: 280 }}><span className="sr">Search templates</span>
            <input type="search" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} /></label>
        </div>
        <section className="card" aria-label="Templates" style={{ overflow: 'hidden' }}>
          {!shown.length ? <div className="empty">No template matches these filters.</div> : (
            <table className="tbl">
              <thead><tr><th>Template</th><th>Cloud</th><th>Kind</th><th>Scope</th><th aria-label="Open" /></tr></thead>
              <tbody>{shown.map((t) => (
                <tr key={t.id} onClick={() => nav(`/templates/${t.id}`)}>
                  <td style={{ maxWidth: 560 }}><Link to={`/templates/${t.id}`} className="name">{t.title}</Link><div className="sub" style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{t.summary}</div></td>
                  <td className="mono small" style={{ fontWeight: 700, letterSpacing: 1 }}>{t.cloud === 'gcp' ? 'GCP' : t.cloud.toUpperCase()}</td>
                  <td><span className="chip">{roleName(t.role)}</span></td>
                  <td>{t.scope}</td>
                  <td><Chevron /></td>
                </tr>))}</tbody>
            </table>
          )}
          <div className="row small muted" style={{ padding: '10px 16px' }}>Showing <span className="mono">{shown.length}</span> of <span className="mono">{all.length}</span></div>
        </section>
      </>}
    </main>
  );
}
```

`pages/TemplateDetail.tsx`:

```tsx
import { type ReactNode, useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../api';
import type { Me } from '../auth';
import { type Template, type VerifyStep, cloudName, launchStackUrl, loadPublic, roleName } from '../catalog';
import { config } from '../config';
import { Back, CloudBadge, Failure, Loading, Never, Square, useAsync } from '../ui';

type Tab = 'overview' | 'parameters' | 'permissions' | 'verify' | 'outputs' | 'internal';
const REGIONS = ['us-east-1', 'us-east-2', 'us-west-2', 'ca-central-1', 'eu-west-1', 'eu-west-2', 'eu-central-1', 'ap-southeast-1', 'ap-southeast-2', 'ap-northeast-1'];

function Deploy({ t }: { t: Template }) {
  const [region, setRegion] = useState('us-east-1');
  const bucket = config()?.launchBucketUrl;
  return (
    <section className="card card--pad deploy" aria-labelledby="h-deploy">
      <h2 id="h-deploy" className="card__title">Deploy</h2>
      {t.links.deploy_to_azure && <a className="btn btn--primary btn--lg" href={t.links.deploy_to_azure} target="_blank" rel="noopener noreferrer">Deploy to Azure</a>}
      {t.launch_stack_key && bucket && <>
        <label className="row small muted">Region <select className="select" value={region} onChange={(x) => setRegion(x.target.value)}>{REGIONS.map((r) => <option key={r}>{r}</option>)}</select></label>
        <a className="btn btn--primary btn--lg" href={launchStackUrl(bucket, t.launch_stack_key, region, t.id)} target="_blank" rel="noopener noreferrer">Launch Stack</a>
      </>}
      {t.links.cloud_shell && <a className="btn btn--primary btn--lg" href={t.links.cloud_shell} target="_blank" rel="noopener noreferrer">Open in Cloud Shell</a>}
      <a className="btn btn--secondary" href={`/catalog/${t.zip.path}`} download={`${t.id}.zip`}>Download (.zip, {Math.max(1, Math.round(t.zip.size / 1024))} KB)</a>
      {t.formats.includes('script') && <p className="small muted">Or unzip it and run <span className="mono">./deploy.sh</span> in the template folder.</p>}
      <a className="small" href={t.links.repo} target="_blank" rel="noopener noreferrer" style={{ fontWeight: 600 }}>View the files on GitHub</a>
      <dl className="facts"><dt>Scope</dt><dd>{t.scope}</dd><dt>You supply</dt><dd>{t.parameters.filter((p) => p.required).length} required values</dd></dl>
    </section>
  );
}

function List({ title, items, icon, well }: { title: string; items?: string[]; icon: ReactNode; well?: boolean }) {
  return (
    <section className={`card card--pad${well ? ' card--well' : ''}`} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <h2 className="card__title" style={{ fontSize: 15 }}>{title}</h2>
      {items?.length ? <ul className="list">{items.map((c) => <li key={c} className="li">{icon}<span style={{ color: 'var(--fg)' }}>{c}</span></li>)}</ul> : <p className="small muted">None.</p>}
    </section>
  );
}

const verifyRow = (v: VerifyStep, i: number) => typeof v === 'string'
  ? <pre key={i} className="code">{v}</pre>
  : <div key={i} className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}><b>{v.check}</b>{v.command && <pre className="code">{v.command}</pre>}{v.healthy && <span className="small muted">Healthy when: {v.healthy}</span>}</div>;

function Internal({ id }: { id: string }) {
  const s = useAsync(() => api.staff(), []);
  if (s.loading) return <Loading what="staff notes" />;
  if (s.error) return <Failure what="Staff notes" error={s.error} retry={s.reload} />;
  const x = s.data!.templates[id];
  if (!x) return <p className="muted">No staff record for this template.</p>;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <p>Live test: <b>{x.live_test === 'canary' ? 'Canary (deployed and torn down in a test account)' : 'Static checks only'}</b></p>
      {x.lint_skip.length ? <section className="card"><table className="tbl"><thead><tr><th>Waived check</th><th>Reason</th></tr></thead>
        <tbody>{x.lint_skip.map((w) => <tr key={w.check} style={{ cursor: 'default' }}><td className="mono small">{w.check}</td><td className="small muted">{w.reason}</td></tr>)}</tbody></table></section> : <p className="small muted">No lint waivers.</p>}
      {x.notes.length ? <ul className="list">{x.notes.map((n) => <li key={n} className="li"><Link to={`/notes?path=${encodeURIComponent(n)}`} className="mono small">{n}</Link></li>)}</ul> : <p className="small muted">No internal notes name this template.</p>}
    </div>
  );
}

function Detail({ t, me }: { t: Template; me: Me | null }) {
  const [tab, setTab] = useState<Tab>('overview');
  const tabs: [Tab, string][] = [['overview', 'Overview'], ['parameters', 'Parameters'], ['permissions', 'Permissions'], ['verify', 'Verify'], ['outputs', 'Outputs'], ...(me ? [['internal', 'Internal'] as [Tab, string]] : [])];
  return (
    <main className="page" style={{ gap: 18 }}>
      <nav aria-label="Breadcrumb" className="crumbs">
        <Link to="/templates" aria-label="Back to templates"><Back /></Link><Link to="/templates">Templates</Link><span>/</span>
        <Link to={`/templates?cloud=${t.cloud}`}>{cloudName(t.cloud)}</Link><span>/</span><span aria-current="page">{t.title}</span>
      </nav>
      <div className="hero__text">
        <h1 className="h1 h1--sm">{t.title}</h1>
        <div className="row row--wrap" style={{ gap: 8 }}><CloudBadge cloud={t.cloud} /><span className="chip">{roleName(t.role)}</span><span className="chip">{t.scope}</span></div>
        <p className="lede">{t.summary}</p>
      </div>
      <div className="grid" style={{ gridTemplateColumns: 'minmax(0, 1fr) 360px', alignItems: 'start' }}>
        {t.diagram ? <div className="card diagram"><img src={`/catalog/${t.diagram}`} alt={`How ${t.title} fits together`} /></div>
          : <div className="card diagram diagram--empty"><span className="muted small">No diagram yet</span></div>}
        <Deploy t={t} />
      </div>
      <div className="grid g2"><List title="Creates" items={t.creates} icon={<Square />} /><List title="Never touches" items={t.never_touches} icon={<Never />} well /></div>
      <div role="tablist" aria-label="Details" className="tabs">
        {tabs.map(([k, label]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{label}</button>)}
      </div>
      {tab === 'overview' && <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        {t.when_to_use && <p><b>When to use it.</b> {t.when_to_use}</p>}
        {t.when_not_to_use && <p className="muted"><b>Not for:</b> {t.when_not_to_use}</p>}
        {t.cost && <p><b>Cost.</b> {t.cost}</p>}
        {t.prerequisites?.length ? <section><h2 className="section-label" style={{ marginBottom: 8 }}>Before you start</h2><ul className="list">{t.prerequisites.map((p) => <li key={p} className="li"><Square />{p}</li>)}</ul></section> : null}
        {t.depends_on?.length ? <p className="small">Deploy first: {t.depends_on.map((d, i) => <span key={d}>{i ? ', ' : ''}<Link to={`/templates/${d}`} className="mono">{d}</Link></span>)}</p> : null}
      </div>}
      {tab === 'parameters' && <section className="card"><table className="tbl" style={{ cursor: 'default' }}>
        <thead><tr><th>Parameter</th><th>Default</th><th>Description</th></tr></thead>
        <tbody>{[...t.parameters].sort((a, b) => Number(b.required) - Number(a.required)).map((p) => (
          <tr key={p.name} style={{ cursor: 'default' }}>
            <td className="mono small" style={{ whiteSpace: 'nowrap' }}>{p.name}{p.required && <span style={{ color: 'var(--amber-text)' }}> required</span>}{p.secret && <span className="chip" style={{ marginLeft: 6 }}>secret</span>}</td>
            <td className="mono small">{p.secret || p.default === null || p.default === undefined ? <span className="muted">none</span> : typeof p.default === 'object' ? JSON.stringify(p.default) : String(p.default)}</td>
            <td className="small muted">{p.description}{p.find_it && <div>Find it: <span className="mono">{p.find_it}</span></div>}</td>
          </tr>))}</tbody></table></section>}
      {tab === 'permissions' && <section className="card"><table className="tbl"><thead><tr><th>Role</th><th>Where</th><th>Why</th></tr></thead>
        <tbody>{t.permissions.map((p, i) => <tr key={i} style={{ cursor: 'default' }}><td style={{ fontWeight: 600 }}>{p.role}</td><td className="small">{p.where}</td><td className="small muted">{p.why}</td></tr>)}</tbody></table></section>}
      {tab === 'verify' && (t.verify?.length ? <div className="list">{t.verify.map(verifyRow)}</div> : <p className="muted">This template has no verify steps yet.</p>)}
      {tab === 'outputs' && <ul className="list">{t.outputs.map((o) => <li key={o} className="li mono small">{o}</li>)}</ul>}
      {tab === 'internal' && me && <Internal id={t.id} />}
    </main>
  );
}

export function TemplateDetail({ me }: { me: Me | null }) {
  const { id } = useParams();
  const cat = useAsync(() => loadPublic(), []);
  if (cat.loading) return <main className="page"><Loading what="the template" /></main>;
  if (cat.error) return <main className="page"><Failure what="The templates" error={cat.error} retry={cat.reload} /></main>;
  const t = cat.data!.templates.find((x) => x.id === id);
  if (!t) return <main className="page"><h1 className="h1">No template called {id}</h1><Link to="/templates">All templates</Link></main>;
  return <Detail t={t} me={me} />;
}
```

- [ ] **Step 8: Write the staff pages**

`pages/UseCases.tsx`:

```tsx
import { api } from '../api';
import { Failure, Hero, Loading, useAsync } from '../ui';

export function UseCases() {
  const s = useAsync(() => api.staff(), []);
  return (
    <main className="page">
      <Hero eyebrow="Staff" title="AWS use cases from the Launchpad" lede="Read-only. Each scenario says when to use it and what it needs." />
      {s.loading ? <Loading what="use cases" /> : s.error ? <Failure what="Use cases" error={s.error} retry={s.reload} /> : (
        <div className="list">{s.data!.scenarios.map(({ id, title, category, difficulty, whenToUse, ...rest }) => (
          <details key={id} className="card card--pad">
            <summary style={{ cursor: 'pointer' }}><b>{title}</b> <span className="chip">{category}</span> <span className="chip">{difficulty}</span></summary>
            <p className="small" style={{ marginTop: 8 }}>{whenToUse}</p>
            <pre className="code" style={{ marginTop: 8 }}>{JSON.stringify(rest, null, 2)}</pre>
          </details>))}</div>
      )}
    </main>
  );
}
```

`pages/Notes.tsx`:

```tsx
import { useSearchParams } from 'react-router';
import { api } from '../api';
import { Failure, Hero, Loading, useAsync } from '../ui';

export function Notes() {
  const [sp, setSp] = useSearchParams();
  const s = useAsync(() => api.staff(), []);
  const open = sp.get('path');
  return (
    <main className="page">
      <Hero eyebrow="Staff" title="Internal notes" lede="Never published. Engagement notes, reviews and migration records from internal/." />
      {s.loading ? <Loading what="notes" /> : s.error ? <Failure what="Notes" error={s.error} retry={s.reload} /> : (
        <div className="grid" style={{ gridTemplateColumns: '320px minmax(0, 1fr)', alignItems: 'start' }}>
          <ul className="list card card--pad">{s.data!.notes.map((n) => (
            <li key={n.path}><button className="btn btn--tertiary btn--sm" style={{ justifyContent: 'flex-start', textAlign: 'left' }} aria-current={open === n.path} onClick={() => setSp({ path: n.path })}>{n.title}</button></li>))}</ul>
          {(() => { const n = s.data!.notes.find((x) => x.path === open); return n
            ? <section className="card card--pad"><p className="mono small muted">{n.path}</p><pre className="code" style={{ whiteSpace: 'pre-wrap' }}>{n.text}</pre></section>
            : <p className="muted">Pick a note.</p>; })()}
        </div>
      )}
    </main>
  );
}
```

`pages/Assurance.tsx` (replace the whole file):

```tsx
import { Link } from 'react-router';
import { api } from '../api';
import { cloudName, loadPublic } from '../catalog';
import { Failure, Hero, Loading, useAsync } from '../ui';

export function Assurance() {
  const d = useAsync(async () => ({ pub: await loadPublic(), staff: await api.staff() }), []);
  return (
    <main className="page">
      <Hero eyebrow="Staff" title="How each template is proven" lede="Every template passes validate, generate --check, lint and the publish gates in CI. Canary templates are also deployed and torn down in a test account." />
      {d.loading ? <Loading what="assurance" /> : d.error ? <Failure what="Assurance" error={d.error} retry={d.reload} /> : (
        <section className="card"><table className="tbl">
          <thead><tr><th>Template</th><th>Cloud</th><th>Live test</th><th>Lint waivers</th></tr></thead>
          <tbody>{d.data!.pub.templates.map((t) => { const s = d.data!.staff.templates[t.id]; return (
            <tr key={t.id} style={{ cursor: 'default' }}>
              <td><Link to={`/templates/${t.id}`} className="name">{t.title}</Link></td>
              <td>{cloudName(t.cloud)}</td>
              <td>{s?.live_test === 'canary' ? 'Canary' : 'Static'}</td>
              <td className="mono small">{s?.lint_skip.length ?? 0}</td>
            </tr>); })}</tbody>
        </table></section>
      )}
    </main>
  );
}
```

Delete `src/download.ts`, `src/pages/Guide.tsx` and `test/download.test.ts`.

- [ ] **Step 9: Typecheck, test, build, and look at it**

Run: `pnpm --filter @onboarding/web typecheck && pnpm --filter @onboarding/web test && pnpm --filter @onboarding/web build && ls app/web/dist/catalog | head`
Expected: no type errors; 3 passed; build succeeds; `diagrams public.json zips` listed (the catalog from Task 2 Step 5 is in `public/`).

Then run `pnpm --filter @onboarding/web dev` and open `http://localhost:5180/templates`. Confirm:
- the list shows every template;
- an Azure template has Deploy to Azure;
- a GCP template has Open in Cloud Shell;
- Download saves a zip;
- `/notes` shows the staff sign-in card (no `config.json` in dev means "Staff pages are not available on this site", which is also correct).

- [ ] **Step 10: Commit**

```bash
git add -A app/web
git commit -m "Rebuild the web app on the template catalog: public pages for customers, staff pages after sign-in"
```

---

### Task 7: Release, end-to-end proof, and unpause

**Files:**
- Modify: `scripts/release.sh`, `app/infra/scripts/e2e.ts` (rewrite), `app/README.md` (rewrite the "How it fits together", "The gate" and "The template repos" sections)
- Delete: `RELEASE_PAUSED`

**Interfaces:**
- Consumes everything above. Stack outputs used by e2e: `WebOrigin`, `ApiUrl`, `UserPoolId`, `E2eClientId`, `UserPoolClientId`, `LaunchBucket`, `LaunchBucketUrl`.

- [ ] **Step 1: Rewrite `e2e.ts`**

Keep the `user()` function, `call`, `pass`/`fail`/`expect` and imports from the current file unchanged. Add `import { readFileSync, readdirSync, statSync } from 'node:fs'; import { join, relative } from 'node:path'; import { ListObjectsV2Command, S3Client } from '@aws-sdk/client-s3';` (add `"@aws-sdk/client-s3": "^3.1141.0"` to `app/infra` devDependencies). Replace everything after the `expect` helper with:

```ts
const root = join(import.meta.dirname, '../..');
const local = JSON.parse(readFileSync(join(root, 'web/public/catalog/public.json'), 'utf8'));
const staffLocal = JSON.parse(readFileSync(join(root, '.build/data/staff.json'), 'utf8'));
const walk = (d: string): string[] => readdirSync(d).flatMap((f) => { const p = join(d, f); return statSync(p).isDirectory() ? walk(p) : [p]; });
const launchDir = join(root, '.build/launch');
const launchKeys = walk(launchDir).map((p) => relative(launchDir, p)).sort();
const sha = (b: Buffer) => createHash('sha256').update(b).digest('hex');
const n = local.templates.length;

// Hosting: the shell, its config, its headers, and SPA deep links.
const page = await fetch(o.WebOrigin!);
expect(page.status === 200 && (await page.text()).includes('<div id="root">'), `site ${o.WebOrigin} serves the app shell`);
const cfg: any = await fetch(`${o.WebOrigin}/config.json`).then((r) => r.json()).catch(() => null);
expect(cfg?.clientId === o.UserPoolClientId && cfg?.apiUrl === o.ApiUrl && cfg?.launchBucketUrl === o.LaunchBucketUrl, 'site config.json names this stack’s API, client and Launch Stack bucket');
expect(/Content-Security-Policy/i.test([...page.headers.keys()].join(' ')), 'site sends a Content-Security-Policy');
const deep = await fetch(`${o.WebOrigin}/templates/${local.templates[0].id}`);
expect(deep.status === 200 && (await deep.text()).includes('<div id="root">'), 'a template deep link serves the app shell');

// Public catalog, signed out.
const pub: any = await fetch(`${o.WebOrigin}/catalog/public.json`).then((r) => r.json());
expect(pub.templates.length === n && pub.source.commit === local.source.commit, `public catalog signed out: ${n} templates at ${pub.source.commit}`);
let zips = 0;
for (const t of pub.templates) {
  const r = await fetch(`${o.WebOrigin}/catalog/${t.zip.path}`);
  const b = Buffer.from(await r.arrayBuffer());
  if (r.status !== 200 || sha(b) !== t.zip.sha256) fail(`${t.id}: zip answered ${r.status} or does not match its sha256 (got ${r.headers.get('content-type')})`);
  zips++;
}
pass(`all ${zips} zips download signed out and match their sha256`);
const diagrams = pub.templates.filter((t: any) => t.diagram);
for (const t of diagrams) { const r = await fetch(`${o.WebOrigin}/catalog/${t.diagram}`); if (r.status !== 200 || !/image\/png/.test(r.headers.get('content-type') ?? '')) fail(`${t.id}: diagram answered ${r.status}`); }
pass(`all ${diagrams.length} diagrams load`);

// Launch Stack: every key opens anonymously, byte-identical; the bucket holds nothing else and is not listable.
const launch = pub.templates.filter((t: any) => t.launch_stack_key);
for (const t of launch) {
  const r = await fetch(`${o.LaunchBucketUrl}/${t.launch_stack_key}`);
  if (r.status !== 200 || sha(Buffer.from(await r.arrayBuffer())) !== sha(readFileSync(join(launchDir, t.launch_stack_key)))) fail(`${t.id}: Launch Stack object answered ${r.status} or differs from the build`);
}
pass(`all ${launch.length} Launch Stack templates open anonymously and match the build`);
const listed = (await new S3Client({ region }).send(new ListObjectsV2Command({ Bucket: o.LaunchBucket }))).Contents?.map((c) => c.Key!).sort() ?? [];
expect(JSON.stringify(listed) === JSON.stringify(launchKeys), `the Launch Stack bucket holds exactly the ${launchKeys.length} built templates and nothing else`);
expect((await fetch(`${o.LaunchBucketUrl}/`)).status === 403, 'the Launch Stack bucket cannot be listed anonymously');

// API: staff only.
expect((await call(null, 'GET', '/health')).status === 200, 'API /health answers without a token');
expect((await call(null, 'GET', '/staff')).status === 401, 'API /staff refuses a request without a token');
const author = await user('onboarding-e2e-author@abstract.security', 'devops');
pass('signed in through Cognito with TOTP MFA');
expect((await call(author, 'GET', '/me')).status === 200, 'API /me answers a signed-in user');
const st = await call(author, 'GET', '/staff');
expect(st.status === 200 && Object.keys(st.j.templates).length === n && st.j.notes.length === staffLocal.notes.length && st.j.scenarios.length === staffLocal.scenarios.length,
  `staff catalog: ${n} templates, ${staffLocal.notes.length} notes, ${staffLocal.scenarios.length} use cases`);
for (const [m, p] of [['GET', '/catalog'], ['POST', '/files'], ['POST', '/links']] as const) {
  if ((await call(author, m, p, m === 'POST' ? {} : undefined)).status !== 404) fail(`${m} ${p} still answers`);
}
pass('the old /catalog, /files and /links routes are gone');
```

Notes for the implementer:
- `region` comes from `./outputs` (already imported).
- `import.meta.dirname` is `app/infra/scripts`, so `../..` is `app/`.

That gives 18 PASS lines, so the release's `-ge 18` floor stays correct.

- [ ] **Step 2: Rewrite the release steps**

In `scripts/release.sh`, replace the `step "Catalog"` block with:

```bash
step "Catalog"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
.venv/bin/python -m tools.templates catalog --verify-public \
  || die "the catalog did not build, or the public mirror is not this commit (republish it with python -m tools.templates publish, then push the mirror)"

step "The Launch Stack bucket may be public"
acct=$(aws sts get-caller-identity --query Account --output text)
bpp=$(aws s3control get-public-access-block --account-id "$acct" --query 'PublicAccessBlockConfiguration.BlockPublicPolicy' --output text 2>/dev/null || echo False)
[ "$bpp" != "True" ] || die "account $acct blocks public bucket policies (S3 Block Public Access, account level); the Launch Stack bucket cannot serve templates"
echo "    account-level BlockPublicPolicy: $bpp"
```

Also update the header comment line 2 to `# Release the Cloud Onboarding app: build the catalog from template.yml, prove the public mirror is this`, and add a second comment line, `# commit, deploy the stack and the web app, then prove it end to end. Every step must succeed or nothing after it runs.`

- [ ] **Step 3: Unpause and document**

```bash
git rm -q RELEASE_PAUSED
```

In `app/README.md`:
- Replace the first paragraph with: `A web app over this repo's deployment templates. Customers browse every template without signing in. Staff sign in for internal notes, Launchpad use cases and assurance.`
- Replace the diagram block with:

```
Amplify Hosting: app shell + public catalog (public.json, zips, diagrams), no sign-in
  → Cognito managed login (staff only, invite only, TOTP MFA) → HTTP API + JWT → one Lambda → private S3 (staff.json)
Launch Stack: a public-read S3 bucket holding only the AWS templates whose formats include launch-stack
```

- Replace the table rows for `catalog/*` with: `| tools/templates/catalog.py | Builds every app file from the gated public mirror: python -m tools.templates catalog |`.
- Replace "The gate" and "The template repos" sections with one sentence: `The catalog is built only from a mirror that passed the publisher's content gates; pnpm release also fetches every public button target anonymously and stops unless each equals the file built from main.`

- [ ] **Step 4: Run every local check once**

Run: `.venv/bin/python -m pytest -q && pnpm typecheck && pnpm test && LEAK_NAME_PATTERNS=canarycorp .venv/bin/python -m tools.templates catalog && pnpm build && bash -n scripts/release.sh`
Expected: all green.

- [ ] **Step 5: Commit**

```bash
git add -A scripts/release.sh app/infra app/README.md RELEASE_PAUSED pnpm-lock.yaml
git commit -m "Release the rebuilt app: verify the public mirror, check the account allows the Launch Stack bucket, and prove it end to end"
```

- [ ] **Step 6: Open the PR (one PR for the whole plan)**

```bash
git push -u origin part2/app
gh pr create --repo IamABS3C/abstract-cloud-onboarding --title "Part 2: rebuild the onboarding app on template.yml" --body "Implements docs/superpowers/specs/2026-10-05-part2-onboarding-app-design.md per docs/superpowers/plans/2026-10-06-part2-onboarding-app.md."
```

Wait for every check on the PR to pass. The repo owner merges.

- [ ] **Step 7: Release (repo owner runs this; an agent never does)**

After merge, on `main`:

```bash
git tag archive/app-pre-part2 fbe01ae && git push origin archive/app-pre-part2
aws sso login
pnpm release
```

Expected: `RELEASED main <sha>: 18 end-to-end checks passed.` If the "public mirror is not this commit" error appears, republish the mirror from `main` and push it to `IamABS3C/abstract-cloud-templates` first, then rerun.
