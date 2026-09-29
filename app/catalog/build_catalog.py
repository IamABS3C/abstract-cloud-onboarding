#!/usr/bin/env python3
"""Build the onboarding app's data plane from the repo.

Reads app/catalog/entries.yml (the curated catalog), the corpus nodes it names and
the template files themselves, and writes:

  app/.build/data/catalog.json          every entry, its formats, parameters and facts
  app/.build/data/files/<repo path>     a copy of every file a bundle may contain

The app serves only what lands in app/.build/data, so this script is also the gate
on what can ever leave the repo through it. It fails (exit 1) when:
  * an entry breaks the schema (ids, clouds, exactly one recommended format, paths)
  * a denied file would ship (*.tfvars, *.tfstate*, *.orig, .terraform/, tests/)
  * any string value from a tracked *.tfvars file appears in a shipped file
    (those files hold real identifiers; the values are compared, never printed)

Usage: python3 app/catalog/build_catalog.py [--check] [--verify-public]
  --check          builds nothing
  --verify-public  fetches every public file behind a Deploy to Azure button and fails unless identical
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deploy  # noqa: E402  (next to this file)

ROOT = Path(__file__).resolve().parents[2]
ENTRIES = ROOT / "app/catalog/entries.yml"
OUT = ROOT / "app/.build/data"

CLOUD_COUNTS = {"aws": 8, "azure": 13, "gcp": 11}
TIERS = ["deployed", "planned", "validated", "schema-reviewed", "cited", "not-graded"]
DENY_SUFFIX = (".tfvars", ".orig", ".pyc")
DENY_PARTS = {".terraform", "tests", "__pycache__", "diagrams", "node_modules"}
DENY_NAMES = {".DS_Store"}
DENY_PATTERN = re.compile(r"\.tfstate(\.backup)?$")

DOC_GLOBS = ["templates/azure/docs/*.md", "templates/aws/docs/*.md", "templates/gcp/terraform/docs/*.md"]

errors: list[str] = []


def fail(msg: str) -> None:
    errors.append(msg)


def denied(p: Path) -> bool:
    rel = p.relative_to(ROOT)
    return (
        p.name in DENY_NAMES
        or p.name.endswith(DENY_SUFFIX)
        or bool(DENY_PATTERN.search(p.name))
        or any(part in DENY_PARTS for part in rel.parts)
    )


def expand(path: str) -> list[str]:
    """A file, or every allowed file under a directory, as repo-relative paths."""
    p = ROOT / path
    if not p.exists():
        fail(f"path does not exist: {path}")
        return []
    if p.is_file():
        if denied(p):
            fail(f"denied file named in the catalog: {path}")
            return []
        return [path]
    return sorted(str(f.relative_to(ROOT)) for f in p.rglob("*") if f.is_file() and not denied(f))


# ── parameter extraction ─────────────────────────────────────────────────────

def _literal(raw: str | None):
    """(value, is_expression) for a default written in Bicep or HCL."""
    if raw is None:
        return None, False
    raw = raw.strip()
    if not raw:
        return None, False
    if re.fullmatch(r"'(?:[^'\\]|\\.)*'", raw) or re.fullmatch(r'"(?:[^"\\]|\\.)*"', raw):
        return raw[1:-1].replace("\\'", "'"), False
    if raw in ("true", "false"):
        return raw == "true", False
    if re.fullmatch(r"-?\d+", raw):
        return int(raw), False
    if raw.startswith(("[", "{")):
        try:
            return json.loads(raw), False  # HCL lists of strings are valid JSON
        except ValueError:
            pass
    return raw, True


def bicep_params(path: Path) -> list[dict]:
    params, deco = [], {}
    lines = path.read_text(encoding="utf-8").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        m = re.match(r"@(?:sys\.)?description\(\s*'((?:[^'\\]|\\.)*)'\s*\)", line)
        if m:
            deco["description"] = m.group(1).replace("\\'", "'")
        elif line.startswith("@secure()"):
            deco["secret"] = True
        elif line.startswith("@allowed("):
            buf = line
            while "])" not in buf and i + 1 < len(lines):
                i += 1
                buf += " " + lines[i].strip()
            deco["allowed"] = [_literal(v)[0] for v in re.findall(r"'(?:[^'\\]|\\.)*'|\btrue\b|\bfalse\b|-?\d+", buf.split("(", 1)[1])]
        else:
            m = re.match(r"param\s+(\w+)\s+([\w.\[\]]+)(?:\s*=\s*(.*))?$", line)
            if m:
                raw = m.group(3)
                if raw and raw.rstrip().endswith(("[", "{", "(")):
                    raw = "(multi-line expression)"
                value, expr = _literal(raw)
                params.append({
                    "name": m.group(1), "type": m.group(2),
                    "description": deco.get("description", ""),
                    "default": value, "default_is_expression": expr,
                    "required": raw is None, "secret": deco.get("secret", False),
                    "allowed": deco.get("allowed"),
                })
                deco = {}
            elif line and not line.startswith(("//", "@")):
                deco = {}
        i += 1
    return params


class _CfnLoader(yaml.SafeLoader):
    pass


def _any_tag(loader, suffix, node):
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    return loader.construct_mapping(node)


_CfnLoader.add_multi_constructor("!", _any_tag)


def cfn_params(path: Path) -> list[dict]:
    doc = yaml.load(path.read_text(encoding="utf-8"), Loader=_CfnLoader) or {}
    out = []
    for name, p in (doc.get("Parameters") or {}).items():
        default = p.get("Default")
        out.append({
            "name": name, "type": p.get("Type", "String"),
            "description": str(p.get("Description", "")).strip(),
            "default": default, "default_is_expression": False,
            "required": default is None, "secret": bool(p.get("NoEcho")),
            "allowed": p.get("AllowedValues"),
        })
    return out


def arm_params(path: Path) -> list[dict]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for name, p in (doc.get("parameters") or {}).items():
        default = p.get("defaultValue")
        expr = isinstance(default, str) and default.startswith("[")
        out.append({
            "name": name, "type": p.get("type", "string"),
            "description": (p.get("metadata") or {}).get("description", ""),
            "default": default, "default_is_expression": expr,
            "required": "defaultValue" not in p,
            "secret": p.get("type", "").lower() in ("securestring", "secureobject"),
            "allowed": p.get("allowedValues"),
        })
    return out


def tf_params(directory: Path) -> list[dict]:
    out = []
    for tf in sorted(directory.glob("*.tf")):
        text = tf.read_text(encoding="utf-8")
        for m in re.finditer(r'variable\s+"(\w+)"\s*\{', text):
            depth, j = 1, m.end()
            while depth and j < len(text):
                depth += {"{": 1, "}": -1}.get(text[j], 0)
                j += 1
            body = text[m.end(): j - 1]
            top = []  # only lines at the block's own depth
            d = 0
            for ln in body.splitlines():
                if d == 0:
                    top.append(ln.strip())
                d += ln.count("{") + ln.count("[") - ln.count("}") - ln.count("]")
            desc = next((re.match(r'description\s*=\s*"((?:[^"\\]|\\.)*)"', ln) for ln in top if ln.startswith("description")), None)
            typ = next((ln.split("=", 1)[1].strip() for ln in top if re.match(r"type\s*=", ln)), "any")
            dflt = next((ln.split("=", 1)[1].strip() for ln in top if re.match(r"default\s*=", ln)), None)
            if dflt and dflt.endswith(("{", "[", "(")):
                dflt = "(multi-line expression)"
            value, expr = _literal(dflt)
            out.append({
                "name": m.group(1), "type": typ,
                "description": desc.group(1) if desc else "",
                "default": value, "default_is_expression": expr,
                "required": dflt is None,
                "secret": bool(re.search(r"\bsensitive\s*=\s*true\b", body)),
                "allowed": None,
            })
    return out


def target_scope(fmt: dict) -> str | None:
    """Where an Azure template deploys, read from the file itself rather than trusted from the catalog."""
    p = ROOT / fmt["path"]
    if not p.is_file():
        return None
    text = p.read_text(encoding="utf-8", errors="ignore")
    if p.suffix == ".bicep":
        m = re.search(r"^targetScope\s*=\s*'(\w+)'", text, re.M)
        return m.group(1) if m else "resourceGroup"
    if p.suffix == ".json" and fmt["kind"] == "arm-json":
        m = re.search(r'"\$schema"\s*:\s*"[^"]*/(\w+)DeploymentTemplate\.json', text)
        if m:
            return {"subscription": "subscription", "managementGroup": "managementGroup", "tenant": "tenant"}.get(m.group(1), "resourceGroup")
        return "resourceGroup"
    return None


SECRET_NAME = re.compile(r"(secret|password|passwd|token|apikey|api_key|privatekey|private_key|accesskey|access_key|connectionstring|clientsecret|sharedkey)", re.I)
NOT_A_SECRET = re.compile(r"(arn|id|ids|name|names|uri|url|ttl|days|seconds|enabled|mode|type|rotation)$", re.I)


def mark_secrets(params: list[dict]) -> list[dict]:
    """A parameter is treated as a secret when its template says so or its name says so.
    Over-marking only means the value is asked for at deploy time instead of prefilled."""
    for p in params:
        # Flags and counts are never secrets: non-text types, or text restricted to a fixed set of values.
        textual = str(p["type"]).lower() in ("string", "securestring") and not p.get("allowed")
        if not p["secret"] and textual and SECRET_NAME.search(p["name"]) and not NOT_A_SECRET.search(p["name"]):
            p["secret"] = True
            p["secret_by_name"] = True
    return params


def params_for(fmt: dict) -> list[dict]:
    return mark_secrets(_params_for(fmt))


def _params_for(fmt: dict) -> list[dict]:
    p = ROOT / fmt["path"]
    kind = fmt["kind"]
    try:
        if kind == "bicep" and p.suffix == ".bicep":
            return bicep_params(p)
        if kind == "cloudformation" and p.suffix in (".yaml", ".yml"):
            return cfn_params(p)
        if kind in ("arm-json",) and p.suffix == ".json":
            return arm_params(p)
        if kind == "terraform":
            return tf_params(p if p.is_dir() else p.parent)
    except Exception as e:  # a parse failure is a build failure, never a silent empty list
        fail(f"could not read parameters from {fmt['path']}: {e}")
    return []


# ── corpus merge ─────────────────────────────────────────────────────────────

def load_corpus() -> dict[str, dict]:
    nodes = {}
    for f in (ROOT / "corpus").glob("*/*.yml"):
        d = yaml.safe_load(f.read_text(encoding="utf-8"))
        if isinstance(d, dict) and "id" in d:
            d["_file"] = str(f.relative_to(ROOT))
            nodes[d["id"]] = d
    return nodes


def merge_corpus(e: dict, node: dict) -> None:
    e.setdefault("summary", node.get("summary"))
    for k in ("when_to_use", "when_not_to_use"):
        if node.get(k) and not e.get(k):
            e[k] = node[k]
    if node.get("troubleshooting") and not e.get("troubleshooting"):
        e["troubleshooting"] = [
            {"symptom": t.get("symptom") or t.get("problem") or "", "cause": t.get("cause", ""), "fix": t.get("fix") or t.get("resolution") or ""}
            for t in node["troubleshooting"] if isinstance(t, dict)
        ]
    cost = node.get("cost")
    if isinstance(cost, dict) and not e.get("cost"):
        e["cost"] = cost.get("surprise_line") or ""
    if node.get("decision") and not e.get("decisions"):
        e["decisions"] = [
            {"question": q.get("question", ""), "why": q.get("why_it_matters", ""),
             "options": [{"value": o.get("value", ""), "note": o.get("note", "")} for o in q.get("options", [])]}
            for q in node["decision"] if isinstance(q, dict)
        ]
    e.setdefault("sources", []).append(node["_file"])


# ── the tfvars leak gate ─────────────────────────────────────────────────────

def tracked_tfvars_values() -> set[str]:
    try:
        files = subprocess.run(["git", "ls-files", "*.tfvars"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    except Exception:
        files = []
    files += [str(p.relative_to(ROOT)) for p in ROOT.rglob("*.tfvars") if ".terraform" not in p.parts]
    values = set()
    for f in set(files):
        for v in re.findall(r'"([^"]{6,})"', (ROOT / f).read_text(encoding="utf-8", errors="ignore")):
            # Identifiers carry a digit or a separator (org ids, project ids, channel paths); plain
            # words like "organization" or enum values are configuration, not identity.
            if re.search(r"[0-9]", v) or re.search(r"[a-z0-9][-/][a-z0-9]", v):
                if not re.fullmatch(r"[a-z]+\.googleapis\.com", v):
                    values.add(v)
    return values


def main() -> int:
    check_only = "--check" in sys.argv
    if not ENTRIES.exists():
        print(f"missing {ENTRIES.relative_to(ROOT)}", file=sys.stderr)
        return 1
    doc = yaml.safe_load(ENTRIES.read_text(encoding="utf-8"))
    entries = doc.get("entries", [])
    corpus = load_corpus()
    # A format's tier comes from the corpus artifact at the same path, when there is one: the
    # corpus records the evidence (CI refuses validated+ without the command that was run).
    rank = {t: i for i, t in enumerate(TIERS)}
    path_tier = {}
    for node in corpus.values():
        for a in node.get("artifacts") or []:
            if isinstance(a, dict) and a.get("external_path") and a.get("provenance") in rank:
                path_tier[a["external_path"]] = a["provenance"]

    ids = [e.get("id") for e in entries]
    for dup in [i for i, n in Counter(ids).items() if n > 1]:
        fail(f"duplicate id {dup}")
    counts = Counter(e.get("cloud") for e in entries)
    if dict(counts) != CLOUD_COUNTS:
        fail(f"cloud counts {dict(counts)} != {CLOUD_COUNTS}")

    shipped: set[str] = set()
    for e in entries:
        eid = e.get("id", "?")
        if e.get("tier") not in TIERS:
            fail(f"{eid}: tier {e.get('tier')!r} not in {TIERS}")
        fmts = e.get("formats") or []
        if sum(1 for f in fmts if f.get("recommended")) != 1:
            fail(f"{eid}: needs exactly one recommended format")
        if e.get("corpus"):
            node = corpus.get(e["corpus"])
            if not node:
                fail(f"{eid}: corpus node {e['corpus']} not found")
            else:
                merge_corpus(e, node)
        for f in fmts:
            if f["path"] in path_tier:
                f["tier"] = path_tier[f["path"]]
            if f.get("tier") not in TIERS:
                f["tier"] = e.get("tier")
            f["files"] = expand(f["path"])
            scope = target_scope(f)
            if scope:
                f["target_scope"] = scope
            f["parameters"] = params_for(f) if f.get("recommended") or f["kind"] in ("bicep", "cloudformation", "terraform") else []
            shipped.update(f["files"])
        # An entry is as proven as the format it recommends, never more (the corpus rule: a node
        # never advertises a tier above its weakest artifact) and never less.
        rec = next((f for f in fmts if f.get("recommended")), None)
        if rec and rec["tier"] != e["tier"]:
            before = e["tier"]
            e["tier"] = rec["tier"]
            e["tier_evidence"] = (f"The recommended format ({rec['path']}) is {rec['tier']}"
                                  + (f"; the corpus node says {before}, from artifacts that are not this file" if e.get("corpus") and rank[before] < rank[rec["tier"]] else ""))
        e["depends_on_files"] = sorted({x for p in e.get("depends_on_paths") or [] for x in expand(p)})
        shipped.update(e["depends_on_files"])
        e["sources"] = sorted(set(e.get("sources") or []))
    # How each one deploys, and the picture that shows it.
    buttons = []
    for e in entries:
        d = deploy.diagram_for(ROOT, e["id"])
        e["diagram"] = d
        if d:
            shipped.add(d)
        rec = next((f for f in e.get("formats") or [] if f.get("recommended")), None)
        az = deploy.azure_button(ROOT, e) if e.get("cloud") == "azure" else None
        if az:
            buttons.append(az)
        e["deploy"] = {
            "azure_portal": az["url"] if az else None,
            "launch_stack": bool(rec and e.get("cloud") == "aws" and rec["kind"] == "cloudformation" and e["id"] not in deploy.NO_LAUNCH_STACK),
            "shell": e.get("cloud"),
        }
    if "--verify-public" in sys.argv:
        for m in deploy.verify_public(ROOT, buttons):
            fail(m)
        if not errors:
            print(f"PASS: {len(buttons)} Deploy to Azure buttons serve files identical to these")
    missing = [e["id"] for e in entries if not e.get("diagram")]
    if missing:
        print(f"note: {len(missing)} entries have no diagram yet: {', '.join(missing)}")
    held = doc.get("held") or []
    docs = []
    for d in DOC_GLOBS:
        for f in sorted(ROOT.glob(d)):
            if f.is_file() and not denied(f):
                rel = str(f.relative_to(ROOT))
                first = next((ln.lstrip("# ").strip() for ln in f.read_text(encoding="utf-8").splitlines() if ln.startswith("#")), f.stem)
                docs.append({"path": rel, "title": first})
                shipped.add(rel)

    # The leak gate: nothing a tracked tfvars file holds may appear in anything we ship.
    secrets_like = tracked_tfvars_values()
    for rel in sorted(shipped):
        text = (ROOT / rel).read_text(encoding="utf-8", errors="ignore")
        for v in secrets_like:
            if v in text:
                fail(f"{rel} contains a value that appears in a tracked .tfvars file (value withheld)")
                break

    if errors:
        for m in errors:
            print(f"FAIL: {m}", file=sys.stderr)
        return 1

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip() or "unknown"
    files_index = {}
    for rel in sorted(shipped):
        data = (ROOT / rel).read_bytes()
        files_index[rel] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    # One zip per format: its files at their repo paths plus a README. Built here, served
    # through a short-lived presigned URL, so the download and the cloud shell command match.
    source = {"repo": "abstract-cloud-onboarding", "commit": commit}
    zips = {}
    for e in entries:
        for i, f in enumerate(e["formats"]):
            data = deploy.build_zip(ROOT, e, f, source)
            key = f"zips/{e['id']}/{i}-{f['kind']}.zip"
            zips[key] = data
            f["zip"] = {"key": key, "name": f"{e['id']}-{f['kind']}.zip", "folder": f"{e['id']}-{f['kind']}", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    # Guided setups: the steps (for the app page) and one zip each for the Cloud Shell command.
    guides = yaml.safe_load((ROOT / "app/catalog/guides.yml").read_text(encoding="utf-8"))
    for cloud, g in guides.items():
        known = {e["id"] for e in entries}
        for m in g.get("more", []) + [t for st in g["steps"] for t in st.get("templates", [])]:
            if m not in known:
                fail(f"guides.yml {cloud}: unknown template {m}")
        data, folder = deploy.build_guide_zip(ROOT, cloud, g)
        key = f"zips/guides/{cloud}.zip"
        zips[key] = data
        g["zip"] = {"key": key, "name": f"abstract-{cloud}-setup.zip", "folder": folder, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    # The content hash, not the git commit, decides whether a reviewed bundle is still current:
    # an app-only commit must not invalidate approvals, and any template or catalog change must.
    content_hash = hashlib.sha256(json.dumps({"entries": entries, "files": files_index}, sort_keys=True, default=str).encode()).hexdigest()[:16]
    catalog = {
        "version": 1,
        "source": {"repo": "abstract-cloud-onboarding", "commit": commit, "hash": content_hash, "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
        "tiers": TIERS,
        "entries": entries,
        "held": held,
        "docs": docs,
        "guides": guides,
        "files": files_index,
    }
    print(f"PASS: {len(entries)} entries {dict(counts)} · {len(files_index)} files · {sum(v['size'] for v in files_index.values())} bytes · commit {commit} · content {content_hash}")
    if check_only:
        return 0
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "files").mkdir(parents=True)
    for rel in files_index:
        dest = OUT / "files" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dest)
    for key, data in zips.items():
        (OUT / key).parent.mkdir(parents=True, exist_ok=True)
        (OUT / key).write_bytes(data)
    (OUT / "catalog.json").write_text(json.dumps(catalog, indent=1, default=str), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}/catalog.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
